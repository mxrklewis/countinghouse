# Architecture

## In one line

Stripe API → Postgres (typed tables) → accounts → a Business History loaded once → daily snapshots calculated in memory → alerts and reports → FastAPI.

## How data moves

```mermaid
flowchart LR
    S[Stripe API] -->|lists + events| X[extractors]
    X --> T[transforms<br/>pure: encrypt personal data, money, ids]
    T --> L[loaders<br/>upserts, safe to repeat]
    L --> DB[(Postgres<br/>typed tables)]
    DB --> A[accounts<br/>group by email domain or metadata]
    DB -->|load ONCE| H[BusinessHistory]
    H -->|history.on_day| V[DayView<br/>one per calculation date]
    V --> M[metrics<br/>customer scores, MRR changes, KPIs]
    M --> ST[storage<br/>replace the day]
    ST --> SN[(snapshot tables)]
    SN --> R[alert rules<br/>plain Python]
    R --> AL[(alerts)]
    SN --> API[FastAPI reports]
    AL --> API
```

## Layers and where they live

| Layer | Package | The rule |
|---|---|---|
| Config | `core/config.py`, `config/base.yaml`, `config/metrics.yaml` | Secrets and infrastructure in environment variables. Business numbers (thresholds, weights, windows) in YAML |
| Security | `core/crypto.py`, `core/security.py`, `sql/004_rls.sql` | One master key with a subkey for each purpose. Tenant isolation lives in the database, not only in code |
| Persistence | `db/` | Postgres only. `tenant_tx` tells the database which tenant is asking; `bulk.py` does every upsert |
| Ingestion | `ingestion/`, `pipelines/ingestion.py` | Extract (input/output only), then transform (pure), then load (upsert). No metric logic |
| Accounts | `accounts/` | Optional grouping of customers. Nothing else depends on it |
| Metrics | `metrics/` | **Pure pandas. No database access.** In: a `DayView`. Out: tables of numbers. `history.py` is the only file that reads Postgres, and `storage.py` the only one that writes |
| Reporting | `reporting/`, `pipelines/alerting.py` | Reads the saved snapshots. It never recalculates a metric |
| Pipelines | `pipelines/` | Plain Python entry points. The API, Prefect and the tests all call these |
| Orchestration | `orchestration/` | Retries and schedules only. No business logic |
| API | `api/` | Thin: check the key, validate the request, call a pipeline or a query |

Dependencies point strictly downwards: `api` → `pipelines` → `metrics` and `reporting` → `db` and `core`.
The calculation files in `metrics/` never import the database layer, which is why they are cheap to test.

## The ideas that shape everything

1. **Load once, calculate from memory.** `load_business_history` reads a tenant's customers, charges, invoices and subscriptions into
   tables once. `history.on_day(day)` gives back a `DayView`, and every metric takes a `DayView`. Backfilling 240 days costs one load,
   not 240 rounds of queries.
2. **Money never depends on extras.** MRR, revenue and payment health come only from the Stripe tables. Accounts and alerts sit on top
   and can be missing without changing a single revenue number.
3. **Churn risk is rules.** The score is built from weighted, readable signals (payment failures, card expiry, cancellations, and so on).
   A machine-learning layer was part of the first version and has been removed on purpose (ADR-0007).
4. **Safe to repeat.** Every write is an upsert or "replace the day", so any run can be retried.

## Tenancy and security

- Every tenant table has a `tenant_id`. `004_rls.sql` turns on row level security, **and forces it**, with a policy based on
  `current_setting('app.tenant_id')`. `tenant_tx` in `db/session.py` sets that for each transaction.
- Superusers and `BYPASSRLS` roles skip row level security. The app must connect as a normal role (`scripts/init_roles.sql`);
  migrations run as the owner.
- Every route needs the admin key (`X-API-Key`). Routes that work on one tenant's data also need `X-Tenant-ID`, and a tenant that
  does not exist gets a 404.
- Name, email and phone are Fernet-encrypted. Keyed hashes (`name_hash`, `email_hash`) let us group and join without decrypting.
  `email_domain` is stored as plain text, because that is what makes accounts possible.
- One `MASTER_KEY` gives two subkeys through HKDF: one for encryption, one for hashing.
- Alerts never contain personal data. Messages use the Stripe id; display names are decrypted only in the customer endpoints.
- Stripe credentials are encrypted in `stripe_connections.api_key_enc`, and only restricted `rk_` keys are accepted.

## How ingestion keeps up with Stripe (details in ADR-0009)

- `customers` and `subscriptions` are fully re-read each run. They are small, and any of them can change at any point in history.
- `charges` and `invoices` are read incrementally: each run re-reads a lookback window (14 and 45 days), **and** asks the events API
  which older objects changed (refunds, disputes, late payments). Stripe keeps events for 30 days, so daily runs are safe. After a longer
  outage, run `scripts/full_ingest.py`.
- A resource's cursor only moves forward after that resource synced completely. Loads are upserts, so retrying is always safe.
- One failing resource does not block the others. The run is reported as failed, with the detail for each resource.
- If more old objects changed than `ingestion.max_changed_ids`, the sync stops with `TooManyChanges` instead of quietly doing part of the job.

## What happens when something fails

| Failure | Result |
|---|---|
| Stripe error on one resource | The other resources still sync. That resource's cursor stays put. The run is marked `failed` with details. Rerunning is safe |
| Too many changed objects on one resource | That resource stops with `TooManyChanges`. Run `scripts/full_ingest.py` for it |
| Calculating snapshots fails halfway through a range | Each date is its own transaction and replaces its own rows. Rerun the range |
| Missing FX rate | The row is flagged `fx_missing` and its USD value is empty (never guessed). The count shows up in `portfolio_metrics_daily.fx_missing_items` |
| A request for a tenant that does not exist | 404. A wrong or missing key gives 401 |
| A run that never finished (the process died) | Stays `running` until `POST /operations/cleanup-runs` marks it `failed` |

## Where to look first

| I want to understand... | Read |
|---|---|
| How a Stripe object becomes a row | `ingestion/transforms.py` |
| What a day looked like, and how the past is rebuilt | `metrics/history.py` |
| How MRR is worked out | `metrics/customer/subscriptions.py` (`mrr_per_customer`) |
| Why a customer is "critical" | `metrics/customer/churn_risk.py`, and `risk` in `config/metrics.yaml` |
| What changed in MRR between two days | `metrics/business/mrr_changes.py` |
| How an alert fires | `reporting/alerts/` (`customer.py`, `account.py`, `portfolio.py`) |
| What a daily run does, step by step | `pipelines/main.py` (`run_daily`) |
| How results are saved | `metrics/storage.py` |
