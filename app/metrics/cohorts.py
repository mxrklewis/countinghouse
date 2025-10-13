"""
Cohort retention: customers grouped by the month their first subscription started,
tracked by how many still have mrr after k months (logo + revenue retention).
"""

from datetime import date

import pandas as pd

from app.core.dates import add_months, month_end, month_start
from app.metrics.dataset import Dataset
from app.metrics.mrr import customer_mrr, first_subscription_start


def compute_cohorts(ds: Dataset, as_of: date, cfg: dict) -> pd.DataFrame:
    max_months = cfg["cohorts"]["max_months"]
    first_start = first_subscription_start(ds.at(as_of))
    if first_start.empty:
        return pd.DataFrame()

    cohort_month = first_start.dt.date.map(month_start)
    cohorts = cohort_month.groupby(cohort_month).apply(lambda s: list(s.index))

    cache: dict[date, pd.Series] = {}

    def mrr_on(day: date) -> pd.Series:
        if day not in cache:
            cache[day] = customer_mrr(ds.at(day), cfg)["mrr_usd"]
        return cache[day]

    rows = []
    for month, members in cohorts.items():
        for k in range(0, max_months + 1):
            point_month = add_months(month, k)
            if point_month > month_start(as_of):
                break
            day = min(month_end(point_month), as_of)
            m = mrr_on(day).reindex(members).fillna(0.0)
            peak = mrr_on(min(month_end(month), as_of)).reindex(members).fillna(0.0)
            rows.append({
                "cohort_month": month, "months_since": k, "cohort_size": len(members),
                "active_customers": int((m > 0).sum()),
                "cohort_mrr_usd": float(peak.sum()), "active_mrr_usd": float(m.sum()), "as_of": as_of,
            })

    return pd.DataFrame(rows)
