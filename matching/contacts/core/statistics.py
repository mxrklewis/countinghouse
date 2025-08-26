import logging

from matching.database.client import DuckDBClient
from matching.contacts.database.models import SIGNAL_WEIGHTS, MATCHES, VERIFIED_MATCHES


logger = logging.getLogger('contacts.matching.statistics')




class MatchingStats:
    """
    Generates statistical reports on matching performance.
    """
    
    def __init__(self, db: DuckDBClient):
        self.db = db
    
    
    def generate_summary(self) -> str:
        """
        Generates comprehensive matching statistics report.
        
        Returns formatted string with:
        - Overall match counts by status
        - Average confidence scores
        - Strategy performance table
        - Data quality metrics
        """
        try:
            # 1. overall statistics
            queries = {
                'total_contacts': "SELECT COUNT(*) as count FROM normalized_contacts",
                'total_companies': "SELECT COUNT(*) as count FROM normalized_companies",
                'total_matches': f"SELECT COUNT(*) as count FROM {MATCHES}",
                'auto_accepted': f"SELECT COUNT(*) as count FROM {MATCHES} WHERE status = 'auto_accepted'",
                'verified': f"SELECT COUNT(*) as count FROM {MATCHES} WHERE status = 'verified'",
                'rejected': f"SELECT COUNT(*) as count FROM {MATCHES} WHERE status = 'rejected'",
                'pending': f"SELECT COUNT(*) as count FROM {MATCHES} WHERE status = 'pending'",
                'avg_conf': f"SELECT AVG(confidence_score) as avg FROM {MATCHES} WHERE status != 'rejected'",
                'verification_count': f"SELECT COUNT(*) as count FROM {VERIFIED_MATCHES}",
                'accuracy': f"""
                    SELECT 
                        CAST(COUNT(CASE WHEN is_correct = true THEN 1 END) AS DOUBLE) / 
                        NULLIF(COUNT(*), 0) as accuracy
                    FROM {VERIFIED_MATCHES}
                """
            }
            
            stats = {}

            for key, query in queries.items():
                result = self.db.fetchone(query)
                
                if result:
                    # extract first value from result dict
                    val = list(result.values())[0]
                    stats[key] = val if val is not None else 0
                else:
                    stats[key] = 0
            

            # 2. build output
            output = []
            output.append("\n" + "="*80)
            output.append("📊 APOLLO MATCHING ENGINE - STATISTICS REPORT")
            output.append("="*80)
            
            # dataset overview
            output.append("\n📈 Dataset Overview:")
            output.append(f"  Total Contacts:   {int(stats['total_contacts']):,}")
            output.append(f"  Total Companies:  {int(stats['total_companies']):,}")
            output.append("")
            
            # matching performance
            output.append("🎯 Matching Performance:")
            output.append(f"  Total Matches:    {int(stats['total_matches']):,}")
            output.append(f"  Auto-Accepted:    {int(stats['auto_accepted']):,}")
            output.append(f"  Verified:         {int(stats['verified']):,}")
            output.append(f"  Rejected:         {int(stats['rejected']):,}")
            output.append(f"  Pending:          {int(stats['pending']):,}")
            output.append(f"  Avg Confidence:   {float(stats['avg_conf'])*100:.1f}%")
            output.append("")
            
            # verification stats
            if stats['verification_count'] > 0:
                output.append("✅ Verification Quality:")
                output.append(f"  Verifications:    {int(stats['verification_count']):,}")
                output.append(f"  Accuracy:         {float(stats['accuracy'])*100:.1f}%")
                output.append("")
            
            # 3. strategy performance table
            strategy_query = f"""
                SELECT 
                    strategy,
                    weight,
                    f1_score,
                    precision,
                    recall,
                    true_positives,
                    false_positives,
                    false_negatives,
                    (true_positives + false_positives + false_negatives) as sample_size
                FROM {SIGNAL_WEIGHTS}
                ORDER BY f1_score DESC NULLS LAST, weight DESC
            """
            
            result = self.db.execute(strategy_query)
            
            output.append("🔬 Strategy Performance:")
            
            if result:
                # manually format table (since we don't have tabulate)
                output.append(f"{'Strategy':<25} {'Weight':<8} {'F1':<8} {'Precision':<10} {'Recall':<8} {'Samples':<8}")
                output.append("-" * 80)
                
                for row in result:
                    strategy = row['strategy']
                    weight = f"{row['weight']:.3f}" if row['weight'] else "N/A"
                    f1 = f"{row['f1_score']:.3f}" if row['f1_score'] else "N/A"
                    precision = f"{row['precision']:.3f}" if row['precision'] else "N/A"
                    recall = f"{row['recall']:.3f}" if row['recall'] else "N/A"
                    samples = str(row['sample_size']) if row['sample_size'] > 0 else "-"
                    
                    output.append(
                        f"{strategy:<25} {weight:<8} {f1:<8} {precision:<10} {recall:<8} {samples:<8}"
                    )
            else:
                output.append("  No strategy data available yet.")
            
            output.append("\n" + "="*80 + "\n")          
            return "\n".join(output)
            

        except Exception as e:
            logger.error(f"Error generating statistics: {e}")   
            return f"Error generating report: {e}"
    
    


    def get_low_performing_strategies(self, threshold: float = 0.5) -> list:
        """
        Returns list of strategies with F1 score below threshold.
        Useful for identifying signals that need improvement.
        """

        query = f"""
            SELECT strategy, f1_score, 
                   (true_positives + false_positives + false_negatives) as sample_size
            FROM {SIGNAL_WEIGHTS}
            WHERE f1_score < ?
              AND (true_positives + false_positives + false_negatives) >= 10
            ORDER BY f1_score ASC
        """
        
        result = self.db.execute(query, {"1": threshold})
        
        return [
            {
                "strategy": row['strategy'],
                "f1_score": row['f1_score'],
                "sample_size": row['sample_size']
            }
            for row in result
        ]