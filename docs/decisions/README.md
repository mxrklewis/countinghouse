# Architecture Decision Records

One file per decision. To reverse one, add a new ADR that supersedes it and update the status here. Small corrections that follow a decision
go in an "Update" section at the bottom of that ADR, with a date or a reason.

| # | Decision | Status |
|---|---|---|
| [0001](0001-stripe-only-scope.md) | Stripe-only scope | Accepted |
| [0002](0002-postgresql-only-drop-duckdb.md) | PostgreSQL only (drop DuckDB) | Accepted |
| [0003](0003-load-once-calculate-in-memory.md) | Load once, calculate in memory | Accepted |
| [0004](0004-stripe-ids-as-text-keys-pii-encrypted.md) | Stripe ids as text keys, personal data encrypted | Accepted |
| [0005](0005-multi-tenancy-with-row-level-security.md) | Many tenants, kept apart by row level security | Accepted |
| [0006](0006-no-oauth-vault-restricted-keys-and-connect-heade.md) | No OAuth vault: restricted keys and the Connect header | Accepted |
| [0007](0007-rules-are-the-baseline-models-earn-activation.md) | Rules are the baseline; models earn activation | Deferred (no ML in this version) |
| [0008](0008-accounts-derived-from-stripe-revenue-never-depen.md) | Accounts come from Stripe; revenue never depends on matching | Accepted |
| [0009](0009-incremental-ingestion-refresh-small-tables-lookb.md) | Incremental ingestion: refresh the small resources, lookback and events for the big ones | Accepted |
| [0010](0010-point-in-time-views-are-reconstructed-approximat.md) | A past day is rebuilt, and the rebuild is approximate | Accepted |
| [0011](0011-alert-rules-in-yaml-with-a-safe-expression-evalu.md) | Alert rules in YAML with a safe expression evaluator | Superseded by 0013 |
| [0012](0012-pipelines-are-plain-python-prefect-is-a-thin-wra.md) | Pipelines are plain Python; Prefect is a thin wrapper | Accepted |
| [0013](0013-alert-rules-are-plain-python.md) | Alert rules are plain Python | Accepted |
