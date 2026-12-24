# Flouci API v2: https://docs.flouci.com. Test and live payments share this address: the key pair
# decides which one a payment is.
API_URL = 'https://developers.flouci.com/api/v2/'

SUPPORTED_CURRENCIES = ('TND',)

DEFAULT_PAYMENT_METHOD_CODES = {'flouci'}

# Flouci refuses payments below 100 millimes (0.100 TND).
MIN_AMOUNT_MILLIMES = 100

# Flouci limits developer_tracking_id, where Odoo sends the transaction reference.
MAX_TRACKING_ID_LENGTH = 50

MAX_SESSION_TIMEOUT_SECS = 7200

# Payment ids Flouci sends on the return URL and the webhook. Anything else is ignored before it
# reaches the API.
PAYMENT_ID_PATTERN = r'^[A-Za-z0-9_-]{1,100}$'

# Signatures older than this, in seconds, are logged. They are still accepted: Flouci retries with
# the original signature, and every notification is checked again with the Flouci API.
SIGNATURE_TOLERANCE_SECS = 300

PAYMENT_STATUS_MAPPING = {
    'done': ('SUCCESS',),
    'pending': ('PENDING', 'PREAUTH_SUCCESS'),
    'cancel': ('EXPIRED',),
    'error': ('FAILURE', 'SYSTEM_FAILURE'),
}
