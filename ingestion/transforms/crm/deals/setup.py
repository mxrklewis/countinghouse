# we use pg_user : this is a persisted attached table

from TABLES import DEAL_MATCHES


# PERFORM A MANUAL ON CONFLICT (ATTACH DOES NOT CARRY OVER PKEY)

INSERT_DEAL_MATCHES = f"""

    DELETE FROM {DEAL_MATCHES} 

    WHERE id IN (
        SELECT id   
        FROM deal_links_weighted
        WHERE auto_accept
    );

    
    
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
    WHERE auto_accept; -- true

"""