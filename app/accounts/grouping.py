"""
Accounts: group stripe customers that belong to the same company. no crm needed.

modes (config accounts.mode):
  domain    customers sharing a business email domain (free providers are ignored)
  metadata  a customer metadata key (e.g. org_id) decides, domain is the fallback
  none      no automatic grouping (manual only)

pure functions here, db work in service.py.
"""

from typing import Optional


def derive_grouping_key(
    email_domain: Optional[str],
    metadata: Optional[dict],
    mode: str,
    metadata_key: str,
    free_domains: set[str],
) -> Optional[tuple[str, str]]:
    """returns (grouping_key, display_name) or None when the customer cannot be grouped."""

    if mode == "none":
        return None

    if mode == "metadata" and metadata and metadata.get(metadata_key):
        value = str(metadata[metadata_key]).strip()
        if value:
            return f"meta:{value.lower()}", value

    domain = (email_domain or "").lower().strip()
    if domain and domain not in free_domains:
        return f"domain:{domain}", domain

    return None
