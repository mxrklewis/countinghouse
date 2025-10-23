"""Alerts -> a prioritized action plan (what to do first, and what it is worth)."""

from collections import defaultdict

from app.reporting.alerts import SEVERITY_RANK


def build_action_plan(alerts: list[dict], top_n: int = 10, entities_per_action: int = 5) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for a in alerts:
        if a["entity_type"] == "portfolio":
            continue
        groups[(a["rule_id"], a["category"])].append(a)

    plan = []
    for (rule_id, category), items in groups.items():
        items.sort(key=lambda a: -(a.get("amount_at_risk_usd") or 0))
        severity = max((a["severity"] for a in items), key=lambda s: SEVERITY_RANK.get(s, 0))
        total = sum(a.get("amount_at_risk_usd") or 0 for a in items)
        plan.append({
            "rule_id": rule_id, "category": category, "severity": severity, "count": len(items),
            "total_amount_at_risk_usd": round(total, 2),
            "recommendation": items[0].get("recommendation"), "insight": items[0].get("insight"),
            "entities": [{"entity_type": a["entity_type"], "entity_id": a["entity_id"],
                          "amount_at_risk_usd": a.get("amount_at_risk_usd")} for a in items[:entities_per_action]],
        })

    plan.sort(key=lambda p: (-SEVERITY_RANK.get(p["severity"], 0), -p["total_amount_at_risk_usd"]))
    for i, p in enumerate(plan[:top_n], 1):
        p["priority"] = i
    return plan[:top_n]
