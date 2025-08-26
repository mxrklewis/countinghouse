import logging

from dataclasses import dataclass, field
from typing import Dict, List, Any, Protocol

from enum import Enum
from datetime import datetime
from uuid import UUID


logger = logging.getLogger("contacts.matching.types")



class MatchStrategy(Enum):
    """
    All available matching strategies with their string identifiers.
    """
    DOMAIN_EXACT = "domain_exact"
    DOMAIN_FUZZY = "domain_fuzzy"
    PHONE_SEQUENTIAL = "phone_sequential"
    PHONE_AREA_CODE = "phone_area_code"
    NAME_SIMILARITY = "name_similarity"
    GEO_MICRO = "geo_micro"
    UPDATE_PATTERN = "update_pattern"
    TITLE_HIERARCHY = "title_hierarchy"
    GRAPH_COOCCURRENCE = "graph_cooccurrence"
    COMMON_NAME = "common_name"
    BATCH_TIMING = "batch_timing"



class ContactProtocol(Protocol):
    """
    Protocol defining required fields for contact objects in matching.
    Ensures type safety across signal extractors.
    """
    id: UUID
    email_domain: str | None
    phone_normalized: str | None
    company_normalized: str | None
    location_normalized: str | None
    name_normalized: str | None
    title: str | None
    batch_id: str | None
    last_updated: datetime | None




class CompanyProtocol(Protocol):
    """
    Protocol defining required fields for company objects in matching.
    Ensures type safety across signal extractors.
    """
    id: UUID
    domain_normalized: str | None
    phone_normalized: str | None
    name_normalized: str | None
    location_normalized: str | None
    last_updated: datetime | None




@dataclass
class MatchSignal:
    """
    Represents a single matching signal with confidence and evidence.
    """
    strategy: MatchStrategy
    confidence: float  # 0.0 to 1.0
    evidence: Dict[str, Any]
    weight: float = 1.0  # learned weight from signal_weights table




@dataclass
class MatchCandidate:
    """
    Represents a potential contact-company match with aggregated signals.
    """
    contact_id: UUID
    company_id: UUID
    signals: List[MatchSignal] = field(default_factory=list)
    final_confidence: float = 0.0
    
    
    def calculate_bayesian_confidence(self) -> float:
        """
        Combines multiple signals using weighted bayesian-style updating.
        Includes dampening factor to handle correlated signals.
        
        Formula: Iteratively update prior with each signal, with diminishing returns
        to account for signal correlation.
        """
        if not self.signals:
            return 0.0
        
        # prior probability (base rate from historical data)
        # in production, this should be computed from verified_matches table
        p_match = 0.05
        
        # sort signals by strength (confidence * weight)
        sorted_signals = sorted(
            self.signals, 
            key=lambda s: s.confidence * s.weight, 
            reverse=True
        )
        
        # accumulate signals with dampening for correlation
        dampening = 0.85  # reduces impact of correlated signals
        
        for signal in sorted_signals:
            # weighted signal strength
            # FORCE TYPE CONVERSION (in case DuckDB returns strings)
            signal_strength = float(signal.confidence) * float(signal.weight)
            
            # bayesian-style update with dampening
            p_match = p_match + (1.0 - p_match) * signal_strength * dampening
            
            # reduce dampening for subsequent signals (they're likely more correlated)
            dampening *= 0.95
        
        self.final_confidence = min(p_match, 0.99)
        return self.final_confidence
    
    

    def get_signal_diversity(self) -> int:
        """
        Returns count of unique signal types.
        Higher diversity = more reliable match.
        """
        return len(set(s.strategy for s in self.signals))
    

    
    def get_top_signals(self, n: int = 3) -> List[MatchSignal]:
        """
        Returns top N signals by weighted confidence.
        """
        return sorted(
            self.signals,
            key=lambda s: float(s.confidence) * float(s.weight),  # ← FORCE FLOAT
            reverse=True
        )[:n]