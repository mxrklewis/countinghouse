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




