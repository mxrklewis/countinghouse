# ADR-0005: Many tenants, kept apart by row level security

- Status: Accepted
- Date: 2026-10-27

## Context
The service has many tenants. A `WHERE tenant_id = ...` in application code is easy to forget, and forgetting it leaks data.

## Decision
Every tenant table has a `tenant_id` and a row level security policy on `current_setting('app.tenant_id')`, turned on **and forced**.
`tenant_tx(tenant_id)` sets it for each transaction. Work that spans tenants (the scheduler listing them) reads the `tenants` table, which has no policy,
then handles one tenant transaction at a time. On the API side, `tenant_context` checks the admin key *and* that the tenant exists before any tenant route runs.

## Consequences
+ A forgotten filter returns nothing instead of leaking.
+ Tested: a second tenant sees zero rows and cannot write into another tenant.
- Superusers and BYPASSRLS roles skip the policies, so the database role setup is itself a security control (OPERATIONS.md).
- Every query must run inside `tenant_tx`.

## Alternatives considered
- *A schema per tenant*: stronger isolation, but much heavier migrations and connection handling.
- *A database per tenant*: the same, and it costs more.
