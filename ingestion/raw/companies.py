CREATE_RAW_COMPANIES = """
    CREATE TABLE IF NOT EXISTS raw_companies (
        id UUID PRIMARY KEY,
        name TEXT,
        domain TEXT,
        phone TEXT,
        city TEXT,
        country TEXT,
        last_updated TIMESTAMPTZ NOT NULL,
        date_created TIMESTAMPTZ NOT NULL,
        data_source TEXT,
    
        CONSTRAINT unique_raw_company UNIQUE (id, date_created)
    );
"""



INSERT_RAW_COMPANIES = """

"""