# ADR-0010: A past day is rebuilt, and the rebuild is approximate

- Status: Accepted
- Date: 2026-10-27

## Context
Stripe keeps the current state of things, not their history. Backfills and trends need "what was true on day d".

## Decision
`history.on_day(day)` rebuilds the day from the Business History:
- rows created after the day are hidden;
- a subscription that ended after the day was still running on it;
- cancellation requests made after the day are unknown on it;
- `past_due`, `unpaid` and `paused` are only trusted for the latest day (`latest_data_date`);
- invoices paid after the day were still open on it;
- refunds and disputes are attributed to the original charge date.

## Consequences
+ Trends, cohorts and MRR changes are possible from a single ingestion.
- Past-day statuses are approximate. Plan changes before today are invisible, and old payment failures are under-represented.
- The saved daily snapshots are the only exact record of a day, and they are kept for `pipeline.retention_days` (customer level) or for good (the rest).

## Alternatives considered
- *Event-sourced history from Stripe events*: exact, but events expire after 30 days, so it would need capture from day one. Worth adding for new tenants.

## Update (second naming round)
Earlier versions could work out today's changes by comparing with yesterday's **saved** snapshot (the `use_stored_history` option), which caught a plan change made today.
That option was removed on purpose: yesterday is now always rebuilt from the Business History, so every day is worked out the same way.
The cost is that a plan change made today is not seen as expansion (it is rebuilt into yesterday as well). The test
`test_a_plan_change_is_not_seen_as_expansion_because_yesterday_is_rebuilt_from_history` records this limit.
