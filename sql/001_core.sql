-- =====================================================================================
-- 001 core: tenants, stripe connections, sync state, runs, fx
-- every tenant owned table carries tenant_id; row level security is enabled in 005
-- =====================================================================================

CREATE TABLE IF NOT EXISTS tenants (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                TEXT NOT NULL,
    reporting_currency  TEXT NOT NULL DEFAULT 'USD',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


-- how we reach a tenant's stripe data. secrets are stored encrypted (fernet), never plain.
--   restricted_key    -> tenant pasted a read only restricted key (rk_...)
--   connect_account   -> we use the platform key + Stripe-Account header (acct_...)
CREATE TABLE IF NOT EXISTS stripe_connections (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id           UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    stripe_account_id   TEXT NOT NULL DEFAULT 'self',
    kind                TEXT NOT NULL CHECK (kind IN ('restricted_key', 'connect_account')),
    api_key_enc         TEXT,
    livemode            BOOLEAN NOT NULL DEFAULT TRUE,
    status              TEXT NOT NULL DEFAULT 'active',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_synced_at      TIMESTAMPTZ,
    UNIQUE (tenant_id, stripe_account_id)
);


-- incremental ingestion bookkeeping, one row per object type per tenant
CREATE TABLE IF NOT EXISTS sync_state (
    tenant_id       UUID NOT NULL,
    object_type     TEXT NOT NULL,
    cursor_created  BIGINT,                  -- unix seconds: start of last successful run window
    events_cursor   BIGINT,                  -- unix seconds: last events api position
    last_run_at     TIMESTAMPTZ,
    last_status     TEXT,
    rows_loaded     BIGINT NOT NULL DEFAULT 0,
    last_error      TEXT,
    PRIMARY KEY (tenant_id, object_type)
);


-- every pipeline execution (ingest, snapshots, daily...) is recorded here
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID NOT NULL,
    kind          TEXT NOT NULL,
    params        JSONB NOT NULL DEFAULT '{}',
    status        TEXT NOT NULL DEFAULT 'running',   -- running | success | failed
    started_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at   TIMESTAMPTZ,
    summary       JSONB,
    error         TEXT
);
CREATE INDEX IF NOT EXISTS idx_pipeline_runs_tenant ON pipeline_runs (tenant_id, started_at DESC);


-- fx: usd per 1 unit of currency. global table (not tenant data).
CREATE TABLE IF NOT EXISTS fx_rates (
    rate_date     DATE NOT NULL,
    currency      TEXT NOT NULL,
    usd_per_unit  NUMERIC(24, 10) NOT NULL,
    source        TEXT NOT NULL DEFAULT 'manual',
    PRIMARY KEY (rate_date, currency)
);
