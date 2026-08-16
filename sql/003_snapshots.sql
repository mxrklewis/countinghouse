-- =====================================================================================
-- 003 daily snapshots (the "operations" layer): one row per entity per calculation_date
-- all money columns are in the reporting currency (usd)
-- =====================================================================================

CREATE TABLE IF NOT EXISTS revenue_health_daily (
    tenant_id                    UUID NOT NULL,
    customer_stripe_id           TEXT NOT NULL,
    calculation_date             DATE NOT NULL,
    account_id                   UUID,

    current_mrr_usd              NUMERIC(20, 4) NOT NULL DEFAULT 0,
    current_arr_usd              NUMERIC(20, 4) NOT NULL DEFAULT 0,
    total_revenue_30d_usd        NUMERIC(20, 4) NOT NULL DEFAULT 0,
    prev_revenue_30d_usd         NUMERIC(20, 4) NOT NULL DEFAULT 0,
    total_revenue_90d_usd        NUMERIC(20, 4) NOT NULL DEFAULT 0,
    total_revenue_lifetime_usd   NUMERIC(20, 4) NOT NULL DEFAULT 0,
    avg_transaction_value_usd    NUMERIC(20, 4),
    transaction_count_30d        INT NOT NULL DEFAULT 0,
    transaction_count_lifetime   INT NOT NULL DEFAULT 0,
    revenue_momentum             NUMERIC(12, 4),

    active_subscription_count    INT NOT NULL DEFAULT 0,
    primary_subscription_status  TEXT,
    primary_billing_period       TEXT,
    subscription_tenure_days     INT,
    next_billing_date            DATE,
    days_until_next_billing      INT,
    next_billing_amount_usd      NUMERIC(20, 4),
    has_active_subscription      BOOLEAN NOT NULL DEFAULT FALSE,
    has_multiple_subscriptions   BOOLEAN NOT NULL DEFAULT FALSE,
    sufficient_history           BOOLEAN NOT NULL DEFAULT FALSE,

    revenue_health_score         NUMERIC(6, 2),
    revenue_health_classification TEXT,

    created_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, customer_stripe_id, calculation_date)
);
CREATE INDEX IF NOT EXISTS idx_rev_health_date ON revenue_health_daily (tenant_id, calculation_date);


CREATE TABLE IF NOT EXISTS payment_health_daily (
    tenant_id                    UUID NOT NULL,
    customer_stripe_id           TEXT NOT NULL,
    calculation_date             DATE NOT NULL,
    account_id                   UUID,

    payment_health_score         NUMERIC(6, 2),
    payment_health_classification TEXT,

    success_rate_30d             NUMERIC(8, 4),
    success_rate_90d             NUMERIC(8, 4),
    success_rate_lifetime        NUMERIC(8, 4),
    attempts_30d                 INT NOT NULL DEFAULT 0,
    failed_30d                   INT NOT NULL DEFAULT 0,
    soft_declines_30d            INT NOT NULL DEFAULT 0,
    hard_declines_30d            INT NOT NULL DEFAULT 0,
    top_failure_reason           TEXT,

    refunded_30d_usd             NUMERIC(20, 4) NOT NULL DEFAULT 0,
    disputed_90d_count           INT NOT NULL DEFAULT 0,
    fees_30d_usd                 NUMERIC(20, 4) NOT NULL DEFAULT 0,

    avg_days_to_payment          NUMERIC(10, 2),
    first_attempt_pay_rate_90d   NUMERIC(8, 4),
    recovered_invoices_30d       INT NOT NULL DEFAULT 0,
    recovered_amount_30d_usd     NUMERIC(20, 4) NOT NULL DEFAULT 0,

    created_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, customer_stripe_id, calculation_date)
);
CREATE INDEX IF NOT EXISTS idx_pay_health_date ON payment_health_daily (tenant_id, calculation_date);


CREATE TABLE IF NOT EXISTS churn_risk_daily (
    tenant_id                    UUID NOT NULL,
    customer_stripe_id           TEXT NOT NULL,
    calculation_date             DATE NOT NULL,
    account_id                   UUID,

    -- rule based score (always present, explainable)
    churn_risk_score             NUMERIC(6, 2),
    churn_risk_classification    TEXT,
    payment_failure_risk_score   NUMERIC(6, 2),
    card_expiry_risk_score       NUMERIC(6, 2),
    cancellation_risk_score      NUMERIC(6, 2),
    subscription_status_risk_score NUMERIC(6, 2),
    dunning_risk_score           NUMERIC(6, 2),
    primary_risk_driver          TEXT,

    consecutive_payment_failures INT NOT NULL DEFAULT 0,
    days_since_last_failed_payment INT,
    days_since_last_success      INT,
    total_failed_payments_30d    INT NOT NULL DEFAULT 0,
    days_until_card_expiry       INT,
    card_expired                 BOOLEAN NOT NULL DEFAULT FALSE,
    subscription_past_due        BOOLEAN NOT NULL DEFAULT FALSE,
    subscription_paused          BOOLEAN NOT NULL DEFAULT FALSE,
    has_cancellation_pending     BOOLEAN NOT NULL DEFAULT FALSE,
    days_since_cancel_clicked    INT,
    days_until_cancellation      INT,
    is_silent_churn              BOOLEAN NOT NULL DEFAULT FALSE,
    is_in_trial                  BOOLEAN NOT NULL DEFAULT FALSE,
    days_until_trial_end         INT,
    trial_without_payment_method BOOLEAN NOT NULL DEFAULT FALSE,
    overdue_invoice_count        INT NOT NULL DEFAULT 0,
    overdue_amount_usd           NUMERIC(20, 4) NOT NULL DEFAULT 0,
    max_overdue_days             INT,
    dunning_attempt_count        INT NOT NULL DEFAULT 0,
    is_high_value_customer       BOOLEAN NOT NULL DEFAULT FALSE,
    mrr_usd                      NUMERIC(20, 4) NOT NULL DEFAULT 0,
    lifetime_value_usd           NUMERIC(20, 4) NOT NULL DEFAULT 0,

    -- model layer (null until a model is trained; shadow models fill probability but not the blend)
    ml_churn_probability         NUMERIC(8, 6),
    ml_risk_score                NUMERIC(6, 2),
    ml_model_version             TEXT,
    ml_model_mode                TEXT,                  -- active | shadow
    ml_top_drivers               JSONB,
    blended_churn_score          NUMERIC(6, 2),
    blended_classification       TEXT,

    created_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, customer_stripe_id, calculation_date)
);
CREATE INDEX IF NOT EXISTS idx_churn_date ON churn_risk_daily (tenant_id, calculation_date);


CREATE TABLE IF NOT EXISTS account_health_daily (
    tenant_id                    UUID NOT NULL,
    account_id                   UUID NOT NULL,
    calculation_date             DATE NOT NULL,

    customer_count               INT NOT NULL DEFAULT 0,
    active_customer_count        INT NOT NULL DEFAULT 0,
    mrr_usd                      NUMERIC(20, 4) NOT NULL DEFAULT 0,
    arr_usd                      NUMERIC(20, 4) NOT NULL DEFAULT 0,
    revenue_30d_usd              NUMERIC(20, 4) NOT NULL DEFAULT 0,
    prev_revenue_30d_usd         NUMERIC(20, 4) NOT NULL DEFAULT 0,
    revenue_momentum             NUMERIC(12, 4),
    payment_success_rate_30d     NUMERIC(8, 4),
    failed_payments_30d          INT NOT NULL DEFAULT 0,
    overdue_amount_usd           NUMERIC(20, 4) NOT NULL DEFAULT 0,
    max_customer_churn_score     NUMERIC(6, 2),
    mrr_weighted_churn_score     NUMERIC(6, 2),
    churn_risk_classification    TEXT,
    at_risk_mrr_usd              NUMERIC(20, 4) NOT NULL DEFAULT 0,
    days_since_last_success      INT,
    health_score                 NUMERIC(6, 2),
    health_classification        TEXT,

    created_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, account_id, calculation_date)
);
CREATE INDEX IF NOT EXISTS idx_acct_health_date ON account_health_daily (tenant_id, calculation_date);


CREATE TABLE IF NOT EXISTS mrr_movements_daily (
    tenant_id             UUID NOT NULL,
    calculation_date      DATE NOT NULL,
    opening_mrr_usd       NUMERIC(20, 4) NOT NULL DEFAULT 0,
    new_mrr_usd           NUMERIC(20, 4) NOT NULL DEFAULT 0,
    expansion_mrr_usd     NUMERIC(20, 4) NOT NULL DEFAULT 0,
    contraction_mrr_usd   NUMERIC(20, 4) NOT NULL DEFAULT 0,
    churned_mrr_usd       NUMERIC(20, 4) NOT NULL DEFAULT 0,
    reactivation_mrr_usd  NUMERIC(20, 4) NOT NULL DEFAULT 0,
    closing_mrr_usd       NUMERIC(20, 4) NOT NULL DEFAULT 0,
    net_new_mrr_usd       NUMERIC(20, 4) NOT NULL DEFAULT 0,
    new_customers         INT NOT NULL DEFAULT 0,
    churned_customers     INT NOT NULL DEFAULT 0,
    reactivated_customers INT NOT NULL DEFAULT 0,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, calculation_date)
);


CREATE TABLE IF NOT EXISTS portfolio_metrics_daily (
    tenant_id                    UUID NOT NULL,
    calculation_date             DATE NOT NULL,

    mrr_usd                      NUMERIC(20, 4) NOT NULL DEFAULT 0,
    arr_usd                      NUMERIC(20, 4) NOT NULL DEFAULT 0,
    active_customers             INT NOT NULL DEFAULT 0,
    arpa_usd                     NUMERIC(20, 4),
    nrr_30d                      NUMERIC(10, 4),
    grr_30d                      NUMERIC(10, 4),
    logo_churn_30d               NUMERIC(10, 4),
    quick_ratio_30d              NUMERIC(10, 4),
    involuntary_churn_share_30d  NUMERIC(10, 4),
    top10_mrr_share              NUMERIC(10, 4),

    payment_success_rate_30d     NUMERIC(10, 4),
    refund_rate_30d              NUMERIC(10, 4),
    dispute_rate_90d             NUMERIC(10, 4),
    fee_rate_30d                 NUMERIC(10, 4),
    recovered_amount_30d_usd     NUMERIC(20, 4),
    recovery_rate_30d            NUMERIC(10, 4),

    at_risk_mrr_usd              NUMERIC(20, 4) NOT NULL DEFAULT 0,
    expiring_card_mrr_30d_usd    NUMERIC(20, 4) NOT NULL DEFAULT 0,
    overdue_amount_usd           NUMERIC(20, 4) NOT NULL DEFAULT 0,
    trialing_customers           INT NOT NULL DEFAULT 0,
    fx_missing_items             INT NOT NULL DEFAULT 0,

    created_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, calculation_date)
);


CREATE TABLE IF NOT EXISTS cohort_retention (
    tenant_id        UUID NOT NULL,
    cohort_month     DATE NOT NULL,
    months_since     INT NOT NULL,
    cohort_size      INT NOT NULL,
    active_customers INT NOT NULL,
    cohort_mrr_usd   NUMERIC(20, 4) NOT NULL DEFAULT 0,
    active_mrr_usd   NUMERIC(20, 4) NOT NULL DEFAULT 0,
    as_of            DATE NOT NULL,
    PRIMARY KEY (tenant_id, cohort_month, months_since)
);


CREATE TABLE IF NOT EXISTS alerts (
    tenant_id          UUID NOT NULL,
    id                 UUID NOT NULL DEFAULT gen_random_uuid(),
    calculation_date   DATE NOT NULL,
    entity_type        TEXT NOT NULL,                  -- customer | account | portfolio
    entity_id          TEXT NOT NULL,
    rule_id            TEXT NOT NULL,
    severity           TEXT NOT NULL,                  -- critical | high | medium | low | info
    category           TEXT,
    impact_type        TEXT,
    message            TEXT NOT NULL,
    insight            TEXT,
    recommendation     TEXT,
    amount_at_risk_usd NUMERIC(20, 4),
    payload            JSONB,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id),
    UNIQUE (tenant_id, calculation_date, entity_type, entity_id, rule_id)
);
CREATE INDEX IF NOT EXISTS idx_alerts_date ON alerts (tenant_id, calculation_date, severity);
