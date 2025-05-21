DEAL_LINKS_TABLE = """
    CREATE TABLE IF NOT EXISTS deal_links_weighted (
        id UUID DEFAULT gen_random_uuid(),
    
        -- Foreign keys
        deal_id UUID PRIMARY KEY,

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
        unnest(string_split(
            lower(regexp_replace(COALESCE(d.deal_name, ''), '[^\w\s]', ' ', 'g')), 
            ' '
        )) as word
    FROM unmatched_deals d
),

word_frequency AS (
    SELECT 
        word,
        COUNT(*) as frequency,
        COUNT(DISTINCT deal_id) as deal_count
    FROM deal_all_words
    WHERE length(word) >= 3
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
    SELECT unnest([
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
        
        trim(regexp_replace(lower(COALESCE(d.deal_name, '')), '[^\w\s]', ' ', 'g')) as name_clean,
        
        -- Primary entity: first 2-4 words before stop patterns
        trim(regexp_replace(
            CASE 
                WHEN regexp_matches(lower(d.deal_name), '.*(for|at|with|-|deal|project|campaign|initiative).*') THEN
                    substring(d.deal_name, 1, 
                        LEAST(
                            COALESCE(NULLIF(strpos(lower(d.deal_name), ' for '), 0), 9999),
                            COALESCE(NULLIF(strpos(lower(d.deal_name), ' at '), 0), 9999),
                            COALESCE(NULLIF(strpos(lower(d.deal_name), ' with '), 0), 9999),
                            COALESCE(NULLIF(strpos(d.deal_name, ' - '), 0), 9999),
                            COALESCE(NULLIF(strpos(lower(d.deal_name), ' deal'), 0), 9999),
                            COALESCE(NULLIF(strpos(lower(d.deal_name), ' project'), 0), 9999),
                            COALESCE(NULLIF(strpos(lower(d.deal_name), ' campaign'), 0), 9999)
                        ) - 1
                    )
                ELSE d.deal_name
            END,
            '[^\w\s]', ' ', 'g'
        )) as primary_entity
        
    FROM unmatched_deals d
),

-- Words with weights for deals
deal_weighted_words AS (
    SELECT 
        dw.deal_id,
        dw.word,
        COALESCE(ww.weight, 0) as weight
    FROM deal_all_words dw
    LEFT JOIN word_weights ww ON dw.word = ww.word
    WHERE length(dw.word) >= 3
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
        
        trim(COALESCE(c.first_name, '') || ' ' || COALESCE(c.last_name, '')) as full_name,
        lower(trim(COALESCE(c.first_name, '') || ' ' || COALESCE(c.last_name, ''))) as full_name_normalized,
        lower(trim(COALESCE(c.first_name, 'x'))) as first_name_lower,
        lower(trim(COALESCE(c.last_name, 'x'))) as last_name_lower,
        lower(trim(COALESCE(c.email, ''))) as email_normalized,
        substring(lower(COALESCE(c.first_name, 'x')), 1, 1) as first_initial
        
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
        
        trim(regexp_replace(lower(COALESCE(a.account_name, '')), '[^\w\s]', ' ', 'g')) as name_normalized,
        
        -- Primary entity: simplified - just first 2-3 words
        trim(
            split_part(regexp_replace(lower(COALESCE(a.account_name, '')), '[^\w\s]', ' ', 'g'), ' ', 1) 
            || ' ' || 
            split_part(regexp_replace(lower(COALESCE(a.account_name, '')), '[^\w\s]', ' ', 'g'), ' ', 2)
        ) as primary_entity
        
    FROM accounts a
),

-- Words with weights for accounts
account_all_words AS (
    SELECT 
        a.id as account_id,
        unnest(string_split(
            lower(regexp_replace(COALESCE(a.account_name, ''), '[^\w\s]', ' ', 'g')), 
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
    WHERE length(aw.word) >= 3
),

-- ---------------------------------------------------------------------------
-- CONTACT SIGNALS (Word boundary regex adjusted for DuckDB)
-- ---------------------------------------------------------------------------
all_contact_signals AS (
    SELECT 
        dp.deal_id, cp.contact_id, cp.account_id,
        'CONTACT_NAME_IN_DEAL' as signal_type,
        CASE 
            -- Perfect: Both first AND last name with word boundaries (DuckDB regex)
            WHEN regexp_matches(dp.original_name, '\b' || cp.first_name || '\s+' || cp.last_name || '\b', 'i')
                 OR regexp_matches(dp.original_name, '\b' || cp.last_name || '[\s,]+' || cp.first_name || '\b', 'i') THEN 92
            
            -- Good: Both names present in primary entity
            WHEN lower(dp.primary_entity) LIKE '%' || cp.first_name_lower || '%' 
                 AND lower(dp.primary_entity) LIKE '%' || cp.last_name_lower || '%'
                 AND length(cp.first_name) > 2
                 AND length(cp.last_name) > 2 THEN 88
            
            -- Last name only
            WHEN lower(dp.primary_entity) LIKE '%' || cp.last_name_lower || '%'
                 AND length(cp.last_name) >= 4
                 AND NOT EXISTS (SELECT 1 FROM common_first_names WHERE name = cp.last_name_lower) THEN 80
                 
            ELSE 0
        END as confidence,
        to_json({
            'deal_name': dp.original_name,
            'contact_name': cp.full_name,
            'primary_entity': dp.primary_entity
        }) as evidence
    FROM deal_prep dp
    JOIN contact_prep cp ON (
        (dp.name_clean LIKE '%' || cp.first_name_lower || '%' 
         AND dp.name_clean LIKE '%' || cp.last_name_lower || '%'
         AND length(cp.first_name) > 2 
         AND length(cp.last_name) > 2)
        OR
        (dp.name_clean LIKE '%' || cp.last_name_lower || '%' 
         AND length(cp.last_name) >= 4
         AND NOT EXISTS (SELECT 1 FROM common_first_names WHERE name = cp.last_name_lower))
    )
    WHERE CASE 
            WHEN regexp_matches(dp.original_name, '\b' || cp.first_name || '\s+' || cp.last_name || '\b', 'i')
                 OR regexp_matches(dp.original_name, '\b' || cp.last_name || '[\s,]+' || cp.first_name || '\b', 'i') THEN TRUE
            WHEN lower(dp.primary_entity) LIKE '%' || cp.first_name_lower || '%' 
                 AND lower(dp.primary_entity) LIKE '%' || cp.last_name_lower || '%'
                 AND length(cp.first_name) > 2 AND length(cp.last_name) > 2 THEN TRUE
            WHEN lower(dp.primary_entity) LIKE '%' || cp.last_name_lower || '%'
                 AND length(cp.last_name) >= 4
                 AND NOT EXISTS (SELECT 1 FROM common_first_names WHERE name = cp.last_name_lower) THEN TRUE
            ELSE FALSE
        END
),

-- ---------------------------------------------------------------------------
-- ACCOUNT SIGNALS (Jaro-Winkler for fuzzy matching in DuckDB)
-- ---------------------------------------------------------------------------
all_account_signals AS (
    
    -- PRIMARY ENTITY EXACT
    SELECT 
        dp.deal_id, ap.account_id,
        'ACCOUNT_PRIMARY_EXACT' as signal_type, 99 as confidence,
        to_json({'deal_primary': dp.primary_entity, 'account_primary': ap.primary_entity}) as evidence
    FROM deal_prep dp
    JOIN account_prep ap ON lower(trim(dp.primary_entity)) = lower(trim(ap.primary_entity))
    WHERE length(trim(dp.primary_entity)) >= 5
    
    UNION ALL
    
    -- PRIMARY ENTITY SUBSTRING
    SELECT 
        dp.deal_id, ap.account_id,
        'ACCOUNT_PRIMARY_SUBSTRING' as signal_type,
        CASE 
            WHEN length(trim(dp.primary_entity)) >= 10 
                 AND lower(ap.primary_entity) LIKE '%' || lower(trim(dp.primary_entity)) || '%' THEN 96
            WHEN length(trim(ap.primary_entity)) >= 10 
                 AND lower(dp.primary_entity) LIKE '%' || lower(trim(ap.primary_entity)) || '%' THEN 94
            ELSE 92
        END as confidence,
        to_json({'deal_primary': dp.primary_entity, 'account_primary': ap.primary_entity}) as evidence
    FROM deal_prep dp
    JOIN account_prep ap ON (
        (lower(ap.primary_entity) LIKE '%' || lower(trim(dp.primary_entity)) || '%' 
         AND length(trim(dp.primary_entity)) >= 7)
        OR (lower(dp.primary_entity) LIKE '%' || lower(trim(ap.primary_entity)) || '%' 
            AND length(trim(ap.primary_entity)) >= 7)
    )
    
    UNION ALL
    
    -- PRIMARY ENTITY FUZZY (Using jaro_winkler_similarity)
    SELECT 
        dp.deal_id, ap.account_id,
        'ACCOUNT_PRIMARY_FUZZY' as signal_type,
        CASE 
            WHEN jaro_winkler_similarity(lower(dp.primary_entity), lower(ap.primary_entity)) > 0.90 THEN 90
            WHEN jaro_winkler_similarity(lower(dp.primary_entity), lower(ap.primary_entity)) > 0.85 THEN 87
            ELSE 85
        END as confidence,
        to_json({'similarity': jaro_winkler_similarity(lower(dp.primary_entity), lower(ap.primary_entity))}) as evidence
    FROM deal_prep dp
    JOIN account_prep ap ON jaro_winkler_similarity(lower(dp.primary_entity), lower(ap.primary_entity)) > 0.85
    WHERE length(trim(dp.primary_entity)) >= 5 AND length(trim(ap.primary_entity)) >= 5
    
    UNION ALL
    
    -- FULL NAME EXACT
    SELECT 
        dp.deal_id, ap.account_id,
        'ACCOUNT_NAME_EXACT' as signal_type, 98 as confidence,
        to_json({'deal_name': dp.original_name, 'account_name': ap.account_name}) as evidence
    FROM deal_prep dp
    JOIN account_prep ap ON dp.name_clean = ap.name_normalized
    WHERE length(dp.name_clean) >= 7
    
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
        to_json({'weighted_score': ws.weighted_score, 'rare_words': ws.rare_count}) as evidence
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
    SELECT * FROM (
        SELECT 
            deal_id, contact_id, account_id, signal_type, confidence, evidence,
            row_number() OVER (PARTITION BY deal_id, contact_id ORDER BY confidence DESC) as rn
        FROM all_contact_signals
    ) WHERE rn = 1
),

best_account_signal AS (
    SELECT * FROM (
        SELECT 
            deal_id, account_id, signal_type, confidence, evidence,
            row_number() OVER (PARTITION BY deal_id, account_id ORDER BY confidence DESC) as rn
        FROM all_account_signals
    ) WHERE rn = 1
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
            WHEN abs(extract(epoch from dp.deal_created - ap.account_created)) < 3600 THEN 25
            WHEN abs(extract(epoch from dp.deal_created - ap.account_created)) < 86400 THEN 20
            WHEN abs(extract(epoch from dp.deal_created - ap.account_created)) < 604800 THEN 15
            ELSE 8
        END as account_temporal_bonus,
        
        CASE 
            WHEN cp.contact_created IS NOT NULL AND 
                 abs(extract(epoch from dp.deal_created - cp.contact_created)) < 3600 THEN 15
            WHEN cp.contact_created IS NOT NULL AND 
                 abs(extract(epoch from dp.deal_created - cp.contact_created)) < 86400 THEN 12
            ELSE 5
        END as contact_temporal_bonus,
        
        CASE 
            WHEN cs.confidence >= 88 AND COALESCE(asig.confidence, 0) >= 90 THEN 35
            WHEN cs.confidence >= 85 AND COALESCE(asig.confidence, 0) >= 85 THEN 30
            WHEN cs.confidence >= 80 AND COALESCE(asig.confidence, 0) >= 80 THEN 20
            ELSE 10
        END as strategy_bonus,
        
        CASE 
            WHEN length(ap.account_name) > 20 THEN 8
            WHEN length(ap.account_name) > 15 THEN 6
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
        asig.deal_id, asig.account_id, NULL::UUID,
        'NONE', 0, NULL,
        asig.signal_type, asig.confidence, asig.evidence,
        
        CASE 
            WHEN abs(extract(epoch from dp.deal_created - ap.account_created)) < 3600 THEN 25
            WHEN abs(extract(epoch from dp.deal_created - ap.account_created)) < 86400 THEN 20
            ELSE 10
        END as account_temporal_bonus,
        0 as contact_temporal_bonus,
        CASE WHEN asig.confidence >= 95 THEN 25 WHEN asig.confidence >= 90 THEN 20 ELSE 15 END as strategy_bonus,
        CASE WHEN length(ap.account_name) > 20 THEN 8 ELSE 4 END as distinctiveness_bonus,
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
    SELECT * FROM (
        SELECT 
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
            CASE WHEN total_score >= 120 THEN TRUE ELSE FALSE END as auto_accept,
            row_number() OVER (PARTITION BY deal_id ORDER BY total_score DESC, account_confidence DESC) as rn
        FROM scored_with_totals
        WHERE total_score >= 70
    ) WHERE rn = 1
),

final_results AS (
    SELECT 
        fm.deal_id, fm.account_id, fm.contact_id,
        dp.original_name as deal_name,
        ap.account_name as matched_account_name,
        CASE WHEN cp.contact_id IS NOT NULL THEN cp.full_name ELSE NULL END as matched_contact_name,
        cp.email_normalized as matched_contact_email,
        fm.account_signal as account_signal_type,
        fm.account_confidence,
        fm.account_evidence,
        fm.contact_signal as contact_signal_type,
        fm.contact_confidence,
        fm.contact_evidence,
        to_json({'account_temporal': fm.account_temporal_bonus, 'contact_temporal': fm.contact_temporal_bonus}) as temporal_bonuses,
        fm.strategy_bonus,
        fm.distinctiveness_bonus,
        fm.relationship_bonus,
        fm.total_score as total_confidence_score,
        fm.match_quality,
        fm.auto_accept,
        current_timestamp as matched_at
    FROM final_matches fm
    JOIN deal_prep dp ON fm.deal_id = dp.deal_id
    JOIN account_prep ap ON fm.account_id = ap.account_id
    LEFT JOIN contact_prep cp ON fm.contact_id = cp.contact_id
)


-- Then insert new matches
INSERT OR REPLACE INTO deal_links_weighted 
SELECT * FROM final_results;
"""