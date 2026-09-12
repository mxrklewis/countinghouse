# ADR-0013: Alert rules are plain Python

- Status: Accepted
- Date: 2026-10-30
- Supersedes: ADR-0011

## Context
ADR-0011 put the rules in YAML and evaluated small expressions with `ast`. That meant a mini language (a parser, an evaluator, a message formatter),
245 lines of YAML, and a failure mode where a misspelled field name quietly never fires. Nobody non-technical was editing the YAML.

## Decision
A rule is a small function that returns an `Alert` or `None`. The rules live in the `reporting/alerts/` package: `customer.py`, `account.py` and `portfolio.py`,
each with a list of its rules (`CUSTOMER_RULES`, `ACCOUNT_RULES`, `PORTFOLIO_RULES`). The thresholds are named constants at the top of each file.
A missing value is turned into NaN, so it can never trigger a rule. A misspelled column is a plain Python error instead of a silent no-op.

## Consequences
+ No parser, no evaluator, no YAML. A rule reads in one glance, and you change it by editing a number.
+ Checked against the old engine on 35,630 random alert slots (including missing values): the same alerts came out.
- Changing a threshold needs a code change and a deploy.
