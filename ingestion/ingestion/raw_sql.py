RAW_COMPANIES = """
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


RAW_CONTACTS = """
    CREATE TABLE IF NOT EXISTS raw_contacts (
        id UUID PRIMARY KEY,
        first_name TEXT,
        last_name TEXT,
        company TEXT,
        phone TEXT,
        email TEXT,
        title TEXT,
        city TEXT,
        country TEXT,
        last_updated TIMESTAMPTZ NOT NULL,
        date_created TIMESTAMPTZ NOT NULL,
        data_source TEXT,
    
    CONSTRAINT unique_raw_contact UNIQUE (id, date_created)
    );
"""



RAW_DEALS = """
    CREATE TABLE IF NOT EXISTS raw_deals (
        id UUID PRIMARY KEY,
        deal_name TEXT NOT NULL,
        amount DECIMAL(15,2),
        amount_usd DECIMAL(15,2),
        stage INT,
        expected_close_date DATE,
        close_date DATE,
        is_closed BOOLEAN DEFAULT FALSE,
        is_won BOOLEAN DEFAULT FALSE,
        last_updated TIMESTAMPTZ NOT NULL,
        date_created TIMESTAMPTZ NOT NULL,
        data_source TEXT,
    
    CONSTRAINT unique_raw_deal UNIQUE (id, date_created)
    );
"""



