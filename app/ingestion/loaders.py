"""
StripeInsights: Transform and Load (upsert) a batch of stripe objects to DB

- every upsert is idempotent (ON CONFLICT DO UPDATE) so statuses keep up with stripe
- customers keep their internal uuid on update
"""

from sqlalchemy import Connection, text

from app.db.bulk import upsert_rows
from app.ingestion import transforms as Transform



def load_customers(
    conn: Connection, 
    objs: list[dict], 
    ctx: Transform.TransformContext

) -> int:
    
    # transform
    rows = [
        Transform.customer_row(o, ctx) 
        for o in objs if not o.get('deleted')
    ]
    
    # load
    return upsert_rows(
        conn, 
        'customers', 
        rows, 
        ['tenant_id', 'stripe_id']
    )



def load_charges(
    conn: Connection, 
    objs: list[dict], 
    ctx: Transform.TransformContext

) -> int:
    
    rows = [
        Transform.charge_row(o, ctx) 
        for o in objs
    ]
    
    return upsert_rows(
        conn, 
        'charges', 
        rows, 
        ['tenant_id', 'stripe_id']
    )



def load_invoices(
    conn: Connection, 
    objs: list[dict], 
    ctx: Transform.TransformContext

) -> int:
    
    rows = [
        Transform.invoice_row(o, ctx) 
        for o in objs
    ]
    
    return upsert_rows(
        conn, 
        'invoices', 
        rows, 
        ['tenant_id', 'stripe_id']
    )



def load_subscriptions(
    conn: Connection, 
    objs: list[dict], 
    ctx: Transform.TransformContext

) -> int:
    
    sub_rows, item_rows = [], []
    
    for o in objs:
        s, items = Transform.subscription_rows(o, ctx)
        sub_rows.append(s)
        item_rows.extend(items)
    
    
    n = upsert_rows(
        conn, 
        'subscriptions', 
        sub_rows, 
        ['tenant_id', 'stripe_id']
    )
    
    upsert_rows(
        conn, 
        'subscription_items', 
        item_rows, 
        ['tenant_id', 'stripe_id']
    )
    
    
    # items removed from a subscription must disappear (otherwise mrr is overstated)
    keep_by_sub = {}
    
    for r in item_rows:
        keep_by_sub.setdefault(r['subscription_stripe_id'], []).append(r['stripe_id'])
    
    
    for s in sub_rows:
        keep = keep_by_sub.get(s['stripe_id'], [])
        
        conn.execute(
            text(
                """
                    DELETE 
                    FROM subscription_items
                    WHERE 
                        tenant_id = :t 
                            AND 
                        subscription_stripe_id = :s 
                            AND 
                        NOT (stripe_id = ANY(:keep))
                """
            ),
            
            {'t': ctx.tenant_id, 
             's': s['stripe_id'], 
             'keep': keep},
        )
    
    
    return n




# each loader is a function

LOADERS = {
    'customers': load_customers,
    'subscriptions': load_subscriptions,
    'invoices': load_invoices,
    'charges': load_charges,
}



def load_batch(
    conn: Connection, 
    resource: str, 
    objs: list[dict], 
    ctx: Transform.TransformContext

) -> int:
    
    if not objs:
        return 0
    
    return LOADERS[resource](conn, objs, ctx)
