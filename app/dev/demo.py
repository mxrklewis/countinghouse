"""
Demo / test harness: simulated stripe account -> the REAL ingestion + snapshot pipelines.

    tenant_id = create_tenant("demo")
    seed_demo(tenant_id, n_customers=400)
"""

from datetime import date, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import text

from app.accounts.service import build_accounts
from app.core.config import get_config
from app.core.dates import date_range
from app.db.session import admin_tx, tenant_tx
from app.dev.fake_stripe import FakeStripeClient
from app.dev.simulate import SimData, simulate
from app.pipelines.ingest import run_ingestion
from app.pipelines.snapshots import compute_snapshots


def create_tenant(name: str = "demo") -> UUID:
    with admin_tx() as conn:
        return conn.execute(text("INSERT INTO tenants (name) VALUES (:n) RETURNING id"), {"n": name}).scalar_one()


def seed_demo(
    tenant_id: UUID,
    *,
    n_customers: int = 400,
    start: date = date(2025, 5, 1),
    end: date = date(2026, 10, 26),
    snapshot_from: Optional[date] = None,
    snapshot_stride: int = 1,
    seed: int = 7,
    apply_models: bool = False,
) -> dict:
    data: SimData = simulate(n_customers, start, end, seed)
    client = FakeStripeClient(data)

    ingest = run_ingestion(tenant_id, client=client, full=True)
    accounts = build_accounts(tenant_id)

    snapshot_from = snapshot_from or (end - timedelta(days=210))
    dates = date_range(snapshot_from, end)[::snapshot_stride]
    if dates[-1] != end:
        dates.append(end)

    snaps = compute_snapshots(tenant_id, dates, data_as_of=end, apply_models=apply_models)
    return {"ingest": ingest, "accounts": accounts, "snapshots": snaps, "client": client, "data": data, "dates": dates}
