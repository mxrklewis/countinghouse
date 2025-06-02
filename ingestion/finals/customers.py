# needs a little polishing for contact_id and opportunity_id 

from TABLES import CUSTOMER_MATCHES


CREATE_CUSTOMERS = """
    CREATE TABLE IF NOT EXISTS customers (
        id UUID PRIMARY KEY,
        account_id UUID,
        contact_id UUID DEFAULT NULL,
        opportunity_id UUID DEFAULT NULL,
        purchaser_name TEXT,
        purchaser_email TEXT,
        purchaser_phone TEXT,
        approximate_location TEXT DEFAULT NULL,
        last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        data_source TEXT,

        CONSTRAINT fk_account FOREIGN KEY (account_id) REFERENCES accounts(id),
        CONSTRAINT unique_customer UNIQUE(id, account_id)
    );
"""


INSERT_CUSTOMERS = f"""
    INSERT INTO customers(
        id, account_id, purchaser_name, purchaser_email, purchaser_phone, approximate_location, 
        last_updated, data_source
    )
    
    SELECT 
        c.id,

        CASE
            WHEN cm.target_type = 'company' THEN cm.target_id
            WHEN cm.target_type = 'contact' THEN c.account_id
            WHEN cm.target_type = 'deal' THEN o.account_id
        END,

        c.purchaser_name,
        c.purchaser_email,
        c.purchaser_phone,

        CONCAT_WS(', ', c.city, c.country) as approximate_location,

        c.last_updated,
        c.data_source
    
    FROM raw_customers c

    
    INNER JOIN {CUSTOMER_MATCHES} cm 
        ON c.id = cm.customer_id

    LEFT JOIN contacts c
        ON cm.target_type = 'contact'
        AND c.id = cm.target_id

    LEFT JOIN opportunities o
        ON cm.target_type = 'deal'
        AND o.id = cm.target_id
    
    ON CONFLICT (id, account_id) DO NOTHING;
"""