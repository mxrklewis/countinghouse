-- ============================================================================
--  CONTACT MATCHING - SETUP
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. CREATE NORMALIZED VIEWS
-- ----------------------------------------------------------------------------

-- normalized contacts view with all computed fields
CREATE OR REPLACE VIEW normalized_contacts AS
SELECT 
    id,
    first_name,
    last_name,
    company,
    phone,
    email,
    title,
    city,
    country,
    last_updated,
    date_created,
    data_source,
    
    -- normalized fields (computed)
    LOWER(REGEXP_REPLACE(COALESCE(company, ''), '[^a-z0-9]', '', 'g')) as company_normalized,
    LOWER(SPLIT_PART(email, '@', 2)) as email_domain,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized,
    LOWER(TRIM(CONCAT_WS(' ', city, country))) as location_normalized,
    LOWER(TRIM(CONCAT_WS(' ', first_name, last_name))) as name_normalized,
    
    -- batch_id: group by data_source
    data_source as batch_id
    
FROM raw_contacts
WHERE email IS NOT NULL;


-- normalized companies view with all computed fields
CREATE OR REPLACE VIEW normalized_companies AS
SELECT 
    id,
    name,
    domain,
    phone,
    city,
    country,
    last_updated,
    date_created,
    data_source,
    
    -- normalized fields (computed)
    LOWER(REGEXP_REPLACE(COALESCE(name, ''), '[^a-z0-9]', '', 'g')) as name_normalized,
    LOWER(COALESCE(domain, '')) as domain_normalized,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized,
    LOWER(TRIM(CONCAT_WS(' ', city, country))) as location_normalized
    
FROM raw_companies
WHERE name IS NOT NULL OR domain IS NOT NULL;




-- ----------------------------------------------------------------------------
-- 2. CREATE MATCHES TABLE
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS matches (
    id UUID PRIMARY KEY DEFAULT uuid(),
    contact_id UUID NOT NULL,
    company_id UUID NOT NULL,
    
    confidence_score DOUBLE NOT NULL CHECK (confidence_score >= 0 AND confidence_score <= 1),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'auto_accepted', 'verified', 'rejected')),
    strategies_used VARCHAR[],
    evidence JSON,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    verified_at TIMESTAMPTZ,
    
    -- prevent duplicate matches
    UNIQUE(contact_id, company_id)
);

-- performance indexes
CREATE INDEX IF NOT EXISTS idx_matches_contact ON matches(contact_id);
CREATE INDEX IF NOT EXISTS idx_matches_company ON matches(company_id);
CREATE INDEX IF NOT EXISTS idx_matches_status ON matches(status) WHERE status != 'rejected';
CREATE INDEX IF NOT EXISTS idx_matches_confidence ON matches(confidence_score DESC) WHERE status != 'rejected';
CREATE INDEX IF NOT EXISTS idx_matches_created ON matches(created_at DESC);




-- ----------------------------------------------------------------------------
-- 3. CREATE VERIFIED MATCHES TABLE
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS verified_matches (
    id UUID PRIMARY KEY DEFAULT uuid(),
    contact_id UUID NOT NULL,
    company_id UUID NOT NULL,
    is_correct BOOLEAN NOT NULL,
    
    signals_present JSON NOT NULL,
    signals_absent JSON,
    confidence_at_verification DOUBLE,
    
    verified_by INTEGER,
    verified_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    notes TEXT,
    
    -- prevent duplicate verifications
    UNIQUE(contact_id, company_id)
);

-- performance indexes
CREATE INDEX IF NOT EXISTS idx_verified_contact ON verified_matches(contact_id);
CREATE INDEX IF NOT EXISTS idx_verified_company ON verified_matches(company_id);
CREATE INDEX IF NOT EXISTS idx_verified_correct ON verified_matches(is_correct);




-- ----------------------------------------------------------------------------
-- 4. CREATE SIGNAL WEIGHTS TABLE
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS signal_weights (
    strategy TEXT PRIMARY KEY,
    weight DOUBLE NOT NULL DEFAULT 1.0 CHECK (weight >= 0 AND weight <= 2.0),
    
    true_positives INT NOT NULL DEFAULT 0,
    false_positives INT NOT NULL DEFAULT 0,
    true_negatives INT NOT NULL DEFAULT 0,
    false_negatives INT NOT NULL DEFAULT 0,
    
    precision DOUBLE,
    recall DOUBLE,
    f1_score DOUBLE,
    
    last_updated TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);




-- ----------------------------------------------------------------------------
-- 5. SEED INITIAL SIGNAL WEIGHTS
-- ----------------------------------------------------------------------------

INSERT INTO signal_weights (strategy, weight) VALUES
    ('domain_exact', 1.2),
    ('domain_fuzzy', 1.0),
    ('name_similarity', 1.0),
    ('phone_sequential', 1.1),
    ('phone_area_code', 0.8),
    ('geo_micro', 0.9),
    ('update_pattern', 1.0),
    ('graph_cooccurrence', 1.1),
    ('common_name', 1.0),
    ('title_hierarchy', 1.0),
    ('batch_timing', 1.0)
ON CONFLICT (strategy) DO NOTHING;




-- ----------------------------------------------------------------------------
--  SETUP COMPLETE
-- ----------------------------------------------------------------------------