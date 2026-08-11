# Payments, Refunds, Payouts, and Ledger API v2

The financial boundary is mounted at `/api/v2/payments/`. Clients create payment
intents, while authenticated provider webhooks are the only path that confirms
money movement and creates ledger entries.

## Financial lifecycle

```text
invoice: pending -> paid | failed | expired
                         -> partially_refunded -> refunded
refund:  pending -> succeeded | failed
payout:  pending -> paid | failed
```

- The server calculates invoice amounts from the immutable booking price snapshot.
- A downpayment is 20 percent of the snapshot. The final payment is the remaining
  balance and is unavailable until the downpayment is paid.
- A provider callback must match the random internal payment reference, provider
  invoice ID, expected amount, payment type, and current booking state.
- Replayed callbacks are safe. Unique provider IDs and one ledger entry per
  payment or refund prevent duplicate financial records.
- A payout cannot be created while a refund is pending or completed. Once a payout
  exists, refunds require manual reconciliation rather than an unsafe automatic
  reversal.

## Payout calculation

The artist payout is calculated only on the server:

```text
(downpayment net + final-payment net) - 5% platform fee - PHP 10 payout fee
```

The input payment net amounts already exclude their payment-channel fees. The
payout provider receives the payment's idempotency key and random reference, so a
retry cannot intentionally create a second payout. The booking becomes completed
only after a successful payout callback.

## Refund controls

The public v2 refund command is superuser-only and requires an `Idempotency-Key`
header of at most 64 characters. The command validates the paid balance, includes
pending refunds in that balance, and stores the command before contacting the
provider. Provider callbacks identify the stored refund UUID in metadata and must
match its exact amount.

Booking cancellation and dispute-admin refunds use this same command path. They
no longer mark a payment refunded merely because the provider accepted a request;
only the authenticated success callback updates payment state and creates the
refund ledger entry. Late-cancellation artist compensation is likewise stored as
an idempotent pending payout before provider submission and receives a ledger
entry only from its successful callback.

## Ledger integrity and privacy

Ledger records are append-only: application saves and deletes are rejected,
database constraints require positive amounts and valid direction/type values,
and Django admin exposes financial models as read-only. Participant APIs return
only the ledger owner’s records. Provider IDs, idempotency keys, payer email,
payout account details, and database primary keys are not serialized.

## Endpoints

| Method | Route | Authorization | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v2/payments/` | Booking participant | List participant payments |
| GET | `/api/v2/payments/<payment-uuid>/` | Booking participant | Read safe payment details |
| POST | `/api/v2/payments/invoices/` | Booking client | Create or reuse an invoice |
| POST | `/api/v2/payments/<payment-uuid>/refunds/` | Superuser | Request an idempotent refund |
| GET | `/api/v2/payments/ledger/` | Ledger owner | List immutable entries |
| GET | `/api/v2/payments/ledger/<entry-uuid>/` | Ledger owner | Read one entry |

Legacy provider callbacks remain under `/api/payments/`. They require the
configured `x-callback-token`, accept only POST JSON objects, and return a client
error when integrity validation fails.

## Production deployment

Apply `payment.0016_secure_financial_domain` before
`transaction.0008_secure_ledger_domain`. The migrations preserve historical
duplicates as non-canonical records, backfill random public identifiers, normalize
legacy statuses, de-duplicate provider IDs, and refuse to continue when an
invalid non-positive financial amount needs manual reconciliation.

Before deployment, drain or recreate any legacy in-flight invoice or refund. New
callbacks resolve random payment references and refund UUID metadata; callbacks
created by the old integration used booking/payment identifiers and cannot be
safely inferred. Keep the webhook token and provider secret out of source control,
allow only HTTPS redirect origins in production, and retain provider-side event
logs for reconciliation.
