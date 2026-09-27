# Data model

Every table except `tenants` and `fx_rates` has a `tenant_id` and is protected by row level security (`sql/004_rls.sql`).


## `001_core.sql` (Core Tables: exist independent of pipelines) 

| Table | Primary Key | What it is for |
|---|---|---|
| `tenants` | `id` | One customer of this service. No row level security: admin only |
| `stripe_connections` | `(tenant_id, stripe_account_id)` | How to reach a tenant's Stripe. `kind` is `restricted_key` (an encrypted key) or `connect_account` (the platform key plus a `Stripe-Account` header) |
| `sync_state` | `(tenant_id, resource)` | Where ingestion got to for each resource: `cursor_created`, `events_cursor`, last status, rows loaded, last error |
| `pipeline_runs` | `id` | Every pipeline run: kind, parameters, status, summary, error |
| `fx_rates` | `(rate_date, currency)` | USD per one unit of a currency. Global. This table is the only place rates live: fill it for production |


## Stripe tables written by ingestion: `002_stripe_tables.sql`

| Table | Primary Key | Notes |
|---|---|---|
| `customers` | `(tenant_id, stripe_id)`, unique `id` | The internal uuid `id` is what the API uses. `name_enc`, `email_enc`, `phone_enc` are encrypted; `*_hash` are keyed hashes; `email_domain` is plain; plus `account_id` and `account_locked` |
| `charges` | `(tenant_id, stripe_id)` | Amounts in minor units, major units and USD; refund and dispute flags; decline reason; card expiry; fee. `status` is `succeeded`, `pending` or `failed` |
| `invoices` | `(tenant_id, stripe_id)` | Amounts (minor and USD), attempt count, due, finalized and paid times |
| `subscriptions` | `(tenant_id, stripe_id)` | Status, billing period, cancellation (requested versus ended, and the reason), trial, whether there is a payment method |
| `subscription_items` | `(tenant_id, stripe_id)` | One row per item. `monthly_usd` is its share of MRR. Usage-based items count as 0 |
| `accounts` | `id`, unique `(tenant_id, grouping_key)` | A company-level grouping of customers. `source` is `auto` or `manual` |

A customer keeps its `id`, `account_id` and `account_locked` when it is ingested again, because the upsert never writes those columns.


## Snapshots written by analysis: `003_snapshots.sql`

**Per customer**, keyed `(tenant_id, customer_stripe_id, calculation_date)`:
`revenue_health_daily`, `payment_health_daily` and `churn_risk_daily`.

**Everything else**, keyed by `tenant_id`, what it is about, and `calculation_date`:
`account_health_daily` (per account), `mrr_movements_daily` (the waterfall) and `portfolio_metrics_daily` (the headline numbers).

`cohort_retention` is rebuilt in full on each snapshot run. `alerts` is unique on
`(tenant_id, calculation_date, entity_type, entity_id, rule_id)` and is replaced one day at a time.

**How saving works: replace the day.** Running a date again deletes that date's rows for the tenant and inserts the new ones.
That is why you can change a rule or a number in `config/metrics.yaml` and replay (`POST /operations/run/replay`).

`metrics/storage.py` keeps only the columns that exist in the table and **silently drops the rest** (see the gotchas in DEVELOPMENT.md).

## Retention

Customer-level snapshots older than `pipeline.retention_days` (400) are deleted at the end of each snapshot run
(`delete_old_customer_scores`). Portfolio numbers, MRR movements, accounts, cohorts, alerts and the Stripe tables are kept for good
