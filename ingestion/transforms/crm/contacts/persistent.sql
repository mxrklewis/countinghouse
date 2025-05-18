-- ----------------------------------------------------------------------------
--  PERSISTENT DATA: SETUP START (USER DB & ML DB)
-- ----------------------------------------------------------------------------

--  ---------------------------  USER DB --------------------------------------

-- ----------------------------------------------------------------------------
-- 1. CREATE MATCHES TABLE (USER DB)
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(), -- uuid() for duck db 
    contact_id UUID NOT NULL,
    company_id UUID NOT NULL,
    
    confidence_score DECIMAL(15, 2) NOT NULL CHECK (confidence_score >= 0 AND confidence_score <= 1),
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
-- 2. CREATE VERIFIED MATCHES TABLE (USER DB)
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS verified_matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(), -- uuid() for duck db 
    contact_id UUID NOT NULL,
    company_id UUID NOT NULL,
    is_correct BOOLEAN NOT NULL,
    
    signals_present JSON NOT NULL,
    signals_absent JSON,
    confidence_at_verification DECIMAL(15, 2),
    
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




--  ---------------------------  MACHINE LEARNING DB --------------------------------------


-- ----------------------------------------------------------------------------
-- 3. CREATE SIGNAL WEIGHTS TABLE (UNIVERSAL DB = MachineLearning)
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS signal_weights (
    strategy TEXT PRIMARY KEY,
    weight DECIMAL(15, 2) NOT NULL DEFAULT 1.0 CHECK (weight >= 0 AND weight <= 2.0),
    
    true_positives INT NOT NULL DEFAULT 0,
    false_positives INT NOT NULL DEFAULT 0,
    true_negatives INT NOT NULL DEFAULT 0,
    false_negatives INT NOT NULL DEFAULT 0,
    
    precision DECIMAL(15, 2),
    recall DECIMAL(15, 2),
    f1_score DECIMAL(15, 2),
    
    last_updated TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);




-- ----------------------------------------------------------------------------
-- 4. SEED INITIAL SIGNAL WEIGHTS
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