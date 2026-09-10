# ADR-0002: PostgreSQL only (drop DuckDB)

- Status: Accepted
- Date: 2026-10-27

## Context
DuckDB sat behind an HTTP client, used for matching and for DuckDB-style SQL (ATTACH, macros) during ingestion. That meant two engines,
an extra service to run, and SQL that could not run on the production Postgres.

## Decision
Postgres is the only datastore. The flow is: ingest into Postgres, load into memory with pandas (the Business History), calculate, write back (ADR-0003).

## Consequences
+ One engine to run, back up and secure. Row level security applies everywhere.
+ A simple local setup: one container.
- No in-database analytics. Heavy calculations run in Python memory, which is fine at the target size (see ADR-0003).

## Alternatives considered
- *Keep DuckDB for analytics*: faster ad-hoc scans, but a second system and two copies of the schema.
- *Write every metric as Postgres SQL*: turned down. Rebuilding a past day and scoring customers are much easier to write and test in pandas.
