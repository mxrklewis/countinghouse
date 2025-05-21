from TABLES import DEAL_STAGE_HISTORY

# list of queries at the bottom 
DEAL_STAGE_BACKFILL = []


BACKFILL = f"""
    INSERT INTO {DEAL_STAGE_HISTORY} (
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

    FROM opportunities o

    WHERE NOT EXISTS (
        SELECT 
            1 
        FROM {DEAL_STAGE_HISTORY} dsh
        WHERE dsh.opportunity_id = o.id
    );
"""


VERIFY_MIGRATION = f"""
    SELECT 
        COUNT(DISTINCT opportunity_id) as unique_opportunities,
        COUNT(*) as total_records
    FROM {DEAL_STAGE_HISTORY};
"""



DEAL_STAGE_BACKFILL = [BACKFILL, VERIFY_MIGRATION]