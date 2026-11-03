"""
FakeStripeClient: quacks like stripe.StripeClient for the calls the ingestion makes
(v1.<resource>.list / retrieve, events.list). used by tests and the demo seeder.
"""

import copy
import fnmatch
from types import SimpleNamespace

import stripe

from tools.dev.simulate import SimData


class _Page:
    def __init__(
        self, 
        items

    ):
        
        self._items = items

    def auto_paging_iter(self):
        return iter(self._items)


class _Resource:
    def __init__(
        self, 
        items: list[dict], 
        kind: str

    ):
        
        self._items = items
        self._kind = kind
        self.list_calls: list[dict] = []

    def list(
        self, 
        params=None

    ):
        
        params = params or {}
        self.list_calls.append(params)
        items = self._items
        
        gte = (params.get('created') or {}).get('gte')
        if gte:
            items = [i for i in items if i['created'] >= gte]
        
        if self._kind == 'events' and params.get('type'):
            items = [i for i in items if fnmatch.fnmatch(i['type'], params['type'])]
        
        if self._kind == 'subscriptions' and params.get('status') not in (None, 'all'):
            items = [i for i in items if i['status'] == params['status']]
        
        return _Page(copy.deepcopy(sorted(items, key=lambda i: i['created'], reverse=True)))

    def retrieve(
        self, 
        obj_id, 
        params=None

    ):
        
        for i in self._items:
            if i['id'] == obj_id:
                return copy.deepcopy(i)
        raise stripe.InvalidRequestError('No such object', param='id', code='resource_missing')


class FakeStripeClient:
    def __init__(
        self, 
        data: SimData

    ):
        
        self.data = data
        self.v1 = SimpleNamespace(
            customers=_Resource(data.customers, 'customers'),
            subscriptions=_Resource(data.subscriptions, 'subscriptions'),
            invoices=_Resource(data.invoices, 'invoices'),
            charges=_Resource(data.charges, 'charges'),
            events=_Resource(data.events, 'events'),
        )

    # test helper: change an existing charge and emit the matching event (like stripe would)
    def refund_charge(
        self, 
        charge_id: str, 
        at_ts: int, 
        amount_minor: int | None = None

    ) -> None:
        
        for ch in self.data.charges:
            if ch['id'] == charge_id:
                ch['amount_refunded'] = amount_minor if amount_minor is not None else ch['amount']
                ch['refunded'] = ch['amount_refunded'] == ch['amount']
                self.data.events.append({'id': f'evt_{charge_id}_refund', 'type': 'charge.refunded',
                                         'created': at_ts, 'data': {'object': copy.deepcopy(ch)}})
                return
        raise KeyError(charge_id)
