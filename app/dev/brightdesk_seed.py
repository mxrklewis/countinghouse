"""
Seed the BrightDesk sample tenant (docs/00-example-tenant-profile.md) into a database.

    from app.dev.brightdesk_seed import seed_brightdesk
    seed_brightdesk()                                   # sample day 2026-11-06
    seed_brightdesk(as_of=date.today())                 # relative to today

What runs, in order (everything after step 3 is the REAL pipeline code, not inserts):

  1. tenant      the row Clerk's `user.created` webhook would have written (clerk columns only if migration 005 exists)
  2. connection  a restricted-key connection, key Fernet-encrypted (a fake key that can never work)
  3. fx_rates    the profile's EUR 1.08 / GBP 1.27 (4 days old) plus a little older history
  4. ingestion   BrightDesk's stripe objects (app/dev/brightdesk.py) -> run_ingestion(full=True)
  5. accounts    build_accounts, then one MANUAL account (a locked override) on top
  6. snapshots   compute_snapshots for the last `snapshot_days` days (+ cohorts)
  7. alerts      generate_alerts for the last `alert_days` days
  8. history     pipeline_runs: ~50 days of daily runs (one failure, one catch-up, one replay, one stale run)
  9. verify      checks every fact of the profile against the database and prints a report

Safe to repeat: the tenant's rows are wiped first (`reset=True`). It never touches other tenants.
"""

from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from uuid import UUID

from sqlalchemy import text

from app.accounts.service import build_accounts
from app.core.crypto import get_crypto
from app.core.dates import date_range
from app.core.logging import get_logger
from app.db.bulk import json_dumps
from app.db.helpers import fetch_all
from app.db.session import admin_tx, tenant_tx
from app.dev import brightdesk as bd
from app.dev.fake_stripe import FakeStripeClient
from app.ingestion.fx import upsert_rate
from app.pipelines import alerting
from app.pipelines.analysis import compute_snapshots
from app.pipelines.ingestion import run_ingestion


log = get_logger('seed-brightdesk')


# every table that carries tenant_id (row level security), children first
TENANT_TABLES = [
    'alerts', 'cohort_retention', 'portfolio_metrics_daily', 'mrr_movements_daily', 'account_health_daily',
    'churn_risk_daily', 'payment_health_daily', 'revenue_health_daily', 'charges', 'invoices', 'subscription_items',
    'subscriptions', 'customers', 'accounts', 'pipeline_runs', 'sync_state', 'stripe_connections',
]

TENANT_AGE_DAYS = 53          # the tenant signed up with StripeInsights about 7 weeks before the sample day



# =============================================================================
# 1-3. tenant, connection, fx
# =============================================================================

def _columns(conn, table: str) -> set[str]:
    return {r[0] for r in conn.execute(text(
        "SELECT column_name FROM information_schema.columns WHERE table_name = :t AND table_schema = current_schema()"),
        {'t': table})}


def reset_tenant(tenant_id: UUID) -> None:
    with tenant_tx(tenant_id) as conn:
        for table in TENANT_TABLES:
            conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': tenant_id})
    with admin_tx() as conn:
        conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': tenant_id})


def create_tenant(tenant_id: UUID, created_at: datetime) -> dict:
    with admin_tx() as conn:
        cols = _columns(conn, 'tenants')
        row = {'id': tenant_id, 'name': bd.TENANT_NAME, 'created_at': created_at}
        if 'clerk_id' in cols:                      # migration 005 (Clerk replica) is present
            row['clerk_id'] = bd.CLERK_USER_ID
        if 'status' in cols:
            row['status'] = 'active'
        if 'updated_at' in cols:
            row['updated_at'] = created_at
        names = ', '.join(row)
        values = ', '.join(f':{k}' for k in row)
        conn.execute(text(f'INSERT INTO tenants ({names}) VALUES ({values})'), row)
    return {'clerk_columns': 'clerk_id' in cols}


def create_connection(tenant_id: UUID, created_at: datetime) -> None:
    key_enc = get_crypto().encrypt(bd.FAKE_RESTRICTED_KEY)
    with tenant_tx(tenant_id) as conn:
        conn.execute(text("""
            INSERT INTO stripe_connections (id, tenant_id, stripe_account_id, kind, api_key_enc, livemode, status, created_at)
            VALUES (:id, :t, 'self', 'restricted_key', :k, TRUE, 'active', :c)
        """), {'id': bd.CONNECTION_ID, 't': tenant_id, 'k': key_enc, 'c': created_at})


def load_fx(rows: list) -> None:
    with admin_tx() as conn:
        for day, currency, rate in rows:
            upsert_rate(conn, day, currency, rate, source='seed')


# =============================================================================
# 5. accounts: the automatic ones come from email domains; add one manual override
# =============================================================================

def add_manual_account(tenant_id: UUID, spec: dict) -> Optional[UUID]:
    if not spec.get('customers'):
        return None
    with tenant_tx(tenant_id) as conn:
        account_id = conn.execute(text("""
            INSERT INTO accounts (tenant_id, name, source) VALUES (:t, :n, 'manual') RETURNING id
        """), {'t': tenant_id, 'n': spec['name']}).scalar_one()
        conn.execute(text("""
            UPDATE customers SET account_id = :a, account_locked = TRUE
            WHERE tenant_id = :t AND stripe_id = ANY(:ids)
        """), {'a': account_id, 't': tenant_id, 'ids': spec['customers']})
        # the two companies were auto-grouped by domain first; those one-customer accounts are now empty
        conn.execute(text("""
            DELETE FROM accounts a WHERE a.tenant_id = :t AND a.source = 'auto'
              AND NOT EXISTS (SELECT 1 FROM customers c WHERE c.account_id = a.id)
        """), {'t': tenant_id})
    return account_id


# =============================================================================
# 8. pipeline run history (what the operations screen shows)
# =============================================================================

def _insert_run(conn, tenant_id, kind, params, status, started, finished, summary=None, error=None) -> None:
    conn.execute(text("""
        INSERT INTO pipeline_runs (tenant_id, kind, params, status, started_at, finished_at, summary, error)
        VALUES (:t, :k, CAST(:p AS jsonb), :s, :a, :f, CAST(:sum AS jsonb), :e)
    """), {'t': tenant_id, 'k': kind, 'p': json_dumps(params), 's': status, 'a': started, 'f': finished,
           'sum': json_dumps(summary) if summary is not None else None, 'e': error})


def write_run_history(tenant_id: UUID, data: bd.BrightDeskData, as_of: date, tenant_created: datetime,
                      snapshot_from: date, accounts_summary: dict, alert_by_day: dict, seed: int) -> dict:
    """Illustrative history: counts are derived from the data, timings are plausible, not measured."""
    rng = random.Random(f'{seed}/runs')
    cust_ts = sorted(c['created'] for c in data.customers)
    inv_ts = sorted(i['created'] for i in data.invoices)
    ch_ts = sorted(c['created'] for c in data.charges)
    sub_ts = sorted(s['created'] for s in data.subscriptions)

    def count_upto(ts, day):                     # objects created by the end of `day`
        end = int(datetime(day.year, day.month, day.day, 3, tzinfo=timezone.utc).timestamp())
        return sum(1 for t in ts if t <= end)

    def count_window(ts, day, days):
        end = int(datetime(day.year, day.month, day.day, 3, tzinfo=timezone.utc).timestamp())
        return sum(1 for t in ts if end - days * 86400 <= t <= end)

    created_day = tenant_created.date()
    fail_day = as_of - timedelta(days=28)
    replay_day = as_of - timedelta(days=20)
    stale_day = as_of - timedelta(days=9)
    n = {'rows': 0}

    def ingest_summary(day, charges_ok=True):
        results = [
            {'resource': 'customers', 'loaded': count_upto(cust_ts, day), 'refetched': 0, 'seconds': round(rng.uniform(0.5, 1.4), 2)},
            {'resource': 'subscriptions', 'loaded': count_upto(sub_ts, day), 'refetched': 0, 'seconds': round(rng.uniform(0.6, 1.6), 2)},
            {'resource': 'invoices', 'loaded': count_window(inv_ts, day, 45), 'refetched': rng.randint(0, 6), 'seconds': round(rng.uniform(1.0, 3.2), 2)},
        ]
        failures = []
        if charges_ok:
            results.append({'resource': 'charges', 'loaded': count_window(ch_ts, day, 14), 'refetched': rng.randint(0, 5), 'seconds': round(rng.uniform(1.0, 3.5), 2)})
        else:
            failures.append({'resource': 'charges', 'error': "RateLimitError('Request rate limit exceeded, retry later')"})
        return {'results': results, 'failures': failures}

    with tenant_tx(tenant_id) as conn:
        # day 0: first connection, everything read, then the history calculated
        t0 = tenant_created + timedelta(minutes=9)
        _insert_run(conn, tenant_id, 'daily', {'calculation_date': created_day.isoformat(), 'ingest': True}, 'success',
                    t0, t0 + timedelta(minutes=4, seconds=11),
                    {'date': created_day.isoformat(), 'ingest': ingest_summary(created_day), 'accounts': accounts_summary})
        t1 = t0 + timedelta(minutes=12)
        _insert_run(conn, tenant_id, 'backfill', {'start': snapshot_from.isoformat(), 'end': created_day.isoformat()}, 'success',
                    t1, t1 + timedelta(minutes=6, seconds=40),
                    {'snapshots': {'dates': (created_day - snapshot_from).days + 1, 'first': snapshot_from.isoformat(), 'last': created_day.isoformat()}})
        n['rows'] += 2

        for day in date_range(created_day + timedelta(days=1), as_of):
            started = datetime(day.year, day.month, day.day, 3, 0, rng.randint(2, 40), tzinfo=timezone.utc)
            alerts = alert_by_day.get(day) or alert_by_day.get(min(alert_by_day, default=day)) or {'alerts': 0, 'by_severity': {}}
            if day == fail_day:
                _insert_run(conn, tenant_id, 'daily', {'calculation_date': day.isoformat(), 'ingest': True}, 'failed',
                            started, started + timedelta(minutes=2, seconds=31), {'results': [], 'failures': ingest_summary(day, False)['failures']},
                            "IngestionError: 1 resource(s) failed to sync\n  stripe.RateLimitError: Request rate limit exceeded, retry later")
                c = started + timedelta(hours=6, minutes=40)
                _insert_run(conn, tenant_id, 'catchup', {'start': (day - timedelta(days=1)).isoformat(), 'end': day.isoformat()}, 'success',
                            c, c + timedelta(seconds=52), {'missing': 1, 'snapshots': {'dates': 1}, 'alerts': alerts})
                n['rows'] += 2
                continue
            if day == replay_day:
                r = started + timedelta(hours=7, minutes=15)
                _insert_run(conn, tenant_id, 'replay', {'dates': [(day - timedelta(days=i)).isoformat() for i in (3, 2, 1)]}, 'success',
                            r, r + timedelta(seconds=44), {'snapshots': {'dates': 3}, 'alerts': [alerts] * 3})
                n['rows'] += 1
            if day == stale_day:
                s = started + timedelta(hours=10, minutes=5)
                _insert_run(conn, tenant_id, 'backfill', {'start': (day - timedelta(days=30)).isoformat(), 'end': day.isoformat()}, 'running',
                            s, None)      # the process died: POST /operations/cleanup-runs will close it
                n['rows'] += 1
            _insert_run(conn, tenant_id, 'daily', {'calculation_date': day.isoformat(), 'ingest': True}, 'success',
                        started, started + timedelta(minutes=2, seconds=rng.randint(5, 50)),
                        {'date': day.isoformat(), 'ingest': ingest_summary(day), 'accounts': accounts_summary,
                         'snapshots': {'dates': 1, 'first': day.isoformat(), 'last': day.isoformat()}, 'alerts': alerts})
            n['rows'] += 1

        # make the sync bookkeeping and the connection look like the 03:00 run on the sample day
        sync = datetime(as_of.year, as_of.month, as_of.day, 3, 0, 31, tzinfo=timezone.utc)
        conn.execute(text("UPDATE sync_state SET last_run_at = :s WHERE tenant_id = :t"), {'s': sync, 't': tenant_id})
        conn.execute(text("UPDATE stripe_connections SET last_synced_at = :s WHERE tenant_id = :t"), {'s': sync, 't': tenant_id})
    return {'runs': n['rows']}


# =============================================================================
# 9. verify: every fact in the tenant profile, checked against the database
# =============================================================================

def verify(tenant_id: UUID, as_of: date, data: bd.BrightDeskData) -> list[tuple[str, bool, str]]:
    crypto = get_crypto()
    cast = data.cast
    default_day = as_of == bd.DEFAULT_AS_OF
    out: list[tuple[str, bool, str]] = []

    def check(label, ok, detail=''):
        out.append((label, bool(ok), str(detail)))

    with tenant_tx(tenant_id) as conn:
        rows = fetch_all(conn, """
            SELECT c.stripe_id, c.name_enc, c.account_id, c.email_domain, c.currency, c.has_default_payment_method,
                   r.current_mrr_usd, r.total_revenue_30d_usd, r.primary_subscription_status,
                   k.churn_risk_score, k.churn_risk_classification, k.consecutive_payment_failures, k.days_until_card_expiry,
                   k.days_until_cancellation, k.days_until_trial_end, k.trial_without_payment_method, k.is_in_trial,
                   k.has_cancellation_pending, k.subscription_past_due, k.is_high_value_customer, k.overdue_invoice_count,
                   k.overdue_amount_usd
            FROM customers c
            JOIN revenue_health_daily r ON r.tenant_id = c.tenant_id AND r.customer_stripe_id = c.stripe_id AND r.calculation_date = :d
            JOIN churn_risk_daily k ON k.tenant_id = c.tenant_id AND k.customer_stripe_id = c.stripe_id AND k.calculation_date = :d
            WHERE c.tenant_id = :t AND c.stripe_id = ANY(:ids)
        """, {'t': tenant_id, 'd': as_of, 'ids': list(cast.values())})
        by_id = {r['stripe_id']: r for r in rows}
        alerts = {(a['entity_id'], a['rule_id']): a for a in fetch_all(
            conn, "SELECT entity_id, rule_id, severity, message FROM alerts WHERE tenant_id = :t AND calculation_date = :d",
            {'t': tenant_id, 'd': as_of})}
        portfolio = fetch_all(conn, "SELECT * FROM portfolio_metrics_daily WHERE tenant_id = :t AND calculation_date = :d",
                              {'t': tenant_id, 'd': as_of})
        items = fetch_all(conn, """
            SELECT s.customer_stripe_id, i.usage_based, i.monthly_usd FROM subscription_items i
            JOIN subscriptions s ON s.tenant_id = i.tenant_id AND s.stripe_id = i.subscription_stripe_id
            WHERE i.tenant_id = :t AND s.customer_stripe_id = 'cus_QDelta06'""", {'t': tenant_id})
        manual = fetch_all(conn, "SELECT a.name, count(c.*) AS n FROM accounts a LEFT JOIN customers c ON c.account_id = a.id "
                                 "WHERE a.tenant_id = :t AND a.source = 'manual' GROUP BY a.name", {'t': tenant_id})
        pii = fetch_all(conn, "SELECT count(*) AS n FROM customers WHERE tenant_id = :t AND (name_enc IS NULL OR email_enc IS NULL)", {'t': tenant_id})
        raw_names = fetch_all(conn, "SELECT count(*) AS n FROM customers WHERE tenant_id = :t AND name_enc ILIKE '%Acme%'", {'t': tenant_id})

    g = lambda k: by_id.get(cast[k])
    names = {k: crypto.decrypt(g(k)['name_enc']) if g(k) else None for k in cast}
    check('all six cast customers have snapshots on the sample day', len(by_id) == 6, f'{len(by_id)}/6')
    if len(by_id) < 6:
        return out

    mrr = {k: float(g(k)['current_mrr_usd']) for k in cast}
    check('Acme Robotics MRR = $1,200.00', mrr['acme_robotics'] == 1200.0, mrr['acme_robotics'])
    check('Acme Labs MRR = $300.00', mrr['acme_labs'] == 300.0, mrr['acme_labs'])
    check('Bergmann MRR = $270.00 (EUR 250 x 1.08)', mrr['bergmann'] == 270.0, mrr['bergmann'])
    check('Jun Chen MRR = $49.00', mrr['jun_chen'] == 49.0, mrr['jun_chen'])
    check('customers 1-4 add up to $1,819.00', round(sum(mrr[k] for k in ('acme_robotics', 'acme_labs', 'bergmann', 'jun_chen')), 2) == 1819.0)
    check('Dawn Studio MRR = $0 (trialing)', mrr['dawn_studio'] == 0)
    check('Delta Freight MRR = $0 and usage_based (unknown, not zero revenue)',
          mrr['delta_freight'] == 0 and all(i['usage_based'] for i in items) and float(g('delta_freight')['total_revenue_30d_usd']) > 0,
          f"revenue_30d={float(g('delta_freight')['total_revenue_30d_usd']):,.2f}")

    a1, a2, ch = g('acme_robotics'), g('acme_labs'), g('jun_chen')
    check('Acme Robotics and Acme Labs share one account (acmerobotics.com)',
          a1['account_id'] is not None and a1['account_id'] == a2['account_id'] and a1['email_domain'] == 'acmerobotics.com')
    check('Jun Chen (gmail.com) has no account', ch['account_id'] is None)

    exp_days = (bd.acme_card_expiry(as_of) - as_of).days
    check(f'Acme Robotics card expires in {exp_days} days' + (' (profile: 24)' if default_day else ''),
          a1['days_until_card_expiry'] == exp_days and (exp_days == 24 or not default_day), a1['days_until_card_expiry'])
    check('Acme Robotics is high-value; Jun Chen is not', a1['is_high_value_customer'] and not ch['is_high_value_customer'])
    check('Acme Robotics: card_expiring_high_value alert', (cast['acme_robotics'], 'card_expiring_high_value') in alerts)

    b = g('bergmann')
    check('Bergmann: 3 failed charges in a row, subscription past_due, 1 overdue invoice, currency EUR',
          b['consecutive_payment_failures'] == 3 and b['subscription_past_due'] and b['overdue_invoice_count'] == 1 and b['currency'] == 'EUR',
          f"failures={b['consecutive_payment_failures']} overdue=${float(b['overdue_amount_usd']):,.2f}")
    check('Bergmann: payment_crisis alert (critical)',
          alerts.get((cast['bergmann'], 'payment_crisis'), {}).get('severity') == 'critical')

    check('Jun Chen: cancellation ends in 9 days' + (' (profile: 9)' if default_day else ''),
          ch['has_cancellation_pending'] and ch['days_until_cancellation'] == 9, ch['days_until_cancellation'])
    check('Jun Chen: cancellation_pending alert', (cast['jun_chen'], 'cancellation_pending') in alerts)

    d = g('dawn_studio')
    check('Dawn Studio: trial ends in 4 days, no payment method' + (' (profile: 4)' if default_day else ''),
          d['is_in_trial'] and d['days_until_trial_end'] == 4 and d['trial_without_payment_method'],
          d['days_until_trial_end'])
    check('Dawn Studio: trial_ending_no_payment_method alert', (cast['dawn_studio'], 'trial_ending_no_payment_method') in alerts)

    check('portfolio row exists and no fx_missing items', bool(portfolio) and portfolio[0]['fx_missing_items'] == 0,
          f"mrr=${float(portfolio[0]['mrr_usd']):,.0f}" if portfolio else 'none')
    check('manual account present (Halvorsen Group, 2 customers)', bool(manual) and manual[0]['n'] == 2, manual)
    check('PII stored encrypted (no plain "Acme" in name_enc)', pii[0]['n'] == 0 and raw_names[0]['n'] == 0)
    return out


def print_report(checks: list[tuple[str, bool, str]]) -> bool:
    ok = all(c[1] for c in checks)
    for label, passed, detail in checks:
        print(f"  {'OK ' if passed else 'FAIL'}  {label}" + (f'   [{detail}]' if detail and not passed else ''))
    print(f"\n  {sum(c[1] for c in checks)}/{len(checks)} checks passed")
    return ok


# =============================================================================
# the whole thing
# =============================================================================

def seed_brightdesk(
    tenant_id: UUID | str = bd.TENANT_ID,
    *,
    as_of: date = bd.DEFAULT_AS_OF,
    snapshot_days: int = 365,
    alert_days: int = 14,
    reset: bool = True,
    seed: int = 2026,
    n_tail: int = 200,
    snapshots: bool = True,
    export_json: Optional[str] = None,
) -> dict:
    tenant_id = UUID(str(tenant_id))
    if snapshot_days > 400:
        raise ValueError('snapshot_days is capped at 400 (pipeline.retention_days prunes customer snapshots older than that)')

    if reset:
        reset_tenant(tenant_id)
    tenant_created = datetime(as_of.year, as_of.month, as_of.day, 9, 14, tzinfo=timezone.utc) - timedelta(days=TENANT_AGE_DAYS)

    ident = create_tenant(tenant_id, tenant_created)
    create_connection(tenant_id, tenant_created + timedelta(minutes=6))

    data = bd.generate(as_of, seed=seed, n_tail=n_tail)
    load_fx(data.fx_rows)
    if export_json:
        _export(data, Path(export_json))

    sync_at = datetime(as_of.year, as_of.month, as_of.day, bd.SYNC_HOUR_UTC, tzinfo=timezone.utc)
    ingest = run_ingestion(tenant_id, client=FakeStripeClient(data), full=True, now=sync_at)
    accounts = build_accounts(tenant_id)
    manual_id = add_manual_account(tenant_id, data.manual_account)

    result = {'tenant_id': str(tenant_id), 'as_of': as_of.isoformat(), 'identity': ident, 'ingest': ingest,
              'accounts': accounts, 'manual_account_id': str(manual_id) if manual_id else None, 'data': data}
    if not snapshots:
        return result

    snapshot_from = as_of - timedelta(days=snapshot_days)
    result['snapshots'] = compute_snapshots(tenant_id, date_range(snapshot_from, as_of), latest_data_date=as_of)

    alert_by_day = {}
    for day in date_range(as_of - timedelta(days=alert_days - 1), as_of):
        alert_by_day[day] = alerting.generate_alerts(tenant_id, day)
    result['alerts'] = alert_by_day[as_of]

    result['history'] = write_run_history(tenant_id, data, as_of, tenant_created, snapshot_from, accounts, alert_by_day, seed)
    result['checks'] = verify(tenant_id, as_of, data)
    return result


def _export(data: bd.BrightDeskData, out: Path) -> None:
    """Dump the stripe-side objects as json, so people can read the data without a database."""
    out.mkdir(parents=True, exist_ok=True)
    for name in ('customers', 'subscriptions', 'invoices', 'charges', 'events'):
        (out / f'stripe_{name}.json').write_text(json.dumps(getattr(data, name), indent=1, default=str))
    (out / 'fx_rates.json').write_text(json.dumps([[d.isoformat(), c, r] for d, c, r in data.fx_rows], indent=1))
    (out / 'cast.json').write_text(json.dumps(data.cast, indent=1))
