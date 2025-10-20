"""
Prefect flows: thin wrappers (retries, logging, scheduling) around stripe_intel.pipelines.*
no business logic lives here, so the same pipelines also run from the api, a cli or a test.
"""

from datetime import date
from typing import Optional
from uuid import UUID

from prefect import flow, get_run_logger, task
from sqlalchemy import text

from app.accounts.service import build_accounts
from app.core.config import get_config
from app.core.dates import date_range, utc_today
from app.db.session import admin_tx
from app.pipelines import daily
from app.pipelines.ingest import IngestionError, sync_object
from app.pipelines.reporting import generate_alerts
from app.pipelines.snapshots import compute_snapshots

_PIPE = get_config()["pipeline"]
RETRIES, DELAY = _PIPE["retries"], _PIPE["retry_delay_seconds"]


def _d(value: Optional[str]) -> Optional[date]:
    return date.fromisoformat(value) if value else None


# ---- tasks (one per unit that can fail and be retried on its own) -----------------------------

@task(name="ingest-object", retries=RETRIES, retry_delay_seconds=DELAY)
def ingest_object(tenant_id: str, object_type: str, full: bool = False) -> dict:
    return sync_object(UUID(tenant_id), object_type, full=full)


@task(name="build-accounts", retries=1)
def accounts_task(tenant_id: str) -> dict:
    return build_accounts(UUID(tenant_id))


@task(name="compute-snapshots", retries=1, retry_delay_seconds=DELAY)
def snapshots_task(tenant_id: str, dates: list[str], with_cohorts: bool = True) -> dict:
    return compute_snapshots(UUID(tenant_id), [date.fromisoformat(d) for d in dates], with_cohorts=with_cohorts)


@task(name="generate-alerts", retries=1)
def alerts_task(tenant_id: str, calculation_date: str) -> dict:
    return generate_alerts(UUID(tenant_id), date.fromisoformat(calculation_date))


# ---- flows -----------------------------------------------------------------------------------------

@flow(name="daily")
def daily_flow(tenant_id: str, calculation_date: Optional[str] = None, ingest: bool = True) -> dict:
    log = get_run_logger()
    d = _d(calculation_date) or utc_today()
    out: dict = {"date": d.isoformat()}

    if ingest:
        results, failures = [], []
        for obj in get_config()["ingestion"]["objects"]:
            try:
                results.append(ingest_object(tenant_id, obj))
            except Exception as exc:              # noqa: BLE001  one object failing must not block the rest
                log.error(f"ingestion of {obj} failed: {exc!r}")
                failures.append({"object_type": obj, "error": repr(exc)})
        out["ingest"] = {"results": results, "failures": failures}
        if failures:
            raise IngestionError(f"{len(failures)} object(s) failed", out["ingest"])

    out["accounts"] = accounts_task(tenant_id)
    out["snapshots"] = snapshots_task(tenant_id, [d.isoformat()])
    out["alerts"] = alerts_task(tenant_id, d.isoformat())
    return out


@flow(name="backfill")
def backfill_flow(tenant_id: str, start: str, end: str) -> dict:
    dates = [d.isoformat() for d in date_range(date.fromisoformat(start), date.fromisoformat(end))]
    return {"snapshots": snapshots_task(tenant_id, dates), "alerts": alerts_task(tenant_id, end)}


@flow(name="catchup")
def catchup_flow(tenant_id: str, start: Optional[str] = None, end: Optional[str] = None) -> dict:
    return daily.run_catchup(UUID(tenant_id), _d(start), _d(end))


@flow(name="replay")
def replay_flow(tenant_id: str, dates: list[str]) -> dict:
    return daily.run_replay(UUID(tenant_id), [date.fromisoformat(d) for d in dates])


@flow(name="train-churn-model")
def train_flow(tenant_id: str, as_of: Optional[str] = None) -> dict:
    return daily.run_training(UUID(tenant_id), _d(as_of))


@flow(name="daily-all-tenants")
def all_tenants_daily_flow() -> dict:
    """scheduler entry point: one tenant failing never stops the others."""
    log = get_run_logger()
    with admin_tx() as conn:
        tenants = [str(r[0]) for r in conn.execute(text("SELECT id FROM tenants ORDER BY created_at")).fetchall()]

    out: dict = {}
    for t in tenants:
        try:
            out[t] = {"status": "ok", "summary": daily_flow(t)}
        except Exception as exc:                  # noqa: BLE001
            log.error(f"tenant {t} failed: {exc!r}")
            out[t] = {"status": "failed", "error": repr(exc)}
    return out
