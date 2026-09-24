"""end to end on a real postgres: simulated stripe -> ingestion -> snapshots -> alerts -> api."""

from datetime import date, timedelta

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.db
END = date(2026, 10, 26)


@pytest.fixture()

def seeded(tenant):
    from app.dev.demo import seed_demo
    
    return tenant, seed_demo(tenant, n_customers=120, end=END, snapshot_from=END - timedelta(days=60), snapshot_stride=3)


def test_ingestion_is_idempotent_and_catches_late_refunds(seeded):
    from app.db.session import tenant_tx
    from app.db.helpers import fetch_one
    from app.pipelines.ingestion import run_ingestion
    
    tid, res = seeded
    client = res['client']
    with tenant_tx(tid) as conn:
        n1 = fetch_one(conn, 'SELECT count(*) n FROM charges WHERE tenant_id = :t', {'t': tid})['n']
    assert n1 == len(res['data'].charges)                       # every page was read (old script stopped at 100)
    
    old = next(c for c in res['data'].charges if c['status'] == 'succeeded' and c['amount_refunded'] == 0 and c['created'] < 1760000000)
    client.refund_charge(old['id'], int(__import__('time').time()))
    run_ingestion(tid, client=client)
    run_ingestion(tid, client=client)
    with tenant_tx(tid) as conn:
        n2 = fetch_one(conn, 'SELECT count(*) n FROM charges WHERE tenant_id = :t', {'t': tid})['n']
        ch = fetch_one(conn, 'SELECT amount_refunded_minor FROM charges WHERE tenant_id = :t AND stripe_id = :s', {'t': tid, 's': old['id']})
    assert n2 == n1 and ch['amount_refunded_minor'] == old['amount']       # old charge updated via the events api


def test_pii_is_encrypted_at_rest(seeded):
    from app.db.session import tenant_tx
    from app.db.helpers import fetch_all
    
    tid, _ = seeded
    with tenant_tx(tid) as conn:
        rows = fetch_all(conn, 'SELECT email_enc, name_enc, email_domain FROM customers WHERE tenant_id = :t LIMIT 20', {'t': tid})
    assert all('@' not in (r['email_enc'] or '') for r in rows)


def test_row_level_security_isolates_tenants(seeded):
    from app.dev.demo import create_tenant
    from app.db.session import tenant_tx
    from app.db.helpers import fetch_one
    
    tid, _ = seeded
    other = create_tenant('other')
    with tenant_tx(other) as conn:
        assert fetch_one(conn, 'SELECT count(*) n FROM charges', {})['n'] == 0             # sees none of tid's rows
        with pytest.raises(Exception):
            conn.execute(text("INSERT INTO accounts (tenant_id, name) VALUES (:t, 'x')"), {'t': tid})   # cannot write to another tenant


def test_snapshots_money_adds_up(seeded):
    from app.db.session import tenant_tx
    from app.db.helpers import fetch_one
    
    tid, _ = seeded
    with tenant_tx(tid) as conn:
        p = fetch_one(conn, 'SELECT * FROM portfolio_metrics_daily WHERE tenant_id = :t AND calculation_date = :d', {'t': tid, 'd': END})
        s = fetch_one(conn, 'SELECT sum(current_mrr_usd) m FROM revenue_health_daily WHERE tenant_id = :t AND calculation_date = :d', {'t': tid, 'd': END})
        mv = fetch_one(conn, 'SELECT * FROM mrr_movements_daily WHERE tenant_id = :t AND calculation_date = :d', {'t': tid, 'd': END})
    assert p['mrr_usd'] == s['m'] and p['mrr_usd'] > 0
    assert mv['closing_mrr_usd'] - mv['opening_mrr_usd'] == (mv['new_mrr_usd'] + mv['expansion_mrr_usd'] + mv['reactivation_mrr_usd']
                                                             - mv['contraction_mrr_usd'] - mv['churned_mrr_usd'])


def test_replay_is_deterministic(seeded):
    from app.db.session import tenant_tx
    from app.db.helpers import fetch_one
    from app.pipelines.analysis import compute_snapshots
    
    tid, _ = seeded
    q = 'SELECT mrr_usd, at_risk_mrr_usd FROM portfolio_metrics_daily WHERE tenant_id = :t AND calculation_date = :d'
    with tenant_tx(tid) as conn:
        before = fetch_one(conn, q, {'t': tid, 'd': END})
    compute_snapshots(tid, [END], with_cohorts=False)
    with tenant_tx(tid) as conn:
        assert fetch_one(conn, q, {'t': tid, 'd': END}) == before


def test_alerts_and_api(seeded):
    from fastapi.testclient import TestClient
    
    from app.api.main import app
    from app.pipelines.alerting import generate_alerts
    
    tid, _ = seeded
    assert generate_alerts(tid, END)['alerts'] > 0
    
    from app.core.config import settings
    
    h = {'X-API-Key': settings.ADMIN_API_KEY, 'X-Tenant-ID': str(tid)}
    with TestClient(app) as c:
        assert c.get('/reporting/portfolio').status_code == 401                         # no key
        assert c.get('/reporting/portfolio', headers={**h, 'X-API-Key': 'wrong'}).status_code == 401
        r = c.get('/reporting/portfolio', headers=h)
        assert r.status_code == 200, r.text[:400]
        assert r.json()['metrics']['mrr_usd'] > 0
        assert c.get('/reporting/alerts', headers=h).json()['count'] > 0
        assert c.get('/reporting/action-plan', headers=h).json()['actions']
        first = c.get('/reporting/customers', headers=h, params={'limit': 1}).json()['items'][0]
        assert c.get(f"/reporting/customers/{first['customer_stripe_id']}", headers=h).status_code == 200
        assert c.post('/connections', headers=h, json={'api_key': 'sk_live_abc'}).status_code == 400   # full secret keys refused
        assert c.get('/reporting/portfolio', headers={**h, 'X-Tenant-ID': '00000000-0000-0000-0000-000000000000'}).status_code == 404


def test_demo_data_has_no_missing_fx(seeded):
    """If exchange rates are missing, USD values silently disappear. This makes that loud."""
    from app.db.helpers import fetch_one
    from app.db.session import tenant_tx
    
    tid, _ = seeded
    with tenant_tx(tid) as conn:
        items = fetch_one(conn, 'SELECT count(*) n FROM subscription_items WHERE tenant_id = :t AND fx_missing', {'t': tid})['n']
        invoices = fetch_one(conn, 'SELECT count(*) n FROM invoices WHERE tenant_id = :t AND total_usd IS NULL', {'t': tid})['n']
    assert items == 0 and invoices == 0


def test_daily_flow_runs_the_same_pipeline(seeded):
    """The Prefect flow is a thin wrapper around run_daily."""
    from app.orchestration.flows import daily_flow
    
    tid, _ = seeded
    out = daily_flow(str(tid), END.isoformat(), ingest=False)
    assert set(out) == {'date', 'accounts', 'snapshots', 'alerts'}


def test_too_many_changed_objects_stops_the_sync_and_a_full_ingest_recovers(seeded):
    import time
    from dataclasses import replace
    from datetime import datetime, timezone
    
    from app.db.session import tenant_tx
    from app.ingestion.extractors import TooManyChanges
    from app.ingestion.state import get_sync_state
    from app.pipelines.ingestion import IngestionSettings, build_transform_context, run_ingestion, run_object_sync
    
    tid, res = seeded
    client = res['client']
    run_ingestion(tid, client=client)                                    # a normal run sets the events cursor
    with tenant_tx(tid) as conn:
        before = get_sync_state(conn, tid, 'charges')
    
    old = next(c for c in res['data'].charges if c['status'] == 'succeeded' and c['amount_refunded'] == 0 and c['created'] < 1760000000)
    client.refund_charge(old['id'], int(time.time()))                    # an OLD charge changes
    
    config = replace(IngestionSettings.get_from_config(), max_changed_ids=0)      # so any old change is "too many"
    ctx = build_transform_context(tid, config)
    sync = lambda **kw: run_object_sync(tid, 'charges', client=client, ingestion_config=config, transform_ctx=ctx, now=datetime.now(timezone.utc), **kw)
    with pytest.raises(TooManyChanges):
        sync()
    with tenant_tx(tid) as conn:
        failed = get_sync_state(conn, tid, 'charges')
    assert failed['last_status'] == 'failed' and failed['events_cursor'] == before['events_cursor']   # the cursor stayed put
    
    sync(full=True)                                                      # recovery: a full ingest reads everything
    with tenant_tx(tid) as conn:
        assert get_sync_state(conn, tid, 'charges')['last_status'] == 'success'


def test_runs_started_from_the_api_are_recorded(seeded):
    from fastapi.testclient import TestClient
    
    from app.api.main import app
    from app.core.config import settings
    
    tid, _ = seeded
    h = {'X-API-Key': settings.ADMIN_API_KEY, 'X-Tenant-ID': str(tid)}
    with TestClient(app) as c:
        started = c.post('/operations/run/daily', headers=h, json={'calculation_date': END.isoformat(), 'ingest': False})
        assert started.status_code == 202 and started.json()['status'] == 'running'
        done = c.get(f"/operations/runs/{started.json()['run_id']}", headers=h).json()          # the work ran after the response
        assert done['status'] == 'success' and set(done['summary']) == {'date', 'accounts', 'snapshots', 'alerts'}
        assert done['params'] == {'calculation_date': END.isoformat(), 'ingest': False}         # the job's arguments are the run's params
        
        failing = c.post('/operations/run/daily', headers=h, json={'ingest': True})             # this tenant has no stripe connection
        failed = c.get(f"/operations/runs/{failing.json()['run_id']}", headers=h).json()
        assert failed['status'] == 'failed' and failed['error']
        
        assert [r['status'] for r in c.get('/operations/runs', headers=h).json()][:2] == ['failed', 'success']
        assert c.get('/operations/runs', headers=h, params={'limit': -1}).status_code == 422
        assert c.post('/operations/run/backfill', headers=h, json={'start': '2026-02-01', 'end': '2026-01-01'}).status_code == 400
        assert {r['resource'] for r in c.get('/operations/sync-status', headers=h).json()} >= {'charges', 'customers'}   # one row per synced resource


def test_abandoned_runs_are_closed_for_every_tenant(seeded):
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    
    from app.api.main import app
    from app.core.config import settings
    from app.db.helpers import fetch_all
    from app.db.session import tenant_tx
    
    tid, _ = seeded
    with tenant_tx(tid) as conn:
        for kind, hours in (('daily', 30), ('backfill', 30), ('backfill', 100)):                # stale limits: daily 24h, others 72h
            conn.execute(text('INSERT INTO pipeline_runs (tenant_id, kind, status, started_at) '
                              "VALUES (:t, :k, 'running', NOW() - make_interval(hours => :h))"), {'t': tid, 'k': kind, 'h': hours})
    
    admin = {'X-API-Key': settings.ADMIN_API_KEY}
    with TestClient(app) as c:
        assert c.post('/operations/cleanup-runs').status_code == 401                            # needs the admin key
        out = c.post('/operations/cleanup-runs', headers=admin).json()
        mine = next(t for t in out['closed'] if t['tenant_id'] == str(tid))
        assert sorted(r['kind'] for r in mine['runs']) == ['backfill', 'daily'] and out['failed_tenants'] == []
        assert set(mine['runs'][0]) == {'id', 'kind', 'started_at'}
        
        again = c.post('/operations/cleanup-runs', headers=admin).json()
        assert all(t['tenant_id'] != str(tid) for t in again['closed'])                         # nothing left to close
    
    with tenant_tx(tid) as conn:
        rows = fetch_all(conn, "SELECT status, error FROM pipeline_runs WHERE tenant_id = :t AND status = 'running'", {'t': tid})
        abandoned = fetch_all(conn, "SELECT status FROM pipeline_runs WHERE tenant_id = :t AND error LIKE 'abandoned%'", {'t': tid})
    assert len(rows) == 1 and len(abandoned) == 2 and {r['status'] for r in abandoned} == {'failed'}   # the 30h backfill is still allowed to run


def test_a_plan_change_is_not_seen_as_expansion_because_yesterday_is_rebuilt_from_history(seeded):
    """The known limit: only today's price is stored, so yesterday is rebuilt with today's price."""
    from datetime import timedelta
    
    from sqlalchemy import text
    
    from app.db.helpers import fetch_one
    from app.db.session import tenant_tx
    from app.pipelines.analysis import compute_snapshots
    
    tid, _ = seeded
    day = END + timedelta(days=1)
    
    def expansion():
        compute_snapshots(tid, [day], latest_data_date=day, with_cohorts=False, prune=False)
        with tenant_tx(tid) as conn:
            return float(fetch_one(conn, 'SELECT expansion_mrr_usd AS e FROM mrr_movements_daily WHERE tenant_id = :t AND calculation_date = :d', {'t': tid, 'd': day})['e'])
    
    before = expansion()
    with tenant_tx(tid) as conn:
        item = fetch_one(conn, 'SELECT i.stripe_id FROM subscription_items i JOIN subscriptions s '
                               'ON s.tenant_id = i.tenant_id AND s.stripe_id = i.subscription_stripe_id '
                               "WHERE i.tenant_id = :t AND s.status IN ('active', 'past_due') AND i.monthly_usd > 0 LIMIT 1", {'t': tid})
        conn.execute(text('UPDATE subscription_items SET monthly_usd = monthly_usd + 50 WHERE tenant_id = :t AND stripe_id = :i'), {'t': tid, 'i': item['stripe_id']})
    assert expansion() == pytest.approx(before, abs=0.01)        # the +$50 upgrade is invisible: yesterday is rebuilt with the new price too
