import logging
import xgboost as xgb

from typing import List, Dict, Set
from collections import defaultdict

from matching.database.client import DuckDBClient
from matching.contacts.database.models import (
    Contact, 
    Company, 
    dict_to_company, 
    dict_to_signal_weight,
    SIGNAL_WEIGHTS, 
    MATCHES
)

from matching.contacts.core.types import MatchCandidate, MatchStrategy
from matching.contacts.core.signals import (
    DomainExactSignal,
    DomainFuzzySignal,
    NameSimilaritySignal,
    PhoneSequentialSignal,
    PhoneAreaCodeSignal,
    GeoMicroSignal,
    UpdatePatternSignal,
    GraphCooccurrenceSignal,
    CommonNameSignal,
    TitleHierarchySignal,
    BatchTimingSignal
)




logger = logging.getLogger("contacts.matching.engine")




class CandidateBlocker:
    """
    Performance optimization: reduces search space from N companies to ~50 candidates.
    Essential for processing 100k+ contacts efficiently.
    
    Uses inverted indexes on domain and name prefix for O(1) candidate retrieval.
    """
    
    def __init__(self, companies: List[Company]):
        self.domain_index: Dict[str, List[Company]] = defaultdict(list)
        self.name_index: Dict[str, List[Company]] = defaultdict(list)
        self.all_companies = companies
        
        # build indexes
        for co in companies:

            # index by exact domain
            if co.domain_normalized:
                self.domain_index[co.domain_normalized].append(co)
            
            # index by first 3 chars of name (fuzzy blocking)
            if co.name_normalized and len(co.name_normalized) >= 3:
                prefix = co.name_normalized[:3]
                self.name_index[prefix].append(co)
    
    

    def get_candidates(self, contact: Contact) -> Set[Company]:
        """
        Returns subset of companies that could potentially match this contact.
        """
        candidates = set()
        
        # 1. domain-based blocking (exact)
        if contact.email_domain:
            domain_matches = self.domain_index.get(contact.email_domain, [])
            candidates.update(domain_matches)
            
            # also check domain without common prefixes (www, mail, etc)
            clean_domain = contact.email_domain.replace('www.', '').replace('mail.', '')
            if clean_domain != contact.email_domain:
                candidates.update(self.domain_index.get(clean_domain, []))
        

        # 2. name-based blocking (fuzzy)
        if contact.company_normalized and len(contact.company_normalized) >= 3:
            prefix = contact.company_normalized[:3]
            name_matches = self.name_index.get(prefix, [])
            candidates.update(name_matches)
        
        return candidates





class BayesianEngine:
    """
    Core matching engine using weighted bayesian signal aggregation.
    Supports hybrid ML scoring when XGBoost model is available.
    """
    
    def __init__(self):
        # register all signal extractors
        self.extractors = [
            DomainExactSignal(),
            DomainFuzzySignal(),
            NameSimilaritySignal(),
            PhoneSequentialSignal(),
            PhoneAreaCodeSignal(),
            GeoMicroSignal(),
            UpdatePatternSignal(),
            GraphCooccurrenceSignal(),
            CommonNameSignal(),
            TitleHierarchySignal(),
            BatchTimingSignal()
        ]
        
        self.weights: Dict[str, float] = {}
        self.company_cache: List[Company] = []
        self.blocker: CandidateBlocker = None
        
        # xgboost model (optional)
        self.xgb_model = None
        self.use_ml = False
        
        try:
            self.xgb_model = xgb.XGBClassifier()
            self.xgb_model.load_model("apollo_xgb.model")
            self.use_ml = True
            logger.info("✓ XGBoost model loaded - using ML scoring")
        
        except Exception as e:
            logger.info("⚠ XGBoost unavailable - using Bayesian fallback")
    
    

    def initialize(self, db: DuckDBClient):
        """
        Loads signal weights and builds candidate blocker index.
        Must be called before compute_batch_matches().
        """

        # load learned weights from database
        results = db.execute( f"SELECT * FROM {SIGNAL_WEIGHTS}" )

        weight_rows = results

        for row in weight_rows:
            weight_obj = dict_to_signal_weight(row)

            # FORCE FLOAT (in case dict_to_signal_weight didn't convert properly)
            self.weights[weight_obj.strategy] = float(weight_obj.weight)

        logger.info(f"✓ Loaded {len(self.weights)} signal weights")


        # debug
        for strategy, weight in self.weights.items():
            logger.info(f"  {strategy}: {weight} (type: {type(weight)})")
        

        # load all companies and build blocker
        results = db.execute("SELECT * FROM normalized_companies LIMIT 10000")
        company_rows = results

        self.company_cache = [dict_to_company(row) for row in company_rows]
        self.blocker = CandidateBlocker(self.company_cache)
        
        logger.info(f"✓ Indexed {len(self.company_cache)} companies for blocking")
    
    


    def _candidate_to_features(self, candidate: MatchCandidate) -> List[float]:
        """
        Converts match candidate to XGBoost feature vector.
        Features: [signal_conf_1, signal_conf_2, ..., signal_count, max_conf, diversity]
        """
        
        # create feature map for all possible signals
        signal_map = {s.value: 0.0 for s in MatchStrategy}
        
        for signal in candidate.signals:
            signal_map[signal.strategy.value] = signal.confidence * signal.weight
        
        
        # feature vector
        features = list(signal_map.values())
        features.append(len(candidate.signals))  # total signal count
        features.append(max([s.confidence for s in candidate.signals]) if candidate.signals else 0)  # max confidence
        features.append(candidate.get_signal_diversity())  # signal diversity
        
        return features
    
    



    def _score_candidate(self, candidate: MatchCandidate) -> float:
        """
        Hybrid scoring: uses XGBoost if available, falls back to Bayesian.
        """
        if self.use_ml and len(candidate.signals) > 0:
            try:
                features = self._candidate_to_features(candidate)
                # probability of positive class (match=True)
                prob = self.xgb_model.predict_proba([features])[0][1]
                return float(prob)
            
            except Exception as e:
                logger.warning(f"⚠ XGBoost scoring failed, using Bayesian: {e}")
                return candidate.calculate_bayesian_confidence()
        
        else:
            return candidate.calculate_bayesian_confidence()
    
    


    def _build_graph_context(self, db: DuckDBClient) -> Dict[str, int]:
        """
        Pre-builds graph context from historical matches.
        Returns dict mapping company_id -> colleague_count.
        """

        query = f"""
            SELECT company_id, COUNT(*) as colleague_count
            FROM {MATCHES}
            WHERE confidence_score > 0.75 
              AND status IN ('auto_accepted', 'verified')
            GROUP BY company_id
        """
        
        result = db.execute(query)

        graph_context = {}
        
        for row in result:
            # convert UUID to string for dict key
            graph_context[str(row['company_id'])] = row['colleague_count']
        
        return graph_context
    
    



    def compute_batch_matches(self, contacts: List[Contact], db: DuckDBClient) -> List[MatchCandidate]:
        """
        Computes best matches for a batch of contacts.
        """
        results = []
        
        # pre-build graph context
        graph_context = self._build_graph_context(db)
        
        for contact in contacts:
            best_match = None
            second_best = None
            
            # get candidate companies
            potential_companies = self.blocker.get_candidates(contact)
            
            if not potential_companies:
                continue
            
            for company in potential_companies:
                candidate = MatchCandidate(
                    contact_id=contact.id,
                    company_id=company.id
                )
                
                # extract all signals
                for extractor in self.extractors:
                    try:
                        signal = extractor.extract(contact, company, context=graph_context)
                        
                        if signal:
                            
                            # FORCE TYPE CONVERSION (critical fix)
                            weight = float(self.weights.get(signal.strategy.value, 1.0))
                            signal.weight = weight
                            
                            # Also ensure signal.confidence is float
                            signal.confidence = float(signal.confidence)
                            
                            candidate.signals.append(signal)
                    
                    except Exception as e:
                        logger.error(f"Signal extraction failed: {e}")
                        logger.error(f"  Extractor: {extractor.__class__.__name__}")
                        logger.error(f"  Signal confidence type: {type(signal.confidence) if signal else 'N/A'}")
                        logger.error(f"  Weight type: {type(weight) if 'weight' in locals() else 'N/A'}")
                        raise
                
                # skip if no signals
                if not candidate.signals:
                    continue
                

                # score candidate
                try:
                    confidence = self._score_candidate(candidate)
                    candidate.final_confidence = float(confidence)  # Force float
                except Exception as e:
                    logger.error(f"Scoring failed: {e}")
                    logger.error(f"  Candidate signals: {[(s.strategy.value, type(s.confidence), type(s.weight)) for s in candidate.signals]}")
                    raise
                

                # quality check
                signal_diversity = candidate.get_signal_diversity()
                if signal_diversity < 2 and candidate.final_confidence < 0.95:
                    continue
                

                # track top 2
                if candidate.final_confidence > 0.4:
                    if best_match is None or candidate.final_confidence > best_match.final_confidence:
                        second_best = best_match
                        best_match = candidate
                    elif second_best is None or candidate.final_confidence > second_best.final_confidence:
                        second_best = candidate
            

            # ambiguity penalty
            if best_match and second_best:
                confidence_gap = best_match.final_confidence - second_best.final_confidence
                
                if confidence_gap < 0.10:
                    best_match.final_confidence *= 0.80
            
            
            if best_match:
                results.append(best_match)
                
                # update graph context
                if best_match.final_confidence > 0.90:
                    company_key = str(best_match.company_id)
                    graph_context[company_key] = graph_context.get(company_key, 0) + 1
        

        return results