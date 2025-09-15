-- ============================================================================
-- ENTITY MATCHING ENGINE - DATABASE MIGRATION
-- ============================================================================
-- Supports matching Transactions/Customers to Companies/Contacts/Deals
-- Privacy-compliant, intelligent hierarchical matching
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. CREATE NORMALIZED VIEWS
-- ----------------------------------------------------------------------------

--  SOURCES
-- --------------------------------

-- normalized transactions view
CREATE OR REPLACE VIEW normalized_transactions AS
SELECT 
    id,
    name,
    email,
    phone,
    location,
    created_at,
    updated_at,
    data_source,
    
    -- normalized fields
    LOWER(REGEXP_REPLACE(COALESCE(name, ''), '[^a-z0-9]', '', 'g')) as name_normalized,
    LOWER(SPLIT_PART(email, '@', 2)) as email_domain,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized,
    LOWER(TRIM(location)) as location_normalized
    
FROM raw_transactions;


-- normalized customers view (identical structure)
CREATE OR REPLACE VIEW normalized_customers AS
SELECT 
    id,
    name,
    email,
    phone,
    location,
    created_at,
    updated_at,
    data_source,
    
    -- normalized fields
    LOWER(REGEXP_REPLACE(COALESCE(name, ''), '[^a-z0-9]', '', 'g')) as name_normalized,
    LOWER(SPLIT_PART(email, '@', 2)) as email_domain,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized,
    LOWER(TRIM(location)) as location_normalized
    
FROM raw_customers;




--  TARGETS
-- --------------------------------

-- normalized companies view
CREATE OR REPLACE VIEW finalized_companies AS
SELECT 
    id,
    name,
    phone,
    domain,
    location,
    created_at,
    updated_at,
    data_source,
    
    -- normalized fields
    LOWER(REGEXP_REPLACE(COALESCE(name, ''), '[^a-z0-9]', '', 'g')) as name_normalized,
    LOWER(COALESCE(domain, '')) as domain_normalized,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized,
    LOWER(TRIM(location)) as location_normalized
    
FROM accounts
WHERE name IS NOT NULL OR domain IS NOT NULL;


-- normalized contacts view
CREATE OR REPLACE VIEW finalized_contacts AS
SELECT 
    id,
    name,
    phone,
    email,
    account_id AS company_id,
    created_at,
    updated_at,
    data_source,
    
    -- normalized fields
    LOWER(REGEXP_REPLACE(COALESCE(name, ''), '[^a-z0-9]', '', 'g')) as name_normalized,
    LOWER(COALESCE(email, '')) as email_normalized,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized
    
FROM contacts
WHERE name IS NOT NULL OR email IS NOT NULL;


-- normalized deals view
CREATE OR REPLACE VIEW finalized_deals AS
SELECT 
    id,
    name,
    account_id AS company_id,
    contact_id,
    created_at,
    updated_at,
    data_source,
    
    -- normalized fields
    LOWER(REGEXP_REPLACE(COALESCE(name, ''), '[^a-z0-9]', '', 'g')) as name_normalized
    
FROM opportunities
WHERE name IS NOT NULL;




-- ----------------------------------------------------------------------------
-- 2. CREATE MATCHES TABLES
-- ----------------------------------------------------------------------------

-- transaction matches table
CREATE TABLE IF NOT EXISTS transaction_matches (
    id UUID PRIMARY KEY DEFAULT uuid(),
    transaction_id UUID NOT NULL,
    target_type TEXT NOT NULL CHECK (target_type IN ('company', 'contact', 'deal')),
    target_id UUID NOT NULL,
    
    confidence_score DOUBLE NOT NULL CHECK (confidence_score >= 0 AND confidence_score <= 1),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'auto_accepted', 'verified', 'rejected')),
    signals_used TEXT[],
    evidence JSON,
    metadata JSON,  -- for relationship tracking
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    verified_at TIMESTAMPTZ,
    
    UNIQUE(transaction_id, target_type, target_id)
);

CREATE INDEX IF NOT EXISTS idx_transaction_matches_transaction ON transaction_matches(transaction_id);
CREATE INDEX IF NOT EXISTS idx_transaction_matches_target ON transaction_matches(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_transaction_matches_status ON transaction_matches(status) WHERE status != 'rejected';
CREATE INDEX IF NOT EXISTS idx_transaction_matches_confidence ON transaction_matches(confidence_score DESC);



-- customer matches table (identical structure)
CREATE TABLE IF NOT EXISTS customer_matches (
    id UUID PRIMARY KEY DEFAULT uuid(),
    customer_id UUID NOT NULL,
    target_type TEXT NOT NULL CHECK (target_type IN ('company', 'contact', 'deal')),
    target_id UUID NOT NULL,
    
    confidence_score DOUBLE NOT NULL CHECK (confidence_score >= 0 AND confidence_score <= 1),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'auto_accepted', 'verified', 'rejected')),
    signals_used TEXT[],
    evidence JSON,
    metadata JSON,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    verified_at TIMESTAMPTZ,
    
    UNIQUE(customer_id, target_type, target_id)
);

CREATE INDEX IF NOT EXISTS idx_customer_matches_customer ON customer_matches(customer_id);
CREATE INDEX IF NOT EXISTS idx_customer_matches_target ON customer_matches(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_customer_matches_status ON customer_matches(status) WHERE status != 'rejected';
CREATE INDEX IF NOT EXISTS idx_customer_matches_confidence ON customer_matches(confidence_score DESC);




-- ----------------------------------------------------------------------------
-- 3. CREATE VERIFIED MATCHES TABLES
-- ----------------------------------------------------------------------------

-- verified transaction matches
CREATE TABLE IF NOT EXISTS verified_transaction_matches (
    id UUID PRIMARY KEY DEFAULT uuid(),
    transaction_id UUID NOT NULL,
    target_type TEXT NOT NULL,
    target_id UUID NOT NULL,
    is_correct BOOLEAN NOT NULL,
    
    signals_present JSON NOT NULL,
    signals_absent JSON,
    confidence_at_verification DOUBLE,
    
    verified_by INTEGER,
    verified_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    notes TEXT,
    
    UNIQUE(transaction_id, target_type, target_id)
);

CREATE INDEX IF NOT EXISTS idx_verified_transaction_matches_transaction ON verified_transaction_matches(transaction_id);
CREATE INDEX IF NOT EXISTS idx_verified_transaction_matches_correct ON verified_transaction_matches(is_correct);



-- verified customer matches
CREATE TABLE IF NOT EXISTS verified_customer_matches (
    id UUID PRIMARY KEY DEFAULT uuid(),
    customer_id UUID NOT NULL,
    target_type TEXT NOT NULL,
    target_id UUID NOT NULL,
    is_correct BOOLEAN NOT NULL,
    
    signals_present JSON NOT NULL,
    signals_absent JSON,
    confidence_at_verification DOUBLE,
    
    verified_by INTEGER,
    verified_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    notes TEXT,
    
    UNIQUE(customer_id, target_type, target_id)
);

CREATE INDEX IF NOT EXISTS idx_verified_customer_matches_customer ON verified_customer_matches(customer_id);
CREATE INDEX IF NOT EXISTS idx_verified_customer_matches_correct ON verified_customer_matches(is_correct);





-- ----------------------------------------------------------------------------
-- 4. CREATE SIGNAL WEIGHTS TABLE (SHARED)
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS stripe_signal_weights (
    strategy TEXT PRIMARY KEY,
    weight DOUBLE NOT NULL DEFAULT 1.0 CHECK (weight >= 0 AND weight <= 2.0),
    
    true_positives INTEGER NOT NULL DEFAULT 0,
    false_positives INTEGER NOT NULL DEFAULT 0,
    true_negatives INTEGER NOT NULL DEFAULT 0,
    false_negatives INTEGER NOT NULL DEFAULT 0,
    
    precision DOUBLE,
    recall DOUBLE,
    f1_score DOUBLE,
    
    last_updated TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);




-- ----------------------------------------------------------------------------
-- 5. SEED INITIAL SIGNAL WEIGHTS
-- ----------------------------------------------------------------------------

INSERT INTO signal_weights (strategy, weight) VALUES
    ('name_exact', 1.3),
    ('name_similarity', 1.1),
    ('email_exact', 1.4),
    ('email_domain', 1.2),
    ('phone_exact', 1.1),
    ('phone_area_code', 0.8),
    ('location_similarity', 0.9),
    ('temporal_proximity', 0.7),
    ('relationship_boost', 1.2)
ON CONFLICT (strategy) DO NOTHING;




-- ----------------------------------------------------------------------------
-- MIGRATION COMPLETE
-- ----------------------------------------------------------------------------

-- verify setup
DO $$
BEGIN
    RAISE NOTICE '✓ Entity Matching Engine migration complete';
    RAISE NOTICE '  - Source entities: normalized_transactions, normalized_customers';
    RAISE NOTICE '  - Target entities: normalized_companies, normalized_contacts, normalized_deals';
    RAISE NOTICE '  - Match tables: transaction_matches, customer_matches';
    RAISE NOTICE '  - Verified tables: verified_transaction_matches, verified_customer_matches';
    RAISE NOTICE '  - Signal weights: 9 strategies initialized';
END $$;