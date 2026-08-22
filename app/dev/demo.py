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
from app.core.dates import date_range
from app.db.session import admin_tx
from app.dev.fake_stripe import FakeStripeClient
from app.dev.simulate import USD_PER_UNIT, SimData, simulate
from app.ingestion.fx import upsert_rate
from app.pipelines.analysis import compute_snapshots
from app.pipelines.ingestion import run_ingestion


def create_tenant(name: str = 'demo') -> UUID:
    with admin_tx() as conn:
        return conn.execute(text('INSERT INTO tenants (name) VALUES (:n) RETURNING id'), {'n': name}).scalar_one()


def seed_demo(
    tenant_id: UUID, 
    *, 
    n_customers: int = 400, 
    start: date = date(2025, 5, 1), 
    end: date = date(2026, 10, 26), 
    snapshot_from: Optional[date] = None, 
    snapshot_stride: int = 1, 
    seed: int = 7

) -> dict:
    
    data: SimData = simulate(n_customers, start, end, seed)
    client = FakeStripeClient(data)
    
    # fx_rates is the only place rates live, so the demo puts the simulator's rates there
    with admin_tx() as conn:
        for currency, rate in USD_PER_UNIT.items():
            if currency != 'usd':
                upsert_rate(conn, start, currency, rate)
    
    ingest = run_ingestion(tenant_id, client=client, full=True)
    accounts = build_accounts(tenant_id)
    
    snapshot_from = snapshot_from or (end - timedelta(days=210))
    dates = date_range(snapshot_from, end)[::snapshot_stride]
    if dates[-1] != end:
        dates.append(end)
    
    snaps = compute_snapshots(tenant_id, dates, latest_data_date=end)
    return {'ingest': ingest, 'accounts': accounts, 'snapshots': snaps, 'client': client, 'data': data, 'dates': dates}
