"""
StripeInsights: Bulk upserts (for postgres) that understand pandas / numpy values.
"""

import json
import math
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable, Optional, Sequence

import numpy as np
import pandas as pd

from psycopg.types.json import Json, Jsonb
from sqlalchemy import Connection



def serialize(o):
    """
    Recursively convert objects to JSON-serializable types
    """ 
    if isinstance(o, dict):
        return {k: serialize(v) for k, v in o.items()}   
    if isinstance(o, (list, tuple)):
        return [serialize(v) for v in o]
    if isinstance(o, np.generic):
        o = o.item() 
    if isinstance(o, float) and not math.isfinite(o):
        return None
    if isinstance(o, (datetime, date)):   # pd.Timestamp is a datetime too
        return o.isoformat()
    if isinstance(o, Decimal):
        return float(o)
    
    return o



def json_dumps(obj: Any) -> str:
    """
    Convert a Python object to a JSON string.
    """
    return json.dumps(
        serialize(obj), 
        default=str
    )




def clean_value(v: Any) -> Any:
    """
    Clean a single value (handles Numpy, Pandas) for insertion into the database.
    """
    if v is None or v is pd.NaT or v is pd.NA:
        return None
    
    if isinstance(v, (dict, list)):
        return Json(v, dumps=json_dumps)
    if isinstance(v, np.generic):
        v = v.item() 
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, pd.Timestamp):
        return v.to_pydatetime()
    
    return v




def upsert_rows(
    conn: Connection,
    table: str,
    rows: Sequence[dict[str, Any]],
    conflict_cols: Sequence[str],
    update_cols: Optional[Iterable[str]] = None,
    page_size: int = 1000,

) -> int:
      
    """
    Insert rows
    
    on conflict update `update_cols` (default: every non-key column)
    Returns rows written.
    """
    
    if not rows:
        return 0
    
    quote = conn.dialect.identifier_preparer.quote  # makes a table or column name safe to put in SQL
    
    
    columns = list(rows[0])
    keys = list(conflict_cols)
    updates = list(update_cols) if update_cols is not None else [c for c in columns if c not in keys]
    
    unique_rows = list({tuple(r.get(k) for k in keys): r for r in rows}.values())     # last row wins for duplicate keys
    
    
    if updates:
        on_conflict = 'DO UPDATE SET ' + ', '.join(f'{quote(c)} = EXCLUDED.{quote(c)}' for c in updates)
    
    else:
        on_conflict = 'DO NOTHING'
    
    
    placeholders = ', '.join(['%s'] * len(columns))

    sql = (
        f"INSERT INTO {quote(table)} ({', '.join(quote(c) for c in columns)}) "
        f"VALUES ({placeholders}) "
        f"ON CONFLICT ({', '.join(quote(k) for k in keys)}) {on_conflict}"
    )
    
    values = [
        tuple(clean_value(r.get(c)) for c in columns) 
        for r in unique_rows
    ]
    
    
    with conn.connection.cursor() as cursor:
        cursor.executemany(
            sql, 
            values
        )
    
    return len(unique_rows)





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
    
    return upsert_rows(conn, table, 
        df.to_dict('records'), 
        conflict_cols, 
        update_cols, 
        page_size
    )
