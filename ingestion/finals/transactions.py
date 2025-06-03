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


INSERT_TRANSACTIONS = f"""
    INSERT INTO revenue_transactions(
        id, account_id, purchaser_name, customer_id, purchaser_email, purchaser_phone, transaction_amount, 
        currency, transaction_amount_usd, payment_status, failure_code, failure_message, transaction_type, 
        payment_method, approximate_location, card_last_4, card_expiry, subscription_id, invoice_id,
        transaction_date, last_updated, data_source
    )
    
    SELECT 
        t.id,

        CASE
            WHEN tm.target_type = 'company' THEN tm.target_id
            WHEN tm.target_type = 'contact' THEN c.account_id
            WHEN tm.target_type = 'deal' THEN o.account_id
        END,

        t.purchaser_name,
        t.customer_id,
        t.purchaser_email,
        t.purchaser_phone,
        t.transaction_amount,
        t.currency,
        t.transaction_amount_usd,
        t.payment_status,
        t.failure_code,
        t.failure_message,
        t.transaction_type,
        t.payment_method,
        t.approximate_location,
        t.card_last_4,
        t.card_expiry,
        t.subscription_id,
        t.invoice_id,
        t.transaction_date,
        t.last_updated,
        t.data_source
    
    FROM raw_transactions t

    INNER JOIN {TRANSACTION_MATCHES} tm 
        ON t.id = tm.transaction_id

    LEFT JOIN contacts c
        ON tm.target_type = 'contact'
        AND c.id = tm.target_id

    LEFT JOIN opportunities o
        ON tm.target_type = 'deal'
        AND o.id = tm.target_id
    
    ON CONFLICT (id, account_id) DO NOTHING;
"""