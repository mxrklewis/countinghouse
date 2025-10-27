# ADR-0011: Alert rules in yaml with a safe expression evaluator

- Status: Accepted


## Context
Non-developers should be able to tune alerts, and a rules language must not allow code execution.

## Decision
Rules live in `config/alerts.yaml` / `insights.yaml`. Conditions are parsed with `ast` and evaluated by an allow-list walker (no `eval`, no calls,
no attribute access). Nulls make comparisons false. Templates render through a formatter that never raises (`n/a` for missing values). Alerts carry no PII.

## Consequences
+ Add or tune an alert without a deploy of code.
+ Injection-safe by construction (tested with hostile expressions).
- A small expression language to document and maintain; a typo fails at the next alert run (covered by tests that compile all shipped rules).

## Alternatives considered
- *Python rules in code*: flexible but needs a developer and a deploy for every tweak.
- *`eval` with restricted globals*: not safe.
