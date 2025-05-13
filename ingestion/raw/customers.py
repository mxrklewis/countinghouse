CREATE_RAW_CUSTOMERS = """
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


INSERT_RAW_CUSTOMERS = """

"""