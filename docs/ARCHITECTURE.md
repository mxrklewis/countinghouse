# Stripe Insights: Architecture

## In one line

Clerk sign-in → a tenant → Stripe API → Postgres (typed tables) → accounts → a Business History loaded once → daily snapshots calculated in memory → alerts and reports → FastAPI.


## How data moves

![StripeInsights Architecture](/docs/architecture.webp)

A daily run (`pipelines/main.py: run_daily`) is four steps in this order: `ingestion.run_ingestion` → `build_accounts` → `analysis.compute_snapshots` → `alerting.generate_alerts`. Backfill, catch-up and replay reuse the same last two steps.


## The ideas that shape everything

1. **Load once, calculate from memory.** 
`load_business_history` reads a tenant's customers, charges, invoices and subscriptions into tables once. `history.on_day(day)` gives back a `DayView`, and every metric takes a `DayView`. Backfilling 240 days costs one load, not 240 rounds of queries.

2. **Money never depends on extras.** 
MRR, revenue and payment health come only from the Stripe tables. Accounts and alerts sit on top and can be missing without changing a single revenue number.

3. **Churn risk is rules.** 
The score is built from weighted, readable signals (payment failures, card expiry, cancellations, and so on).

4. **Safe to repeat.** 
Every write is an upsert or "replace the day", so any run can be retried.


## Tenancy and security

### Who is calling

| Caller | Credential | Checked by | Reaches |
|---|---|---|---|
| A signed-in user | `Authorization: Bearer <Clerk session token>` | `authenticate_tenant` in `core/security.py` | All tenant routes (`/connections`, `/accounts`, `/customers/{id}/account`, `/operations/*` except cleanup, `/reporting/*`) |
| The operator | `X-API-Key` | `require_admin` (constant-time compare) | `POST /tenants`, `POST /operations/cleanup-runs` |
| Clerk | Svix signature headers | `Webhook.verify` in `webhook.py` | `POST /webhook/clerk` |

`authenticate_tenant` does this, in order:

1. `verify_jwt` fetches Clerk's signing keys from `CLERK_JWKS_ENDPOINT` (cached for an hour) and verifies the signature (RS256), the issuer (`CLERK_URL`), and that `exp`, `iat`, `nbf`, `sub` and `iss` exist. Audience is not checked because Clerk session tokens carry none.
2. It reads `tenants` (through `admin_tx`, since it does not know the tenant yet) for the row whose `clerk_id` equals the token's `sub`.
3. A tenant with status `deleted` is refused. Otherwise the tenant's id is handed to the route.

The tenant id **comes from the token, never from the request**.


### How tenants come to exist

Clerk calls `POST /webhook/clerk` (signature verified first, an invalid one is a `400`):

| Event | Effect on `tenants` |
|---|---|
| `user.created` | Insert `(name, clerk_id)`; a repeat for the same `clerk_id` does nothing |
| `user.updated` | Update the name and `updated_at` |
| `user.deleted` | Soft delete: `status = 'deleted'`, `deleted_at` set. A hard delete would strand the tenant's data with nothing pointing at it |
| anything else | `200 {"status": "ignored"}`, so Clerk stops retrying |

`POST /tenants` (admin key) still creates a tenant with no `clerk_id`. Such a tenant is reachable by scripts that call pipelines directly, but no user token can ever resolve to it.


## How ingestion keeps up with Stripe

- `customers` and `subscriptions` are in `ingestion.full_refresh`: fully re-read each run. They are small, and any of them can change at any point in history.
- `charges` and `invoices` are read incrementally: each run re-reads a lookback window (`ingestion.lookback_days`, set per resource) plus an overlap, **and** asks the events API
  which older objects changed (refunds, disputes, late payments). Stripe keeps events for 30 days, so `events_lookback_days` is 29 and daily runs are safe. After a longer
  outage, run `scripts/full_ingest.py` (`make full-ingest`).
- A resource's cursor only moves forward after that resource synced completely. Loads are upserts in chunks of `chunk_size`, one short transaction each, so retrying is always safe.
- One failing resource does not block the others. The run ends as `IngestionError` carrying a summary with the detail for each resource, and the run is recorded as `failed`.
- If more old objects changed than `ingestion.max_changed_ids`, the sync stops with `TooManyChanges` instead of quietly doing part of the job.
- Unknown keys in the `ingestion:` section of the YAML raise on start-up on purpose, so a typo cannot silently change behaviour.



## Where to look first

| I want to understand... | Read |
|---|---|
| How a request is authenticated | `core/security.py`, `auth/token_verification.py` |
| How a Clerk user becomes a tenant | `api/routers/webhook.py`, `auth/database_sync.py` |
| How a Stripe object becomes a row | `ingestion/transforms.py` |
| What a day looked like, and how the past is rebuilt | `metrics/history.py` |
| How MRR is worked out | `metrics/customer/subscriptions.py` (`mrr_per_customer`) |
| Why a customer is "critical" | `metrics/customer/churn_risk.py`, and `risk` in `config/metrics.yaml` |
| What changed in MRR between two days | `metrics/business/mrr_changes.py` |
| How an alert fires | `reporting/alerts/` (`customer.py`, `account.py`, `portfolio.py`; rules are plain functions listed in `CUSTOMER_RULES`, `ACCOUNT_RULES`, `PORTFOLIO_RULES`) |
| What a daily run does, step by step | `pipelines/main.py` (`run_daily`) |
| How snapshots are calculated and saved | `pipelines/analysis.py` (`compute_snapshots`), `metrics/storage.py` |
