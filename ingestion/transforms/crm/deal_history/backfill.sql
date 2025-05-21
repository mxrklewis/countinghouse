
INSERT INTO deal_stage_history (
    opportunity_id,
    stage,
    previous_stage,
    stage_entry_date,
    change_reason
)

-- here, check the dates - change if we get a new column in opportunities for stage history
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


-- verify migration
SELECT 
    COUNT(DISTINCT opportunity_id) as opportunities_with_history,
    COUNT(*) as total_history_records
FROM deal_stage_history;