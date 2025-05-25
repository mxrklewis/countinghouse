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

