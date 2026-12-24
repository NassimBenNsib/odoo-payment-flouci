# Changelog

## Unreleased

### Added

- Flouci payment provider for Odoo 16 (`payment_flouci` 16.0.1.0.0).
- Redirect checkout to the Flouci payment page in TND, with the Flouci wallet and, optionally, bank cards.
- Customer return at `/payment/flouci/return` and signed notifications at `/payment/flouci/webhook`. Notifications must carry a valid `X-Flouci-Signature`, and old genuine signatures are accepted because Flouci signs its retries with the original time. Every update reads the payment again from Flouci and checks the reference and the amount.
- Full refunds from Odoo, marked done only when Flouci confirms them.
- Settings for bank cards and the payment lifespan.
