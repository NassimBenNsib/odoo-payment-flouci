import re
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from odoo import models
from odoo.exceptions import ValidationError
from odoo.tools import urls

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_flouci import const
from odoo.addons.payment_flouci.controllers.main import FlouciController


_logger = get_payment_logger(__name__)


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
            self._set_error(self.env._("Flouci only takes payments in TND."))
            return {}
        millimes = payment_utils.to_minor_currency_units(self.amount, self.currency_id)
        if millimes < const.MIN_AMOUNT_MILLIMES:
            self._set_error(self.env._("Flouci only takes payments of 0.100 TND or more."))
            return {}
        if len(self.reference) > const.MAX_TRACKING_ID_LENGTH:
            self._set_error(self.env._("The payment reference is too long for Flouci."))
            return {}

        base_url = provider.get_base_url()
        return_url = urls.urljoin(base_url, FlouciController._return_url)
        payload = {
            'amount': str(millimes),
            'success_link': return_url,
            'fail_link': return_url,
            'developer_tracking_id': self.reference,
            'webhook': urls.urljoin(base_url, FlouciController._webhook_url),
            'accept_card': bool(provider.flouci_accept_card),
        }
        if provider.flouci_session_timeout:
            payload['session_timeout_secs'] = provider.flouci_session_timeout

        try:
            content = self._send_api_request('POST', 'generate_payment', json=payload)
        except ValidationError as error:
            self._set_error(str(error))
            return {}

        result = content.get('result') if isinstance(content, dict) else None
        link = result.get('link') if isinstance(result, dict) else None
        payment_id = result.get('payment_id') if isinstance(result, dict) else None
        if not (isinstance(link, str) and isinstance(payment_id, str) and payment_id):
            self._set_error(self.env._("Flouci did not return a payment page."))
            return {}

        self.provider_reference = payment_id
        # A GET form drops the query string of its action: pass the parameters as hidden inputs.
        pay_url = urlsplit(link)
        return {
            'api_url': urlunsplit((pay_url.scheme, pay_url.netloc, pay_url.path, '', '')),
            'http_method': 'get',
            'url_params': dict(parse_qsl(pay_url.query)),
        }

    def _flouci_fetch_payment(self):
        """Read the payment again from Flouci.

        :return: Flouci's payment, with its `success` flag and `payment_id` added.
        :rtype: dict
        :raise ValidationError: If Flouci cannot be reached or reports an error.
        """
        self.ensure_one()
        content = self._send_api_request('GET', f'verify_payment/{self.provider_reference}')
        result = content.get('result') if isinstance(content, dict) else None
        if not isinstance(result, dict):
            raise ValidationError(self.env._("Unexpected answer from Flouci."))
        return {**result, 'success': content.get('success') is True, 'payment_id': self.provider_reference}

    def _extract_reference(self, provider_code, payment_data):
        """Override of `payment` to read the reference Odoo sent as the tracking id."""
        if provider_code != 'flouci':
            return super()._extract_reference(provider_code, payment_data)
        return payment_data.get('developer_tracking_id')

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

    def _extract_amount_data(self, payment_data):
        """Override of `payment` to read the amount, which Flouci gives in millimes."""
        if self.provider_code != 'flouci':
            return super()._extract_amount_data(payment_data)
        if self.operation == 'refund':
            return None  # Flouci refunds only the full amount, checked before asking for it.
        millimes = self._flouci_millimes(payment_data.get('amount'))
        return {
            'amount': millimes / 1000 if millimes is not None else None,
            'currency_code': 'TND',
            'precision_digits': 3,
        }

    def _apply_updates(self, payment_data):
        """Override of `payment` to update the transaction from the Flouci payment."""
        if self.provider_code != 'flouci':
            return super()._apply_updates(payment_data)

        if self.operation == 'refund':
            self._flouci_apply_refund(payment_data)
            return

        if payment_data.get('developer_tracking_id') != self.reference:
            _logger.warning(
                "Flouci payment %s does not belong to transaction %s.",
                self.provider_reference, self.reference,
            )
            self._set_error(self.env._("The Flouci payment belongs to another order."))
            return

        # `_process` checks the amount only when it first goes wrong: a transaction already in
        # error goes through to here. Check again, so that no call can confirm it.
        millimes = self._flouci_millimes(payment_data.get('amount'))
        if (
            self.currency_id.name != 'TND'
            or millimes is None
            or millimes != payment_utils.to_minor_currency_units(self.amount, self.currency_id)
        ):
            self._set_error(self.env._("The Flouci payment does not match the amount of the transaction."))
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
            self._set_canceled(self.env._("The Flouci payment expired before it was paid."))
        elif status in const.PAYMENT_STATUS_MAPPING['error']:
            self._set_error(self.env._("Flouci refused the payment (status %s).", status))
        else:
            _logger.warning(
                "Received Flouci payment with unknown status %r for transaction %s.",
                status, self.reference,
            )

    def _send_refund_request(self):
        """Override of `payment` to ask Flouci for a refund, which is always of the full amount.

        :raise ValidationError: If the refund is partial or Flouci cannot be reached.
        """
        if self.provider_code != 'flouci':
            return super()._send_refund_request()

        source_tx = self.source_transaction_id
        if self.currency_id.compare_amounts(-self.amount, source_tx.amount) != 0:
            raise ValidationError(self.env._("Flouci only refunds the full amount of a payment."))

        content = self._send_api_request('POST', 'refund_payment', json={'payment_id': source_tx.provider_reference})
        # Only an explicit success means the money goes back to the customer.
        result = content.get('result') if isinstance(content, dict) else None
        confirmed = content.get('success') is True or (isinstance(result, dict) and result.get('success') is True)
        message = None
        if not confirmed:
            message = self.provider_id._flouci_error_message(content) if isinstance(content, dict) else None
            if not message and isinstance(result, dict):
                message = result.get('message') or result.get('status')
        self._record({
            'refund_confirmed': confirmed,
            'message': message if isinstance(message, str) else None,
            'payment_id': source_tx.provider_reference,
        })

    def _flouci_apply_refund(self, payment_data):
        """Update a refund transaction from the answer Flouci gave to the refund request."""
        self.provider_reference = payment_data.get('payment_id') or self.source_transaction_id.provider_reference
        if payment_data.get('refund_confirmed') is True:
            self._set_done()
            return
        self._set_error(self.env._(
            "Flouci did not confirm the refund: %s",
            payment_data.get('message') or self.env._("no confirmation in the answer"),
        ))
