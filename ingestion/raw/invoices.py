CREATE_INVOICES = """
    CREATE TABLE IF NOT EXISTS invoices (
    
        id  UUID PRIMARY KEY,
        customer_id  UUID NOT NULL,
        transaction_id  UUID DEFAULT NULL,
        subscription_id  UUID DEFAULT NULL,
        
        -- Invoice Details
        status TEXT NOT NULL, -- draft, open, paid, void, uncollectible
        
        -- Amounts (all in smallest currency unit, e.g., cents)
        total DECIMAL(15, 4),
        amount_due DECIMAL(15, 4),
        amount_paid DECIMAL(15, 4) DEFAULT 0,
        amount_remaining DECIMAL(15, 4) DEFAULT 0,
        
        -- Currency & Pricing
        currency TEXT NOT NULL,

        -- Amounts (USD Normalized)
        total_usd DECIMAL(15, 4) NOT NULL,
        amount_due_usd DECIMAL(15, 4) NOT NULL,
        amount_paid_usd DECIMAL(15, 4) DEFAULT 0,
        amount_remaining_usd DECIMAL(15, 4) DEFAULT 0,
    
        -- Payment Details
        collection_method TEXT, -- charge_automatically, send_invoice
        
        -- Billing Info
        billing_reason TEXT, -- subscription_create, subscription_cycle, manual, etc.
        attempt_count INT DEFAULT 0,
        auto_advance BOOLEAN DEFAULT TRUE,

        -- Tracking
        created_at TIMESTAMPTZ,
        paid_at TIMESTAMPTZ NULL,
        finalized_at TIMESTAMPTZ NULL,
        updated_at TIMESTAMPTZ,

        -- External References
        data_source TEXT
    );
"""

INSERT_INVOICES = """

"""