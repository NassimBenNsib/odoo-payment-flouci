from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment_flouci.controllers.main import FlouciController
from odoo.addons.payment_flouci.tests.common import FlouciCommon

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
LINK = 'https://flouci.com/pay/Fl0uCi-PaYmEnT_42?lang=fr'
MUTE = ('odoo.addons.payment.models.payment_transaction', 'odoo.addons.payment_flouci.models.payment_transaction')


@tagged('post_install', '-at_install')
class TestPaymentTransaction(FlouciCommon):

    def _render(self, tx, response):
        with patch(SEND, return_value=response) as send:
            values = tx.with_context(payment_safe_write=True)._get_specific_rendering_values({})
        return values, send

    def _generated(self):
        return {'result': {'success': True, 'payment_id': self.payment_id, 'link': LINK, 'developer_tracking_id': self.reference}}

    def test_generate_payment_request(self):
        self.flouci.write({'flouci_accept_card': True, 'flouci_session_timeout': 900})
        tx = self._create_transaction('redirect')
        values, send = self._render(tx, self._generated())
        self.assertEqual(send.call_args.args[:2], ('POST', 'generate_payment'))
        body = send.call_args.kwargs['json']
        self.assertEqual(body['amount'], '1111110')
        self.assertEqual(body['developer_tracking_id'], tx.reference)
        self.assertTrue(body['success_link'].endswith(FlouciController._return_url))
        self.assertTrue(body['fail_link'].endswith(FlouciController._return_url))
        self.assertTrue(body['webhook'].endswith(FlouciController._webhook_url))
        self.assertIs(body['accept_card'], True)
        self.assertEqual(body['session_timeout_secs'], 900)
        self.assertEqual(tx.provider_reference, self.payment_id)
        self.assertEqual(values['api_url'], 'https://flouci.com/pay/Fl0uCi-PaYmEnT_42')
        self.assertEqual(values['url_params'], {'lang': 'fr'})

    def test_cards_are_on_by_default(self):
        self.assertTrue(self.env['payment.provider'].new({'code': 'flouci'}).flouci_accept_card)

    def test_optional_settings_are_left_out(self):
        self.flouci.flouci_accept_card = False
        tx = self._create_transaction('redirect')
        _values, send = self._render(tx, self._generated())
        body = send.call_args.kwargs['json']
        self.assertIs(body['accept_card'], False)
        self.assertNotIn('session_timeout_secs', body)

    @mute_logger(*MUTE)
    def test_amount_below_the_flouci_minimum_is_refused(self):
        tx = self._create_transaction('redirect', amount=0.05)
        with patch(SEND) as send:
            values = tx.with_context(payment_safe_write=True)._get_specific_rendering_values({})
        send.assert_not_called()
        self.assertEqual(values, {})
        self.assertEqual(tx.state, 'error')

    @mute_logger(*MUTE)
    def test_refused_request_sets_the_transaction_in_error(self):
        tx = self._create_transaction('redirect')
        with patch(SEND, side_effect=ValidationError('Invalid key')):
            values = tx.with_context(payment_safe_write=True)._get_specific_rendering_values({})
        self.assertEqual(values, {})
        self.assertEqual(tx.state, 'error')

    @mute_logger(*MUTE)
    def test_odd_generate_answer_sets_the_transaction_in_error(self):
        tx = self._create_transaction('redirect')
        values, _send = self._render(tx, {'result': {'success': True}})
        self.assertEqual(values, {})
        self.assertEqual(tx.state, 'error')

    @mute_logger(*MUTE)
    def test_other_currency_is_never_sent_to_flouci(self):
        eur = self.env.ref('base.EUR')
        tx = self._create_transaction('redirect', currency_id=eur.id)
        with patch(SEND) as send:
            values = tx.with_context(payment_safe_write=True)._get_specific_rendering_values({})
        send.assert_not_called()
        self.assertEqual(values, {})
        self.assertEqual(tx.state, 'error')

    @mute_logger(*MUTE)
    def test_odd_amount_text_does_not_crash(self):
        tx = self._tx()
        tx.with_context(payment_safe_write=True)._process(dict(self.payment_data, amount='\u00b2'))
        self.assertEqual(tx.state, 'error')

    def test_redirect_form_keeps_the_link_parameters(self):
        tx = self._create_transaction('redirect')
        with patch(SEND, return_value=self._generated()):
            processing_values = tx._get_processing_values()
        form = self._extract_values_from_html_form(processing_values['redirect_form_html'])
        self.assertEqual(form['action'], 'https://flouci.com/pay/Fl0uCi-PaYmEnT_42')
        self.assertEqual(form['method'], 'get')
        self.assertEqual(form['inputs'], {'lang': 'fr'})

    def _tx(self):
        return self._create_transaction('redirect', provider_reference=self.payment_id)

    def test_successful_payment_confirms_the_transaction(self):
        tx = self._tx()
        tx.with_context(payment_safe_write=True)._process(self.payment_data)
        self.assertEqual(tx.state, 'done')

    def test_amount_given_as_text_is_understood(self):
        tx = self._tx()
        tx.with_context(payment_safe_write=True)._process(dict(self.payment_data, amount='1111110'))
        self.assertEqual(tx.state, 'done')

    def test_pending_payment_keeps_it_pending(self):
        tx = self._tx()
        tx.with_context(payment_safe_write=True)._process(dict(self.payment_data, success=False, status='PENDING'))
        self.assertEqual(tx.state, 'pending')

    def test_success_status_without_success_flag_is_not_confirmed(self):
        tx = self._tx()
        tx.with_context(payment_safe_write=True)._process(dict(self.payment_data, success=False))
        self.assertEqual(tx.state, 'pending')

    def test_expired_payment_cancels_it(self):
        tx = self._tx()
        tx.with_context(payment_safe_write=True)._process(dict(self.payment_data, success=False, status='EXPIRED'))
        self.assertEqual(tx.state, 'cancel')

    @mute_logger(*MUTE)
    def test_failed_payment_sets_an_error(self):
        for status in ('FAILURE', 'SYSTEM_FAILURE'):
            tx = self._create_transaction('redirect', reference=f'fail-{status}', provider_reference=f'p-{status}')
            tx.with_context(payment_safe_write=True)._process(dict(self.payment_data, success=False, status=status, developer_tracking_id=tx.reference))
            self.assertEqual(tx.state, 'error')

    def test_success_after_expiry_cancel_is_confirmed(self):
        tx = self._tx()
        tx.with_context(payment_safe_write=True)._process(dict(self.payment_data, success=False, status='EXPIRED'))
        tx.with_context(payment_safe_write=True)._process(self.payment_data)
        self.assertEqual(tx.state, 'done')

    @mute_logger(*MUTE)
    def test_payment_for_another_order_is_refused(self):
        tx = self._tx()
        tx.with_context(payment_safe_write=True)._process(dict(self.payment_data, developer_tracking_id='SO999'))
        self.assertEqual(tx.state, 'error')

    @mute_logger(*MUTE)
    def test_wrong_amount_stays_refused_when_processed_again(self):
        tx = self._tx()
        wrong = dict(self.payment_data, amount=100)
        tx.with_context(payment_safe_write=True)._process(wrong)
        tx.with_context(payment_safe_write=True)._process(wrong)
        self.assertEqual(tx.state, 'error')

    @mute_logger(*MUTE)
    def test_missing_amount_does_not_crash(self):
        tx = self._tx()
        data = dict(self.payment_data)
        del data['amount']
        tx.with_context(payment_safe_write=True)._process(data)
        tx.with_context(payment_safe_write=True)._process(data)
        self.assertEqual(tx.state, 'error')

    @mute_logger(*MUTE)
    def test_unknown_status_changes_nothing(self):
        tx = self._tx()
        tx.with_context(payment_safe_write=True)._process(dict(self.payment_data, success=False, status='SOMETHING_NEW'))
        self.assertEqual(tx.state, 'draft')
