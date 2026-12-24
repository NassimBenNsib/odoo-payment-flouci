# Changelog

## Unreleased

### Added

- Flouci payment provider for Odoo 19 (`payment_flouci` 19.0.1.0.0).
- Redirect checkout to the Flouci payment page in TND, with the Flouci wallet and, optionally, bank cards.
- Customer return at `/payment/flouci/return` and signed notifications at `/payment/flouci/webhook`. Notifications must carry a valid `X-Flouci-Signature` no older than 5 minutes. Every update reads the payment again from Flouci and checks the reference and the amount.
- Full refunds from the Odoo payment transaction.
- Settings for bank cards and the payment lifespan.
