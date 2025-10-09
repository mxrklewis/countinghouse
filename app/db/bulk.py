"""
Bulk upserts (psycopg2 execute_values) that understand pandas / numpy values.

    upsert_rows(conn, "charges", rows, conflict_cols=["tenant_id", "stripe_id"])
    upsert_df(conn, "revenue_health_daily", df, conflict_cols=[...])

Rules:
  * duplicate conflict keys inside one batch are collapsed (last wins), postgres would reject them
  * NaN / NaT / pd.NA become NULL, numpy scalars become python scalars
  * dict / list values are sent as jsonb
"""

import math
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable, Optional, Sequence

import numpy as np
import pandas as pd
from psycopg2.extras import Json, execute_values
from sqlalchemy import Connection

_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


def _ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"unsafe sql identifier: {name!r}")
    return f'"{name}"'


def clean_value(v: Any) -> Any:
    if v is None or v is pd.NaT or v is pd.NA:
        return None

    if isinstance(v, (dict, list)):
        return Json(v, dumps=_json_dumps)

    if isinstance(v, np.generic):
        v = v.item()

    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None

    if isinstance(v, pd.Timestamp):
        return v.to_pydatetime()

    if isinstance(v, (datetime, date, Decimal, str, bool, int, float, bytes)):
        return v

    return v


def _json_dumps(obj: Any) -> str:
    import json

    def default(o):
        if isinstance(o, (np.generic,)):
            return o.item()
        if isinstance(o, (datetime, date, pd.Timestamp)):
            return o.isoformat()
        if isinstance(o, Decimal):
            return float(o)
        return str(o)

    def scrub(o):
        if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
            return None
        if isinstance(o, dict):
            return {k: scrub(x) for k, x in o.items()}
        if isinstance(o, (list, tuple)):
            return [scrub(x) for x in o]
        return o

    return json.dumps(scrub(obj), default=default)


def upsert_rows(
    conn: Connection,
    table: str,
    rows: Sequence[dict[str, Any]],
    conflict_cols: Sequence[str],
    update_cols: Optional[Iterable[str]] = None,
    page_size: int = 1000,
) -> int:
    """insert rows, update `update_cols` on conflict (default: every non-key column)."""

    if not rows:
        return 0

    cols = list(rows[0].keys())
    key_cols = list(conflict_cols)

    # collapse duplicates inside the batch
    deduped: dict[tuple, dict] = {}
    for r in rows:
        deduped[tuple(r.get(c) for c in key_cols)] = r
    batch = list(deduped.values())

    update = list(update_cols) if update_cols is not None else [c for c in cols if c not in key_cols]

    col_sql = ", ".join(_ident(c) for c in cols)
    conflict_sql = ", ".join(_ident(c) for c in key_cols)

    if update:
        set_sql = ", ".join(f"{_ident(c)} = EXCLUDED.{_ident(c)}" for c in update)
        action = f"DO UPDATE SET {set_sql}"
    else:
        action = "DO NOTHING"

    sql = f"INSERT INTO {_ident(table)} ({col_sql}) VALUES %s ON CONFLICT ({conflict_sql}) {action}"

    values = [tuple(clean_value(r.get(c)) for c in cols) for r in batch]

    cur = conn.connection.cursor()
    try:
        execute_values(cur, sql, values, page_size=page_size)
    finally:
        cur.close()

    return len(batch)


def upsert_df(
    conn: Connection,
    table: str,
    df: pd.DataFrame,
    conflict_cols: Sequence[str],
    update_cols: Optional[Iterable[str]] = None,
    page_size: int = 1000,
) -> int:
    if df is None or df.empty:
        return 0
    return upsert_rows(conn, table, df.to_dict("records"), conflict_cols, update_cols, page_size)
