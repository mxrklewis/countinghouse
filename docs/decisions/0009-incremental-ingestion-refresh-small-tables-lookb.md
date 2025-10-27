# ADR-0009: Incremental ingestion: refresh small tables, lookback + events for large ones

- Status: Accepted


## Context
Stripe's `created` filter finds new objects but not changed old ones (refunds, disputes, late payments, subscription status changes).

## Decision
Customers and subscriptions are fully refreshed each run. Charges and invoices re-read a lookback window (14 / 45 days) and also use the events API
(retained 30 days) to re-fetch older objects that changed. Cursors advance only after a fully successful object sync. All loads are upserts.

## Consequences
+ Correct without re-reading all history.
+ Retrying any run is safe.
- Outages longer than ~30 days need a full ingest.
- A dispute opened on a very old charge after the events window would be seen only on the next full ingest.
- Not yet exercised against the live Stripe API (tests use the simulator).

## Alternatives considered
- *Webhooks*: lower latency, but need a public endpoint and replay handling; the batch design does not preclude adding it later.
- *Always full refresh*: simple but expensive and rate-limit prone.
