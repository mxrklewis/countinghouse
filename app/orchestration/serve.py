"""
Serve the schedules:   python -m app.orchestration.serve

daily   03:00 UTC every day      
every tenant: ingest -> accounts -> snapshots -> alerts
"""

from prefect import serve

from app.core.logging import configure_logging
from app.orchestration.flows import master_daily_flow


def main():
    configure_logging()
    serve(
        master_daily_flow.to_deployment(
            name='master-daily', 
            cron='0 3 * * *'
        )
    )


if __name__ == '__main__':
    main()
