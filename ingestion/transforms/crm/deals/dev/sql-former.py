DEAL_LINKS_TABLE = """
    CREATE TABLE deal_links_weighted (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        
        -- Foreign keys
        deal_id UUID NOT NULL REFERENCES raw_deals(id),
        account_id UUID NOT NULL REFERENCES accounts(id),
        contact_id UUID REFERENCES contacts(id),
        
        -- Original deal data (for reference)
        deal_name TEXT NOT NULL,
        
        -- Matched entities (denormalized for easy access)
        matched_account_name TEXT NOT NULL,
        matched_contact_name TEXT,
        matched_contact_email TEXT,
        
        -- Account signal details
        account_signal_type TEXT NOT NULL,
        account_confidence NUMERIC(5,2) NOT NULL,
        account_evidence JSON,
        
        -- Contact signal details (nullable for account-only matches)
        contact_signal_type TEXT,
        contact_confidence NUMERIC(5,2),
        contact_evidence JSON,
        
        -- Bonuses breakdown
        temporal_bonuses JSON NOT NULL,
        strategy_bonus INTEGER NOT NULL,
        distinctiveness_bonus INTEGER NOT NULL,
        relationship_bonus INTEGER NOT NULL,
        
        -- Final score
        total_confidence_score NUMERIC(6,2) NOT NULL,
        
        -- Classification
        match_quality TEXT NOT NULL CHECK (match_quality IN ('LOCK', 'HIGH', 'MEDIUM', 'LOW', 'REVIEW')),
        auto_accept BOOLEAN DEFAULT FALSE,
        
        -- Review workflow
        review_status TEXT DEFAULT 'pending' CHECK (review_status IN ('pending', 'approved', 'rejected', 'uncertain')),
        reviewed_by UUID,
        reviewed_at TIMESTAMP WITH TIME ZONE,
        
        -- Metadata
        matched_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        
        -- Prevent duplicates
        UNIQUE(deal_id)
    );

"""




DEAL_LINKING_ENGINE = """

WITH 

-- ---------------------------------------------------------------------------
-- STEP 1: CALCULATE WORD FREQUENCY (TF-IDF)
-- ---------------------------------------------------------------------------
deal_all_words AS (
    SELECT 
        d.id as deal_id,
        unnest(string_to_array(
            LOWER(REGEXP_REPLACE(COALESCE(d.deal_name, ''), '[^\w\s]', ' ', 'g')), 
            ' '
        )) as word
    FROM raw_deals d
),

word_frequency AS (
    SELECT 
        word,
        COUNT(*) as frequency,
        COUNT(DISTINCT deal_id) as deal_count
    FROM deal_all_words
    WHERE LENGTH(word) >= 3
    GROUP BY word
),

word_weights AS (
    SELECT 
        word,
        frequency,
        CASE 
            WHEN deal_count <= 3 THEN 10
            WHEN deal_count <= 10 THEN 5
            WHEN deal_count <= 50 THEN 2
            ELSE 0
        END as weight
    FROM word_frequency
),

-- ---------------------------------------------------------------------------
-- STEP 2: COMMON FIRST NAMES DATABASE
-- ---------------------------------------------------------------------------
common_first_names AS (
    SELECT unnest(ARRAY[
        'john', 'james', 'michael', 'robert', 'david', 'william', 'richard', 'joseph',
        'thomas', 'charles', 'mary', 'patricia', 'jennifer', 'linda', 'barbara', 'elizabeth',
        'sarah', 'susan', 'karen', 'nancy', 'lisa', 'betty', 'margaret', 'sandra', 'ashley',
        'emily', 'jessica', 'amanda', 'melissa', 'max', 'alex', 'sam', 'chris', 'pat'
    ]) as name
),

-- ---------------------------------------------------------------------------
-- STEP 3: DEAL PREPARATION WITH PRIMARY ENTITY
-- ---------------------------------------------------------------------------
deal_prep AS (
    SELECT 
        d.id as deal_id,
        d.deal_name as original_name,
        d.date_created as deal_created,
        
        TRIM(REGEXP_REPLACE(LOWER(COALESCE(d.deal_name, '')), '[^\w\s]', ' ', 'g')) as name_clean,
        
        -- Primary entity: first 2-4 words before stop patterns
        TRIM(REGEXP_REPLACE(
            CASE 
                WHEN d.deal_name ~* ' for | at | with | - | deal| project| campaign| initiative' THEN
                    SUBSTRING(d.deal_name, 1, 
                        LEAST(
                            COALESCE(NULLIF(POSITION(' for ' IN LOWER(d.deal_name)), 0), 9999),
                            COALESCE(NULLIF(POSITION(' at ' IN LOWER(d.deal_name)), 0), 9999),
                            COALESCE(NULLIF(POSITION(' with ' IN LOWER(d.deal_name)), 0), 9999),
                            COALESCE(NULLIF(POSITION(' - ' IN d.deal_name), 0), 9999),
                            COALESCE(NULLIF(POSITION(' deal' IN LOWER(d.deal_name)), 0), 9999),
                            COALESCE(NULLIF(POSITION(' project' IN LOWER(d.deal_name)), 0), 9999),
                            COALESCE(NULLIF(POSITION(' campaign' IN LOWER(d.deal_name)), 0), 9999)
                        ) - 1
                    )
                ELSE d.deal_name
            END,
            '[^\w\s]', ' ', 'g'
        )) as primary_entity
        
    FROM raw_deals d
),

-- Words with weights for deals
deal_weighted_words AS (
    SELECT 
        dw.deal_id,
        dw.word,
        COALESCE(ww.weight, 0) as weight
    FROM deal_all_words dw
    LEFT JOIN word_weights ww ON dw.word = ww.word
    WHERE LENGTH(dw.word) >= 3
),

-- ---------------------------------------------------------------------------
-- STEP 4: CONTACT PREPARATION
-- ---------------------------------------------------------------------------
contact_prep AS (
    SELECT 
        c.id as contact_id,
        c.account_id,
        c.first_name,
        c.last_name,
        c.email,
        c.created_date as contact_created,
        
        TRIM(COALESCE(c.first_name, '') || ' ' || COALESCE(c.last_name, '')) as full_name,
        LOWER(TRIM(COALESCE(c.first_name, '') || ' ' || COALESCE(c.last_name, ''))) as full_name_normalized,
        LOWER(TRIM(COALESCE(c.first_name, 'x'))) as first_name_lower,
        LOWER(TRIM(COALESCE(c.last_name, 'x'))) as last_name_lower,
        LOWER(TRIM(COALESCE(c.email, ''))) as email_normalized,
        SUBSTRING(LOWER(COALESCE(c.first_name, 'x')), 1, 1) as first_initial
        
    FROM contacts c
    WHERE c.first_name IS NOT NULL AND c.last_name IS NOT NULL
),

-- ---------------------------------------------------------------------------
-- STEP 5: ACCOUNT PREPARATION
-- ---------------------------------------------------------------------------
account_prep AS (
    SELECT 
        a.id as account_id,
        a.account_name,
        a.domain,
        a.created_date as account_created,
        
        TRIM(REGEXP_REPLACE(LOWER(COALESCE(a.account_name, '')), '[^\w\s]', ' ', 'g')) as name_normalized,
        
        -- Primary entity: simplified - just first 2-3 words
        TRIM(SPLIT_PART(
            REGEXP_REPLACE(LOWER(COALESCE(a.account_name, '')), '[^\w\s]', ' ', 'g'),
            ' ', 1
        ) || ' ' || SPLIT_PART(
            REGEXP_REPLACE(LOWER(COALESCE(a.account_name, '')), '[^\w\s]', ' ', 'g'),
            ' ', 2
        )) as primary_entity
        
    FROM accounts a
),

-- Words with weights for accounts
account_all_words AS (
    SELECT 
        a.id as account_id,
        unnest(string_to_array(
            LOWER(REGEXP_REPLACE(COALESCE(a.account_name, ''), '[^\w\s]', ' ', 'g')), 
            ' '
        )) as word
    FROM accounts a
),

account_weighted_words AS (
    SELECT 
        aw.account_id,
        aw.word,
        COALESCE(ww.weight, 0) as weight
    FROM account_all_words aw
    LEFT JOIN word_weights ww ON aw.word = ww.word
    WHERE LENGTH(aw.word) >= 3
),

-- ---------------------------------------------------------------------------
-- CONTACT SIGNALS
-- ---------------------------------------------------------------------------
all_contact_signals AS (
    SELECT 
        dp.deal_id, cp.contact_id, cp.account_id,
        'CONTACT_NAME_IN_DEAL' as signal_type,
        CASE 
            WHEN dp.original_name ~* ('\y' || cp.first_name || '\s+' || cp.last_name || '\y')
                 OR dp.original_name ~* ('\y' || cp.last_name || '[\s,]+' || cp.first_name || '\y') THEN 92
            
            WHEN LOWER(dp.primary_entity) LIKE '%' || cp.first_name_lower || '%' 
                 AND LOWER(dp.primary_entity) LIKE '%' || cp.last_name_lower || '%'
                 AND LENGTH(cp.first_name) > 2
                 AND LENGTH(cp.last_name) > 2 THEN 88
            
            WHEN LOWER(dp.primary_entity) LIKE '%' || cp.last_name_lower || '%'
                 AND LENGTH(cp.last_name) >= 4
                 AND NOT EXISTS (SELECT 1 FROM common_first_names WHERE name = cp.last_name_lower) THEN 80
                 
            ELSE 0
        END as confidence,
        jsonb_build_object(
            'deal_name', dp.original_name,
            'contact_name', cp.full_name,
            'primary_entity', dp.primary_entity
        )::text as evidence
    FROM deal_prep dp
    JOIN contact_prep cp ON (
        (dp.name_clean LIKE '%' || cp.first_name_lower || '%' 
         AND dp.name_clean LIKE '%' || cp.last_name_lower || '%'
         AND LENGTH(cp.first_name) > 2 
         AND LENGTH(cp.last_name) > 2)
        OR
        (dp.name_clean LIKE '%' || cp.last_name_lower || '%' 
         AND LENGTH(cp.last_name) >= 4
         AND NOT EXISTS (SELECT 1 FROM common_first_names WHERE name = cp.last_name_lower))
    )
    WHERE CASE 
            WHEN dp.original_name ~* ('\y' || cp.first_name || '\s+' || cp.last_name || '\y')
                 OR dp.original_name ~* ('\y' || cp.last_name || '[\s,]+' || cp.first_name || '\y') THEN TRUE
            WHEN LOWER(dp.primary_entity) LIKE '%' || cp.first_name_lower || '%' 
                 AND LOWER(dp.primary_entity) LIKE '%' || cp.last_name_lower || '%'
                 AND LENGTH(cp.first_name) > 2 AND LENGTH(cp.last_name) > 2 THEN TRUE
            WHEN LOWER(dp.primary_entity) LIKE '%' || cp.last_name_lower || '%'
                 AND LENGTH(cp.last_name) >= 4
                 AND NOT EXISTS (SELECT 1 FROM common_first_names WHERE name = cp.last_name_lower) THEN TRUE
            ELSE FALSE
        END
),

-- ---------------------------------------------------------------------------
-- ACCOUNT SIGNALS
-- ---------------------------------------------------------------------------
all_account_signals AS (
    
    -- PRIMARY ENTITY EXACT
    SELECT 
        dp.deal_id, ap.account_id,
        'ACCOUNT_PRIMARY_EXACT' as signal_type, 99 as confidence,
        jsonb_build_object('deal_primary', dp.primary_entity, 'account_primary', ap.primary_entity)::text as evidence
    FROM deal_prep dp
    JOIN account_prep ap ON LOWER(TRIM(dp.primary_entity)) = LOWER(TRIM(ap.primary_entity))
    WHERE LENGTH(TRIM(dp.primary_entity)) >= 5
    
    UNION ALL
    
    -- PRIMARY ENTITY SUBSTRING
    SELECT 
        dp.deal_id, ap.account_id,
        'ACCOUNT_PRIMARY_SUBSTRING' as signal_type,
        CASE 
            WHEN LENGTH(TRIM(dp.primary_entity)) >= 10 
                 AND LOWER(ap.primary_entity) LIKE '%' || LOWER(TRIM(dp.primary_entity)) || '%' THEN 96
            WHEN LENGTH(TRIM(ap.primary_entity)) >= 10 
                 AND LOWER(dp.primary_entity) LIKE '%' || LOWER(TRIM(ap.primary_entity)) || '%' THEN 94
            ELSE 92
        END as confidence,
        jsonb_build_object('deal_primary', dp.primary_entity, 'account_primary', ap.primary_entity)::text as evidence
    FROM deal_prep dp
    JOIN account_prep ap ON (
        (LOWER(ap.primary_entity) LIKE '%' || LOWER(TRIM(dp.primary_entity)) || '%' 
         AND LENGTH(TRIM(dp.primary_entity)) >= 7)
        OR (LOWER(dp.primary_entity) LIKE '%' || LOWER(TRIM(ap.primary_entity)) || '%' 
            AND LENGTH(TRIM(ap.primary_entity)) >= 7)
    )
    
    UNION ALL
    
    -- PRIMARY ENTITY FUZZY
    SELECT 
        dp.deal_id, ap.account_id,
        'ACCOUNT_PRIMARY_FUZZY' as signal_type,
        CASE 
            WHEN similarity(LOWER(dp.primary_entity), LOWER(ap.primary_entity)) > 0.90 THEN 90
            WHEN similarity(LOWER(dp.primary_entity), LOWER(ap.primary_entity)) > 0.85 THEN 87
            ELSE 85
        END as confidence,
        jsonb_build_object('similarity', similarity(LOWER(dp.primary_entity), LOWER(ap.primary_entity)))::text as evidence
    FROM deal_prep dp
    JOIN account_prep ap ON similarity(LOWER(dp.primary_entity), LOWER(ap.primary_entity)) > 0.85
    WHERE LENGTH(TRIM(dp.primary_entity)) >= 5 AND LENGTH(TRIM(ap.primary_entity)) >= 5
    
    UNION ALL
    
    -- FULL NAME EXACT
    SELECT 
        dp.deal_id, ap.account_id,
        'ACCOUNT_NAME_EXACT' as signal_type, 98 as confidence,
        jsonb_build_object('deal_name', dp.original_name, 'account_name', ap.account_name)::text as evidence
    FROM deal_prep dp
    JOIN account_prep ap ON dp.name_clean = ap.name_normalized
    WHERE LENGTH(dp.name_clean) >= 7
    
    UNION ALL
    
    -- WEIGHTED WORD OVERLAP
    SELECT 
        dp.deal_id, ap.account_id,
        'ACCOUNT_WEIGHTED_OVERLAP' as signal_type,
        CASE 
            WHEN ws.weighted_score >= 40 THEN 88
            WHEN ws.weighted_score >= 30 THEN 82
            WHEN ws.weighted_score >= 20 THEN 75
            ELSE 70
        END as confidence,
        jsonb_build_object('weighted_score', ws.weighted_score, 'rare_words', ws.rare_count)::text as evidence
    FROM deal_prep dp
    CROSS JOIN account_prep ap
    CROSS JOIN LATERAL (
        SELECT 
            SUM(LEAST(dw.weight, aw.weight)) as weighted_score,
            COUNT(*) FILTER (WHERE dw.weight >= 5 AND aw.weight >= 5) as rare_count
        FROM deal_weighted_words dw
        JOIN account_weighted_words aw ON dw.word = aw.word
        WHERE dw.deal_id = dp.deal_id
        AND aw.account_id = ap.account_id
    ) ws
    WHERE ws.weighted_score >= 20 
    AND ws.rare_count >= 1
),

-- ---------------------------------------------------------------------------
-- BEST SIGNALS
-- ---------------------------------------------------------------------------
best_contact_signal AS (
    SELECT DISTINCT ON (deal_id, contact_id)
        deal_id, contact_id, account_id, signal_type, confidence, evidence
    FROM all_contact_signals
    ORDER BY deal_id, contact_id, confidence DESC
),

best_account_signal AS (
    SELECT DISTINCT ON (deal_id, account_id)
        deal_id, account_id, signal_type, confidence, evidence
    FROM all_account_signals
    ORDER BY deal_id, account_id, confidence DESC
),

-- ---------------------------------------------------------------------------
-- SCORING
-- ---------------------------------------------------------------------------
scored_matches AS (
    SELECT 
        cs.deal_id, cs.account_id, cs.contact_id,
        cs.signal_type as contact_signal, cs.confidence as contact_confidence, cs.evidence as contact_evidence,
        COALESCE(asig.signal_type, 'NONE') as account_signal, 
        COALESCE(asig.confidence, 0) as account_confidence,
        asig.evidence as account_evidence,
        
        CASE 
            WHEN ABS(EXTRACT(epoch FROM dp.deal_created - ap.account_created)) < 3600 THEN 25
            WHEN ABS(EXTRACT(epoch FROM dp.deal_created - ap.account_created)) < 86400 THEN 20
            WHEN ABS(EXTRACT(epoch FROM dp.deal_created - ap.account_created)) < 604800 THEN 15
            ELSE 8
        END as account_temporal_bonus,
        
        CASE 
            WHEN cp.contact_created IS NOT NULL AND 
                 ABS(EXTRACT(epoch FROM dp.deal_created - cp.contact_created)) < 3600 THEN 15
            WHEN cp.contact_created IS NOT NULL AND 
                 ABS(EXTRACT(epoch FROM dp.deal_created - cp.contact_created)) < 86400 THEN 12
            ELSE 5
        END as contact_temporal_bonus,
        
        CASE 
            WHEN cs.confidence >= 88 AND COALESCE(asig.confidence, 0) >= 90 THEN 35
            WHEN cs.confidence >= 85 AND COALESCE(asig.confidence, 0) >= 85 THEN 30
            WHEN cs.confidence >= 80 AND COALESCE(asig.confidence, 0) >= 80 THEN 20
            ELSE 10
        END as strategy_bonus,
        
        CASE 
            WHEN LENGTH(ap.account_name) > 20 THEN 8
            WHEN LENGTH(ap.account_name) > 15 THEN 6
            ELSE 4
        END as distinctiveness_bonus,
        
        CASE 
            WHEN cs.account_id = asig.account_id THEN 20
            ELSE -15
        END as relationship_bonus
         
    FROM best_contact_signal cs
    LEFT JOIN best_account_signal asig ON cs.deal_id = asig.deal_id AND cs.account_id = asig.account_id
    JOIN deal_prep dp ON cs.deal_id = dp.deal_id
    JOIN account_prep ap ON cs.account_id = ap.account_id
    LEFT JOIN contact_prep cp ON cs.contact_id = cp.contact_id
    
    UNION ALL
    
    SELECT 
        asig.deal_id, asig.account_id, NULL::uuid,
        'NONE', 0, NULL,
        asig.signal_type, asig.confidence, asig.evidence,
        
        CASE 
            WHEN ABS(EXTRACT(epoch FROM dp.deal_created - ap.account_created)) < 3600 THEN 25
            WHEN ABS(EXTRACT(epoch FROM dp.deal_created - ap.account_created)) < 86400 THEN 20
            ELSE 10
        END as account_temporal_bonus,
        0 as contact_temporal_bonus,
        CASE WHEN asig.confidence >= 95 THEN 25 WHEN asig.confidence >= 90 THEN 20 ELSE 15 END as strategy_bonus,
        CASE WHEN LENGTH(ap.account_name) > 20 THEN 8 ELSE 4 END as distinctiveness_bonus,
        0 as relationship_bonus
         
    FROM best_account_signal asig
    JOIN deal_prep dp ON asig.deal_id = dp.deal_id
    JOIN account_prep ap ON asig.account_id = ap.account_id
    WHERE NOT EXISTS (SELECT 1 FROM best_contact_signal cs WHERE cs.deal_id = asig.deal_id AND cs.account_id = asig.account_id)
),

scored_with_totals AS (
    SELECT *,
        (contact_confidence + account_confidence + account_temporal_bonus + 
         contact_temporal_bonus + strategy_bonus + distinctiveness_bonus + relationship_bonus) as total_score
    FROM scored_matches
),

final_matches AS (
    SELECT DISTINCT ON (deal_id)
        deal_id, account_id, contact_id,
        contact_signal, contact_confidence, contact_evidence,
        account_signal, account_confidence, account_evidence,
        account_temporal_bonus, contact_temporal_bonus,
        strategy_bonus, distinctiveness_bonus, relationship_bonus, total_score,
        CASE 
            WHEN total_score >= 120 THEN 'LOCK'
            WHEN total_score >= 105 THEN 'HIGH'
            WHEN total_score >= 85 THEN 'MEDIUM'
            ELSE 'LOW'
        END as match_quality,
        CASE WHEN total_score >= 120 THEN TRUE ELSE FALSE END as auto_accept
    FROM scored_with_totals
    WHERE total_score >= 70
    ORDER BY deal_id, total_score DESC, account_confidence DESC
)

INSERT INTO deal_links_weighted (
    deal_id, account_id, contact_id,
    deal_name, matched_account_name, matched_contact_name, matched_contact_email,
    account_signal_type, account_confidence, account_evidence,
    contact_signal_type, contact_confidence, contact_evidence,
    temporal_bonuses, strategy_bonus, distinctiveness_bonus, relationship_bonus,
    total_confidence_score, match_quality, auto_accept, matched_at
)
SELECT 
    fm.deal_id, fm.account_id, fm.contact_id,
    dp.original_name, ap.account_name,
    CASE WHEN cp.contact_id IS NOT NULL THEN cp.full_name ELSE NULL END,
    cp.email_normalized,
    fm.account_signal, fm.account_confidence, fm.account_evidence,
    fm.contact_signal, fm.contact_confidence, fm.contact_evidence,
    jsonb_build_object('account_temporal', fm.account_temporal_bonus, 'contact_temporal', fm.contact_temporal_bonus)::text,
    fm.strategy_bonus, fm.distinctiveness_bonus, fm.relationship_bonus,
    fm.total_score, fm.match_quality, fm.auto_accept, NOW()
FROM final_matches fm
JOIN deal_prep dp ON fm.deal_id = dp.deal_id
JOIN account_prep ap ON fm.account_id = ap.account_id
LEFT JOIN contact_prep cp ON fm.contact_id = cp.contact_id;

"""