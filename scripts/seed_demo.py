"""python scripts/seed_demo.py  ->  creates a demo tenant from simulated stripe data (no stripe account needed)."""
from datetime import date, timedelta

from app.core.logging import configure_logging
from app.dev.demo import create_tenant, seed_demo

if __name__ == '__main__':
    configure_logging()
    tid = create_tenant('demo')
    end = date(2026, 10, 26)
    seed_demo(tid, n_customers=400, end=end, snapshot_from=end - timedelta(days=240))
    print('demo tenant id:', tid, '(send it as the X-Tenant-ID header)')
