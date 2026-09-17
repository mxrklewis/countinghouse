"""Metric checks on tiny hand-built businesses where the right answer is known (no database needed)."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.core.config import get_config
from app.metrics.business.mrr_changes import mrr_changes_between_dates
from app.metrics.customer.customer_scores import calculate_customer_scores
from app.metrics.customer.subscriptions import first_subscription_start, mrr_per_customer
from app.metrics.history import BusinessHistory
from app.metrics.stripe_columns import (
    CHARGE_COLUMNS, 
    CUSTOMER_COLUMNS, 
    INVOICE_COLUMNS, 
    SUBSCRIPTION_COLUMNS, 
    SUBSCRIPTION_ITEM_COLUMNS
)

TODAY = date(2026, 10, 1)


def day(text):
    return pd.Timestamp(text, tz='UTC') if text else pd.NaT


def build(
    customers=(), 
    subs=(), 
    items=(), 
    charges=()

):
    
    """A BusinessHistory from lists of rows. Columns are the ones in stripe_columns.py."""
    table = lambda cols, rows: pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame({c: [] for c in cols})
    cu, su, it, ch, inv = table(CUSTOMER_COLUMNS, customers), table(SUBSCRIPTION_COLUMNS, subs), table(SUBSCRIPTION_ITEM_COLUMNS, items), table(CHARGE_COLUMNS, charges), table(INVOICE_COLUMNS, [])
    for frame, cols in ((cu, ['created_at']), (ch, ['created_at']), (inv, ['due_date', 'finalized_at', 'paid_at', 'created_at']),
                        (su, ['start_date', 'current_period_start', 'current_period_end', 'cancel_at', 'canceled_at', 'ended_at', 'trial_start', 'trial_end', 'created_at'])):
        for c in cols:
            frame[c] = pd.to_datetime(frame[c], utc=True)
    su[['cancel_at_period_end', 'has_payment_method']] = su[['cancel_at_period_end', 'has_payment_method']].astype(bool)
    it['monthly_usd'], it['interval_count'], it['fx_missing'] = it['monthly_usd'].astype(float), it['interval_count'].astype(float), it['fx_missing'].astype(bool)
    for c in ('amount_usd', 'amount_refunded_usd', 'fee_usd', 'card_exp_month', 'card_exp_year'):
        ch[c] = ch[c].astype(float)
    ch['disputed'] = ch['disputed'].astype(bool)
    for c in ('amount_due_usd', 'amount_paid_usd', 'amount_remaining_usd', 'attempt_count'):
        inv[c] = inv[c].astype(float)
    cu[['delinquent', 'has_default_payment_method']] = cu[['delinquent', 'has_default_payment_method']].astype(bool)
    return BusinessHistory(cu, ch, inv, su, it, TODAY)


customer = lambda cid: [cid, 'acc1', day('2026-05-01'), False, True]
item = lambda iid, sid, usd: [iid, sid, usd, False, 'month', 1]


def subscription(
    sid, 
    cid, 
    status='active', 
    ended=None

):
    
    return [sid, cid, status, 'charge_automatically', day('2026-06-01'), day('2026-09-15'), day('2026-10-15'), False, None, None, day(ended), None, None, None, True, day('2026-06-01')]


def charge(
    i, 
    status, 
    when

):
    
    return [f'ch_{i}', 'c1', 50.0, 0.0, 1.0, status, False, 'card_declined' if status == 'failed' else None, None, 12.0, 2027.0, day(when)]


def test_the_waterfall_always_adds_up():
    rng = np.random.default_rng(1)
    for _ in range(300):
        ids = [f'c{i}' for i in range(rng.integers(0, 12))]
        before = pd.Series(rng.choice([0, 0, 50, 100, 200], len(ids)), index=ids, dtype=float)
        after = pd.Series(rng.choice([0, 0, 50, 100, 250], len(ids)), index=ids, dtype=float)
        first = pd.Series([day('2026-09-30') if rng.random() < .5 else day('2026-01-01') for _ in ids], index=ids, dtype='datetime64[ns, UTC]')
        m = mrr_changes_between_dates(before, after, first, TODAY)
        closing = (m['opening_mrr_usd'] + m['new_mrr_usd'] + m['reactivation_mrr_usd'] + m['expansion_mrr_usd']
                   - m['contraction_mrr_usd'] - m['churned_mrr_usd'])
        assert closing == pytest.approx(m['closing_mrr_usd'])


def test_a_new_tenant_with_no_data_does_not_crash():
    snapshots = calculate_customer_scores(build(), TODAY, get_config('metrics'))
    assert len(snapshots.churn_risk) == 0


@pytest.mark.parametrize('charges', [[], [charge(1, 'succeeded', '2026-09-20')], [charge(1, 'failed', '2026-09-20')]], ids=['no charges', 'never failed', 'never succeeded'])

def test_small_tenants_do_not_crash(charges):
    history = build([customer('c1')], [subscription('s1', 'c1')], [item('i1', 's1', 100.0)], charges)
    assert len(calculate_customer_scores(history, TODAY, get_config('metrics')).churn_risk) == 1


def test_a_cancelled_subscription_without_an_end_date_is_not_counted():
    history = build([customer('c1')], [subscription('s1', 'c1', status='canceled')], [item('i1', 's1', 100.0)])
    assert mrr_per_customer(history.on_day(TODAY), get_config('metrics'))['mrr_usd'].sum() == 0


def test_a_price_change_cannot_be_seen_when_yesterday_is_rebuilt():
    """The known limit: only today's price is stored. Yesterday is always rebuilt from the stored history."""
    history = build([customer('c1')], [subscription('s1', 'c1')], [item('i1', 's1', 150.0)])
    yesterday = mrr_per_customer(history.on_day(TODAY - timedelta(days=1)), get_config('metrics'))['mrr_usd']
    today = mrr_per_customer(history.on_day(TODAY), get_config('metrics'))['mrr_usd']
    assert mrr_changes_between_dates(yesterday, today, first_subscription_start(history.on_day(TODAY)), TODAY)['expansion_mrr_usd'] == 0


def test_every_group_of_weights_adds_up_to_one():
    found = []
    
    def walk(node):
        for key, value in node.items():
            if key == 'weights':
                found.append(sum(value.values()))
            elif isinstance(value, dict):
                walk(value)
    
    walk(get_config('metrics'))
    assert found and all(total == pytest.approx(1.0) for total in found)
