"""
Cohort retention: 

Customers grouped by the month their first subscription started,
tracked by how many still have mrr after k months (logo + revenue retention).
"""

from datetime import date

import pandas as pd

from app.core.dates import add_months, month_end, month_start
from app.metrics.customer.subscriptions import first_subscription_start, mrr_per_customer
from app.metrics.history import BusinessHistory



def calculate_cohort_retention(
    history: BusinessHistory, 
    calculation_date: date, 
    config: dict
    
) -> pd.DataFrame:
    
    max_months = config['cohorts']['max_months']
    
    first_start = first_subscription_start(history.on_day(calculation_date))
    
    if first_start.empty:
        return pd.DataFrame()
    
    
    cohort_month = first_start.dt.date.map(month_start)
    
    mrr_cache = {}    # rebuilding a day is the slow part, and many cohorts share the same days
    
    
    rows = []
    
    for month, members_of_month in cohort_month.groupby(cohort_month):   
        members = list(members_of_month.index)
        
        starting_mrr = _mrr_on(history, min(month_end(month), calculation_date), config, mrr_cache).reindex(members).fillna(0.0)
        
        
        for months_since in range(0, max_months + 1):
            point_month = add_months(month, months_since)
            
            if point_month > month_start(calculation_date):
                break
            
            day = min(month_end(point_month), calculation_date)
            
            mrr_then = _mrr_on(history, day, config, mrr_cache).reindex(members).fillna(0.0)
            
            rows.append({
                'cohort_month': month, 'months_since': months_since, 'cohort_size': len(members),
                'active_customers': int((mrr_then > 0).sum()),
                'cohort_mrr_usd': float(starting_mrr.sum()), 'active_mrr_usd': float(mrr_then.sum()), 'as_of': calculation_date,
            })
    
    
    return pd.DataFrame(rows)




def _mrr_on(
    history: BusinessHistory, 
    day: date, 
    config: dict, 
    cache: dict

):
    
    """
    MRR by customer on `day`, remembered in `cache` so each day is only rebuilt once.
    """
    if day not in cache:
        cache[day] = mrr_per_customer(history.on_day(day), config)['mrr_usd']
    
    return cache[day]
