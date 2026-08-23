"""
MRR movements between two dates: 
  new            0 -> >0 and the customer's first subscription started inside the window
  reactivation   0 -> >0 for a customer that had subscriptions before the window
  expansion      >0 -> higher
  contraction    >0 -> lower (still >0)
  churn          >0 -> 0
"""

from datetime import date

import numpy as np
import pandas as pd


def mrr_changes_between_dates(
    mrr_then: pd.Series, 
    mrr_now: pd.Series, 
    first_subscription_start: pd.Series, 
    window_start: date

) -> dict:
    
    """
    Split the MRR change into categories.

    `mrr_then` and `mrr_now` are MRR by customer id at the two dates

    `window_start` is the day AFTER the start date. 
    `first_subscription_start` gives each customer's first subscription start.
    """
    
    customer_ids = mrr_then.index.union(mrr_now.index)
    
    before = mrr_then.reindex(customer_ids).fillna(0.0)
    after = mrr_now.reindex(customer_ids).fillna(0.0)
    
    started_in_window = pd.to_datetime(first_subscription_start.reindex(customer_ids), utc=True).dt.date >= window_start
    started_in_window = started_in_window.fillna(False)
    
    
    was_not_paying, is_not_paying = before <= 0, after <= 0
    
    is_new = was_not_paying & ~is_not_paying & started_in_window
    is_reactivated = was_not_paying & ~is_not_paying & ~started_in_window
    
    is_churned = ~was_not_paying & is_not_paying
    is_expanded = ~was_not_paying & ~is_not_paying & (after > before)
    is_contracted = ~was_not_paying & ~is_not_paying & (after < before)
    
    
    return {
        'opening_mrr_usd': float(before.sum()),
        'new_mrr_usd': float(after[is_new].sum()),
        'expansion_mrr_usd': float((after - before)[is_expanded].sum()),
        'contraction_mrr_usd': float((before - after)[is_contracted].sum()),
        'churned_mrr_usd': float(before[is_churned].sum()),
        'reactivation_mrr_usd': float(after[is_reactivated].sum()),
        'closing_mrr_usd': float(after.sum()),
        'net_new_mrr_usd': float(after.sum() - before.sum()),
        'new_customers': int(is_new.sum()),
        'churned_customers': int(is_churned.sum()),
        'reactivated_customers': int(is_reactivated.sum()),
        '_churn_ids': list(customer_ids[is_churned]),
    }




def revenue_retention(
    mrr_then: pd.Series, 
    mrr_now: pd.Series

) -> dict:
    
    """
    Retention between two dates, measured only on customers who had MRR at the start.

    nrr = net revenue retention: their MRR now / their MRR then (expansion counts).
    grr = gross revenue retention
    logo_churn = the share of those customers who now have no MRR.
    
    All three are NaN when nobody had MRR at the start.
    """
    
    base = mrr_then[mrr_then > 0]
    if base.empty:
        return {
            'nrr': np.nan, 
            'grr': np.nan, 
            'logo_churn': np.nan
        }
    
    now = mrr_now.reindex(base.index).fillna(0.0)
    return {
        'nrr': float(now.sum() / base.sum()),
        'grr': float(np.minimum(now, base).sum() / base.sum()),
        'logo_churn': float((now <= 0).sum() / len(base)),
    }
