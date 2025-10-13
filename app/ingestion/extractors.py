"""
Extraction from the stripe api. only io + paging lives here.

fixes vs the old script:
  * every list call uses auto_paging_iter (charges used to stop after one page of 100)
  * customer details are read from the customer list, never re-fetched per charge
  * incremental windows + events catch up on late changes (refunds, disputes, paid invoices)
"""

from dataclasses import dataclass
from typing import Any, Iterator, Optional

import stripe

from app.core.logging import get_logger

logger = get_logger("extract")


@dataclass(frozen=True)
class ObjectSpec:
    name: str                       # our object type
    resource: str                   # client.v1.<resource>
    params: dict
    expand: tuple[str, ...] = ()    # list-style expand paths (prefixed with data.)
    retrieve_expand: tuple[str, ...] = ()
    event_types: tuple[str, ...] = ()


SPECS: dict[str, ObjectSpec] = {
    "customers": ObjectSpec("customers", "customers", {}),
    "subscriptions": ObjectSpec("subscriptions", "subscriptions", {"status": "all"}),
    "invoices": ObjectSpec("invoices", "invoices", {}, event_types=("invoice.*",)),
    "charges": ObjectSpec(
        "charges", "charges", {},
        expand=("data.balance_transaction",),
        retrieve_expand=("balance_transaction",),
        event_types=("charge.*",),
    ),
}


def as_dict(obj: Any) -> dict:
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    return dict(obj)


def iter_objects(
    client: stripe.StripeClient,
    spec: ObjectSpec,
    *,
    created_gte: Optional[int] = None,
    page_size: int = 100,
    include_expand: bool = True,
) -> Iterator[dict]:
    params: dict[str, Any] = {"limit": page_size, **spec.params}

    if created_gte:
        params["created"] = {"gte": int(created_gte)}

    if include_expand and spec.expand:
        params["expand"] = list(spec.expand)

    resource = getattr(client.v1, spec.resource)

    for obj in resource.list(params=params).auto_paging_iter():
        yield as_dict(obj)


def fetch_by_ids(client: stripe.StripeClient, spec: ObjectSpec, ids: list[str], include_expand: bool = True) -> Iterator[dict]:
    resource = getattr(client.v1, spec.resource)
    params = {"expand": list(spec.retrieve_expand)} if (include_expand and spec.retrieve_expand) else None

    for _id in ids:
        try:
            obj = resource.retrieve(_id, params=params) if params else resource.retrieve(_id)
        except stripe.InvalidRequestError as exc:
            if getattr(exc, "code", None) == "resource_missing":
                logger.warning("object_missing", object_type=spec.name, stripe_id=_id)
                continue
            raise
        yield as_dict(obj)


def touched_ids(
    client: stripe.StripeClient,
    spec: ObjectSpec,
    *,
    since: int,
    max_ids: int = 5000,
    page_size: int = 100,
) -> set[str]:
    """
    ids of objects that changed since `since` according to the events api.
    lets us pick up changes to OLD objects without re-reading history.
    """
    found: set[str] = set()

    for event_type in spec.event_types:
        params = {"limit": page_size, "type": event_type, "created": {"gte": int(since)}}

        for event in client.v1.events.list(params=params).auto_paging_iter():
            data_obj = as_dict(as_dict(event).get("data") or {}).get("object") or {}
            kind = data_obj.get("object")

            if kind == spec.name[:-1]:                  # 'charge' / 'invoice'
                found.add(data_obj["id"])
            elif kind in ("dispute", "refund") and spec.name == "charges" and data_obj.get("charge"):
                found.add(data_obj["charge"] if isinstance(data_obj["charge"], str) else data_obj["charge"]["id"])

            if len(found) >= max_ids:
                logger.warning("events_cap_reached", object_type=spec.name, cap=max_ids)
                return found

    return found
