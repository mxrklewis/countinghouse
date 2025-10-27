# ADR-0012: Pipelines are plain python; Prefect is a thin wrapper

- Status: Accepted


## Context
Business logic buried in orchestrator tasks is hard to test and to run from the API or a script.

## Decision
`pipelines/*` contain all behaviour and are called by tests, the API (background tasks) and Prefect flows. `orchestration/flows.py` adds retries, scheduling
and per-object tasks only. Every run is recorded in `pipeline_runs` regardless of who triggered it.

## Consequences
+ Identical behaviour from API, CLI, tests and scheduler.
+ The orchestrator can be replaced without touching logic.
- The Prefect flows are imported but not yet executed in CI or by the author. Run one end to end before relying on the schedule.
- API background tasks run inside the API process; long jobs would be better on a worker (move to the scheduler/worker when volumes grow).

## Alternatives considered
- *Orchestrator-native logic*: couples tests and behaviour to the orchestrator.
