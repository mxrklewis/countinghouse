-- =====================================================================================
-- REVENUE ANALYTICS - TARGET TABLES DDL
-- =====================================================================================
-- Version: 1.0.0
-- Last Updated: 2025-12-20
--
-- ALL IDs: UUID format ✅
-- ALL Timestamps: TIMESTAMPTZ format ✅
-- ALL Dates: DATE format (no timezone needed)
--
-- This file creates all target tables for the revenue analytics system.
-- Run this file once to set up your schema.
-- =====================================================================================

-- =====================================================================================
-- TABLE 1: REVENUE_HEALTH_DAILY
-- =====================================================================================
-- Purpose: Daily revenue health snapshot per customer
-- Granularity: One row per customer × calculation_date
-- Primary Key: (customer_id, calculation_date)
-- =====================================================================================

CREATE TABLE IF NOT EXISTS revenue_health_daily (
    -- ---------------------------------------------------------------------------------
    -- CORE IDENTIFIERS (ALL UUID)
    -- ---------------------------------------------------------------------------------
    customer_id UUID NOT NULL,
    calculation_date DATE NOT NULL,
    account_id UUID,  -- External reference
    
    -- ---------------------------------------------------------------------------------
    -- MRR & ARR
    -- ---------------------------------------------------------------------------------
    current_mrr_usd DECIMAL(15,4) NOT NULL DEFAULT 0.0,
    current_arr_usd DECIMAL(15,4) NOT NULL DEFAULT 0.0,
    
    -- ---------------------------------------------------------------------------------
    -- REVENUE TOTALS
    -- ---------------------------------------------------------------------------------
    total_revenue_30d_usd DECIMAL(15,4) NOT NULL DEFAULT 0.0,
    total_revenue_90d_usd DECIMAL(15,4) NOT NULL DEFAULT 0.0,
    total_revenue_lifetime_usd DECIMAL(15,4) NOT NULL DEFAULT 0.0,
    
    -- ---------------------------------------------------------------------------------
    -- TRANSACTION METRICS
    -- ---------------------------------------------------------------------------------
    avg_transaction_value_usd DECIMAL(15,4) NOT NULL DEFAULT 0.0,
    transaction_count_30d INTEGER NOT NULL DEFAULT 0,
    transaction_count_lifetime INTEGER NOT NULL DEFAULT 0,
    
    -- ---------------------------------------------------------------------------------
    -- SUBSCRIPTION HEALTH
    -- ---------------------------------------------------------------------------------
    active_subscription_count INTEGER NOT NULL DEFAULT 0,
    primary_subscription_status TEXT,
    subscription_tenure_days INTEGER NOT NULL DEFAULT 0,
    
    -- ---------------------------------------------------------------------------------
    -- BILLING DETAILS
    -- ---------------------------------------------------------------------------------
    primary_billing_period TEXT,
    next_billing_date DATE,
    days_until_next_billing INTEGER,
    next_billing_amount_usd DECIMAL(15,4),
    
    -- ---------------------------------------------------------------------------------
    -- HEALTH CLASSIFICATION
    -- ---------------------------------------------------------------------------------
    revenue_health_score DECIMAL(5,2) NOT NULL DEFAULT 0.0 CHECK (revenue_health_score BETWEEN 0 AND 100),
    revenue_health_classification TEXT NOT NULL DEFAULT 'critical' CHECK (revenue_health_classification IN ('healthy', 'stable', 'at_risk', 'critical')),
    
    -- ---------------------------------------------------------------------------------
    -- FLAGS
    -- ---------------------------------------------------------------------------------
    has_active_subscription BOOLEAN NOT NULL DEFAULT FALSE,
    has_multiple_subscriptions BOOLEAN NOT NULL DEFAULT FALSE,
    sufficient_transaction_history BOOLEAN NOT NULL DEFAULT FALSE,
    
    -- ---------------------------------------------------------------------------------
    -- METADATA (ALL TIMESTAMPTZ) ✅
    -- ---------------------------------------------------------------------------------
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
    -- ---------------------------------------------------------------------------------
    -- PRIMARY KEY
    -- ---------------------------------------------------------------------------------
    CONSTRAINT pk_revenue_health_daily PRIMARY KEY (customer_id, calculation_date)
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_rhd_customer_id ON revenue_health_daily (customer_id);
CREATE INDEX IF NOT EXISTS idx_rhd_calc_date ON revenue_health_daily (calculation_date DESC);
CREATE INDEX IF NOT EXISTS idx_rhd_account_id ON revenue_health_daily (account_id) WHERE account_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_rhd_health_score ON revenue_health_daily (revenue_health_score DESC);
CREATE INDEX IF NOT EXISTS idx_rhd_active_subs ON revenue_health_daily (has_active_subscription, calculation_date DESC) WHERE has_active_subscription = TRUE;

-- Table comment
COMMENT ON TABLE revenue_health_daily IS 
'Daily revenue health snapshot per customer. One row per customer × calculation_date. All IDs are UUID, all timestamps are TIMESTAMPTZ.';

-- Column comments
COMMENT ON COLUMN revenue_health_daily.customer_id IS 'Primary key - customer identifier (UUID)';
COMMENT ON COLUMN revenue_health_daily.calculation_date IS 'Primary key - date of calculation (UTC)';
COMMENT ON COLUMN revenue_health_daily.account_id IS 'External account reference (UUID) - not for joining';
COMMENT ON COLUMN revenue_health_daily.revenue_health_score IS 'Composite revenue health score (0-100)';
COMMENT ON COLUMN revenue_health_daily.created_at IS 'Record creation timestamp (TIMESTAMPTZ)';
COMMENT ON COLUMN revenue_health_daily.updated_at IS 'Record last update timestamp (TIMESTAMPTZ)';


-- =====================================================================================
-- TABLE 2: CHURN_RISK_DAILY
-- =====================================================================================
-- Purpose: Daily churn risk signals per customer
-- Granularity: One row per customer × calculation_date
-- Primary Key: (customer_id, calculation_date)
-- =====================================================================================

CREATE TABLE IF NOT EXISTS churn_risk_daily (
    -- ---------------------------------------------------------------------------------
    -- CORE IDENTIFIERS (ALL UUID) ✅
    -- ---------------------------------------------------------------------------------
    customer_id UUID NOT NULL,
    calculation_date DATE NOT NULL,
    account_id UUID,
    
    -- ---------------------------------------------------------------------------------
    -- COMPOSITE CHURN RISK
    -- ---------------------------------------------------------------------------------
    churn_risk_score DECIMAL(5,2) NOT NULL DEFAULT 0.0 CHECK (churn_risk_score BETWEEN 0 AND 100),
    churn_risk_classification TEXT NOT NULL DEFAULT 'low' CHECK (churn_risk_classification IN ('low', 'medium', 'high', 'critical')),
    
    -- ---------------------------------------------------------------------------------
    -- PAYMENT FAILURE SIGNALS
    -- ---------------------------------------------------------------------------------
    payment_failure_risk_score DECIMAL(5,2) NOT NULL DEFAULT 0.0,
    consecutive_payment_failures INTEGER NOT NULL DEFAULT 0,
    days_since_last_failed_payment INTEGER,
    total_failed_payments_30d INTEGER NOT NULL DEFAULT 0,
    
    -- ---------------------------------------------------------------------------------
    -- CARD EXPIRY RISK
    -- ---------------------------------------------------------------------------------
    card_expiry_risk_score DECIMAL(5,2) NOT NULL DEFAULT 0.0,
    days_until_card_expiry INTEGER,
    card_expired BOOLEAN NOT NULL DEFAULT FALSE,
    
    -- ---------------------------------------------------------------------------------
    -- SUBSCRIPTION SIGNALS
    -- ---------------------------------------------------------------------------------
    subscription_past_due BOOLEAN NOT NULL DEFAULT FALSE,
    subscription_paused BOOLEAN NOT NULL DEFAULT FALSE,
    has_cancellation_pending BOOLEAN NOT NULL DEFAULT FALSE,
    days_since_cancel_clicked INTEGER,
    days_until_cancellation INTEGER,
    
    -- ---------------------------------------------------------------------------------
    -- SILENT CHURN INDICATORS
    -- ---------------------------------------------------------------------------------
    is_silent_churn BOOLEAN NOT NULL DEFAULT FALSE,
    silent_churn_days_remaining INTEGER,
    
    -- ---------------------------------------------------------------------------------
    -- TRIAL CONVERSION RISK
    -- ---------------------------------------------------------------------------------
    is_in_trial BOOLEAN NOT NULL DEFAULT FALSE,
    trial_conversion_risk_score DECIMAL(5,2),
    days_until_trial_end INTEGER,
    
    -- ---------------------------------------------------------------------------------
    -- INVOICE/DUNNING SIGNALS
    -- ---------------------------------------------------------------------------------
    overdue_invoice_count INTEGER NOT NULL DEFAULT 0,
    overdue_amount_usd DECIMAL(15,4) NOT NULL DEFAULT 0.0,
    max_overdue_days INTEGER,
    dunning_attempt_count INTEGER NOT NULL DEFAULT 0,
    
    -- ---------------------------------------------------------------------------------
    -- HIGH-VALUE CUSTOMER FLAG
    -- ---------------------------------------------------------------------------------
    is_high_value_customer BOOLEAN NOT NULL DEFAULT FALSE,
    mrr_usd DECIMAL(15,4) NOT NULL DEFAULT 0.0,
    lifetime_value_usd DECIMAL(15,4) NOT NULL DEFAULT 0.0,
    
    -- ---------------------------------------------------------------------------------
    -- ENGAGEMENT SIGNALS (PLACEHOLDERS)
    -- ---------------------------------------------------------------------------------
    email_engagement_declining BOOLEAN,
    days_since_last_login INTEGER,
    
    -- ---------------------------------------------------------------------------------
    -- METADATA (ALL TIMESTAMPTZ) ✅
    -- ---------------------------------------------------------------------------------
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
    -- ---------------------------------------------------------------------------------
    -- PRIMARY KEY
    -- ---------------------------------------------------------------------------------
    CONSTRAINT pk_churn_risk_daily PRIMARY KEY (customer_id, calculation_date)
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_crd_customer_id ON churn_risk_daily (customer_id);
CREATE INDEX IF NOT EXISTS idx_crd_calc_date ON churn_risk_daily (calculation_date DESC);
CREATE INDEX IF NOT EXISTS idx_crd_risk_classification ON churn_risk_daily (churn_risk_classification, calculation_date DESC) WHERE churn_risk_classification IN ('high', 'critical');
CREATE INDEX IF NOT EXISTS idx_crd_high_value_at_risk ON churn_risk_daily (is_high_value_customer, churn_risk_score DESC) WHERE is_high_value_customer = TRUE;
CREATE INDEX IF NOT EXISTS idx_crd_silent_churn ON churn_risk_daily (is_silent_churn, silent_churn_days_remaining ASC) WHERE is_silent_churn = TRUE;
CREATE INDEX IF NOT EXISTS idx_crd_trial_risk ON churn_risk_daily (is_in_trial, trial_conversion_risk_score DESC) WHERE is_in_trial = TRUE;

-- Table comment
COMMENT ON TABLE churn_risk_daily IS 
'Daily churn risk signals per customer. One row per customer × calculation_date. All IDs are UUID, all timestamps are TIMESTAMPTZ.';

-- Column comments
COMMENT ON COLUMN churn_risk_daily.customer_id IS 'Primary key - customer identifier (UUID)';
COMMENT ON COLUMN churn_risk_daily.calculation_date IS 'Primary key - date of calculation (UTC)';
COMMENT ON COLUMN churn_risk_daily.churn_risk_score IS 'Composite churn risk score (0-100, higher = more risk)';
COMMENT ON COLUMN churn_risk_daily.is_silent_churn IS 'Canceled but subscription not yet ended';
COMMENT ON COLUMN churn_risk_daily.is_high_value_customer IS 'Meets high-value criteria (MRR >= $1000 OR LTV >= $10k)';
COMMENT ON COLUMN churn_risk_daily.created_at IS 'Record creation timestamp (TIMESTAMPTZ)';
COMMENT ON COLUMN churn_risk_daily.updated_at IS 'Record last update timestamp (TIMESTAMPTZ)';


-- =====================================================================================
-- TABLE 3: PAYMENT_HEALTH_DAILY
-- =====================================================================================
-- Purpose: Daily payment health and dunning effectiveness per customer
-- Granularity: One row per customer × calculation_date
-- Primary Key: (customer_id, calculation_date)
-- =====================================================================================

CREATE TABLE IF NOT EXISTS payment_health_daily (
    -- ---------------------------------------------------------------------------------
    -- CORE IDENTIFIERS (ALL UUID) ✅
    -- ---------------------------------------------------------------------------------
    customer_id UUID NOT NULL,
    calculation_date DATE NOT NULL,
    
    -- ---------------------------------------------------------------------------------
    -- PAYMENT HEALTH SCORE
    -- ---------------------------------------------------------------------------------
    payment_health_score DECIMAL(5,2) NOT NULL DEFAULT 0.0 CHECK (payment_health_score BETWEEN 0 AND 100),
    payment_health_classification TEXT NOT NULL DEFAULT 'poor' CHECK (payment_health_classification IN ('excellent', 'good', 'fair', 'poor')),
    
    -- ---------------------------------------------------------------------------------
    -- SUCCESS RATES
    -- ---------------------------------------------------------------------------------
    payment_success_rate_30d DECIMAL(5,4) NOT NULL DEFAULT 0.0 CHECK (payment_success_rate_30d BETWEEN 0 AND 1),
    payment_success_rate_90d DECIMAL(5,4) NOT NULL DEFAULT 0.0 CHECK (payment_success_rate_90d BETWEEN 0 AND 1),
    payment_success_rate_lifetime DECIMAL(5,4) NOT NULL DEFAULT 0.0 CHECK (payment_success_rate_lifetime BETWEEN 0 AND 1),
    
    -- ---------------------------------------------------------------------------------
    -- PAYMENT TIMING
    -- ---------------------------------------------------------------------------------
    avg_days_to_payment DECIMAL(8,2),
    median_days_to_payment DECIMAL(8,2),
    longest_payment_delay_days INTEGER,
    
    -- ---------------------------------------------------------------------------------
    -- PAYMENT METHOD ANALYSIS
    -- ---------------------------------------------------------------------------------
    primary_payment_method TEXT,
    payment_method_diversity_count INTEGER NOT NULL DEFAULT 0,
    
    -- ---------------------------------------------------------------------------------
    -- FAILURE ANALYSIS
    -- ---------------------------------------------------------------------------------
    total_failures_30d INTEGER NOT NULL DEFAULT 0,
    total_failures_lifetime INTEGER NOT NULL DEFAULT 0,
    most_common_failure_code TEXT,
    last_failure_date DATE,
    
    -- ---------------------------------------------------------------------------------
    -- DUNNING EFFECTIVENESS
    -- ---------------------------------------------------------------------------------
    dunning_recovery_rate DECIMAL(5,4) CHECK (dunning_recovery_rate IS NULL OR dunning_recovery_rate BETWEEN 0 AND 1),
    avg_dunning_recovery_days DECIMAL(8,2),
    total_dunning_attempts INTEGER NOT NULL DEFAULT 0,
    
    -- ---------------------------------------------------------------------------------
    -- INVOICE HEALTH
    -- ---------------------------------------------------------------------------------
    on_time_payment_rate DECIMAL(5,4) NOT NULL DEFAULT 0.0 CHECK (on_time_payment_rate BETWEEN 0 AND 1),
    avg_invoice_age_days DECIMAL(8,2) NOT NULL DEFAULT 0.0,
    
    -- ---------------------------------------------------------------------------------
    -- METADATA (ALL TIMESTAMPTZ) ✅
    -- ---------------------------------------------------------------------------------
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
    -- ---------------------------------------------------------------------------------
    -- PRIMARY KEY
    -- ---------------------------------------------------------------------------------
    CONSTRAINT pk_payment_health_daily PRIMARY KEY (customer_id, calculation_date)
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_phd_customer_id ON payment_health_daily (customer_id);
CREATE INDEX IF NOT EXISTS idx_phd_calc_date ON payment_health_daily (calculation_date DESC);
CREATE INDEX IF NOT EXISTS idx_phd_health_classification ON payment_health_daily (payment_health_classification, calculation_date DESC);
CREATE INDEX IF NOT EXISTS idx_phd_poor_health ON payment_health_daily (payment_health_score ASC) WHERE payment_health_score < 50;

-- Table comment
COMMENT ON TABLE payment_health_daily IS 
'Daily payment health and dunning effectiveness per customer. One row per customer × calculation_date. All IDs are UUID, all timestamps are TIMESTAMPTZ.';

-- Column comments
COMMENT ON COLUMN payment_health_daily.customer_id IS 'Primary key - customer identifier (UUID)';
COMMENT ON COLUMN payment_health_daily.calculation_date IS 'Primary key - date of calculation (UTC)';
COMMENT ON COLUMN payment_health_daily.payment_health_score IS 'Composite payment health (0-100)';
COMMENT ON COLUMN payment_health_daily.dunning_recovery_rate IS 'Dunning recovery rate (0-1, NULL if insufficient data)';
COMMENT ON COLUMN payment_health_daily.created_at IS 'Record creation timestamp (TIMESTAMPTZ)';
COMMENT ON COLUMN payment_health_daily.updated_at IS 'Record last update timestamp (TIMESTAMPTZ)';


-- =====================================================================================
-- AUTOMATIC TIMESTAMP TRIGGERS
-- =====================================================================================
-- Updates the updated_at column automatically on every UPDATE

-- Create trigger function (shared across all tables)
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Apply triggers to all tables
CREATE TRIGGER trg_revenue_health_daily_updated_at
    BEFORE UPDATE ON revenue_health_daily
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_churn_risk_daily_updated_at
    BEFORE UPDATE ON churn_risk_daily
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER trg_payment_health_daily_updated_at
    BEFORE UPDATE ON payment_health_daily
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();


-- =====================================================================================
-- HELPFUL VIEWS
-- =====================================================================================

-- Latest revenue health for all customers
CREATE OR REPLACE VIEW v_latest_revenue_health AS
SELECT rhd.*
FROM revenue_health_daily rhd
INNER JOIN (
    SELECT customer_id, MAX(calculation_date) as latest_date
    FROM revenue_health_daily
    GROUP BY customer_id
) latest ON rhd.customer_id = latest.customer_id 
         AND rhd.calculation_date = latest.latest_date;

COMMENT ON VIEW v_latest_revenue_health IS 
'Latest revenue health metrics for all customers';


-- High-risk customers (combines churn risk + revenue health)
CREATE OR REPLACE VIEW v_high_risk_customers AS
SELECT 
    crd.customer_id,
    crd.calculation_date,
    crd.churn_risk_score,
    crd.churn_risk_classification,
    crd.is_high_value_customer,
    crd.mrr_usd,
    crd.lifetime_value_usd,
    crd.consecutive_payment_failures,
    crd.is_silent_churn,
    crd.silent_churn_days_remaining,
    rhd.revenue_health_score,
    rhd.has_active_subscription
FROM churn_risk_daily crd
LEFT JOIN revenue_health_daily rhd 
    ON crd.customer_id = rhd.customer_id 
    AND crd.calculation_date = rhd.calculation_date
WHERE crd.churn_risk_classification IN ('high', 'critical')
  AND crd.calculation_date = CURRENT_DATE
ORDER BY 
    crd.is_high_value_customer DESC,
    crd.mrr_usd DESC,
    crd.churn_risk_score DESC;

COMMENT ON VIEW v_high_risk_customers IS 
'Customers at high or critical churn risk with their key metrics';


-- =====================================================================================
-- SAMPLE QUERIES
-- =====================================================================================

-- Query 1: Top 10 customers by MRR
/*
SELECT 
    customer_id,
    current_mrr_usd,
    current_arr_usd,
    revenue_health_score,
    has_active_subscription
FROM revenue_health_daily
WHERE calculation_date = CURRENT_DATE
  AND has_active_subscription = TRUE
ORDER BY current_mrr_usd DESC
LIMIT 10;
*/

-- Query 2: Silent churn alerts
/*
SELECT 
    customer_id,
    mrr_usd,
    silent_churn_days_remaining,
    has_cancellation_pending,
    days_until_cancellation
FROM churn_risk_daily
WHERE is_silent_churn = TRUE
  AND calculation_date = CURRENT_DATE
  AND silent_churn_days_remaining <= 7
ORDER BY silent_churn_days_remaining ASC;
*/

-- Query 3: Payment health summary
/*
SELECT 
    payment_health_classification,
    COUNT(*) as customer_count,
    AVG(payment_health_score) as avg_score,
    AVG(payment_success_rate_lifetime) as avg_success_rate
FROM payment_health_daily
WHERE calculation_date = CURRENT_DATE
GROUP BY payment_health_classification
ORDER BY avg_score DESC;
*/


-- =====================================================================================
-- VERIFICATION QUERIES
-- =====================================================================================
-- Run these after creating tables to verify everything is correct

-- Verify all tables exist
/*
SELECT table_name, table_type
FROM information_schema.tables
WHERE table_schema = 'public'
  AND table_name IN ('revenue_health_daily', 'churn_risk_daily', 'payment_health_daily')
ORDER BY table_name;
*/

-- Verify all indexes exist
/*
SELECT 
    tablename,
    indexname,
    indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN ('revenue_health_daily', 'churn_risk_daily', 'payment_health_daily')
ORDER BY tablename, indexname;
*/

-- Verify column types (confirm UUID and TIMESTAMPTZ)
/*
SELECT 
    table_name,
    column_name,
    data_type,
    is_nullable
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name IN ('revenue_health_daily', 'churn_risk_daily', 'payment_health_daily')
  AND (data_type = 'uuid' OR data_type = 'timestamp with time zone')
ORDER BY table_name, ordinal_position;
*/


-- =====================================================================================
-- DONE!
-- =====================================================================================
-- All tables created with:
-- ✅ ALL IDs as UUID
-- ✅ ALL timestamps as TIMESTAMPTZ
-- ✅ Proper indexes (including partial indexes)
-- ✅ Automatic timestamp triggers
-- ✅ Check constraints for data integrity
-- ✅ Helpful views for common queries
-- =====================================================================================