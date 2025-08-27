"""
Database schema definitions for DuckDB.
These are reference schemas - actual tables managed via SQL migrations.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List, Dict, Any
from uuid import UUID


SIGNAL_WEIGHTS = 'pg_machinelearning.public.signal_weights'
MATCHES = 'pg_user.public.matches'
VERIFIED_MATCHES = 'pg_user.public.verified_matches'



@dataclass(frozen=True)

class Contact:
    """
    Contact record from normalized_contacts view.
    """
    id: UUID
    first_name: Optional[str]
    last_name: Optional[str]
    company: Optional[str]
    phone: Optional[str]
    email: Optional[str]
    title: Optional[str]
    city: Optional[str]
    country: Optional[str]
    data_source: Optional[str]
    
    # normalized fields (computed by view)
    email_domain: Optional[str]
    phone_normalized: Optional[str]
    location_normalized: Optional[str]
    name_normalized: Optional[str]
    company_normalized: Optional[str]
    batch_id: Optional[str]
    
    date_created: Optional[datetime]
    last_updated: Optional[datetime]





@dataclass(frozen=True)

class Company:
    """
    Company record from normalized_companies view.
    """
    id: UUID
    name: Optional[str]
    domain: Optional[str]
    phone: Optional[str]
    city: Optional[str]
    country: Optional[str]
    data_source: Optional[str]
    
    # normalized fields (computed by view)
    domain_normalized: Optional[str]
    phone_normalized: Optional[str]
    location_normalized: Optional[str]
    name_normalized: Optional[str]
    
    date_created: Optional[datetime]
    last_updated: Optional[datetime]




@dataclass

class Match:
    """
    Match record linking contact to company.
    """
    id: UUID
    contact_id: UUID
    company_id: UUID
    confidence_score: float
    status: str  # 'pending', 'auto_accepted', 'verified', 'rejected'
    strategies_used: List[str]
    evidence: Dict[str, Any]
    created_at: datetime
    updated_at: datetime
    verified_at: Optional[datetime]





@dataclass

class VerifiedMatch:
    """
    Human-verified match for active learning.
    """
    id: UUID
    contact_id: UUID
    company_id: UUID
    is_correct: bool
    signals_present: Dict[str, Any]
    signals_absent: Dict[str, Any]
    confidence_at_verification: float
    verified_by: Optional[int]
    verified_at: datetime
    notes: Optional[str]





@dataclass

class SignalWeight:
    """
    Learned signal weights and performance metrics.
    """
    strategy: str
    weight: float
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int
    precision: Optional[float]
    recall: Optional[float]
    f1_score: Optional[float]
    last_updated: datetime






# helper functions to convert dict rows to dataclass instances

def dict_to_contact(row: Dict) -> Contact:
    """
    converts dict row to Contact instance
    """
    return Contact(**row)


def dict_to_company(row: Dict) -> Company:
    """
    converts dict row to Company instance
    """
    return Company(**row)


def dict_to_match(row: Dict) -> Match:
    """
    converts dict row to Match instance
    """
    return Match(**row)


def dict_to_verified_match(row: Dict) -> VerifiedMatch:
    """
    converts dict row to VerifiedMatch instance
    """
    return VerifiedMatch(**row)


def dict_to_signal_weight(row: Dict) -> SignalWeight:
    """
    converts DuckDB dict row to SignalWeight dataclass instance.
    """
    return SignalWeight(
        strategy=row['strategy'],
        # force type conversion
        weight=float(row['weight']) if row['weight'] is not None else 1.0,
        true_positives=int(row.get('true_positives', 0)) if row.get('true_positives') else 0,
        false_positives=int(row.get('false_positives', 0)) if row.get('false_positives') else 0,
        true_negatives=int(row.get('true_negatives', 0)) if row.get('true_negatives') else 0,
        false_negatives=int(row.get('false_negatives', 0)) if row.get('false_negatives') else 0,
        precision=float(row['precision']) if row.get('precision') is not None else None,
        recall=float(row['recall']) if row.get('recall') is not None else None,
        f1_score=float(row['f1_score']) if row.get('f1_score') is not None else None,
        last_updated=row['last_updated']
    )