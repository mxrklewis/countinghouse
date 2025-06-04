"""
Deal Health Daily
"""


CREATE TABLE IF NOT EXISTS deal_health_daily (
    
-- ---------------------------------------------------------------------------------
-- PRIMARY IDENTIFIERS
-- ---------------------------------------------------------------------------------
    opportunity_id UUID NOT NULL,
    calculation_date DATE NOT NULL,
    account_id UUID,
    
-- ---------------------------------------------------------------------------------
-- DEAL SNAPSHOT FIELDS
-- ---------------------------------------------------------------------------------
    current_stage INTEGER NOT NULL CHECK (current_stage BETWEEN 0 AND 6),
    deal_amount_usd NUMERIC(15, 2),
    expected_close_date DATE,
    days_since_created INTEGER NOT NULL DEFAULT 0,
    days_to_expected_close INTEGER,
    
-- ---------------------------------------------------------------------------------
-- STAGE-SPECIFIC METRICS
-- ---------------------------------------------------------------------------------
    stage_duration_days INTEGER NOT NULL DEFAULT 0,
    stage_duration_percentile NUMERIC(5, 2),  -- 0-100
    has_regressed BOOLEAN NOT NULL DEFAULT false,
    
-- ---------------------------------------------------------------------------------
-- ACTIVITY METRICS
-- ---------------------------------------------------------------------------------
    activities_last_7_days INTEGER NOT NULL DEFAULT 0,
    activities_last_30_days INTEGER NOT NULL DEFAULT 0,
    opp_specific_activity_count INTEGER NOT NULL DEFAULT 0,
    days_since_last_activity INTEGER,
    activity_attribution_confidence NUMERIC(4, 3) NOT NULL DEFAULT 0.0,  -- 0-1
    
-- ---------------------------------------------------------------------------------
-- TRANSACTION METRICS
-- ---------------------------------------------------------------------------------
    total_transacted_amount_usd NUMERIC(15, 2) NOT NULL DEFAULT 0.0,
    transaction_fulfillment_rate NUMERIC(4, 3),  -- 0-1+ (can exceed 1.0)
    transactions_last_30_days INTEGER NOT NULL DEFAULT 0,
    
-- ---------------------------------------------------------------------------------
-- FORECAST RELIABILITY
-- ---------------------------------------------------------------------------------
    forecast_stability_score NUMERIC(5, 2),  -- 0-100
    close_date_slip_days INTEGER,
    
-- ---------------------------------------------------------------------------------
-- COMPOSITE SCORES
-- ---------------------------------------------------------------------------------
    health_score NUMERIC(5, 2) NOT NULL DEFAULT 50.0 CHECK (health_score BETWEEN 0 AND 100),
    risk_level TEXT NOT NULL CHECK (risk_level IN ('low', 'medium', 'high', 'critical')),
    stage_velocity_score NUMERIC(5, 2) NOT NULL DEFAULT 0.0 CHECK (stage_velocity_score BETWEEN 0 AND 100),
    engagement_momentum TEXT NOT NULL CHECK (engagement_momentum IN ('accelerating', 'stable', 'declining', 'stalled', 'unknown')),
    data_completeness_score NUMERIC(5, 2) NOT NULL DEFAULT 0.0 CHECK (data_completeness_score BETWEEN 0 AND 100),
    
-- ---------------------------------------------------------------------------------
-- BOOLEAN FLAGS
-- ---------------------------------------------------------------------------------
    is_stalled BOOLEAN NOT NULL DEFAULT false,
    is_at_risk BOOLEAN NOT NULL DEFAULT false,
    needs_attention BOOLEAN NOT NULL DEFAULT false,
    
-- ---------------------------------------------------------------------------------
-- METADATA
-- ---------------------------------------------------------------------------------
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
-- ---------------------------------------------------------------------------------
-- PRIMARY KEY
-- ---------------------------------------------------------------------------------
    CONSTRAINT pk_deal_health_daily PRIMARY KEY (opportunity_id, calculation_date)
);




-- =====================================================================================
--  INDEXES FOR OPTIMAL QUERY PERFORMANCE
-- =====================================================================================

-- Time-series queries (most common access pattern)
CREATE INDEX IF NOT EXISTS idx_dhd_calc_date 
    ON deal_health_daily (calculation_date DESC);

-- Opportunity-specific lookups
CREATE INDEX IF NOT EXISTS idx_dhd_opp_id 
    ON deal_health_daily (opportunity_id);

-- Risk-based filtering and alerting
CREATE INDEX IF NOT EXISTS idx_dhd_risk_level 
    ON deal_health_daily (risk_level, calculation_date DESC);

-- Alert queries (partial index for efficiency)
CREATE INDEX IF NOT EXISTS idx_dhd_flags 
    ON deal_health_daily (is_stalled, is_at_risk, needs_attention)
    WHERE is_stalled = true OR is_at_risk = true OR needs_attention = true;

-- Stage-based analytics
CREATE INDEX IF NOT EXISTS idx_dhd_stage 
    ON deal_health_daily (current_stage, calculation_date DESC);

-- Health score distribution queries
CREATE INDEX IF NOT EXISTS idx_dhd_health_score 
    ON deal_health_daily (health_score DESC);

-- Account-level rollups
CREATE INDEX IF NOT EXISTS idx_dhd_account_id 
    ON deal_health_daily (account_id, calculation_date DESC)
    WHERE account_id IS NOT NULL;

-- Composite index for dashboard queries (high-priority deals)
CREATE INDEX IF NOT EXISTS idx_dhd_priority_deals 
    ON deal_health_daily (calculation_date DESC, risk_level, health_score)
    WHERE needs_attention = true;



  
-- =====================================================================================
--  COMMENTS
-- =====================================================================================

COMMENT ON TABLE deal_health_daily IS 
'Daily time-series snapshot of opportunity health metrics. One row per opportunity x calculation_date. Used for trend analysis, alerting, and ML training data.';

COMMENT ON COLUMN deal_health_daily.opportunity_id IS 
'Foreign key to opportunities table';

COMMENT ON COLUMN deal_health_daily.calculation_date IS 
'Date these metrics were calculated (UTC)';

COMMENT ON COLUMN deal_health_daily.current_stage IS 
'Pipeline stage at calculation time: 0=closed_lost, 1-5=active, 6=closed_won';

COMMENT ON COLUMN deal_health_daily.health_score IS 
'Composite health score (0-100). Higher = healthier deal.';

COMMENT ON COLUMN deal_health_daily.risk_level IS 
'Risk classification: low, medium, high, critical';

COMMENT ON COLUMN deal_health_daily.activity_attribution_confidence IS 
'Confidence that activities are correctly attributed to this opportunity (0-1). Lower values indicate ambiguity in account-level activities.';

COMMENT ON COLUMN deal_health_daily.transaction_fulfillment_rate IS 
'Ratio of transacted amount to deal amount (0-1+). Can exceed 1.0 if over-delivered.';

COMMENT ON COLUMN deal_health_daily.stage_duration_percentile IS 
'Percentile ranking vs historical stage durations (0-100). Higher = slower than peers.';

COMMENT ON COLUMN deal_health_daily.engagement_momentum IS 
'Activity trend: accelerating (improving), stable, declining, or stalled';