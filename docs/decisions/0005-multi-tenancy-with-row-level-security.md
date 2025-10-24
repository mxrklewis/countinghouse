# ADR-0005: Multi-tenancy with row level security

- Status: Accepted


## Context
The service is multi-tenant. Application-level `WHERE tenant_id = ...` filters are easy to forget.

## Decision
Every tenant table has `tenant_id` and an RLS policy on `current_setting('app.tenant_id')`, enabled and forced. `tenant_tx(tenant_id)` sets it per
transaction. Cross-tenant work (scheduler listing tenants) uses the un-RLS'd `tenants` table, then one tenant transaction at a time.

## Consequences
+ A forgotten filter returns nothing instead of leaking.
+ Tested: a second tenant sees zero rows and cannot write into another tenant.
- Superusers and BYPASSRLS roles skip policies, so the deployment role setup is a security control (OPERATIONS.md).
- Every query must run inside `tenant_tx`.

## Alternatives considered
- *Schema per tenant*: stronger isolation, much heavier migrations and connection management.
- *Database per tenant*: same, plus cost.
