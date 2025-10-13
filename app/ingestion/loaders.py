"""
Loaders: transform a chunk of stripe objects and upsert them.

  * every upsert is idempotent (ON CONFLICT DO UPDATE) so statuses keep up with stripe
    (the old pipeline used DO NOTHING, which froze pending charges forever)
  * customers keep their internal uuid / account assignment on update
"""

from typing import Callable
from uuid import UUID

from sqlalchemy import Connection, text

from app.db.bulk import upsert_rows
from app.ingestion import transforms as T


def _raw_rows(tenant_id: UUID, object_type: str, objs: list[dict]) -> list[dict]:
    return [
        {
            "tenant_id": tenant_id,
            "object_type": object_type,
            "stripe_id": o["id"],
            "payload": T.redact_for_raw(object_type, o),
            "stripe_created": T.ts(o.get("created")),
        }
        for o in objs
    ]


def load_customers(conn: Connection, objs: list[dict], ctx: T.TransformContext) -> int:
    rows = [T.customer_row(o, ctx) for o in objs if not o.get("deleted")]
    return upsert_rows(conn, "customers", rows, ["tenant_id", "stripe_id"])


def load_charges(conn: Connection, objs: list[dict], ctx: T.TransformContext) -> int:
    rows = [T.charge_row(o, ctx) for o in objs]
    return upsert_rows(conn, "charges", rows, ["tenant_id", "stripe_id"])


def load_invoices(conn: Connection, objs: list[dict], ctx: T.TransformContext) -> int:
    rows = [T.invoice_row(o, ctx) for o in objs]
    return upsert_rows(conn, "invoices", rows, ["tenant_id", "stripe_id"])


def load_subscriptions(conn: Connection, objs: list[dict], ctx: T.TransformContext) -> int:
    sub_rows, item_rows = [], []
    for o in objs:
        s, items = T.subscription_rows(o, ctx)
        sub_rows.append(s)
        item_rows.extend(items)

    n = upsert_rows(conn, "subscriptions", sub_rows, ["tenant_id", "stripe_id"])
    upsert_rows(conn, "subscription_items", item_rows, ["tenant_id", "stripe_id"])

    # items removed from a subscription must disappear (otherwise mrr is overstated)
    keep_by_sub: dict[str, list[str]] = {}
    for r in item_rows:
        keep_by_sub.setdefault(r["subscription_stripe_id"], []).append(r["stripe_id"])

    for s in sub_rows:
        keep = keep_by_sub.get(s["stripe_id"], [])
        conn.execute(
            text(
                """
                DELETE FROM subscription_items
                WHERE tenant_id = :t AND subscription_stripe_id = :s AND NOT (stripe_id = ANY(:keep))
                """
            ),
            {"t": ctx.tenant_id, "s": s["stripe_id"], "keep": keep},
        )

    return n


LOADERS: dict[str, Callable[[Connection, list[dict], T.TransformContext], int]] = {
    "customers": load_customers,
    "subscriptions": load_subscriptions,
    "invoices": load_invoices,
    "charges": load_charges,
}


def load_chunk(conn: Connection, object_type: str, objs: list[dict], ctx: T.TransformContext) -> int:
    if not objs:
        return 0
    n = LOADERS[object_type](conn, objs, ctx)
    upsert_rows(conn, "raw_stripe_objects", _raw_rows(ctx.tenant_id, object_type, objs),
                ["tenant_id", "object_type", "stripe_id"])
    return n
