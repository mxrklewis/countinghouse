"""
Database models for entity matching engine.
All models use dataclasses for type safety and simplicity.
"""

from dataclasses import dataclass
from datetime import datetime

from typing import Optional, List, Dict, Any
from uuid import UUID


STRIPE_SIGNAL_WEIGHTS = 'pg_machinelearning.public.stripe_signal_weights'

TRANSACTION_MATCHES = 'pg_user.public.transaction_matches'
VERIFIED_TRANSACTION_MATCHES = 'pg_user.public.verified_transaction_matches'

CUSTOMER_MATCHES = 'pg_user.public.customer_matches'
VERIFIED_CUSTOMER_MATCHES = 'pg_user.public.verified_customer_matches'



@dataclass

class InputEntity:
    """
    Unified model for Transactions and Customers (source entities).
    Both have identical structure.
    """
    id: UUID
    name: str
    email: Optional[str]
    phone: Optional[str]
    location: Optional[str]
    created_at: datetime
    updated_at: datetime
    data_source: Optional[str]
    
    # normalized fields (computed by view)
    name_normalized: str
    email_domain: Optional[str]
    phone_normalized: Optional[str]
    location_normalized: Optional[str]




@dataclass

class Company:
    """
    Company target entity.
    """
    id: UUID
    name: str
    phone: Optional[str]
    domain: Optional[str]
    location: Optional[str]
    created_at: datetime
    updated_at: datetime
    data_source: Optional[str]
    
    # normalized fields
    name_normalized: str
    domain_normalized: Optional[str]
    phone_normalized: Optional[str]
    location_normalized: Optional[str]





@dataclass

class Contact:
    """
    Contact target entity.
    """
    id: UUID
    name: str
    phone: Optional[str]
    email: Optional[str]
    company_id: Optional[UUID]  # MAY BE NULL
    created_at: datetime
    updated_at: datetime
    data_source: Optional[str]
    
    # normalized fields
    name_normalized: str
    email_normalized: Optional[str]
    phone_normalized: Optional[str]





@dataclass

class Deal:
    """
    Deal target entity.
    """
    id: UUID
    name: str
    company_id: Optional[UUID]  # MAY BE NULL
    contact_id: Optional[UUID]  # USUALLY NULL
    created_at: datetime
    updated_at: datetime
    data_source: Optional[str]
    
    # normalized fields
    name_normalized: str





@dataclass

class EntityMatch:
    """
    Match record linking input entity to target entity.
    """
    id: UUID
    entity_id: UUID  # transaction_id or customer_id
    target_type: str  # 'company', 'contact', or 'deal'
    target_id: UUID
    confidence_score: float
    status: str  # 'pending', 'auto_accepted', 'verified', 'rejected'
    signals_used: List[str]
    evidence: Dict[str, Any]
    metadata: Dict[str, Any]
    created_at: datetime
    updated_at: datetime
    verified_at: Optional[datetime]





@dataclass

class VerifiedMatch:
    """
    Human-verified match for active learning.
    """
    id: UUID
    entity_id: UUID
    target_type: str
    target_id: UUID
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

def dict_to_input_entity(row: Dict) -> InputEntity:
    """
    converts dict row to InputEntity instance
    """
    return InputEntity(
        id=row['id'],
        name=row['name'],
        email=row.get('email'),
        phone=row.get('phone'),
        location=row.get('location'),
        created_at=row['created_at'],
        updated_at=row['updated_at'],
        data_source=row.get('data_source'),
        name_normalized=row['name_normalized'],
        email_domain=row.get('email_domain'),
        phone_normalized=row.get('phone_normalized'),
        location_normalized=row.get('location_normalized')
    )


def dict_to_company(row: Dict) -> Company:
    """
    converts dict row to Company instance
    """
    return Company(
        id=row['id'],
        name=row['name'],
        phone=row.get('phone'),
        domain=row.get('domain'),
        location=row.get('location'),
        created_at=row['created_at'],
        updated_at=row['updated_at'],
        data_source=row.get('data_source'),
        name_normalized=row['name_normalized'],
        domain_normalized=row.get('domain_normalized'),
        phone_normalized=row.get('phone_normalized'),
        location_normalized=row.get('location_normalized')
    )


def dict_to_contact(row: Dict) -> Contact:
    """
    converts dict row to Contact instance
    """
    return Contact(
        id=row['id'],
        name=row['name'],
        phone=row.get('phone'),
        email=row.get('email'),
        company_id=row.get('company_id'),
        created_at=row['created_at'],
        updated_at=row['updated_at'],
        data_source=row.get('data_source'),
        name_normalized=row['name_normalized'],
        email_normalized=row.get('email_normalized'),
        phone_normalized=row.get('phone_normalized')
    )


def dict_to_deal(row: Dict) -> Deal:
    """
    converts dict row to Deal instance
    """
    return Deal(
        id=row['id'],
        name=row['name'],
        company_id=row.get('company_id'),
        contact_id=row.get('contact_id'),
        created_at=row['created_at'],
        updated_at=row['updated_at'],
        data_source=row.get('data_source'),
        name_normalized=row['name_normalized']
    )


def dict_to_entity_match(row: Dict) -> EntityMatch:
    """
    converts dict row to EntityMatch instance
    """
    return EntityMatch(
        id=row['id'],
        entity_id=row.get('transaction_id') or row.get('customer_id'),
        target_type=row['target_type'],
        target_id=row['target_id'],
        confidence_score=row['confidence_score'],
        status=row['status'],
        signals_used=row.get('signals_used', []),
        evidence=row.get('evidence', {}),
        metadata=row.get('metadata', {}),
        created_at=row['created_at'],
        updated_at=row['updated_at'],
        verified_at=row.get('verified_at')
    )


def dict_to_verified_match(row: Dict) -> VerifiedMatch:
    """
    converts dict row to VerifiedMatch instance
    """
    return VerifiedMatch(
        id=row['id'],
        entity_id=row.get('transaction_id') or row.get('customer_id'),
        target_type=row['target_type'],
        target_id=row['target_id'],
        is_correct=row['is_correct'],
        signals_present=row['signals_present'],
        signals_absent=row.get('signals_absent', {}),
        confidence_at_verification=row['confidence_at_verification'],
        verified_by=row.get('verified_by'),
        verified_at=row['verified_at'],
        notes=row.get('notes')
    )


def dict_to_signal_weight(row: Dict) -> SignalWeight:
    """
    converts dict row to SignalWeight instance
    """
    return SignalWeight(
        strategy=row['strategy'],
        weight=row['weight'],
        true_positives=row['true_positives'],
        false_positives=row['false_positives'],
        true_negatives=row['true_negatives'],
        false_negatives=row['false_negatives'],
        precision=row.get('precision'),
        recall=row.get('recall'),
        f1_score=row.get('f1_score'),
        last_updated=row['last_updated']
    )