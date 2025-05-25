-- ----------------------------------------------------------------------------
--  CREATE NORMALIZED VIEWS - Update in setup.py too
-- ----------------------------------------------------------------------------

--  SOURCES
-- --------------------------------

-- normalized transactions view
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


-- normalized customers view (identical structure)
CREATE OR REPLACE VIEW normalized_customers AS
SELECT 
    id,
    name,
    email,
    phone,
    location,
    created_at,
    updated_at,
    data_source,
    
    -- normalized fields
    REGEXP_REPLACE(LOWER(COALESCE(name, '')), '[^a-z0-9]', '', 'g') as name_normalized,
    LOWER(SPLIT_PART(email, '@', 2)) as email_domain,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized,
    LOWER(TRIM(location)) as location_normalized
    
FROM raw_customers;




--  TARGETS
-- --------------------------------

-- normalized companies view
CREATE OR REPLACE VIEW finalized_companies AS
SELECT 
    id,
    account_name AS name,
    phone,
    domain,
    location,
    created_date AS created_at,
    updated_date AS updated_at,
    data_source,
    
    -- normalized fields
    REGEXP_REPLACE(LOWER(COALESCE(account_name, '')), '[^a-z0-9]', '', 'g') as name_normalized,
    LOWER(COALESCE(domain, '')) as domain_normalized,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized,
    LOWER(TRIM(location)) as location_normalized
    
FROM accounts
WHERE account_name IS NOT NULL OR domain IS NOT NULL;


-- normalized contacts view
CREATE OR REPLACE VIEW finalized_contacts AS
SELECT 
    id,
    CONCAT(first_name, ' ', last_name) AS name,
    phone,
    email,
    account_id AS company_id,
    created_date AS created_at,
    updated_date AS updated_at,
    data_source,
    
    -- normalized fields
    REGEXP_REPLACE(LOWER(
        COALESCE(CONCAT(first_name, ' ', last_name), '')),
        '[^a-z0-9]',
        '',
        'g'
    ) AS name_normalized,

    LOWER(COALESCE(email, '')) as email_normalized,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized
    
FROM contacts
WHERE CONCAT(first_name, ' ', last_name) IS NOT NULL OR email IS NOT NULL;


-- normalized deals view
CREATE OR REPLACE VIEW finalized_deals AS
SELECT 
    id,
    opportunity_name AS name,
    account_id AS company_id,
    NULL AS contact_id,
    created_date AS created_at,
    updated_date AS updated_at,
    data_source,
    
    -- normalized fields
    REGEXP_REPLACE(LOWER(COALESCE(opportunity_name, '')), '[^a-z0-9]', '', 'g') as name_normalized
    
FROM opportunities
WHERE opportunity_name IS NOT NULL;