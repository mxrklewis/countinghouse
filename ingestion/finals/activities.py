
CREATE_ACTIVITIES = """
    CREATE TABLE IF NOT EXISTS activities (
        id UUID PRIMARY KEY,
        account_id UUID NOT NULL,
        opportunity_id UUID DEFAULT NULL,  -- IF EXISTS 
        contact_id UUID,
        activity_type TEXT DEFAULT 'email', 
        subject TEXT,
        flow TEXT DEFAULT 'incoming',
        notes TEXT DEFAULT NULL, -- NOT INCLUDED
        activity_date TIMESTAMPTZ NOT NULL,
        data_source TEXT,

        CONSTRAINT fk_account FOREIGN KEY (account_id) REFERENCES accounts(id),
        CONSTRAINT fk_contact FOREIGN KEY (contact_id) REFERENCES contacts(id),

        CONSTRAINT unique_activity UNIQUE (id, account_id)
    );
"""


INSERT_ACTIVITIES = """

"""


INSERT_ACTIVITIES_FROM_TRANSACTIONS = """
    INSERT INTO activities(
        id, account_id, subject, activity_date, 
        data_source 
    ) 
    
    SELECT 
        t.id, 
        t.account_id,
        'NEW PAYMENT', 
        t.transaction_date,
        t.data_source
    
    FROM revenue_transactions t
    
    ON CONFLICT (id, account_id) DO NOTHING;
"""