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



RAW_CUSTOMERS = """
    CREATE TABLE IF NOT EXISTS raw_customers (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        purchaser_name TEXT,
        purchaser_email TEXT,
        purchaser_phone TEXT,
        city TEXT,
        country TEXT,
        last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        data_source TEXT,
    
        CONSTRAINT unique_raw_customer UNIQUE (id)
    );
"""



SUBSCRIPTIONS = """
    CREATE TABLE IF NOT EXISTS subscriptions (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        customer_id UUID NOT NULL,
        
        -- Status & Lifecycle
        status TEXT NOT NULL, -- active, canceled etc.
        current_period_start TIMESTAMPTZ,
        current_period_end TIMESTAMPTZ,
        cancel_at TIMESTAMPTZ NULL, -- the real date to cancel
        clicked_canceled_at TIMESTAMPTZ NULL,  -- date user clicked cancel
        ended_at TIMESTAMPTZ NULL,
        trial_start TIMESTAMPTZ NULL,
        trial_end TIMESTAMPTZ NULL,
        
        -- Billing Details
        billing_period TEXT, -- monthly, annual, etc.
        billing_period_unit TEXT, -- month, year, week
        billing_period_value INT, -- 1, 3, 6, 12, etc.
        
        -- Pricing
        currency TEXT NOT NULL, -- USD, EUR, GBP
        plan_id TEXT, -- reference to plan/price
        plan_name TEXT,
        plan_amount DECIMAL(15, 4), -- base plan amount
        plan_amount_usd DECIMAL(15, 4), -- base plan amount
        
        -- Payment & Collection
        collection_method TEXT, -- charge_automatically, send_invoice
        days_until_due INT DEFAULT NULL,
        
        -- Quantities & Add-ons
        quantity INT DEFAULT 1,
        has_scheduled_changes BOOLEAN DEFAULT FALSE,
        
        -- External References
        data_source TEXT, -- 'stripe' or 'chargebee'
        
        -- JSON for flexibility [NOT JSONB] 
        metadata JSON, -- custom fields, tags, etc.

        -- Metadata & Tracking
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    );
"""



INVOICES = """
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