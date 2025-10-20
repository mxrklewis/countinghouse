"""
Serve the schedules:   python -m stripe_intel.orchestration.serve

daily        03:00 UTC  every tenant: ingest -> accounts -> snapshots -> alerts
retrain      Sunday 04:00 UTC is left to you: add a train_flow deployment per tenant when you have history
"""

from prefect import serve

from app.core.logging import configure_logging
from app.orchestration.flows import all_tenants_daily_flow


def main() -> None:
    configure_logging()
    serve(all_tenants_daily_flow.to_deployment(name="daily-all-tenants", cron="0 3 * * *"))


if __name__ == "__main__":
    main()
