"""
XGBoost model training pipeline for entity matching.
Trains on verified matches WITHOUT using any personal identifiers (UUIDs).

Privacy-compliant: Only uses aggregate signal patterns, no PII.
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
from matching.stripe.database.models import VERIFIED_CUSTOMER_MATCHES, VERIFIED_TRANSACTION_MATCHES
from matching.stripe.core.types import MatchStrategy, EntityType
from matching.contacts.ml.features import FeatureExtractor


logger = logging.getLogger('stripe.matching.machinelearning')



class XGBoostTrainer:
    """
    Trains and evaluates XGBoost model for entity match prediction.
    
    Privacy-compliant: Trains on signal patterns without using entity/target IDs.
    Works for both transaction matches and customer matches (same model).
    """
    
    def __init__(self, db: DuckDBClient, entity_type: EntityType = EntityType.TRANSACTIONS):
        self.db = db
        self.entity_type = entity_type
        
        self.feature_extractor = FeatureExtractor()
        self.model = None
    

    def _get_verified_table_name(self) -> str:
        """
        Returns appropriate table name based on entity type.
        """

        if self.entity_type == EntityType.TRANSACTIONS:
            return VERIFIED_TRANSACTION_MATCHES
        
        else:
            return VERIFIED_CUSTOMER_MATCHES
        

    
    def load_training_data(self) -> Tuple[np.ndarray, np.ndarray]:
        """
        Loads training data from verified matches tables.
        
        Privacy: Does NOT use entity_id or target_id in training.
        Only extracts signal patterns and verification outcomes.
        
        Returns:
            X: Feature matrix (n_samples, n_features)
            y: Labels (n_samples,) - 1 for correct, 0 for incorrect
        """
        logger.info(f"Loading training data for {self.entity_type.value}...")
        
        # determine which verified matches table to use
        # table_name = f"verified_{self.entity_type.value[:-1]}_matches"  # transactions → transaction_matches
        
        table_name = self._get_verified_table_name()

        # fetch ONLY signal patterns and outcomes (no IDs needed)
        query = f"""
            SELECT 
                signals_present,
                is_correct,
                confidence_at_verification
            FROM {table_name}
        """
        
        result = self.db.execute(query)
        
        if not result:
            raise ValueError(f"No verified matches found in {table_name}. Cannot train model.")
        
        logger.info(f"Found {len(result)} verified matches")
        
        # convert to features WITHOUT using IDs
        X_list = []
        y_list = []
        
        for row in result:
            # extract which signals fired
            signals_dict = json.loads(row['signals_present']) if isinstance(row['signals_present'], str) else row['signals_present']
            
            # build feature vector from signal patterns
            features = self._signals_to_feature_vector(
                signals_dict, 
                row['confidence_at_verification']
            )
            
            X_list.append(features)
            y_list.append(1 if row['is_correct'] else 0)
        
        # convert to numpy arrays
        X = np.array(X_list)
        y = np.array(y_list)
        
        logger.info(f"Extracted features: X.shape={X.shape}, y.shape={y.shape}")
        logger.info(f"Class distribution: Positive={np.sum(y)}, Negative={len(y)-np.sum(y)}")
        
        return X, y
    


    
    def _signals_to_feature_vector(
        self, 
        signals_dict: Dict, 
        confidence: float
    ) -> np.ndarray:
        """
        Converts signal patterns to feature vector WITHOUT using IDs.
        
        Args:
            signals_dict: Dict of signals that fired (e.g., {"name_exact": {"present": true}})
            confidence: Overall confidence at verification
        
        Returns:
            Feature vector (11 features)
        """
        # initialize feature vector (11 features)
        features = np.zeros(11)
        
        # map strategy names to feature indices
        strategy_to_index = {
            MatchStrategy.NAME_EXACT.value: 0,
            MatchStrategy.NAME_SIMILARITY.value: 1,
            MatchStrategy.EMAIL_EXACT.value: 2,
            MatchStrategy.EMAIL_DOMAIN.value: 3,
            MatchStrategy.PHONE_EXACT.value: 4,
            MatchStrategy.PHONE_AREA_CODE.value: 5,
            MatchStrategy.LOCATION_SIMILARITY.value: 6,
            MatchStrategy.TEMPORAL_PROXIMITY.value: 7,
            MatchStrategy.RELATIONSHIP_BOOST.value: 8
        }
        
        # populate signal features (indices 0-8)
        # we use confidence as proxy since we don't have individual signal confidences
        signal_count = 0
        for strategy_name in signals_dict.keys():
            if strategy_name in strategy_to_index:
                idx = strategy_to_index[strategy_name]
                features[idx] = confidence  # use overall confidence as proxy
                signal_count += 1
        
        # meta features (indices 9-10)
        features[9] = signal_count  # total signal count
        features[10] = confidence  # max confidence (using overall as proxy)
        
        return features
    
    

    def train(
        self,
        test_size: float = 0.2,
        random_state: int = 42,
        **xgb_params
    ) -> Dict:
        """
        Trains XGBoost model on verified matches.
        
        Privacy-compliant: No IDs used in training process.
        
        Args:
            test_size: Fraction of data for testing
            random_state: Random seed for reproducibility
            **xgb_params: Additional XGBoost parameters
        
        Returns:
            Dictionary with training metrics
        """
        logger.info(f"Starting XGBoost training for {self.entity_type.value} (privacy-compliant mode)...")
        
        # load data (no IDs)
        X, y = self.load_training_data()
        
        # check minimum sample size
        if len(X) < 100:
            logger.warning(f"Only {len(X)} samples available. Recommend 100+ for stable training.")
        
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
            'random_state': random_state,
            'min_child_weight': 5,  # prevent overfitting on small datasets
            'subsample': 0.8,
            'colsample_bytree': 0.8
        }
        
        # merge with customer params
        default_params.update(xgb_params)
        
        # train model
        logger.info(f"Training with params: {default_params}")
        
        self.model = xgb.XGBClassifier(**default_params)
        
        self.model.fit(
            X_train, y_train,
            eval_set=[(X_test, y_test)],
            verbose=False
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
        
        logger.info("\nTop Feature Importances:")
        sorted_idx = np.argsort(importance)[::-1]
        for i in sorted_idx[:9]:  # show all 9 signal features
            logger.info(f"  {feature_names[i]}: {importance[i]:.4f}")
        
        return {
            'entity_type': self.entity_type.value,
            'auc': float(auc),
            'confusion_matrix': cm.tolist(),
            'classification_report': report,
            'feature_importance': dict(zip(feature_names, importance.tolist())),
            'n_train': len(X_train),
            'n_test': len(X_test),
            'timestamp': datetime.now().isoformat(),
            'privacy_compliant': True  # flag indicating no PII used
        }
    
    
    def save_model(self, transactionpath: str = "entity_matching_xgb.model"):
        """
        Saves trained model to transaction.
        
        Args:
            transactionpath: Path to save model
        """
        if self.model is None:
            raise ValueError("No model trained. Call train() first.")
        
        self.model.save_model(transactionpath)
        logger.info(f"✓ Model saved to {transactionpath}")
        
        # also save metadata
        metadata = {
            'training_date': datetime.now().isoformat(),
            'entity_type': self.entity_type.value,
            'privacy_compliant': True,
            'note': 'Model trained without using entity/target identifiers. Works for both transactions and customers.'
        }
        
        metadata_path = transactionpath.replace('.model', '_metadata.json')
        with open(metadata_path, 'w') as f:
            json.dump(metadata, f, indent=2)
        
        logger.info(f"✓ Metadata saved to {metadata_path}")
    
    
    def load_model(self, transactionpath: str = "entity_matching_xgb.model"):
        """
        Loads model from transaction.
        
        Args:
            transactionpath: Path to model transaction
        """
        self.model = xgb.XGBClassifier()
        self.model.load_model(transactionpath)
        logger.info(f"✓ Model loaded from {transactionpath}")




# cli interface for training
if __name__ == "__main__":
    
    parser = argparse.ArgumentParser(description="Train XGBoost model for entity matching (privacy-compliant)")
    parser.add_argument("--entity-type", type=str, default="transactions", choices=["transactions", "customers"], help="Entity type to train on")
    parser.add_argument("--test-size", type=float, default=0.2, help="Test set size (default: 0.2)")
    parser.add_argument("--max-depth", type=int, default=6, help="Max tree depth (default: 6)")
    parser.add_argument("--learning-rate", type=float, default=0.1, help="Learning rate (default: 0.1)")
    parser.add_argument("--n-estimators", type=int, default=100, help="Number of trees (default: 100)")
    parser.add_argument("--output", type=str, default="entity_matching_xgb.model", help="Output model path")
    
    args = parser.parse_args()
    
    # train model
    db = get_session()
    entity_type = EntityType.TRANSACTIONS if args.entity_type == "transactions" else EntityType.CUSTOMERS
    trainer = XGBoostTrainer(db, entity_type)
    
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
    logger.info(f"✓ Privacy-compliant: No personal identifiers used in training")