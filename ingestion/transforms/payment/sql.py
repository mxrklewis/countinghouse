TRANSACTION_LINKS_TABLE = """
CREATE TABLE IF NOT EXISTS transaction_matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Foreign keys
    transaction_id UUID NOT NULL REFERENCES raw_transactions(id),
    account_id UUID NOT NULL REFERENCES accounts(id),
    contact_id UUID REFERENCES contacts(id),
    
    -- Original transaction data (for reference)
    transaction_purchaser_name TEXT,
    transaction_purchaser_email TEXT,
    transaction_location TEXT,
    
    -- Matched entities (denormalized for easy access)
    matched_account_name TEXT,
    matched_contact_name TEXT,
    matched_contact_email TEXT,
    
    -- Contact signal details
    contact_signal_type TEXT,
    contact_confidence NUMERIC(5,2),
    contact_evidence JSON,
    
    -- Account signal details  
    account_signal_type TEXT,
    account_confidence NUMERIC(5,2),
    account_evidence JSON,
    
    -- Bonuses breakdown
    temporal_bonuses JSON,
    strategy_bonus INTEGER,
    distinctiveness_bonus INTEGER,
    
    -- Final score
    total_confidence_score NUMERIC(6,2),
    
    -- Classification
    match_quality TEXT CHECK (match_quality IN ('LOCK', 'HIGH', 'MEDIUM', 'LOW', 'REVIEW')),
    auto_accept BOOLEAN DEFAULT FALSE,
    
    -- Review workflow
    review_status TEXT DEFAULT 'pending' CHECK (review_status IN ('pending', 'approved', 'rejected', 'uncertain')),
    reviewed_by UUID,
    reviewed_at TIMESTAMP WITH TIME ZONE,
    
    -- Metadata
    matched_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    
    -- Prevent duplicates
    UNIQUE(transaction_id)
);

"""


TRANSACTION_LINKING_ENGINE = """
WITH 

-- ---------------------------------------------------------------------------
-- STEP 1: INTELLIGENT TRANSACTION PREPARATION
-- ---------------------------------------------------------------------------
transaction_prep AS (
    SELECT 
        t.id as transaction_id,
        t.purchaser_name as original_name,
        t.purchaser_email as original_email,
        t.approximate_location as original_location,
        t.transaction_date as transaction_created,
        
        -- Email components
        LOWER(TRIM(t.purchaser_email)) as email_normalized,
        LOWER(SPLIT_PART(t.purchaser_email, '@', 1)) as email_local,
        LOWER(SPLIT_PART(t.purchaser_email, '@', 2)) as email_domain,
        
        -- Domain stem (remove common suffixes)
        REGEXP_REPLACE(
            LOWER(SPLIT_PART(SPLIT_PART(t.purchaser_email, '@', 2), '.', 1)),
            '(labs|inc|tech|corp|ltd|llc|co|group|systems|solutions)$',
            '',
            'g'
        ) as email_domain_stem,
        
        -- Name normalization
        TRIM(REGEXP_REPLACE(LOWER(t.purchaser_name), '[^\w\s]', ' ', 'g')) as name_clean,
        
        -- Extract meaningful words from name
        ARRAY(
            SELECT word 
            FROM unnest(STRING_TO_ARRAY(
                LOWER(REGEXP_REPLACE(t.purchaser_name, '[^\w\s]', ' ', 'g')), 
                ' '
            )) AS word
            WHERE LENGTH(word) >= 3 
            AND word NOT IN (
                'solutions', 'services', 'consulting', 'group', 'corp', 'inc', 
                'ltd', 'llc', 'company', 'business', 'enterprise', 'global',
                'international', 'worldwide', 'systems', 'technology', 'tech',
                'management', 'strategy', 'project', 'development', 'the', 'and',
                'payment', 'invoice', 'transaction', 'billing', 'charge', 'for'
            )
        ) as name_meaningful_words,
        
        -- Location normalization
        LOWER(REGEXP_REPLACE(COALESCE(t.approximate_location, ''), '[^\w\s,]', '', 'g')) as location_normalized
        
    FROM raw_transactions t
),

-- ---------------------------------------------------------------------------
-- STEP 2: PREPARE CONTACTS WITH NORMALIZATION
-- ---------------------------------------------------------------------------
contact_prep AS (
    SELECT 
        c.id as contact_id,
        c.account_id,
        c.first_name,
        c.last_name,
        c.email,
        c.phone,
        c.created_date as contact_created,
        
        -- Full name
        TRIM(c.first_name || ' ' || c.last_name) as full_name,
        LOWER(TRIM(c.first_name || ' ' || c.last_name)) as full_name_normalized,
        
        -- Email components
        LOWER(TRIM(c.email)) as email_normalized,
        LOWER(SPLIT_PART(c.email, '@', 1)) as email_local,
        LOWER(SPLIT_PART(c.email, '@', 2)) as email_domain,
        
        -- Domain stem
        REGEXP_REPLACE(
            LOWER(SPLIT_PART(SPLIT_PART(c.email, '@', 2), '.', 1)),
            '(labs|inc|tech|corp|ltd|llc|co|group|systems|solutions)$',
            '',
            'g'
        ) as email_domain_stem,
        
        -- Phone normalized
        REGEXP_REPLACE(COALESCE(c.phone, ''), '[^\d]', '', 'g') as phone_normalized,
        
        -- First name initial
        SUBSTRING(LOWER(c.first_name), 1, 1) as first_initial
        
    FROM contacts c
    WHERE c.first_name IS NOT NULL 
    AND c.last_name IS NOT NULL
),

-- ---------------------------------------------------------------------------
-- STEP 3: PREPARE ACCOUNTS WITH NORMALIZATION  
-- ---------------------------------------------------------------------------
account_prep AS (
    SELECT 
        a.id as account_id,
        a.account_name,
        a.domain,
        a.phone,
        a.location,
        a.created_date as account_created,
        
        -- Name normalization
        TRIM(REGEXP_REPLACE(LOWER(a.account_name), '[^\w\s]', ' ', 'g')) as name_normalized,
        
        -- Domain stem
        REGEXP_REPLACE(
            LOWER(SPLIT_PART(COALESCE(a.domain, ''), '.', 1)),
            '(labs|inc|tech|corp|ltd|llc|co|group|systems|solutions)$',
            '',
            'g'
        ) as domain_stem,
        
        -- Phone normalized
        REGEXP_REPLACE(COALESCE(a.phone, ''), '[^\d]', '', 'g') as phone_normalized,
        
        -- Location normalized
        LOWER(REGEXP_REPLACE(COALESCE(a.location, ''), '[^\w\s,]', '', 'g')) as location_normalized,
        
        -- Meaningful words
        ARRAY(
            SELECT word 
            FROM unnest(STRING_TO_ARRAY(
                LOWER(REGEXP_REPLACE(a.account_name, '[^\w\s]', ' ', 'g')), 
                ' '
            )) AS word
            WHERE LENGTH(word) >= 3 
            AND word NOT IN (
                'solutions', 'services', 'consulting', 'group', 'corp', 'inc', 
                'ltd', 'llc', 'company', 'business', 'enterprise', 'global',
                'international', 'worldwide', 'systems', 'technology', 'tech'
            )
        ) as name_meaningful_words
        
    FROM accounts a
),

-- ---------------------------------------------------------------------------
-- CONTACT SIGNALS: All tiers combined
-- ---------------------------------------------------------------------------
all_contact_signals AS (
    
    -- TIER 0: EMAIL EXACT (98%)
    SELECT 
        tp.transaction_id, cp.contact_id, cp.account_id,
        'EMAIL_EXACT' as signal_type, 98 as confidence,
        jsonb_build_object('transaction_email', tp.email_normalized, 'contact_email', cp.email_normalized)::text as evidence
    FROM transaction_prep tp
    JOIN contact_prep cp ON tp.email_normalized = cp.email_normalized
    WHERE tp.email_normalized IS NOT NULL AND tp.email_normalized != ''
    
    UNION ALL
    
    -- TIER 1: SMART FUZZY EMAIL (85-93%)
    SELECT 
        tp.transaction_id, cp.contact_id, cp.account_id, 'EMAIL_SMART_FUZZY' as signal_type,
        CASE 
            WHEN tp.email_domain_stem = cp.email_domain_stem AND tp.email_domain_stem != ''
                 AND (tp.email_local = cp.email_local OR tp.email_local LIKE cp.email_local || '%' 
                      OR cp.email_local LIKE tp.email_local || '%') THEN 93
            WHEN tp.email_domain_stem = cp.email_domain_stem AND tp.email_domain_stem != ''
                 AND similarity(tp.email_local, cp.email_local) > 0.75 THEN 88
            ELSE 85
        END as confidence,
        jsonb_build_object('transaction_email', tp.original_email, 'contact_email', cp.email, 
                          'local_similarity', similarity(tp.email_local, cp.email_local))::text as evidence
    FROM transaction_prep tp
    JOIN contact_prep cp ON (
        (tp.email_domain_stem = cp.email_domain_stem AND tp.email_domain_stem != '')
        OR (tp.email_domain_stem LIKE '%' || cp.email_domain_stem || '%' 
            OR cp.email_domain_stem LIKE '%' || tp.email_domain_stem || '%')
    )
    WHERE tp.email_normalized IS NOT NULL AND cp.email_normalized IS NOT NULL
    AND (similarity(tp.email_local, cp.email_local) > 0.75
         OR tp.email_local LIKE cp.email_local || '%'
         OR cp.email_local LIKE tp.email_local || '%')
    
    UNION ALL
    
    -- NAME EXACT (90%)
    SELECT 
        tp.transaction_id, cp.contact_id, cp.account_id, 'NAME_EXACT' as signal_type, 90 as confidence,
        jsonb_build_object('transaction_name', tp.original_name, 'contact_name', cp.full_name)::text as evidence
    FROM transaction_prep tp
    JOIN contact_prep cp ON tp.name_clean = cp.full_name_normalized
    WHERE LENGTH(tp.name_clean) >= 5
    
    UNION ALL
    
    -- NAME + EMAIL DOMAIN COMBO (75-85%)
    SELECT 
        tp.transaction_id, cp.contact_id, cp.account_id, 'NAME_EMAIL_DOMAIN_COMBO' as signal_type,
        CASE 
            WHEN similarity(tp.name_clean, cp.full_name_normalized) > 0.85 AND tp.email_domain = cp.email_domain THEN 85
            WHEN similarity(tp.name_clean, cp.full_name_normalized) > 0.75 AND tp.email_domain = cp.email_domain THEN 80
            ELSE 75
        END as confidence,
        jsonb_build_object('name_similarity', similarity(tp.name_clean, cp.full_name_normalized))::text as evidence
    FROM transaction_prep tp
    JOIN contact_prep cp ON (tp.email_domain = cp.email_domain 
                             OR (tp.email_domain_stem = cp.email_domain_stem AND tp.email_domain_stem != ''))
    WHERE tp.email_normalized IS NOT NULL
    AND similarity(tp.name_clean, cp.full_name_normalized) > 0.70
    
    UNION ALL
    
    -- CONTACT NAME IN TRANSACTION (75-88%)
    SELECT 
        tp.transaction_id, cp.contact_id, cp.account_id, 'CONTACT_NAME_IN_TRANSACTION' as signal_type,
        CASE 
            WHEN tp.original_name ~* ('\y' || cp.first_name || '\s+' || cp.last_name || '\y') THEN 88
            WHEN tp.name_clean LIKE '%' || LOWER(cp.first_name) || '%' 
                 AND tp.name_clean LIKE '%' || LOWER(cp.last_name) || '%'
                 AND LENGTH(cp.first_name) > 3 AND LENGTH(cp.last_name) > 3 THEN 82
            ELSE 75
        END as confidence,
        jsonb_build_object('transaction_name', tp.original_name, 'contact_name', cp.full_name)::text as evidence
    FROM transaction_prep tp
    JOIN contact_prep cp ON (
        (tp.name_clean LIKE '%' || LOWER(cp.first_name) || '%' 
         AND tp.name_clean LIKE '%' || LOWER(cp.last_name) || '%'
         AND LENGTH(cp.first_name) > 3 AND LENGTH(cp.last_name) > 3)
        OR (tp.name_clean LIKE '%' || LOWER(cp.last_name) || '%' AND LENGTH(cp.last_name) >= 4)
    )
    
    UNION ALL
    
    -- ABBREVIATION MATCH (72-80%)
    SELECT 
        tp.transaction_id, cp.contact_id, cp.account_id, 'NAME_ABBREVIATION' as signal_type,
        CASE 
            WHEN tp.email_domain = cp.email_domain
                 AND tp.name_clean LIKE cp.first_initial || '%' || LOWER(cp.last_name) || '%' THEN 80
            WHEN tp.name_clean LIKE cp.first_initial || '%' || LOWER(cp.last_name) || '%' THEN 75
            ELSE 72
        END as confidence,
        jsonb_build_object('first_initial', cp.first_initial)::text as evidence
    FROM transaction_prep tp
    JOIN contact_prep cp ON tp.name_clean LIKE cp.first_initial || '%'
        AND (tp.name_clean LIKE '%' || LOWER(cp.last_name) || '%'
             OR similarity(tp.name_clean, cp.full_name_normalized) > 0.70)
    WHERE LENGTH(cp.last_name) >= 3
),

-- ---------------------------------------------------------------------------
-- ACCOUNT SIGNALS: All tiers combined
-- ---------------------------------------------------------------------------
all_account_signals AS (
    
    -- NAME EXACT (99%)
    SELECT 
        tp.transaction_id, ap.account_id, 'ACCOUNT_NAME_EXACT' as signal_type, 99 as confidence,
        jsonb_build_object('transaction_name', tp.original_name, 'account_name', ap.account_name)::text as evidence
    FROM transaction_prep tp
    JOIN account_prep ap ON tp.name_clean = ap.name_normalized
    WHERE LENGTH(tp.name_clean) >= 5
    
    UNION ALL
    
    -- NAME SUBSTRING (90-95%)
    SELECT 
        tp.transaction_id, ap.account_id, 'ACCOUNT_NAME_SUBSTRING' as signal_type,
        CASE 
            WHEN LENGTH(tp.name_clean) >= 10 AND ap.name_normalized LIKE '%' || tp.name_clean || '%' THEN 95
            WHEN LENGTH(ap.name_normalized) >= 10 AND tp.name_clean LIKE '%' || ap.name_normalized || '%' THEN 93
            ELSE 90
        END as confidence,
        jsonb_build_object('transaction_name', tp.original_name, 'account_name', ap.account_name)::text as evidence
    FROM transaction_prep tp
    JOIN account_prep ap ON (
        (ap.name_normalized LIKE '%' || tp.name_clean || '%' AND LENGTH(tp.name_clean) >= 8)
        OR (tp.name_clean LIKE '%' || ap.name_normalized || '%' AND LENGTH(ap.name_normalized) >= 8)
    )
    
    UNION ALL
    
    -- NAME FUZZY (85-92%)
    SELECT 
        tp.transaction_id, ap.account_id, 'ACCOUNT_NAME_FUZZY' as signal_type,
        CASE 
            WHEN similarity(tp.name_clean, ap.name_normalized) > 0.92 THEN 92
            WHEN similarity(tp.name_clean, ap.name_normalized) > 0.88 THEN 88
            ELSE 85
        END as confidence,
        jsonb_build_object('similarity', similarity(tp.name_clean, ap.name_normalized))::text as evidence
    FROM transaction_prep tp
    JOIN account_prep ap ON similarity(tp.name_clean, ap.name_normalized) > 0.85
    WHERE LENGTH(tp.name_clean) >= 5 AND LENGTH(ap.name_normalized) >= 5
    
    UNION ALL
    
    -- EMAIL DOMAIN EXACT (88%)
    SELECT 
        tp.transaction_id, ap.account_id, 'ACCOUNT_DOMAIN_EXACT' as signal_type, 88 as confidence,
        jsonb_build_object('transaction_domain', tp.email_domain, 'account_domain', ap.domain)::text as evidence
    FROM transaction_prep tp
    JOIN account_prep ap ON tp.email_domain = LOWER(ap.domain)
    WHERE tp.email_domain IS NOT NULL AND tp.email_domain != ''
    
    UNION ALL
    
    -- WORD OVERLAP (70-85%)
    SELECT 
        tp.transaction_id, ap.account_id, 'ACCOUNT_WORD_OVERLAP' as signal_type,
        CASE 
            WHEN ws.total_words > 0 AND ws.matching_words = ws.total_words AND ws.total_words >= 2 THEN 85
            WHEN ws.overlap_ratio >= 0.80 AND ws.total_words >= 2 THEN 80
            WHEN ws.overlap_ratio >= 0.65 AND ws.total_words >= 2 THEN 75
            ELSE 70
        END as confidence,
        jsonb_build_object('matching_words', ws.matching_words, 'total_words', ws.total_words, 
                          'overlap_ratio', ws.overlap_ratio)::text as evidence
    FROM transaction_prep tp
    JOIN account_prep ap ON TRUE
    CROSS JOIN LATERAL (
        SELECT 
            array_length(ap.name_meaningful_words, 1) as total_words,
            (SELECT COUNT(*) FROM unnest(ap.name_meaningful_words) AS word 
             WHERE word = ANY(tp.name_meaningful_words)) as matching_words,
            (SELECT COUNT(*)::float FROM unnest(ap.name_meaningful_words) AS word 
             WHERE word = ANY(tp.name_meaningful_words)) / 
             GREATEST(array_length(ap.name_meaningful_words, 1), 1) as overlap_ratio
    ) ws
    WHERE ws.matching_words > 0 AND ws.total_words > 0 AND ws.overlap_ratio >= 0.50
    
    UNION ALL
    
    -- DOMAIN STEM (68-78%)
    SELECT 
        tp.transaction_id, ap.account_id, 'ACCOUNT_DOMAIN_STEM' as signal_type,
        CASE 
            WHEN tp.name_clean LIKE '%' || ap.domain_stem || '%'
                 AND tp.email_domain_stem = ap.domain_stem AND LENGTH(ap.domain_stem) > 4 THEN 78
            WHEN tp.name_clean LIKE '%' || ap.domain_stem || '%' AND LENGTH(ap.domain_stem) > 4 THEN 72
            ELSE 68
        END as confidence,
        jsonb_build_object('domain_stem', ap.domain_stem)::text as evidence
    FROM transaction_prep tp
    JOIN account_prep ap ON (
        (tp.name_clean LIKE '%' || ap.domain_stem || '%' AND LENGTH(ap.domain_stem) > 4)
        OR (tp.email_domain_stem = ap.domain_stem AND LENGTH(ap.domain_stem) > 3)
    )
    WHERE ap.domain_stem != ''
    
    UNION ALL
    
    -- LOCATION (62-72%)
    SELECT 
        tp.transaction_id, ap.account_id, 'LOCATION_CONSISTENCY' as signal_type,
        CASE 
            WHEN tp.location_normalized = ap.location_normalized AND LENGTH(tp.location_normalized) > 5 THEN 72
            WHEN similarity(tp.location_normalized, ap.location_normalized) > 0.85 THEN 68
            ELSE 62
        END as confidence,
        jsonb_build_object('transaction_location', tp.original_location, 'account_location', ap.location)::text as evidence
    FROM transaction_prep tp
    JOIN account_prep ap ON (
        tp.location_normalized = ap.location_normalized
        OR similarity(tp.location_normalized, ap.location_normalized) > 0.75
    )
    WHERE tp.location_normalized IS NOT NULL AND tp.location_normalized != ''
    AND ap.location_normalized IS NOT NULL AND ap.location_normalized != ''
),

-- ---------------------------------------------------------------------------
-- BEST SIGNAL PER PAIR
-- ---------------------------------------------------------------------------
best_contact_signal AS (
    SELECT DISTINCT ON (transaction_id, contact_id)
        transaction_id, contact_id, account_id, signal_type, confidence, evidence
    FROM all_contact_signals
    ORDER BY transaction_id, contact_id, confidence DESC
),

best_account_signal AS (
    SELECT DISTINCT ON (transaction_id, account_id)
        transaction_id, account_id, signal_type, confidence, evidence
    FROM all_account_signals
    ORDER BY transaction_id, account_id, confidence DESC
),

-- ---------------------------------------------------------------------------
-- COMBINED MATCHES WITH FULL SCORING (Temporal + Strategy + Distinctiveness)
-- ---------------------------------------------------------------------------
scored_matches AS (
    -- Contact + Account matches
    SELECT 
        cs.transaction_id, cs.account_id, cs.contact_id,
        cs.signal_type as contact_signal, cs.confidence as contact_confidence, cs.evidence as contact_evidence,
        COALESCE(asig.signal_type, 'NONE') as account_signal, 
        COALESCE(asig.confidence, 0) as account_confidence,
        asig.evidence as account_evidence,
        
        -- TEMPORAL BONUSES: Reward entities created close together
        CASE 
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 3600 THEN 25      -- Same hour
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 86400 THEN 20     -- Same day
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 604800 THEN 15    -- Same week
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 2592000 THEN 8    -- Same month
            ELSE 0
        END as account_temporal_bonus,
        
        CASE 
            WHEN cp.contact_created IS NOT NULL THEN
                CASE 
                    WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - cp.contact_created)) < 3600 THEN 15
                    WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - cp.contact_created)) < 86400 THEN 12
                    WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - cp.contact_created)) < 604800 THEN 8
                    WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - cp.contact_created)) < 2592000 THEN 5
                    ELSE 0
                END
            ELSE 0
        END as contact_temporal_bonus,
        
        -- STRATEGY COMBINATION BONUSES: Multiple signals together are stronger
        CASE 
            WHEN cs.confidence >= 85 AND COALESCE(asig.confidence, 0) >= 85 THEN 35      -- Both locks
            WHEN cs.confidence >= 85 AND COALESCE(asig.confidence, 0) >= 70 THEN 25      -- Strong contact + good account
            WHEN cs.signal_type = 'CONTACT_NAME_IN_TRANSACTION' AND COALESCE(asig.confidence, 0) >= 70 THEN 30  -- Name mention + account
            WHEN cs.confidence >= 70 AND COALESCE(asig.confidence, 0) >= 60 THEN 15      -- Decent both
            WHEN cs.confidence >= 85 THEN 10                                              -- Strong contact alone
            ELSE 5
        END as strategy_bonus,
        
        -- DISTINCTIVENESS BONUS: Longer/unique names are more reliable identifiers
        CASE 
            WHEN LENGTH(ap.account_name) > 20 THEN 8
            WHEN LENGTH(ap.account_name) > 15 THEN 6
            WHEN LENGTH(ap.account_name) > 10 THEN 4
            ELSE 0
        END as distinctiveness_bonus,
        
        -- TOTAL SCORE
        (cs.confidence + 
         COALESCE(asig.confidence, 0) + 
         CASE 
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 3600 THEN 25
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 86400 THEN 20
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 604800 THEN 15
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 2592000 THEN 8
            ELSE 0
         END +
         CASE 
            WHEN cp.contact_created IS NOT NULL THEN
                CASE 
                    WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - cp.contact_created)) < 3600 THEN 15
                    WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - cp.contact_created)) < 86400 THEN 12
                    WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - cp.contact_created)) < 604800 THEN 8
                    WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - cp.contact_created)) < 2592000 THEN 5
                    ELSE 0
                END
            ELSE 0
         END +
         CASE 
            WHEN cs.confidence >= 85 AND COALESCE(asig.confidence, 0) >= 85 THEN 35
            WHEN cs.confidence >= 85 AND COALESCE(asig.confidence, 0) >= 70 THEN 25
            WHEN cs.signal_type = 'CONTACT_NAME_IN_TRANSACTION' AND COALESCE(asig.confidence, 0) >= 70 THEN 30
            WHEN cs.confidence >= 70 AND COALESCE(asig.confidence, 0) >= 60 THEN 15
            WHEN cs.confidence >= 85 THEN 10
            ELSE 5
         END +
         CASE 
            WHEN LENGTH(ap.account_name) > 20 THEN 8
            WHEN LENGTH(ap.account_name) > 15 THEN 6
            WHEN LENGTH(ap.account_name) > 10 THEN 4
            ELSE 0
         END) as total_score
         
    FROM best_contact_signal cs
    LEFT JOIN best_account_signal asig ON cs.transaction_id = asig.transaction_id 
        AND cs.account_id = asig.account_id
    JOIN transaction_prep tp ON cs.transaction_id = tp.transaction_id
    JOIN account_prep ap ON cs.account_id = ap.account_id
    LEFT JOIN contact_prep cp ON cs.contact_id = cp.contact_id
    
    UNION ALL
    
    -- Account-only matches
    SELECT 
        asig.transaction_id, asig.account_id, NULL::uuid as contact_id,
        'NONE' as contact_signal, 0 as contact_confidence, NULL as contact_evidence,
        asig.signal_type as account_signal, asig.confidence as account_confidence, asig.evidence as account_evidence,
        
        -- Account temporal bonus
        CASE 
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 3600 THEN 25
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 86400 THEN 20
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 604800 THEN 15
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 2592000 THEN 8
            ELSE 0
        END as account_temporal_bonus,
        
        0 as contact_temporal_bonus,
        
        -- Strategy bonus for account-only
        CASE 
            WHEN asig.confidence >= 95 THEN 20
            WHEN asig.confidence >= 85 THEN 15
            WHEN asig.confidence >= 75 THEN 10
            ELSE 5
        END as strategy_bonus,
        
        -- Distinctiveness bonus
        CASE 
            WHEN LENGTH(ap.account_name) > 20 THEN 8
            WHEN LENGTH(ap.account_name) > 15 THEN 6
            WHEN LENGTH(ap.account_name) > 10 THEN 4
            ELSE 0
        END as distinctiveness_bonus,
        
        -- Total score
        (asig.confidence + 
         CASE 
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 3600 THEN 25
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 86400 THEN 20
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 604800 THEN 15
            WHEN ABS(EXTRACT(epoch FROM tp.transaction_created - ap.account_created)) < 2592000 THEN 8
            ELSE 0
         END +
         CASE 
            WHEN asig.confidence >= 95 THEN 20
            WHEN asig.confidence >= 85 THEN 15
            WHEN asig.confidence >= 75 THEN 10
            ELSE 5
         END +
         CASE 
            WHEN LENGTH(ap.account_name) > 20 THEN 8
            WHEN LENGTH(ap.account_name) > 15 THEN 6
            WHEN LENGTH(ap.account_name) > 10 THEN 4
            ELSE 0
         END) as total_score
         
    FROM best_account_signal asig
    JOIN transaction_prep tp ON asig.transaction_id = tp.transaction_id
    JOIN account_prep ap ON asig.account_id = ap.account_id
    WHERE NOT EXISTS (
        SELECT 1 FROM best_contact_signal cs 
        WHERE cs.transaction_id = asig.transaction_id AND cs.account_id = asig.account_id
    )
),

-- ---------------------------------------------------------------------------
-- BEST MATCH PER TRANSACTION
-- ---------------------------------------------------------------------------
final_matches AS (
    SELECT DISTINCT ON (transaction_id)
        transaction_id, account_id, contact_id,
        contact_signal, contact_confidence, contact_evidence,
        account_signal, account_confidence, account_evidence,
        account_temporal_bonus, contact_temporal_bonus,
        strategy_bonus, distinctiveness_bonus, total_score,
        CASE 
            WHEN total_score >= 110 THEN 'LOCK'        -- Very high with bonuses
            WHEN total_score >= 95 THEN 'HIGH'         -- Strong match
            WHEN total_score >= 75 THEN 'MEDIUM'       -- Good match
            WHEN total_score >= 60 THEN 'LOW'          -- Acceptable
            ELSE 'REVIEW'
        END as match_quality,
        CASE WHEN total_score >= 110 THEN TRUE ELSE FALSE END as auto_accept
    FROM scored_matches
    WHERE total_score >= 60
    ORDER BY transaction_id, total_score DESC, contact_confidence DESC, account_confidence DESC
)

-- ---------------------------------------------------------------------------
-- INSERT RESULTS
-- ---------------------------------------------------------------------------
INSERT INTO transaction_matches (
    transaction_id, account_id, contact_id,
    transaction_purchaser_name, transaction_purchaser_email, transaction_location,
    matched_account_name, matched_contact_name, matched_contact_email,
    contact_signal_type, contact_confidence, contact_evidence,
    account_signal_type, account_confidence, account_evidence,
    temporal_bonuses, strategy_bonus, distinctiveness_bonus,
    total_confidence_score, match_quality, auto_accept, matched_at
)
SELECT 
    fm.transaction_id, fm.account_id, fm.contact_id,
    tp.original_name, tp.original_email, tp.original_location,
    ap.account_name, 
    CASE WHEN cp.contact_id IS NOT NULL THEN cp.full_name ELSE NULL END,
    cp.email,
    fm.contact_signal, fm.contact_confidence, fm.contact_evidence,
    fm.account_signal, fm.account_confidence, fm.account_evidence,
    jsonb_build_object(
        'account_temporal', fm.account_temporal_bonus,
        'contact_temporal', fm.contact_temporal_bonus
    )::text,
    fm.strategy_bonus, fm.distinctiveness_bonus,
    fm.total_score, fm.match_quality, fm.auto_accept, NOW()
FROM final_matches fm
JOIN transaction_prep tp ON fm.transaction_id = tp.transaction_id
JOIN account_prep ap ON fm.account_id = ap.account_id
LEFT JOIN contact_prep cp ON fm.contact_id = cp.contact_id;

"""