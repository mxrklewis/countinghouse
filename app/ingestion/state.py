"""
Counting House: Sync State

Where did the last successful run stop ? (avoids a full reread every time)
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import Connection, text

from app.db.helpers import fetch_one



def get_sync_state(
    conn: Connection, 
    tenant_id: UUID, 
    resource: str

):
    
    return fetch_one(conn, 
                    """
                        SELECT * FROM sync_state 
                        WHERE 
                            tenant_id = :t 
                            AND 
                            resource = :o
                    """,
                    
                    {'t': tenant_id, 'o': resource})



def save_sync_state(
    conn: Connection,
    tenant_id: UUID,
    resource: str,
    *,
    status: str,
    cursor_created: Optional[int] = None,
    events_cursor: Optional[int] = None,
    rows_loaded: int = 0,
    error: Optional[str] = None,

) -> None:
    
    """
    On success:
    - the cursors move forward  

    On failure:
    - they stay where they were so the next run re-reads the same window
    """
    
    conn.execute(    
        text("""    
            INSERT INTO sync_state (
                tenant_id, resource, cursor_created, events_cursor, 
                last_run_at, last_status, rows_loaded, last_error
            )

            VALUES (
                :tenant_id, 
                :resource, 
                :cursor_created, 
                :events_cursor, 
                :last_run_at, 
                :last_status, 
                :rows_loaded, 
                :last_error
            )

            ON CONFLICT (tenant_id, resource) 
            DO UPDATE SET
                cursor_created = COALESCE(EXCLUDED.cursor_created, sync_state.cursor_created),
                events_cursor  = COALESCE(EXCLUDED.events_cursor,  sync_state.events_cursor),
                last_run_at    = EXCLUDED.last_run_at,
                last_status    = EXCLUDED.last_status,
                rows_loaded    = sync_state.rows_loaded + EXCLUDED.rows_loaded,
                last_error     = EXCLUDED.last_error
        
        """),
        
        
        # params
        {'tenant_id': tenant_id, 
        'resource': resource, 
        'cursor_created': cursor_created, 
        'events_cursor': events_cursor,
        'last_run_at': datetime.now(timezone.utc), 
        'last_status': status, 
        'rows_loaded': rows_loaded, 
        'last_error': error })
