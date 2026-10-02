"""
StripeInsights: Build / refresh accounts from customers

- Manual assignments (account_locked) are never touched
- Idempotent: safe to run after every ingestion
"""

from uuid import UUID

from sqlalchemy import Connection, text

from app.accounts.grouping import derive_grouping_key
from app.core.config import get_config
from app.core.logging import get_logger
from app.db.bulk import upsert_rows
from app.db.helpers import fetch_all
from app.db.session import tenant_tx


log = get_logger('accounts')



def build_accounts(tenant_id: UUID) -> dict:
   
    config = get_config()['accounts']
    mode = config.get('mode', 'domain')
    
    free = { d.lower() for d in config.get('free_email_domains', []) }
    
    
    if mode == 'none':
        return {'mode': mode, 'accounts': 0, 'customers_linked': 0}
    
    
    with tenant_tx(tenant_id) as conn:   
        customers = fetch_all(
            conn,
            """
                SELECT 
                    stripe_id, email_domain, metadata 
                FROM customers 
                WHERE 
                    tenant_id = :t 
                    AND 
                    NOT account_locked
            """,
            
            {'t': tenant_id},
        )
        
        
        groups = {}   # grouping_key -> name
        assignment = {}   # customer stripe id -> grouping_key
        
        for c in customers:
            derived = derive_grouping_key(
                c['email_domain'],
                c['metadata'], 
                mode, 
                config.get('metadata_key', 'account_id'), 
                free
            )
            
            if derived:
                key, name = derived
                groups[key] = name
                assignment[c['stripe_id']] = key
        
        
        # accounts: keep manual renames, only insert missing auto accounts
        rows = [{'tenant_id': tenant_id, 
                'name': name, 
                'domain': name if key.startswith('domain:') else None,
                'grouping_key': key, 
                'source': 'auto'
            }
            
            for key, name in groups.items()
        ]
        
        upsert_rows(
            conn, 
            'accounts', 
            rows, 
            ['tenant_id', 'grouping_key'], 
            update_cols=[]
        )
        
        
        ids = {
            r['grouping_key']: r['id'] 
            
            for r in fetch_all(
                conn, 
                """
                    SELECT 
                        id, grouping_key 
                    FROM accounts 
                    WHERE 
                        tenant_id = :t
                        AND 
                        grouping_key IS NOT NULL
                """,
                
                {'t': tenant_id})
        }
        
        _assign(conn, tenant_id, assignment, ids)
        
        # customers that no longer map anywhere lose their auto account
        conn.execute(
            text("""
                UPDATE customers 
                SET account_id = NULL 
                WHERE 
                    tenant_id = :t 
                        AND 
                    NOT account_locked 
                        AND 
                    stripe_id <> ALL(:ids)
            """),
            
            {'t': tenant_id, 'ids': list(assignment.keys()) or ['__none__']}
        )
        
        # drop empty auto accounts
        conn.execute(
            text("""
                DELETE FROM accounts a 
                WHERE 
                    a.tenant_id = :t 
                        AND 
                    a.source = 'auto'
                        AND 
                    NOT EXISTS (
                        SELECT 1 FROM customers c 
                        WHERE c.account_id = a.id
                    )
            """),
            
            {'t': tenant_id}
        )
    
    summary = {'mode': mode, 
               'accounts': len(groups), 
               'customers_linked': len(assignment)}
    
    
    log.info('accounts_built', **summary)
    
    return summary




def _assign(
    conn: Connection, 
    tenant_id: UUID, 
    assignment: dict[str, str], 
    ids: dict

):
    
    by_account = {}
    
    for stripe_id, key in assignment.items():
        by_account.setdefault(ids[key], []).append(stripe_id)
    
    for account_id, stripe_ids in by_account.items():
        conn.execute(
            text(
            """
                UPDATE customers 
                SET account_id = :a 
                WHERE 
                    tenant_id = :t 
                        AND 
                    stripe_id = ANY(:ids) 
                        AND 
                    NOT account_locked
            """),
            
            # params
            {'a': account_id, 't': tenant_id, 'ids': stripe_ids}
        )
