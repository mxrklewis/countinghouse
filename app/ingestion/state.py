"""sync_state helpers: where did the last successful run stop?"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import Connection, text

from app.db.session import fetch_one


def get_state(conn: Connection, tenant_id: UUID, object_type: str) -> Optional[dict]:
    return fetch_one(
        conn,
        "SELECT * FROM sync_state WHERE tenant_id = :t AND object_type = :o",
        {"t": tenant_id, "o": object_type},
    )


def save_state(
    conn: Connection,
    tenant_id: UUID,
    object_type: str,
    *,
    status: str,
    cursor_created: Optional[int] = None,
    events_cursor: Optional[int] = None,
    rows_loaded: int = 0,
    error: Optional[str] = None,
) -> None:
    """
    on success the cursors move forward; on failure they stay where they were so the next run
    re-reads the same window (loads are idempotent upserts).
    """
    conn.execute(
        text(
            """
            INSERT INTO sync_state (tenant_id, object_type, cursor_created, events_cursor, last_run_at,
                                    last_status, rows_loaded, last_error)
            VALUES (:t, :o, :cc, :ec, :now, :status, :rows, :err)
            ON CONFLICT (tenant_id, object_type) DO UPDATE SET
                cursor_created = COALESCE(EXCLUDED.cursor_created, sync_state.cursor_created),
                events_cursor  = COALESCE(EXCLUDED.events_cursor,  sync_state.events_cursor),
                last_run_at    = EXCLUDED.last_run_at,
                last_status    = EXCLUDED.last_status,
                rows_loaded    = sync_state.rows_loaded + EXCLUDED.rows_loaded,
                last_error     = EXCLUDED.last_error
            """
        ),
        {
            "t": tenant_id, "o": object_type, "cc": cursor_created, "ec": events_cursor,
            "now": datetime.now(timezone.utc), "status": status, "rows": rows_loaded, "err": error,
        },
    )
