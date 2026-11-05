"""
BrightDesk sample data. 
The first group needs no database;
"""
import json
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.core.crypto import get_crypto
from tools.dev import brightdesk as bd
from app.ingestion.money import FxConverter
from app.ingestion.transforms import TransformContext, subscription_rows


@pytest.fixture(scope='module')
def data():
    return bd.generate()


def _mrr(data, as_of=bd.DEFAULT_AS_OF) -> dict:
    fx = FxConverter({c: [(r[0], Decimal(str(r[2]))) for r in data.fx_rows if r[1] == c] for c in ('eur', 'gbp')})
    ctx = TransformContext(uuid.uuid4(), get_crypto(), fx, today=as_of)
    out: dict = {}
    for s in data.subscriptions:
        if s['status'] in ('active', 'past_due'):
            _, items = subscription_rows(s, ctx)
            out[s['customer']] = out.get(s['customer'], 0) + float(sum(i['monthly_usd'] or 0 for i in items))
    return out


def test_deterministic():
    a, b = bd.generate(), bd.generate()
    assert json.dumps(a.charges, sort_keys=True) == json.dumps(b.charges, sort_keys=True)
    assert json.dumps(a.customers, sort_keys=True) == json.dumps(b.customers, sort_keys=True)


def test_cast_ids_match_the_profile(data):
    ids = {x['id'] for k in ('customers', 'subscriptions', 'invoices', 'charges') for x in getattr(data, k)}
    ids |= {it['id'] for s in data.subscriptions for it in s['items']['data']}
    for expected in ['cus_QAcme01', 'cus_QAcme02', 'cus_QBerg03', 'cus_QChen04', 'cus_QDawn05', 'cus_QDelta06',
                     'sub_1Acme01', 'si_1Acme01', 'sub_1Acme02', 'sub_1Berg03', 'in_1Berg03', 'ch_3Berg_a', 'ch_3Berg_b',
                     'ch_3Berg_c', 'sub_1Chen04', 'sub_1Dawn05', 'sub_1Delta06']:
        assert expected in ids, expected


def test_profile_mrr(data):
    m = _mrr(data)
    assert m['cus_QAcme01'] == 1200 and m['cus_QAcme02'] == 300 and m['cus_QBerg03'] == 270 and m['cus_QChen04'] == 49
    assert sum(m[c] for c in ('cus_QAcme01', 'cus_QAcme02', 'cus_QBerg03', 'cus_QChen04')) == 1819
    assert m.get('cus_QDawn05', 0) == 0 and m.get('cus_QDelta06', 0) == 0


def test_bergmann_crisis(data):
    inv = next(i for i in data.invoices if i['id'] == 'in_1Berg03')
    assert (inv['status'], inv['attempt_count'], inv['amount_remaining'], inv['currency']) == ('open', 3, 25000, 'eur')
    failed = [c for c in data.charges if c['id'] in ('ch_3Berg_a', 'ch_3Berg_b', 'ch_3Berg_c')]
    assert len(failed) == 3 and all(c['status'] == 'failed' and c['outcome']['reason'] == 'insufficient_funds' for c in failed)
    assert next(s for s in data.subscriptions if s['id'] == 'sub_1Berg03')['status'] == 'past_due'


@pytest.mark.parametrize('as_of', [bd.DEFAULT_AS_OF, date(2027, 2, 14)])
def test_cast_offsets_are_relative_to_as_of(as_of):
    d = bd.generate(as_of)
    day = lambda ts: datetime.fromtimestamp(ts, timezone.utc).date()
    sub = {s['id']: s for s in d.subscriptions}
    assert (day(sub['sub_1Chen04']['cancel_at']) - as_of).days == 9 and sub['sub_1Chen04']['cancel_at_period_end']
    assert (day(sub['sub_1Dawn05']['trial_end']) - as_of).days == 4 and sub['sub_1Dawn05']['default_payment_method'] is None
    assert sub['sub_1Dawn05']['status'] == 'trialing'


def test_nothing_happens_after_the_nightly_sync(data):
    limit = int(datetime(2026, 11, 6, 3, tzinfo=timezone.utc).timestamp())
    for kind in ('customers', 'subscriptions', 'invoices', 'charges', 'events'):
        assert max(x['created'] for x in getattr(data, kind)) <= limit, kind


def test_ids_unique_and_references_resolve(data):
    for kind in ('customers', 'subscriptions', 'invoices', 'charges', 'events'):
        ids = [x['id'] for x in getattr(data, kind)]
        assert len(ids) == len(set(ids)), kind
    cust = {c['id'] for c in data.customers}
    sub = {s['id'] for s in data.subscriptions}
    assert all(s['customer'] in cust for s in data.subscriptions)
    assert all(i['customer'] in cust and i['subscription'] in sub for i in data.invoices)
    assert all(c['customer'] in cust for c in data.charges)


def test_the_book_looks_like_a_business(data):
    m = _mrr(data)
    paying = [v for v in m.values() if v > 0]
    assert 120 <= len(paying) <= 220
    assert {c['currency'] for c in data.customers} == {'usd', 'eur', 'gbp'}
    assert any(s['status'] == 'paused' for s in data.subscriptions)
    assert any(c['disputed'] for c in data.charges) and any(c['refunded'] for c in data.charges)
    assert any(i['collection_method'] == 'send_invoice' for i in data.invoices)
    assert len(data.manual_account['customers']) == 2


def test_seeds_a_real_database(db_ready):
    """End to end: tenant -> ingestion -> accounts -> snapshots -> alerts -> verification (short window to stay quick)."""
    from tools.dev.brightdesk_seed import seed_brightdesk

    res = seed_brightdesk(snapshot_days=30, alert_days=3)
    failed = [(label, detail) for label, ok, detail in res['checks'] if not ok]
    assert not failed, failed
