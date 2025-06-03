-- =====================================================================================
--  UNIVERSAL INTELLIGENCE REPORTS TABLE (SIMPLE JSONB STORAGE)
-- =====================================================================================
--  purpose: store ANY intelligence report as JSONB - maximum flexibility
--
--  design philosophy:
--    - store complete JSON report in jsonb column
--    - minimal columns (id, date, type, json)
--    - GIN index for fast jsonb queries
--    - works for ANY entity type (accounts, deals, opportunities, etc.)
-- =====================================================================================

CREATE TABLE IF NOT EXISTS intelligence_reports (
    
    -- identifiers
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    report_date DATE NOT NULL,
    report_type TEXT NOT NULL,
    
    -- the full json report - no more JSON
    report_data JSON NOT NULL,
    
    -- metadata
    generated_at TIMESTAMPTZ NOT NULL,
    created_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- primary key
    CONSTRAINT unique_intelligence_report UNIQUE (report_date, report_type)
);


-- =====================================================================================
--  INDEXES
-- =====================================================================================

-- date-based queries
CREATE INDEX IF NOT EXISTS idx_ir_report_date 
    ON intelligence_reports(report_date DESC);

-- entity lookup
CREATE INDEX IF NOT EXISTS idx_ir_id 
    ON intelligence_reports(id);

-- report type
CREATE INDEX IF NOT EXISTS idx_ir_report_type 
    ON intelligence_reports(report_type);


-- =====================================================================================
--  COMMENTS
-- =====================================================================================

COMMENT ON TABLE intelligence_reports IS 
    'universal intelligence reports stored as JSONB for maximum flexibility';

COMMENT ON COLUMN intelligence_reports.report_data IS 
    'complete intelligence report as JSON - ACTUAL RAW JSON';

