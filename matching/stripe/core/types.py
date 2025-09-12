import logging

from dataclasses import dataclass, field
from typing import Dict, List, Any, Protocol, runtime_checkable

from enum import Enum
from datetime import datetime
from uuid import UUID



logger = logging.getLogger("stripe.matching.types")




class MatchStrategy(Enum):
    """
    All available matching strategies for entity matching.
    """
    NAME_EXACT = "name_exact"
    NAME_SIMILARITY = "name_similarity"
    EMAIL_EXACT = "email_exact"
    EMAIL_DOMAIN = "email_domain"
    PHONE_EXACT = "phone_exact"
    PHONE_AREA_CODE = "phone_area_code"
    LOCATION_SIMILARITY = "location_similarity"
    TEMPORAL_PROXIMITY = "temporal_proximity"
    RELATIONSHIP_BOOST = "relationship_boost"




class TargetType(Enum):
    """
    Target entity types for matching.
    """
    COMPANY = "company"
    CONTACT = "contact"
    DEAL = "deal"




class EntityType(Enum):
    """
    Source entity types (transactions or customers).
    """
    TRANSACTIONS = "transactions"
    CUSTOMERS = "customers"




class InputEntityProtocol(Protocol):
    """
    Protocol defining required fields for input entities (transactions/customers).
    """
    id: UUID
    name: str
    email: str | None
    phone: str | None
    location: str | None
    name_normalized: str
    email_domain: str | None
    phone_normalized: str | None
    location_normalized: str | None
    created_at: datetime



@runtime_checkable
class CompanyProtocol(Protocol):
    """
    Protocol for company target entities.
    """
    id: UUID
    name: str
    domain: str | None
    phone: str | None
    location: str | None
    name_normalized: str
    domain_normalized: str | None
    phone_normalized: str | None
    location_normalized: str | None



@runtime_checkable
class ContactProtocol(Protocol):
    """
    Protocol for contact target entities.
    """
    id: UUID
    name: str
    email: str | None
    phone: str | None
    company_id: UUID | None
    name_normalized: str
    email_normalized: str | None
    phone_normalized: str | None



@runtime_checkable
class DealProtocol(Protocol):
    """
    Protocol for deal target entities.
    """
    id: UUID
    name: str
    company_id: UUID | None
    contact_id: UUID | None
    name_normalized: str




@dataclass
class MatchSignal:
    """
    Represents a single matching signal with confidence and evidence.
    """
    strategy: MatchStrategy
    confidence: float  # 0.0 to 1.0
    evidence: Dict[str, Any]
    weight: float = 1.0  # learned weight from signal_weights table
    attribute: str = ""  # which attribute matched (name, email, domain, phone, location)




@dataclass
class MatchCandidate:
    """
    Represents a potential entity-to-target match with aggregated signals.
    """
    entity_id: UUID
    target_id: UUID
    target_type: TargetType
    signals: List[MatchSignal] = field(default_factory=list)
    final_confidence: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    
    def calculate_weighted_confidence(self) -> float:
        """
        Calculates weighted confidence from signals.
        Simpler than Bayesian for this use case (hierarchical matching).
        """
        if not self.signals:
            return 0.0
        
        # weighted average of signals
        total_weighted = sum(float(s.confidence) * float(s.weight) for s in self.signals)
        total_weight = sum(float(s.weight) for s in self.signals)
        
        if total_weight == 0:
            return 0.0
        
        self.final_confidence = min(total_weighted / total_weight, 0.99)
        return self.final_confidence
    
    
    def get_signal_diversity(self) -> int:
        """
        Returns count of unique signal strategies.
        """
        return len(set(s.strategy for s in self.signals))
    
    
    def get_top_signal(self) -> MatchSignal | None:
        """
        Returns highest confidence signal.
        """
        if not self.signals:
            return None
        return max(self.signals, key=lambda s: s.confidence * s.weight)
    
    
    def has_trust_signal(self) -> bool:
        """
        Checks if match has a high-trust signal (email_exact, email_domain).
        """
        trust_strategies = {MatchStrategy.EMAIL_EXACT, MatchStrategy.EMAIL_DOMAIN}
        return any(s.strategy in trust_strategies for s in self.signals)