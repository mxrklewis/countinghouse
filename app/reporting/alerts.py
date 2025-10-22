"""Turn snapshot rows into alerts using the yaml rules (customers, accounts, portfolio)."""

from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable, Optional

from app.core.config import load_yaml
from app.reporting.rules import compile_expr, evaluate, names_in, render

SEVERITY_RANK = {"critical": 5, "high": 4, "medium": 3, "low": 2, "info": 1}


@dataclass
class CompiledRule:
    id: str
    severity: str
    category: str
    impact_type: str
    when: list
    amount: Any
    message: str
    insight: str
    recommendation: str
    fields: set


def compile_rules(raw: dict[str, dict]) -> list[CompiledRule]:
    rules = []
    for rule_id, spec in (raw or {}).items():
        when = [compile_expr(c) for c in spec.get("when", [])]
        amount = compile_expr(spec["amount"]) if spec.get("amount") else None
        fields = set().union(*(names_in(t) for t in when)) if when else set()
        if amount is not None:
            fields |= names_in(amount)
        rules.append(CompiledRule(
            id=rule_id, severity=spec.get("severity", "medium"), category=spec.get("category", "general"),
            impact_type=spec.get("impact_type", "general"), when=when, amount=amount,
            message=spec.get("message", rule_id), insight=spec.get("insight", ""),
            recommendation=spec.get("recommendation", ""), fields=fields,
        ))
    return rules


def customer_rules() -> list[CompiledRule]:
    return compile_rules(load_yaml("alerts").get("customer_rules"))


def account_rules() -> list[CompiledRule]:
    return compile_rules(load_yaml("alerts").get("account_rules"))


def portfolio_rules() -> list[CompiledRule]:
    return compile_rules(load_yaml("insights").get("portfolio_rules"))


# ---- context enrichment: the derived fields the templates use ---------------------------------

def _pct(v):
    return None if v is None else v * 100


def enrich_customer(row: dict) -> dict:
    ctx = dict(row)
    ctx["customer_ref"] = row.get("customer_stripe_id")
    mrr = row.get("mrr_usd") or 0
    ctx["annual_mrr_usd"] = mrr * 12
    ctx["revenue_momentum_pct"] = _pct(row.get("revenue_momentum"))
    return ctx


def enrich_account(row: dict) -> dict:
    ctx = dict(row)
    ctx["account_name"] = row.get("account_name") or str(row.get("account_id"))
    ctx["revenue_momentum_pct"] = _pct(row.get("revenue_momentum"))
    ctx["payment_success_rate_30d_pct"] = _pct(row.get("payment_success_rate_30d"))
    return ctx


def enrich_portfolio(row: dict) -> dict:
    ctx = dict(row)
    for k in ("nrr_30d", "grr_30d", "involuntary_churn_share_30d", "top10_mrr_share", "payment_success_rate_30d",
              "dispute_rate_90d", "refund_rate_30d"):
        ctx[f"{k}_pct"] = _pct(row.get(k))
    mrr = row.get("mrr_usd") or 0
    ctx["expiring_card_pct"] = (row.get("expiring_card_mrr_30d_usd") or 0) / mrr * 100 if mrr else None
    change = row.get("mrr_change_30d_pct")
    ctx["mrr_change_30d_pct_display"] = None if change is None else change * 100
    return ctx


# ---- evaluation ----------------------------------------------------------------------------------

def evaluate_rules(
    rules: list[CompiledRule], rows: Iterable[dict], *, entity_type: str, id_field: str, calculation_date: date,
    enrich, only: Optional[set[str]] = None,
) -> list[dict]:
    alerts: list[dict] = []
    for row in rows:
        ctx = enrich(row)
        entity_id = str(ctx.get(id_field) or "portfolio")

        for rule in rules:
            if only and rule.id not in only:
                continue
            if not all(bool(evaluate(cond, ctx)) for cond in rule.when):
                continue

            amount = evaluate(rule.amount, ctx) if rule.amount is not None else None
            payload = {f: ctx.get(f) for f in sorted(rule.fields) if f in ctx}
            alerts.append({
                "calculation_date": calculation_date, "entity_type": entity_type, "entity_id": entity_id,
                "rule_id": rule.id, "severity": rule.severity, "category": rule.category,
                "impact_type": rule.impact_type, "message": render(rule.message, ctx),
                "insight": render(rule.insight, ctx) or None, "recommendation": render(rule.recommendation, ctx) or None,
                "amount_at_risk_usd": round(float(amount), 2) if isinstance(amount, (int, float)) and amount > 0 else None,
                "payload": payload,
            })
    return alerts
