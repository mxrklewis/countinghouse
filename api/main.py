"""
FastAPI application entry point.
"""

import time
import uuid
import structlog


from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.core.config import settings
from api.database.session import init_db, engine


# import API routers
from api.routers.reporting import accounts, opportunities, intelligence, revenue
from api.routers import operations



# Configure structured logging
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_log_level,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer() if settings.LOG_FORMAT == "json" 
        else structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()




@asynccontextmanager

async def lifespan(app: FastAPI):
    """
    Application lifespan: startup and shutdown events.
    """

    # startup
    logger.info(
        "application_starting",
        env=settings.APP_ENV,
        public_url=settings.APP_PUBLIC_URL
    )

    # initialize database
    init_db()

    yield

    # shutdown
    logger.info("application_shutting_down")
    engine.dispose()





# create FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    description="Secure Processing Engine for data operations and reporting with optional ML and AI Enhancements",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)




# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.is_development else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)




# request ID and logging middleware
@app.middleware("http")

async def add_request_id_and_logging(request: Request, call_next):
    """
    Add request ID to all requests and log them.
    """

    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    
    # bind request_id to logger context
    logger_ctx = structlog.contextvars.bind_contextvars(
        request_id=request_id,
        method=request.method,
        path=request.url.path,
    )
    

    start_time = time.time()
    
    try:
        response = await call_next(request)
        process_time = (time.time() - start_time) * 1000  # ms
        
        logger.info(
            "request_completed",
            status_code=response.status_code,
            duration_ms=round(process_time, 2)
        )
        
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time"] = str(round(process_time, 2))
        
        return response
    
    except Exception as e:
        logger.error(
            "request_failed",
            error=str(e),
            exc_info=True
        )
        raise




# exception handlers
@app.exception_handler(Exception)

async def global_exception_handler(request: Request, exc: Exception):
    """
    Global exception handler.
    """

    logger.error(
        "unhandled_exception",
        error=str(exc),
        path=request.url.path,
        exc_info=True
    )
    
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "request_id": getattr(request.state, "request_id", None)
        }
    )




# include API routers
app.include_router(operations.router, prefix="/operations", tags=["Operations Engine"])
app.include_router(intelligence.router, prefix="/intelligence", tags=["Intelligence Engine"])
app.include_router(accounts.router, tags=["Reporting: Accounts"])
app.include_router(opportunities.router, tags=["Reporting: Opportunities"])
app.include_router(revenue.router, tags=["Reporting: Revenue"])



@app.get("/")

def root():
    """ Root endpoint. """
    
    return {
        "name": settings.APP_NAME,
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health"
    }