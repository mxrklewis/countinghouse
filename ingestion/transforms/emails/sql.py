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
                )::float / GREATEST(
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
                    ), 1
                ) as overlap_ratio
        ) wa
        WHERE wa.matching_words > 0
        AND wa.total_meaningful_words > 0
        AND wa.overlap_ratio >= 0.5
    ),

    -- Step 3: INTELLIGENT Contact Matching (FIXED ALL CROSS-ACCOUNT ISSUES)
    contact_matches AS (
        
        -- PATHWAY 0: CONTACT-FIRST MATCHING (Revolutionary Approach from Deal System)
        -- FIND ANY CONTACT, THEN GET THEIR ACCOUNT
        SELECT 
            ep.email_id, ep.original_sender, ep.email_address, ep.email_created,
            a.id as account_id, a.account_name, a.domain as account_domain, a.created_date as account_created,
            'contact_derived_account' as match_strategy,
            85 as confidence_score,
            c.id as contact_id, c.first_name, c.last_name, c.email as contact_email, c.account_id as contact_account_id,
            c.created_date as contact_created,
            'direct_contact_discovery' as contact_strategy,
            CASE 
                -- GOLDEN MATCH: Exact email match
                WHEN ep.email_address = c.email THEN 200
                -- INTELLIGENT NAME MATCHING with word boundaries
                WHEN ep.original_sender ~* ('\b' || c.first_name || '\s+' || c.last_name || '\b') THEN 150
                WHEN ep.original_sender ~* ('\b' || c.last_name || '[\s,]+' || c.first_name || '\b') THEN 145
                -- Strong name match with boundary protection
                WHEN LOWER(ep.original_sender) LIKE '%' || LOWER(c.first_name) || '%' 
                    AND LOWER(ep.original_sender) LIKE '%' || LOWER(c.last_name) || '%' 
                    AND LENGTH(c.first_name) > 3 AND LENGTH(c.last_name) > 3
                    AND ep.original_sender ~* ('\\b' || c.first_name || '\\b.*\\b' || c.last_name || '\\b|\\b' || c.last_name || '\\b.*\\b' || c.first_name || '\\b') THEN 130
                -- Single name with strict boundary checking
                WHEN LOWER(ep.original_sender) LIKE '%' || LOWER(c.first_name) || '%' 
                    AND LENGTH(c.first_name) >= 4
                    AND ep.original_sender ~* ('\\b' || c.first_name || '\\b')
                    AND NOT ep.original_sender ~* (c.first_name || '[a-zA-Z]') THEN 100
                WHEN LOWER(ep.original_sender) LIKE '%' || LOWER(c.last_name) || '%' 
                    AND LENGTH(c.last_name) >= 4
                    AND ep.original_sender ~* ('\\b' || c.last_name || '\\b')
                    AND NOT ep.original_sender ~* (c.last_name || '[a-zA-Z]') THEN 105
                ELSE 0
            END as contact_confidence,
            'validated_relationship' as relationship_status
        FROM email_prep ep
        JOIN contacts c ON (
            -- STRICT MATCHING: Either exact email OR clear name match
            ep.email_address = c.email
            OR ep.original_sender ~* ('\b' || c.first_name || '\s+' || c.last_name || '\b')
            OR ep.original_sender ~* ('\b' || c.last_name || '[\s,]+' || c.first_name || '\b')
        )
        JOIN accounts a ON a.id = c.account_id
        WHERE c.first_name IS NOT NULL 
        AND c.last_name IS NOT NULL
        AND LENGTH(c.first_name) >= 2 
        AND LENGTH(c.last_name) >= 2
        
        UNION ALL
        
        -- PATHWAY 1: ACCOUNT-CONSTRAINED CONTACT NAME IN SENDER (FIXED: Must be from same account)
        SELECT 
            am.email_id, am.original_sender, am.email_address, am.email_created,
            am.account_id, am.account_name, am.account_domain, am.account_created,
            am.match_strategy, am.confidence_score,
            c.id as contact_id, c.first_name, c.last_name, c.email, c.account_id as contact_account_id,
            c.created_date as contact_created,
            'direct_name_in_sender' as contact_strategy,
            CASE 
                -- GOLDEN MATCH: Exact email within account
                WHEN am.email_address = c.email THEN 200
                -- Perfect name order matches (must be from same account)
                WHEN am.original_sender ~* ('\b' || c.first_name || '\s+' || c.last_name || '\b') THEN 150
                WHEN am.original_sender ~* ('\b' || c.last_name || '[\s,]+' || c.first_name || '\b') THEN 145
                -- Strong full name with boundaries (must be from same account)
                WHEN LOWER(am.original_sender) LIKE '%' || LOWER(c.first_name) || '%' 
                    AND LOWER(am.original_sender) LIKE '%' || LOWER(c.last_name) || '%' 
                    AND LENGTH(c.first_name) > 3 AND LENGTH(c.last_name) > 3
                    AND am.original_sender ~* ('\\b' || c.first_name || '\\b.*\\b' || c.last_name || '\\b|\\b' || c.last_name || '\\b.*\\b' || c.first_name || '\\b') THEN 130
                -- Protected single name matches (must be from same account)
                WHEN LOWER(am.original_sender) LIKE '%' || LOWER(c.first_name) || '%' 
                    AND LENGTH(c.first_name) >= 4
                    AND am.original_sender ~* ('\\b' || c.first_name || '\\b')
                    AND NOT am.original_sender ~* (c.first_name || '[a-zA-Z]') THEN 100
                WHEN LOWER(am.original_sender) LIKE '%' || LOWER(c.last_name) || '%' 
                    AND LENGTH(c.last_name) >= 4
                    AND am.original_sender ~* ('\\b' || c.last_name || '\\b')
                    AND NOT am.original_sender ~* (c.last_name || '[a-zA-Z]') THEN 105
                ELSE 0
            END as contact_confidence,
            'validated_relationship' as relationship_status  -- Now always validated since contact must be from same account
        FROM account_matches am
        JOIN contacts c ON (
            -- Contact must belong to the matched account AND match name criteria
            c.account_id = am.account_id
            AND (
                am.email_address = c.email
                OR am.original_sender ~* ('\b' || c.first_name || '\s+' || c.last_name || '\b')
                OR am.original_sender ~* ('\b' || c.last_name || '[\s,]+' || c.first_name || '\b')
                OR (
                    (LOWER(am.original_sender) LIKE '%' || LOWER(c.first_name) || '%' 
                    OR LOWER(am.original_sender) LIKE '%' || LOWER(c.last_name) || '%')
                    AND LENGTH(c.first_name) >= 4
                    AND am.original_sender ~* ('\\b' || c.first_name || '\\b')
                    AND NOT am.original_sender ~* (c.first_name || '[a-zA-Z]')
                )
                OR (
                    (LOWER(am.original_sender) LIKE '%' || LOWER(c.first_name) || '%' 
                    OR LOWER(am.original_sender) LIKE '%' || LOWER(c.last_name) || '%')
                    AND LENGTH(c.last_name) >= 4
                    AND am.original_sender ~* ('\\b' || c.last_name || '\\b')
                    AND NOT am.original_sender ~* (c.last_name || '[a-zA-Z]')
                )
            )
        )
        WHERE c.first_name IS NOT NULL 
        AND c.last_name IS NOT NULL
        AND LENGTH(c.first_name) >= 2 
        AND LENGTH(c.last_name) >= 2
        
        UNION ALL
        
        -- PATHWAY 2: ACCOUNT-CONSTRAINED EMAIL EXACT MATCH (Golden Standard)
        SELECT 
            am.email_id, am.original_sender, am.email_address, am.email_created,
            am.account_id, am.account_name, am.account_domain, am.account_created,
            am.match_strategy, am.confidence_score,
            c.id as contact_id, c.first_name, c.last_name, c.email, c.account_id,
            c.created_date as contact_created,
            'account_constrained_email_exact' as contact_strategy,
            200 as contact_confidence, -- Golden match
            'validated_relationship' as relationship_status
        FROM account_matches am
        JOIN contacts c ON c.account_id = am.account_id
            AND c.email = am.email_address
        WHERE c.email IS NOT NULL
        
        UNION ALL
        
        -- PATHWAY 3: SUBJECT LINE CONTACT DISCOVERY (FIXED: Must be from same account)
        SELECT 
            am.email_id, am.original_sender, am.email_address, am.email_created,
            am.account_id, am.account_name, am.account_domain, am.account_created,
            am.match_strategy, am.confidence_score,
            c.id as contact_id, c.first_name, c.last_name, c.email, c.account_id,
            c.created_date as contact_created,
            'subject_name_discovery' as contact_strategy,
            CASE 
                WHEN ep.normalized_subject LIKE '%' || LOWER(c.first_name || ' ' || c.last_name) || '%' THEN 90
                WHEN ep.normalized_subject LIKE '%' || LOWER(c.first_name) || '%' 
                    AND ep.normalized_subject LIKE '%' || LOWER(c.last_name) || '%' THEN 80
                ELSE 70
            END as contact_confidence,
            'validated_relationship' as relationship_status  -- Fixed: Now always validated since contact must belong to account
        FROM account_matches am
        JOIN email_prep ep ON ep.email_id = am.email_id
        JOIN contacts c ON (
            (ep.normalized_subject LIKE '%' || LOWER(c.first_name) || '%'
            OR ep.normalized_subject LIKE '%' || LOWER(c.last_name) || '%')
            AND c.account_id = am.account_id  -- CRITICAL FIX: Contact must belong to the matched account
        )
        WHERE c.first_name IS NOT NULL 
        AND c.last_name IS NOT NULL
        AND LENGTH(c.first_name) >= 3 
        AND LENGTH(c.last_name) >= 3
    ),

    -- Step 4: DEDUPLICATE CONTACT MATCHES (Remove duplicates, keep best)
    deduplicated_contact_matches AS (
        SELECT DISTINCT ON (email_id, account_id, contact_id)
            cm.*
        FROM contact_matches cm
        ORDER BY 
            email_id, 
            account_id, 
            contact_id,
            -- Keep the best match for each contact
            contact_confidence DESC,
            CASE contact_strategy
                WHEN 'account_constrained_email_exact' THEN 1
                WHEN 'direct_contact_discovery' THEN 2
                WHEN 'direct_name_in_sender' THEN 3
                WHEN 'subject_name_discovery' THEN 4
                ELSE 5
            END
    ),

    -- Step 5: PHENOMENAL INTELLIGENCE SCORING (Success DNA Applied)
    final_scored_matches AS (
        SELECT 
            cm.email_id, cm.original_sender, cm.email_address, cm.account_id, cm.account_name,
            cm.contact_id, 
            COALESCE(cm.first_name || ' ' || cm.last_name, 'No Contact') as contact_name,
            
            -- Core confidence scores
            cm.confidence_score as account_score,
            -- Enhanced scoring for golden matches
            CASE 
                WHEN cm.contact_strategy IN ('direct_contact_discovery', 'account_constrained_email_exact') 
                    AND cm.contact_confidence >= 200 THEN cm.contact_confidence
                WHEN cm.contact_strategy = 'direct_name_in_sender' THEN cm.contact_confidence + 20
                ELSE COALESCE(cm.contact_confidence, 0)
            END as contact_score,
            
            -- TEMPORAL INTELLIGENCE (Success DNA)
            CASE 
                WHEN ABS(EXTRACT(epoch FROM cm.email_created::TIMESTAMPTZ - cm.account_created::TIMESTAMPTZ)) < 3600 THEN 25
                WHEN ABS(EXTRACT(epoch FROM cm.email_created::TIMESTAMPTZ - cm.account_created::TIMESTAMPTZ)) < 86400 THEN 20
                WHEN ABS(EXTRACT(epoch FROM cm.email_created::TIMESTAMPTZ - cm.account_created::TIMESTAMPTZ)) < 604800 THEN 15
                WHEN ABS(EXTRACT(epoch FROM cm.email_created::TIMESTAMPTZ - cm.account_created::TIMESTAMPTZ)) < 2592000 THEN 8
                ELSE 0
            END as temporal_bonus,
            
            -- Contact-Email Temporal Bonus
            CASE 
                WHEN cm.contact_created IS NOT NULL THEN
                    CASE 
                        WHEN ABS(EXTRACT(epoch FROM cm.email_created::TIMESTAMPTZ - cm.contact_created::TIMESTAMPTZ)) < 3600 THEN 15
                        WHEN ABS(EXTRACT(epoch FROM cm.email_created::TIMESTAMPTZ - cm.contact_created::TIMESTAMPTZ)) < 86400 THEN 12
                        WHEN ABS(EXTRACT(epoch FROM cm.email_created::TIMESTAMPTZ - cm.contact_created::TIMESTAMPTZ)) < 604800 THEN 8
                        ELSE 0
                    END
                ELSE 0
            END as contact_temporal_bonus,
            
            -- RELATIONSHIP STATUS INTELLIGENCE (Success DNA) - SIMPLIFIED: All are validated now
            30 as relationship_bonus,  -- All matches are validated relationships
            
            -- STRATEGY COMBINATION INTELLIGENCE (Success DNA)
            CASE 
                WHEN cm.match_strategy = 'exact_domain_match' AND cm.contact_strategy = 'account_constrained_email_exact' THEN 40
                WHEN cm.match_strategy = 'contact_derived_account' AND cm.contact_strategy = 'direct_contact_discovery' THEN 35
                WHEN cm.contact_strategy = 'direct_name_in_sender' AND cm.confidence_score > 80 THEN 30
                WHEN cm.match_strategy = 'exact_domain_match' AND cm.contact_strategy = 'direct_name_in_sender' THEN 25
                WHEN cm.match_strategy = 'account_name_in_sender' AND cm.contact_strategy = 'direct_name_in_sender' THEN 20
                WHEN cm.match_strategy IN ('exact_domain_match', 'account_name_in_sender') THEN 15
                ELSE 8
            END as strategy_combination_bonus,
            
            -- DISTINCTIVENESS BONUS (Success DNA)
            CASE 
                WHEN LENGTH(cm.account_name) > 20 THEN 8
                WHEN LENGTH(cm.account_name) > 15 THEN 6  
                WHEN LENGTH(cm.account_name) > 10 THEN 4
                ELSE 0
            END as distinctiveness_bonus,
            
            -- QUALITY PENALTY for suspicious matches (Success DNA)
            CASE 
                WHEN cm.match_strategy = 'intelligent_word_overlap' AND cm.contact_confidence < 70 THEN -10
                -- Email-specific penalties
                WHEN cm.email_address LIKE '%noreply%' OR cm.email_address LIKE '%no-reply%' THEN -15
                WHEN cm.email_address LIKE '%donotreply%' OR cm.email_address LIKE '%automated%' THEN -15
                ELSE 0
            END as quality_penalty,
            
            cm.match_strategy, 
            COALESCE(cm.contact_strategy, 'no_contact') as contact_strategy,
            cm.relationship_status
            
        FROM deduplicated_contact_matches cm
        
        UNION ALL
        
        -- Include account-only matches (ONLY when no valid contact match exists)
        SELECT DISTINCT ON (am.email_id, am.account_id)
            am.email_id, am.original_sender, am.email_address, am.account_id, am.account_name, 
            NULL::uuid as contact_id, 'No Contact Found' as contact_name,
            am.confidence_score as account_score, 0 as contact_score,
            
            CASE 
                WHEN ABS(EXTRACT(epoch FROM am.email_created::TIMESTAMPTZ - am.account_created::TIMESTAMPTZ)) < 3600 THEN 25
                WHEN ABS(EXTRACT(epoch FROM am.email_created::TIMESTAMPTZ - am.account_created::TIMESTAMPTZ)) < 86400 THEN 20
                WHEN ABS(EXTRACT(epoch FROM am.email_created::TIMESTAMPTZ - am.account_created::TIMESTAMPTZ)) < 604800 THEN 15  
                WHEN ABS(EXTRACT(epoch FROM am.email_created::TIMESTAMPTZ - am.account_created::TIMESTAMPTZ)) < 2592000 THEN 8
                ELSE 0
            END as temporal_bonus,
            
            0 as contact_temporal_bonus,
            0 as relationship_bonus,  -- No relationship bonus for account-only matches
            
            CASE 
                WHEN am.match_strategy = 'exact_domain_match' THEN 20
                WHEN am.match_strategy = 'account_name_in_sender' THEN 15
                WHEN am.match_strategy = 'intelligent_word_overlap' THEN 12
                ELSE 8
            END as strategy_combination_bonus,
            
            CASE 
                WHEN LENGTH(am.account_name) > 20 THEN 8
                WHEN LENGTH(am.account_name) > 15 THEN 6
                WHEN LENGTH(am.account_name) > 10 THEN 4
                ELSE 0
            END as distinctiveness_bonus,
            
            CASE 
                WHEN am.email_address LIKE '%noreply%' OR am.email_address LIKE '%no-reply%' THEN -15
                WHEN am.email_address LIKE '%donotreply%' OR am.email_address LIKE '%automated%' THEN -15
                ELSE 0
            END as quality_penalty,
            
            am.match_strategy, 'no_contact' as contact_strategy, 'no_contact' as relationship_status
        FROM account_matches am
        WHERE NOT EXISTS (
            SELECT 1 FROM deduplicated_contact_matches 
            WHERE email_id = am.email_id AND account_id = am.account_id
        )
        -- Only include account-only matches if confidence is high
        AND am.confidence_score >= 80
    ),

    -- Step 6: INTELLIGENT SINGLE-MATCH SELECTION (Success DNA)
    best_matches AS (
        SELECT *,
            (account_score + contact_score + temporal_bonus + contact_temporal_bonus + 
            relationship_bonus + strategy_combination_bonus + distinctiveness_bonus + quality_penalty) as total_score,
            
            -- SMART RANKING: One best match per email
            ROW_NUMBER() OVER (
                PARTITION BY email_id 
                ORDER BY 
                    -- Primary: Total score
                    (account_score + contact_score + temporal_bonus + contact_temporal_bonus + 
                    relationship_bonus + strategy_combination_bonus + distinctiveness_bonus + quality_penalty) DESC,
                    -- Secondary: Prefer contacts over account-only
                    CASE WHEN contact_id IS NOT NULL THEN 1 ELSE 2 END,
                    -- Tertiary: Prefer golden contact matches
                    CASE contact_strategy
                        WHEN 'account_constrained_email_exact' THEN 1
                        WHEN 'direct_contact_discovery' THEN 2
                        WHEN 'direct_name_in_sender' THEN 3
                        WHEN 'subject_name_discovery' THEN 4
                        ELSE 5
                    END,
                    -- Final: Prefer exact domain matches
                    CASE match_strategy 
                        WHEN 'exact_domain_match' THEN 1
                        WHEN 'contact_derived_account' THEN 2
                        WHEN 'account_name_in_sender' THEN 3
                        WHEN 'intelligent_word_overlap' THEN 4
                        ELSE 5
                    END,
                    account_score DESC, contact_score DESC
            ) as email_rank
        FROM final_scored_matches
    )

    -- Insert ONLY THE BEST MATCH PER EMAIL (Success DNA Applied)
    INSERT INTO email_links_weighted (
        email_id, company_id, contact_id, sender_original, email_original, company_name_linked, contact_name_linked, 
        total_confidence_score, score_details
    )
    SELECT 
        email_id, account_id, contact_id, original_sender, email_address, account_name, contact_name, 
        total_score,
        jsonb_build_object(
            'account_score', account_score,
            'contact_score', contact_score, 
            'temporal_bonus', temporal_bonus,
            'contact_temporal_bonus', contact_temporal_bonus,
            'relationship_bonus', relationship_bonus,
            'strategy_combination_bonus', strategy_combination_bonus,
            'distinctiveness_bonus', distinctiveness_bonus,
            'quality_penalty', quality_penalty,
            'account_strategy', match_strategy,
            'contact_strategy', contact_strategy,
            'relationship_status', relationship_status,
            'email_rank', email_rank,
            'link_method', match_strategy || '+' || contact_strategy || '+' || relationship_status
        )::text
    FROM best_matches 
    WHERE email_rank = 1  -- ONLY the best match per email
    AND total_score >= 70;  -- Higher threshold for email precision

"""