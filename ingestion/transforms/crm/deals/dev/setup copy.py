# we use pg_user : this is a persisted attached table

from TABLES import DEAL_MATCHES


INSERT_DEAL_MATCHES = f"""

    INSERT INTO {DEAL_MATCHES} (
        id, deal_id, account_id, contact_id, raw_score, match_quality, status, matched_at
    )

    SELECT 
        id,
        deal_id,
        account_id,
        contact_id,
        total_confidence_score AS raw_score,
        match_quality,
        'auto_accepted' AS status,
        matched_at

    FROM deal_links_weighted
    WHERE auto_accept -- true

    ON CONFLICT (id)
    DO UPDATE SET  
        account_id = EXCLUDED.account_id,
        contact_id = EXCLUDED.contact_id,
        raw_score = EXCLUDED.raw_score,
        status = EXCLUDED.status,
        matched_at = EXCLUDED.matched_at;

"""