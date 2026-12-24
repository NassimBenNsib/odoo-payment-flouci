from odoo.addons.payment import reset_payment_provider, setup_provider

from . import controllers, models


def post_init_hook(cr, registry):
    setup_provider(cr, registry, 'flouci')


def uninstall_hook(cr, registry):
    reset_payment_provider(cr, registry, 'flouci')
