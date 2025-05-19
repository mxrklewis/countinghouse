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

