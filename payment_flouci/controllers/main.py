import hashlib
import hmac
import re
import time

from odoo import http
from odoo.exceptions import ValidationError
from odoo.http import request

from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_flouci import const


_logger = get_payment_logger(__name__)


class FlouciController(http.Controller):
    _return_url = '/payment/flouci/return'
    _webhook_url = '/payment/flouci/webhook'

    @staticmethod
    def _find_transaction(payment_id):
        """Return the Flouci transaction Odoo created for this payment id, or an empty recordset.

        Nothing else in the request is used to find it, so a payment id Odoo did not create
        leads nowhere.
        """
        tx_model = request.env['payment.transaction'].sudo()
        if not (isinstance(payment_id, str) and re.fullmatch(const.PAYMENT_ID_PATTERN, payment_id)):
            return tx_model
        return tx_model.search([
            ('provider_code', '=', 'flouci'),
            ('provider_reference', '=', payment_id),
            ('operation', '!=', 'refund'),
        ], limit=1)

    @staticmethod
    def _update(tx_sudo):
        """Read the payment again from Flouci and update the transaction.

        :raise ValidationError: If Flouci cannot be reached or reports an error.
        """
        tx_sudo._process('flouci', tx_sudo._flouci_fetch_payment())

    @http.route(_return_url, type='http', methods=['GET'], auth='public', csrf=False, save_session=False)
    def flouci_return(self, payment_id=None, **_kwargs):
        """Update the transaction when Flouci sends the customer back, then show its status."""
        tx_sudo = self._find_transaction(payment_id)
        if tx_sudo:
            try:
                self._update(tx_sudo)
            except ValidationError:
                _logger.exception("Could not update transaction %s from Flouci.", tx_sudo.reference)
        else:
            _logger.warning("A customer came back from Flouci with a payment that matches no transaction.")
        return request.redirect('/payment/status')

    @http.route(_webhook_url, type='http', methods=['GET'], auth='public', csrf=False, save_session=False)
    def flouci_webhook(self, payment_id=None, success=None, **_kwargs):
        """Update the transaction when Flouci notifies a payment.

        The notification must carry a valid X-Flouci-Signature, made with the private key of the
        provider's app, and the payment is read again from Flouci before anything changes. An old
        signature is accepted, because Flouci signs its retries with the original time.

        :return: 200 when handled, 401 for a bad signature, 500 to make Flouci retry.
        """
        tx_sudo = self._find_transaction(payment_id)
        if not tx_sudo:
            _logger.warning("Received a Flouci notification that matches no transaction.")
            return request.make_json_response('')

        signature = request.httprequest.headers.get('X-Flouci-Signature')
        if not self._verify_signature(signature, payment_id, success, tx_sudo.provider_id.flouci_private_key):
            _logger.warning("Refused a Flouci notification with a bad signature for %s.", tx_sudo.reference)
            return request.make_json_response({'error': 'invalid signature'}, status=401)

        try:
            self._update(tx_sudo)
        except ValidationError:
            _logger.exception("Could not update transaction %s from Flouci.", tx_sudo.reference)
            return request.make_json_response({'error': 'temporary failure'}, status=500)
        return request.make_json_response('')

    @staticmethod
    def _verify_signature(header, payment_id, success, private_key, now=None):
        """Check Flouci's signature of a version 1 notification.

        The header is "t=<unix time>,v1=<hex>", where v1 is
        HMAC-SHA256(private key, "<t>.payment_id=<id>&success=<success>").
        """
        if not (header and private_key and isinstance(success, str)):
            return False
        parts = {}
        for item in header.split(','):
            key, sep, value = item.partition('=')
            if sep:
                parts[key.strip()] = value.strip()
        timestamp, received = parts.get('t', ''), parts.get('v1', '')
        if not re.fullmatch(r'[0-9]{1,12}', timestamp) or not re.fullmatch(r'[0-9a-fA-F]{64}', received):
            return False
        message = f'{timestamp}.payment_id={payment_id}&success={success}'
        expected = hmac.new(private_key.encode(), message.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, received.lower()):
            return False
        # Flouci retries a failed delivery with its original signature, so an old but genuine
        # signature is accepted. A replay can't do harm: the payment is read again from Flouci.
        now = time.time() if now is None else now
        if abs(now - int(timestamp)) > const.SIGNATURE_TOLERANCE_SECS:
            _logger.info("Accepted a Flouci notification signed %d seconds ago.", now - int(timestamp))
        return True
