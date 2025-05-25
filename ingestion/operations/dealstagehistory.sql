-- =====================================================================================
-- STAGE HISTORY TABLE (CORRECTED)
-- =====================================================================================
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

-- Indexes
CREATE INDEX IF NOT EXISTS idx_stage_history_opp_id ON deal_stage_history(opportunity_id);
CREATE INDEX IF NOT EXISTS idx_stage_history_stage_entry ON deal_stage_history(stage_entry_date);
CREATE INDEX IF NOT EXISTS idx_stage_history_current_stage ON deal_stage_history(opportunity_id, stage) 
    WHERE stage_exit_date IS NULL;  -- Partial index for current stage queries




-- =====================================================================================
-- TRIGGER FUNCTION (CORRECTED)
-- =====================================================================================
CREATE OR REPLACE FUNCTION update_stage_history()
RETURNS TRIGGER AS $$
BEGIN
    -- Only run if stage actually changed
    IF (TG_OP = 'INSERT') OR (OLD.stage IS DISTINCT FROM NEW.stage) THEN
        
        -- Close out previous stage entry and calculate days_in_stage
        IF TG_OP = 'UPDATE' THEN
            UPDATE deal_stage_history
            SET 
                stage_exit_date = NEW.updated_date,
                days_in_stage = EXTRACT(DAY FROM NEW.updated_date - stage_entry_date)::INTEGER
            WHERE opportunity_id = NEW.id
              AND stage_exit_date IS NULL;
        END IF;
        
        -- Insert new stage entry
        INSERT INTO deal_stage_history (
            opportunity_id,
            stage,
            previous_stage,
            stage_entry_date,
        ) VALUES (
            NEW.id,
            NEW.stage,
            CASE WHEN TG_OP = 'UPDATE' THEN OLD.stage ELSE NULL END,
            COALESCE(NEW.updated_date, CURRENT_TIMESTAMP),
            -- Add user tracking later
        );
    END IF;
    
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Attach trigger
DROP TRIGGER IF EXISTS trg_opportunity_stage_change ON opportunities;
CREATE TRIGGER trg_opportunity_stage_change
    AFTER INSERT OR UPDATE OF stage ON opportunities
    FOR EACH ROW
    EXECUTE FUNCTION update_stage_history();






-- =====================================================================================
--  BACKFILL : Backfill existing opportunities (creates initial history entries)
-- =====================================================================================

INSERT INTO deal_stage_history (
    opportunity_id,
    stage,
    previous_stage,
    stage_entry_date,
    change_reason
)
SELECT 
    id,
    stage,
    NULL,
    COALESCE(created_date, CURRENT_TIMESTAMP),
    'Initial backfill'
FROM opportunities
WHERE NOT EXISTS (
    SELECT 1 FROM deal_stage_history 
    WHERE deal_stage_history.opportunity_id = opportunities.id
);

-- STEP 7: Verify migration
SELECT 
    COUNT(DISTINCT opportunity_id) as opportunities_with_history,
    COUNT(*) as total_history_records
FROM deal_stage_history;