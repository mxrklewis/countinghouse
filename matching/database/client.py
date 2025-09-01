import requests
import logging


from typing import Any, Dict, List, Optional
from contextlib import contextmanager


logger = logging.getLogger('matching.database-client')




class DuckDBClient:
    """
    HTTP client for DuckDB API endpoint

    Executes SQL queries via POST requests
    """
    
    def __init__(self, endpoint_url: str, api_key: Optional[str] = None):
        """
        Initialize DuckDB HTTP client.
        
        Args:
            DuckDB API endpoint
            Optional API key for authentication
        """

        self.endpoint_url = endpoint_url
        self.api_key = api_key
        self.session = requests.Session()
        
        if api_key:
            self.session.headers.update({"Authorization": f"Bearer {api_key}"})
    

    
    def execute(self, sql: str, params: Optional[Dict[str, Any]] = None) -> List[Dict]:
        """
        Execute SQL query against DuckDB API.
        
        Args:
            sql: SQL query string
            params: Optional parameter substitution dict
        
        Raises:
            Exception: If query fails
        """
        try:
            # prepare request payload
            payload = {"sql": sql}
            
            if params:
                # parameter substitution (DuckDB uses $1, $2, etc.)
                payload["params"] = params
            

            # execute request
            response = self.session.post(
                self.endpoint_url,
                json=payload,
                timeout=300  # 5 minute timeout for large queries
            )
            
            
            # check HTTP status
            response.raise_for_status()
            

            # parse response
            data = response.json()
            

            # handle our API's response format
            if not data.get("success", False):
                # error response
                detail = data.get("detail", {})
                error_msg = detail.get("error", str(data))
                
                raise Exception(f"DuckDB API error: {error_msg}")
            

            # success - return data
            return data.get("data", []) or []
        

        except requests.exceptions.HTTPError as e:

            # handle HTTP errors 
            try:
                error_data = e.response.json()
                error_msg = error_data.get("detail", str(e))
            
            except:
                error_msg = str(e)
            
            logger.error(f"DuckDB query failed: {error_msg}")
            logger.error(f"SQL: {sql}")
            
            raise
        

        except requests.exceptions.RequestException as e:
            logger.error(f"DuckDB query failed: {e}")
            logger.error(f"SQL: {sql}")
            
            raise
    


    
    def execute_many(self, sql: str, params_list: List[Dict[str, Any]]) -> int:
        """
        Execute query multiple times with different parameters.
        
        Args:
            sql: SQL query string
            params_list: List of parameter dicts
        
        Returns:
            Number of rows affected
        """

        affected = 0

        for params in params_list:
            # For INSERT/UPDATE/DELETE, our API returns rows_affected
            payload = {"sql": sql, "params": params}
            
            response = self.session.post(self.endpoint_url, json=payload, timeout=300)
            
            data = response.json()
            
            if data.get("success"):
                affected += data.get("rows_affected", 0)
        
        return affected
    
    


    def fetchone(self, sql: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict]:
        """
        Execute query and return first row.
        
        Args:
            sql: SQL query string
            params: Optional parameters
        
        Returns:
            First row dict or None
        """
        results = self.execute(sql, params)
       
        return results[0] if results and len(results) > 0 else None
    


    
    def fetchall(self, sql: str, params: Optional[Dict[str, Any]] = None) -> List[Dict]:
        """
        Execute query and return all rows.
        
        Args:
            sql: SQL query string
            params: Optional parameters
        
        Returns:
            List of row dicts
        """
        return self.execute(sql, params)
    


    
    def commit(self):
        """
        No-op for compatibility with SQLAlchemy-style code.
        DuckDB API handles transactions automatically.
        """
        pass
    


    
    def rollback(self):
        """
        No-op for compatibility.
        """
        pass





@contextmanager

def get_duckdb_session(endpoint_url: str, api_key: Optional[str] = None):
    """
    Context manager for DuckDB sessions.
    
    Usage:
        with get_duckdb_session(url, key) as db:
            result = db.execute("SELECT * FROM contacts")
    """
    
    client = DuckDBClient(endpoint_url, api_key)
    
    try:
        yield client
    
    finally:
        # cleanup if needed
        pass