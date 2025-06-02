from TABLES import TRANSACTION_MATCHES


CREATE_TRANSACTIONS = """
    CREATE TABLE IF NOT EXISTS revenue_transactions (
        id UUID PRIMARY KEY,
        account_id UUID,
        opportunity_id UUID DEFAULT NULL,
        purchaser_name TEXT,
        customer_id UUID NOT NULL,
        purchaser_email TEXT,
        purchaser_phone TEXT,
        transaction_amount DECIMAL(15, 2) NOT NULL,
        currency TEXT DEFAULT 'USD',
        transaction_amount_usd DECIMAL(15, 2) NOT NULL, -- normalized column
        payment_status TEXT,
        failure_code TEXT,
        failure_message TEXT,
        transaction_type TEXT,
        payment_method TEXT,
        approximate_location TEXT DEFAULT NULL,
        card_last_4 TEXT,
        card_expiry TEXT,
        subscription_id TEXT,
        invoice_id TEXT,
        transaction_date TIMESTAMPTZ NOT NULL,
        last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        data_source TEXT,

        CONSTRAINT fk_account FOREIGN KEY (account_id) REFERENCES accounts(id),
        CONSTRAINT unique_revenue_transaction UNIQUE(id, account_id)
    );
"""


