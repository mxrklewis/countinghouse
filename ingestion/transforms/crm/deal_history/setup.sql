CREATE TABLE IF NOT EXISTS deal_stage_history (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    opportunity_id UUID NOT NULL,
    
    stage INTEGER NOT NULL,
    previous_stage INTEGER,
    
    stage_entry_date TIMESTAMPTZ NOT NULL,
    stage_exit_date TIMESTAMPTZ,
    
    days_in_stage INTEGER,  -- ✅ REGULAR COLUMN - calculated by trigger when stage closes
    
    change_reason TEXT DEFAULT 'Unknown',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
    CONSTRAINT valid_stage CHECK (stage BETWEEN 0 AND 6),
    CONSTRAINT valid_stage_transition CHECK (
        previous_stage IS NULL OR previous_stage BETWEEN 0 AND 6
    )
);


-- indexes
CREATE INDEX IF NOT EXISTS idx_stage_history_opp_id ON deal_stage_history(opportunity_id);
CREATE INDEX IF NOT EXISTS idx_stage_history_stage_entry ON deal_stage_history(stage_entry_date);
CREATE INDEX IF NOT EXISTS idx_stage_history_current_stage ON deal_stage_history(opportunity_id, stage) 
    WHERE stage_exit_date IS NULL;  -- partial index for current stage queries