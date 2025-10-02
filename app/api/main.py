from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.routers import accounts, connections, health, models, operations, reporting
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.session import dispose_engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    get_logger("api").info("startup", version=__version__, env=get_settings().APP_ENV)
    yield
    dispose_engine()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=s.APP_NAME, version=__version__, lifespan=lifespan,
                  docs_url=None if s.is_production else "/docs", redoc_url=None)

    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_methods=["*"], allow_headers=["*"])

    app.include_router(health.router)
    app.include_router(connections.router)
    app.include_router(operations.router)
    app.include_router(reporting.router)
    app.include_router(models.router)
    app.include_router(accounts.router)
    return app


app = create_app()
