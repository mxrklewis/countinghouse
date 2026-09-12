# ADR-0008: Accounts come from Stripe; revenue never depends on matching

- Status: Accepted
- Date: 2026-10-27

## Context
The old revenue reports joined to the match tables, so charges that were not matched simply disappeared from revenue.
Matching Stripe customers to CRM companies was the most expensive code in the project, and no Stripe number needs it.

## Decision
Customers are grouped into accounts by business email domain (free email providers are ignored) or by a configured metadata key (`accounts` in `config/base.yaml`).
Accounts created by hand, and customers assigned by hand (`account_locked`), override the automatic grouping.
Every customer metric exists without accounts. Account reporting is an extra roll-up on top.

## Consequences
+ Revenue numbers are complete however good or bad the grouping is.
+ There is no fuzzy-matching model to train, label or maintain.
- Grouping by domain is coarse. A company with several domains, or a customer who pays with a personal address, will not be grouped.
- If CRM matching is needed later, it should be an optional layer that writes `customers.account_id`. The old engine (in the previous zips) is the place to start.

## Alternatives considered
- *Keep the matching engine just for Stripe-to-Stripe duplicates*: not needed for any current number.
- *Import companies from a CRM*: put off until a customer needs it. Prefer pushing scores out to the CRM over pulling data in.
