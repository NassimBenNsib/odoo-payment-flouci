import logging

import requests
from werkzeug.urls import url_join

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.const import REPORT_REASONS_MAPPING
from odoo.addons.payment_flouci import const


_logger = logging.getLogger(__name__)

class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(selection_add=[('flouci', "Flouci")], ondelete={'flouci': 'set default'})
    flouci_public_key = fields.Char(
        string="Flouci Public Key",
        help="The \"Jeton public\" of your Flouci app (Accepter en ligne > API). Use the TEST APP "
             "keys in Test Mode.",
        required_if_provider='flouci',
        copy=False,
    )
    flouci_private_key = fields.Char(
        string="Flouci Private Key",
        help="The \"Secret\" of the same Flouci app. It also checks the signature of Flouci's "
             "notifications.",
        required_if_provider='flouci',
        copy=False,
        groups='base.group_system',
    )
    flouci_accept_card = fields.Boolean(
        string="Accept Bank Cards",
        help="Also let customers pay with a bank card on the Flouci page, not only with the "
             "Flouci wallet.",
        default=True,
    )
    flouci_session_timeout = fields.Integer(
        string="Payment Lifespan (seconds)",
        help="How long the customer has to pay on the Flouci page, up to 7200. Leave 0 to use "
             "Flouci's default (1200).",
    )

    _sql_constraints = [(
        'flouci_session_timeout_range',
        'CHECK(flouci_session_timeout >= 0 AND flouci_session_timeout <= 7200)',
        "The Flouci payment lifespan must be between 0 and 7200 seconds.",
    )]

    # === COMPUTE METHODS === #

    def _compute_feature_support_fields(self):
        """Override of `payment` to enable full refunds."""
        super()._compute_feature_support_fields()
        self.filtered(lambda p: p.code == 'flouci').update({'support_refund': 'full_only'})

    # === BUSINESS METHODS === #

    def _get_supported_currencies(self):
        """Override of `payment` to return TND, the only currency Flouci takes."""
        supported_currencies = super()._get_supported_currencies()
        if self.code == 'flouci':
            supported_currencies = supported_currencies.filtered(
                lambda c: c.name in const.SUPPORTED_CURRENCIES
            )
        return supported_currencies

    def _get_default_payment_method_codes(self):
        """Override of `payment` to return the default payment method codes."""
        self.ensure_one()
        if self.code != 'flouci':
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    @api.model
    def _get_compatible_providers(self, *args, is_validation=False, report=None, **kwargs):
        """Override of `payment` to hide Flouci for validation operations: Flouci cannot save
        payment details, so it cannot authorize an amount of zero."""
        providers = super()._get_compatible_providers(
            *args, is_validation=is_validation, report=report, **kwargs
        )
        if is_validation:
            unfiltered_providers = providers
            providers = providers.filtered(lambda p: p.code != 'flouci')
            payment_utils.add_to_report(
                report,
                unfiltered_providers - providers,
                available=False,
                reason=REPORT_REASONS_MAPPING['validation_not_supported'],
            )
        return providers

    # === REQUEST HELPERS === #

    def _flouci_make_request(self, method, endpoint, json=None):
        """Send a request to the Flouci API with the app's key pair.

        Note: self.ensure_one()

        :param str method: The HTTP method of the request.
        :param str endpoint: The endpoint, relative to the API address.
        :param dict json: The JSON body of the request.
        :return: The JSON content of the answer.
        :raise ValidationError: If Flouci cannot be reached or reports an error, even inside a
                                successful answer.
        """
        self.ensure_one()
        url = url_join(const.API_URL, endpoint)
        provider_sudo = self.sudo()
        headers = {
            'Authorization': f'Bearer {provider_sudo.flouci_public_key}:{provider_sudo.flouci_private_key}',
        }
        try:
            response = requests.request(method, url, json=json, headers=headers, timeout=10)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            _logger.exception("Unable to reach Flouci at %s.", url)
            raise ValidationError(_("Could not establish the connection to the payment provider."))
        try:
            content = response.json()
        except ValueError:
            content = None
        if not response.ok:
            error = (
                (self._flouci_error_message(content) if content is not None else None)
                or response.text
                or _("HTTP error %s", response.status_code)
            )
        else:
            error = self._flouci_error_message(content)
        if error:
            raise ValidationError(_("The payment provider rejected the request.\n%s", error))
        return content

    def _flouci_error_message(self, content):
        """Return Flouci's error message from an answer, or None if it reports no error."""
        if not isinstance(content, dict):
            return self.env._("Unexpected answer from Flouci.")
        if isinstance(content.get('detail'), str):
            return content['detail']
        sources = [content]
        if isinstance(content.get('result'), dict):
            sources.append(content['result'])
        for source in sources:
            status = source.get('status')
            if status == 'error' or (isinstance(status, int) and status >= 400):
                message = source.get('message') if isinstance(source.get('message'), str) else None
                code = source.get('code') if isinstance(source.get('code'), str) else None
                if message and code:
                    return f"{message} ({code})"
                return message or code or self.env._("Flouci reported an error (%s).", status)
        return None
