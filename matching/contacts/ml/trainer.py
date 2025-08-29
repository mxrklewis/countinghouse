"""
XGBoost model training pipeline for match prediction.
Trains on verified matches and saves model for production use.
"""

import argparse
import logging
import json

import xgboost as xgb
import numpy as np

from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, roc_auc_score, confusion_matrix

from typing import Tuple, Dict
from datetime import datetime

from api.database.session import get_session
from matching.database.client import DuckDBClient
from matching.contacts.database.models import VERIFIED_MATCHES
from matching.contacts.core.types import MatchCandidate, MatchSignal, MatchStrategy
from matching.contacts.ml.features import FeatureExtractor



logger = logging.getLogger("contacts.matching.machinelearning")



class XGBoostTrainer:
    """
    Trains and evaluates XGBoost model for match prediction.
    """
    
    def __init__(self, db: DuckDBClient):
        self.db = db
        self.feature_extractor = FeatureExtractor()
        self.model = None
    

    
    def load_training_data(self) -> Tuple[np.ndarray, np.ndarray]:
        """
        Loads training data from verified_matches table.
        
        Returns:
            X: Feature matrix (n_samples, n_features)
            y: Labels (n_samples,) - 1 for correct, 0 for incorrect
        """
        logger.info("Loading training data from verified_matches...")
        
        # fetch all verified matches
        query = f"""
            SELECT 
                contact_id,
                company_id,
                is_correct,
                signals_present,
                confidence_at_verification
            FROM {VERIFIED_MATCHES}
        """
        
        result = self.db.execute(query)
        
        if not result:
            raise ValueError("No verified matches found. Cannot train model.")
        
        logger.info(f"Found {len(result)} verified matches")
        
        # convert to match candidates for feature extraction
        candidates = []
        labels = []
        
        for row in result:
            # reconstruct signals from signals_present JSON
            signals_dict = json.loads(row['signals_present']) if isinstance(row['signals_present'], str) else row['signals_present']
            
            # create match candidate
            candidate = MatchCandidate(
                contact_id=row['contact_id'],
                company_id=row['company_id'],
                signals=[],
                final_confidence=row['confidence_at_verification']
            )
            
            # reconstruct signals (simplified - we only know which strategies fired)
            # in production, you'd want to store full signal evidence
            for strategy_name in signals_dict.keys():
                try:
                    strategy = MatchStrategy(strategy_name)
                    # create dummy signal (we don't have original confidence/evidence)
                    # using final_confidence as proxy
                    signal = MatchSignal(
                        strategy=strategy,
                        confidence=row['confidence_at_verification'],
                        evidence={},
                        weight=1.0
                    )
                    candidate.signals.append(signal)
                except ValueError:
                    # skip unknown strategies
                    continue
            
            candidates.append(candidate)
            labels.append(1 if row['is_correct'] else 0)
        
        # extract features
        X = self.feature_extractor.extract_batch(candidates)
        y = np.array(labels)
        
        logger.info(f"Extracted features: X.shape={X.shape}, y.shape={y.shape}")
        logger.info(f"Class distribution: {np.bincount(y)}")
        
        return X, y
    
    
    
    def train(
        self,
        test_size: float = 0.2,
        random_state: int = 42,
        **xgb_params
    ) -> Dict:
        """
        Trains XGBoost model on verified matches.
        
        Args:
            test_size: Fraction of data for testing
            random_state: Random seed for reproducibility
            **xgb_params: Additional XGBoost parameters
        
        Returns:
            Dictionary with training metrics
        """
        logger.info("Starting XGBoost training...")
        
        # load data
        X, y = self.load_training_data()
        
        # split train/test
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=test_size, random_state=random_state, stratify=y
        )
        
        logger.info(f"Train size: {len(X_train)}, Test size: {len(X_test)}")
        
        # default xgboost parameters
        default_params = {
            'max_depth': 6,
            'learning_rate': 0.1,
            'n_estimators': 100,
            'objective': 'binary:logistic',
            'eval_metric': 'auc',
            'use_label_encoder': False,
            'random_state': random_state
        }
        
        # merge with user params
        default_params.update(xgb_params)
        
        # train model
        logger.info(f"Training with params: {default_params}")
        
        self.model = xgb.XGBClassifier(**default_params)
        
        self.model.fit(
            X_train, y_train,
            eval_set=[(X_test, y_test)],
            verbose=True
        )
        
        # evaluate
        y_pred = self.model.predict(X_test)
        y_pred_proba = self.model.predict_proba(X_test)[:, 1]
        
        # metrics
        auc = roc_auc_score(y_test, y_pred_proba)
        cm = confusion_matrix(y_test, y_pred)
        report = classification_report(y_test, y_pred, output_dict=True)
        
        logger.info(f"\n{classification_report(y_test, y_pred)}")
        logger.info(f"ROC AUC: {auc:.4f}")
        logger.info(f"Confusion Matrix:\n{cm}")
        
        # feature importance
        feature_names = self.feature_extractor.get_feature_names()
        importance = self.model.feature_importances_
        
        logger.info("\nTop 10 Feature Importances:")
        sorted_idx = np.argsort(importance)[::-1]
        for i in sorted_idx[:10]:
            logger.info(f"  {feature_names[i]}: {importance[i]:.4f}")
        
        return {
            'auc': auc,
            'confusion_matrix': cm.tolist(),
            'classification_report': report,
            'feature_importance': dict(zip(feature_names, importance.tolist())),
            'n_train': len(X_train),
            'n_test': len(X_test),
            'timestamp': datetime.now().isoformat()
        }
    
    
    def save_model(self, filepath: str = "apollo_xgb.model"):
        """
        Saves trained model to file.
        
        Args:
            filepath: Path to save model
        """
        if self.model is None:
            raise ValueError("No model trained. Call train() first.")
        
        self.model.save_model(filepath)
        logger.info(f"✓ Model saved to {filepath}")
    
    
    def load_model(self, filepath: str = "apollo_xgb.model"):
        """
        Loads model from file.
        
        Args:
            filepath: Path to model file
        """
        self.model = xgb.XGBClassifier()
        self.model.load_model(filepath)
        logger.info(f"✓ Model loaded from {filepath}")




# cli interface for training
if __name__ == "__main__":
    
    parser = argparse.ArgumentParser(description="Train XGBoost model for Apollo matching")
    parser.add_argument("--test-size", type=float, default=0.2, help="Test set size (default: 0.2)")
    parser.add_argument("--max-depth", type=int, default=6, help="Max tree depth (default: 6)")
    parser.add_argument("--learning-rate", type=float, default=0.1, help="Learning rate (default: 0.1)")
    parser.add_argument("--n-estimators", type=int, default=100, help="Number of trees (default: 100)")
    parser.add_argument("--output", type=str, default="apollo_xgb.model", help="Output model path")
    
    args = parser.parse_args()
    
    # train model
    db = get_session()
    trainer = XGBoostTrainer(db)
    
    metrics = trainer.train(
        test_size=args.test_size,
        max_depth=args.max_depth,
        learning_rate=args.learning_rate,
        n_estimators=args.n_estimators
    )
    
    trainer.save_model(args.output)
    
    # save metrics
    metrics_path = args.output.replace('.model', '_metrics.json')
    with open(metrics_path, 'w') as f:
        json.dump(metrics, f, indent=2)
    
    logger.info(f"✓ Training complete. Metrics saved to {metrics_path}")