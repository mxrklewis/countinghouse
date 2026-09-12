# ADR-0007: Rules are the baseline; models earn activation

- Status: **Deferred.** This version ships without machine learning. The decision is kept because the design is what to return to.
- Date: 2026-10-27

## Context
The goal is a dependable platform that a model could plug into, not a model project. Early data is small, the outcomes are noisy, and users need to be able to see why a customer is flagged.

## Decision
The rule-based churn risk score always exists, and it is the **only** churn score in this version. The planned design for models was:
- One `ChurnEstimator` interface (logistic, gradient boosting, and a Kaplan-Meier survival benchmark).
- Training with a time split, judging the candidates **and the rules** on the same held-out customers.
- A trained model starts in *shadow* (predictions stored, scores unchanged) and only becomes *active*, blended into the score, if it beats the rules.
- Model files signed, and ignored if the signature check fails.

None of this is in the code today: there is no `ml/` package, no model table, no `ml_*` or `blended_*` column, no `/models/*` endpoint and no signing.

## Consequences
+ The product works from day one and depends on nothing but rules a person can read.
+ Fewer moving parts to run and secure.
- No learned score, and no backtest endpoint to check whether high-risk customers really churn.
- If ML returns it is real work: tables, a training pipeline, a registry and the endpoints would all need rebuilding. Write a new ADR then.

## Alternatives considered
- *XGBoost first*: a heavier dependency with no benefit at this data size.
- *A hosted ML or observability platform*: the wrong shape for tabular billing data.
