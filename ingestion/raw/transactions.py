CREATE_RAW_TRANSACTIONS = """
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



INSERT_RAW_TRANSACTIONS = """

"""