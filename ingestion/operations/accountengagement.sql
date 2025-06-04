"""
Account Engagement Daily
"""

CREATE TABLE IF NOT EXISTS account_engagement_daily (
    
-- -------------------------------------------------------------------------------------
--  IDENTIFIERS
-- -------------------------------------------------------------------------------------
    account_id UUID NOT NULL,
    calculation_date DATE NOT NULL,
    
-- -------------------------------------------------------------------------------------
--  ACTIVITY METRICS
-- -------------------------------------------------------------------------------------
    emails_sent_count INTEGER,
    emails_received_count INTEGER,
    email_reply_rate DECIMAL(5, 2),
    meetings_count INTEGER,
    unique_contacts_touched INTEGER,
    engagement_balance DECIMAL(5, 2),
    opportunity_activity_ratio DECIMAL(5, 2),
    total_touchpoints INTEGER,
    activities_last_7d INTEGER,
    activities_last_30d INTEGER,
    days_since_last_activity INTEGER,
    engagement_trend TEXT,
    
-- -------------------------------------------------------------------------------------
--  TRANSACTION METRICS
-- ------------------------------------------------------------------------------------- 
    transaction_count_7d INTEGER,
    transaction_count_30d INTEGER,
    transaction_count_90d INTEGER,
    transaction_value_7d DECIMAL(15, 2),
    transaction_value_30d DECIMAL(15, 2),
    transaction_value_90d DECIMAL(15, 2),
    avg_transaction_size DECIMAL(15, 2),
    days_since_last_transaction INTEGER,
    days_since_first_transaction INTEGER,
    transaction_trend TEXT,
    payment_success_rate DECIMAL(5, 2),
    payment_pending_rate DECIMAL(5, 2),
    payment_failed_rate DECIMAL(5, 2),
    
-- -------------------------------------------------------------------------------------
--  SCORES
-- -------------------------------------------------------------------------------------
    engagement_score DECIMAL(5, 2),
    account_health_score DECIMAL(5, 2),
    composite_score DECIMAL(5, 2),

-- -------------------------------------------------------------------------------------
--  CLASSIFICATION
-- -------------------------------------------------------------------------------------    
    is_ghost_risk BOOLEAN,
    is_health_risk BOOLEAN,
    account_status TEXT,
    
-- -------------------------------------------------------------------------------------
--  METADATA
-- -------------------------------------------------------------------------------------
    created_date TIMESTAMPTZ NOT NULL,
    updated_date TIMESTAMPTZ NOT NULL,
    
-- -------------------------------------------------------------------------------------
--  CONSTRAINTS
-- -------------------------------------------------------------------------------------
    PRIMARY KEY (account_id, calculation_date)
);


  
-- =====================================================================================
--  INDEXES FOR OPTIMAL QUERY PERFORMANCE
-- =====================================================================================

-- calculation date (for time-series queries)
CREATE INDEX IF NOT EXISTS idx_aed_calc_date 
    ON account_engagement_daily(calculation_date);

-- account id (for single account history)
CREATE INDEX IF NOT EXISTS idx_aed_account_id 
    ON account_engagement_daily(account_id);

-- engagement score (for segmentation and filtering)
CREATE INDEX IF NOT EXISTS idx_aed_engagement_score 
    ON account_engagement_daily(engagement_score);

-- health score (for health-based filtering)
CREATE INDEX IF NOT EXISTS idx_aed_health_score 
    ON account_engagement_daily(account_health_score);

-- composite score (for overall prioritization)
CREATE INDEX IF NOT EXISTS idx_aed_composite_score 
    ON account_engagement_daily(composite_score);

-- account status (for classification-based queries)
CREATE INDEX IF NOT EXISTS idx_aed_account_status 
    ON account_engagement_daily(account_status);

-- activities last 7d (for velocity analysis)
CREATE INDEX IF NOT EXISTS idx_aed_activities_7d 
    ON account_engagement_daily(activities_last_7d);

-- transaction count 30d (for revenue velocity analysis)
CREATE INDEX IF NOT EXISTS idx_aed_transaction_count_30d 
    ON account_engagement_daily(transaction_count_30d);



  
-- =====================================================================================
--  COMMENTS
-- =====================================================================================

COMMENT ON TABLE account_engagement_daily IS 
    'daily time-series snapshots of account engagement and health metrics';

COMMENT ON COLUMN account_engagement_daily.account_id IS 
    'unique account identifier';

COMMENT ON COLUMN account_engagement_daily.calculation_date IS 
    'date for which metrics were calculated';

COMMENT ON COLUMN account_engagement_daily.engagement_score IS 
    'communication behavior score (0-100) based on emails, meetings, touchpoints';

COMMENT ON COLUMN account_engagement_daily.account_health_score IS 
    'financial behavior score (0-100) based on transactions, revenue, payment reliability';

COMMENT ON COLUMN account_engagement_daily.composite_score IS 
    'holistic account score (0-100) combining engagement and health';

COMMENT ON COLUMN account_engagement_daily.account_status IS 
    'classification: healthy_engaged, healthy_disengaged, engaged_at_risk, at_risk, critical, ghost';

COMMENT ON COLUMN account_engagement_daily.activities_last_7d IS 
    'total activity count in past 7 days (for velocity analysis)';

COMMENT ON COLUMN account_engagement_daily.activities_last_30d IS 
    'total activity count in past 30 days (for velocity analysis)';

COMMENT ON COLUMN account_engagement_daily.transaction_count_7d IS 
    'transaction count in past 7 days';

COMMENT ON COLUMN account_engagement_daily.transaction_count_30d IS 
    'transaction count in past 30 days';

COMMENT ON COLUMN account_engagement_daily.transaction_count_90d IS 
    'transaction count in past 90 days';