INSERT INTO revenue_transactions (id, account_id, purchaser_name)

SELECT
    t.id,

    CASE
        WHEN tm.target_type = 'company' THEN tm.target_id
        WHEN tm.target_type = 'contact' THEN c.account_id
        WHEN tm.target_type = 'deal' THEN o.account_id
    END,
 
    t.name


FROM raw_transactions t

INNER JOIN {TRANSACTION_MATCHES} tm 
    ON t.id = tm.transaction_id

LEFT JOIN contacts c
    ON tm.target_type = 'contact'
    AND c.id = tm.target_id

LEFT JOIN opportunities o
    ON tm.target_type = 'deal'
    AND o.id = tm.target_id


ON CONFLICT (id) DO NOTHING;