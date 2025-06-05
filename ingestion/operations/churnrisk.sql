"""
Churn Risk Daily
"""

CREATE TABLE IF NOT EXISTS churn_risk_daily (

-- ---------------------------------------------------------------------------------
-- CORE IDENTIFIERS (ALL UUID) 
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
-- METADATA (ALL TIMESTAMPTZ) 
-- ---------------------------------------------------------------------------------
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
-- ---------------------------------------------------------------------------------
-- PRIMARY KEY
-- ---------------------------------------------------------------------------------
    CONSTRAINT pk_churn_risk_daily PRIMARY KEY (customer_id, calculation_date)
);




-- =====================================================================================
--  INDEXES FOR OPTIMAL QUERY PERFORMANCE
-- =====================================================================================
CREATE INDEX IF NOT EXISTS idx_crd_customer_id 
  ON churn_risk_daily (customer_id);

CREATE INDEX IF NOT EXISTS idx_crd_calc_date 
  ON churn_risk_daily (calculation_date DESC);

CREATE INDEX IF NOT EXISTS idx_crd_risk_classification 
  ON churn_risk_daily (churn_risk_classification, calculation_date DESC) 
  WHERE churn_risk_classification IN ('high', 'critical');

CREATE INDEX IF NOT EXISTS idx_crd_high_value_at_risk 
  ON churn_risk_daily (is_high_value_customer, churn_risk_score DESC) 
  WHERE is_high_value_customer = TRUE;

CREATE INDEX IF NOT EXISTS idx_crd_silent_churn 
  ON churn_risk_daily (is_silent_churn, silent_churn_days_remaining ASC) 
  WHERE is_silent_churn = TRUE;

CREATE INDEX IF NOT EXISTS idx_crd_trial_risk
  ON churn_risk_daily (is_in_trial, trial_conversion_risk_score DESC) 
  WHERE is_in_trial = TRUE;



-- =====================================================================================
--  COMMENTS
-- =====================================================================================
  
-- Table comment
COMMENT ON TABLE churn_risk_daily IS 
'Daily churn risk signals per customer. One row per customer × calculation_date. All IDs are UUID, all timestamps are TIMESTAMPTZ.';

  
-- Column comments
COMMENT ON COLUMN churn_risk_daily.customer_id IS 
  'Primary key - customer identifier (UUID)';

COMMENT ON COLUMN churn_risk_daily.calculation_date IS 
  'Primary key - date of calculation (UTC)';

COMMENT ON COLUMN churn_risk_daily.churn_risk_score IS 
  'Composite churn risk score (0-100, higher = more risk)';

COMMENT ON COLUMN churn_risk_daily.is_silent_churn IS 
  'Canceled but subscription not yet ended';

COMMENT ON COLUMN churn_risk_daily.is_high_value_customer IS 
  'Meets high-value criteria (MRR >= $1000 OR LTV >= $10k)';

COMMENT ON COLUMN churn_risk_daily.created_at IS 
  'Record creation timestamp (TIMESTAMPTZ)';

COMMENT ON COLUMN churn_risk_daily.updated_at IS 
  'Record last update timestamp (TIMESTAMPTZ)';