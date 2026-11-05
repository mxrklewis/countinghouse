"""
StripeInsights: FastAPI main entrypoint
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app import __version__
from app.api.routers import accounts, connections, operations, reporting, webhook
from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.db.session import admin_tx, dispose_engine



log = get_logger('api')


@asynccontextmanager

async def lifespan(app: FastAPI):
    
    configure_logging()
    
    log.info('startup', 
            version=__version__, env=settings.APP_ENV
        )
    
    yield
    
    dispose_engine()



app = FastAPI(
        title = settings.APP_NAME, 
        version = __version__, 
        lifespan = lifespan,
        docs_url = None if settings.is_production else '/docs', 
        redoc_url = None
    )



app.add_middleware(
    CORSMiddleware, 
    allow_origins = settings.cors_origins,  # cors_origin is a function 
    allow_methods=['*'], 
    allow_headers=['*']
)


app.include_router(accounts.router, tags=['accounts'])
app.include_router(connections.router, tags=['connections'])
app.include_router(webhook.router, prefix='/webhook', tags=['webhooks'])
app.include_router(operations.router, prefix='/operations', tags=['operations'])
app.include_router(reporting.router, prefix='/reporting', tags=['reporting'])




@app.get('/')

def root():
    """
    API root endpoint with service information.
    """
    return {
        'service': f'{settings.APP_NAME} API',
        'version': __version__,
        'status': 'operational',
        'start-here': '/docs',
        'health': '/health',
        'readiness-check': '/ready'
    }




@app.get('/health')

def health():
    return {'status': 'ok'}




@app.get('/ready')

def ready():
    try:
        with admin_tx() as conn:
            conn.execute(
                text('SELECT 1')
            )
    
    except Exception:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, 
            'database unavailable'
        )
    
    return {'status': 'ready'}
