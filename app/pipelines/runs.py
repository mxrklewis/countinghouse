"""pipeline_runs bookkeeping: every execution leaves a row (status, params, summary, error)."""

import json
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional
from uuid import UUID

from sqlalchemy import text

from app.db.bulk import _json_dumps
from app.db.session import tenant_tx


def start_run(tenant_id: UUID, kind: str, params: Optional[dict] = None) -> UUID:
    with tenant_tx(tenant_id) as conn:
        row = conn.execute(
            text("INSERT INTO pipeline_runs (tenant_id, kind, params) VALUES (:t, :k, CAST(:p AS jsonb)) RETURNING id"),
            {"t": tenant_id, "k": kind, "p": _json_dumps(params or {})},
        ).first()
    return row[0]


def finish_run(tenant_id: UUID, run_id: UUID, *, status: str, summary: Any = None, error: Optional[str] = None) -> None:
    with tenant_tx(tenant_id) as conn:
        conn.execute(
            text(
                """UPDATE pipeline_runs SET status = :s, finished_at = :f, summary = CAST(:sum AS jsonb), error = :e
                   WHERE id = :id"""
            ),
            {"s": status, "f": datetime.now(timezone.utc), "sum": _json_dumps(summary) if summary is not None else None,
             "e": error, "id": run_id},
        )


@contextmanager
def tracked_run(tenant_id: UUID, kind: str, params: Optional[dict] = None) -> Iterator[dict]:
    """
        with tracked_run(tenant, "daily", {...}) as run:
            run["summary"] = do_work()
    """
    run_id = start_run(tenant_id, kind, params)
    run: dict[str, Any] = {"id": run_id, "summary": None}
    try:
        yield run
    except Exception as exc:
        finish_run(tenant_id, run_id, status="failed", summary=run.get("summary"),
                   error=f"{exc!r}\n{traceback.format_exc(limit=5)}"[:4000])
        raise
    else:
        finish_run(tenant_id, run_id, status="success", summary=run.get("summary"))


def run_existing(tenant_id: UUID, run_id: UUID, fn) -> None:
    """execute fn() for a run row that was created up front (used by the api's background tasks)."""
    try:
        summary = fn()
    except Exception as exc:     # noqa: BLE001
        summary = getattr(exc, "summary", None)
        finish_run(tenant_id, run_id, status="failed", summary=summary,
                   error=f"{exc!r}\n{traceback.format_exc(limit=5)}"[:4000])
    else:
        finish_run(tenant_id, run_id, status="success", summary=summary)
