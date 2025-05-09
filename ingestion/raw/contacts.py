CREATE_RAW_CONTACTS = """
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



INSERT_RAW_CONTACTS = """

"""