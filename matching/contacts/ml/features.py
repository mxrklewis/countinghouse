"""
Feature engineering for XGBoost model.
Converts match candidates with signals into numeric feature vectors.
"""

import numpy as np
from typing import List
from matching.contacts.core.types import MatchCandidate, MatchStrategy




class FeatureExtractor:
    """
    Extracts numeric features from match candidates for ML models.
    """
    
    def __init__(self):
        # define feature order (must be consistent)
        self.signal_features = [
            MatchStrategy.DOMAIN_EXACT.value,
            MatchStrategy.DOMAIN_FUZZY.value,
            MatchStrategy.NAME_SIMILARITY.value,
            MatchStrategy.PHONE_SEQUENTIAL.value,
            MatchStrategy.PHONE_AREA_CODE.value,
            MatchStrategy.GEO_MICRO.value,
            MatchStrategy.UPDATE_PATTERN.value,
            MatchStrategy.GRAPH_COOCCURRENCE.value,
            MatchStrategy.COMMON_NAME.value,
            MatchStrategy.TITLE_HIERARCHY.value,
            MatchStrategy.BATCH_TIMING.value
        ]
        
        self.n_signal_features = len(self.signal_features)
        self.n_meta_features = 4
        self.n_total_features = self.n_signal_features + self.n_meta_features
    
    
    def extract_from_candidate(self, candidate: MatchCandidate) -> np.ndarray:
        """
        Extracts feature vector from a single match candidate.
        
        Args:
            candidate: MatchCandidate with signals
        
        Returns:
            numpy array of shape (n_features,)
        
        Features:
        - [0-10]: Weighted confidence for each signal type (0 if not present)
        - [11]: Total number of signals that fired
        - [12]: Maximum individual signal confidence
        - [13]: Signal diversity (number of unique signal types)
        - [14]: Weighted average confidence
        """
        features = np.zeros(self.n_total_features)
        
        # build signal confidence map
        signal_map = {signal.strategy.value: signal.confidence * signal.weight 
                      for signal in candidate.signals}
        
        # populate signal features
        for i, strategy in enumerate(self.signal_features):
            features[i] = signal_map.get(strategy, 0.0)
        
        # meta features
        if candidate.signals:
            features[self.n_signal_features] = len(candidate.signals)  # signal count
            features[self.n_signal_features + 1] = max([s.confidence for s in candidate.signals])  # max conf
            features[self.n_signal_features + 2] = candidate.get_signal_diversity()  # diversity
            features[self.n_signal_features + 3] = np.mean([s.confidence * s.weight for s in candidate.signals])  # weighted avg
        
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
            "meta_max_confidence",
            "meta_signal_diversity",
            "meta_weighted_avg_conf"
        ])
        
        return names