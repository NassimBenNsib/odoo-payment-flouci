from unittest.mock import MagicMock

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.payment_flouci import const
from odoo.addons.payment_flouci.tests.common import FlouciCommon


@tagged('post_install', '-at_install')
class TestPaymentProvider(FlouciCommon):

    def test_only_tnd_is_supported(self):
        names = set(self.flouci.with_context(active_test=False)._get_supported_currencies().mapped('name'))
        self.assertEqual(names, {'TND'})

    def test_hidden_for_other_currencies_and_validation(self):
        eur = self.env.ref('base.EUR')
        providers = self.env['payment.provider'].sudo()._get_compatible_providers(
            self.company.id, self.partner.id, self.amount, currency_id=eur.id,
        )
        self.assertNotIn(self.flouci, providers)
        providers = self.env['payment.provider'].sudo()._get_compatible_providers(
            self.company.id, self.partner.id, 0.0, currency_id=self.currency.id, is_validation=True,
        )
        self.assertNotIn(self.flouci, providers)

    def test_one_api_address_for_test_and_live(self):
        self.assertEqual(self.flouci._build_request_url('generate_payment'), const.API_URL + 'generate_payment')
        self.flouci.state = 'enabled'
        self.assertEqual(self.flouci._build_request_url('generate_payment'), const.API_URL + 'generate_payment')

    def test_key_pair_header(self):
        headers = self.flouci._build_request_headers('POST', 'generate_payment', {})
        self.assertEqual(headers['Authorization'], 'Bearer test-public-key:test-private-key')

    def test_flouci_error_message_is_shown(self):
        response = MagicMock()
        response.json.return_value = {'detail': 'Authentication credentials were not provided.'}
        self.assertEqual(self.flouci._parse_response_error(response), 'Authentication credentials were not provided.')
        response.json.return_value = {'status': 'error', 'message': 'Amount too low', 'code': 'AMOUNT'}
        self.assertEqual(self.flouci._parse_response_error(response), 'Amount too low (AMOUNT)')
        response.json.side_effect = ValueError
        response.text = 'Bad Gateway'
        self.assertEqual(self.flouci._parse_response_error(response), 'Bad Gateway')

    def test_errors_inside_a_200_answer_are_raised(self):
        for content in (
            {'status': 'error', 'message': 'Invalid app', 'code': 'APP'},
            {'result': {'status': 404, 'message': 'Payment not found'}},
            {'detail': 'Throttled'},
            ['not', 'an', 'object'],
        ):
            response = MagicMock()
            response.json.return_value = content
            with self.assertRaises(ValidationError):
                self.flouci._parse_response_content(response)
        response = MagicMock()
        response.json.return_value = {'success': True, 'result': {'status': 'SUCCESS'}}
        self.assertEqual(self.flouci._parse_response_content(response), {'success': True, 'result': {'status': 'SUCCESS'}})

    def test_flouci_is_the_default_payment_method(self):
        self.assertEqual(self.flouci._get_default_payment_method_codes(), {'flouci'})

    def test_full_refunds_are_supported(self):
        self.assertEqual(self.flouci.support_refund, 'full_only')

    def test_payment_method_survives_a_module_upgrade(self):
        # An upgrade must not reload the method record, which would switch it off again.
        xmlid = self.env['ir.model.data'].search([
            ('module', '=', 'payment_flouci'), ('name', '=', 'payment_method_flouci'),
        ])
        self.assertTrue(xmlid.noupdate)
