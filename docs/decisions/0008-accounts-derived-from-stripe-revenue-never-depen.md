# ADR-0008: Accounts derived from Stripe; revenue never depends on matching

- Status: Accepted


## Context
Old revenue reports joined to match tables, so unmatched charges disappeared from revenue. Matching Stripe customers to CRM companies was the most expensive
code in the project and is not required for any Stripe metric.

## Decision
Customers are grouped into accounts by business email domain (free providers ignored) or a configured metadata key. Manual accounts and assignments
(`account_locked`) override automatic grouping. All customer metrics exist without accounts; account reporting is an additional roll-up.

## Consequences
+ Revenue numbers are complete regardless of grouping quality.
+ No fuzzy-matching model to train, label or maintain.
- Grouping by domain is coarse (a company with several domains, or a customer paying with a personal address, will not group).
- If CRM matching is needed later, it should be an optional layer that writes `customers.account_id`; the old engine (in the previous zips) is the starting point.

## Alternatives considered
- *Keep the matching engine for Stripe-to-Stripe dedupe*: not needed for current metrics.
- *Import companies from a CRM*: deferred until a customer needs it (prefer pushing scores out to the CRM over pulling data in).
