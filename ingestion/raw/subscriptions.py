CREATE_SUBSCRIPTIONS = """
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

INSERT_SUBSCRIPTIONS = """

"""