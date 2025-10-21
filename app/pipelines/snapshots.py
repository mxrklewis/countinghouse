"""
Snapshot pipeline: postgres -> memory -> calculate -> postgres.

the dataset is loaded ONCE, then every requested date is computed from memory and written in
one short transaction per date. (the old flow ran several queries per customer per day.)
"""

import time
from datetime import date, timedelta
from typing import Optional
from uuid import UUID

import pandas as pd

from app.core.config import get_config
from app.core.dates import utc_today
from app.core.logging import get_logger
from app.db.session import tenant_tx
from app.metrics.accounts_rollup import account_frame
from app.metrics.cohorts import compute_cohorts
from app.metrics.dataset import Dataset, load_dataset
from app.metrics.movements import mrr_movement
from app.metrics.mrr import customer_mrr, first_subscription_start
from app.metrics.portfolio import portfolio_metrics
from app.metrics.snapshot import build_customer_snapshots
from app.metrics.writer import (
    prune_customer_snapshots,
    write_account_snapshots,
    write_cohorts,
    write_customer_snapshots,
    write_single_row,
)

logger = get_logger("snapshots")


def compute_snapshots(
    tenant_id: UUID,
    dates: list[date],
    *,
    dataset: Optional[Dataset] = None,
    data_as_of: Optional[date] = None,
    with_cohorts: bool = True,
    apply_models: bool = True,
    prune: bool = True,
) -> dict:
    cfg = get_config("metrics", "ml")
    dates = sorted(set(dates))
    if not dates:
        return {"dates": 0}

    started = time.monotonic()

    if dataset is None:
        with tenant_tx(tenant_id) as conn:
            dataset = load_dataset(conn, tenant_id, data_as_of or utc_today())
    ds = dataset

    scorer = None
    if apply_models:
        from app.ml.scoring import load_scorer

        with tenant_tx(tenant_id) as conn:
            scorer = load_scorer(conn, tenant_id, cfg)

    mrr_cache: dict[date, pd.Series] = {}

    def mrr_on(day: date) -> pd.Series:
        if day not in mrr_cache:
            mrr_cache[day] = customer_mrr(ds.at(day), cfg)["mrr_usd"]
        return mrr_cache[day]

    written: dict[str, int] = {}
    window = cfg["portfolio"]["nrr_window_days"]

    for d in dates:
        snaps = build_customer_snapshots(ds, d, cfg)
        mrr_cache[d] = snaps.mrr["mrr_usd"]

        if scorer is not None:
            scorer.apply(snaps)

        first_start = first_subscription_start(snaps.view)
        movement = mrr_movement(mrr_on(d - timedelta(days=1)), mrr_cache[d], first_start, d)
        portfolio = portfolio_metrics(snaps, mrr_on(d - timedelta(days=window)), first_start, cfg)
        accounts = account_frame(snaps, cfg)

        with tenant_tx(tenant_id) as conn:
            for table, n in write_customer_snapshots(conn, tenant_id, snaps).items():
                written[table] = written.get(table, 0) + n
            written["account_health_daily"] = written.get("account_health_daily", 0) + write_account_snapshots(conn, tenant_id, d, accounts)
            write_single_row(conn, "mrr_movements_daily", tenant_id, d, movement)
            write_single_row(conn, "portfolio_metrics_daily", tenant_id, d, portfolio)

        # keep memory flat during long backfills
        for old in [k for k in mrr_cache if k < d - timedelta(days=window + 2)]:
            del mrr_cache[old]

    cohort_rows = 0
    if with_cohorts:
        cohorts = compute_cohorts(ds, dates[-1], cfg)
        with tenant_tx(tenant_id) as conn:
            cohort_rows = write_cohorts(conn, tenant_id, cohorts)

    pruned = 0
    if prune:
        keep_from = max(dates) - timedelta(days=get_config()["pipeline"]["retention_days"])
        with tenant_tx(tenant_id) as conn:
            pruned = prune_customer_snapshots(conn, tenant_id, keep_from)

    summary = {
        "dates": len(dates), "first": dates[0].isoformat(), "last": dates[-1].isoformat(),
        "rows": written, "cohort_rows": cohort_rows, "pruned": pruned,
        "model": scorer.describe() if scorer else None, "seconds": round(time.monotonic() - started, 2),
    }
    logger.info("snapshots_done", **{k: v for k, v in summary.items() if k != "rows"})
    return summary
