import logging
import json

from uuid import UUID

from matching.database.client import DuckDBClient
from matching.stripe.core.types import EntityType
from matching.stripe.database.models import (
    STRIPE_SIGNAL_WEIGHTS
)

from typing import Optional


logger = logging.getLogger('stripe.matching.activelearning')




class ActiveLearner:
    """
    Active learning system for entity matching.
    
    Privacy-compliant:
    - Only stores signal patterns (which strategies fired)
    - No personal identifiers (names, emails, phones) in training
    """
    
    def __init__(self, db: DuckDBClient, entity_type: EntityType, alias: Optional[str] = None):
        self.db = db

        # convert string to enum if needed
        if isinstance(entity_type, str):
            try:
                self.entity_type = EntityType(entity_type)  # "transactions" → EntityType.TRANSACTIONS
            
            except ValueError:
                raise Exception("Invalid type") 
        
        else:
            self.entity_type = entity_type
        
        self.verification_count = 0
        self.auto_retrain_threshold = 50


        self.alias = alias

    
    def set_transaction_tables(self, alias):
        if not self.alias:
            self.alias = 'pg_user'

        TRANSACTION_MATCHES = f'{self.alias}.public.transaction_matches'
        VERIFIED_TRANSACTION_MATCHES = f'{self.alias}.public.verified_transaction_matches'

        return TRANSACTION_MATCHES, VERIFIED_TRANSACTION_MATCHES


    def set_customers_tables(self, alias):
        if not self.alias:
            self.alias = 'pg_user'
            
        CUSTOMER_MATCHES = f'{self.alias}.public.customer_matches'
        VERIFIED_CUSTOMER_MATCHES = f'{self.alias}.public.verified_customer_matches'

        return CUSTOMER_MATCHES, VERIFIED_CUSTOMER_MATCHES
    

    
    def _get_table_names(self) -> tuple:
        """
        Returns appropriate table names based on entity type.
        
        Returns:
            (matches_table, verified_matches_table)
        """
        
        if self.entity_type == EntityType.TRANSACTIONS:
            return self.set_transaction_tables(self.alias)
        
        elif self.entity_type == EntityType.CUSTOMERS:
            return self.set_customers_tables(self.alias)
    

    
    def record_verification(
        self,
        entity_id: UUID,
        target_type: str,
        target_id: UUID,
        is_correct: bool,
        notes: str = None
    ):
        """
        Records human verification of a match.
        
        Privacy: Only stores which signals fired, not actual data values.
        
        Args:
            entity_id: UUID of transaction or customer
            target_type: 'company', 'contact', or 'deal'
            target_id: UUID of target entity
            is_correct: True if match is correct
            notes: Optional verification notes
        """

        matches_table, verified_table = self._get_table_names()
        
        entity_id_col = "transaction_id" if self.entity_type == EntityType.TRANSACTIONS else "customer_id"
        

        try:
            # 1. get original match with signals
            match_query = f"""
                SELECT id, confidence_score, signals_used, evidence
                FROM {matches_table}
                WHERE {entity_id_col} = ? AND target_type = ? AND target_id = ?
            """
            
            result = self.db.execute(match_query, {
                "1": str(entity_id),
                "2": target_type,
                "3": str(target_id)
            })
            
            if not result:
                logger.warning(f"No match found for verification: {entity_id} -> {target_id}")
                return
            
            match = result[0]
            logger.info(match)

            # 2. get ALL possible strategies to track absent signals
            all_strategies_query = f"SELECT strategy FROM {STRIPE_SIGNAL_WEIGHTS}"
           
            all_strats_result = self.db.execute(all_strategies_query)
            all_strategies = {row['strategy'] for row in all_strats_result}
            

            # 3. build signals_present dict (privacy: only strategy names, no values)
            signals_used = match.get('signals_used', [])
            signals_present = {
                strategy: {"present": True}
                for strategy in signals_used
            }
            

            # 4. build signals_absent dict
            signals_absent = {
                strategy: {"absent": True}
                for strategy in all_strategies
                if strategy not in signals_present
            }
            


            logger.info('checkpoint 1.1')
            # 5. insert verification record (privacy-compliant)
            insert_query = f"""
                INSERT INTO {verified_table} (
                    {entity_id_col}, target_type, target_id, is_correct,
                    signals_present, signals_absent,
                    confidence_at_verification, notes
                )
                VALUES (
                    :{entity_id_col},
                    :target_type,
                    :target_id,
                    :is_correct,
                    :signals_present,
                    :signals_absent,
                    :confidence_at_verification,
                    :notes
                )
                ON CONFLICT ({entity_id_col}, target_type, target_id)
                DO UPDATE SET
                    is_correct = excluded.is_correct,
                    signals_present = excluded.signals_present,
                    signals_absent = excluded.signals_absent,
                    notes = excluded.notes,
                    verified_at = CURRENT_TIMESTAMP
            """
            
            self.db.execute(insert_query, {
                f'{entity_id_col}' : str(entity_id),
                'target_type': target_type,
                'target_id': str(target_id),
                'is_correct': is_correct,
                'signals_present': json.dumps(signals_present),
                'signals_absent': json.dumps(signals_absent),
                'confidence_at_verification': match.get('confidence_score'),
                'notes': notes
            })
            
            logger.info('checkpoint 1.2')

            # 6. update match status
            status = 'verified' if is_correct else 'rejected'
            update_query = f"""
                UPDATE {matches_table}
                SET status = ?, verified_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """
            
            self.db.execute(update_query, {"1": status, "2": match['id']})
            
            self.db.commit()
            

            # 7. increment verification counter
            self.verification_count += 1
            
            logger.info(
                f"✓ Verification recorded: {status} "
                f"(confidence: {match.get('confidence_score', 0):.2%}, count: {self.verification_count})"
            )


        except Exception as e:
            self.db.rollback()
            logger.error(f"✗ Error recording verification: {e}")
            raise
    
    

    def should_auto_retrain(self) -> bool:
        """
        Checks if auto-retraining threshold has been reached.
        """
        return self.verification_count >= self.auto_retrain_threshold
    

    
    def retrain_weights(self):
        """
        Retrains signal weights using F1 score optimization.
        
        Privacy-compliant: Only uses aggregate statistics (TP, FP, FN counts).
        No individual entity data is accessed.
        """
        _, verified_table = self._get_table_names()
        
        logger.info("🔄 Retraining signal weights (F1 optimization)...")
        
        try:
            # 1. compute TP, FP, FN for each strategy
            stats_query = f"""
                WITH strategy_list AS (
                    SELECT strategy FROM {STRIPE_SIGNAL_WEIGHTS}
                ),
                verification_stats AS (
                    SELECT 
                        sl.strategy,
                        -- true positives: signal fired AND match was correct
                        COUNT(CASE 
                            WHEN vm.is_correct = true 
                            AND json_extract(vm.signals_present, '$.' || sl.strategy) IS NOT NULL 
                            THEN 1 
                        END) as tp,
                        -- false positives: signal fired AND match was incorrect
                        COUNT(CASE 
                            WHEN vm.is_correct = false 
                            AND json_extract(vm.signals_present, '$.' || sl.strategy) IS NOT NULL 
                            THEN 1 
                        END) as fp,
                        -- false negatives: signal didn't fire AND match was correct
                        COUNT(CASE 
                            WHEN vm.is_correct = true 
                            AND json_extract(vm.signals_absent, '$.' || sl.strategy) IS NOT NULL 
                            THEN 1 
                        END) as fn,
                        -- true negatives: signal didn't fire AND match was incorrect
                        COUNT(CASE 
                            WHEN vm.is_correct = false 
                            AND json_extract(vm.signals_absent, '$.' || sl.strategy) IS NOT NULL 
                            THEN 1 
                        END) as tn
                    FROM strategy_list sl
                    CROSS JOIN {verified_table} vm
                    GROUP BY sl.strategy
                )
                SELECT * FROM verification_stats
            """
            
            result = self.db.execute(stats_query)
            
            # 2. calculate precision, recall, f1 for each strategy
            updates = []
            
            for row in result:
                strategy = row['strategy']
                tp = row['tp']
                fp = row['fp']
                fn = row['fn']
                tn = row['tn']
                
                # skip strategies with no data
                if tp + fp + fn == 0:
                    continue
                
                # calculate metrics
                precision = tp / (tp + fp) if (tp + fp) > 0 else 0
                recall = tp / (tp + fn) if (tp + fn) > 0 else 0
                f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0
                
                # weight formula: baseline 0.5 + f1 boost (max weight = 1.5)
                new_weight = 0.5 + (f1 * 1.0)
                
                updates.append({
                    'strategy': strategy,
                    'weight': new_weight,
                    'tp': tp,
                    'fp': fp,
                    'fn': fn,
                    'tn': tn,
                    'precision': precision,
                    'recall': recall,
                    'f1': f1
                })
                
                logger.info(
                    f"  {strategy}: F1={f1:.3f}, P={precision:.3f}, R={recall:.3f}, "
                    f"weight={new_weight:.3f}"
                )
            
            # 3. batch update weights
            if updates:
                update_query = f"""
                    UPDATE {STRIPE_SIGNAL_WEIGHTS}
                    SET 
                        weight = ?,
                        true_positives = ?,
                        false_positives = ?,
                        false_negatives = ?,
                        true_negatives = ?,
                        precision = ?,
                        recall = ?,
                        f1_score = ?,
                        last_updated = CURRENT_TIMESTAMP
                    WHERE strategy = ?
                """
                
                for update in updates:
                    self.db.execute(update_query, {
                        "1": update['weight'],
                        "2": update['tp'],
                        "3": update['fp'],
                        "4": update['fn'],
                        "5": update['tn'],
                        "6": update['precision'],
                        "7": update['recall'],
                        "8": update['f1'],
                        "9": update['strategy']
                    })
                
                self.db.commit()
                
                # reset verification counter
                self.verification_count = 0
                
                logger.info(f"✓ Updated weights for {len(updates)} strategies")
            
            else:
                logger.warning("⚠ No verification data available for retraining")
            

        except Exception as e:
            self.db.rollback()
            logger.error(f"✗ Error retraining weights: {e}")
           
            raise