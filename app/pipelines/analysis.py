"""
Analysis pipeline: postgres -> memory -> calculate -> postgres.

The business history (BusinessHistory) is loaded ONCE,
then every requested date is computed from memory and written in one short transaction per date.
"""

import time
from datetime import date, timedelta
from typing import Optional
from uuid import UUID

import pandas as pd

from app.core.config import get_config
from app.core.dates import utc_today
from app.core.logging import get_logger
from app.db.session import tenant_tx
from app.metrics.business.account_health import health_per_account
from app.metrics.business.business_kpis import calculate_business_kpis
from app.metrics.business.cohort_retention import calculate_cohort_retention
from app.metrics.business.mrr_changes import mrr_changes_between_dates
from app.metrics.customer.customer_scores import calculate_customer_scores
from app.metrics.customer.subscriptions import first_subscription_start, mrr_per_customer
from app.metrics.history import BusinessHistory, load_business_history
from app.metrics.storage import (
    delete_old_customer_scores, 
    save_account_health, 
    save_business_kpis, 
    save_cohort_retention, 
    save_customer_scores
)



log = get_logger('analysis')



def compute_snapshots(
    tenant_id: UUID,
    dates: list[date],
    history: Optional[BusinessHistory] = None,
    latest_data_date: Optional[date] = None,
    with_cohorts: bool = True,
    prune: bool = True,

) -> dict:
    """
    Calculate and Save every metric table for each requested date.
    """
    
    config = get_config('metrics')
    
    dates = sorted(set(dates))
    if not dates:
        return {'dates': 0}
    
    
    started = time.monotonic()
    
    if history is None:
        with tenant_tx(tenant_id) as conn:
            history = load_business_history(
                conn, 
                tenant_id, 
                latest_data_date or utc_today()
            )
    
    
    mrr_cache = {}
    
    def mrr_on(day: date) -> pd.Series:
        if day not in mrr_cache:
            mrr_cache[day] = mrr_per_customer(history.on_day(day), config)['mrr_usd']
        return mrr_cache[day]
    
    written = {}
    
    
    window_days = config['portfolio']['nrr_window_days']
    
    for calculation_date in dates:
        scores = calculate_customer_scores(history, calculation_date, config)
        
        mrr_cache[calculation_date] = scores.mrr['mrr_usd']
        
        
        first_start = first_subscription_start(scores.day_view)
        
        mrr_changes = mrr_changes_between_dates(
            mrr_on(calculation_date - timedelta(days=1)),
            mrr_cache[calculation_date], 
            first_start, 
            calculation_date
        )
        
        kpis = calculate_business_kpis(
            scores, 
            mrr_on(calculation_date - timedelta(days=window_days)), 
            first_start, 
            config
        
        )
        
        accounts = health_per_account(scores, config)
        
        with tenant_tx(tenant_id) as conn:
            
            for table, row_count in save_customer_scores(conn, tenant_id, scores).items():
                written[table] = written.get(table, 0) + row_count
            
            written['account_health_daily'] = written.get('account_health_daily', 0) + save_account_health(conn, tenant_id, calculation_date, accounts)
            
            save_business_kpis(
                conn, 
                'mrr_movements_daily', tenant_id, calculation_date, mrr_changes)
            
            save_business_kpis(
                conn, 
                'portfolio_metrics_daily', tenant_id, calculation_date, kpis)
        
        
        # keep memory flat during long backfills
        for old in [k for k in mrr_cache if k < calculation_date - timedelta(days=window_days + 2)]:
            del mrr_cache[old]
    
    
    
    cohort_rows = 0
    
    if with_cohorts:
        cohort_retention = calculate_cohort_retention(history, dates[-1], config)
        
        with tenant_tx(tenant_id) as conn:
            cohort_rows = save_cohort_retention(conn, tenant_id, cohort_retention)
    
    
    pruned = 0
    
    if prune:
        keep_from = max(dates) - timedelta(days=get_config()['pipeline']['retention_days'])
        with tenant_tx(tenant_id) as conn:
            pruned = delete_old_customer_scores(conn, tenant_id, keep_from)
    
    
    summary = {
        'dates': len(dates), 'first': dates[0].isoformat(), 'last': dates[-1].isoformat(),
        'rows': written, 'cohort_rows': cohort_rows, 'pruned': pruned,
        'seconds': round(time.monotonic() - started, 2),
    }
    
    log.info('snapshots_done', **{k: v for k, v in summary.items() if k != 'rows'})
    
    
    return summary
