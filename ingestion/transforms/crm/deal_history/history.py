from TABLES import DEAL_STAGE_HISTORY

UPDATE_DEAL_STAGE_HISTORY = []


CREATE_TEMP_TABLE = f"""

    -- 1. find the mismatches
    -- rows where opportunities.stage doesn't match the active deal_stage_history.stage

    CREATE TEMP TABLE stage_mismatches AS

        SELECT 
            o.id AS opportunity_id,
            o.stage AS new_stage,
            dsh.stage AS old_stage,
            dsh.id AS history_id_to_close,
            dsh.stage_entry_date

        FROM opportunities o

        LEFT JOIN {DEAL_STAGE_HISTORY} dsh 
            ON o.id = dsh.opportunity_id AND dsh.stage_exit_date IS NULL

        WHERE o.stage != dsh.stage 
        OR dsh.id IS NULL; -- this OR condition also catches brand new rows in the 'opportunities' table

"""


CLOSE_OLD_RECORDS = f"""
    -- 2. close out the old history records for those mismatches
    UPDATE {DEAL_STAGE_HISTORY}

    SET 
        stage_exit_date = CURRENT_TIMESTAMP,
        days_in_stage = date_diff('day', stage_entry_date, CURRENT_TIMESTAMP)

    FROM stage_mismatches sm
    WHERE {DEAL_STAGE_HISTORY}.id = sm.history_id_to_close;

"""


INSERT_NEW_RECORDS = f"""
    -- 3. Insert the new history records for the changed (and new) stages
    INSERT INTO {DEAL_STAGE_HISTORY} (
        opportunity_id, 
        stage, 
        previous_stage, 
        stage_entry_date, 
        created_at
    )

    SELECT 
        opportunity_id,
        new_stage,
        old_stage,
        CURRENT_TIMESTAMP,
        CURRENT_TIMESTAMP

    FROM stage_mismatches;

"""


DROP_TABLE = """
    DROP TABLE stage_mismatches;
"""


UPDATE_DEAL_STAGE_HISTORY = [CREATE_TEMP_TABLE, 
                             CLOSE_OLD_RECORDS, 
                             INSERT_NEW_RECORDS, 
                             DROP_TABLE]
