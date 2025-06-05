"""
Revenue Health Daily
"""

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
-- METADATA (ALL TIMESTAMPTZ) 
-- ---------------------------------------------------------------------------------
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
-- ---------------------------------------------------------------------------------
-- PRIMARY KEY
-- ---------------------------------------------------------------------------------
    CONSTRAINT pk_revenue_health_daily PRIMARY KEY (customer_id, calculation_date)
);

  

-- =====================================================================================
--  INDEXES FOR OPTIMAL QUERY PERFORMANCE
-- =====================================================================================
CREATE INDEX IF NOT EXISTS idx_rhd_customer_id 
  ON revenue_health_daily (customer_id);

CREATE INDEX IF NOT EXISTS idx_rhd_calc_date 
  ON revenue_health_daily (calculation_date DESC);

CREATE INDEX IF NOT EXISTS idx_rhd_account_id 
  ON revenue_health_daily (account_id) WHERE account_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_rhd_health_score 
  ON revenue_health_daily (revenue_health_score DESC);

CREATE INDEX IF NOT EXISTS idx_rhd_active_subs 
  ON revenue_health_daily (has_active_subscription, calculation_date DESC) WHERE has_active_subscription = TRUE;




-- =====================================================================================
--  COMMENTS
-- =====================================================================================
  
-- Table comment
COMMENT ON TABLE revenue_health_daily IS 
'Daily revenue health snapshot per customer. One row per customer × calculation_date. All IDs are UUID, all timestamps are TIMESTAMPTZ.';

  
-- Column comments
COMMENT ON COLUMN revenue_health_daily.customer_id IS
  'Primary key - customer identifier (UUID)';

COMMENT ON COLUMN revenue_health_daily.calculation_date IS 
  'Primary key - date of calculation (UTC)';

COMMENT ON COLUMN revenue_health_daily.account_id IS 
  'External account reference (UUID) - not for joining';

COMMENT ON COLUMN revenue_health_daily.revenue_health_score IS 
  'Composite revenue health score (0-100)';

COMMENT ON COLUMN revenue_health_daily.created_at IS 
  'Record creation timestamp (TIMESTAMPTZ)';

COMMENT ON COLUMN revenue_health_daily.updated_at IS 
  'Record last update timestamp (TIMESTAMPTZ)';