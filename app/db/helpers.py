"""
Counting House: Database Read Helpers

Auto-Format the Results of our Database Queries 
* into: a dataframe, a dict or a list of dicts
"""

from typing import Any, Optional

import pandas as pd
from sqlalchemy import Connection, text



def fetch_df(
    conn: Connection, 
    sql: str, 
    params: Optional[dict[str, Any]] = None 

) -> pd.DataFrame:
    
    result = conn.execute(text(sql), params or {})
    
    return pd.DataFrame(result.fetchall(), columns=list(result.keys()))



def fetch_all(
    conn: Connection, 
    sql: str, 
    params: Optional[dict[str, Any]] = None
    
) -> list[dict]:
    
    result = conn.execute(text(sql), params or {})
    
    return [ dict(row) for row in result.mappings().all()]



def fetch_one(
    conn: Connection, 
    sql: str, 
    params: Optional[dict[str, Any]] = None

) -> Optional[dict]:
    
    row = conn.execute(text(sql), params or {}).mappings().first()
    
    return dict(row) if row else None
