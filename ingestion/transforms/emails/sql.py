EMAIL_LINKS_TABLE = """
    CREATE TABLE email_links_weighted (
        email_id UUID PRIMARY KEY,
        company_id UUID,
        contact_id UUID,
        sender_original TEXT,
        email_original TEXT,
        company_name_linked TEXT,
        contact_name_linked TEXT,
        total_confidence_score INTEGER,
        score_details JSON
    );

"""


EMAIL_LINKING_ENGINE = """
    WITH 
    -- Step 1: INTELLIGENT Email Preprocessing (Inherited from Deal System)
    email_prep AS (
        SELECT 
            e.id::UUID as email_id,
            e.sender as original_sender,
            e.email as email_address,
            e.domain as email_domain,
            e.subject as original_subject,
            e.date_created as email_created,
            
            -- Normalize sender for intelligent matching
            LOWER(REGEXP_REPLACE(e.sender, '[^\w\s&\.\-]', ' ', 'g')) as normalized_sender,
            
            -- Extract meaningful words from sender (filter generic terms)
            ARRAY(
                SELECT word 
                FROM unnest(
                    STRING_TO_ARRAY(
                        LOWER(REGEXP_REPLACE(e.sender, '[^\w\s]', ' ', 'g')), 
                        ' '
                    )
                ) AS word
                WHERE LENGTH(word) >= 3 
                AND word NOT IN (
                    'solutions', 'services', 'consulting', 'group', 'corp', 'inc', 
                    'ltd', 'llc', 'company', 'business', 'enterprise', 'global',
                    'international', 'worldwide', 'systems', 'technology', 'tech',
                    'management', 'strategy', 'development', 'support', 'team',
                    'sales', 'marketing', 'admin', 'info', 'noreply', 'notification'
                )
            ) as meaningful_sender_words,
            
            -- Clean version for matching
            TRIM(REGEXP_REPLACE(e.sender, '[^\w\s&\.\-]', ' ', 'g')) as clean_sender,
            
            -- Extract subject keywords
            LOWER(REGEXP_REPLACE(e.subject, '[^\w\s]', ' ', 'g')) as normalized_subject
        FROM raw_emails e
        WHERE e.flow = 'incoming'
    ),

    -- Step 2: MULTI-TIER Account Matching (Success DNA Applied)
    account_matches AS (
        
        -- TIER 1: EXACT Domain Match (Highest Confidence)
        SELECT 
            ep.email_id, ep.original_sender, ep.email_address, ep.email_created,
            a.id as account_id, a.account_name, a.domain as account_domain,
            a.created_date as account_created,
            'exact_domain_match' as match_strategy,
            CASE 
                -- Perfect domain match
                WHEN ep.email_domain = a.domain THEN 100
                -- Subdomain match (e.g., sales.company.com → company.com)
                WHEN ep.email_domain LIKE '%.' || a.domain THEN 95
                -- Company domain in email domain
                WHEN a.domain IS NOT NULL AND ep.email_domain LIKE '%' || a.domain || '%' THEN 90
                ELSE 85
            END as confidence_score
        FROM email_prep ep
        JOIN accounts a ON a.domain IS NOT NULL 
            AND (
                ep.email_domain = a.domain
                OR ep.email_domain LIKE '%.' || a.domain
                OR (a.domain IS NOT NULL AND ep.email_domain LIKE '%' || a.domain || '%')
            )
        WHERE LENGTH(a.domain) >= 4
        
        UNION ALL
        
        -- TIER 2: INTELLIGENT Account Name in Sender (High Confidence)
        SELECT 
            ep.email_id, ep.original_sender, ep.email_address, ep.email_created,
            a.id as account_id, a.account_name, a.domain, a.created_date,
            'account_name_in_sender' as match_strategy,
            CASE 
                -- Account name appears in sender with word boundaries
                WHEN ep.normalized_sender LIKE '%' || LOWER(a.account_name) || '%' 
                    AND LENGTH(a.account_name) > 8 THEN 88
                -- High similarity
                WHEN similarity(ep.normalized_sender, LOWER(a.account_name)) > 0.8 THEN 85
                -- Partial match with distinctive name
                WHEN ep.clean_sender ILIKE '%' || a.account_name || '%' 
                    AND LENGTH(a.account_name) > 10 THEN 80
                ELSE 75
            END as confidence_score
        FROM email_prep ep
        JOIN accounts a ON (
            ep.normalized_sender LIKE '%' || LOWER(a.account_name) || '%'
            OR similarity(ep.normalized_sender, LOWER(a.account_name)) > 0.6
            OR ep.clean_sender ILIKE '%' || a.account_name || '%'
        )
        WHERE LENGTH(a.account_name) >= 5
        
        UNION ALL
        
        -- TIER 3: INTELLIGENT Word Overlap (Medium Confidence)
        SELECT 
            ep.email_id, ep.original_sender, ep.email_address, ep.email_created,
            a.id as account_id, a.account_name, a.domain, a.created_date,
            'intelligent_word_overlap' as match_strategy,
            CASE 
                WHEN wa.total_meaningful_words = 0 THEN 0
                WHEN wa.matching_words = wa.total_meaningful_words 
                    AND wa.total_meaningful_words >= 2 THEN 80
                WHEN wa.overlap_ratio >= 0.8 AND wa.total_meaningful_words >= 2 THEN 75
                WHEN wa.overlap_ratio >= 0.6 AND wa.total_meaningful_words >= 2 THEN 70
                ELSE 60
            END as confidence_score
        FROM email_prep ep
        JOIN accounts a ON TRUE
        CROSS JOIN LATERAL (
            SELECT 
                -- Get meaningful words from account name
                ARRAY(
                    SELECT word 
                    FROM unnest(string_to_array(LOWER(a.account_name), ' ')) AS word
                    WHERE LENGTH(word) >= 3 
                    AND word NOT IN (
                        'solutions', 'services', 'consulting', 'group', 'corp', 'inc', 
                        'ltd', 'llc', 'company', 'business', 'enterprise', 'global',
                        'international', 'worldwide', 'systems', 'technology', 'tech'
                    )
                ) as account_words,
                
                array_length(
                    ARRAY(
                        SELECT word 
                        FROM unnest(string_to_array(LOWER(a.account_name), ' ')) AS word
                        WHERE LENGTH(word) >= 3 
                        AND word NOT IN (
                            'solutions', 'services', 'consulting', 'group', 'corp', 'inc', 
                            'ltd', 'llc', 'company', 'business', 'enterprise', 'global',
                            'international', 'worldwide', 'systems', 'technology', 'tech'
                        )
                    ), 1
                ) as total_meaningful_words,
                
                (
                    SELECT COUNT(*)
                    FROM unnest(
                        ARRAY(
                            SELECT word 
                            FROM unnest(string_to_array(LOWER(a.account_name), ' ')) AS word
                            WHERE LENGTH(word) >= 3 
                            AND word NOT IN (
                                'solutions', 'services', 'consulting', 'group', 'corp', 'inc', 
                                'ltd', 'llc', 'company', 'business', 'enterprise', 'global',
                                'international', 'worldwide', 'systems', 'technology', 'tech'
                            )
                        )
                    ) AS account_word
                    WHERE account_word = ANY(ep.meaningful_sender_words)
                ) as matching_words,
                
