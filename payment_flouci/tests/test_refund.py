from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment_flouci.tests.common import FlouciCommon

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'


@tagged('post_install', '-at_install')
class TestRefund(FlouciCommon):

    def _paid_tx(self):
        tx = self._create_transaction('redirect', state='done', provider_reference=self.payment_id)
        return tx

    def test_refund_asks_flouci_for_the_full_amount(self):
        tx = self._paid_tx()
        with patch(SEND, return_value={'success': True, 'result': {'success': True}}) as send:
            tx.action_refund()
        self._run_processing()
        self.assertEqual(send.call_args.args[:2], ('POST', 'refund_payment'))
        self.assertEqual(send.call_args.kwargs['json'], {'payment_id': self.payment_id})
        refund = tx.child_transaction_ids
        self.assertEqual(refund.operation, 'refund')
        self.assertEqual(refund.state, 'done')

    @mute_logger('odoo.addons.payment.models.payment_transaction')
    def test_refused_refund_shows_the_error(self):
        tx = self._paid_tx()
        with patch(SEND, side_effect=ValidationError('REFUND_NOT_ALLOWED')):
            tx.action_refund()
        self._run_processing()
        self.assertEqual(tx.child_transaction_ids.state, 'error')

    @mute_logger('odoo.addons.payment.models.payment_transaction')
    def test_partial_refund_is_refused_without_calling_flouci(self):
        tx = self._paid_tx()
        with patch(SEND) as send:
            tx.action_refund(amount_to_refund=10.0)
        send.assert_not_called()
        self.assertEqual(tx.child_transaction_ids.state, 'error')

    @mute_logger('odoo.addons.payment.models.payment_transaction', 'odoo.addons.payment_flouci.models.payment_transaction')
    def test_refund_flouci_does_not_confirm_is_not_done(self):
        for answer in (
            {'success': False, 'result': {'status': 'REFUND_NOT_ALLOWED', 'message': 'Refund not allowed'}},
            {'result': {'status': 'REFUND_NOT_ALLOWED'}},
            {},
        ):
            tx = self._create_transaction('redirect', reference=f'R{len(answer)}-{id(answer)}'[:20], state='done', provider_reference=self.payment_id)
            with patch(SEND, return_value=answer):
                tx.action_refund()
            self._run_processing()
            self.assertEqual(tx.child_transaction_ids.state, 'error', answer)
