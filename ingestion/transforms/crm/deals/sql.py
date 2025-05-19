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

