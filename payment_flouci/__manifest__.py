{
    'name': "Payment Provider: Flouci",
    'version': '18.0.1.0.0',
    'category': 'Accounting/Payment Providers',
    'sequence': 350,
    'summary': "Take payments in Tunisia with Flouci: the Flouci wallet and bank cards, in TND.",
    'description': " ",  # Non-empty string to avoid loading the README file.
    'author': "Nassim Ben Nsib",
    'website': "https://github.com/NassimBenNsib/odoo-payment-flouci",
    'depends': ['payment'],
    'data': [
        'views/payment_flouci_templates.xml',
        'views/payment_provider_views.xml',

        'data/payment_method_data.xml',
        'data/payment_provider_data.xml',
    ],
    'images': ['static/description/banner.png'],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
