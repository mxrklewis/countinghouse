-- ----------------------------------------------------------------------------
--  CREATE NORMALIZED VIEWS - Update in setup.py too
-- ----------------------------------------------------------------------------

-- normalized contacts view with all computed fields
CREATE OR REPLACE VIEW normalized_contacts AS
SELECT 
    id,
    first_name,
    last_name,
    company,
    phone,
    email,
    title,
    city,
    country,
    last_updated,
    date_created,
    data_source,
    
    -- normalized fields (computed)
    REGEXP_REPLACE(LOWER(COALESCE(company, '')), '[^a-z0-9]', '', 'g') as company_normalized,
    LOWER(SPLIT_PART(email, '@', 2)) as email_domain,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized,
    LOWER(TRIM(CONCAT_WS(' ', city, country))) as location_normalized,
    LOWER(TRIM(CONCAT_WS(' ', first_name, last_name))) as name_normalized,
    
    -- batch_id: group by data_source
    data_source as batch_id
    
FROM raw_contacts
WHERE email IS NOT NULL;


-- normalized companies view with all computed fields
CREATE OR REPLACE VIEW normalized_companies AS
SELECT 
    id,
    name,
    domain,
    phone,
    city,
    country,
    last_updated,
    date_created,
    data_source,
    
    -- normalized fields (computed)
    REGEXP_REPLACE(LOWER(COALESCE(name, '')), '[^a-z0-9]', '', 'g') as name_normalized,
    LOWER(COALESCE(domain, '')) as domain_normalized,
    REGEXP_REPLACE(COALESCE(phone, ''), '[^0-9]', '', 'g') as phone_normalized,
    LOWER(TRIM(CONCAT_WS(' ', city, country))) as location_normalized
    
FROM raw_companies
WHERE name IS NOT NULL OR domain IS NOT NULL;