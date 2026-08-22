"""
Synthetic stripe data (stripe-shaped dicts) with REALISTIC behaviour, so metrics and models can
be developed and demoed without a stripe account.

behaviour: signups over time, monthly/annual plans, trials, multi currency, smart retries,
expiring cards, involuntary churn (payment_failed), voluntary churn (cancel_at_period_end),
refunds and a few disputes. churn is driven by a hidden per-customer risk so a model can learn it.
"""

import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

# usd per 1 unit. Prices the simulated charges, and the demo loads the same rates into fx_rates.
USD_PER_UNIT = {'usd': 1.0, 'eur': 1.08, 'gbp': 1.27}

FIRST = ['ana', 'ben', 'chloe', 'dev', 'elena', 'farid', 'grace', 'hiro', 'ines', 'jamal', 'kofi', 'lena', 'mateo',
         'nina', 'omar', 'priya', 'quinn', 'rosa', 'sam', 'tara', 'uma', 'victor', 'wen', 'xavi', 'yara', 'zane']
LAST = ['adams', 'baker', 'chen', 'diaz', 'evans', 'fofana', 'garcia', 'hughes', 'ito', 'jones', 'khan', 'lopez',
        'meyer', 'nguyen', 'okafor', 'patel', 'quiros', 'rossi', 'singh', 'tanaka', 'usman', 'vega', 'wright']
WORDS = ['north', 'blue', 'nova', 'apex', 'terra', 'pixel', 'lumen', 'orbit', 'vertex', 'cedar', 'delta', 'ember',
         'forge', 'harbor', 'iris', 'juno', 'kite', 'lotus', 'mosaic', 'nimbus']
SUFFIX = ['labs', 'works', 'soft', 'group', 'co', 'systems', 'media', 'health', 'logistics', 'studio']
PLANS = [(2900, 'Starter'), (4900, 'Growth'), (9900, 'Pro'), (19900, 'Scale'), (49900, 'Enterprise')]
COUNTRIES = ['US', 'US', 'US', 'GB', 'DE', 'FR', 'CA', 'AU', 'NL', 'KE']
SOFT = ['insufficient_funds', 'generic_decline', 'processing_error', 'try_again_later']


def _unix(d) -> int:
    if isinstance(d, datetime):
        return int(d.timestamp())
    return int(datetime(d.year, d.month, d.day, 9, 0, tzinfo=timezone.utc).timestamp())


def _add_months(
    d: date, 
    n: int

) -> date:
    
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, min(d.day, 28))


@dataclass
class SimData:
    customers: list = field(default_factory=list)
    subscriptions: list = field(default_factory=list)
    invoices: list = field(default_factory=list)
    charges: list = field(default_factory=list)
    events: list = field(default_factory=list)
    end: date = None


def simulate(
    n_customers: int = 400, 
    start: date = date(2025, 5, 1), 
    end: date = date(2026, 10, 26), 
    seed: int = 7

) -> SimData:
    
    rng = random.Random(seed)
    data = SimData(end=end)
    seq = {'cus': 0, 'sub': 0, 'si': 0, 'in': 0, 'ch': 0, 'evt': 0}
    
    def nid(kind: str) -> str:
        seq[kind] += 1
        return f'{kind}_sim{seq[kind]:06d}'
    
    companies = []
    for _ in range(max(10, n_customers // 3)):
        companies.append(f'{rng.choice(WORDS)}{rng.choice(SUFFIX)}.com')
    
    span = (end - start).days - 5
    
    for _ in range(n_customers):
        cid = nid('cus')
        signup = start + timedelta(days=int(rng.random() ** 0.8 * span))
        first, last = rng.choice(FIRST), rng.choice(LAST)
        domain = rng.choice(companies) if rng.random() < 0.65 else rng.choice(['gmail.com', 'yahoo.com', 'outlook.com'])
        currency = rng.choices(['usd', 'eur', 'gbp'], [0.83, 0.12, 0.05])[0]
        fx = USD_PER_UNIT[currency]
        risk = rng.betavariate(1.2, 6.0)
        has_pm = rng.random() > 0.04
        
        data.customers.append({
            'id': cid, 'object': 'customer', 'name': f'{first.title()} {last.title()}',
            'email': f'{first}.{last}@{domain}', 'phone': f'+1555{rng.randint(1000000, 9999999)}',
            'address': {'country': rng.choice(COUNTRIES), 'city': 'Springfield'}, 'created': _unix(signup),
            'currency': currency, 'delinquent': False, 'metadata': {},
            'invoice_settings': {'default_payment_method': 'pm_sim' if has_pm else None}, 'livemode': True,
        })
        
        unit, nick = rng.choices(PLANS, [30, 30, 22, 12, 6])[0]
        annual = rng.random() < 0.15
        interval = 'year' if annual else 'month'
        amount_minor = unit * 10 if annual else unit
        trial_days = 14 if rng.random() < 0.2 else 0
        
        sub_id, item_id = nid('sub'), nid('si')
        card_exp = _add_months(signup, rng.randint(2, 40))
        cycle_start = signup + timedelta(days=trial_days)
        sub = {
            'id': sub_id, 'object': 'subscription', 'customer': cid, 'status': 'active',
            'collection_method': 'charge_automatically', 'currency': currency, 'start_date': _unix(signup),
            'created': _unix(signup), 'cancel_at_period_end': False, 'cancel_at': None, 'canceled_at': None,
            'ended_at': None, 'cancellation_details': {'reason': None, 'feedback': None},
            'trial_start': _unix(signup) if trial_days else None,
            'trial_end': _unix(cycle_start) if trial_days else None,
            'default_payment_method': 'pm_sim' if has_pm else None, 'schedule': None, 'livemode': True,
            'items': {'data': [{
                'id': item_id, 'quantity': rng.choice([1, 1, 1, 2, 3]),
                'price': {'id': f'price_{nick.lower()}_{interval}', 'product': f'prod_{nick.lower()}', 'currency': currency,
                          'unit_amount': int(amount_minor / fx), 'nickname': nick, 'billing_scheme': 'per_unit',
                          'recurring': {'interval': interval, 'interval_count': 1, 'usage_type': 'licensed'}},
            }]},
        }
        qty = sub['items']['data'][0]['quantity']
        unit_minor = sub['items']['data'][0]['price']['unit_amount']
        total_minor = unit_minor * qty
        
        failed_last_cycle = False
        last_cycle = (signup, signup)
        
        if trial_days and cycle_start > end:
            sub['status'] = 'trialing'
            sub['items']['data'][0]['current_period_start'] = _unix(signup)
            sub['items']['data'][0]['current_period_end'] = _unix(cycle_start)
            data.subscriptions.append(sub)
            continue
        
        while cycle_start <= end:
            period_end = _add_months(cycle_start, 12 if annual else 1)
            last_cycle = (cycle_start, period_end)
            invoice, charges_made, outcome = _bill_cycle(rng, nid, data, cid, sub_id, currency, fx, total_minor,
                                                         cycle_start, end, risk, card_exp, has_pm)
            card_exp = outcome['card_exp']
            failed_last_cycle = outcome['failed']
            data.invoices.append(invoice)
            data.charges.extend(charges_made)
            
            if outcome['dead']:                                # all retries failed -> involuntary churn
                sub.update({'status': 'canceled', 'ended_at': _unix(outcome['dead_on']),
                            'canceled_at': _unix(outcome['dead_on']),
                            'cancellation_details': {'reason': 'payment_failed', 'feedback': None}})
                break
            if outcome['pending']:                             # still retrying as of `end`
                sub['status'] = 'past_due'
            
            hazard = (0.010 + 0.11 * risk + (0.05 if failed_last_cycle else 0.0)) * (0.25 if annual else 1.0)
            if rng.random() < hazard:
                click = cycle_start + timedelta(days=rng.randint(3, max(4, (period_end - cycle_start).days - 4)))
                if click <= end:
                    sub['canceled_at'] = _unix(click)
                    sub['cancellation_details'] = {'reason': 'cancellation_requested',
                                                   'feedback': rng.choice(['too_expensive', 'missing_features', 'switched_service', 'unused'])}
                    if period_end <= end:
                        sub.update({'status': 'canceled', 'ended_at': _unix(period_end)})
                    else:
                        sub.update({'cancel_at_period_end': True, 'cancel_at': _unix(period_end)})
                    break
            
            cycle_start = period_end
        
        item = sub['items']['data'][0]
        item['current_period_start'] = _unix(last_cycle[0])
        item['current_period_end'] = _unix(last_cycle[1])
        data.subscriptions.append(sub)
    
    # events: refunds / disputes happen AFTER the charge (the ingestion has to notice them later)
    for ch in data.charges:
        if ch['refunded'] or ch['disputed'] or ch['amount_refunded']:
            kind = 'charge.dispute.created' if ch['disputed'] else 'charge.refunded'
            data.events.append({'id': nid('evt'), 'type': kind, 'created': ch['created'] + 86400 * 6,
                                'data': {'object': ch if kind == 'charge.refunded' else {'object': 'dispute', 'charge': ch['id']}}})
    return data


def _bill_cycle(
    rng, 
    nid, 
    data, 
    cid, 
    sub_id, 
    currency, 
    fx, 
    total_minor, 
    t0: date, 
    end: date, 
    risk: float, 
    card_exp: date, 
    has_pm: bool

):
    
    inv_id = nid('in')
    attempts_at = [t0, t0 + timedelta(days=3), t0 + timedelta(days=5), t0 + timedelta(days=7)]
    charges, paid_on, attempt_count = [], None, 0
    failed_any, card_updated = False, False
    
    for i, when in enumerate(attempts_at):
        if when > end:
            break
        attempt_count += 1
        expired = card_exp <= when
        if card_updated:
            p_fail = 0.04
        elif expired or not has_pm:
            p_fail = 0.93
        else:
            p_fail = 0.025 + 0.30 * risk + (0.35 if i > 0 else 0.0)
        failed = rng.random() < p_fail
        
        ch_id = nid('ch')
        reason = 'expired_card' if (expired and not card_updated) else rng.choice(SOFT)
        base = {
            'id': ch_id, 'object': 'charge', 'customer': cid, 'invoice': inv_id, 'amount': total_minor,
            'currency': currency, 'amount_refunded': 0, 'refunded': False, 'disputed': False,
            'created': _unix(when), 'livemode': True, 'payment_intent': f'pi_{ch_id}',
            'payment_method_details': {'type': 'card', 'card': {
                'brand': 'visa', 'funding': 'credit', 'country': 'US', 'last4': '4242',
                'exp_month': card_exp.month, 'exp_year': card_exp.year}},
        }
        if failed:
            failed_any = True
            charges.append({**base, 'status': 'failed', 'paid': False, 'failure_code': 'card_declined',
                            'outcome': {'type': 'issuer_declined', 'reason': reason, 'risk_level': 'normal'},
                            'balance_transaction': None})
            if i == 0 and rng.random() < 0.5 and (expired or not has_pm):    # customer fixes the card
                card_exp, has_pm, card_updated = _add_months(when, 36), True, True
        else:
            usd_minor = int(round(total_minor * fx))
            fee = int(usd_minor * 0.029 + 30)
            ch = {**base, 'status': 'succeeded', 'paid': True, 'failure_code': None,
                  'outcome': {'type': 'authorized', 'reason': None, 'risk_level': 'normal'},
                  'balance_transaction': {'id': f'txn_{ch_id}', 'amount': usd_minor, 'currency': 'usd', 'fee': fee,
                                          'net': usd_minor - fee}}
            roll = rng.random()
            if roll < 0.02:
                ch.update({'refunded': True, 'amount_refunded': total_minor})
            elif roll < 0.035:
                ch.update({'amount_refunded': total_minor // 2})
            elif roll < 0.039:
                ch.update({'disputed': True})
            charges.append(ch)
            paid_on = when
            break
    
    dead = paid_on is None and attempt_count == len(attempts_at)
    pending = paid_on is None and not dead
    status = 'paid' if paid_on else ('open' if pending else 'uncollectible')
    invoice = {
        'id': inv_id, 'object': 'invoice', 'customer': cid, 'subscription': sub_id, 'status': status,
        'currency': currency, 'total': total_minor, 'amount_due': total_minor,
        'amount_paid': total_minor if paid_on else 0, 'amount_remaining': 0 if paid_on else total_minor,
        'collection_method': 'charge_automatically', 'billing_reason': 'subscription_cycle',
        'attempt_count': attempt_count, 'auto_advance': pending, 'due_date': None,
        'next_payment_attempt': None, 'created': _unix(t0), 'livemode': True,
        'period_start': _unix(t0), 'period_end': _unix(t0 + timedelta(days=30)),
        'status_transitions': {'finalized_at': _unix(t0), 'paid_at': _unix(paid_on) if paid_on else None},
    }
    outcome = {'failed': failed_any, 'dead': dead, 'pending': pending, 'card_exp': card_exp,
               'dead_on': attempts_at[-1] + timedelta(days=1)}
    return invoice, charges, outcome
