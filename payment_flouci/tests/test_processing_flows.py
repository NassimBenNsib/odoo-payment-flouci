import time
from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_flouci.controllers.main import FlouciController
from odoo.addons.payment_flouci.tests.common import FlouciCommon

SEND = 'odoo.addons.payment.models.payment_provider.PaymentProvider._send_api_request'
CONTROLLER_LOG = 'odoo.addons.payment_flouci.controllers.main'


@tagged('post_install', '-at_install')
class TestProcessingFlows(FlouciCommon, PaymentHttpCommon):

    def _get(self, route, params, signature=None):
        url = self._build_url(route)
        headers = {'X-Flouci-Signature': signature} if signature else {}
        return self.url_open(url, params=params, headers=headers)

    # === Customer return === #

    @mute_logger(CONTROLLER_LOG)
    def test_return_reads_the_payment_again_and_confirms(self):
        tx = self._create_transaction('redirect', provider_reference=self.payment_id)
        with patch(SEND, return_value=self._verify_response()) as send:
            response = self._get(FlouciController._return_url, {'payment_id': self.payment_id})
        self.assertEqual(send.call_args.args[:2], ('GET', f'verify_payment/{self.payment_id}'))
        self._run_processing()
        self.assertEqual(tx.state, 'done')
        self.assertTrue(response.url.endswith('/payment/status'))

    @mute_logger(CONTROLLER_LOG)
    def test_return_with_unknown_payment_makes_no_call(self):
        tx = self._create_transaction('redirect', provider_reference=self.payment_id)
        with patch(SEND) as send:
            response = self._get(FlouciController._return_url, {'payment_id': 'someone-elses'})
        send.assert_not_called()
        self._run_processing()
        self.assertEqual(tx.state, 'draft')
        self.assertEqual(response.status_code, 200)

    @mute_logger(CONTROLLER_LOG)
    def test_return_with_malformed_payment_id_makes_no_call(self):
        with patch(SEND) as send:
            self._get(FlouciController._return_url, {'payment_id': '../../refund_payment'})
        send.assert_not_called()

    @mute_logger(CONTROLLER_LOG)
    def test_return_survives_an_unreachable_flouci(self):
        tx = self._create_transaction('redirect', provider_reference=self.payment_id)
        with patch(SEND, side_effect=ValidationError('down')):
            response = self._get(FlouciController._return_url, {'payment_id': self.payment_id})
        self._run_processing()
        self.assertEqual(tx.state, 'draft')
        self.assertTrue(response.url.endswith('/payment/status'))

    @mute_logger(CONTROLLER_LOG)
    def test_return_survives_an_odd_flouci_answer(self):
        tx = self._create_transaction('redirect', provider_reference=self.payment_id)
        with patch(SEND, return_value={'success': True}):
            response = self._get(FlouciController._return_url, {'payment_id': self.payment_id})
        self._run_processing()
        self.assertEqual(tx.state, 'draft')
        self.assertEqual(response.status_code, 200)

    # === Webhook === #

    @mute_logger(CONTROLLER_LOG)
    def test_signed_webhook_reads_the_payment_and_confirms(self):
        tx = self._create_transaction('redirect', provider_reference=self.payment_id)
        params = {'payment_id': self.payment_id, 'success': 'True'}
        with patch(SEND, return_value=self._verify_response()) as send:
            response = self._get(FlouciController._webhook_url, params, self._sign(self.payment_id))
        self.assertEqual(response.status_code, 200)
        send.assert_called_once()
        self._run_processing()
        self.assertEqual(tx.state, 'done')

    @mute_logger(CONTROLLER_LOG)
    def test_webhook_with_bad_signature_is_refused(self):
        tx = self._create_transaction('redirect', provider_reference=self.payment_id)
        params = {'payment_id': self.payment_id, 'success': 'True'}
        for signature in (
            None,
            self._sign(self.payment_id, key='another-key'),
            self._sign(self.payment_id, success='False'),
            't=abc,v1=zz',
            't=\u00b2,v1=' + 'a' * 64,
            't=' + '9' * 5000 + ',v1=' + 'a' * 64,
        ):
            with patch(SEND) as send:
                response = self._get(FlouciController._webhook_url, params, signature)
            self.assertEqual(response.status_code, 401, signature)
            send.assert_not_called()
        self._run_processing()
        self.assertEqual(tx.state, 'draft')

    @mute_logger(CONTROLLER_LOG)
    def test_webhook_without_success_is_refused(self):
        self._create_transaction('redirect', provider_reference=self.payment_id)
        with patch(SEND) as send:
            response = self._get(FlouciController._webhook_url, {'payment_id': self.payment_id}, self._sign(self.payment_id))
        self.assertEqual(response.status_code, 401)
        send.assert_not_called()

    @mute_logger(CONTROLLER_LOG)
    def test_retry_of_an_old_genuine_notification_is_still_handled(self):
        # Flouci retries a failed delivery with its original signature. The signature is genuine
        # and the payment is read again from Flouci, so an old one must not be refused.
        tx = self._create_transaction('redirect', provider_reference=self.payment_id)
        params = {'payment_id': self.payment_id, 'success': 'True'}
        old = self._sign(self.payment_id, timestamp=int(time.time()) - 3600)
        with patch(SEND, return_value=self._verify_response()):
            response = self._get(FlouciController._webhook_url, params, old)
        self.assertEqual(response.status_code, 200)
        self._run_processing()
        self.assertEqual(tx.state, 'done')

    @mute_logger(CONTROLLER_LOG)
    def test_flouci_error_status_on_verify_leaves_the_transaction(self):
        tx = self._create_transaction('redirect', provider_reference=self.payment_id)
        with patch(SEND, side_effect=ValidationError('The payment provider rejected the request.\nNot found')):
            response = self._get(FlouciController._return_url, {'payment_id': self.payment_id})
        self.assertEqual(response.status_code, 200)
        self._run_processing()
        self.assertEqual(tx.state, 'draft')

    @mute_logger(CONTROLLER_LOG)
    def test_webhook_for_unknown_payment_is_acknowledged(self):
        params = {'payment_id': 'someone-elses', 'success': 'True'}
        with patch(SEND) as send:
            response = self._get(FlouciController._webhook_url, params, self._sign('someone-elses'))
        self.assertEqual(response.status_code, 200)
        send.assert_not_called()

    @mute_logger(CONTROLLER_LOG)
    def test_webhook_asks_flouci_to_retry_when_the_api_fails(self):
        tx = self._create_transaction('redirect', provider_reference=self.payment_id)
        params = {'payment_id': self.payment_id, 'success': 'True'}
        with patch(SEND, side_effect=ValidationError('rate limited')):
            response = self._get(FlouciController._webhook_url, params, self._sign(self.payment_id))
        self.assertEqual(response.status_code, 500)
        self._run_processing()
        self.assertEqual(tx.state, 'draft')
