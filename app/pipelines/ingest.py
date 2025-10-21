"""
Ingestion pipeline: stripe api -> postgres (raw + typed tables).

per object type:
  1. work out the read window (full / incremental + lookback)
  2. stream objects page by page, load in chunks (one short transaction each)
  3. catch up on older objects that changed (events api)
  4. only then move the cursor forward
"""

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from app.core.config import get_config
from app.core.crypto import get_crypto
from app.core.dates import chunked
from app.core.logging import get_logger
from app.db.session import fetch_all, tenant_tx
from app.ingestion import extractors as X
from app.ingestion.client import ConnectionError_, client_for_connection
from app.ingestion.fx import load_fx_converter
from app.ingestion.loaders import load_chunk
from app.ingestion.state import get_state, save_state
from app.ingestion.transforms import TransformContext

logger = get_logger("ingest")


class IngestionError(RuntimeError):
    def __init__(self, message: str, summary: dict):
        super().__init__(message)
        self.summary = summary


def _active_connection(tenant_id: UUID) -> dict:
    with tenant_tx(tenant_id) as conn:
        rows = fetch_all(
            conn,
            "SELECT * FROM stripe_connections WHERE tenant_id = :t AND status = 'active' ORDER BY created_at LIMIT 1",
            {"t": tenant_id},
        )
    if not rows:
        raise ConnectionError_("tenant has no active stripe connection")
    return rows[0]


def build_context(tenant_id: UUID, cfg: dict) -> TransformContext:
    with tenant_tx(tenant_id) as conn:
        fx = load_fx_converter(conn, cfg)
    return TransformContext(
        tenant_id=tenant_id,
        crypto=get_crypto(),
        fx=fx,
        metadata_keys=cfg["ingestion"].get("metadata_keys", []),
    )


def _window_start(object_type: str, state: Optional[dict], cfg: dict, now: datetime, full: bool) -> Optional[int]:
    """unix seconds for created >= ..., or None = read everything."""
    ing = cfg["ingestion"]

    if full or object_type in ing.get("full_refresh", []) or not state or state.get("cursor_created") is None:
        backfill = ing.get("backfill_from")
        if object_type in ing.get("full_refresh", []) and not full:
            return None
        if backfill:
            return int(datetime.fromisoformat(str(backfill)).replace(tzinfo=timezone.utc).timestamp())
        return None

    lookback = timedelta(days=ing.get("lookback_days", {}).get(object_type, 14))
    start = datetime.fromtimestamp(state["cursor_created"], tz=timezone.utc) - lookback \
        - timedelta(seconds=ing.get("overlap_seconds", 3600))
    return int(start.timestamp())


def sync_object(
    tenant_id: UUID,
    object_type: str,
    *,
    client: Any = None,
    cfg: Optional[dict] = None,
    ctx: Optional[TransformContext] = None,
    full: bool = False,
    now: Optional[datetime] = None,
) -> dict:
    cfg = cfg or get_config()
    now = now or datetime.now(timezone.utc)
    ing = cfg["ingestion"]
    spec = X.SPECS[object_type]
    client = client or client_for_connection(_active_connection(tenant_id))
    ctx = ctx or build_context(tenant_id, cfg)

    started = time.monotonic()
    with tenant_tx(tenant_id) as conn:
        state = get_state(conn, tenant_id, object_type)

    created_gte = _window_start(object_type, state, cfg, now, full)
    include_expand = bool(ing.get("expand_balance_transaction", True))
    loaded = 0
    seen: set[str] = set()

    try:
        buffer: list[dict] = []

        def flush() -> int:
            nonlocal buffer
            if not buffer:
                return 0
            with tenant_tx(tenant_id) as conn:
                n = load_chunk(conn, object_type, buffer, ctx)
            buffer = []
            return n

        for obj in X.iter_objects(client, spec, created_gte=created_gte,
                                  page_size=ing.get("page_size", 100), include_expand=include_expand):
            seen.add(obj["id"])
            buffer.append(obj)
            if len(buffer) >= ing.get("chunk_size", 500):
                loaded += flush()
        loaded += flush()

        # older objects that changed since the last run (refunds, disputes, late payments)
        refetched = 0
        events_cursor = int(now.timestamp())
        if ing.get("use_events", True) and spec.event_types and state and state.get("events_cursor"):
            floor = int((now - timedelta(days=ing.get("events_lookback_days", 29))).timestamp())
            since = max(int(state["events_cursor"]) - ing.get("overlap_seconds", 3600), floor)
            ids = sorted(X.touched_ids(client, spec, since=since) - seen)
            for part in chunked(ids, ing.get("chunk_size", 500)):
                objs = list(X.fetch_by_ids(client, spec, part, include_expand=include_expand))
                with tenant_tx(tenant_id) as conn:
                    refetched += load_chunk(conn, object_type, objs, ctx)

        with tenant_tx(tenant_id) as conn:
            save_state(conn, tenant_id, object_type, status="success",
                       cursor_created=int(now.timestamp()), events_cursor=events_cursor,
                       rows_loaded=loaded + refetched)

    except Exception as exc:
        logger.error("sync_failed", object_type=object_type, error=repr(exc))
        with tenant_tx(tenant_id) as conn:
            save_state(conn, tenant_id, object_type, status="failed", error=repr(exc)[:1000], rows_loaded=loaded)
        raise

    result = {"object_type": object_type, "loaded": loaded, "refetched": refetched,
              "seconds": round(time.monotonic() - started, 2)}
    logger.info("sync_done", **result)
    return result


def run_ingestion(
    tenant_id: UUID,
    *,
    objects: Optional[list[str]] = None,
    full: bool = False,
    client: Any = None,
    now: Optional[datetime] = None,
) -> dict:
    """sync every configured object. one failing object does not stop the others."""
    cfg = get_config()
    objs = objects or cfg["ingestion"]["objects"]
    client = client or client_for_connection(_active_connection(tenant_id))
    ctx = build_context(tenant_id, cfg)

    results, failures = [], []
    for name in objs:
        try:
            results.append(sync_object(tenant_id, name, client=client, cfg=cfg, ctx=ctx, full=full, now=now))
        except Exception as exc:      # noqa: BLE001
            failures.append({"object_type": name, "error": repr(exc)})

    summary = {"results": results, "failures": failures}

    if failures:
        raise IngestionError(f"{len(failures)} object type(s) failed to sync", summary)

    _touch_connection(tenant_id)
    return summary


def _touch_connection(tenant_id: UUID) -> None:
    from sqlalchemy import text

    with tenant_tx(tenant_id) as conn:
        conn.execute(
            text("UPDATE stripe_connections SET last_synced_at = :n WHERE tenant_id = :t"),
            {"n": datetime.now(timezone.utc), "t": tenant_id},
        )
