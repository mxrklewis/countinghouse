# ----------------------------------------------------------------------------
#  CREATE NORMALIZED VIEWS
# ----------------------------------------------------------------------------

NORMALIZED_TRANSACTIONS = """
CREATE OR REPLACE VIEW normalized_transactions AS
SELECT 
    id,
    purchaser_name AS name,
    purchaser_email AS email,
    purchaser_phone AS phone,
    approximate_location AS location,
    transaction_date AS created_at,
    last_updated AS updated_at,
    data_source,
    
    -- normalized fields
    REGEXP_REPLACE(LOWER(COALESCE(purchaser_name, '')), '[^a-z0-9]', '', 'g') as name_normalized,
    LOWER(SPLIT_PART(purchaser_email, '@', 2)) as email_domain,
    REGEXP_REPLACE(COALESCE(purchaser_phone, ''), '[^0-9]', '', 'g') as phone_normalized,
    LOWER(TRIM(approximate_location)) as location_normalized
    
FROM raw_transactions;
"""


NORMALIZED_CUSTOMERS = """

"""


