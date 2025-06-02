
CREATE_ACCOUNTS = """
    CREATE TABLE IF NOT EXISTS accounts (
        id UUID PRIMARY KEY,
        account_name TEXT NOT NULL,
        domain TEXT,
        phone TEXT,
        location TEXT,
        is_active BOOLEAN DEFAULT TRUE,
        created_date TIMESTAMPTZ NOT NULL,
        updated_date TIMESTAMPTZ NOT NULL,
        data_source TEXT,

        CONSTRAINT unique_account UNIQUE(id, created_date)
    );
"""



INSERT_ACCOUNTS = """
    INSERT INTO accounts (
        id, account_name, domain, phone, location, updated_date, created_date, data_source
    )
    
    SELECT 
        id,
        name,
        domain,
        phone,
        CONCAT_WS(', ', city, country) as location,
        last_updated,
        date_created,
        data_source
    FROM raw_companies
     
    ON CONFLICT (id, created_date)
    DO UPDATE SET 
        account_name = EXCLUDED.account_name,
        domain = EXCLUDED.domain,
        phone = EXCLUDED.phone,
        location = EXCLUDED.location,
        updated_date = EXCLUDED.updated_date,
        data_source = EXCLUDED.data_source
        WHERE accounts.updated_date < EXCLUDED.updated_date;
"""