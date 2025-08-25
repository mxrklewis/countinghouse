import logging
import json

from uuid import UUID

from matching.database.client import DuckDBClient
from matching.contacts.database.models import SIGNAL_WEIGHTS

from typing import Optional



logger = logging.getLogger('contacts.matching.activelearning')




class ActiveLearner:
    """
    Implements active learning loop for match verification and weight retraining.
    Tracks true positives, false positives, and false negatives for F1 optimization.
    """
    
    def __init__(self, db: DuckDBClient, alias: Optional[str] = None):
        self.db = db
        self.verification_count = 0
        self.auto_retrain_threshold = 50  # auto-retrain after 50 verifications

        self.alias = alias


    def set_contact_tables(self):
        if not self.alias:
            self.alias = 'pg_user'

        MATCHES = f'{self.alias}.public.matches'
        VERIFIED_MATCHES = f'{self.alias}.public.verified_matches'

        return MATCHES, VERIFIED_MATCHES
    
    
    def record_verification(
        self, 
        contact_id: UUID, 
        company_id: UUID, 
        is_correct: bool, 
        notes: str = None
    ):
        """
        Records human verification of a match and updates match status.
        
        Args:
            contact_id: UUID of contact
            company_id: UUID of company
            is_correct: True if match is correct, False if incorrect
            notes: Optional notes from verifier
        """

        try:

            MATCHES, VERIFIED_MATCHES = self.set_contact_tables()

            # 1. get original match with strategies
            match_query = f"""
                SELECT id, confidence_score, strategies_used 
                FROM {MATCHES}
                WHERE contact_id = ? AND company_id = ?
            """
            
            result = self.db.execute(match_query, {"1": str(contact_id), "2": str(company_id)})
            
            if not result:
                logger.warning(f"No match found for verification: {contact_id} -> {company_id}")
                return
            
            match = result[0]
            
            
            # 2. get ALL possible strategies to track absent signals
            all_strategies_query = f"SELECT strategy FROM {SIGNAL_WEIGHTS}"

            all_strats_result = self.db.execute(all_strategies_query)
            all_strategies = {row['strategy'] for row in all_strats_result}
            

            # 3. build signals_present dict
            strategies_used = match.get('strategies_used', [])
            signals_present = {
                strategy: {"present": True} 
                for strategy in strategies_used
            }
            

            # 4. build signals_absent dict (strategies that DIDN'T fire)
            signals_absent = {
                strategy: {"absent": True}
                for strategy in all_strategies
                if strategy not in signals_present
            }
            

            # 5. insert verification record
            insert_query = f"""
                INSERT INTO {VERIFIED_MATCHES} (
                    contact_id, company_id, is_correct, 
                    signals_present, signals_absent,
                    confidence_at_verification, notes
                )
                VALUES (
                    :contact_id,
                    :company_id,
                    :is_correct,
                    :signals_present,
                    :signals_absent,
                    :confidence_at_verification,
                    :notes
                )
                ON CONFLICT (contact_id, company_id) 
                DO UPDATE SET
                    is_correct = excluded.is_correct,
                    signals_present = excluded.signals_present,
                    signals_absent = excluded.signals_absent,
                    notes = excluded.notes,
                    verified_at = CURRENT_TIMESTAMP
            """
            
            self.db.execute(insert_query, {
                "contact_id": str(contact_id),
                "company_id": str(company_id),
                "is_correct": is_correct,
                "signals_present": json.dumps(signals_present),
                "signals_absent": json.dumps(signals_absent),
                "confidence_at_verification": match.get('confidence_score'),
                "notes": notes
            })
            

            # 6. update match status
            status = 'verified' if is_correct else 'rejected'
            
            update_query = f"""
                UPDATE {MATCHES}
                SET status = ?, verified_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """
            
            self.db.execute(update_query, {"1": status, "2": match['id']})
            
            self.db.commit()
            

            # 7. increment verification counter
            self.verification_count += 1
            
            logger.info(
                f"✓ Verification recorded: {status} "
                f"(confidence: {match.get('confidence_score', 0):.2f}, "
                f"count: {self.verification_count})"
            )


        except Exception as e:
            self.db.rollback()
            logger.error(f"✗ Error recording verification: {e}")
            raise
    


    
    def should_auto_retrain(self) -> bool:
        """
        Checks if auto-retraining threshold has been reached.
        
        Returns:
            True if should trigger auto-retrain
        """
        return self.verification_count >= self.auto_retrain_threshold
    


    
    
    def retrain_weights(self):
        """
        Retrains signal weights using F1 score optimization.
        
        Computes true positives, false positives, and false negatives for each strategy
        based on verified_matches table, then updates weights proportional to F1 score.
        """
        logger.info("🔄 Retraining signal weights (F1 optimization)...")
        
        try:
            # 1. compute TP, FP, FN for each strategy
            stats_query = f"""
                WITH strategy_list AS (
                    SELECT strategy FROM {SIGNAL_WEIGHTS}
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
                    CROSS JOIN {VERIFIED_MATCHES} vm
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
                    UPDATE {SIGNAL_WEIGHTS}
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