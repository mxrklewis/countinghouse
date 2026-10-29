# Operations runbook

## Settings

The app refuses to start if a required setting is missing or too short.

| Variable | Required | Meaning |
|---|---|---|
| `DATABASE_URL` | yes | The app's connection. **It must be a non-superuser role without BYPASSRLS**, or tenant isolation is silently off |
| `DATABASE_ADMIN_URL` | no | The owner connection, used only by migrations |
| `APP_DB_ROLE` | no | The role the migrations grant table privileges to |
| `CLERK_URL` | yes | Your Clerk issuer URL. A token whose `iss` is different is refused |
| `CLERK_JWKS_ENDPOINT` | yes | Where Clerk's public signing keys are fetched (cached for one hour) |
| `CLERK_WEBHOOK_SECRET` | yes | The Svix signing secret (`whsec_...`) of the Clerk webhook endpoint |
| `ADMIN_API_KEY` | yes | The static key for the `X-API-Key` header. At least 16 characters. **Now only for operator routes**: `POST /tenants` and `POST /operations/cleanup-runs` |
| `MASTER_KEY` | yes | At least 32 characters. Source of the encryption and hashing keys. **Back it up. Losing it makes personal data and stored Stripe keys unreadable** |
| `PLATFORM_STRIPE_KEY` | no | Only needed for `connect_account` connections |
| `APP_ENV` | no | `production` switches off `/docs` and the wildcard CORS default |
| `CORS_ORIGINS` | no | Allowed origins, comma separated. Empty means everything in development and nothing in production |
| `LOG_LEVEL`, `LOG_FORMAT` | no | `LOG_FORMAT` is `json` (the default) or `console` |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT` | no | Connection pool sizes (5, 10 and 30 by default) |
| `PREFECT_API_URL`	| yes (for Prefect Cloud) | falls back to ephemeral API | The URL of the Prefect API your flows talk to. Format: https://api.prefect.cloud/api/accounts/<account_id>/workspaces/<workspace_id> |
| `PREFECT_API_KEY` | yes (for Prefect Cloud) | - | The API key used to authenticate with Prefect Cloud |



Business settings live in `config/base.yaml` (ingestion, accounts, pipeline) and `config/metrics.yaml` (thresholds and weights).

`get_config()` reads the files every time it is called, so a YAML change applies on the next run.



## The pipelines

| Pipeline | What it does | Use it when |
|---|---|---|
| `daily` | ingest → refresh accounts → calculate the day → alerts | Every day |
| `backfill` | calculates every day in a range, alerts for the last day | First setup, or after a long outage |
| `catchup` | calculates only the days that have no portfolio row yet (default: the last 30 days) | After missed daily runs |
| `replay` | recalculates the dates you give it, and their alerts | After changing `config/metrics.yaml`, an alert rule or a formula |

Requests: `daily` takes `calculation_date` (optional) and `ingest` (true by default); `backfill` takes `start` and `end` (at most 800 days apart);
`catchup` takes an optional `start` and `end`; `replay` takes `dates` (1 to 400).

Every run started through the API returns 202 and a `run_id`. The statuses are `running`, `success` and `failed` (with `error` and `summary`).
`GET /operations/runs` lists recent runs (`limit` is 20 by default, 1 to 100). Runs started by the API run inside the API process.

**Re-reading everything from Stripe** (for example after an outage longer than 30 days, or a `TooManyChanges` failure):
`python scripts/full_ingest.py <tenant_id> [charges invoices ...]`. With no names it re-reads every resource.

**Loading exchange rates:** `python scripts/load_fx_rates.py rates.csv`, with the columns `date`, `currency` and `usd_per_unit`.
Rates are shared by every tenant. Running it again for the same dates overwrites them.


## Configuring Prefect Orchestration
**The nightly job is different.** The Prefect flow calls the daily pipeline directly for each tenant, with retries (`pipeline.retries` and
`pipeline.retry_delay_seconds` in `config/base.yaml`). It does **not** write rows to `pipeline_runs`, so `GET /operations/runs` shows only runs
started through the API. Look at the scheduler's logs (`make logs service=scheduler`) or the Prefect run history for the nightly ones. One tenant
failing never stops the others.


### 1. Overview
We use [Prefect](https://www.prefect.io) to schedule and monitor our pipelines. The choice was between using a self hosted setup and a managed cloud setup and prefect cloud was chosen for ease of development and maintenance.

The setup has two parts:

- **Prefect Cloud** is the control plane. It hosts the UI, schedules, run history and logs. We don't run or maintain a server.
- **Our container** is where the code actually runs. It starts `serve()`, which registers our main flow as a deployment in Prefect Cloud and then waits for scheduled or manual runs.


### 2. Create a Prefect Cloud account

1. Go to [app.prefect.cloud](https://app.prefect.cloud) and sign up (Google, GitHub, Microsoft or email).
2. Create or accept an invite to the team **account**. If you are the first person, create a new account.
3. Make sure you have a **workspace**. A default workspace is usually created for you. Open it so you are inside the workspace dashboard.

**Free tier note:** the free Hobby plan currently allows about 5 deployments. We use one, so there is plenty of room. Plan limits can change, so check [prefect.io/pricing](https://www.prefect.io/pricing) if you plan to add more.

### 3. Create an API key

The container needs an API key so it can authenticate with Prefect Cloud.

1. In Prefect Cloud, open your **profile / account menu** (bottom-left or top-right, depending on the UI version).
2. Go to **API Keys**.
3. Click **Create API Key** (or **+**).
4. Give it a clear name, for example `orchestration-container-prod`, and set an expiry if your team policy requires one.
5. **Copy the key immediately.** It is only shown once. If you lose it, delete it and create a new one.


### 4. Find your API URL

The API URL tells Prefect which account and workspace to talk to. It looks like this:

```
https://api.prefect.cloud/api/accounts/<ACCOUNT_ID>/workspaces/<WORKSPACE_ID>
```

Run
```bash
pip install prefect
prefect cloud login
prefect config view
```

`prefect cloud login` opens a browser to authenticate. `prefect config view` then prints `PREFECT_API_URL` and a masked `PREFECT_API_KEY`.



## Users and tenants

| Event in Clerk | What happens here |
|---|---|
| A user signs up (`user.created`) | A tenant is created with the user's name and Clerk id. Repeats are meant to be ignored (see the note below) |
| A user changes their name (`user.updated`) | The tenant's name and `updated_at` change |
| A user is deleted (`user.deleted`) | The tenant is marked `deleted`. Nothing else is removed. Its data stays, and the user can no longer call the API |

Things worth knowing:

- **A tenant appears a moment after sign-up.** If someone calls the API before Clerk's webhook has arrived, they get a 401. Retrying a few seconds later works.
- **Deleted tenants are still scheduled.** The nightly job and `cleanup-runs` list every row in `tenants`, deleted or not. A deleted tenant keeps being ingested if it still has a connection. To stop that, delete its connection (see Data protection below).
- **Webhook failures.** A bad signature answers 400 and nothing changes. Clerk retries failed deliveries, and the Clerk dashboard shows each attempt and its response. A redelivered `user.created` currently raises an error instead of answering success (known gap, see ARCHITECTURE.md), so Clerk may show a failed retry even though the tenant exists.
- **There are no teams.** One Clerk user is one tenant.



## When something breaks

| What you see | Likely cause | What to do |
|---|---|---|
| A run is `failed` and `failures` names a resource | A Stripe error or a bad key for that resource | Fix it and run again. The cursor did not move, so nothing is lost |
| The failure is `TooManyChanges` | More old objects changed than `ingestion.max_changed_ids` allows | Run `scripts/full_ingest.py` for that resource |
| The failure is `tenant has no active stripe connection` | The tenant never connected Stripe, or removed the connection | Connect a key with `POST /connections` |
| Charges look too low after a long outage | Stripe only keeps events for 30 days | `scripts/full_ingest.py <tenant_id>` |
| `fx_missing_items` is above 0 | A currency has no rate | Load rates into `fx_rates`, then replay the affected dates |
| A run stays `running` for ever | The process died mid-run | `POST /operations/cleanup-runs` (admin key) closes runs older than 24 hours (daily) or 72 hours (others), for every tenant |
| Everything is `low`, or scores look flat | Few signals in the data, or thresholds that are too lax | Look at the numbers in `config/metrics.yaml` (`risk.*`) before tuning anything |
| A tenant sees another tenant's data | The app connected as a superuser or a BYPASSRLS role | Fix the role immediately. The policy is not the problem |
| 404 on `/reporting/portfolio` | There are no snapshots yet | Run a backfill |
| 401 on a tenant route | The token is missing, expired, for another Clerk instance (`iss` is not `CLERK_URL`), or its user has no tenant yet or was deleted. The API gives all of these the same answer | Get a fresh session token from the front end. Check `CLERK_URL`. Check that the webhook reached the API and that the tenant exists in `tenants` with that `clerk_id` |
| 401 on `/operations/cleanup-runs` or `/tenants` | Wrong or missing `X-API-Key` | Send the admin key. A user token does not work on these two routes |
| Every user token fails, the admin key works | `CLERK_URL` or `CLERK_JWKS_ENDPOINT` is wrong, or the API cannot reach Clerk to fetch keys | Compare both values with the Clerk dashboard and check the API's outbound network |
| 400 `Invalid webhook signature` | `CLERK_WEBHOOK_SECRET` does not match the endpoint, or the body was changed by a proxy | Copy the secret from that endpoint in Clerk. Make sure nothing rewrites the request body |



## Security checklist.
To be implemented before production.

| Check | Action |
|---|---|
| - |The app role is not a superuser and does not have BYPASSRLS (`SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user;`) |
| - |`MASTER_KEY`, `ADMIN_API_KEY` and `CLERK_WEBHOOK_SECRET` come from a secret manager, are random, and are backed up |
| - |`CLERK_URL` is your **production** Clerk instance (not the development one), and `CLERK_JWKS_ENDPOINT` belongs to the same instance |
| - |`/webhook/clerk` is reachable from the internet over HTTPS and nothing in front of it alters the request body |
| - | `APP_ENV=production` and `CORS_ORIGINS` is set to your front end's origin |
| - | TLS sits in front of the API, and the database connection uses TLS |
| - | The Stripe keys are restricted and read-only |
| - | The admin key is shared only with operators. It reaches two routes, but one of them (`/tenants`) creates tenants |



## Data protection

Personal data (name, email, phone) is encrypted at rest and decrypted only in the customer endpoints. Alerts contain none.
Stripe keys are stored encrypted and never returned by the API.

**When a user is deleted in Clerk, their data is kept**, only the tenant is marked `deleted`. If you must erase it (for example for a deletion request), do it by hand, as the database owner (`make psql`):

1. Delete the tenant's rows from every tenant table, children first: `alerts`, `cohort_retention`, `portfolio_metrics_daily`, `mrr_movements_daily`,
   `account_health_daily`, `churn_risk_daily`, `payment_health_daily`, `revenue_health_daily`, `charges`, `invoices`, `subscription_items`,
   `subscriptions`, `customers`, `accounts`, `pipeline_runs`, `sync_state`, `stripe_connections`. Use `DELETE FROM <table> WHERE tenant_id = '<id>'`.
2. Then `DELETE FROM tenants WHERE id = '<id>'`.

(No cascade is defined except for `stripe_connections`. Delete the connection first if you only want to stop ingestion.)
