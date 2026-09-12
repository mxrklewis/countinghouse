# ADR-0011: Alert rules in YAML with a safe expression evaluator

- Status: **Superseded by [ADR-0013](0013-alert-rules-are-plain-python.md)**
- Date: 2026-10-27

## Context
Non-developers should be able to tune alerts, and a rules language must never allow code to run.

## Decision (no longer in force)
Rules lived in `config/alerts.yaml` and `config/insights.yaml`. Conditions were parsed with `ast` and evaluated by a walker that only allowed a short list of operations
(no `eval`, no calls, no attribute access). A missing value made a comparison false. Messages were filled in by a formatter that never failed (`n/a` for missing values).
Alerts carry no personal data.

## What happened
In practice nobody outside the development team edited the YAML, and the mini language (parser, evaluator, formatter) cost more than it saved.
ADR-0013 replaced it with plain Python. The "alerts carry no personal data" rule still holds.

## Alternatives considered at the time
- *Python rules in code*: flexible, but needs a developer and a deploy for every tweak. This is what ADR-0013 chose.
- *`eval` with restricted globals*: not safe.
