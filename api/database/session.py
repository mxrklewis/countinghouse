"""
Database session management with connection pooling.
"""
import structlog

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import QueuePool

from api.core.config import settings
from sqlalchemy.ext.declarative import declarative_base


Base = declarative_base()


logger = structlog.get_logger()



# create engine with production-grade connection pooling
engine = create_engine(
    settings.DATABASE_URL,
    poolclass=QueuePool,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_timeout=settings.DB_POOL_TIMEOUT,
    pool_pre_ping=True,  # verify connections before using
    echo=False,  # set to True for SQL query logging
    future=True,
)


# session factory
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)




# event listeners for logging
@event.listens_for(engine, "connect")

def receive_connect(dbapi_conn, connection_record):
    """
    Log database connections.
    """
    logger.debug("database_connection_established")



@event.listens_for(engine, "checkout")

def receive_checkout(dbapi_conn, connection_record, connection_proxy):
    """
    Log connection checkout from pool.
    """
    logger.debug("database_connection_checkout")




def get_db() -> Session:
    """
    FastAPI dependency for database sessions.
    
    Yields:
        Session: SQLAlchemy session
        
    Usage:
        @app.get("/example")
        def example(db: Session = Depends(get_db)):
            ...
    """

    db = SessionLocal()
    
    try:
        yield db
    finally:
        db.close()




def init_db():
    """
    Initialize database tables.
    
    Called on application startup.
    """
    
    try:
        Base.metadata.create_all(bind=engine)
        logger.info("database_initialized")
    
    except Exception as e:
        logger.error("database_init_failed", error=str(e))
        raise