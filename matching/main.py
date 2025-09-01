from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import logging


from api.routers import contacts, stripe, deals

from matching.routers.contacts_dir import user_c
from matching.routers.stripe_dir import user_s
from api.routers import duplicates


# configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)




@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager for startup/shutdown events.
    """
    # startup
    logger.info("🚀 Starting Apollo Matching API (DuckDB + Sync)...")
    logger.info("✓ DuckDB HTTP client configured")
    logger.info("✓ Matching engine will initialize on first request")
    
    yield
    
    # shutdown
    logger.info("⏹ Shutting down Apollo Matching API...")
    logger.info("✓ Cleanup complete")




# create fastapi app
app = FastAPI(
    title="Matching API",
    description="Enterprise matching system with active learning",
    version="2.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc"
)




# cors middleware (configure for production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # CHANGE IN PRODUCTION
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)




# register routers
app.include_router(contacts.router, prefix="/matching/contacts", tags=["Matching: Contacts"])
app.include_router(stripe.router, prefix="/matching/stripe", tags=["Matching: Stripe"])

app.include_router(user_c.router, prefix='/frontend/matching/contacts', tags=["Frontend"])
app.include_router(user_s.router, prefix='/frontend/matching/stripe', tags=["Frontend"])
app.include_router(deals.router, prefix='/frontend/matching/deals', tags=["Frontend"])

app.include_router(duplicates.router, prefix='/frontend/duplicates', tags=["Frontend"])

# root endpoint
@app.get("/", tags=["root"])
def root():
    """
    API root endpoint with service information.
    """
    return {
        "service": "Apollo Matching API",
        "version": "2.0.0",
        "database": "DuckDB (HTTP API)",
        "mode": "Sync",
        "status": "operational",
        "docs": "/docs",
        "health": "/api/v1/matching/health"
    }




# health check (no auth required)
@app.get("/health", tags=["root"])

def health():
    """
    Simple health check endpoint (no authentication).
    """
    return {"status": "healthy", "database": "duckdb"}