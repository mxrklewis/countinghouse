# ADR-0001: Stripe-only scope

- Status: Accepted
- Date: 2026-10-27

## Context
The old system combined a CRM (HubSpot deals, emails, contacts, companies) with Stripe. Most of the tables, flows and matching code
existed only to connect the two. The part the team valued most was the Stripe revenue and payment reporting.

## Decision
The service does one job: Stripe data in, revenue, payment and churn numbers out. All CRM ingestion, deal and email logic, and CRM matching
were removed. Company-level reporting survives as *accounts*, worked out from Stripe (ADR-0008).

## Consequences
+ A much smaller surface: every table and flow serves the one job.
+ No cross-system identity problem to solve before producing a number.
- No deal-stage or engagement signals. Churn risk relies on payment and subscription behaviour only.
- A customer who wants CRM context has to get it through an add-on (see ADR-0008).

## Alternatives considered
- *Stripe plus a CRM*: richer, but most of the cost is matching. CRM-to-Stripe connectors already exist; none of them produce churn or payment-health numbers, which is the gap this product fills.
- *Stripe plus a minimal CRM (companies only)*: put off. Accounts are worked out from Stripe instead, and that layer is optional.
