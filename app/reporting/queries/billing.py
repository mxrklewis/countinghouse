"""
Billing queries: renewals and receivables aging.

- Unlike the other modules these read live subscription and invoice data, not snapshot tables.
"""

from uuid import UUID

from sqlalchemy import Connection

from app.db.helpers import fetch_all


RENEWALS_SQL = """
    WITH sub_amount AS (
        SELECT s.stripe_id, s.current_period_end,
               sum(i.monthly_usd * CASE i.billing_interval
                     WHEN 'year' THEN 12 * i.interval_count
                     WHEN 'month' THEN i.interval_count
                     WHEN 'week' THEN i.interval_count * 12.0 / 52
                     WHEN 'day' THEN i.interval_count * 12.0 / 365.25
                     ELSE i.interval_count END) AS amount_usd
        FROM subscriptions s
        JOIN subscription_items i
          ON i.tenant_id = s.tenant_id AND i.subscription_stripe_id = s.stripe_id
        WHERE s.tenant_id = :tenant_id AND s.status IN ('active', 'past_due')
          AND s.current_period_end >= now() AND s.current_period_end < now() + make_interval(days => :days)
          AND NOT s.cancel_at_period_end
        GROUP BY s.stripe_id, s.current_period_end
    )
    SELECT date_trunc('week', current_period_end)::date AS week,
           count(*) AS renewals,
           sum(amount_usd) AS amount_usd
    FROM sub_amount
    GROUP BY 1
    ORDER BY 1
"""


def renewals(
    conn: Connection, 
    tenant_id: UUID, 
    days: int = 60

) -> list[dict]:
    
    """
    What renews when: active and past-due subscriptions by week, with the amount that will be billed.

    Subscriptions set to cancel at period end are left out. Amounts are monthly
    prices scaled to the billing interval.
    """
    return fetch_all(
        conn, 
        RENEWALS_SQL, 
        {'tenant_id': tenant_id, 'days': days}
    )






RECEIVABLES_AGING_SQL = """
    SELECT bucket, count(*) AS invoices, sum(amount_remaining_usd) AS amount_usd FROM (
        SELECT amount_remaining_usd,
               CASE WHEN due_date IS NULL AND attempt_count = 0 THEN 'not_due'
                    WHEN coalesce(due_date, finalized_at, created_at) >= now() THEN 'not_due'
                    WHEN now() - coalesce(due_date, finalized_at, created_at) <= interval '30 days' THEN '1_30_days'
                    WHEN now() - coalesce(due_date, finalized_at, created_at) <= interval '60 days' THEN '31_60_days'
                    ELSE '60_plus_days' END AS bucket
        FROM invoices
        WHERE tenant_id = :tenant_id AND status = 'open' AND amount_remaining_usd > 0
    ) x
    GROUP BY bucket
    ORDER BY bucket
"""


def receivables_aging(
    conn: Connection, 
    tenant_id: UUID

) -> list[dict]:
    
    """
    Open invoices grouped by how overdue they are (cash you are still waiting for).

    Buckets: not_due, 1_30_days, 31_60_days, 60_plus_days. Age is counted from the
    due date, or the finalised date, or the creation date, whichever exists first.
    """
    return fetch_all(
        conn, 
        RECEIVABLES_AGING_SQL, 
        {'tenant_id': tenant_id}
    )
