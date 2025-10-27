# ADR-0007: Rules are the baseline; models earn activation

- Status: Accepted


## Context
The goal is a dependable platform around models, not a model project. Early data is small, labels are noisy, and users need explanations.

## Decision
The rule-based churn score always exists. Models implement one `ChurnEstimator` interface (logistic, gradient boosting, Kaplan-Meier survival included).
Training uses a time split with purge, compares candidates **and the rules** on the same validation rows, and registers the result. A model is `shadow`
(predictions stored, scores unchanged) unless it clears `activation.min_auc` and beats the rules; then it is `active` and blended into the score.
Artifacts are signed; if verification fails or no model exists the pipeline runs on rules alone.

## Consequences
+ The product works from day one and never depends on a model.
+ Every model, current or future, is judged by the same backtest.
+ Adding lifelines/Cox or another learner is one class and one registry line.
- Needs history (months of snapshots) before a model can be trained; small tenants stay on rules.
- A percentile mapping makes model and rule scores comparable but hides absolute probability (it is stored separately as `ml_churn_probability`).

## Alternatives considered
- *XGBoost-first*: heavier dependency and no benefit at this data size.
- *A hosted ML/observability platform*: wrong shape for tabular billing data.
