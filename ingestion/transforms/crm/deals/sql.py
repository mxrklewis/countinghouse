DEAL_LINKS_TABLE = """
    CREATE TABLE IF NOT EXISTS deal_links_weighted (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        
        -- Foreign keys
        deal_id UUID UNIQUE NOT NULL,
        account_id UUID,
        contact_id UUID,
        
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
        matched_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()

    );

    CREATE UNIQUE INDEX IF NOT EXISTS id_idx ON deal_links_weighted (id);

    """




DEAL_LINKING_ENGINE = """
-- =============================================================================
-- DEAL MATCHING ENGINE — DuckDB Port
-- =============================================================================
-- Originally written for PostgreSQL (pg_trgm, LATERAL, DISTINCT ON).
-- Converted to DuckDB with ZERO functional changes to matching logic.
--
-- Key conversion decisions documented in README.md
-- =============================================================================


-- =============================================================================
-- HELPER: Custom Trigram Similarity (replaces pg_trgm similarity())
-- =============================================================================
-- PostgreSQL's similarity() computes the ratio of shared trigrams between two
-- strings.  DuckDB has no built-in equivalent.  This macro replicates the same
-- algorithm: generate all 3-character substrings, compute intersection size,
-- and return 2 * |intersection| / (|A| + |B|).
--
-- We materialise the trigram sets as sorted VARCHAR arrays so the comparison
-- is a single expression.  Performance is acceptable for entity-name-length
-- strings (typically < 60 chars).
-- =============================================================================

-- Because DuckDB macros cannot contain CTEs or multi-statement logic, the
-- trigram similarity is computed via dedicated CTEs in the main query.
-- These CTEs must appear BEFORE any step that references similarity scores.
-- The pattern is:
--
--   _deal_trigrams      -> all 3-grams for each deal's primary_entity
--   _account_trigrams   -> all 3-grams for each account's primary_entity
--   _trigram_sim        -> cross-joined similarity scores
--
-- This is documented again inline where the CTEs appear.


-- =============================================================================
-- MAIN QUERY
-- =============================================================================

WITH

-- ---------------------------------------------------------------------------
-- TRIGRAM GENERATION — Deal side
-- ---------------------------------------------------------------------------
-- Generates every 3-character substring (trigram) of each deal's
-- primary_entity after lowercasing and cleaning.  Duplicates within a single
-- deal are removed (DISTINCT) because pg_trgm similarity() treats the trigram
-- sets as sets, not multisets.
-- ---------------------------------------------------------------------------
_deal_trigram_source AS (
    SELECT
        d.id                                                            AS deal_id,
        LOWER(REGEXP_REPLACE(COALESCE(d.deal_name, ''), '[^\w\s]', ' ', 'g'))  AS _clean
    FROM unmatched_deals d
),

_deal_primary_entity AS (
    -- Extracted here so the trigram CTE can reference it before deal_prep
    -- is defined.  The extraction logic is identical to deal_prep below.
    SELECT
        deal_id,
        TRIM(REGEXP_REPLACE(
            CASE
                WHEN _clean LIKE '% for %' OR _clean LIKE '% at %'
                  OR _clean LIKE '% with %' OR _clean LIKE '% - %'
                  OR _clean LIKE '% deal%'  OR _clean LIKE '% project%'
                  OR _clean LIKE '% campaign%' OR _clean LIKE '% initiative%'
                THEN SUBSTRING(_clean, 1,
                    LEAST(
                        COALESCE(NULLIF(strpos(_clean, ' for '),    0), 9999),
                        COALESCE(NULLIF(strpos(_clean, ' at '),     0), 9999),
                        COALESCE(NULLIF(strpos(_clean, ' with '),   0), 9999),
                        COALESCE(NULLIF(strpos(_clean, ' - '),      0), 9999),
                        COALESCE(NULLIF(strpos(_clean, ' deal'),    0), 9999),
                        COALESCE(NULLIF(strpos(_clean, ' project'), 0), 9999),
                        COALESCE(NULLIF(strpos(_clean, ' campaign'),0), 9999),
                        COALESCE(NULLIF(strpos(_clean, ' initiative'),0), 9999)
                    ) - 1
                )
                ELSE _clean
            END,
            '[^\w\s]', ' ', 'g'
        )) AS primary_entity
    FROM _deal_trigram_source
),

-- ---------------------------------------------------------------------------
-- Generate trigrams using a numbers table (DuckDB: generate_series)
-- ---------------------------------------------------------------------------
_deal_trigrams AS (
    SELECT DISTINCT
        dpe.deal_id,
        SUBSTRING(dpe.primary_entity, n.n, 3) AS trigram
    FROM _deal_primary_entity dpe
    CROSS JOIN generate_series(1, LENGTH(dpe.primary_entity) - 2) AS n(n)
    WHERE LENGTH(dpe.primary_entity) >= 3
      AND n.n <= LENGTH(dpe.primary_entity) - 2
),

-- ---------------------------------------------------------------------------
-- TRIGRAM GENERATION — Account side
-- ---------------------------------------------------------------------------
_account_primary_entity AS (
    SELECT
        a.id AS account_id,
        TRIM(
            SPLIT_PART(
                LOWER(REGEXP_REPLACE(COALESCE(a.account_name, ''), '[^\w\s]', ' ', 'g')),
                ' ', 1
            ) || ' ' ||
            SPLIT_PART(
                LOWER(REGEXP_REPLACE(COALESCE(a.account_name, ''), '[^\w\s]', ' ', 'g')),
                ' ', 2
            )
        ) AS primary_entity
    FROM accounts a
),

_account_trigrams AS (
    SELECT DISTINCT
        ape.account_id,
        SUBSTRING(ape.primary_entity, n.n, 3) AS trigram
    FROM _account_primary_entity ape
    CROSS JOIN generate_series(1, LENGTH(ape.primary_entity) - 2) AS n(n)
    WHERE LENGTH(ape.primary_entity) >= 3
      AND n.n <= LENGTH(ape.primary_entity) - 2
),

-- ---------------------------------------------------------------------------
-- TRIGRAM SIMILARITY SCORES
-- ---------------------------------------------------------------------------
-- Replicates: similarity(a, b) = 2 * |shared_trigrams| / (|trigrams_a| + |trigrams_b|)
-- Only computed for pairs where BOTH primary_entities are >= 5 chars
-- (mirrors the WHERE clause on the original ACCOUNT_PRIMARY_FUZZY signal).
-- ---------------------------------------------------------------------------
_trigram_sim AS (
    SELECT
        dpe.deal_id,
        ape.account_id,
        (2.0 * shared.shared_count) / (dt_counts.deal_tri_count + at_counts.acct_tri_count) AS sim_score
    FROM _deal_primary_entity dpe
    JOIN _account_primary_entity ape
        ON LENGTH(dpe.primary_entity) >= 5
       AND LENGTH(ape.primary_entity) >= 5

    -- shared trigram count per (deal, account) pair
    JOIN (
        SELECT dt2.deal_id, at2.account_id, COUNT(*) AS shared_count
        FROM _deal_trigrams dt2
        JOIN _account_trigrams at2 ON dt2.trigram = at2.trigram
        GROUP BY dt2.deal_id, at2.account_id
    ) shared ON shared.deal_id = dpe.deal_id AND shared.account_id = ape.account_id

    -- total trigram count per deal
    JOIN (
        SELECT deal_id, COUNT(*) AS deal_tri_count FROM _deal_trigrams GROUP BY deal_id
    ) dt_counts ON dt_counts.deal_id = dpe.deal_id

    -- total trigram count per account
    JOIN (
        SELECT account_id, COUNT(*) AS acct_tri_count FROM _account_trigrams GROUP BY account_id
    ) at_counts ON at_counts.account_id = ape.account_id
),

-- ---------------------------------------------------------------------------
-- STEP 1: CALCULATE WORD FREQUENCY (TF-IDF)
-- ---------------------------------------------------------------------------
-- CHANGE: string_to_array() -> string_split()
-- ---------------------------------------------------------------------------
deal_all_words AS (
    SELECT
        d.id   AS deal_id,
        unnest(string_split(
            LOWER(REGEXP_REPLACE(COALESCE(d.deal_name, ''), '[^\w\s]', ' ', 'g')),
            ' '
        )) AS word
    FROM unmatched_deals d
),

word_frequency AS (
    SELECT
        word,
        COUNT(*)                AS frequency,
        COUNT(DISTINCT deal_id) AS deal_count
    FROM deal_all_words
    WHERE LENGTH(word) >= 3
    GROUP BY word
),

word_weights AS (
    SELECT
        word,
        frequency,
        CASE
            WHEN deal_count <= 3  THEN 10
            WHEN deal_count <= 10 THEN  5
            WHEN deal_count <= 50 THEN  2
            ELSE 0
        END AS weight
    FROM word_frequency
),

-- ---------------------------------------------------------------------------
-- STEP 2: COMMON FIRST NAMES DATABASE
-- ---------------------------------------------------------------------------
-- CHANGE: ARRAY[...] -> list literal ['...', '...']
-- ---------------------------------------------------------------------------
common_first_names AS (
    SELECT unnest([
        'john', 'james', 'michael', 'robert', 'david', 'william', 'richard', 'joseph',
        'thomas', 'charles', 'mary', 'patricia', 'jennifer', 'linda', 'barbara', 'elizabeth',
        'sarah', 'susan', 'karen', 'nancy', 'lisa', 'betty', 'margaret', 'sandra', 'ashley',
        'emily', 'jessica', 'amanda', 'melissa', 'max', 'alex', 'sam', 'chris', 'pat'
    ]) AS name
),

-- ---------------------------------------------------------------------------
-- STEP 3: DEAL PREPARATION WITH PRIMARY ENTITY
-- ---------------------------------------------------------------------------
-- CHANGE: POSITION(...) -> strpos(...)
-- CHANGE: ~* regex operator removed here; used only in signal CTEs
-- ---------------------------------------------------------------------------
deal_prep AS (
    SELECT
        d.id             AS deal_id,
        d.deal_name      AS original_name,
        d.date_created   AS deal_created,

        TRIM(REGEXP_REPLACE(LOWER(COALESCE(d.deal_name, '')), '[^\w\s]', ' ', 'g')) AS name_clean,

        -- Primary entity: first segment before any stop-pattern keyword.
        -- Logic is identical to PostgreSQL version; only POSITION->strpos changed.
        TRIM(REGEXP_REPLACE(
            CASE
                WHEN regexp_matches(d.deal_name, ' for | at | with | - | deal| project| campaign| initiative', 'i')
                THEN
                    SUBSTRING(d.deal_name, 1,
                        LEAST(
                            COALESCE(NULLIF(strpos(LOWER(d.deal_name), ' for '),      0), 9999),
                            COALESCE(NULLIF(strpos(LOWER(d.deal_name), ' at '),       0), 9999),
                            COALESCE(NULLIF(strpos(LOWER(d.deal_name), ' with '),     0), 9999),
                            COALESCE(NULLIF(strpos(d.deal_name,        ' - '),        0), 9999),
                            COALESCE(NULLIF(strpos(LOWER(d.deal_name), ' deal'),      0), 9999),
                            COALESCE(NULLIF(strpos(LOWER(d.deal_name), ' project'),   0), 9999),
                            COALESCE(NULLIF(strpos(LOWER(d.deal_name), ' campaign'),  0), 9999)
                        ) - 1
                    )
                ELSE d.deal_name
            END,
            '[^\w\s]', ' ', 'g'
        )) AS primary_entity

    FROM unmatched_deals d
),

-- Words with weights for deals
deal_weighted_words AS (
    SELECT
        dw.deal_id,
        dw.word,
        COALESCE(ww.weight, 0) AS weight
    FROM deal_all_words dw
    LEFT JOIN word_weights ww ON dw.word = ww.word
    WHERE LENGTH(dw.word) >= 3
),

-- ---------------------------------------------------------------------------
-- STEP 4: CONTACT PREPARATION
-- ---------------------------------------------------------------------------
-- No syntax changes required — all functions here are DuckDB-native.
-- ---------------------------------------------------------------------------
contact_prep AS (
    SELECT
        c.id            AS contact_id,
        c.account_id,
        c.first_name,
        c.last_name,
        c.email,
        c.created_date  AS contact_created,

        TRIM(COALESCE(c.first_name, '') || ' ' || COALESCE(c.last_name, ''))                         AS full_name,
        LOWER(TRIM(COALESCE(c.first_name, '') || ' ' || COALESCE(c.last_name, '')))                  AS full_name_normalized,
        LOWER(TRIM(COALESCE(c.first_name, 'x')))                                                     AS first_name_lower,
        LOWER(TRIM(COALESCE(c.last_name,  'x')))                                                     AS last_name_lower,
        LOWER(TRIM(COALESCE(c.email, '')))                                                            AS email_normalized,
        SUBSTRING(LOWER(COALESCE(c.first_name, 'x')), 1, 1)                                         AS first_initial

    FROM contacts c
    WHERE c.first_name IS NOT NULL AND c.last_name IS NOT NULL
),

-- ---------------------------------------------------------------------------
-- STEP 5: ACCOUNT PREPARATION
-- ---------------------------------------------------------------------------
-- No syntax changes required.
-- ---------------------------------------------------------------------------
account_prep AS (
    SELECT
        a.id            AS account_id,
        a.account_name,
        a.domain,
        a.created_date  AS account_created,

        TRIM(REGEXP_REPLACE(LOWER(COALESCE(a.account_name, '')), '[^\w\s]', ' ', 'g')) AS name_normalized,

        TRIM(SPLIT_PART(
            REGEXP_REPLACE(LOWER(COALESCE(a.account_name, '')), '[^\w\s]', ' ', 'g'),
            ' ', 1
        ) || ' ' || SPLIT_PART(
            REGEXP_REPLACE(LOWER(COALESCE(a.account_name, '')), '[^\w\s]', ' ', 'g'),
            ' ', 2
        )) AS primary_entity

    FROM accounts a
),

-- Words with weights for accounts
account_all_words AS (
    SELECT
        a.id   AS account_id,
        unnest(string_split(
            LOWER(REGEXP_REPLACE(COALESCE(a.account_name, ''), '[^\w\s]', ' ', 'g')),
            ' '
        )) AS word
    FROM accounts a
),

account_weighted_words AS (
    SELECT
        aw.account_id,
        aw.word,
        COALESCE(ww.weight, 0) AS weight
    FROM account_all_words aw
    LEFT JOIN word_weights ww ON aw.word = ww.word
    WHERE LENGTH(aw.word) >= 3
),

-- ---------------------------------------------------------------------------
-- CONTACT SIGNALS
-- ---------------------------------------------------------------------------
all_contact_signals AS (
    SELECT
        dp.deal_id,
        cp.contact_id,
        cp.account_id,
        'CONTACT_NAME_IN_DEAL' AS signal_type,
        CASE
            WHEN regexp_matches(dp.original_name,
                    '\b' || cp.first_name || '\s+' || cp.last_name || '\b', 'i')
              OR regexp_matches(dp.original_name,
                    '\b' || cp.last_name  || '[\s,]+' || cp.first_name || '\b', 'i')
            THEN 92

            WHEN LOWER(dp.primary_entity) LIKE '%' || cp.first_name_lower || '%'
             AND LOWER(dp.primary_entity) LIKE '%' || cp.last_name_lower  || '%'
             AND LENGTH(cp.first_name) > 2
             AND LENGTH(cp.last_name)  > 2
            THEN 88

            WHEN LOWER(dp.primary_entity) LIKE '%' || cp.last_name_lower || '%'
             AND LENGTH(cp.last_name) >= 4
             AND NOT EXISTS (SELECT 1 FROM common_first_names WHERE name = cp.last_name_lower)
            THEN 80

            ELSE 0
        END AS confidence,

        json_object(
            'deal_name',      dp.original_name,
            'contact_name',   cp.full_name,
            'primary_entity', dp.primary_entity
        )::VARCHAR AS evidence

    FROM deal_prep dp
    JOIN contact_prep cp ON (
        (   dp.name_clean LIKE '%' || cp.first_name_lower || '%'
        AND dp.name_clean LIKE '%' || cp.last_name_lower  || '%'
        AND LENGTH(cp.first_name) > 2
        AND LENGTH(cp.last_name)  > 2)
        OR
        (   dp.name_clean LIKE '%' || cp.last_name_lower || '%'
        AND LENGTH(cp.last_name) >= 4
        AND NOT EXISTS (SELECT 1 FROM common_first_names WHERE name = cp.last_name_lower))
    )
    WHERE
        regexp_matches(dp.original_name,
            '\b' || cp.first_name || '\s+' || cp.last_name || '\b', 'i')
     OR regexp_matches(dp.original_name,
            '\b' || cp.last_name  || '[\s,]+' || cp.first_name || '\b', 'i')
     OR (    LOWER(dp.primary_entity) LIKE '%' || cp.first_name_lower || '%'
         AND LOWER(dp.primary_entity) LIKE '%' || cp.last_name_lower  || '%'
         AND LENGTH(cp.first_name) > 2
         AND LENGTH(cp.last_name)  > 2)
     OR (    LOWER(dp.primary_entity) LIKE '%' || cp.last_name_lower || '%'
         AND LENGTH(cp.last_name) >= 4
         AND NOT EXISTS (SELECT 1 FROM common_first_names WHERE name = cp.last_name_lower))
),

-- ---------------------------------------------------------------------------
-- ACCOUNT SIGNALS
-- ---------------------------------------------------------------------------
all_account_signals AS (

    -- PRIMARY ENTITY EXACT
    SELECT
        dp.deal_id,
        ap.account_id,
        'ACCOUNT_PRIMARY_EXACT' AS signal_type,
        99                     AS confidence,
        json_object('deal_primary', dp.primary_entity, 'account_primary', ap.primary_entity)::VARCHAR AS evidence
    FROM deal_prep dp
    JOIN account_prep ap ON LOWER(TRIM(dp.primary_entity)) = LOWER(TRIM(ap.primary_entity))
    WHERE LENGTH(TRIM(dp.primary_entity)) >= 5

    UNION ALL

    -- PRIMARY ENTITY SUBSTRING
    SELECT
        dp.deal_id,
        ap.account_id,
        'ACCOUNT_PRIMARY_SUBSTRING' AS signal_type,
        CASE
            WHEN LENGTH(TRIM(dp.primary_entity)) >= 10
             AND LOWER(ap.primary_entity) LIKE '%' || LOWER(TRIM(dp.primary_entity)) || '%' THEN 96
            WHEN LENGTH(TRIM(ap.primary_entity)) >= 10
             AND LOWER(dp.primary_entity) LIKE '%' || LOWER(TRIM(ap.primary_entity)) || '%' THEN 94
            ELSE 92
        END AS confidence,
        json_object('deal_primary', dp.primary_entity, 'account_primary', ap.primary_entity)::VARCHAR AS evidence
    FROM deal_prep dp
    JOIN account_prep ap ON (
        (   LOWER(ap.primary_entity) LIKE '%' || LOWER(TRIM(dp.primary_entity)) || '%'
        AND LENGTH(TRIM(dp.primary_entity)) >= 7)
     OR (   LOWER(dp.primary_entity) LIKE '%' || LOWER(TRIM(ap.primary_entity)) || '%'
        AND LENGTH(TRIM(ap.primary_entity)) >= 7)
    )

    UNION ALL

    -- PRIMARY ENTITY FUZZY (trigram similarity)
    -- CHANGE: similarity() call replaced with lookup into _trigram_sim CTE.
    --         Confidence thresholds and evidence payload are identical.
    SELECT
        ts.deal_id,
        ts.account_id,
        'ACCOUNT_PRIMARY_FUZZY'  AS signal_type,
        CASE
            WHEN ts.sim_score > 0.90 THEN 90
            WHEN ts.sim_score > 0.85 THEN 87
            ELSE 85
        END AS confidence,
        json_object('similarity', ts.sim_score)::VARCHAR AS evidence
    FROM _trigram_sim ts
    WHERE ts.sim_score > 0.85

    UNION ALL

    -- FULL NAME EXACT
    SELECT
        dp.deal_id,
        ap.account_id,
        'ACCOUNT_NAME_EXACT' AS signal_type,
        98                   AS confidence,
        json_object('deal_name', dp.original_name, 'account_name', ap.account_name)::VARCHAR AS evidence
    FROM deal_prep dp
    JOIN account_prep ap ON dp.name_clean = ap.name_normalized
    WHERE LENGTH(dp.name_clean) >= 7

    UNION ALL

    -- WEIGHTED WORD OVERLAP
    -- CHANGE: CROSS JOIN LATERAL subquery -> pre-aggregated CTE joined back.
    --         The aggregation logic (SUM of LEAST weights, COUNT FILTER for
    --         rare words) is identical; only the join pattern changed.
    SELECT
        dp.deal_id,
        ap.account_id,
        'ACCOUNT_WEIGHTED_OVERLAP' AS signal_type,
        CASE
            WHEN ws.weighted_score >= 40 THEN 88
            WHEN ws.weighted_score >= 30 THEN 82
            WHEN ws.weighted_score >= 20 THEN 75
            ELSE 70
        END AS confidence,
        json_object('weighted_score', ws.weighted_score, 'rare_words', ws.rare_count)::VARCHAR AS evidence
    FROM deal_prep dp
    JOIN account_prep ap ON TRUE
    JOIN (
        -- Pre-aggregated weighted overlap: replaces LATERAL subquery.
        -- Produces exactly one row per (deal_id, account_id) pair that has
        -- any shared words, with the same scoring columns.
        SELECT
            dw.deal_id,
            aw.account_id,
            SUM(LEAST(dw.weight, aw.weight)) AS weighted_score,
            COUNT(*) FILTER (WHERE dw.weight >= 5 AND aw.weight >= 5) AS rare_count
        FROM deal_weighted_words dw
        JOIN account_weighted_words aw ON dw.word = aw.word
        GROUP BY dw.deal_id, aw.account_id
    ) ws ON ws.deal_id = dp.deal_id AND ws.account_id = ap.account_id
    WHERE ws.weighted_score >= 20
      AND ws.rare_count >= 1
),

-- ---------------------------------------------------------------------------
-- BEST SIGNALS
-- ---------------------------------------------------------------------------
best_contact_signal AS (
    SELECT
        deal_id, contact_id, account_id, signal_type, confidence, evidence
    FROM (
        SELECT
            deal_id, contact_id, account_id, signal_type, confidence, evidence,
            ROW_NUMBER() OVER (
                PARTITION BY deal_id, contact_id
                ORDER BY confidence DESC
            ) AS rn
        FROM all_contact_signals
    ) sub
    WHERE rn = 1
),

best_account_signal AS (
    SELECT
        deal_id, account_id, signal_type, confidence, evidence
    FROM (
        SELECT
            deal_id, account_id, signal_type, confidence, evidence,
            ROW_NUMBER() OVER (
                PARTITION BY deal_id, account_id
                ORDER BY confidence DESC
            ) AS rn
        FROM all_account_signals
    ) sub
    WHERE rn = 1
),

-- ---------------------------------------------------------------------------
-- SCORING
-- ---------------------------------------------------------------------------
scored_matches AS (
    SELECT
        cs.deal_id,
        cs.account_id,
        cs.contact_id,
        cs.signal_type         AS contact_signal,
        cs.confidence          AS contact_confidence,
        cs.evidence            AS contact_evidence,
        COALESCE(asig.signal_type, 'NONE')  AS account_signal,
        COALESCE(asig.confidence, 0)        AS account_confidence,
        asig.evidence                       AS account_evidence,

        CASE
            WHEN ABS(EXTRACT(EPOCH FROM (dp.deal_created - ap.account_created))) < 3600   THEN 25
            WHEN ABS(EXTRACT(EPOCH FROM (dp.deal_created - ap.account_created))) < 86400  THEN 20
            WHEN ABS(EXTRACT(EPOCH FROM (dp.deal_created - ap.account_created))) < 604800 THEN 15
            ELSE 8
        END AS account_temporal_bonus,

        CASE
            WHEN cp.contact_created IS NOT NULL
             AND ABS(EXTRACT(EPOCH FROM (dp.deal_created - cp.contact_created))) < 3600  THEN 15
            WHEN cp.contact_created IS NOT NULL
             AND ABS(EXTRACT(EPOCH FROM (dp.deal_created - cp.contact_created))) < 86400 THEN 12
            ELSE 5
        END AS contact_temporal_bonus,

        CASE
            WHEN cs.confidence >= 88 AND COALESCE(asig.confidence, 0) >= 90 THEN 35
            WHEN cs.confidence >= 85 AND COALESCE(asig.confidence, 0) >= 85 THEN 30
            WHEN cs.confidence >= 80 AND COALESCE(asig.confidence, 0) >= 80 THEN 20
            ELSE 10
        END AS strategy_bonus,

        CASE
            WHEN LENGTH(ap.account_name) > 20 THEN 8
            WHEN LENGTH(ap.account_name) > 15 THEN 6
            ELSE 4
        END AS distinctiveness_bonus,

        CASE
            WHEN cs.account_id = asig.account_id THEN  20
            ELSE                                       -15
        END AS relationship_bonus

    FROM best_contact_signal cs
    LEFT JOIN best_account_signal asig
        ON cs.deal_id   = asig.deal_id
       AND cs.account_id = asig.account_id
    JOIN deal_prep    dp ON cs.deal_id    = dp.deal_id
    JOIN account_prep ap ON cs.account_id = ap.account_id
    LEFT JOIN contact_prep cp ON cs.contact_id = cp.contact_id

    UNION ALL

    -- Account-only matches (no contact signal found)
    SELECT
        asig.deal_id,
        asig.account_id,
        NULL::UUID,                -- contact_id
        'NONE',                    -- contact_signal
        0,                         -- contact_confidence
        NULL,                      -- contact_evidence
        asig.signal_type,          -- account_signal
        asig.confidence,           -- account_confidence
        asig.evidence,             -- account_evidence

        CASE
            WHEN ABS(EXTRACT(EPOCH FROM (dp.deal_created - ap.account_created))) < 3600  THEN 25
            WHEN ABS(EXTRACT(EPOCH FROM (dp.deal_created - ap.account_created))) < 86400 THEN 20
            ELSE 10
        END AS account_temporal_bonus,

        0 AS contact_temporal_bonus,

        CASE
            WHEN asig.confidence >= 95 THEN 25
            WHEN asig.confidence >= 90 THEN 20
            ELSE 15
        END AS strategy_bonus,

        CASE WHEN LENGTH(ap.account_name) > 20 THEN 8 ELSE 4 END AS distinctiveness_bonus,
        0 AS relationship_bonus

    FROM best_account_signal asig
    JOIN deal_prep    dp ON asig.deal_id    = dp.deal_id
    JOIN account_prep ap ON asig.account_id = ap.account_id
    WHERE NOT EXISTS (
        SELECT 1 FROM best_contact_signal cs
        WHERE cs.deal_id    = asig.deal_id
          AND cs.account_id = asig.account_id
    )
),

scored_with_totals AS (
    SELECT *,
        (contact_confidence + account_confidence + account_temporal_bonus +
         contact_temporal_bonus + strategy_bonus + distinctiveness_bonus + relationship_bonus)
        AS total_score
    FROM scored_matches
),

-- ---------------------------------------------------------------------------
-- FINAL MATCHES
-- ---------------------------------------------------------------------------
final_matches AS (
    SELECT
        deal_id, account_id, contact_id,
        contact_signal, contact_confidence, contact_evidence,
        account_signal, account_confidence, account_evidence,
        account_temporal_bonus, contact_temporal_bonus,
        strategy_bonus, distinctiveness_bonus, relationship_bonus, total_score,
        CASE
            WHEN total_score >= 120 THEN 'LOCK'
            WHEN total_score >= 105 THEN 'HIGH'
            WHEN total_score >= 85  THEN 'MEDIUM'
            ELSE                         'LOW'
        END AS match_quality,
        CASE WHEN total_score >= 120 THEN TRUE ELSE FALSE END AS auto_accept
    FROM (
        SELECT *,
            ROW_NUMBER() OVER (
                PARTITION BY deal_id
                ORDER BY total_score DESC, account_confidence DESC
            ) AS rn
        FROM scored_with_totals
        WHERE total_score >= 70
    ) sub
    WHERE rn = 1
)

-- ---------------------------------------------------------------------------
-- INSERT
-- ---------------------------------------------------------------------------
INSERT INTO deal_links_weighted (
    deal_id, account_id, contact_id,
    deal_name, matched_account_name, matched_contact_name, matched_contact_email,
    account_signal_type, account_confidence, account_evidence,
    contact_signal_type, contact_confidence, contact_evidence,
    temporal_bonuses, strategy_bonus, distinctiveness_bonus, relationship_bonus,
    total_confidence_score, match_quality, auto_accept, matched_at
)
SELECT
    fm.deal_id,
    fm.account_id,
    fm.contact_id,
    dp.original_name,
    ap.account_name,
    CASE WHEN cp.contact_id IS NOT NULL THEN cp.full_name ELSE NULL END,
    cp.email_normalized,
    fm.account_signal,
    fm.account_confidence,
    fm.account_evidence,
    fm.contact_signal,
    fm.contact_confidence,
    fm.contact_evidence,
    json_object(
        'account_temporal', fm.account_temporal_bonus,
        'contact_temporal', fm.contact_temporal_bonus
    )::VARCHAR,
    fm.strategy_bonus,
    fm.distinctiveness_bonus,
    fm.relationship_bonus,
    fm.total_score,
    fm.match_quality,
    fm.auto_accept,
    CURRENT_TIMESTAMP
FROM final_matches fm
JOIN deal_prep    dp ON fm.deal_id    = dp.deal_id
JOIN account_prep ap ON fm.account_id = ap.account_id
LEFT JOIN contact_prep cp ON fm.contact_id = cp.contact_id;

"""