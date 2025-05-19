--  DEAL MATCHES TABLE
-- ------------------------------------------------------------

CREATE TABLE deal_matches (
  id UUID PRIMARY KEY,
          
  -- Foreign keys
  deal_id UUID NOT NULL,
  account_id UUID,
  contact_id UUID,

  -- Final score
  raw_score NUMERIC(6,2) NOT NULL,

  -- Classification
  match_quality TEXT NOT NULL CHECK (match_quality IN ('LOCK', 'HIGH', 'MEDIUM', 'LOW', 'REVIEW')),
  status TEXT DEFAULT 'auto-accepted',

  -- Metadata
  matched_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),

  -- Constrains
  UNIQUE(deal_id)
);