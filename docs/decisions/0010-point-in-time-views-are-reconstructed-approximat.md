# ADR-0010: Point-in-time views are reconstructed approximately

- Status: Accepted


## Context
Stripe stores current state, not history. Backfills and model labels need "what was true on day d".

## Decision
`Dataset.at(d)` reconstructs: rows created after d are hidden; a subscription ended after d was running on d; cancellation requests made after d are unknown;
`past_due`/`unpaid`/`paused` are only trusted for the latest day; invoices paid after d were open on d. Refunds/disputes are attributed to the original charge date.

## Consequences
+ Trends, cohorts and labels are possible from a single ingestion.
- Past-day statuses are approximate; plan changes before today are invisible; historical payment-failure states are under-represented.
- The model trains on these approximations, so its features resemble but do not exactly equal what scoring sees today. Prefer accumulating real daily snapshots over time (they are stored) for later retraining.

## Alternatives considered
- *Event-sourced history from Stripe events*: exact but events expire after 30 days; would require continuous capture from day one (worth adding for new tenants).
