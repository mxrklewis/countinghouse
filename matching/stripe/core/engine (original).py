"""
Intelligent Hierarchical Matching Engine.

Matches input entities (transactions|customers) to target entities (companies|contacts|deals)
    using hierarchical attribute priority with smart early stopping.
"""

import logging

from typing import List, Dict, Optional, Tuple

from matching.database.client import DuckDBClient
from matching.stripe.database.models import (
    InputEntity,
    Company,
    Contact,
    Deal,
    dict_to_company,
    dict_to_contact,
    dict_to_deal,
    STRIPE_SIGNAL_WEIGHTS
)

from matching.stripe.core.types import (
    MatchCandidate,
    MatchStrategy,
    TargetType,
    EntityType
)

from matching.stripe.core.signals import (
    NameExactSignal,
    NameSimilaritySignal,
    EmailExactSignal,
    EmailDomainSignal,
    PhoneExactSignal,
    PhoneAreaCodeSignal,
    LocationSimilaritySignal,
    TemporalProximitySignal,
    RelationshipBoostSignal
)


logger = logging.getLogger('stripe.matching.hierarchy-engine')




class IntelligentHierarchicalMatcher:
    """
    Hierarchical matching engine with intelligence features:
    
    1. Attribute hierarchy (name → email → domain → phone → location)
    2. Smart early stopping (high-confidence matches stop search)
    3. Multi-target search (searches companies, contacts, deals)
    4. Relationship tracking (deal→company, contact→company)
    5. Privacy-compliant (no PII in ML training)
    """
    
    # attribute priority order (highest to lowest)
    ATTRIBUTE_HIERARCHY = ["name", "email", "domain", "phone", "location"]
    
    # target type priority (for tie-breaking)
    TARGET_PRIORITY = {
        TargetType.COMPANY: 3,
        TargetType.CONTACT: 2,
        TargetType.DEAL: 1
    }
    
    # trust signals that can trigger early stopping
    TRUST_SIGNALS = {MatchStrategy.EMAIL_EXACT, MatchStrategy.EMAIL_DOMAIN}
    
    # auto-match threshold
    AUTO_MATCH_THRESHOLD = 0.9
    
    
    def __init__(self):
        # register all signal extractors
        self.extractors = {
            "name": [NameExactSignal(), NameSimilaritySignal()],
            "email": [EmailExactSignal()],
            "domain": [EmailDomainSignal()],
            "phone": [PhoneExactSignal(), PhoneAreaCodeSignal()],
            "location": [LocationSimilaritySignal()],
            "temporal": [TemporalProximitySignal()],
            "relationship": [RelationshipBoostSignal()]
        }
        
        self.weights: Dict[str, float] = {}
        
        # cache target entities
        self.companies: List[Company] = []
        self.contacts: List[Contact] = []
        self.deals: List[Deal] = []
        
        # xgboost model (optional)
        self.xgb_model = None
        self.use_ml = False
        
        try:
            import xgboost as xgb
            self.xgb_model = xgb.XGBClassifier()
            self.xgb_model.load_model("entity_matching_xgb.model")
            self.use_ml = True
            logger.info("✓ XGBoost model loaded - using ML scoring for companies/contacts")
        except Exception as e:
            logger.info("⚠ XGBoost unavailable - using rule-based scoring")
    
    
    def initialize(self, db: DuckDBClient):
        """
        Loads signal weights and target entities.
        Must be called before matching.
        """
        # load learned weights
        weight_rows = db.execute(f"SELECT * FROM {STRIPE_SIGNAL_WEIGHTS}")
        for row in weight_rows:
            self.weights[row['strategy']] = row['weight']
        
        logger.info(f"✓ Loaded {len(self.weights)} signal weights")
        
        # load all target entities
        company_rows = db.execute("SELECT * FROM finalized_companies LIMIT 10000")
        self.companies = [dict_to_company(row) for row in company_rows]
        
        contact_rows = db.execute("SELECT * FROM finalized_contacts LIMIT 10000")
        self.contacts = [dict_to_contact(row) for row in contact_rows]
        
        deal_rows = db.execute("SELECT * FROM finalized_deals LIMIT 10000")
        self.deals = [dict_to_deal(row) for row in deal_rows]
        
        logger.info(
            f"✓ Loaded {len(self.companies)} companies, "
            f"{len(self.contacts)} contacts, {len(self.deals)} deals"
        )
    
    
    def _build_relationship_context(self, db: DuckDBClient) -> Dict:
        """
        Builds relationship context for boosting.
        
        Returns dict with:
        - company_domains: {company_id: domain}
        - contact_emails: {contact_id: email}
        """
        context = {
            'company_domains': {},
            'contact_emails': {}
        }
        
        # map company_id → domain
        for company in self.companies:
            if company.domain_normalized:
                context['company_domains'][str(company.id)] = company.domain_normalized
        
        # map contact_id → email
        for contact in self.contacts:
            if contact.email_normalized:
                context['contact_emails'][str(contact.id)] = contact.email_normalized
        
        return context
    
    
    def match_single_entity(
        self, 
        input_entity: InputEntity,
        db: DuckDBClient
    ) -> Optional[MatchCandidate]:
        """
        Matches a single input entity to best target using hierarchical search.
        
        Process:
        1. Search by name (all targets)
        2. If high confidence → stop and return
        3. Search by email (contacts only)
        4. If high confidence → stop and return
        5. Search by domain (companies only)
        6. If high confidence → stop and return
        7. Search by phone (companies + contacts)
        8. If high confidence → stop and return
        9. Search by location (companies only)
        10. Return best match found
        
        Returns:
            Best MatchCandidate or None
        """
        best_match = None
        relationship_context = self._build_relationship_context(db)
        
        # iterate through attribute hierarchy
        for attribute in self.ATTRIBUTE_HIERARCHY:
            logger.debug(f"Searching by {attribute} for entity {input_entity.id}")
            
            # search across all targets for this attribute
            candidates = self._search_by_attribute(
                input_entity,
                attribute,
                relationship_context
            )
            
            if not candidates:
                continue
            
            # get best candidate for this attribute
            top_candidate = max(candidates, key=lambda x: x.final_confidence)
            
            # check for early stopping (trust signals + high confidence)
            if self._should_stop_early(top_candidate):
                logger.info(
                    f"Early stop: {attribute} match with {top_candidate.final_confidence:.2%} confidence "
                    f"(target: {top_candidate.target_type.value})"
                )
                return top_candidate
            
            # update best match if this is better
            if best_match is None or top_candidate.final_confidence > best_match.final_confidence:
                best_match = top_candidate
        
        # no auto-match found, return best match for human review
        if best_match:
            logger.info(
                f"Best match: {best_match.target_type.value} with {best_match.final_confidence:.2%} confidence "
                f"(requires human review)"
            )
        
        return best_match
    
    
    def _search_by_attribute(
        self,
        input_entity: InputEntity,
        attribute: str,
        relationship_context: Dict
    ) -> List[MatchCandidate]:
        """
        Searches all applicable targets for matches on specific attribute.
        
        Args:
            input_entity: The input to match
            attribute: Which attribute to match on (name, email, domain, phone, location)
            relationship_context: Dict with company_domains and contact_emails
        
        Returns:
            List of MatchCandidates
        """
        candidates = []
        
        # get extractors for this attribute
        extractors = self.extractors.get(attribute, [])
        if not extractors:
            return candidates
        
        # determine which targets to search based on attribute
        targets_to_search = self._get_applicable_targets(attribute)
        
        # search each target type
        for target_type, targets in targets_to_search:
            for target in targets:
                # extract signals for this input-target pair
                signals = []
                
                for extractor in extractors:
                    signal = extractor.extract(input_entity, target, relationship_context)
                    if signal:
                        # apply learned weight
                        weight = self.weights.get(signal.strategy.value, 1.0)
                        signal.weight = weight
                        signals.append(signal)
                
                # also try relationship boost
                relationship_extractor = RelationshipBoostSignal()
                boost_signal = relationship_extractor.extract(input_entity, target, relationship_context)
                if boost_signal:
                    weight = self.weights.get(boost_signal.strategy.value, 1.0)
                    boost_signal.weight = weight
                    signals.append(boost_signal)
                
                # create candidate if any signals fired
                if signals:
                    candidate = MatchCandidate(
                        entity_id=input_entity.id,
                        target_id=target.id,
                        target_type=target_type,
                        signals=signals
                    )
                    
                    # score candidate
                    self._score_candidate(candidate)
                    candidates.append(candidate)
        
        return candidates
    
    
    def _get_applicable_targets(self, attribute: str) -> List[Tuple[TargetType, List]]:
        """
        Returns which target types are applicable for given attribute.
        
        Example:
        - "domain" → [(TargetType.COMPANY, self.companies)]
        - "email" → [(TargetType.CONTACT, self.contacts)]
        - "name" → all three target types
        """
        if attribute == "name":
            return [
                (TargetType.COMPANY, self.companies),
                (TargetType.CONTACT, self.contacts),
                (TargetType.DEAL, self.deals)
            ]
        elif attribute == "email":
            return [(TargetType.CONTACT, self.contacts)]
        elif attribute == "domain":
            return [(TargetType.COMPANY, self.companies)]
        elif attribute == "phone":
            return [
                (TargetType.COMPANY, self.companies),
                (TargetType.CONTACT, self.contacts)
            ]
        elif attribute == "location":
            return [(TargetType.COMPANY, self.companies)]
        else:
            return []
    
    
    def _should_stop_early(self, candidate: MatchCandidate) -> bool:
        """
        Determines if search should stop early based on candidate quality.
        
        Early stopping criteria:
        1. Confidence >= 0.9
        2. Has trust signal (email_exact or email_domain)
        """
        if candidate.final_confidence < self.AUTO_MATCH_THRESHOLD:
            return False
        
        # check for trust signals
        return candidate.has_trust_signal()
    
    
    def _score_candidate(self, candidate: MatchCandidate):
        """
        Scores a match candidate using hybrid approach.
        
        - Deals: Simple weighted average (name-only matching)
        - Companies/Contacts: XGBoost if available, else weighted average
        """
        if candidate.target_type == TargetType.DEAL:
            # simple rule-based for deals (they only have name)
            candidate.calculate_weighted_confidence()
        else:
            # full ML for companies and contacts
            if self.use_ml:
                features = self._candidate_to_features(candidate)
                try:
                    prob = self.xgb_model.predict_proba([features])[0][1]
                    candidate.final_confidence = float(prob)
                except:
                    # fallback to weighted average
                    candidate.calculate_weighted_confidence()
            else:
                candidate.calculate_weighted_confidence()
    
    
    def _candidate_to_features(self, candidate: MatchCandidate) -> List[float]:
        """
        Converts candidate to XGBoost feature vector (9 features).
        """
        # create feature map for all strategies
        strategy_map = {s.value: 0.0 for s in MatchStrategy}
        
        for signal in candidate.signals:
            strategy_map[signal.strategy.value] = signal.confidence * signal.weight
        
        # feature vector: [9 signal confidences + 2 meta features]
        features = [
            strategy_map[MatchStrategy.NAME_EXACT.value],
            strategy_map[MatchStrategy.NAME_SIMILARITY.value],
            strategy_map[MatchStrategy.EMAIL_EXACT.value],
            strategy_map[MatchStrategy.EMAIL_DOMAIN.value],
            strategy_map[MatchStrategy.PHONE_EXACT.value],
            strategy_map[MatchStrategy.PHONE_AREA_CODE.value],
            strategy_map[MatchStrategy.LOCATION_SIMILARITY.value],
            strategy_map[MatchStrategy.TEMPORAL_PROXIMITY.value],
            strategy_map[MatchStrategy.RELATIONSHIP_BOOST.value],
            len(candidate.signals),  # signal count
            max([s.confidence for s in candidate.signals]) if candidate.signals else 0  # max confidence
        ]
        
        return features
    
    
    def match_batch(
        self,
        input_entities: List[InputEntity],
        entity_type: str | EntityType,
        db: DuckDBClient
    ) -> List[MatchCandidate]:
        """
        Matches a batch of input entities to targets.
        
        Returns:
            List of MatchCandidates (one per input entity that matched)
        """
        results = []
        
        for input_entity in input_entities:
            try:
                best_match = self.match_single_entity(input_entity, db)
                if best_match:
                    results.append(best_match)
            except Exception as e:
                logger.error(f"Error matching entity {input_entity.id}: {e}")
                continue
        
        logger.info(f"Matched {len(results)} out of {len(input_entities)} entities")
        
        return results