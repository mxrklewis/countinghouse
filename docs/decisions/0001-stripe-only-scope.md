# ADR-0001: Stripe-only scope

- Status: Accepted

## Context
The previous system combined a CRM (HubSpot deals, emails, contacts, companies) with Stripe. Most tables, flows and matching
work existed only to connect the two. The value the team liked most was the Stripe revenue/payment reporting.

## Decision
The service does one job: Stripe data in, revenue / payment / churn intelligence out. All CRM ingestion, deal and email logic, and
CRM matching were removed. Company-level reporting is kept through *accounts* derived from Stripe (ADR-0008).

## Consequences
+ Far smaller surface area; every table and flow serves the one job.
+ No cross-system identity problem to solve before producing a number.
- No deal-stage or engagement signals; churn relies on payment and subscription behaviour only.
- A customer who wants CRM context must get it through an add-on (see ADR-0008, push integrations).

## Alternatives considered
- *Stripe + CRM*: richer, but most of the cost is matching, and CRM-to-Stripe connectors already exist; none of them produce churn or payment-health analytics, which is the gap this product fills.
- *Stripe + minimal CRM (companies/accounts only)*: deferred. Accounts are derived from Stripe instead, and the layer is optional.
