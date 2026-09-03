"""
Alerts -> a prioritized action plan (what to do first, and what it is worth).
"""

from collections import defaultdict

from app.reporting.alerts.alert import SEVERITY_RANK


def _at_risk(alert: dict) -> float:
    return alert.get('amount_at_risk_usd') or 0


def _severity_rank(severity: str) -> int:
    return SEVERITY_RANK.get(severity, 0)


def _urgency(action: dict) -> tuple:
    """
    Sort key: most severe first, then biggest amount at risk (use with reverse=True).
    """
    
    return _severity_rank(action['severity']), action['total_amount_at_risk_usd']


def _summarise(
    rule_id: str, 
    category: str,
    alerts: list[dict], 
    entities_per_action: int

) -> dict:
    """
    Turn all alerts of one (rule, category) into a single action.
    """
    
    alerts.sort(key=_at_risk, reverse=True)
    biggest = alerts[0]
    
    return {
        'rule_id': rule_id,
        'category': category,
        'severity': max((a['severity'] for a in alerts), key=_severity_rank),
        'count': len(alerts),
        'total_amount_at_risk_usd': round(sum(_at_risk(a) for a in alerts), 2),
        'recommendation': biggest.get('recommendation'),
        'insight': biggest.get('insight'),
        'entities': [
            {
                'entity_type': a['entity_type'],
                'entity_id': a['entity_id'],
                'amount_at_risk_usd': a.get('amount_at_risk_usd'),
            }
            for a in alerts[:entities_per_action]
        ],
    }





def build_action_plan(
    alerts: list[dict],
    top_n: int = 10,
    entities_per_action: int = 5,

) -> list[dict]:
    
    """
    Group alerts by (rule, category) 
    Return the `top_n` most urgent actions.
    """
    
    groups = defaultdict(list)
    
    for alert in alerts:
        if alert['entity_type'] != 'portfolio':   # portfolio-level alerts are not part of the plan
            groups[alert['rule_id'], alert['category']].append(alert)
    
    
    
    plan = [ 
        _summarise(rule_id, category, group, entities_per_action)
        for (rule_id, category), group in groups.items()
    ]
    
    plan.sort( key=_urgency, reverse=True)
    
    plan = plan[:top_n]
    
    
    for priority, action in enumerate(plan, 1):
        action['priority'] = priority
    
    return plan
