# ADR-0009: Incremental ingestion: refresh the small resources, lookback and events for the big ones

- Status: Accepted
- Date: 2026-10-27

## Context
Stripe's `created` filter finds new objects but not old ones that changed: refunds, disputes, late payments, subscription status changes.

## Decision
- `customers` and `subscriptions` (the `full_refresh` resources) are completely re-read every run.
- `charges` and `invoices` re-read a lookback window (14 and 45 days, `ingestion.lookback_days`) **and** use the events API (kept by Stripe for 30 days) to re-fetch older objects that changed.
- A resource's cursor only moves forward after that resource synced completely.
- If more old objects changed than `ingestion.max_changed_ids`, the sync stops with `TooManyChanges` instead of doing only part of the work. `scripts/full_ingest.py` is the way out.
- Every load is an upsert.

## Consequences
+ Correct without re-reading all of history.
+ Retrying any run is safe.
- An outage longer than about 30 days needs a full ingest.
- A dispute opened on a very old charge, after the events window, is only seen on the next full ingest.
- Not yet tried against the live Stripe API. The tests use the simulator.

## Alternatives considered
- *Webhooks*: lower delay, but they need a public endpoint and a way to replay missed ones. This design does not stop us adding them later.
- *Always re-read everything*: simple, but expensive and likely to hit rate limits.
