"""end to end on a real postgres: simulated stripe -> ingestion -> snapshots -> model -> alerts -> api."""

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
    from app.db.session import fetch_one, tenant_tx
    from app.pipelines.ingest import run_ingestion

    tid, res = seeded
    client = res["client"]
    with tenant_tx(tid) as conn:
        n1 = fetch_one(conn, "SELECT count(*) n FROM charges WHERE tenant_id = :t", {"t": tid})["n"]
    assert n1 == len(res["data"].charges)                       # every page was read (old script stopped at 100)

    old = next(c for c in res["data"].charges if c["status"] == "succeeded" and c["amount_refunded"] == 0 and c["created"] < 1760000000)
    client.refund_charge(old["id"], int(__import__("time").time()))
    run_ingestion(tid, client=client)
    run_ingestion(tid, client=client)
    with tenant_tx(tid) as conn:
        n2 = fetch_one(conn, "SELECT count(*) n FROM charges WHERE tenant_id = :t", {"t": tid})["n"]
        ch = fetch_one(conn, "SELECT amount_refunded_minor FROM charges WHERE tenant_id = :t AND stripe_id = :s", {"t": tid, "s": old["id"]})
    assert n2 == n1 and ch["amount_refunded_minor"] == old["amount"]       # old charge updated via the events api


def test_pii_is_encrypted_at_rest(seeded):
    from app.db.session import fetch_all, tenant_tx

    tid, _ = seeded
    with tenant_tx(tid) as conn:
        rows = fetch_all(conn, "SELECT email_enc, name_enc, email_domain FROM customers WHERE tenant_id = :t LIMIT 20", {"t": tid})
        raw = fetch_all(conn, "SELECT payload::text p FROM raw_stripe_objects WHERE tenant_id = :t AND object_type = 'customers' LIMIT 20", {"t": tid})
    assert all("@" not in (r["email_enc"] or "") for r in rows)
    assert all("@" not in r["p"] for r in raw)


def test_row_level_security_isolates_tenants(seeded):
    from app.dev.demo import create_tenant
    from app.db.session import fetch_one, tenant_tx

    tid, _ = seeded
    other = create_tenant("other")
    with tenant_tx(other) as conn:
        assert fetch_one(conn, "SELECT count(*) n FROM charges", {})["n"] == 0             # sees none of tid's rows
        with pytest.raises(Exception):
            conn.execute(text("INSERT INTO accounts (tenant_id, name) VALUES (:t, 'x')"), {"t": tid})   # cannot write to another tenant


def test_snapshots_money_adds_up(seeded):
    from app.db.session import fetch_one, tenant_tx

    tid, _ = seeded
    with tenant_tx(tid) as conn:
        p = fetch_one(conn, "SELECT * FROM portfolio_metrics_daily WHERE tenant_id = :t AND calculation_date = :d", {"t": tid, "d": END})
        s = fetch_one(conn, "SELECT sum(current_mrr_usd) m FROM revenue_health_daily WHERE tenant_id = :t AND calculation_date = :d", {"t": tid, "d": END})
        mv = fetch_one(conn, "SELECT * FROM mrr_movements_daily WHERE tenant_id = :t AND calculation_date = :d", {"t": tid, "d": END})
    assert p["mrr_usd"] == s["m"] and p["mrr_usd"] > 0
    assert mv["closing_mrr_usd"] - mv["opening_mrr_usd"] == (mv["new_mrr_usd"] + mv["expansion_mrr_usd"] + mv["reactivation_mrr_usd"]
                                                             - mv["contraction_mrr_usd"] - mv["churned_mrr_usd"])


def test_replay_is_deterministic(seeded):
    from app.db.session import fetch_one, tenant_tx
    from app.pipelines.snapshots import compute_snapshots

    tid, _ = seeded
    q = "SELECT mrr_usd, at_risk_mrr_usd FROM portfolio_metrics_daily WHERE tenant_id = :t AND calculation_date = :d"
    with tenant_tx(tid) as conn:
        before = fetch_one(conn, q, {"t": tid, "d": END})
    compute_snapshots(tid, [END], with_cohorts=False, apply_models=False)
    with tenant_tx(tid) as conn:
        assert fetch_one(conn, q, {"t": tid, "d": END}) == before


def test_alerts_and_api(seeded):
    from fastapi.testclient import TestClient

    from app.api.main import app
    from app.pipelines.reporting import generate_alerts

    tid, _ = seeded
    assert generate_alerts(tid, END)["alerts"] > 0

    from app.core.config import get_settings

    h = {"X-API-Key": get_settings().ADMIN_API_KEY, "X-Tenant-ID": str(tid)}
    with TestClient(app) as c:
        assert c.get("/reporting/portfolio").status_code == 401                         # no key
        assert c.get("/reporting/portfolio", headers={**h, "X-API-Key": "wrong"}).status_code == 401
        r = c.get("/reporting/portfolio", headers=h)
        assert r.status_code == 200, r.text[:400]
        assert r.json()["metrics"]["mrr_usd"] > 0
        assert c.get("/reporting/alerts", headers=h).json()["count"] > 0
        assert c.get("/reporting/action-plan", headers=h).json()["actions"]
        first = c.get("/reporting/customers", headers=h, params={"limit": 1}).json()["items"][0]
        assert c.get(f"/reporting/customers/{first['customer_stripe_id']}", headers=h).status_code == 200
        assert c.post("/connections", headers=h, json={"api_key": "sk_live_abc"}).status_code == 400   # full secret keys refused
        assert c.get("/reporting/portfolio", headers={**h, "X-Tenant-ID": "00000000-0000-0000-0000-000000000000"}).status_code == 404


def test_model_never_changes_scores_unless_it_beats_rules(tenant):
    from app.dev.demo import seed_demo
    from app.db.session import tenant_tx
    from app.ml.registry import list_models
    from app.ml.training import train_churn_models

    seed_demo(tenant, n_customers=250, end=END, snapshot_from=END - timedelta(days=200))
    rep = train_churn_models(tenant, as_of=END)
    assert rep["status"] in ("trained", "skipped")
    if rep["status"] == "trained":
        with tenant_tx(tenant) as conn:
            m = list_models(conn, tenant)[0]
        assert m["mode"] == rep["mode"] and m["is_current"]
        assert rep["mode"] == "shadow" or rep["candidates"][rep["estimator"]]["roc_auc"] >= 0.65
