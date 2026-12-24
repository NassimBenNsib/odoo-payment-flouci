import re
from unittest.mock import MagicMock, patch

import requests

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment_flouci import const
from odoo.addons.payment_flouci.tests.common import FlouciCommon

REQUEST = 'odoo.addons.payment_flouci.models.payment_provider.requests.request'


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

    def test_flouci_is_the_default_payment_method(self):
        self.assertEqual(self.flouci._get_default_payment_method_codes(), {'flouci'})

    def test_full_refunds_are_supported(self):
        self.assertEqual(self.flouci.support_refund, 'full_only')

    # === REQUEST HELPER === #

    def _response(self, content=None, status=200, text=''):
        response = MagicMock(ok=status < 400, status_code=status, text=text)
        if content is ValueError:
            response.json.side_effect = ValueError
        else:
            response.json.return_value = content
        return response

    def test_one_api_address_for_test_and_live(self):
        for state in ('test', 'enabled'):
            self.flouci.state = state
            with patch(REQUEST, return_value=self._response({'success': True})) as request:
                self.flouci._flouci_make_request('POST', 'generate_payment', json={})
            self.assertEqual(request.call_args.args[:2], ('POST', const.API_URL + 'generate_payment'))

    def test_key_pair_header(self):
        with patch(REQUEST, return_value=self._response({'success': True})) as request:
            self.flouci._flouci_make_request('GET', 'verify_payment/x')
        self.assertEqual(request.call_args.kwargs['headers']['Authorization'], 'Bearer test-public-key:test-private-key')
        self.assertEqual(request.call_args.kwargs['timeout'], 10)

    def test_flouci_error_message_is_shown(self):
        for content, text, expected in (
            ({'detail': 'Authentication credentials were not provided.'}, '', 'Authentication credentials were not provided.'),
            ({'status': 'error', 'message': 'Amount too low', 'code': 'AMOUNT'}, '', 'Amount too low (AMOUNT)'),
            (ValueError, 'Bad Gateway', 'Bad Gateway'),
        ):
            with patch(REQUEST, return_value=self._response(content, status=403, text=text)):
                with self.assertRaisesRegex(ValidationError, re.escape(expected)):
                    self.flouci._flouci_make_request('POST', 'generate_payment', json={})

    def test_errors_inside_a_200_answer_are_raised(self):
        for content in (
            {'status': 'error', 'message': 'Invalid app', 'code': 'APP'},
            {'result': {'status': 404, 'message': 'Payment not found'}},
            {'detail': 'Throttled'},
            ['not', 'an', 'object'],
            ValueError,
        ):
            with patch(REQUEST, return_value=self._response(content)):
                with self.assertRaises(ValidationError):
                    self.flouci._flouci_make_request('GET', 'verify_payment/x')
        ok = {'success': True, 'result': {'status': 'SUCCESS'}}
        with patch(REQUEST, return_value=self._response(ok)):
            self.assertEqual(self.flouci._flouci_make_request('GET', 'verify_payment/x'), ok)

    @mute_logger('odoo.addons.payment_flouci.models.payment_provider')
    def test_unreachable_flouci_raises(self):
        with patch(REQUEST, side_effect=requests.exceptions.ConnectionError):
            with self.assertRaises(ValidationError):
                self.flouci._flouci_make_request('GET', 'verify_payment/x')

    def test_payment_method_survives_a_module_upgrade(self):
        # An upgrade must not reload the method record, which would switch it off again.
        xmlid = self.env['ir.model.data'].search([
            ('module', '=', 'payment_flouci'), ('name', '=', 'payment_method_flouci'),
        ])
        self.assertTrue(xmlid.noupdate)

    def test_http_error_with_an_empty_body_raises(self):
        with patch(REQUEST, return_value=self._response(ValueError, status=502, text='')):
            with self.assertRaises(ValidationError):
                self.flouci._flouci_make_request('POST', 'refund_payment', json={'payment_id': 'x'})
