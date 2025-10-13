"""
MRR movements between two dates (daily waterfall, or any window such as 30 days).

  new            0 -> >0 and the customer's first subscription started inside the window
  reactivation   0 -> >0 for a customer that had subscriptions before the window
  expansion      >0 -> higher
  contraction    >0 -> lower (still >0)
  churn          >0 -> 0
"""

from datetime import date

import numpy as np
import pandas as pd


def mrr_movement(prev: pd.Series, cur: pd.Series, first_start: pd.Series, window_start: date) -> dict:
    """prev/cur: mrr by customer (index = stripe id). window_start = the day AFTER prev's date."""
    idx = prev.index.union(cur.index)
    p = prev.reindex(idx).fillna(0.0)
    c = cur.reindex(idx).fillna(0.0)

    started_in_window = first_start.reindex(idx).dt.date >= window_start
    started_in_window = started_in_window.fillna(False)

    was0, is0 = p <= 0, c <= 0
    new_mask = was0 & ~is0 & started_in_window
    react_mask = was0 & ~is0 & ~started_in_window
    churn_mask = ~was0 & is0
    exp_mask = ~was0 & ~is0 & (c > p)
    con_mask = ~was0 & ~is0 & (c < p)

    return {
        "opening_mrr_usd": float(p.sum()),
        "new_mrr_usd": float(c[new_mask].sum()),
        "expansion_mrr_usd": float((c - p)[exp_mask].sum()),
        "contraction_mrr_usd": float((p - c)[con_mask].sum()),
        "churned_mrr_usd": float(p[churn_mask].sum()),
        "reactivation_mrr_usd": float(c[react_mask].sum()),
        "closing_mrr_usd": float(c.sum()),
        "net_new_mrr_usd": float(c.sum() - p.sum()),
        "new_customers": int(new_mask.sum()),
        "churned_customers": int(churn_mask.sum()),
        "reactivated_customers": int(react_mask.sum()),
        "_churn_ids": list(idx[churn_mask]),
    }


def retention(prev: pd.Series, cur: pd.Series) -> dict:
    """nrr / grr / logo churn between two dates, measured on the customers that had mrr at `prev`."""
    base = prev[prev > 0]
    if base.empty:
        return {"nrr": np.nan, "grr": np.nan, "logo_churn": np.nan}

    now = cur.reindex(base.index).fillna(0.0)
    return {
        "nrr": float(now.sum() / base.sum()),
        "grr": float(np.minimum(now, base).sum() / base.sum()),
        "logo_churn": float((now <= 0).sum() / len(base)),
    }
