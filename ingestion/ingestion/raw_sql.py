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



RAW_EMAILS = """
    CREATE TABLE IF NOT EXISTS raw_emails (
        id UUID PRIMARY KEY,
        sender TEXT,
        email TEXT,
        domain TEXT,
        flow TEXT DEFAULT 'incoming',
        subject TEXT,
        date_created TIMESTAMPTZ NOT NULL,
        data_source TEXT
    );
"""



RAW_TRANSACTIONS = """
    CREATE TABLE IF NOT EXISTS raw_transactions (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        purchaser_name TEXT,
        customer_id UUID,
        purchaser_email TEXT,
        purchaser_phone TEXT,
        transaction_amount DECIMAL(15, 2) NOT NULL,
        currency TEXT DEFAULT 'USD',
        transaction_amount_usd DECIMAL(15, 2) NOT NULL, -- normalized column
        payment_status TEXT NOT NULL,
        failure_code TEXT,
        failure_message TEXT,
        transaction_type TEXT NOT NULL,
        payment_method TEXT,
        approximate_location TEXT,
        card_last_4 TEXT,
        card_expiry TEXT,
        subscription_id TEXT,
        invoice_id TEXT,
        transaction_date TIMESTAMPTZ NOT NULL,
        last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        data_source TEXT,
    
    CONSTRAINT unique_raw_transaction UNIQUE (id, transaction_date)
    );
"""



