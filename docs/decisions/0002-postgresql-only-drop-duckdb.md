# ADR-0002: PostgreSQL only (drop DuckDB)

- Status: Accepted

## Context
DuckDB was used behind an HTTP client for matching and for DuckDB-dialect SQL (ATTACH, macros) during ingestion. That meant two
engines, a service to run, and SQL that could not run in production Postgres.

## Decision
Postgres is the only datastore. The flow is: ingest to Postgres, load into memory with pandas, calculate, write back (ADR-0003).

## Consequences
+ One engine to operate, back up and secure; row level security applies everywhere.
+ Simple local setup (one container).
- No DuckDB-style in-database analytics; heavy calculations run in Python memory (acceptable at the target scale, see ADR-0003).

## Alternatives considered
- *Keep DuckDB for analytics*: faster ad-hoc scans, but a second system and duplicated schemas.
- *Postgres-side SQL for every metric*: rejected, point-in-time reconstruction and scoring are much easier to write and test in pandas.
