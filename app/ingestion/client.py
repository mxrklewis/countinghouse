"""
StripeInsights: The Stripe Client 

Secrets are decrypted in memory only, never logged.
"""

from typing import Optional

import stripe

from app.core.config import settings
from app.core.crypto import get_crypto



class StripeConnectionError(RuntimeError):
    """
    Raised when a tenant has no usable stripe connection.
    """



def connect_stripe(
    api_key: str,
    stripe_account: Optional[str] = None,
    max_network_retries: int = 4,

) -> stripe.StripeClient:
    
    """
    StripeClient keeps keys isolated per instance (no global stripe.api_key), 
    so several tenants can be processed in one process safely. 
    """
    
    return stripe.StripeClient(
        api_key,
        stripe_account=stripe_account,
        max_network_retries=max_network_retries,
    )





def get_stripe_for_tenant(connection: dict) -> stripe.StripeClient:
    """
    connection = row of 'stripe_connections' table [in dict format]
      restricted_key   -> the tenant's own (read only) key
      connect_account  -> platform key + Stripe-Account header (oauth tokens are deprecated by stripe)
    """
    
    kind = connection['kind']
    
    
    if kind == 'restricted_key':
        key = get_crypto().decrypt(connection.get('api_key_enc'))
        
        if not key:
            raise StripeConnectionError('Stored API key could not be decrypted')
        
        return connect_stripe(key)
    
    
    
    if kind == 'connect_account':
        platform_key = settings.PLATFORM_STRIPE_KEY
        
        if not platform_key:
            raise StripeConnectionError('PLATFORM_STRIPE_KEY is not configured')
        
        return connect_stripe(
            platform_key, 
            stripe_account=connection['stripe_account_id']
        )
    
    
    raise StripeConnectionError(f'Unknown connection kind: {kind}')
