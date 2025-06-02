from TABLES import MATCHES


CREATE_CONTACTS = """
    CREATE TABLE IF NOT EXISTS contacts (
        id UUID PRIMARY KEY,
        account_id UUID,
        first_name TEXT,
        last_name TEXT,
        email TEXT,
        phone TEXT,
        title TEXT,
        location TEXT,
        created_date TIMESTAMPTZ NOT NULL,
        updated_date TIMESTAMPTZ NOT NULL,
        data_source TEXT,

        CONSTRAINT fk_account FOREIGN KEY (account_id) REFERENCES accounts(id),
        CONSTRAINT unique_contact UNIQUE(id)
    );
"""


INSERT_CONTACTS = f"""
    INSERT INTO contacts (
        id, account_id, first_name, last_name, email, phone, title, location, created_date, 
        updated_date, data_source
    )

    SELECT 
        c.id,                        
        m.company_id,
        c.first_name,
        c.last_name,
        c.email,
        c.phone,
        c.title,                         
        CONCAT_WS(', ', c.city, c.country) as location,  
        c.date_created,
        c.last_updated,
        c.data_source  

    FROM raw_contacts c
    LEFT JOIN {MATCHES} m ON c.id = m.contact_id

    ON CONFLICT (id) DO NOTHING;
"""