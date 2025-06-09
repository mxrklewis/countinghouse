"""
MAIN FILE : INITIALIZE
==========================================================================================
"""
from sqlalchemy import create_engine,text
from sqlalchemy.orm import sessionmaker, declarative_base

import structlog
from typing import Optional, Any, List, Dict

import os
import json
import yaml
from dotenv import load_dotenv

from datetime import date, datetime
from pathlib import Path
from prefect import task
from pydantic import BaseModel

from decimal import Decimal
from uuid import UUID


logger = structlog.get_logger()

load_dotenv()


# url

DATABASE_URL = os.getenv("DATABASE_URL") # Generic placeholder

print(f"Using DB URL: {DATABASE_URL}")  # debugging line




# configuration

engine = create_engine(DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, 
                            autoflush=False,
                            bind=engine
                            )

Base = declarative_base()




# load configuration file from yaml 

def load_config(config_path: str) -> dict:

    path = Path(config_path)

    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")
    
    with open(path, 'r') as f:
        return yaml.safe_load(f)




# execute a query and return results

def execute_query(query: str, params: Optional[dict] = None) -> list:   

    try:
        with engine.connect() as conn:
            result = conn.execute(text(query), params or {})
            return result.fetchall()

    except Exception as e:
        logger.error(f"Query execution failed: {str(e)}")
        logger.error(f"Query: {query}")
        raise





# execute an insert/update query

def execute_insert(query: str, params: Optional[dict] = None) -> None:

    try:
        with engine.connect() as conn:
            conn.execute(text(query), params or {})
            conn.commit()

    except Exception as e:
        logger.error(f"Insert execution failed: {str(e)}")
        logger.error(f"Query: {query}")
        raise



# serialize DICT for json

# serialize 
def serialize_for_json(obj):
    """
    Recursively convert objects to JSON-serializable types.
    Call this before json.dumps() to handle Decimal, datetime, etc.
    """
    if isinstance(obj, Decimal):
        return float(obj)
    elif isinstance(obj, (datetime, date)):
        return obj.isoformat()
    elif isinstance(obj, UUID):
        return str(obj)
    elif isinstance(obj, set):
        return list(obj)
    elif isinstance(obj, bytes):
        return obj.decode('utf-8')
    elif isinstance(obj, dict):
        return {key: serialize_for_json(value) for key, value in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [serialize_for_json(item) for item in obj]
    else:
        return obj



#  DATABASE PERSISTENCE

@task

def save_intelligence_to_database(
    report: Dict[str, Any],
    report_date: date,
    report_type: str
) -> Dict[str, int]:
    
    """
    Save intelligence reports to postgres as JSONB.
    
    Upserts entire JSON reports into intelligence_reports table.
    simple, fast, flexible.
    
    args:
        entity_intelligence: list of entity intelligence reports
        report_date: date of report
        report_type: type of report (default: 'account_intelligence')
    
    returns:
        dict with count of records saved
    """
    
    saved_count = 0
    failed_count = 0
    
    upsert_query = """
        INSERT INTO public.intelligence_reports (
            report_date,
            report_type,
            report_data,
            report_data_enhanced,
            generated_at
        ) 
        
        VALUES (
            :report_date,
            :report_type,
            :report_data,
            :report_data_enhanced,
            :generated_at
        )
        
        ON CONFLICT (report_date, report_type)
        DO UPDATE SET
            report_data = EXCLUDED.report_data,
            report_data_enhanced = EXCLUDED.report_data_enhanced,
            generated_at = EXCLUDED.generated_at,
            updated_date = NOW();
    """
    
    json_report= json.dumps(report)

    try:
        params = {
            'report_date': report_date,
            'report_type': report_type,
            'report_data': json_report,  # convert dict to json string
            'report_data_enhanced': json_report,
            'generated_at': datetime.now()
        }
        
        results = execute_insert(upsert_query, params)  # use insert 
        saved_count += 1
        

    except Exception as e:
        logger.error(f"failed to save {report_type} for {report_date}: {e}")
        failed_count += 1
        
    
    finally: 
        return {
            'saved': saved_count,
            'failed': failed_count
        }
    





@task

def extract_intelligence_from_database(
    report_type: str,
    report_date: Optional[date] = None,
    querying: bool = False 

) -> List[Dict[str, Any]]:
    """
    Extract intelligence reports from postgres database.

    querying - returns jsonb (for querying) or a normal json otherwise (for normal api calls)
    
    returns:
        list of intelligence reports as dictionaries
    
    """
    
    try:

        # default to today if not specified
        if report_date is None:
            report_date = date.today()
        

        # build query dynamically
        query = """
            SELECT 
                id,
                report_date,
                report_type,
                report_data,
                report_data_enhanced,
                generated_at
            FROM public.intelligence_reports
            WHERE report_type = :report_type
              AND report_date = :report_date
        """
        
        params = {
            'report_type': report_type,
            'report_date': report_date
        }
        
        
        query += " ORDER BY id;"
        
        # execute query
        results = execute_query(query, params)
        
        if not results:
            logger.info(f"no reports found for filters: {params}")
            return [], report_date
        

        # parse results
        reports = []

        for row in results:
            report = {
                'id': str(row[0]),
                'report_date': row[1].isoformat() if hasattr(row[1], 'isoformat') else str(row[1]),
                'report_type': row[2],
                'report_data': row[3] if isinstance(row[3], dict) else json.loads(row[3]),
                'report_data_enhanced': row[4] if isinstance(row[4], dict) else json.loads(row[4]),
                'generated_at': row[5].isoformat() if hasattr(row[5], 'isoformat') else str(row[5])
            }
            reports.append(report)
        

        logger.info(f"extracted {len(reports)} reports from database")

        
        for report in reports:
            if querying:
                return report['report_data_enhanced'], report_date
            
            else:
                return report['report_data'], report_date


    except Exception as e:
        logger.error(f"failed to extract from database: {e}")
        return [], report_date
    







def pretty_print(data: Any, indent: int = 4) -> None:
    """
    Pretty print any data structure including Pydantic models, lists, dicts, etc.
    """

    def convert_to_dict(obj: Any) -> Any:
        """Recursively convert Pydantic models to dicts"""
        
        if isinstance(obj, BaseModel):
            return obj.model_dump()
       
        elif isinstance(obj, list):
            return [convert_to_dict(item) for item in obj]
        
        elif isinstance(obj, dict):
            return {key: convert_to_dict(value) for key, value in obj.items()}
       
        else:
            return obj
    

    try:
        converted_data = convert_to_dict(data)
        print(json.dumps(converted_data, indent=indent, default=str))
    
    except Exception as e:
        # fallback: just print the object as-is
        print(f"Could not JSON serialize: {e}")
        print(data)