# How the metrics work (a plain-English guide)

You do not need to be a data scientist to follow this. Every number is one of three things: a count, a sum, or a ratio of the two.
The exact formulas are in [METRICS.md](METRICS.md). This page is the picture before the maths.

## The picture in your head

1. **A picture of the business on one day.** `history.on_day(day)` (in `history.py`) answers "what did customers, subscriptions, invoices and payments look like on that day?" Everything else is arithmetic on that picture.
2. **Facts about each customer** (`metrics/customer/`): how much they pay per month, how often payments fail, when their card expires.
3. **Scores**: the facts turned into 0 to 100 numbers using the weights in `config/metrics.yaml`. Higher health is better, higher risk is worse.
4. **Business-wide numbers** (`metrics/business/`): the facts of every customer added up and compared across two days.
5. **Saved once a day** (`storage.py`). Saving a day replaces anything saved for that day before, so running a day again is safe.

## The words

| Word | Meaning | Example |
|---|---|---|
| **MRR** | Monthly recurring revenue: what a customer's subscriptions add up to per month. A yearly plan of $1,200 counts as $100 | 10 customers at $100 = $1,000 MRR |
| **Paying customer** | A customer whose MRR is above zero | $0 MRR = not paying |
| **Live subscription** | A subscription that still exists in some form: active, trialing, past due, unpaid or paused | A paused subscription is live |
| **New** | MRR from a customer who had nothing yesterday and never paid before | +$100 |
| **Reactivation** | Same, but they were a customer before and came back | +$100 |
| **Expansion / contraction** | A customer who stays but pays more / less | $100 to $150 is +$50 expansion |
| **Churn** | A customer who stopped paying | -$100 |
| **Waterfall** | opening MRR + new + reactivation + expansion - contraction - churn = closing MRR (a test checks it always adds up) | |
| **NRR** | Net revenue retention: what last month's customers pay today, divided by what they paid then (the span is `nrr_window_days`, 30 by default). Counts upgrades, so it can pass 100% | 110% |
| **GRR** | Gross revenue retention: like NRR but upgrades are ignored, so it never passes 100% | 95% |
| **Logo churn** | The share of customers who left | 3% |
| **Cohort** | Customers grouped by the month they first subscribed. Retention shows how many are still paying months later | |
| **Quick ratio** | (new + reactivation + expansion) / (contraction + churn). Above 4 is healthy growth | |
| **Concentration** | The share of MRR that comes from your biggest customers (the top 10 by default). High means a few customers matter a lot | 35% |
| **Health score** | 0 to 100 built from weighted signals; higher is better. Weights live in `config/metrics.yaml` and each group adds up to 1 | |
| **Churn risk** | 0 to 100 built from rules on payment trouble, card expiry, pending cancellation and more; higher is worse | |

## Where each number comes from

| File | The question it answers |
|---|---|
| `history.py` | What did the business look like on any given day? |
| `customer/subscriptions.py` | How much does each customer pay per month? Are they trialing, past due, cancelling soon? |
| `customer/payment_health.py` | How often do their payments fail? Is their card about to expire? Do they owe us money? |
| `customer/revenue_health.py` | How much have they paid, and is it going up or down? |
| `customer/churn_risk.py` | How likely are they to leave? (rules, not machine learning) |
| `customer/customer_scores.py` | Puts all of the above together for one day |
| `business/mrr_changes.py` | What changed between two days (the waterfall) and retention (NRR, GRR) |
| `business/cohort_retention.py` | Do customers who joined in the same month stay? |
| `business/business_kpis.py` | One row for the whole business: MRR, ARR, success rate, concentration |
| `business/account_health.py` | The same signals rolled up from customers to accounts |
| `helpers.py` | Small shared tools: dividing without blowing up, counting days, turning a score into a label |
| `storage.py` | How are the results saved? (each day is replaced, so re-running a day is safe) |

## What to be careful about

- **Every day is rebuilt from the same history, so the past is approximate.** Stripe keeps no price history, so a rebuilt past day
  uses today's price. That also holds for "yesterday" when we work out today's changes: if a customer upgrades today, yesterday is
  rebuilt with the new price too, and the upgrade does not show up as expansion. Rebuilt history also shows refunds as if they were always there.
- **A cohort counts everyone who ever subscribed**, including trials that never paid, so retention can look lower than "how many paying customers stayed".
- **A missing number never triggers an alert** (it is treated as unknown, not as zero).
- **Concentration is a setting.** `portfolio.top_n_concentration` decides how many customers count. The saved column is still called `top10_mrr_share`.
