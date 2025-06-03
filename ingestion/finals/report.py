
CREATE_REPORTS_TABLE = """
    CREATE TABLE IF NOT EXISTS intelligence_reports (
        
        -- identifiers
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        report_date DATE NOT NULL,
        report_type TEXT NOT NULL,
        
        -- the full json report
        report_data JSON NOT NULL,
        
        -- metadata
        generated_at TIMESTAMPTZ NOT NULL,
        created_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        
        -- primary key
        CONSTRAINT unique_intelligence_report UNIQUE (report_date, report_type)
    );
"""