import logging
import re
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from werkzeug.urls import url_join

from odoo import _, models
from odoo.exceptions import ValidationError

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment_flouci import const
from odoo.addons.payment_flouci.controllers.main import FlouciController


_logger = logging.getLogger(__name__)


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    def _get_specific_rendering_values(self, processing_values):
        """Override of `payment` to create the payment at Flouci and send the customer to its
        payment page.

        Note: self.ensure_one() from `_get_processing_values`
        """
        res = super()._get_specific_rendering_values(processing_values)
        if self.provider_code != 'flouci':
            return res

        provider = self.provider_id
        if self.currency_id.name not in const.SUPPORTED_CURRENCIES:
            self._set_error(_("Flouci only takes payments in TND."))
            return {}
        millimes = payment_utils.to_minor_currency_units(self.amount, self.currency_id)
        if millimes < const.MIN_AMOUNT_MILLIMES:
            self._set_error(_("Flouci only takes payments of 0.100 TND or more."))
            return {}
        if len(self.reference) > const.MAX_TRACKING_ID_LENGTH:
            self._set_error(_("The payment reference is too long for Flouci."))
            return {}

        base_url = provider.get_base_url()
        return_url = url_join(base_url, FlouciController._return_url)
        payload = {
            'amount': str(millimes),
            'success_link': return_url,
            'fail_link': return_url,
            'developer_tracking_id': self.reference,
            'webhook': url_join(base_url, FlouciController._webhook_url),
            'accept_card': bool(provider.flouci_accept_card),
        }
        if provider.flouci_session_timeout:
            payload['session_timeout_secs'] = provider.flouci_session_timeout

        try:
            content = self.provider_id._flouci_make_request('POST', 'generate_payment', json=payload)
        except ValidationError as error:
            self._set_error(str(error))
            return {}

        result = content.get('result') if isinstance(content, dict) else None
        link = result.get('link') if isinstance(result, dict) else None
        payment_id = result.get('payment_id') if isinstance(result, dict) else None
        if not (isinstance(link, str) and isinstance(payment_id, str) and payment_id):
            self._set_error(_("Flouci did not return a payment page."))
            return {}

        self.provider_reference = payment_id
        # The redirect form is a GET form, which drops the query string of its action: pass the
        # parameters as hidden inputs instead.
        pay_url = urlsplit(link)
        return {
            'api_url': urlunsplit((pay_url.scheme, pay_url.netloc, pay_url.path, '', '')),
            'url_params': dict(parse_qsl(pay_url.query)),
        }

    def _flouci_fetch_payment(self):
        """Read the payment again from Flouci.

        :return: Flouci's payment, with its `success` flag and `payment_id` added.
        :rtype: dict
        :raise ValidationError: If Flouci cannot be reached or reports an error.
        """
        self.ensure_one()
        content = self.provider_id._flouci_make_request('GET', f'verify_payment/{self.provider_reference}')
        result = content.get('result') if isinstance(content, dict) else None
        if not isinstance(result, dict):
            raise ValidationError(_("Unexpected answer from Flouci."))
        return {**result, 'success': content.get('success') is True, 'payment_id': self.provider_reference}

    @staticmethod
    def _flouci_millimes(value):
        """Return an amount Flouci gave in millimes as an int, or None."""
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str) and re.fullmatch(r'[0-9]{1,15}', value.strip()):
            return int(value.strip())
        return None

    def _process_notification_data(self, notification_data):
        """Override of `payment` to update the transaction from the Flouci payment.

        Note: the caller found this transaction from the payment id it created, and passes the
        payment as Flouci itself returned it.
        """
        super()._process_notification_data(notification_data)
        if self.provider_code != 'flouci':
            return
        payment_data = notification_data

        if payment_data.get('developer_tracking_id') != self.reference:
            _logger.warning(
                "Flouci payment %s does not belong to transaction %s.",
                self.provider_reference, self.reference,
            )
            self._set_error(_("The Flouci payment belongs to another order."))
            return

        # Odoo 18 does not check the amount itself: check it on every update, so that no call
        # can confirm a payment of another amount.
        millimes = self._flouci_millimes(payment_data.get('amount'))
        if (
            self.currency_id.name != 'TND'
            or millimes is None
            or millimes != payment_utils.to_minor_currency_units(self.amount, self.currency_id)
        ):
            self._set_error(_("The Flouci payment does not match the amount of the transaction."))
            return

        status = str(payment_data.get('status') or '').upper()
        if status in const.PAYMENT_STATUS_MAPPING['done']:
            if payment_data.get('success') is True:
                # A transaction can be cancelled on expiry just before Flouci completes the
                # payment: the customer has paid, so confirm it anyway.
                self._set_done(extra_allowed_states=('cancel',))
            else:
                self._set_pending()
        elif status in const.PAYMENT_STATUS_MAPPING['pending']:
            self._set_pending()
        elif status in const.PAYMENT_STATUS_MAPPING['cancel']:
            self._set_canceled(_("The Flouci payment expired before it was paid."))
        elif status in const.PAYMENT_STATUS_MAPPING['error']:
            self._set_error(_("Flouci refused the payment (status %s).", status))
        else:
            _logger.warning(
                "Received Flouci payment with unknown status %r for transaction %s.",
                status, self.reference,
            )

    def _send_refund_request(self, amount_to_refund=None):
        """Override of `payment` to ask Flouci for a refund, which is always of the full amount."""
        refund_tx = super()._send_refund_request(amount_to_refund=amount_to_refund)
        if self.provider_code != 'flouci':
            return refund_tx

        if self.currency_id.compare_amounts(-refund_tx.amount, self.amount) != 0:
            refund_tx._set_error(_("Flouci only refunds the full amount of a payment."))
            return refund_tx

        refund_tx.provider_reference = self.provider_reference
        try:
            content = self.provider_id._flouci_make_request(
                'POST', 'refund_payment', json={'payment_id': self.provider_reference},
            )
        except ValidationError as error:
            refund_tx._set_error(str(error))
            return refund_tx
        # Only an explicit success means the money goes back to the customer.
        result = content.get('result') if isinstance(content, dict) else None
        if content.get('success') is True or (isinstance(result, dict) and result.get('success') is True):
            refund_tx._set_done()
            return refund_tx
        message = self.provider_id._flouci_error_message(content) if isinstance(content, dict) else None
        if not message and isinstance(result, dict):
            message = result.get('message') or result.get('status')
        refund_tx._set_error(_("Flouci did not confirm the refund: %s", message or _("no confirmation in the answer")))
        return refund_tx
