import os

from typing import Generator

from matching.database.client import DuckDBClient, get_duckdb_session


# duckdb api configuration (using pydantic)
DUCKDB_ENDPOINT = os.getenv("DUCKDB_ENDPOINT", "http://processor:8000/database")
DUCKDB_API_KEY = os.getenv("DUCKDB_API_KEY", None)



def get_db() -> Generator[DuckDBClient, None, None]:
    """
    Dependency for FastAPI endpoints.
    Provides DuckDB client session.
    """
    with get_duckdb_session(DUCKDB_ENDPOINT, DUCKDB_API_KEY) as session:
        yield session




# for backward compatibility with existing code
def get_session():
    """
    Returns DuckDB client for non-FastAPI code.
    """
    return DuckDBClient(DUCKDB_ENDPOINT, DUCKDB_API_KEY)