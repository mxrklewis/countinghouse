# ADR-0003: Load once, calculate in memory

- Status: Accepted
- Date: 2026-10-27

## Context
The old processing ran several queries per customer per day, with one orchestrated task per customer. The cost grew with customers × days,
and it was hard to make resilient: there were many small failures to handle.

## Decision
`load_business_history` reads a tenant's customers, charges, invoices and subscriptions **once** into a `BusinessHistory`.
`history.on_day(day)` gives the history as it looked on one day (a `DayView`), and the metrics are vectorised pandas over the whole customer set.
Each date's results are saved in one short transaction. Prefect, if used, gets one task per unit of work (a resource, a date range), never one per customer.

## Consequences
+ A 240-day backfill is one load plus 240 in-memory calculations.
+ The calculation code does no input or output, so it is easy to unit test.
- Memory grows with the tenant's history. That is fine for tens of thousands of customers. Beyond that, split the work by chunks of customers or move the heaviest windows into SQL.
- Every customer is recalculated even when only one changed. That is acceptable for a daily batch.

## Alternatives considered
- *Keep per-customer processing but batch the queries*: still N tasks and N state machines.
- *Materialised views in Postgres*: hard to express "what was true on that day", and hard to backfill.
