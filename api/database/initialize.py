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



