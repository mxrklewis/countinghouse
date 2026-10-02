"""
BrightDesk sample data: a Stripe account that looks like a real help-desk SaaS.

Pure python (no database). Produces stripe-shaped dicts that the REAL ingestion reads through
`FakeStripeClient`, exactly like `simulate.py` does, but with a story instead of random noise:

  * the six customers from docs/00-example-tenant-profile.md are scripted by hand, so every number in
    that profile (MRR 1,819 / 24 days / 9 days / 4 days / 3 failed charges ...) is true on the sample day
  * ~200 more customers (the "long tail") grow from 2024-10 to the sample day with seasonality,
    three currencies, seats, annual plans, invoiced (bank transfer) customers, trials, upgrades,
    reactivations, refunds, disputes, dunning, expiring cards and churn
  * everything is relative to `as_of`, so `as_of=today` gives a dataset whose "24 days / 9 days / 4 days"
    are still true tomorrow
  * deterministic: same arguments -> byte-identical output (each customer has its own seeded rng)

Everything here is invented. Names, ids and amounts do not exist in a real Stripe account.

    data = generate()                    # sample day 2026-11-06
    data = generate(date.today())        # fresh, relative to today
"""

from __future__ import annotations

import calendar
import copy
import math
import random
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from app.dev.simulate import SimData

UTC = timezone.utc


# =============================================================================
# identity (from the tenant profile: these never change)
# =============================================================================

TENANT_ID = '7c1e5b2a-3f4d-4a9e-9b1c-2d8e6f0a1b34'
TENANT_NAME = 'Maya Okafor'
CLERK_USER_ID = 'user_2xK9mQ7RtB4nLw0ZcE5vYhA3sPd'
CONNECTION_ID = 'a41f0c9e-5d7b-4e2a-8c13-9f6b2d7e0a55'
FAKE_RESTRICTED_KEY = 'rk_live_51NxBrightDeskSampleDataNotARealKey0000000000'   # starts with rk_, never works

DEFAULT_AS_OF = date(2026, 11, 6)
FX_NOW = {'usd': 1.0, 'eur': 1.08, 'gbp': 1.27}          # profile: EUR 1.08, GBP 1.27 (USD per unit)
FX_AGE_DAYS = 4                                           # profile: newest rate is 4 days old

SYNC_HOUR_UTC = 3                                         # the nightly job runs at 03:00 UTC; nothing exists after it


# =============================================================================
# BrightDesk's price list (profile) + two small additions, flagged in docs/SAMPLE_DATA.md
# =============================================================================

@dataclass(frozen=True)
class Plan:
    key: str
    price_id: str
    product: str
    nickname: str
    currency: str
    unit_minor: int
    interval: str                  # month | year
    metered: bool = False


PLANS = {p.key: p for p in [
    Plan('business_yearly', 'price_business_yearly', 'prod_business', 'Business Yearly', 'usd', 1_440_000, 'year'),
    Plan('team_usd', 'price_team_monthly_usd', 'prod_team', 'Team Monthly (USD)', 'usd', 6_000, 'month'),
    Plan('team_eur', 'price_team_monthly_eur', 'prod_team', 'Team Monthly (EUR)', 'eur', 25_000, 'month'),
    Plan('team_gbp', 'price_team_monthly_gbp', 'prod_team', 'Team Monthly (GBP)', 'gbp', 21_000, 'month'),   # addition
    Plan('starter', 'price_starter_monthly', 'prod_starter', 'Starter Monthly', 'usd', 4_900, 'month'),
    Plan('pro_trial', 'price_pro_trial', 'prod_pro', 'Pro Trial', 'usd', 9_900, 'month'),                  # $99 is an assumption
    Plan('freight', 'price_freight_metered', 'prod_freight', 'Freight Metered', 'usd', 12, 'month', metered=True),
]}

PRO_TRIAL_LAUNCH_DAYS_BEFORE = 97          # "Pro Trial" launched about three months before the sample day
TRIAL_DAYS = 14


# =============================================================================
# fx history: the profile's two rows are the newest; older months drift a little
# =============================================================================

class FxSeries:
    def __init__(self, as_of: date, start: date):
        cur = as_of - timedelta(days=FX_AGE_DAYS)
        pin_from = cur - timedelta(days=95)               # the last ~3 months sit exactly on the profile rates
        rng = random.Random('brightdesk-fx')
        eur, gbp = 1.085, 1.265
        rows: dict[date, tuple[float, float]] = {}
        d = start
        while d < cur:
            if d < pin_from:
                eur = min(1.12, max(1.03, eur + rng.gauss(0, 0.012)))
                gbp = min(1.34, max(1.22, gbp + rng.gauss(0, 0.014)))
                rows[d] = (round(eur, 4), round(gbp, 4))
            else:
                rows[d] = (FX_NOW['eur'], FX_NOW['gbp'])
            d = _add_months_date(d, 1)
        rows[cur] = (FX_NOW['eur'], FX_NOW['gbp'])
        self.rows = sorted(
            [(day, 'eur', e) for day, (e, g) in rows.items()] + [(day, 'gbp', g) for day, (e, g) in rows.items()]
        )
        self._by_cur = {c: sorted((day, r) for day, cur_, r in self.rows if cur_ == c) for c in ('eur', 'gbp')}
        self._dates = {c: [d for d, _ in v] for c, v in self._by_cur.items()}

    def rate_on(self, currency: str, day: date) -> float:
        c = currency.lower()
        if c == 'usd':
            return 1.0
        i = bisect_right(self._dates[c], day) - 1
        return self._by_cur[c][max(i, 0)][1]


# =============================================================================
# small helpers
# =============================================================================

def _unix(dt: datetime) -> int:
    return int(dt.timestamp())


def _at(d: date, h: int, m: int = 0, s: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, s, tzinfo=UTC)


def _add_months_date(d: date, k: int) -> date:
    y, m = divmod(d.month - 1 + k, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def _add_months(anchor: datetime, k: int) -> datetime:
    """Anchored: month k is always computed from the original day, so the 31st does not drift to the 28th."""
    d = _add_months_date(anchor.date(), k)
    return anchor.replace(year=d.year, month=d.month, day=d.day)


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _month_start(d: date) -> date:
    return d.replace(day=1)


# =============================================================================
# name pools (all invented; any match with a real business is a coincidence)
# =============================================================================

BRANDS = """Tidewater Kestrel Fernhill Copperleaf Larkspur Brightwater Ironbark Stonebridge Marlow Wexford Ashgrove Pinecrest
Harborlight Redwing Silverbirch Oakhaven Juniper Blackwell Cobalt Saffron Willowbrook Granite Evergreen Northgate Southfield
Eastvale Westmore Lakeshore Ridgeline Summit Meadowbrook Foxglove Thistle Bramble Quarry Beacon Anchor Compass Lantern Cinder
Driftwood Emberlight Flintlock Gable Hollis Ivory Jasper Keystone Lowell Mercer Nettle Orchard Paloma Quill Rowan Sterling Tamarack
Umber Vesper Wren Yarrow Zephyr Alder Birch Cedar Dune Elm Fjord Glen Heath Isle Jetty Knoll Linden Moss Nook Oriel Pebble
Quay Reed Sable Teal Upland Vale Wold Xenia Yew Zenith Aurora Bluff Cascade Delta Echo Falcon Gull Harrier Indigo Jackdaw
Kite Lynx Merlin Nighthawk Osprey Plover Quail Raven Swift Tern Vireo Warbler Avocet Bittern Curlew Dunlin Egret Fulmar
Goldcrest Heron Ibis Junco Kingfisher Lapwing Magpie Nuthatch Oriole Petrel Redstart Siskin Turnstone Whimbrel""".split()

SECTORS = {
    'smb': ['Dental', 'Studio', 'Software', 'Health', 'Bakehouse', 'Legal', 'Realty', 'Outfitters', 'Labs', 'Works',
            'Systems', 'Media', 'Design', 'Analytics', 'Cycles', 'Interiors', 'Veterinary', 'Learning', 'Travel',
            'Supply', 'Insurance', 'Robotics', 'Energy', 'Foods', 'Clinic', 'Partners', 'Capital', 'Security'],
    'logistics': ['Freight', 'Haulage', 'Logistics', 'Cargo', 'Transport', 'Express', 'Forwarding'],
}

FIRST = """Ana Ben Chloe Dev Elena Farid Grace Hiro Ines Jamal Kofi Lena Mateo Nina Omar Priya Quinn Rosa Sam Tara Uma Victor Wen
Xavi Yara Zane Amara Bruno Camille Dmitri Esther Felix Greta Hassan Isabel Jonas Katya Liam Mei Noor Oscar Petra Rahul Sofia
Tomas Ulla Vikram Wanjiru Yusuf Zoe Aisha Bastien Clara Diego Emeka Fatima Gabriel Hana Ivan Jade Karim Leila""".split()

LAST = """Adams Baker Chen Diaz Evans Fofana Garcia Hughes Ito Jones Khan Lopez Meyer Nguyen Okafor Patel Quiros Rossi Singh Tanaka
Usman Vega Wright Abara Becker Costa Dubois Eriksen Fischer Gomez Hoffman Ivanov Jovanovic Kowalski Laurent Moreau Novak
Olsen Pereira Rahman Silva Tran Underwood Voss Weber Yilmaz Zhang Achebe Brandt Cohen Duarte Ferrari Haddad Iyer Kim""".split()

CITIES = {
    'US': ['Austin', 'Denver', 'Portland', 'Chicago', 'Atlanta', 'Boston', 'Seattle', 'Raleigh', 'Phoenix', 'Minneapolis', 'Nashville'],
    'CA': ['Toronto', 'Vancouver', 'Calgary', 'Montreal'], 'AU': ['Sydney', 'Melbourne', 'Brisbane'],
    'GB': ['London', 'Manchester', 'Bristol', 'Leeds', 'Glasgow', 'Edinburgh'],
    'DE': ['Berlin', 'Munich', 'Hamburg', 'Cologne', 'Leipzig'], 'FR': ['Paris', 'Lyon', 'Nantes', 'Lille'],
    'NL': ['Amsterdam', 'Rotterdam', 'Utrecht'], 'IE': ['Dublin', 'Cork'], 'ES': ['Madrid', 'Valencia'], 'IT': ['Milan', 'Turin'],
}
TLD = {'US': ['com'] * 7 + ['io', 'co', 'net'], 'CA': ['ca', 'com'], 'AU': ['com.au'], 'GB': ['co.uk'] * 7 + ['uk', 'com'],
       'DE': ['de'], 'FR': ['fr'], 'NL': ['nl'], 'IE': ['ie'], 'ES': ['es'], 'IT': ['it']}
FREE_MAIL = ['gmail.com'] * 12 + ['outlook.com'] * 3 + ['yahoo.com'] * 2 + ['icloud.com'] * 2 + ['proton.me', 'hotmail.com']
DEPTS = ['Support', 'Sales', 'Ops', 'Product', 'Studio', 'EMEA', 'Labs']

FAIL_REASONS = (['insufficient_funds'] * 38 + ['generic_decline'] * 30 + ['do_not_honor'] * 12 + ['processing_error'] * 6
                + ['try_again_later'] * 5 + ['card_velocity_exceeded'] * 2 + ['call_issuer'] * 2 + ['lost_card'] * 2)
CANCEL_FEEDBACK = (['too_expensive'] * 30 + ['missing_features'] * 20 + ['switched_service'] * 22 + ['unused'] * 18
                   + ['too_complex'] * 6 + ['customer_service'] * 3 + ['low_quality'] * 1)

# monthly voluntary churn hazard by plan (annual plan: per renewal)
HAZARD = {'starter': 0.046, 'team_usd': 0.026, 'team_eur': 0.022, 'team_gbp': 0.024, 'business_yearly': 0.17,
          'pro_trial': 0.04, 'freight': 0.016}
SEASON = [1.25, 1.10, 1.10, 1.00, 1.00, 0.95, 0.85, 0.80, 1.20, 1.15, 1.00, 0.70]      # signups by calendar month


def _phone(rng: random.Random, country: str) -> str:
    if country == 'GB':
        return f'+442079460{rng.randint(100, 999)}'                  # Ofcom drama range
    if country == 'DE':
        return f'+493023125{rng.randint(100, 999)}'                  # reserved fictional range
    if country == 'FR':
        return f'+331990012{rng.randint(10, 99)}'
    if country == 'AU':
        return f'+61491570{rng.randint(100, 999)}'
    if country in ('NL', 'IE', 'ES', 'IT'):
        code = {'NL': '+31', 'IE': '+353', 'ES': '+34', 'IT': '+39'}[country]
        return f'{code}{rng.randint(600000000, 699999999)}'
    area = rng.choice(['415', '212', '312', '512', '303', '206', '404'] if country == 'US' else ['416', '604', '403'])
    return f'+1{area}5550{rng.randint(100, 199)}'                    # 555-0100..0199 is reserved for fiction


# =============================================================================
# specs: what a customer is supposed to be, before the engine plays it forward
# =============================================================================

@dataclass
class SubSpec:
    plan: str
    qty: int
    start: datetime
    suffix: str = ''
    trial_days: int = 0
    pay: str = 'card'                     # card (auto charge) | invoice (send_invoice, bank transfer)
    script: dict = field(default_factory=dict)
    cancel_click: Optional[datetime] = None   # scripted voluntary cancellation click
    cancel_feedback: Optional[str] = None
    no_churn: bool = False
    comped_from: Optional[datetime] = None
    converts: Optional[bool] = None           # trials: None = decide randomly
    pause_if_unconverted: bool = False


@dataclass
class CustSpec:
    stem: str
    name: str
    email: str
    phone: str
    country: str
    city: str
    currency: str
    signup: datetime
    subs: list
    behaviour: str = 'reliable'
    has_pm: bool = True
    card: Optional[dict] = None
    metadata: dict = field(default_factory=dict)
    allow_followups: bool = True
    tag: str = ''


@dataclass
class _State:
    spec: CustSpec
    rng: random.Random
    has_pm: bool
    card: dict
    replace_at: Optional[datetime] = None
    n_inv: int = 0
    n_ch: int = 0
    delinquent: bool = False
    open_failed_invoice: bool = False


@dataclass
class BrightDeskData(SimData):
    as_of: date = None
    fx_rows: list = field(default_factory=list)          # (date, currency, usd_per_unit)
    cast: dict = field(default_factory=dict)             # label -> stripe customer id
    manual_account: dict = field(default_factory=dict)   # {'name': ..., 'customers': [...]}
    prices: list = field(default_factory=list)
    notes: dict = field(default_factory=dict)


# =============================================================================
# the engine: plays one customer forward from signup to the sample day
# =============================================================================

class _Gen:
    def __init__(self, as_of: date, seed: int):
        self.as_of = as_of
        self.seed = seed
        self.sync_at = _at(as_of, SYNC_HOUR_UTC)
        self.start = _month_start(_add_months_date(as_of, -25))
        self.fx = FxSeries(as_of, self.start)
        self.data = BrightDeskData(end=as_of, as_of=as_of)
        self.data.fx_rows = list(self.fx.rows)
        self.data.prices = [vars(p) for p in PLANS.values()]
        self.n_evt = 0
        self.refund_events: list = []       # (type, time, charge_id)
        self.dispute_events: list = []

    # -- cards ---------------------------------------------------------------------------------

    def _new_card(self, rng, country: str, at: datetime, *, exp: Optional[date] = None, brand=None, last4=None) -> dict:
        if exp is None:
            y, m = divmod(at.year * 12 + at.month - 1 + rng.randint(26, 56), 12)
            exp = _month_end(y, m + 1)
        return {
            'brand': brand or rng.choices(['visa', 'mastercard', 'amex', 'discover'], [58, 30, 9, 3])[0],
            'funding': rng.choices(['credit', 'debit', 'prepaid'], [66, 32, 2])[0],
            'country': country if rng.random() < 0.95 else 'US',
            'last4': last4 or f'{rng.randint(0, 9999):04d}',
            'exp': exp,
        }

    def _schedule_replace(self, st: _State) -> None:
        """Most customers update a card before it expires (account updater, a reminder email). Some wait to fail."""
        if st.card.get('keep'):
            st.replace_at = None
            return
        exp = st.card['exp']
        st.replace_at = (_at(exp, 10) - timedelta(days=st.rng.randint(2, 28))) if st.rng.random() < 0.72 else None

    def _roll_card(self, st: _State, t: datetime) -> None:
        if st.replace_at and t >= st.replace_at:
            st.card = self._new_card(st.rng, st.spec.country, st.replace_at)
            self._schedule_replace(st)

    # -- ids -----------------------------------------------------------------------------------

    def _evt(self) -> str:
        self.n_evt += 1
        return f'evt_1BD{self.n_evt:06d}'

    # -- charge / invoice builders -------------------------------------------------------------

    def _usd_minor(self, minor: int, currency: str, day: date) -> int:
        return int(round(minor * self.fx.rate_on(currency, day)))

    def _charge(self, st, sub, inv_id, plan_cur, amount, t, *, ok, method='card', reason=None, code=None, ch_id=None):
        spec = st.spec
        st.n_ch += 1
        cid = ch_id or f'ch_3{spec.stem}_{st.n_ch}'
        base = {
            'id': cid, 'object': 'charge', 'customer': 'cus_Q' + spec.stem, 'invoice': inv_id, 'amount': amount,
            'currency': plan_cur, 'amount_refunded': 0, 'refunded': False, 'disputed': False, 'created': _unix(t),
            'livemode': True, 'payment_intent': 'pi_' + cid[3:], 'description': 'Subscription payment',
        }
        if method == 'card':
            c = st.card
            base['payment_method_details'] = {'type': 'card', 'card': {
                'brand': c['brand'], 'funding': c['funding'], 'country': c['country'], 'last4': c['last4'],
                'exp_month': c['exp'].month, 'exp_year': c['exp'].year}}
        else:
            base['payment_method_details'] = {'type': method, method: {'country': spec.country}}
        if not ok:
            return {**base, 'status': 'failed', 'paid': False, 'failure_code': code or 'card_declined',
                    'outcome': {'type': 'issuer_declined', 'reason': reason, 'risk_level': 'normal'},
                    'balance_transaction': None}
        usd = self._usd_minor(amount, plan_cur, t.date())
        if method == 'card':
            fee = int(usd * 0.029 + 30) + (int(usd * 0.01) if st.card['country'] != 'US' else 0)
        else:
            fee = min(int(usd * 0.008), 500)
        return {**base, 'status': 'succeeded', 'paid': True, 'failure_code': None,
                'outcome': {'type': 'authorized', 'reason': None, 'risk_level': 'normal'},
                'balance_transaction': {'id': 'txn_' + cid[3:], 'amount': usd, 'currency': 'usd', 'fee': fee, 'net': usd - fee}}

    def _invoice(self, st, sub, inv_id, cur, total, t0, period_end, *, reason, status, paid_at=None, attempts=0,
                 next_attempt=None, due=None, method='charge_automatically'):
        paid = total if status == 'paid' else 0
        return {
            'id': inv_id, 'object': 'invoice', 'customer': 'cus_Q' + st.spec.stem, 'subscription': sub['id'],
            'status': status, 'currency': cur, 'total': total, 'amount_due': total, 'amount_paid': paid,
            'amount_remaining': 0 if status == 'paid' else total, 'collection_method': method,
            'billing_reason': reason, 'attempt_count': attempts, 'auto_advance': status == 'open',
            'due_date': _unix(due) if due else None, 'next_payment_attempt': _unix(next_attempt) if next_attempt else None,
            'created': _unix(t0), 'livemode': True, 'period_start': _unix(t0), 'period_end': _unix(period_end),
            'status_transitions': {'finalized_at': _unix(t0), 'paid_at': _unix(paid_at) if paid_at else None},
        }

    def _zero_invoice(self, st, sub, cur, t, reason, tag):
        st.n_inv += 1
        inv = self._invoice(st, sub, f'in_1{st.spec.stem}{tag}_{st.n_inv}', cur, 0, t, t, reason=reason, status='paid', paid_at=t)
        self.data.invoices.append(inv)

    # -- one billing cycle ---------------------------------------------------------------------

    def _bill(self, st: _State, sub: dict, ss: SubSpec, plan: Plan, k: int, is_last: bool, t0: datetime,
              period_end: datetime, amount: int) -> dict:
        rng, spec = st.rng, st.spec
        script = ss.script
        st.n_inv += 1
        inv_id = script.get('invoice_ids', {}).get('last' if is_last else k) or f'in_1{spec.stem}{ss.suffix}_{st.n_inv}'
        reason = 'subscription_create' if (k == 0 and not ss.trial_days and not plan.metered) else 'subscription_cycle'
        cur = plan.currency

        # a 100% comped period: invoices exist, money never moves (MRR still counts, which is the point of the silent-churn rule)
        if ss.comped_from and t0 >= ss.comped_from:
            self.data.invoices.append(self._invoice(st, sub, inv_id, cur, 0, t0, period_end, reason=reason, status='paid', paid_at=t0))
            return {'outcome': 'paid', 'failed': False}

        if ss.pay == 'invoice':
            return self._bill_by_invoice(st, sub, ss, plan, k, t0, period_end, amount, inv_id, reason)

        n_fail_script = script.get('fail', {}).get(k, script.get('fail', {}).get('last') if is_last else None)
        offsets = [timedelta(hours=1), timedelta(days=3, hours=1), timedelta(days=5, hours=1), timedelta(days=7, hours=1)]
        beh = spec.behaviour
        p_first = {'reliable': 0.014, 'flaky': 0.09, 'troubled': 0.22}[beh]
        p_retry = {'reliable': 0.20, 'flaky': 0.38, 'troubled': 0.62}[beh]

        charges, attempts, paid_on, pending, next_attempt = [], 0, None, False, None
        for i, off in enumerate(offsets):
            t = t0 + off
            if t > self.sync_at:
                pending, next_attempt = True, t
                break
            self._roll_card(st, t)
            expired = st.card['exp'] < t.date()
            if n_fail_script is not None:
                fail = True if n_fail_script < 0 else i < n_fail_script
            elif expired:
                fail = rng.random() < 0.95
            else:
                fail = rng.random() < (p_first if i == 0 else p_retry)
            attempts += 1
            ids = script.get('charge_ids', {})
            ch_id = ids.get(('last' if is_last else k, i))
            if fail:
                reason_code = script.get('fail_reason') or ('expired_card' if expired else rng.choice(FAIL_REASONS))
                code = 'expired_card' if reason_code == 'expired_card' else 'card_declined'
                charges.append(self._charge(st, sub, inv_id, cur, amount, t, ok=False, reason=reason_code, code=code, ch_id=ch_id))
                if (expired or reason_code in ('lost_card',)) and not script.get('no_card_update') and rng.random() < 0.55:
                    st.replace_at = t + timedelta(hours=6)       # customer fixes the card before the next retry
            else:
                ch = self._charge(st, sub, inv_id, cur, amount, t, ok=True, ch_id=ch_id)
                self._refund_or_dispute(st, ch, t, script)
                charges.append(ch)
                paid_on = t
                break

        dead = paid_on is None and not pending
        if paid_on:
            status = 'paid'
        elif pending:
            status = 'open'
        else:
            status = 'uncollectible'
        inv = self._invoice(st, sub, inv_id, cur, amount, t0, period_end, reason=reason, status=status, paid_at=paid_on,
                            attempts=attempts, next_attempt=next_attempt if (pending and attempts) else None)
        self.data.invoices.append(inv)
        self.data.charges.extend(charges)
        failed_any = any(c['status'] == 'failed' for c in charges)
        if status == 'open' and attempts:
            st.open_failed_invoice = True
        return {'outcome': 'dead' if dead else ('pending' if pending else 'paid'), 'failed': failed_any,
                'dead_on': (t0 + offsets[-1] + timedelta(hours=4)) if dead else None, 'attempts': attempts}

    def _bill_by_invoice(self, st, sub, ss, plan, k, t0, period_end, amount, inv_id, reason) -> dict:
        """Invoiced customers (bank transfer): invoice, 30 days to pay, some pay late."""
        rng, spec = st.rng, st.spec
        due = t0 + timedelta(days=30)
        script = ss.script
        if script.get('overdue_days') is not None and period_end > self.sync_at:
            pay_t = None                                              # still unpaid on the sample day
        else:
            r = rng.random()
            delta = rng.randint(-6, 2) if r < 0.72 else rng.randint(6, 38)
            pay_t = due + timedelta(days=delta, hours=rng.randint(0, 6))
        method = {'US': 'us_bank_account', 'CA': 'us_bank_account', 'GB': 'bacs_debit', 'AU': 'us_bank_account'}.get(spec.country, 'sepa_debit')
        if pay_t is not None and pay_t <= self.sync_at:
            ch = self._charge(st, sub, inv_id, plan.currency, amount, pay_t, ok=True, method=method)
            self._refund_or_dispute(st, ch, pay_t, script)
            self.data.charges.append(ch)
            inv = self._invoice(st, sub, inv_id, plan.currency, amount, t0, period_end, reason=reason, status='paid',
                                paid_at=pay_t, attempts=1, due=due, method='send_invoice')
        else:
            inv = self._invoice(st, sub, inv_id, plan.currency, amount, t0, period_end, reason=reason, status='open',
                                attempts=0, due=due, method='send_invoice')
        self.data.invoices.append(inv)
        return {'outcome': 'paid', 'failed': False}

    def _refund_or_dispute(self, st, ch, t, script) -> None:
        if script.get('no_refunds'):
            return
        roll = st.rng.random()
        if roll < 0.011:
            when = t + timedelta(days=st.rng.randint(2, 25))
            if when <= self.sync_at:
                ch.update({'refunded': True, 'amount_refunded': ch['amount']})
                self.refund_events.append((when, ch['id']))
        elif roll < 0.026:
            when = t + timedelta(days=st.rng.randint(2, 25))
            if when <= self.sync_at:
                ch.update({'amount_refunded': ch['amount'] // 2})
                self.refund_events.append((when, ch['id']))

    # -- one subscription, played forward ------------------------------------------------------

    def _run_sub(self, st: _State, ss: SubSpec) -> dict:
        spec, rng = st.spec, st.rng
        plan = PLANS[ss.plan]
        cur = plan.currency
        step = 12 if plan.interval == 'year' else 1
        sid, iid = f'sub_1{spec.stem}{ss.suffix}', f'si_1{spec.stem}{ss.suffix}'
        start = ss.start
        trial_end = start + timedelta(days=ss.trial_days) if ss.trial_days else None
        anchor = trial_end or start

        price = {'id': plan.price_id, 'product': plan.product, 'currency': cur, 'nickname': plan.nickname,
                 'unit_amount': plan.unit_minor, 'billing_scheme': 'per_unit',
                 'recurring': {'interval': plan.interval, 'interval_count': 1,
                               'usage_type': 'metered' if plan.metered else 'licensed'}}
        item = {'id': iid, 'quantity': None if plan.metered else ss.qty, 'price': price}
        sub = {
            'id': sid, 'object': 'subscription', 'customer': 'cus_Q' + spec.stem, 'status': 'active',
            'collection_method': 'send_invoice' if ss.pay == 'invoice' else 'charge_automatically',
            'days_until_due': 30 if ss.pay == 'invoice' else None, 'currency': cur, 'start_date': _unix(start),
            'created': _unix(start), 'cancel_at_period_end': False, 'cancel_at': None, 'canceled_at': None, 'ended_at': None,
            'cancellation_details': {'reason': None, 'feedback': None},
            'trial_start': _unix(start) if trial_end else None, 'trial_end': _unix(trial_end) if trial_end else None,
            'default_payment_method': None, 'schedule': None, 'livemode': True, 'items': {'data': [item]},
        }
        self.data.subscriptions.append(sub)
        result = {'sub': sub, 'end': None, 'ended_at': None}

        def finish(period):
            item['current_period_start'], item['current_period_end'] = _unix(period[0]), _unix(period[1])
            sub['default_payment_method'] = 'pm_' + spec.stem if (st.has_pm and ss.pay == 'card') else None

        if trial_end or plan.metered:
            self._zero_invoice(st, sub, cur, start, 'subscription_create', ss.suffix)

        # ---- trial handling -------------------------------------------------------------------
        if trial_end and trial_end > self.sync_at:
            sub['status'] = 'trialing'
            finish((start, trial_end))
            return result
        if trial_end:
            if not st.has_pm:
                converts = ss.converts if ss.converts is not None else rng.random() < 0.4
                if converts:
                    st.has_pm = True
                    st.card = self._new_card(rng, spec.country, trial_end - timedelta(days=2))
                    self._schedule_replace(st)
                else:
                    if ss.pause_if_unconverted:
                        sub['status'] = 'paused'
                    else:
                        sub.update({'status': 'canceled', 'ended_at': _unix(trial_end), 'canceled_at': _unix(trial_end),
                                    'cancellation_details': {'reason': 'payment_failed', 'feedback': None}})
                        result.update(end='trial_lapsed', ended_at=trial_end)
                    finish((start, trial_end))
                    return result
            elif ss.converts is False:
                sub.update({'status': 'canceled', 'ended_at': _unix(trial_end), 'canceled_at': _unix(trial_end - timedelta(days=3)),
                            'cancellation_details': {'reason': 'cancellation_requested', 'feedback': rng.choice(CANCEL_FEEDBACK)}})
                result.update(end='voluntary', ended_at=trial_end)
                finish((start, trial_end))
                return result

        # ---- billing cycles -------------------------------------------------------------------
        k = 1 if plan.metered else 0
        last_period = (start, _add_months(anchor, step) if plan.metered else anchor)
        failed_last = False
        usage_base = ss.script.get('tickets_base', 9000)
        while True:
            t0 = _add_months(anchor, k * step)
            if t0 > self.sync_at:
                break
            period_end = _add_months(anchor, (k + 1) * step)
            is_last = period_end > self.sync_at
            if plan.metered:
                tickets = int(usage_base * (1.035 ** k) * rng.uniform(0.93, 1.07))
                amount = tickets * plan.unit_minor
            else:
                amount = plan.unit_minor * ss.qty
            res = self._bill(st, sub, ss, plan, k, is_last, t0, period_end, amount)
            last_period = (t0, period_end)

            if res['outcome'] == 'dead':                                  # every retry failed: involuntary churn
                sub.update({'status': 'canceled', 'ended_at': _unix(res['dead_on']), 'canceled_at': _unix(res['dead_on']),
                            'cancellation_details': {'reason': 'payment_failed', 'feedback': None}})
                result.update(end='involuntary', ended_at=res['dead_on'])
                finish(last_period)
                return result
            if res['outcome'] == 'pending' and res.get('attempts'):
                sub['status'] = 'past_due'
            failed_last = res['failed']

            click = self._churn_click(st, ss, plan, k, t0, period_end, failed_last)
            if click:
                sub['canceled_at'] = _unix(click)
                sub['cancellation_details'] = {'reason': 'cancellation_requested',
                                               'feedback': ss.cancel_feedback or rng.choice(CANCEL_FEEDBACK)}
                if period_end <= self.sync_at:
                    sub.update({'status': 'canceled', 'ended_at': _unix(period_end)})
                    result.update(end='voluntary', ended_at=period_end)
                else:
                    sub.update({'cancel_at_period_end': True, 'cancel_at': _unix(period_end)})
                    result.update(end='pending')
                finish(last_period)
                return result
            k += 1

        finish(last_period)
        return result

    def _churn_click(self, st, ss, plan, k, t0, period_end, failed_last) -> Optional[datetime]:
        if ss.cancel_click is not None:
            return ss.cancel_click if t0 <= ss.cancel_click < period_end else None
        if ss.no_churn or st.spec.behaviour == 'locked':
            return None
        rng = st.rng
        h = HAZARD[ss.plan] * (1.5 if k < 3 else (0.75 if k >= 12 else 1.0)) + (0.03 if failed_last else 0.0)
        if plan.interval == 'year':
            h = HAZARD[ss.plan] * (1.0 if k else 0.6)
        if rng.random() >= h:
            return None
        if plan.interval == 'year':
            click = period_end - timedelta(days=rng.randint(3, 50))
        else:
            span = max(3, (period_end - t0).days - 3)
            click = t0 + timedelta(days=rng.randint(2, span), hours=rng.randint(0, 20))
        return click if click <= self.sync_at else None

    # -- a customer ----------------------------------------------------------------------------

    def build(self, spec: CustSpec) -> None:
        rng = random.Random(f'{self.seed}/{spec.stem}')
        card = spec.card or self._new_card(rng, spec.country, spec.signup)
        st = _State(spec=spec, rng=rng, has_pm=spec.has_pm, card=card)
        self._schedule_replace(st)

        cust = {
            'id': 'cus_Q' + spec.stem, 'object': 'customer', 'name': spec.name, 'email': spec.email, 'phone': spec.phone,
            'address': {'country': spec.country, 'city': spec.city}, 'created': _unix(spec.signup - timedelta(minutes=3)),
            'currency': spec.currency, 'delinquent': False, 'metadata': dict(spec.metadata),
            'invoice_settings': {'default_payment_method': None}, 'default_source': None, 'livemode': True,
        }
        self.data.customers.append(cust)

        queue = list(spec.subs)
        followups = 0
        while queue:
            ss = queue.pop(0)
            res = self._run_sub(st, ss)
            if not spec.allow_followups or followups >= 2 or ss.suffix:
                continue
            ended = res.get('ended_at')
            kind = res.get('end')
            plan_key = ss.plan
            if kind == 'voluntary' and plan_key == 'starter' and rng.random() < 0.22:
                nxt = SubSpec('team_usd', rng.randint(3, 8), ended, suffix='u')           # upgrade: ends and restarts the same instant
                queue.append(nxt)
                followups += 1
            elif kind in ('voluntary', 'involuntary') and ended and rng.random() < (0.18 if kind == 'involuntary' else 0.06):
                gap = timedelta(days=rng.randint(25, 140))
                if ended + gap < self.sync_at - timedelta(days=3):
                    queue.append(SubSpec(plan_key, ss.qty, ended + gap, suffix='r', pay=ss.pay, no_churn=False))
                    followups += 1

        cust['invoice_settings']['default_payment_method'] = 'pm_' + spec.stem if st.has_pm else None
        cust['delinquent'] = bool(st.open_failed_invoice)


# =============================================================================
# the cast (profile): hand written so every number in the profile is true
# =============================================================================

def acme_card_expiry(as_of: date) -> date:
    """Customer 1's card expires at a month end. Profile: 24 days out (2026-11-30). On other days: the month end
    closest to 24 days that is still inside the 30 day alert window."""
    cands = [_month_end(d.year, d.month) for d in (as_of, as_of + timedelta(days=24))]
    cands = [c for c in cands if 0 <= (c - as_of).days <= 30]
    return min(cands, key=lambda c: abs((c - as_of).days - 24)) if cands else _month_end(as_of.year, as_of.month)


def _cast_specs(as_of: date) -> tuple[list, dict]:
    A = as_of
    exp = acme_card_expiry(A)
    berg_cycle = _at(A - timedelta(days=5), 0, 42)                                         # attempts on A-5, A-2 and A (01:42 UTC)
    berg_start = _add_months(berg_cycle, -11)
    chen_end = _at(A + timedelta(days=9), 8, 20)                                           # subscription ends in 9 days
    chen_start = _add_months(chen_end, -8)

    acme01 = CustSpec(
        'Acme01', 'Acme Robotics', 'billing@acmerobotics.com', '+14125550117', 'US', 'Pittsburgh', 'usd',
        _at(A - timedelta(days=600), 15, 12),
        [SubSpec('business_yearly', 1, _at(A - timedelta(days=600), 15, 12), no_churn=True,
                 script={'no_refunds': True, 'invoice_ids': {}})],
        card={'brand': 'visa', 'funding': 'credit', 'country': 'US', 'last4': '4242', 'exp': exp, 'keep': True},
        metadata={'bd_org_id': 'org_acme', 'source': 'sales_led'}, allow_followups=False, tag='healthy, card expiring')
    acme02 = CustSpec(
        'Acme02', 'Acme Labs', 'labs-billing@acmerobotics.com', '+14125550163', 'US', 'Pittsburgh', 'usd',
        _at(A - timedelta(days=420), 9, 40),
        [SubSpec('team_usd', 5, _at(A - timedelta(days=420), 9, 40), no_churn=True, script={'no_refunds': True})],
        card={'brand': 'mastercard', 'funding': 'credit', 'country': 'US', 'last4': '5454', 'exp': _month_end(A.year + 2, 8), 'keep': True},
        metadata={'bd_org_id': 'org_acme', 'source': 'self_serve'}, allow_followups=False, tag='healthy, shares an account')
    berg = CustSpec(
        'Berg03', 'Bergmann GmbH', 'buchhaltung@bergmann-gmbh.de', '+493023125774', 'DE', 'Berlin', 'eur', berg_start,
        [SubSpec('team_eur', 1, berg_start, no_churn=True, script={
            'no_refunds': True, 'fail_reason': 'insufficient_funds', 'no_card_update': True,
            'fail': {3: 1, 'last': -1},
            'invoice_ids': {'last': 'in_1Berg03'},
            'charge_ids': {('last', 0): 'ch_3Berg_a', ('last', 1): 'ch_3Berg_b', ('last', 2): 'ch_3Berg_c'}})],
        card={'brand': 'mastercard', 'funding': 'debit', 'country': 'DE', 'last4': '8210', 'exp': _month_end(A.year + 1, 3), 'keep': True},
        metadata={'bd_org_id': 'org_bergmann', 'source': 'self_serve'}, allow_followups=False, tag='payment crisis')
    chen = CustSpec(
        'Chen04', 'Jun Chen', 'jun.chen88@gmail.com', '+16045550138', 'CA', 'Vancouver', 'usd', chen_start,
        [SubSpec('starter', 1, chen_start, cancel_click=_at(A - timedelta(days=12), 21, 5), cancel_feedback='switched_service',
                 script={'no_refunds': True})],
        card={'brand': 'visa', 'funding': 'debit', 'country': 'CA', 'last4': '1881', 'exp': _month_end(A.year + 2, 5), 'keep': True},
        metadata={'source': 'self_serve'}, allow_followups=False, tag='cancelling')
    dawn_start = _at(A - timedelta(days=10), 14, 5)
    dawn = CustSpec(
        'Dawn05', 'Dawn Studio', 'hello@dawnstudio.co', '+15125550126', 'US', 'Austin', 'usd', dawn_start,
        [SubSpec('pro_trial', 1, dawn_start, trial_days=TRIAL_DAYS)], has_pm=False,
        metadata={'source': 'self_serve', 'campaign': 'pro-trial-launch'}, allow_followups=False, tag='trial ending, no card')
    delta_start = _at(A - timedelta(days=250), 10, 15)
    delta = CustSpec(
        'Delta06', 'Delta Freight', 'finance@deltafreight.io', '+19015550181', 'US', 'Memphis', 'usd', delta_start,
        [SubSpec('freight', 1, delta_start, no_churn=True, script={'tickets_base': 9600, 'no_refunds': True})],
        card={'brand': 'amex', 'funding': 'credit', 'country': 'US', 'last4': '1005', 'exp': _month_end(A.year + 3, 2), 'keep': True},
        metadata={'bd_org_id': 'org_delta', 'source': 'sales_led'}, allow_followups=False, tag='usage based')
    cast = {'acme_robotics': 'cus_QAcme01', 'acme_labs': 'cus_QAcme02', 'bergmann': 'cus_QBerg03',
            'jun_chen': 'cus_QChen04', 'dawn_studio': 'cus_QDawn05', 'delta_freight': 'cus_QDelta06'}
    return [acme01, acme02, berg, chen, dawn, delta], cast


# =============================================================================
# the long tail
# =============================================================================

def _signup_days(rng, start: date, as_of: date, n: int) -> list[date]:
    last = as_of - timedelta(days=1)
    days = [start + timedelta(days=i) for i in range((last - start).days + 1)]
    weights = []
    for d in days:
        m = (d.year - start.year) * 12 + d.month - start.month
        rate = 3 + 8 * (1 - math.exp(-m / 9))
        w = rate * SEASON[d.month - 1] / calendar.monthrange(d.year, d.month)[1]
        weights.append(w * (0.25 if d.weekday() >= 5 else 1.0))
    return sorted(rng.choices(days, weights, k=n))


def _person(rng) -> tuple[str, str]:
    return rng.choice(FIRST), rng.choice(LAST)


def _brand(rng, used: set, sector: str) -> tuple[str, str]:
    for _ in range(200):
        b = rng.choice(BRANDS)
        s = rng.choice(SECTORS[sector])
        if (b, s) not in used:
            used.add((b, s))
            return b, s
    raise RuntimeError('ran out of company names')


def _stem(brand: str, n: int) -> str:
    return f'{"".join(ch for ch in brand if ch.isalnum())[:5].capitalize()}{n:02d}'


def _seats(rng) -> int:
    return max(2, min(40, int(round(rng.lognormvariate(math.log(5.5), 0.62)))))


def _tail_specs(as_of: date, seed: int, n_tail: int, n_pro: int, start: date) -> list[CustSpec]:
    rng = random.Random(f'{seed}/tail')
    used: set = set()
    domains: set = set()
    specs: list[CustSpec] = []
    A = as_of

    def mk_domain(brand, sector, country) -> str:
        base = f'{brand.lower()}{sector.lower()}' if rng.random() < 0.5 else brand.lower()
        tld = rng.choice(TLD[country])
        d = f'{base}.{tld}'
        while d in domains:
            d = f'{base}{rng.randint(2, 9)}.{tld}'
        domains.add(d)
        return d

    def at_signup(day: date, lo=7, hi=20) -> datetime:
        return _at(day, rng.randint(lo, hi), rng.randint(0, 59), rng.randint(0, 59))

    seg_keys = ['solo', 'smb', 'biz', 'eu', 'uk', 'metered']
    seg_w = [14, 53, 11, 12, 6, 4]
    days = _signup_days(rng, start, A, n_tail)

    pending: list[dict] = []
    for day in days:
        seg = rng.choices(seg_keys, seg_w)[0]
        pending.append({'day': day, 'seg': seg})

    # reserved: invoiced (bank transfer) customers, one of them overdue today
    biz_idx = [i for i, p in enumerate(pending) if p['seg'] == 'biz']
    for j, i in enumerate(biz_idx):
        pending[i]['pay'] = 'invoice' if j % 3 == 0 else 'card'

    # pro trial cohort (separate from n_tail): last ~97 days
    cohort_days = []
    for off in (12, 7, 3):                                 # still trialing today: ends in 2, 7 and 11 days
        cohort_days.append((A - timedelta(days=off), off))
    lo = A - timedelta(days=PRO_TRIAL_LAUNCH_DAYS_BEFORE)
    for _ in range(max(0, n_pro - 3)):
        cohort_days.append((lo + timedelta(days=rng.randint(0, PRO_TRIAL_LAUNCH_DAYS_BEFORE - 16)), None))

    order = [(p['day'], 'tail', p) for p in pending] + [(d, 'pro', off) for d, off in cohort_days]
    order.sort(key=lambda x: x[0])
    seq = 7                                                # 01..06 are the cast

    def person_email(first, last, domain) -> str:
        style = rng.choice(['first.last', 'first.last', 'finance', 'billing', 'accounts', 'ops', 'first'])
        local = {'first.last': f'{first}.{last}', 'finance': 'finance', 'billing': 'billing', 'accounts': 'accounts',
                 'ops': 'ops', 'first': first}[style]
        return f'{local.lower()}@{domain}'

    sibling_queue: list[tuple[date, CustSpec]] = []

    for day, kind, p in order:
        first, last = _person(rng)
        signup = at_signup(day)
        meta = {'bd_org_id': f'org_{rng.randint(10**5, 10**6 - 1):06d}',
                'source': rng.choices(['self_serve', 'sales_led', 'partner'], [66, 24, 10])[0]}

        if kind == 'pro':
            country = rng.choices(['US', 'CA', 'GB', 'AU'], [70, 10, 14, 6])[0]
            brand, sector = _brand(rng, used, 'smb')
            domain = mk_domain(brand, 'studio' if rng.random() < 0.5 else '', country if country != 'GB' else 'US')
            stem = _stem(brand, seq)
            seq += 1
            has_pm = rng.random() < 0.45
            off = p
            if off is not None:
                signup = _at(day, 9 + off % 8, 10 + off, 30)
                has_pm = off != 7                          # exactly one of the three open trials has no card
            cur = 'usd'
            spec = CustSpec(stem, f'{brand} {rng.choice(["Studio", "Labs", "Co"])}', person_email(first, last, domain),
                            _phone(rng, country), country, rng.choice(CITIES[country]), cur, signup,
                            [SubSpec('pro_trial', 1, signup, trial_days=TRIAL_DAYS,
                                     converts=(True if (off is not None and has_pm) else None),
                                     pause_if_unconverted=False)],
                            has_pm=has_pm, metadata={**meta, 'campaign': 'pro-trial-launch'}, tag='pro trial')
            specs.append(spec)
            continue

        seg, pay = p['seg'], p.get('pay', 'card')
        if seg == 'solo':
            country = rng.choices(['US', 'CA', 'GB', 'AU', 'DE'], [66, 10, 12, 7, 5])[0]
            domain = rng.choice(FREE_MAIL)
            email = f'{first}.{last}{rng.randint(1, 99) if rng.random() < .6 else ""}@{domain}'.lower()
            name, cur = f'{first} {last}', {'GB': 'gbp', 'DE': 'eur'}.get(country, 'usd')
            plan = {'gbp': 'team_gbp', 'eur': 'team_eur'}.get(cur) if rng.random() < 0.25 else 'starter'
            plan = plan or 'starter'
            if plan == 'starter':
                cur = 'usd'
            qty = 1
            stem = _stem(last, seq)
            subs = [SubSpec(plan, qty, signup)]
            behaviour = rng.choices(['reliable', 'flaky', 'troubled'], [70, 24, 6])[0]
            spec = CustSpec(stem, name, email, _phone(rng, country), country, rng.choice(CITIES[country]), cur, signup,
                            subs, behaviour, metadata=meta, tag='solo')
            seq += 1
            specs.append(spec)
            continue

        if seg == 'metered':
            brand, sector = _brand(rng, used, 'logistics')
            country = 'US'
            domain = mk_domain(brand, sector, country)
            stem = _stem(brand, seq)
            spec = CustSpec(stem, f'{brand} {sector}', person_email(first, last, domain), _phone(rng, country), country,
                            rng.choice(CITIES[country]), 'usd', signup,
                            [SubSpec('freight', 1, signup, script={'tickets_base': rng.randint(2500, 14000)})],
                            metadata=meta, tag='metered')
            seq += 1
            specs.append(spec)
            continue

        country = {'eu': rng.choices(['DE', 'FR', 'NL', 'IE', 'ES', 'IT'], [35, 20, 15, 10, 10, 10])[0],
                   'uk': 'GB'}.get(seg) or rng.choices(['US', 'CA', 'AU'], [82, 11, 7])[0]
        cur = {'DE': 'eur', 'FR': 'eur', 'NL': 'eur', 'IE': 'eur', 'ES': 'eur', 'IT': 'eur', 'GB': 'gbp'}.get(country, 'usd')
        brand, sector = _brand(rng, used, 'smb')
        domain = mk_domain(brand, sector, country)
        stem = _stem(brand, seq)
        name = f'{brand} {sector}' + (' GmbH' if country == 'DE' else ' Ltd' if country == 'GB' else '')
        if seg == 'biz':
            qty = rng.choices([1, 2, 3, 4], [60, 20, 12, 8])[0]
            plan = 'business_yearly'
            cur = 'usd'
            country = country if country in ('US', 'CA', 'AU', 'GB') else 'US'
        elif cur == 'eur':
            plan, qty = 'team_eur', 1
        elif cur == 'gbp':
            plan, qty = 'team_gbp', 1
        else:
            plan, qty = 'team_usd', _seats(rng)
        pay_mode = pay if seg == 'biz' else 'card'
        behaviour = rng.choices(['reliable', 'flaky', 'troubled'], [80, 15, 5])[0]
        subs = [SubSpec(plan, qty, signup, pay=pay_mode)]
        if pay_mode == 'card' and rng.random() < 0.035:           # a failed first attempt on the latest cycle: dunning in flight, or recovered
            subs[0].script['fail'] = {'last': rng.choice([1, 1, 2])}
        # an add-on subscription later on (another team at the same company)
        if plan == 'team_usd' and qty >= 5 and rng.random() < 0.10:
            add_at = signup + timedelta(days=rng.randint(90, 280))
            if add_at < _at(A, 0) - timedelta(days=35):
                subs.append(SubSpec('team_usd', rng.randint(2, 6), add_at, suffix='b'))
        spec = CustSpec(stem, name, person_email(first, last, domain), _phone(rng, country), country,
                        rng.choice(CITIES[country]), cur, signup, subs, behaviour, metadata=meta,
                        tag='invoiced' if pay_mode == 'invoice' else seg)
        seq += 1
        specs.append(spec)

        # a second stripe customer at the same company (a team that bought separately) -> one account, two customers
        if seg in ('smb', 'eu') and rng.random() < 0.075 and plan != 'business_yearly':
            f2, l2 = _person(rng)
            s2 = signup + timedelta(days=rng.randint(45, 200))
            if s2 < _at(A, 0) - timedelta(days=20):
                dept = rng.choice(DEPTS)
                sib_plan, sib_qty = (plan, 1) if cur != 'usd' else ('team_usd', rng.randint(2, 8))
                sib = CustSpec(_stem(brand, seq), f'{brand} {sector} {dept}', f'{f2}.{l2}@{domain}'.lower(),
                               _phone(rng, country), country, spec.city, cur, s2, [SubSpec(sib_plan, sib_qty, s2)],
                               rng.choices(['reliable', 'flaky'], [85, 15])[0], metadata=meta, tag='sibling')
                seq += 1
                specs.append(sib)

    # one trial that ended without a card and was paused instead of cancelled
    for sp in specs:
        if sp.tag == 'pro trial' and not sp.has_pm and sp.subs[0].converts is None and sp.signup < _at(A - timedelta(days=30), 0):
            sp.subs[0].converts, sp.subs[0].pause_if_unconverted = False, True
            break

    # ---- scripted stories in the long tail --------------------------------------------------------
    # 1. a parent company with two subsidiaries on different domains -> linked by a MANUAL account
    p1 = _at(A - timedelta(days=210), 11, 20)
    p2 = _at(A - timedelta(days=150), 16, 5)
    h1 = CustSpec(_stem('Halvorsen', seq), 'Halvorsen Logistics', 'accounts@halvorsenlogistics.com', '+16125550142', 'US',
                  'Minneapolis', 'usd', p1, [SubSpec('team_usd', 14, p1, no_churn=True)], metadata={'bd_org_id': 'org_halvorsen', 'source': 'sales_led'},
                  tag='manual account')
    seq += 1
    h2 = CustSpec(_stem('Halvorsen', seq), 'Halvorsen Fjord Shipping', 'finance@halvorsen-fjord.nl', '+31612345678', 'NL',
                  'Rotterdam', 'eur', p2, [SubSpec('team_eur', 1, p2, no_churn=True)], metadata={'bd_org_id': 'org_halvorsen', 'source': 'sales_led'},
                  tag='manual account')
    seq += 1
    specs += [h1, h2]

    # 2. comped partner account: subscription active, 100% coupon, no money for ~70 days (silent churn rule)
    c_start = _at(A - timedelta(days=300), 10, 30)
    specs.append(CustSpec(_stem('Pinecrest', seq), 'Pinecrest Veterinary', 'office@pinecrestvet.com', '+13035550155', 'US',
                          'Denver', 'usd', c_start, [SubSpec('team_usd', 6, c_start, no_churn=True, comped_from=_at(A - timedelta(days=70), 0))],
                          metadata={'bd_org_id': 'org_pinecrest', 'source': 'partner', 'note': 'partner discount'}, tag='comped'))
    seq += 1

    # 3. invoiced customer, 41 days overdue (bank transfer promised, never arrived)
    specs.append(CustSpec(_stem('Ironbark', seq), 'Ironbark Capital', 'ap@ironbarkcapital.com', '+12125550175', 'US', 'Boston', 'usd',
                          _at(A - timedelta(days=65 + 365), 9, 15),
                          [SubSpec('business_yearly', 2, _at(A - timedelta(days=65 + 365), 9, 15), pay='invoice', no_churn=True,
                                   script={'overdue_days': 35})],
                          metadata={'bd_org_id': 'org_ironbark', 'source': 'sales_led'}, allow_followups=False, tag='overdue'))
    seq += 1
    return specs


# =============================================================================
# public entry point
# =============================================================================

def generate(as_of: date = DEFAULT_AS_OF, *, seed: int = 2026, n_tail: int = 200, n_pro_trials: int = 16) -> BrightDeskData:
    gen = _Gen(as_of, seed)
    cast_specs, cast = _cast_specs(as_of)
    tail = _tail_specs(as_of, seed, n_tail, n_pro_trials, gen.start)

    for spec in cast_specs + tail:
        gen.build(spec)
    gen.data.cast = cast
    gen.data.manual_account = {'name': 'Halvorsen Group',
                               'customers': [s.stem for s in tail if s.tag == 'manual account']}
    gen.data.manual_account['customers'] = ['cus_Q' + s for s in gen.data.manual_account['customers']]

    _plant_disputes(gen)
    _build_events(gen)
    d = gen.data
    d.customers.sort(key=lambda c: c['created'])
    d.subscriptions.sort(key=lambda s: s['created'])
    d.invoices.sort(key=lambda i: i['created'])
    d.charges.sort(key=lambda c: c['created'])
    d.notes = {'sync_at': gen.sync_at.isoformat(), 'start': gen.start.isoformat()}
    return d


def _plant_disputes(gen: _Gen) -> None:
    """One dispute in the last 30 days (so the dispute alert fires), two older ones."""
    rng = random.Random(f'{gen.seed}/disputes')
    A = gen.as_of
    cast_ids = set(gen.data.cast.values())
    eligible = [c for c in gen.data.charges
                if c['status'] == 'succeeded' and not c['refunded'] and not c['amount_refunded']
                and c['customer'] not in cast_ids and 5_000 <= c['amount'] <= 60_000 and c['currency'] == 'usd']
    windows = [(A - timedelta(days=26), A - timedelta(days=12)), (A - timedelta(days=210), A - timedelta(days=190)),
               (A - timedelta(days=330), A - timedelta(days=310))]
    for lo, hi in windows:
        pool = [c for c in eligible if _at(lo, 0).timestamp() <= c['created'] <= _at(hi, 23).timestamp()]
        if pool:
            ch = rng.choice(pool)
            ch['disputed'] = True
            when = datetime.fromtimestamp(ch['created'], UTC) + timedelta(days=rng.randint(6, 11))
            gen.dispute_events.append((min(when, gen.sync_at - timedelta(hours=2)), ch['id']))


def _build_events(gen: _Gen) -> None:
    """Stripe only keeps 30 days of events. These are what an incremental run would read to notice old charges changing."""
    d = gen.data
    floor = _unix(gen.sync_at - timedelta(days=30))
    by_charge = {c['id']: c for c in d.charges}
    ev = d.events

    def add(type_, t, obj):
        if _unix(t) >= floor:
            ev.append({'id': gen._evt(), 'type': type_, 'created': _unix(t), 'livemode': True,
                       'data': {'object': copy.deepcopy(obj)}})

    for c in d.charges:
        t = datetime.fromtimestamp(c['created'], UTC)
        add('charge.succeeded' if c['status'] == 'succeeded' else 'charge.failed', t, c)
    for i in d.invoices:
        t = datetime.fromtimestamp(i['created'], UTC)
        add('invoice.created', t, i)
        if i['status'] == 'paid' and i['status_transitions']['paid_at']:
            add('invoice.paid', datetime.fromtimestamp(i['status_transitions']['paid_at'], UTC), i)
        if i['status'] in ('open', 'uncollectible') and i['attempt_count']:
            add('invoice.payment_failed', t + timedelta(hours=1), i)
    for when, cid in gen.refund_events:
        add('charge.refunded', when, by_charge[cid])
    for when, cid in gen.dispute_events:
        add('charge.dispute.created', when, {'id': 'dp_' + cid[3:], 'object': 'dispute', 'charge': cid,
                                            'amount': by_charge[cid]['amount'], 'currency': by_charge[cid]['currency'],
                                            'reason': 'general', 'status': 'needs_response'})
    ev.sort(key=lambda e: e['created'])
