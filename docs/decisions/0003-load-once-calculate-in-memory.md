# ADR-0003: Load once, calculate in memory

- Status: Accepted


## Context
The old processing ran several queries per customer per day, with one orchestrated task per customer. Cost grew with customers x days and
was hard to make resilient (many small failures).

## Decision
`load_dataset` reads a tenant's customers, charges, invoices and subscriptions once. `Dataset.at(date)` produces a point-in-time view;
metrics are vectorized pandas over the whole customer set. Results are written per date in one short transaction. Prefect (if used) gets one task per
unit of work (an object type, a date range), not per customer.

## Consequences
+ A 240-day backfill is one load plus 240 in-memory calculations.
+ Metric code is pure (no I/O) and unit-testable.
- Memory scales with the tenant's history. Fine for tens of thousands of customers; beyond that, partition by customer chunks or move the heaviest windows into SQL.
- All-customer calculation even when one customer changed (acceptable: daily batch).

## Alternatives considered
- *Keep per-customer processing but batch the queries*: still N tasks and N state machines.
- *Materialized views in Postgres*: hard to express point-in-time statuses and to backfill.
