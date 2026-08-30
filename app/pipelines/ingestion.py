"""
Ingestion pipeline: stripe api -> postgres

Per resource:
  1. work out the read window (full / incremental + lookback)
  2. stream objects page by page, load in chunks (one short transaction each)
  3. catch up on older objects that changed (events api)
  4. only then move the cursor forward

"""

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import text

from app.core.config import get_config
from app.core.crypto import get_crypto
from app.core.dates import chunked
from app.core.logging import get_logger
from app.db.helpers import fetch_all
from app.db.session import tenant_tx
from app.ingestion import extractors as Extractor
from app.ingestion.client import StripeConnectionError, get_stripe_for_tenant
from app.ingestion.fx import load_fx_converter
from app.ingestion.loaders import load_batch
from app.ingestion.state import get_sync_state, save_sync_state
from app.ingestion.transforms import TransformContext



log = get_logger('ingest')



@dataclass(frozen=True)

class IngestionSettings:
    """
    The ingestion section of the yaml ingestion_config (with defaults)
    """
    resources: list = field(default_factory=list)
    full_refresh: list = field(default_factory=list)
    lookback_days: dict = field(default_factory=dict)
    metadata_keys: list = field(default_factory=list)
    backfill_from: Optional[str] = None
    page_size: int = 100
    chunk_size: int = 500
    overlap_seconds: int = 3600
    use_events: bool = True
    events_lookback_days: int = 29
    max_changed_ids: int = 5000


    @classmethod
    def get_from_config(
        cls, 
        *config_names: str

    ) -> 'IngestionSettings':
        
        # unknown yaml keys raise TypeError on purpose, so typos fail loudly
        return cls(**get_config(*config_names)['ingestion'])




class IngestionError(RuntimeError):
    """
    Raised when one or more resource types fail to sync.
    """
    def __init__(
        self, 
        message: str, 
        summary: dict

    ):
        
        self.summary = summary
        super().__init__(message)





# grab an Active Connection row from `stripe_connections`

def _retrieve_connection(tenant_id: UUID) -> dict:
    with tenant_tx(tenant_id) as conn:    
        rows = fetch_all(
            conn,
            """
                SELECT * 
                FROM stripe_connections 
                WHERE 
                    tenant_id = :t 
                    AND status = 'active' 
                ORDER BY created_at 
                LIMIT 1
            """,
            
            {'t': tenant_id},
        )
    
    if not rows:
        raise StripeConnectionError('tenant has no active stripe connection')
    
    return rows[0]



# build transform context for each tenant

def build_transform_context(
    tenant_id: UUID, 
    ingestion_config: IngestionSettings

) -> TransformContext:
    
    with tenant_tx(tenant_id) as conn:
        fx = load_fx_converter(conn)
    
    return TransformContext(
        tenant_id=tenant_id,
        crypto=get_crypto(),
        fx=fx,
        metadata_keys=ingestion_config.metadata_keys,
    )





def _to_unix(iso_date: Optional[str]):
    if not iso_date:
        return None
    
    return int(datetime.fromisoformat(str(iso_date)).replace(tzinfo=timezone.utc).timestamp())


def _created_since(
    resource_name: str, 
    state: Optional[dict], 
    ingestion_config: IngestionSettings, 
    full: bool

):
    
    """
    Where to start reading from Stripe, as unix seconds (None = read everything).

    1. full_refresh types    -> None, re-read everything every run
    2. first run / full=True -> backfill_from date, or None if not configured
    3. otherwise             -> last cursor, minus lookback and overlap, so recent
                                objects that changed after creation get re-read
    """
    
    if resource_name in ingestion_config.full_refresh and not full:
        return None
    
    cursor = (state or {}).get('cursor_created')
    
    if full or cursor is None:
        return _to_unix(ingestion_config.backfill_from)
    
    
    lookback = ingestion_config.lookback_days.get(resource_name, 14) * 86400
    
    return int(cursor - lookback - ingestion_config.overlap_seconds)




# run ingestion and sync of a single Object

def run_object_sync(
    tenant_id: UUID, 
    resource_name: str, 
    *, 
    client: Any = None, 
    ingestion_config: IngestionSettings, 
    transform_ctx: TransformContext, 
    full: bool = False, 
    now: datetime

):
    
    def load_to_db(objs: list[dict]):
        with tenant_tx(tenant_id) as conn:
            return load_batch(conn, resource_name, objs, transform_ctx)
    
    
    now_unix = int(now.timestamp())
    stripe_type = Extractor.STRIPE_RESOURCES[resource_name]
    
    
    # start
    
    started = time.monotonic()
    with tenant_tx(tenant_id) as conn:
        state = get_sync_state(conn, tenant_id, resource_name)
    
    
    new_rows = changed_rows = 0
    seen_ids: set[str] = set()
    
    try:
        # 1. new objects
        stream = Extractor.get_stripe_objects(
                        client, 
                        stripe_type, 
                        page_size=ingestion_config.page_size,
                        created_gte=_created_since(
                            resource_name, 
                            state, 
                            ingestion_config, 
                            full
                        )
        )
        
        for batch in chunked(stream, ingestion_config.chunk_size):
            seen_ids.update(obj['id'] for obj in batch)
            new_rows += load_to_db(batch)
        
        
        # 2. older objects that changed (refunds, disputes, late payments)
        last_event = (state or {}).get('events_cursor')
        
        if ingestion_config.use_events and stripe_type.event_types and last_event:
            floor = now_unix - ingestion_config.events_lookback_days * 86400
            
            changed_ids = sorted(Extractor.get_changed_objects(
                                    client, 
                                    stripe_type, 
                                    skip=seen_ids, 
                                    max_ids=ingestion_config.max_changed_ids,
                                    since=max(int(last_event) - ingestion_config.overlap_seconds, floor)
                                ))
            
            for ids in chunked(changed_ids, ingestion_config.chunk_size):
                changed_rows += load_to_db(
                                    list(Extractor.fetch_by_ids(client, stripe_type, ids))
                                )
        
        
        # 3. only now move the cursors forward
        with tenant_tx(tenant_id) as conn:
            save_sync_state(
                    conn, tenant_id, resource_name, 
                    status='success',
                    cursor_created=now_unix, 
                    events_cursor=now_unix,
                    rows_loaded=new_rows + changed_rows
            )
    
    
    except Exception as exc:
        log.error('sync_failed', 
                  resource=resource_name, 
                  error=repr(exc))
        
        with tenant_tx(tenant_id) as conn:
            save_sync_state(
                    conn, tenant_id, resource_name, 
                    status='failed',
                    error=repr(exc)[:1000], 
                    rows_loaded=new_rows
            )
        raise
    
    
    result = {
        'resource': resource_name, 
        'loaded': new_rows, 
        'refetched': changed_rows,
        'seconds': round(time.monotonic() - started, 2)
    }
    
    log.info('sync_done', **result)
    return result






# run FULL ingestion (for all resource types [customers, subscriptions etc])

def _stripe_client(tenant_id: UUID):
    return get_stripe_for_tenant(
        _retrieve_connection(tenant_id)
    )


def run_ingestion(
    tenant_id: UUID,
    *,
    resources: Optional[list[str]] = None,
    full: bool = False,
    client: Any = None,
    now: Optional[datetime] = None,

) -> dict:
    
    """
    Sync every configured resource type 
        - customers, charges, invoices, subscriptions, subscription_items

    One failure doesn't stop the others.
    """
    
    config = IngestionSettings.get_from_config()    # ingestion_config
    
    resources = resources or config.resources
    now = now or datetime.now(timezone.utc)
    
    client = client or _stripe_client(tenant_id)
    transform_ctx = build_transform_context(tenant_id, config)
    
    
    results, failures = [], []
    
    for resource in resources:
        try:
            results.append(
                run_object_sync(
                    tenant_id, 
                    resource_name=resource, 
                    client=client, 
                    ingestion_config=config,
                    transform_ctx=transform_ctx, 
                    full=full, 
                    now=now
                ))
            
        except Exception as exc:  # noqa: BLE001
            failures.append({
                'resource': resource, 
                'error': repr(exc)
            })
    
    
    summary = {'results': results, 'failures': failures}
    
    if failures:
        raise IngestionError(f'{len(failures)} resource(s) failed to sync', summary)
    
    with tenant_tx(tenant_id) as conn:
        conn.execute(
            text("""
                UPDATE stripe_connections 
                SET 
                    last_synced_at = :now 
                WHERE tenant_id = :tenant_id
            """),
            
            {'now': now, 'tenant_id': tenant_id},
        )
    
    return summary
