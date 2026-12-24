import hashlib
import hmac
import time

from odoo.addons.payment.tests.common import PaymentCommon


class FlouciCommon(PaymentCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Run the real `_process`: these tests check how Flouci payments update transactions.
        cls.enable_process_patcher = False

        cls.currency = cls.env.ref('base.TND')
        cls.currency.active = True
        cls.flouci = cls._prepare_provider('flouci', update_values={
            'flouci_public_key': 'test-public-key',
            'flouci_private_key': 'test-private-key',
        })
        cls.provider = cls.flouci
        cls.payment_id = 'Fl0uCi-PaYmEnT_42'

        # PaymentCommon pays 1111.11, which is 1111110 millimes at Flouci.
        cls.payment_data = {
            'payment_id': cls.payment_id,
            'success': True,
            'status': 'SUCCESS',
            'amount': 1111110,
            'developer_tracking_id': cls.reference,
        }

    @staticmethod
    def _sign(payment_id, success='True', key='test-private-key', timestamp=None):
        timestamp = int(time.time()) if timestamp is None else timestamp
        message = f'{timestamp}.payment_id={payment_id}&success={success}'
        digest = hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()
        return f't={timestamp},v1={digest}'

    def _verify_response(self, **overrides):
        """Flouci's verify_payment answer for self.payment_data."""
        result = {key: value for key, value in self.payment_data.items() if key not in ('success', 'payment_id')}
        result.update(overrides.pop('result', {}))
        return {'success': overrides.pop('success', True), 'result': result}
