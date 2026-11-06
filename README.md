# The Counting House

## What it is

Counting House turns an organization's Stripe account into a daily list of who needs attention and why. An organization connects a read-only Stripe key, and Counting House ingests its customers, subscriptions, invoices and charges,calculates MRR, payment health and churn risk for every customer, groups customers into accounts and produces a ranked set of prioritized alerts (every morning), each with a reason and a recommended action, all served through a REST API.

```
Stripe API → PostgreSQL → accounts → daily snapshots → alerts and reports → REST API
```

It answers the questions a finance or customer-success team asks every day:

- **Who is likely to leave?** Churn risk for every customer, as a transparent score.

- **Whose payments are failing?** Failed charges, expiring cards and overdue invoices, before they become lost revenue.

- **How is the business moving?** MRR, ARR, NRR, cohorts, renewals and a 90-day forecast.

- **What should we do first?** A ranked action plan, built from the day's alerts.


The full reasoning, known gaps, and design decisions are in [Counting House: The Architecture](docs/ARCHITECTURE.md).

**Stack:** Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL 16 · pandas · Prefect 3 · Stripe API · Docker Compose


## Live Demo
 
Skip the personal setup. See Counting House in action and find out who to reach out to this morning, and what to do about it.
 
**-> [Open the live app](https://countinghouse.marklewis.me)**
 
[![Counting House Web](docs/dashboard.png)](https://countinghouse.marklewis.me)
 
*Click the screenshot to open the app.*


To checkout the live API, see **[Counting House API](https://api-countinghouse.marklewis.me/docs)**


## Getting started

### Prerequisites

- Docker with Compose v2 (`docker compose version`)
- `make`
- `curl`

Nothing else to install: no Python, no virtual environment. Everything runs in containers.


### To launch it

```bash
make initialize
```

Builds the images, starts PostgreSQL, applies the database migrations, starts the API and the scheduler, and waits until the API answers. When it prints `Ready.`, the system is up.

| URL | What |
|---|---|
| http://localhost:8000/docs | Interactive API docs (switched off when `APP_ENV=production`) |
| http://localhost:8000/health | Is the process alive |
| http://localhost:8000/ready | Can it reach the database |

Run `make docs` to open the API docs in your browser. The database is not published on a port; use `make psql`.

The first start creates `.env` from `.env.example` with placeholder keys. That is fine to try it out. **Before you connect real data**, set your own in `.env`:

| Variable | Rule |
|---|---|
| `ADMIN_API_KEY` | At least 16 characters. Sent as the `X-API-Key` header. Only for admin routes |
| `MASTER_KEY` | At least 32 characters. Encrypts personal data and stored Stripe keys. **Back it up. Changing or losing it makes that data unreadable** |
| `CLERK_URL` | Your Clerk issuer URL. Tokens whose `iss` differs are refused |
| `CLERK_JWKS_ENDPOINT` | Where the signing keys are fetched, normally `<CLERK_URL>/.well-known/jwks.json` |
| `CLERK_WEBHOOK_SECRET` | The Svix signing secret of your Clerk webhook endpoint (`whsec_...`) |


### What is running

| Service | What it does |
|---|---|
| `app` | The REST API on port 8000 |
| `scheduler` | Runs the daily job for every tenant at 03:00 UTC |
| `postgres` | PostgreSQL 16 (data survives `make down`) |
| `pgadmin` | Postgres UI |
| `flyway` | Runs the migrations on startup |



### Clerk setup
Counting House does not store passwords or run sign-up. Clerk does, and the API trusts what Clerk signs.

1. In the Clerk dashboard, copy the **Frontend API URL** into `CLERK_URL` and the JWKS URL into `CLERK_JWKS_ENDPOINT`.
2. Add a webhook endpoint pointing at `https://<your host>/webhook/clerk` and subscribe it to `user.created`, `user.updated` and `user.deleted`. Copy its signing secret into `CLERK_WEBHOOK_SECRET`.
3. `make up` to apply the changes.

When someone signs up, Clerk calls the webhook and a tenant is created for that user. Every later request carries the user's Clerk session token, and the tenant is found from the token's `sub`. See [Authentication](#authentication).



### Stop, or start over

```bash
make down      # stop, keep the data
make fresh     # delete the database and start clean
```


## Commands

Run `make help` to print this list. `make initialize`, `make demo` and `make down` cover most days.


| Command | What it does |
|---|---|
| `make initialize` | Build, start everything, and wait until it is ready |
| `make fresh` | Delete the database and start clean |
| `make docs` | Open the API docs in your browser |
| `make start` | Start everything in the background |
| `make stop` | Stop everything, keep the data |
| `make ps` | Show what is running |
| `make reset` | Stop everything and DELETE the database |
| `make logs` | Follow the logs (make logs service=api for one service) |
| `make psql` | Open a Postgres prompt |
| `make env` | Create `.env` from `.env.example` if it is missing |
| `make generate-key` | Generate any key (master, admin or a normal key) |
| `make shell` | Open a shell inside the API container |
| `make seed` | Load the BrightDesk sample organization (about 70 seconds). Safe to repeat |
| `make seed-today` | Same, but dated today, so "card expires in 24 days" stays true |



## API

Interactive docs, with a try-it-out button for every endpoint: http://localhost:8000/docs.

### Authentication

There are three ways in, and each route uses exactly one:

| Who | How | Used for |
|---|---|---|
| **A signed-in user** | `Authorization: Bearer <Clerk session token>` | Every route that works on one company's data |
| **The operator** | `X-API-Key: <ADMIN_API_KEY>` | `POST /tenants` and `POST /operations/cleanup-runs` only |
| **Clerk itself** | Svix signature headers | `POST /webhook/clerk` only |

`/health` and `/ready` need nothing.

How a user request is checked: the token's signature is verified against Clerk's published keys (RS256, issuer must equal `CLERK_URL`, and `exp`, `iat`, `nbf`, `sub` and `iss` must all be present). The token's `sub` is looked up in `tenants.clerk_id`. A tenant whose status is `deleted` is refused. A bad, expired or unknown token answers `401`.

```bash
curl -H "Authorization: Bearer $TOKEN" localhost:8000/reporting/portfolio
```

Reporting endpoints answer for the **latest calculated day** unless you pass `date=YYYY-MM-DD`.



### Setup

| Method | Path | Auth | What it does |
|---|---|---|---|
| `POST` | `/webhook/clerk` | Svix | Clerk's `user.created` creates a tenant, `user.updated` renames it, `user.deleted` marks it `deleted` (a soft delete, the data stays). Other events answer `200 ignored` |
| `POST` | `/tenants` | admin key | Create a tenant by hand. Body `{"name": "..."}`. It has no `clerk_id`, so no Clerk user can reach it. For tools and tests |
| `POST` | `/connections` | user | Connect a Stripe account. Body `{"kind": "restricted_key", "api_key": "rk_..."}`. Full `sk_` keys are refused. The key is verified against Stripe and stored encrypted |
| `GET` | `/connections` | user | List the tenant's Stripe connections (keys are never returned) |
| `DELETE` | `/connections/{connection_id}` | user | Remove a connection |
| `POST` | `/accounts` | user | Create an account by hand. Body `{"name": "..."}` |
| `PUT` | `/customers/{stripe_id}/account` | user | Put a customer in an account, or take it out with `{"account_id": null}`. The assignment is locked against automatic regrouping |



### Operations

Runs start in the background and return `202` with a `run_id`.

| Method | Path | Auth | What it does |
|---|---|---|---|
| `POST` | `/operations/run/daily` | user | Ingest from Stripe, refresh accounts, calculate the day, make alerts. Body `{"calculation_date": null, "ingest": true}` |
| `POST` | `/operations/run/backfill` | user | Calculate every day in a range. Body `{"start": "...", "end": "..."}`, at most 800 days |
| `POST` | `/operations/run/catchup` | user | Calculate only the days that are missing (default: the last 30). Body `{"start": null, "end": null}` |
| `POST` | `/operations/run/replay` | user | Recalculate specific days (1 to 400). Body `{"dates": ["..."]}` |
| `GET` | `/operations/runs` | user | Recent runs. `limit` (1 to 100) |
| `GET` | `/operations/runs/{run_id}` | user | One run: status, summary, error |
| `GET` | `/operations/sync-status` | user | When each Stripe resource was last synced, and how it went |
| `POST` | `/operations/cleanup-runs` | admin key | Close runs that never finished, for every tenant |



### Reporting

All `GET`, all need a user token.

| Path | Parameters | What it returns |
|---|---|---|
| `/reporting/portfolio` | `date` | Portfolio metrics for the day (MRR, ARR, NRR, churn, payment success...) with the change against an earlier baseline. `404` until a first backfill or daily run exists |
| `/reporting/portfolio/series` | `start`, `end` | The daily portfolio metrics between two dates (default: last 180 days), for charts |
| `/reporting/mrr-movements` | `start`, `end`, `grain` (`day`, `month`) | How MRR moved: new, expansion, contraction, churn, reactivation |
| `/reporting/cohorts` | | Retention by signup month and months since signup |
| `/reporting/forecast` | `horizon_days` (7 to 365, default 90) | Weekly MRR forecast with a 95% interval |
| `/reporting/renewals` | `days` (7 to 365, default 60) | What renews when, by week, with the amount to be billed |
| `/reporting/receivables` | | Open invoices grouped by how overdue they are |
| `/reporting/customers` | `date`, `risk`, `min_mrr`, `account_id`, `sort` (`risk`, `mrr`, `ltv`, `failures`, `overdue`), `limit` (1 to 200), `offset` | A page of customers with their churn-risk metrics |
| `/reporting/customers/{stripe_id}` | `date` | One customer in full: revenue, payments, churn, recent history, alerts |
| `/reporting/accounts` | `date`, `sort` (`mrr`, `risk`, `health`), `limit`, `offset` | A page of accounts with health scores |
| `/reporting/accounts/{account_id}` | `date` | One account: health, its customers by MRR, its alerts |
| `/reporting/alerts` | `date`, `severity`, `entity_type`, `limit` (1 to 1000) | The day's alerts, most severe first, with the reason and a recommended action |
| `/reporting/action-plan` | `date`, `top_n` (1 to 50, default 10) | The most urgent actions for the day, built from the alerts |


## Configuration

Settings come from `.env`. The containers read it when they are created, so after editing it run `make up`. The app refuses to start if a required one is missing.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `DATABASE_URL` | yes | set by Docker Compose | The app's connection. **Must be a non-superuser role**, or tenant isolation is silently off |
| `ADMIN_API_KEY` | yes | placeholder in `.env.example` | Static key for the two admin routes, 16+ characters |
| `MASTER_KEY` | yes | placeholder in `.env.example` | Encryption and hashing source, 32+ characters. Back it up |
| `CLERK_URL` | yes | - | Clerk issuer. Must match the token's `iss` |
| `CLERK_JWKS_ENDPOINT` | yes | - | URL of Clerk's signing keys (cached for an hour) |
| `CLERK_WEBHOOK_SECRET` | yes | - | Verifies calls to `/webhook/clerk` |
| `DATABASE_ADMIN_URL` | no | - | Owner connection, used by migrations only |
| `APP_DB_ROLE` | no | - | The role migrations grant privileges to |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT` | no | `5`, `10`, `30` | Connection pool |
| `APP_ENV` | no | `development` | `production` switches off `/docs` and the open CORS default |
| `CORS_ORIGINS` | no | empty | Comma separated. Empty means `*` in development and none in production |
| `LOG_LEVEL` | no | `INFO` | Log verbosity |
| `LOG_FORMAT` | no | `json` | `json` or `console` |
| `PLATFORM_STRIPE_KEY` | no | empty | Only for `connect_account` connections |
| `PREFECT_API_URL`	| yes (for Prefect Cloud) | falls back to ephemeral API | The URL of the Prefect API your flows talk to. Format: https://api.prefect.cloud/api/accounts/<account_id>/workspaces/<workspace_id> |
| `PREFECT_API_KEY` | yes (for Prefect Cloud) | - | The API key used to authenticate with Prefect Cloud |



## Documentation

| Doc | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flow, design decisions and their reasoning, known gaps |
| [docs/DATA_MODEL.md](docs/DATA_MODE.md) | The tables required for the system to function, and why each exists |
| [docs/METRICS.md](docs/METRICS.md) | The numbers explained in plain English |
