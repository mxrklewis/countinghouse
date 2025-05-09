CREATE_RAW_EMAILS = """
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


INSERT_RAW_EMAILS = """

"""