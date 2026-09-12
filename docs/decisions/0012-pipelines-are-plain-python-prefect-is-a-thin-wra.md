# ADR-0012: Pipelines are plain Python; Prefect is a thin wrapper

- Status: Accepted
- Date: 2026-10-27

## Context
Business logic buried inside orchestrator tasks is hard to test, and hard to run from the API or a script.

## Decision
`pipelines/` holds all the behaviour, and tests, the API (as background tasks) and Prefect flows all call it. `orchestration/flows.py` only adds retries and scheduling.
The order of the steps for a day lives in `pipelines/main.py` (`run_daily`), so the API, scripts, tests and the scheduler all run the same code.
The other pipelines are `pipelines/ingestion.py` (Stripe to Postgres), `pipelines/analysis.py` (calculate and save the snapshots) and `pipelines/alerting.py` (alerts).

## Consequences
+ The same behaviour from the API, a script, the tests and the scheduler.
+ The orchestrator could be swapped without touching the logic.
- `daily_flow` is tested, but `master_daily_flow` and the schedule (`orchestration/serve.py`) have not been run. Run one end to end before relying on the schedule.
- API background tasks run inside the API process. Long jobs belong on a worker once volumes grow.

## Alternatives considered
- *Logic inside the orchestrator*: ties the tests and the behaviour to the orchestrator.
