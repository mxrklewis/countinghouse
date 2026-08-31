"""
Alert: what a rule returns, and the severity levels.
"""

from dataclasses import dataclass
from typing import Optional


SEVERITY_RANK = {
    'critical': 5, 
    'high': 4, 
    'medium': 3, 
    'low': 2, 
    'info': 1
}

MONTHS_PER_YEAR = 12    # turns monthly revenue (MRR) into a yearly amount



@dataclass
class Alert:
    severity: str     
    category: str   # what kind of problem
    impact: str    # revenue_loss / revenue_retention / revenue_expansion
    message: str                              
    amount_at_risk: Optional[float] = None    # dollars at stake [a year of MRR, money overdue or a 30-day drop (depends on the rule)]
    insight: str = ''           
    recommendation: str = ''
