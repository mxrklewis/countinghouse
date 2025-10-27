# Architecture Decision Records

One file per decision. To reverse one, add a new ADR that supersedes it and update the status here.

| # | Decision | Status |
|---|---|---|
| [0001](0001-stripe-only-scope.md) | Stripe-only scope | Accepted |
| [0002](0002-postgresql-only-drop-duckdb.md) | PostgreSQL only (drop DuckDB) | Accepted |
| [0003](0003-load-once-calculate-in-memory.md) | Load once, calculate in memory | Accepted |
| [0004](0004-stripe-ids-as-text-keys-pii-encrypted.md) | Stripe ids as text keys, PII encrypted | Accepted |
| [0005](0005-multi-tenancy-with-row-level-security.md) | Multi-tenancy with row level security | Accepted |
| [0006](0006-no-oauth-vault-restricted-keys-and-connect-heade.md) | No OAuth vault; restricted keys and Connect headers | Accepted |
| [0007](0007-rules-are-the-baseline-models-earn-activation.md) | Rules are the baseline; models earn activation | Accepted |
| [0008](0008-accounts-derived-from-stripe-revenue-never-depen.md) | Accounts derived from Stripe; revenue never depends on matching | Accepted |
| [0009](0009-incremental-ingestion-refresh-small-tables-lookb.md) | Incremental ingestion: refresh small tables, lookback + events for large ones | Accepted |
| [0010](0010-point-in-time-views-are-reconstructed-approximat.md) | Point-in-time views are reconstructed approximately | Accepted |
| [0011](0011-alert-rules-in-yaml-with-a-safe-expression-evalu.md) | Alert rules in yaml with a safe expression evaluator | Accepted |
| [0012](0012-pipelines-are-plain-python-prefect-is-a-thin-wra.md) | Pipelines are plain python; Prefect is a thin wrapper | Accepted |
