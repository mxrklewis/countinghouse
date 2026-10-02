"""
StripeInsights Script: Re-read everything from Stripe for one tenant
Used when a sync stops with "too many changes".

    python scripts/full_ingest.py <tenant_id> [charges invoices ...]     (no names = every resource)
"""

import sys
from uuid import UUID

from app.core.logging import configure_logging
from app.pipelines.ingestion import run_ingestion


if __name__ == '__main__':
    configure_logging()

    resources = sys.argv[2:] or None
    print(
        run_ingestion(
            UUID(sys.argv[1]), 
            resources=resources, 
            full=True
        )
    )
