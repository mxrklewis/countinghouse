-- ----------------------------------------------------------------------------
--  PERSISTENT DATA: SETUP START (USER DB & ML DB)
-- ----------------------------------------------------------------------------

--  ---------------------------  USER DB --------------------------------------


-- ----------------------------------------------------------------------------
-- 1. CREATE MATCHES TABLES (USER DB)
-- ----------------------------------------------------------------------------

-- 1.1. TRANSACTION MATCHES
-- -------------------------
CREATE TABLE IF NOT EXISTS transaction_matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(), -- uuid() for duck db 
    transaction_id UUID NOT NULL,
    
    target_type TEXT NOT NULL CHECK (target_type IN ('company', 'contact', 'deal')),
    target_id UUID NOT NULL,
    
    confidence_score DECIMAL(15, 2) NOT NULL CHECK (confidence_score >= 0 AND confidence_score <= 1),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'auto_accepted', 'verified', 'rejected')),
    signals_used VARCHAR[],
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



-- 1.2. CUSTOMER MATCHES
-- ----------------------
CREATE TABLE IF NOT EXISTS customer_matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(), -- uuid() for duck db 
    customer_id UUID NOT NULL,
    
    target_type TEXT NOT NULL CHECK (target_type IN ('company', 'contact', 'deal')),
    target_id UUID NOT NULL,
    
    confidence_score DECIMAL(15, 2) NOT NULL CHECK (confidence_score >= 0 AND confidence_score <= 1),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'auto_accepted', 'verified', 'rejected')),
    signals_used VARCHAR[],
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
-- 2. CREATE VERIFIED MATCHES TABLES (USER DB)
-- ----------------------------------------------------------------------------

-- 2.1. VERIFIED TRANSACTION MATCHES
-- ----------------------------------
CREATE TABLE IF NOT EXISTS verified_transaction_matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(), -- uuid() for duck db 
    transaction_id UUID NOT NULL,
    
    target_type TEXT NOT NULL,
    target_id UUID NOT NULL,
    
    is_correct BOOLEAN NOT NULL,
    
    signals_present JSON NOT NULL,
    signals_absent JSON,
    confidence_at_verification DECIMAL(15, 2),
    
    verified_by INTEGER,
    verified_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    notes TEXT,
    
    UNIQUE(transaction_id, target_type, target_id)
);

CREATE INDEX IF NOT EXISTS idx_verified_transaction_matches_transaction ON verified_transaction_matches(transaction_id);
CREATE INDEX IF NOT EXISTS idx_verified_transaction_matches_correct ON verified_transaction_matches(is_correct);



-- 2.2. VERIFIED CUSTOMER MATCHES
-- -------------------------------
CREATE TABLE IF NOT EXISTS verified_customer_matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(), -- uuid() for duck db 
    customer_id UUID NOT NULL,
    target_type TEXT NOT NULL,
    target_id UUID NOT NULL,
    is_correct BOOLEAN NOT NULL,
    
    signals_present JSON NOT NULL,
    signals_absent JSON,
    confidence_at_verification DECIMAL(15, 2),
    
    verified_by INTEGER,
    verified_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    notes TEXT,
    
    UNIQUE(customer_id, target_type, target_id)
);

CREATE INDEX IF NOT EXISTS idx_verified_customer_matches_customer ON verified_customer_matches(customer_id);
CREATE INDEX IF NOT EXISTS idx_verified_customer_matches_correct ON verified_customer_matches(is_correct);






--  ---------------------------  MACHINE LEARNING DB --------------------------------------


-- ----------------------------------------------------------------------------
-- 3. CREATE SIGNAL WEIGHTS TABLE (SHARED DB) | (STRIPE SIGNAL WEIGHTS)
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS stripe_signal_weights (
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
-- 4. SEED INITIAL SIGNAL WEIGHTS (STRIPE SIGNAL WEIGHTS)
-- ----------------------------------------------------------------------------

INSERT INTO stripe_signal_weights (strategy, weight) VALUES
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
--  SETUP COMPLETE
-- ----------------------------------------------------------------------------