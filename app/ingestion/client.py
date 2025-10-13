"""stripe client factory. secrets are decrypted in memory only, never logged."""

from typing import Optional

import stripe

from app.core.config import get_settings
from app.core.crypto import get_crypto


class ConnectionError_(RuntimeError):
    """raised when a tenant has no usable stripe connection."""


def build_client(
    api_key: str,
    stripe_account: Optional[str] = None,
    max_network_retries: int = 4,
) -> stripe.StripeClient:
    """
    StripeClient keeps keys isolated per instance (no global stripe.api_key), so several tenants
    can be processed in one process safely. max_network_retries covers 429 + transient errors.
    """
    return stripe.StripeClient(
        api_key,
        stripe_account=stripe_account,
        max_network_retries=max_network_retries,
    )


def client_for_connection(connection: dict) -> stripe.StripeClient:
    """
    connection = row of stripe_connections.
      restricted_key   -> the tenant's own (read only) key
      connect_account  -> platform key + Stripe-Account header (oauth tokens are deprecated by stripe)
    """
    kind = connection["kind"]

    if kind == "restricted_key":
        key = get_crypto().decrypt(connection.get("api_key_enc"))
        if not key:
            raise ConnectionError_("stored api key could not be decrypted")
        return build_client(key)

    if kind == "connect_account":
        platform_key = get_settings().PLATFORM_STRIPE_KEY
        if not platform_key:
            raise ConnectionError_("PLATFORM_STRIPE_KEY is not configured")
        return build_client(platform_key, stripe_account=connection["stripe_account_id"])

    raise ConnectionError_(f"unknown connection kind: {kind}")
