from TABLES import DEAL_MATCHES


CREATE_OPPORTUNITIES = """
    CREATE TABLE IF NOT EXISTS opportunities (
        id UUID PRIMARY KEY,
        account_id UUID NOT NULL,
        opportunity_name TEXT NOT NULL,
        stage INT NOT NULL,
        amount DECIMAL(15,2),
        amount_usd DECIMAL(15,2),
        expected_close_date DATE,
        close_date DATE,
        is_closed BOOLEAN, 
        is_won BOOLEAN,
        created_date TIMESTAMPTZ NOT NULL,
        updated_date TIMESTAMPTZ NOT NULL,
        data_source TEXT,

        CONSTRAINT fk_account FOREIGN KEY (account_id) REFERENCES accounts(id),
        CONSTRAINT unique_opportunity UNIQUE(id, account_id)

    );
"""


INSERT_OPPORTUNITIES = f"""
    INSERT INTO opportunities(
        id, account_id, opportunity_name, stage, amount, amount_usd, expected_close_date, close_date, 
        is_closed, is_won, created_date, updated_date, data_source
    )
    
    SELECT 
        d.id,
        dm.account_id,
        d.deal_name,
        d.stage,
        d.amount,
        d.amount_usd,
        d.expected_close_date,
        d.close_date,
        d.is_closed,
        d.is_won,
        d.date_created,
        d.last_updated,
        d.data_source
    
    FROM raw_deals d
    INNER JOIN {DEAL_MATCHES} dm ON d.id = dm.deal_id
    
    ON CONFLICT (id, account_id) DO NOTHING;
"""