"""
Feature engineering for entity matching XGBoost model.
Converts match candidates with signals into numeric feature vectors.
"""

import numpy as np

from typing import List
from matching.stripe.core.types import MatchCandidate, MatchStrategy



class FeatureExtractor:
    """
    Extracts numeric features from match candidates for ML models.
    
    Privacy-compliant: Only uses signal patterns, no PII.
    """
    
    def __init__(self):
        # define feature order (must be consistent)
        self.signal_features = [
            MatchStrategy.NAME_EXACT.value,
            MatchStrategy.NAME_SIMILARITY.value,
            MatchStrategy.EMAIL_EXACT.value,
            MatchStrategy.EMAIL_DOMAIN.value,
            MatchStrategy.PHONE_EXACT.value,
            MatchStrategy.PHONE_AREA_CODE.value,
            MatchStrategy.LOCATION_SIMILARITY.value,
            MatchStrategy.TEMPORAL_PROXIMITY.value,
            MatchStrategy.RELATIONSHIP_BOOST.value
        ]
        
        self.n_signal_features = len(self.signal_features)
        self.n_meta_features = 2
        self.n_total_features = self.n_signal_features + self.n_meta_features
    
    
    def extract_from_candidate(self, candidate: MatchCandidate) -> np.ndarray:
        """
        Extracts feature vector from a single match candidate.
        
        Args:
            candidate: MatchCandidate with signals
        
        Returns:
            numpy array of shape (n_features,)
        
        Features:
        - [0-8]: Weighted confidence for each signal type (0 if not present)
        - [9]: Total number of signals that fired
        - [10]: Maximum individual signal confidence
        """
        features = np.zeros(self.n_total_features)
        
        # build signal confidence map
        signal_map = {
            signal.strategy.value: signal.confidence * signal.weight 
            for signal in candidate.signals
        }
        
        # populate signal features
        for i, strategy in enumerate(self.signal_features):
            features[i] = signal_map.get(strategy, 0.0)
        
        # meta features
        if candidate.signals:
            features[self.n_signal_features] = len(candidate.signals)  # signal count
            features[self.n_signal_features + 1] = max([s.confidence for s in candidate.signals])  # max confidence
        
        return features
    
    
    def extract_batch(self, candidates: List[MatchCandidate]) -> np.ndarray:
        """
        Extracts feature matrix from multiple candidates.
        
        Args:
            candidates: List of MatchCandidate objects
        
        Returns:
            numpy array of shape (n_candidates, n_features)
        """
        return np.array([self.extract_from_candidate(c) for c in candidates])
    
    
    def get_feature_names(self) -> List[str]:
        """
        Returns list of feature names for interpretability.
        """
        names = []
        
        # signal features
        for strategy in self.signal_features:
            names.append(f"signal_{strategy}")
        
        # meta features
        names.extend([
            "meta_signal_count",
            "meta_max_confidence"
        ])
        
        return names