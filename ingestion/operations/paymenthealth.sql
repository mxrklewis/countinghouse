"""
Payment Health Daily
"""

CREATE TABLE IF NOT EXISTS payment_health_daily (

-- ---------------------------------------------------------------------------------
-- CORE IDENTIFIERS (ALL UUID) 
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
-- METADATA (ALL TIMESTAMPTZ) 
-- ---------------------------------------------------------------------------------
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
-- ---------------------------------------------------------------------------------
-- PRIMARY KEY
-- ---------------------------------------------------------------------------------
    CONSTRAINT pk_payment_health_daily PRIMARY KEY (customer_id, calculation_date)
);



-- =====================================================================================
--  INDEXES FOR OPTIMAL QUERY PERFORMANCE
-- =====================================================================================
  
CREATE INDEX IF NOT EXISTS idx_phd_customer_id 
  ON payment_health_daily (customer_id);

CREATE INDEX IF NOT EXISTS idx_phd_calc_date
  ON payment_health_daily (calculation_date DESC);

CREATE INDEX IF NOT EXISTS idx_phd_health_classification
  ON payment_health_daily (payment_health_classification, calculation_date DESC);

CREATE INDEX IF NOT EXISTS idx_phd_poor_health 
  ON payment_health_daily (payment_health_score ASC) WHERE payment_health_score < 50;



  
-- =====================================================================================
--  COMMENTS
-- =====================================================================================
  
-- Table comment
COMMENT ON TABLE payment_health_daily IS 
'Daily payment health and dunning effectiveness per customer. One row per customer × calculation_date. All IDs are UUID, all timestamps are TIMESTAMPTZ.';

-- Column comments
COMMENT ON COLUMN payment_health_daily.customer_id IS 
  'Primary key - customer identifier (UUID)';

COMMENT ON COLUMN payment_health_daily.calculation_date IS 
  'Primary key - date of calculation (UTC)';

COMMENT ON COLUMN payment_health_daily.payment_health_score IS 
  'Composite payment health (0-100)';

COMMENT ON COLUMN payment_health_daily.dunning_recovery_rate IS 
  'Dunning recovery rate (0-1, NULL if insufficient data)';

COMMENT ON COLUMN payment_health_daily.created_at IS 
  'Record creation timestamp (TIMESTAMPTZ)';

COMMENT ON COLUMN payment_health_daily.updated_at IS
  'Record last update timestamp (TIMESTAMPTZ)';