"""
Runs rules on a snapshot
"""

import math

from app.reporting.alerts.helpers.row import Row


def _run_rules(
    rules: list, 
    snapshot: dict, 
    entity_type: str, 
    entity_id: str

) -> list[dict]:
    
    """
    Run every rule on one snapshot and return the alerts that fired,
    as rows for the alerts table.

    Alerts come back in the order of `rules`; if none fire the list is empty.
    """
    
    found = []
    
    for rule in rules:
        row = Row(snapshot)
        alert = rule(row)
        
        if alert is None:
            continue
        
        has_amount = alert.amount_at_risk is not None and not math.isnan(alert.amount_at_risk) and alert.amount_at_risk > 0
        # The keys below are the alerts table's own names, so they must not be renamed here:
        # 'impact_type' is our Alert.impact, 'amount_at_risk_usd' is our Alert.amount_at_risk.
        found.append({
            'entity_type': entity_type,
            'entity_id': entity_id,
            'rule_id': rule.__name__,
            'severity': alert.severity,
            'category': alert.category,
            'impact_type': alert.impact,
            'message': alert.message,
            'insight': alert.insight or None,
            'recommendation': alert.recommendation or None,
            'amount_at_risk_usd': round(float(alert.amount_at_risk), 2) if has_amount else None,
            'payload': row.columns_read,
        })
    
    return found
