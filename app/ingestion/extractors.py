"""
Counting House: Extraction from Stripe API

`fetch_ids` AND `get_stripe_objects` are iterators (they YIELD not return: FOR RAM EFFICIENCY) 
"""

from dataclasses import dataclass
from typing import Any, Optional

import stripe

from app.core.logging import get_logger


log = get_logger('extract')



@dataclass(frozen=True)

class StripeResource:    
    name: str                   # name | client.v1.<name>   
    params: dict
   
    expand: tuple[str, ...] = ()    # auto prepends 'data.*' for list calls
    
    event_types: tuple[str, ...] = ()
    event_object: str = ''




class TooManyChanges(Exception):
    """
    Raised when:
    More old objects changed than we are willing to re-fetch in one run
    """



STRIPE_RESOURCES = {
    'customers': StripeResource(
                    'customers', 
                    {}
                ),

    'subscriptions': StripeResource(
                    'subscriptions', 
                    {'status': 'all'}    # include cancelled
                ),

    'invoices': StripeResource(
                    'invoices', 
                    {}, 

                    event_types=('invoice.*',),  
                    event_object='invoice'
                ),

    'charges': StripeResource(
                    'charges',
                    {},

                    expand=('balance_transaction',),    # needs a trailing comma
                    event_types=('charge.*',),          # needs a trailing comma
                    event_object='charge'
                ),
}



def as_dict(obj: Any) -> dict:
    if isinstance(obj, dict):
        return obj
    
    if hasattr(obj, 'to_dict'):
        return obj.to_dict()
    
    return dict(obj)





# 1. read all newly created things in stripe (get_stripe_objects)

def get_stripe_objects(
    client: stripe.StripeClient,
    resource: StripeResource,  # the "kind" of stripe object 
    *,
    created_gte: Optional[int] = None,
    page_size: int = 100,

): 
    params = {
        'limit': page_size, 
        **resource.params
    }
    
    if created_gte:
        params['created'] = {'gte': int(created_gte)}
    
    if resource.expand:
        params['expand'] = [f'data.{f}' for f in resource.expand]   # list calls need the data. prefix
    
    
    endpoint = getattr(client.v1, resource.name)   # client.v1.<resource.name> (e.g. client.v1.customers)
    
    # automatic pagination and re-iteration
    for obj in endpoint.list(params = params).auto_paging_iter(): 
        yield as_dict(obj)  # streaming one by one




def _changed_id(
    resource: StripeResource, 
    obj: dict

):
    
    kind = obj.get('object')
    
    if kind == resource.event_object:
        return obj['id']
    
    # a dispute or refund is its own object, but what changed for us is its parent charge
    if resource.name == 'charges' and kind in ('dispute', 'refund') and obj.get('charge'):   
        
        charge = obj['charge']
        return charge if isinstance(charge, str) else charge['id']
    
    
    return None



# 2. find OLD objects that changed since the last sync

def get_changed_objects(
    client: stripe.StripeClient,
    resource: StripeResource,
    *,
    since: int,
    skip: set = (),
    max_ids: int = 5000,
    page_size: int = 100,
    
) -> set:
    
    """
    Returns Ids of objects that changed since the last sync (`since`), per Stripe's event log.

    `skip` == ids that have just been loaded
    
    Raises:

    TooManyChanges Error (rather than return a partial set)
    - raised when no of changed ids exceed `max_ids`
    - why its here: events arrive newest first and truncating would silently drop the oldest changes

    """
    
    found = set()
    
    for event_type in resource.event_types:
        params = {'limit': page_size, 
                  'type': event_type, 
                  'created': {'gte': int(since)}
        }
        
        for event in client.v1.events.list(params=params).auto_paging_iter():
            
            event = as_dict(event)  # Stripe objects -> plain dicts
            
            id = _changed_id(resource, event['data']['object'])
            
            if id and id not in skip:
                
                found.add(id)
                
                if len(found) > max_ids:
                    raise TooManyChanges(  
                        f"""
                            More than {max_ids} {resource.name} changed; 
                            Run a full ingest (POST /operations/ingest with full=true)
                        """
                    )
    
    return found




# 3. Fetches Stripe Objects (found in get_changed_objects) by id | one by one

def fetch_by_ids(
    client: stripe.StripeClient, 
    resource: StripeResource, 
    ids: list

):
    
    """
    One call per id (Stripe has no bulk get)
    
    Deleted objects are skipped BUT other errors raise
    
    """
    
    endpoint = getattr(client.v1, resource.name)
    
    params = {'expand': list(resource.expand)} if resource.expand else None
    
    
    for id_ in ids:
        try:    
            yield as_dict(endpoint.retrieve(
                id_, 
                params=params
            ))
        
        except stripe.InvalidRequestError as exc:
            if exc.code != 'resource_missing':      # skip deleted objects
                raise
          
            log.warning(
                'object_missing', 
                resource = resource.name, 
                stripe_id = id_
            )
