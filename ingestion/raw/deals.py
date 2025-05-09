CREATE_RAW_DEALS = """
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


INSERT_RAW_DEALS = """

"""