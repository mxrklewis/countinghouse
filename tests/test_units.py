"""pure unit tests: no database needed."""

from datetime import date
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from app.accounts.grouping import derive_grouping_key
from app.core.crypto import Crypto, mask_email
from app.ingestion.money import FxConverter, minor_to_major, monthly_factor
from app.ingestion.transforms import TransformContext, charge_row, customer_row, subscription_rows
from app.metrics.business.mrr_changes import mrr_changes_between_dates, revenue_retention
from app.reporting.forecast import forecast_mrr

MASTER = '0123456789abcdef0123456789abcdef0123'


def ctx():
    return TransformContext(tenant_id='00000000-0000-0000-0000-000000000001', crypto=Crypto(MASTER),
                            fx=FxConverter({'EUR': [(date(2020, 1, 1), Decimal('1.1'))]}), metadata_keys=['org'])


def test_money_minor_units():
    assert minor_to_major(1999, 'usd') == Decimal('19.99')
    assert minor_to_major(1999, 'jpy') == Decimal(1999)
    assert minor_to_major(1999, 'kwd') == Decimal('1.999')
    assert monthly_factor('year', 1) * 12 == 1


def test_fx_missing_is_none_not_a_guess():
    fx = FxConverter()
    assert fx.to_usd(Decimal(10), 'ZZZ', date(2026, 1, 1)) is None
    assert fx.to_usd(Decimal(10), 'USD', date(2026, 1, 1)) == Decimal('10.0000')


def test_crypto_roundtrip_and_keyed_hash():
    c = Crypto(MASTER)
    assert c.decrypt(c.encrypt('jane@acme.com')) == 'jane@acme.com'
    assert c.encrypt('x') != c.encrypt('x')                      # fernet is randomized
    assert c.hash_text('a@b.com', 'email') == c.hash_text('a@b.com', 'email')
    assert c.hash_text('a@b.com', 'email') != Crypto('z' * 40).hash_text('a@b.com', 'email')
    assert mask_email('jane@acme.com') == 'j***@acme.com'


def test_customer_row_encrypts_pii_and_keeps_stripe_id():
    row = customer_row({'id': 'cus_1', 'name': 'Jane Doe', 'email': ' Jane@Acme.com ', 'phone': '+1555', 'created': 1700000000,
                        'metadata': {'org': 'o1', 'secret': 'x'}}, ctx())
    assert row['stripe_id'] == 'cus_1' and row['email_domain'] == 'acme.com'
    assert 'Jane' not in str(row.values()) and row['metadata'] == {'org': 'o1'}


def test_charge_uses_settled_usd_and_survives_non_card():
    ch = {'id': 'ch_1', 'customer': 'cus_1', 'amount': 1000, 'currency': 'eur', 'status': 'succeeded', 'paid': True,
          'created': 1700000000, 'amount_refunded': 500, 'payment_method_details': {'type': 'sepa_debit'},
          'balance_transaction': {'currency': 'usd', 'amount': 1090, 'fee': 60}}
    r = charge_row(ch, ctx())
    assert r['amount_usd'] == Decimal('10.90') and r['amount_refunded_usd'] == Decimal('5.45')
    assert r['card_last4'] is None and r['fee_usd'] == Decimal('0.60')


def test_subscription_items_mrr_and_usage_based():
    sub = {'id': 'sub_1', 'customer': 'cus_1', 'status': 'active', 'created': 1700000000, 'currency': 'usd',
           'items': {'data': [
               {'id': 'si_1', 'quantity': 2, 'current_period_start': 1, 'current_period_end': 2,
                'price': {'id': 'p1', 'unit_amount': 12000, 'currency': 'usd', 'recurring': {'interval': 'year', 'interval_count': 1}}},
               {'id': 'si_2', 'price': {'id': 'p2', 'unit_amount': None, 'currency': 'usd', 'recurring': {'usage_type': 'metered', 'interval': 'month'}}}]}}
    s, items = subscription_rows(sub, ctx())
    assert items[0]['monthly_amount'] == Decimal('20.0000') and items[1]['usage_based'] and items[1]['monthly_amount'] == 0
    assert s['current_period_end'] is not None


def test_grouping_ignores_free_domains():
    free = {'gmail.com'}
    assert derive_grouping_key('acme.com', {}, 'domain', 'org', free) == ('domain:acme.com', 'acme.com')
    assert derive_grouping_key('gmail.com', {}, 'domain', 'org', free) is None
    assert derive_grouping_key('gmail.com', {'org': 'X1'}, 'metadata', 'org', free) == ('meta:x1', 'X1')


def test_alert_rules_ignore_missing_values_and_fire_on_real_ones():
    from app.reporting.alerts.customer import customer_alerts
    
    row = {'customer_stripe_id': 'cus_1', 'mrr_usd': 100.0, 'consecutive_payment_failures': 3}
    alerts = customer_alerts(row)
    assert [a['rule_id'] for a in alerts] == ['payment_crisis']
    assert alerts[0]['amount_at_risk_usd'] == 1200.0 and alerts[0]['entity_id'] == 'cus_1'
    assert alerts[0]['payload']['consecutive_payment_failures'] == 3 and alerts[0]['payload']['mrr_usd'] == 100.0   # the columns the rule read
    assert customer_alerts({**row, 'consecutive_payment_failures': None}) == []      # missing never triggers a rule
    assert customer_alerts({**row, 'mrr_usd': None}) == []


def test_fx_uses_the_latest_rate_on_or_before_the_day():
    fx = FxConverter({'EUR': [(date(2026, 2, 1), Decimal('1.10')), (date(2026, 1, 1), Decimal('1.05'))]})
    assert fx.usd_per_unit('EUR', date(2026, 1, 15)) == Decimal('1.05')
    assert fx.usd_per_unit('EUR', date(2026, 2, 2)) == Decimal('1.10')
    assert fx.usd_per_unit('EUR', date(2025, 6, 1)) == Decimal('1.05')     # before our first rate: the first rate
    assert fx.usd_per_unit('usd', date(2026, 1, 15)) == Decimal(1)
    assert fx.to_usd(Decimal(10), 'ZZZ', date(2026, 1, 15)) is None          # no rate: None, never a guess


# ---- extractors --------------------------------------------------------------------------------

def _event(
    kind, 
    obj_id, 
    **extra

):
    
    return {'type': f'{kind}.updated', 'data': {'object': {'object': kind, 'id': obj_id, **extra}}}


def _client_with_events(events):
    from types import SimpleNamespace
    
    class Page:
        def auto_paging_iter(self):
            return iter(events)
    
    return SimpleNamespace(v1=SimpleNamespace(events=SimpleNamespace(list=lambda params=None: Page())))


def test_resources_use_real_tuples():
    from app.ingestion.extractors import STRIPE_RESOURCES
    
    for t in STRIPE_RESOURCES.values():          # ('x') without a comma is a string, and iterating it gives letters
        assert isinstance(t.event_types, tuple) and isinstance(t.expand, tuple)
    assert STRIPE_RESOURCES['charges'].expand == ('balance_transaction',)
    assert STRIPE_RESOURCES['charges'].event_types == ('charge.*',)


def test_get_stripe_objects_adds_the_data_prefix_for_list_calls():
    from types import SimpleNamespace
    
    from app.ingestion import extractors as X
    
    seen = {}
    
    class Page:
        def auto_paging_iter(self):
            return iter([{'id': 'ch_1'}])
    
    def list_(params):
        seen.update(params)
        return Page()
    
    client = SimpleNamespace(v1=SimpleNamespace(charges=SimpleNamespace(list=list_)))
    assert list(X.get_stripe_objects(client, X.STRIPE_RESOURCES['charges'], created_gte=123)) == [{'id': 'ch_1'}]
    assert seen['expand'] == ['data.balance_transaction'] and seen['created'] == {'gte': 123}


def test_get_changed_objects_maps_disputes_and_refunds_to_the_parent_charge():
    from app.ingestion import extractors as X
    
    client = _client_with_events([_event('charge', 'ch_1'), _event('dispute', 'dp_1', charge='ch_2'),
                                  _event('refund', 're_1', charge={'id': 'ch_3'}), _event('invoice', 'in_1')])
    found = X.get_changed_objects(client, X.STRIPE_RESOURCES['charges'], since=0)
    assert found == {'ch_1', 'ch_2', 'ch_3'}
    assert X.get_changed_objects(client, X.STRIPE_RESOURCES['charges'], since=0, skip={'ch_1'}) == {'ch_2', 'ch_3'}


def test_get_changed_objects_raises_instead_of_silently_truncating():
    from app.ingestion import extractors as X
    
    client = _client_with_events([_event('charge', f'ch_{i}') for i in range(5)])
    charges = X.STRIPE_RESOURCES['charges']
    assert len(X.get_changed_objects(client, charges, since=0, max_ids=5)) == 5     # exactly the cap is fine
    with pytest.raises(X.TooManyChanges):
        X.get_changed_objects(client, charges, since=0, max_ids=4)


def test_mrr_movements_classification():
    prev = pd.Series({'a': 100.0, 'b': 100.0, 'c': 100.0, 'd': 0.0, 'e': 0.0})
    cur = pd.Series({'a': 150.0, 'b': 60.0, 'c': 0.0, 'd': 40.0, 'e': 25.0})
    first = pd.Series(pd.to_datetime(['2025-01-01', '2025-01-01', '2025-01-01', '2026-03-05', '2025-06-01'], utc=True),
                      index=list('abcde'))
    m = mrr_changes_between_dates(prev, cur, first, date(2026, 3, 1))
    assert (m['expansion_mrr_usd'], m['contraction_mrr_usd'], m['churned_mrr_usd']) == (50.0, 40.0, 100.0)
    assert (m['new_mrr_usd'], m['reactivation_mrr_usd']) == (40.0, 25.0)
    assert m['closing_mrr_usd'] - m['opening_mrr_usd'] == pytest.approx(
        m['new_mrr_usd'] + m['expansion_mrr_usd'] + m['reactivation_mrr_usd'] - m['contraction_mrr_usd'] - m['churned_mrr_usd'])
    r = revenue_retention(prev, cur)
    assert r['nrr'] == pytest.approx(210 / 300) and r['grr'] == pytest.approx((100 + 60 + 0) / 300) and r['logo_churn'] == pytest.approx(1 / 3)


def test_forecast_needs_history_and_follows_trend():
    short = pd.Series(range(5), index=pd.date_range('2026-01-01', periods=5))
    assert forecast_mrr(short)['status'] == 'insufficient_history'
    s = pd.Series(1000 + 10 * np.arange(120), index=pd.date_range('2026-01-01', periods=120))
    out = forecast_mrr(s, 60)
    assert out['status'] == 'ok' and out['points'][-1]['mrr_usd'] > out['last_observed_usd']


def test_an_api_key_with_non_ascii_characters_is_a_401_not_a_crash():
    from fastapi import HTTPException
    
    from app.core.security import require_admin
    
    with pytest.raises(HTTPException) as error:
        require_admin('caf\u00e9')
    assert error.value.status_code == 401
