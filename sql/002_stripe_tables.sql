-- =====================================================================================
-- 002 stripe tables
--   * stripe ids stay as TEXT (debuggable against the dashboard). every row also gets an
--     internal uuid where it is exposed through the api.
--   * pii (name / email / phone) is stored encrypted; *_hash columns allow keyed grouping
--   * raw payloads are stored REDACTED (no pii) so transforms can be replayed without the api
-- =====================================================================================

CREATE TABLE IF NOT EXISTS raw_stripe_objects (
    tenant_id       UUID NOT NULL,
    object_type     TEXT NOT NULL,
    stripe_id       TEXT NOT NULL,
    payload         JSONB NOT NULL,
    stripe_created  TIMESTAMPTZ,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, object_type, stripe_id)
);


CREATE TABLE IF NOT EXISTS accounts (
    tenant_id     UUID NOT NULL,
    id            UUID NOT NULL DEFAULT gen_random_uuid(),
    name          TEXT NOT NULL,
    domain        TEXT,
    grouping_key  TEXT,                       -- e.g. 'domain:acme.com' | 'meta:org_42'; null for manual
    source        TEXT NOT NULL DEFAULT 'auto' CHECK (source IN ('auto', 'manual')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id),
    UNIQUE (tenant_id, grouping_key)
);


CREATE TABLE IF NOT EXISTS customers (
    tenant_id       UUID NOT NULL,
    stripe_id       TEXT NOT NULL,
    id              UUID NOT NULL DEFAULT gen_random_uuid(),
    account_id      UUID REFERENCES accounts(id) ON DELETE SET NULL,
    account_locked  BOOLEAN NOT NULL DEFAULT FALSE,       -- manual assignment, auto grouping leaves it alone

    name_enc        TEXT,
    name_hash       TEXT,
    email_enc       TEXT,
    email_hash      TEXT,
    email_domain    TEXT,
    phone_enc       TEXT,

    country         TEXT,
    city            TEXT,
    currency        TEXT,
    delinquent      BOOLEAN NOT NULL DEFAULT FALSE,
    has_default_payment_method BOOLEAN NOT NULL DEFAULT FALSE,
    metadata        JSONB NOT NULL DEFAULT '{}',          -- whitelisted keys only (config)

    created_at      TIMESTAMPTZ NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, stripe_id),
    UNIQUE (id)
);
CREATE INDEX IF NOT EXISTS idx_customers_account ON customers (tenant_id, account_id);
CREATE INDEX IF NOT EXISTS idx_customers_domain  ON customers (tenant_id, email_domain);


CREATE TABLE IF NOT EXISTS charges (
    tenant_id             UUID NOT NULL,
    stripe_id             TEXT NOT NULL,
    customer_stripe_id    TEXT,
    invoice_stripe_id     TEXT,
    payment_intent_id     TEXT,

    amount_minor          BIGINT NOT NULL,
    amount_refunded_minor BIGINT NOT NULL DEFAULT 0,
    currency              TEXT NOT NULL,
    amount                NUMERIC(20, 4) NOT NULL,          -- major units
    amount_refunded       NUMERIC(20, 4) NOT NULL DEFAULT 0,
    amount_usd            NUMERIC(20, 4),
    amount_refunded_usd   NUMERIC(20, 4),
    fee_usd               NUMERIC(20, 4),
    fx_missing            BOOLEAN NOT NULL DEFAULT FALSE,

    status                TEXT NOT NULL,                    -- succeeded | pending | failed
    paid                  BOOLEAN NOT NULL DEFAULT FALSE,
    refunded              BOOLEAN NOT NULL DEFAULT FALSE,
    disputed              BOOLEAN NOT NULL DEFAULT FALSE,
    failure_code          TEXT,
    decline_reason        TEXT,                             -- outcome.reason (generic_decline, insufficient_funds...)
    risk_level            TEXT,

    payment_method_type   TEXT,
    card_brand            TEXT,
    card_funding          TEXT,
    card_country          TEXT,
    card_last4            TEXT,
    card_exp_month        SMALLINT,
    card_exp_year         SMALLINT,

    livemode              BOOLEAN NOT NULL DEFAULT TRUE,
    created_at            TIMESTAMPTZ NOT NULL,
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, stripe_id)
);
CREATE INDEX IF NOT EXISTS idx_charges_customer ON charges (tenant_id, customer_stripe_id, created_at);
CREATE INDEX IF NOT EXISTS idx_charges_created  ON charges (tenant_id, created_at);


CREATE TABLE IF NOT EXISTS invoices (
    tenant_id               UUID NOT NULL,
    stripe_id               TEXT NOT NULL,
    customer_stripe_id      TEXT,
    subscription_stripe_id  TEXT,

    status                  TEXT NOT NULL,                  -- draft | open | paid | void | uncollectible
    currency                TEXT NOT NULL,
    total_minor             BIGINT NOT NULL DEFAULT 0,
    amount_due_minor        BIGINT NOT NULL DEFAULT 0,
    amount_paid_minor       BIGINT NOT NULL DEFAULT 0,
    amount_remaining_minor  BIGINT NOT NULL DEFAULT 0,
    total_usd               NUMERIC(20, 4),
    amount_due_usd          NUMERIC(20, 4),
    amount_paid_usd         NUMERIC(20, 4),
    amount_remaining_usd    NUMERIC(20, 4),
    fx_missing              BOOLEAN NOT NULL DEFAULT FALSE,

    collection_method       TEXT,
    billing_reason          TEXT,
    attempt_count           INT NOT NULL DEFAULT 0,
    auto_advance            BOOLEAN,
    next_payment_attempt    TIMESTAMPTZ,
    due_date                TIMESTAMPTZ,
    period_start            TIMESTAMPTZ,
    period_end              TIMESTAMPTZ,
    finalized_at            TIMESTAMPTZ,
    paid_at                 TIMESTAMPTZ,

    created_at              TIMESTAMPTZ NOT NULL,
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, stripe_id)
);
CREATE INDEX IF NOT EXISTS idx_invoices_customer ON invoices (tenant_id, customer_stripe_id, created_at);
CREATE INDEX IF NOT EXISTS idx_invoices_status   ON invoices (tenant_id, status);


CREATE TABLE IF NOT EXISTS subscriptions (
    tenant_id             UUID NOT NULL,
    stripe_id             TEXT NOT NULL,
    customer_stripe_id    TEXT NOT NULL,

    status                TEXT NOT NULL,
    collection_method     TEXT,
    currency              TEXT,
    start_date            TIMESTAMPTZ,
    current_period_start  TIMESTAMPTZ,
    current_period_end    TIMESTAMPTZ,
    cancel_at_period_end  BOOLEAN NOT NULL DEFAULT FALSE,
    cancel_at             TIMESTAMPTZ,
    canceled_at           TIMESTAMPTZ,                      -- when the cancellation was requested
    ended_at              TIMESTAMPTZ,                      -- when the subscription actually ended
    cancel_reason         TEXT,                             -- cancellation_requested | payment_failed | payment_disputed
    cancel_feedback       TEXT,
    trial_start           TIMESTAMPTZ,
    trial_end             TIMESTAMPTZ,
    days_until_due        INT,
    has_schedule          BOOLEAN NOT NULL DEFAULT FALSE,
    has_payment_method    BOOLEAN NOT NULL DEFAULT FALSE,

    created_at            TIMESTAMPTZ NOT NULL,
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, stripe_id)
);
CREATE INDEX IF NOT EXISTS idx_subscriptions_customer ON subscriptions (tenant_id, customer_stripe_id);


CREATE TABLE IF NOT EXISTS subscription_items (
    tenant_id               UUID NOT NULL,
    stripe_id               TEXT NOT NULL,
    subscription_stripe_id  TEXT NOT NULL,
    price_id                TEXT,
    product_id              TEXT,
    nickname                TEXT,
    currency                TEXT,
    unit_amount_minor       BIGINT,
    quantity                INT NOT NULL DEFAULT 1,
    billing_interval        TEXT,                           -- day | week | month | year
    interval_count          INT NOT NULL DEFAULT 1,
    usage_based             BOOLEAN NOT NULL DEFAULT FALSE, -- metered / tiered: mrr cannot be derived from list price
    monthly_amount          NUMERIC(20, 4) NOT NULL DEFAULT 0,   -- major units per month
    monthly_usd             NUMERIC(20, 4),
    fx_missing              BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (tenant_id, stripe_id)
);
CREATE INDEX IF NOT EXISTS idx_sub_items_sub ON subscription_items (tenant_id, subscription_stripe_id);
