"""
Persist snapshot frames. every table write is "replace this date for this tenant" so re-running
a day (replay / backfill) always produces exactly one consistent set of rows.
"""

from datetime import date
from functools import lru_cache
from typing import Optional
from uuid import UUID

import pandas as pd
from sqlalchemy import Connection, text

from app.db.bulk import upsert_df

_cols_cache: dict[str, list[str]] = {}


def table_columns(conn: Connection, table: str) -> list[str]:
    if table not in _cols_cache:
        rows = conn.execute(
            text("SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = :t"),
            {"t": table},
        ).fetchall()
        _cols_cache[table] = [r[0] for r in rows]
    return _cols_cache[table]


def _align(conn: Connection, table: str, df: pd.DataFrame, tenant_id: UUID, d: Optional[date], reset_index: bool) -> pd.DataFrame:
    out = df.reset_index() if reset_index else df.copy()
    out["tenant_id"] = tenant_id
    if d is not None:
        out["calculation_date"] = d
    keep = [c for c in out.columns if c in set(table_columns(conn, table))]
    return out[keep]


def replace_day(
    conn: Connection, table: str, df: pd.DataFrame, tenant_id: UUID, d: date, key_cols: list[str], reset_index: bool = False
) -> int:
    conn.execute(text(f'DELETE FROM "{table}" WHERE tenant_id = :t AND calculation_date = :d'), {"t": tenant_id, "d": d})
    if df is None or df.empty:
        return 0
    aligned = _align(conn, table, df, tenant_id, d, reset_index)
    return upsert_df(conn, table, aligned, ["tenant_id", *key_cols])


def write_customer_snapshots(conn: Connection, tenant_id: UUID, snaps) -> dict:
    d = snaps.calculation_date
    key = ["customer_stripe_id", "calculation_date"]
    return {
        "revenue_health_daily": replace_day(conn, "revenue_health_daily", snaps.revenue, tenant_id, d, key, True),
        "payment_health_daily": replace_day(conn, "payment_health_daily", snaps.payment, tenant_id, d, key, True),
        "churn_risk_daily": replace_day(conn, "churn_risk_daily", snaps.churn, tenant_id, d, key, True),
    }


def write_account_snapshots(conn: Connection, tenant_id: UUID, d: date, df: pd.DataFrame) -> int:
    return replace_day(conn, "account_health_daily", df, tenant_id, d, ["account_id", "calculation_date"])


def write_single_row(conn: Connection, table: str, tenant_id: UUID, d: date, row: dict) -> int:
    row = {k: v for k, v in row.items() if not k.startswith("_")}
    df = pd.DataFrame([row])
    return replace_day(conn, table, df, tenant_id, d, ["calculation_date"])


def write_cohorts(conn: Connection, tenant_id: UUID, df: pd.DataFrame) -> int:
    conn.execute(text("DELETE FROM cohort_retention WHERE tenant_id = :t"), {"t": tenant_id})
    if df is None or df.empty:
        return 0
    aligned = _align(conn, "cohort_retention", df, tenant_id, None, False)
    return upsert_df(conn, "cohort_retention", aligned, ["tenant_id", "cohort_month", "months_since"])


def prune_customer_snapshots(conn: Connection, tenant_id: UUID, older_than: date) -> int:
    n = 0
    for table in ("revenue_health_daily", "payment_health_daily", "churn_risk_daily"):
        n += conn.execute(
            text(f'DELETE FROM "{table}" WHERE tenant_id = :t AND calculation_date < :d'), {"t": tenant_id, "d": older_than}
        ).rowcount
    return n
