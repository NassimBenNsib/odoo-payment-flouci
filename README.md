<p align="center"><img src="assets/banner.png" alt="odoo-payment-flouci" width="100%"></p>

# odoo-payment-flouci

[![CI](https://github.com/NassimBenNsib/odoo-payment-flouci/actions/workflows/ci.yml/badge.svg)](https://github.com/NassimBenNsib/odoo-payment-flouci/actions/workflows/ci.yml)
![Odoo 19](https://img.shields.io/badge/Odoo-19.0-714B67)
![License LGPL-3](https://img.shields.io/badge/license-LGPL--3-blue)

A [Flouci](https://flouci.com) payment provider for **Odoo 19**. Your customers pay in Tunisian dinars with their Flouci wallet or a bank card. They can pay in the eCommerce shop, from a quotation or sales order in the customer portal, or from a payment link on an invoice.

The module is called `payment_flouci`. It works like the payment providers that ship with Odoo. The customer goes to the Flouci payment page and comes back to Odoo. Odoo confirms the order only after reading the payment again from Flouci.

> This is an unofficial community module. It is not made or supported by Flouci or by Odoo S.A.

## Odoo versions

Each Odoo version has its own branch. Use the one that matches your Odoo:

| Odoo | Branch | Module version |
| --- | --- | --- |
| 20.0 | [`20.0`](https://github.com/NassimBenNsib/odoo-payment-flouci/tree/20.0) | 20.0.1.0.0 |
| 19.0 | [`19.0`](https://github.com/NassimBenNsib/odoo-payment-flouci/tree/19.0) (also `main`) | 19.0.1.0.0 |
| 18.0 | [`18.0`](https://github.com/NassimBenNsib/odoo-payment-flouci/tree/18.0) | 18.0.1.0.0 |
| 17.0 | [`17.0`](https://github.com/NassimBenNsib/odoo-payment-flouci/tree/17.0) | 17.0.1.0.0 |
| 16.0 | [`16.0`](https://github.com/NassimBenNsib/odoo-payment-flouci/tree/16.0) | 16.0.1.0.0 |

This is the `main` branch, which holds the Odoo 19 version.

## What it does

- **Redirect checkout.** Odoo creates the payment at Flouci and sends the customer to Flouci's page. Flouci brings the customer back to the Odoo payment status page.
- **Signed webhook.** Flouci notifies Odoo when a payment finishes, so the order is confirmed even if the customer closes the tab before coming back. Odoo accepts the notification only if Flouci signed it with your private key.
- **Full refunds.** With Invoicing installed, the **Refund** button on a Flouci payment asks Flouci to refund it.
- **TND.** Amounts go to Flouci in millimes, rounded exactly to the millime. The minimum is 0.100 TND.
- **Settings.** You can turn bank cards on or off (they are on by default) and set how long the payment page stays open.

## How a payment is checked

Odoo trusts nothing that arrives with the customer or the notification except a payment id, and only one it saved itself:

1. The payment id must belong to a transaction this Odoo created with Flouci. Any other id is ignored without a call to Flouci.
2. A notification must carry a valid `X-Flouci-Signature`, an HMAC-SHA256 made with your private key. A forged notification gets `401` and changes nothing. An old signature is accepted, because Flouci signs its retries with the original time. Replaying a genuine notification does no harm: Odoo only reads the payment from Flouci again.
3. Odoo reads the payment again from Flouci with your keys. It confirms the order only for a successful payment with **this transaction's reference** and **the same amount**. A payment with another reference or amount puts the transaction in error, and it can never be confirmed.

These checks run on every call. Someone who copies the return link, reloads it, or sends Odoo another payment's id cannot confirm an order.

| Notification | Odoo answers | Effect |
| --- | --- | --- |
| Valid signature, payment checked | `200` | The transaction is updated |
| Payment id unknown to Odoo | `200` | Nothing changes |
| Signature missing or wrong | `401` | Nothing changes |
| Flouci unreachable, rate-limited or erroring | `500` | Nothing changes, and Flouci tries again later |

## Install

1. Take the branch for your Odoo version (see above) and copy its `payment_flouci` folder into your Odoo addons path. If you use Odoo.sh, add this repository as a submodule.
2. Restart Odoo, open **Apps**, click **Update Apps List**, search for *Flouci* and install **Payment Provider: Flouci**.

The module depends only on `payment`. Install **eCommerce**, **Sales** or **Invoicing** as well, depending on where your customers will pay.

## Set it up

1. In the Flouci dashboard, open **Accepter en ligne → API** and copy the **Jeton public** (public key) and the **Secret** (private key) of an app.
2. In Odoo, go to **Accounting / Website › Configuration › Payment Providers** and open **Flouci**.
3. Paste both keys.
4. Set **State** to **Test Mode** with the keys of your Flouci **TEST APP**, or to **Enabled** with the keys of your production app. Then publish the provider.
5. Make sure the **TND** currency is active in Odoo. Flouci only shows up for TND.

Flouci has a single API address for test and live payments, so the key pair decides which one a payment is. Odoo's state does not switch it. Use the TEST APP keys in Test Mode.

Flouci must be able to reach your Odoo over the internet. Odoo builds both URLs from `web.base.url`, so check that it is your public `https://` address:

```
https://your-odoo.example.com/payment/flouci/return    (customer return)
https://your-odoo.example.com/payment/flouci/webhook   (notifications)
```

There is nothing to copy into Flouci: Odoo sends these URLs with every payment.

### Options

| Field | What it does |
| --- | --- |
| Accept Bank Cards | Lets customers pay with a bank card as well as the Flouci wallet. On by default. |
| Payment Lifespan (seconds) | How long the customer has to pay, up to 7200. Leave `0` to use Flouci's default (1200). |

## Refunds

Refunds need the **Invoicing** app. Open the customer payment made with Flouci (for example from the invoice's **Payments**) and click **Refund**. Odoo asks Flouci to refund the **full amount**, because Flouci has no partial refunds. A partial refund is refused before Flouci is called.

Flouci refunds are an exclusive feature that may have to be turned on for your account. Odoo marks a refund as done only when Flouci answers that it succeeded. Any other answer, for example `REFUND_NOT_ALLOWED`, puts the refund transaction in error with Flouci's message.

## Try it with the TEST APP

Test payments are kept by Flouci for 20 minutes and can be seen only through the API, not in the dashboard. Test cards:

| Card | Number | Expiry | CVV | Result |
| --- | --- | --- | --- | --- |
| Visa | 4509 2111 1111 1119 | 12/26 | 748 | Succeeds |
| MasterCard | 5440 2127 1111 1110 | 12/26 | 665 | Succeeds |
| MasterCard | 5471 2511 1111 1116 | 11/23 | 858 | Fails |

## What it does not do

- **Partial refunds.** Flouci only refunds full payments.
- **Saved cards, manual capture and zero-amount checks.** The module doesn't use them, so Odoo hides Flouci wherever they are needed, for example when a customer adds a payment method in the portal.
- **Other currencies.** Flouci takes TND only.
- **Polling.** Odoo checks a payment when the customer comes back or when Flouci notifies it, and never loops on Flouci, which rate-limits lookups. A payment the customer abandons stays as it is, usually *draft*, until Flouci reports it.

If Flouci reports a success after an expiry or a failure, Odoo still confirms the order, because the customer has paid.

## Uninstall

Uninstalling the module deletes the Flouci provider if it has no transactions. If it has some, Odoo keeps the provider and its transactions, disabled. Installing the module again then creates a new Flouci provider, so delete or archive the old one.

## Development

The tests run in Odoo 19 and PostgreSQL 16 with Docker, the same way CI runs them:

```sh
docker compose -f tools/docker-compose.test.yml run --rm odoo
docker compose -f tools/docker-compose.test.yml down -v
```

The tests mock the Flouci API, so they need no account and no network. Run `down -v` between runs: a database that is still up keeps the module installed, and Odoo then runs no tests.

## License

[LGPL-3.0](LICENSE), like Odoo's own payment providers.

Flouci is a trademark of its owner, and Odoo is a trademark of Odoo S.A. Their names and logos are used here only to say what this module works with.
