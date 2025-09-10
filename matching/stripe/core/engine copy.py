"""
Intelligent Hierarchical Matching Engine with Multi-Target Blocking.

Matches input entities (transactions|customers) to target entities (companies|contacts|deals)
    using hierarchical attribute priority with smart early stopping.

PERFORMANCE OPTIMIZATIONS:
1. Multi-target candidate blocking (reduces 10k+ to ~50 candidates)
2. Already-matched detection (skips entities with existing matches)
3. Idempotency checks (prevents duplicate matches)
"""

import logging
import xgboost as xgb

from uuid import UUID
from collections import defaultdict
from typing import List, Dict, Optional, Tuple, Set

from matching.database.client import DuckDBClient
from matching.stripe.database.models import (
    InputEntity,
    Company,
    Contact,
    Deal,

    dict_to_company,
    dict_to_contact,
    dict_to_deal,

    STRIPE_SIGNAL_WEIGHTS,
    TRANSACTION_MATCHES, 
    VERIFIED_TRANSACTION_MATCHES,
    CUSTOMER_MATCHES, 
    VERIFIED_CUSTOMER_MATCHES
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


logger = logging.getLogger(__name__)




class MultiTargetCandidateBlocker:
    """
    Performance optimization: reduces search space from 10k+ targets to ~50 candidates.
    
    Uses inverted indexes on:
    - Email domain (for companies)
    - Email exact (for contacts)
    - Name prefix (for all targets)
    - Phone area code (for companies + contacts)
    
    Essential for processing thousands of entities efficiently.
    """
    
    def __init__(
        self, 
        companies: List[Company], 
        contacts: List[Contact], 
        deals: List[Deal]
    ):
        # build indexes for each target type
        self._build_company_indexes(companies)
        self._build_contact_indexes(contacts)
        self._build_deal_indexes(deals)
        
        self.total_companies = len(companies)
        self.total_contacts = len(contacts)
        self.total_deals = len(deals)
    
    
    def _build_company_indexes(self, companies: List[Company]):
        """
        builds inverted indexes for companies
        """
        self.company_domain_index: Dict[str, List[Company]] = defaultdict(list)
        self.company_name_index: Dict[str, List[Company]] = defaultdict(list)
        self.company_phone_area_index: Dict[str, List[Company]] = defaultdict(list)
        
        for company in companies:
            # index by domain
            if company.domain_normalized:
                # extract root domain
                root = self._extract_root_domain(company.domain_normalized)
                self.company_domain_index[root].append(company)
            
            # index by name prefix (first 3 chars)
            if company.name_normalized and len(company.name_normalized) >= 3:
                prefix = company.name_normalized[:3]
                self.company_name_index[prefix].append(company)
            
            # index by phone area code
            if company.phone_normalized and len(company.phone_normalized) >= 10:
                area_code = company.phone_normalized[:3]
                self.company_phone_area_index[area_code].append(company)
    
    
    def _build_contact_indexes(self, contacts: List[Contact]):
        """
        builds inverted indexes for contacts
        """
        self.contact_email_index: Dict[str, List[Contact]] = defaultdict(list)
        self.contact_name_index: Dict[str, List[Contact]] = defaultdict(list)
        self.contact_phone_area_index: Dict[str, List[Contact]] = defaultdict(list)
        
        for contact in contacts:
            # index by email exact
            if contact.email_normalized:
                self.contact_email_index[contact.email_normalized].append(contact)
            
            # index by name prefix
            if contact.name_normalized and len(contact.name_normalized) >= 3:
                prefix = contact.name_normalized[:3]
                self.contact_name_index[prefix].append(contact)
            
            # index by phone area code
            if contact.phone_normalized and len(contact.phone_normalized) >= 10:
                area_code = contact.phone_normalized[:3]
                self.contact_phone_area_index[area_code].append(contact)
    
    
    def _build_deal_indexes(self, deals: List[Deal]):
        """
        builds inverted indexes for deals
        """
        self.deal_name_index: Dict[str, List[Deal]] = defaultdict(list)
        
        for deal in deals:
            # index by name prefix
            if deal.name_normalized and len(deal.name_normalized) >= 3:
                prefix = deal.name_normalized[:3]
                self.deal_name_index[prefix].append(deal)
    

    
    @staticmethod

    def _extract_root_domain(domain: str) -> str:
        """extracts root domain from email domain"""
        if not domain:
            return ""
        parts = domain.split('.')
        if len(parts) >= 2:
            return '.'.join(parts[-2:])
        return domain
    
    
    def get_company_candidates(self, input_entity: InputEntity) -> Set[Company]:
        """
        Returns subset of companies that could potentially match this input.
        
        Uses multiple indexes to cast wide net while still reducing search space.
        """
        candidates = set()
        
        # 1. domain-based blocking (strongest signal for companies)
        if input_entity.email_domain:
            root_domain = self._extract_root_domain(input_entity.email_domain)
            domain_matches = self.company_domain_index.get(root_domain, [])
            candidates.update(domain_matches)
            
            logger.debug(f"Domain index found {len(domain_matches)} company candidates")
        
        # 2. name-based blocking
        if input_entity.name_normalized and len(input_entity.name_normalized) >= 3:
            prefix = input_entity.name_normalized[:3]
            name_matches = self.company_name_index.get(prefix, [])
            candidates.update(name_matches)
            
            logger.debug(f"Name index found {len(name_matches)} company candidates")
        
        # 3. phone area code blocking
        if input_entity.phone_normalized and len(input_entity.phone_normalized) >= 10:
            area_code = input_entity.phone_normalized[:3]
            phone_matches = self.company_phone_area_index.get(area_code, [])
            candidates.update(phone_matches)
            
            logger.debug(f"Phone index found {len(phone_matches)} company candidates")
        
        logger.info(
            f"Company blocking: {self.total_companies} total → {len(candidates)} candidates "
            f"({len(candidates)/max(self.total_companies,1)*100:.1f}% reduction)"
        )
        
        return candidates
    
    
    def get_contact_candidates(self, input_entity: InputEntity) -> Set[Contact]:
        """
        Returns subset of contacts that could potentially match this input.
        """
        candidates = set()
        
        # 1. email exact blocking (strongest signal for contacts)
        if input_entity.email:
            email_normalized = input_entity.email.lower().strip()
            email_matches = self.contact_email_index.get(email_normalized, [])
            candidates.update(email_matches)
            
            logger.debug(f"Email index found {len(email_matches)} contact candidates")
        
        # 2. name-based blocking
        if input_entity.name_normalized and len(input_entity.name_normalized) >= 3:
            prefix = input_entity.name_normalized[:3]
            name_matches = self.contact_name_index.get(prefix, [])
            candidates.update(name_matches)
            
            logger.debug(f"Name index found {len(name_matches)} contact candidates")
        
        # 3. phone area code blocking
        if input_entity.phone_normalized and len(input_entity.phone_normalized) >= 10:
            area_code = input_entity.phone_normalized[:3]
            phone_matches = self.contact_phone_area_index.get(area_code, [])
            candidates.update(phone_matches)
            
            logger.debug(f"Phone index found {len(phone_matches)} contact candidates")
        
        logger.info(
            f"Contact blocking: {self.total_contacts} total → {len(candidates)} candidates "
            f"({len(candidates)/max(self.total_contacts,1)*100:.1f}% reduction)"
        )
        
        return candidates
    
    
    def get_deal_candidates(self, input_entity: InputEntity) -> Set[Deal]:
        """
        Returns subset of deals that could potentially match this input.
        
        Deals only have name, so blocking is primarily name-based.
        """
        candidates = set()
        
        # name-based blocking
        if input_entity.name_normalized and len(input_entity.name_normalized) >= 3:
            prefix = input_entity.name_normalized[:3]
            name_matches = self.deal_name_index.get(prefix, [])
            candidates.update(name_matches)
            
            logger.debug(f"Name index found {len(name_matches)} deal candidates")
        
        logger.info(
            f"Deal blocking: {self.total_deals} total → {len(candidates)} candidates "
            f"({len(candidates)/max(self.total_deals,1)*100:.1f}% reduction)"
        )
        
        return candidates




class IntelligentHierarchicalMatcher:
    """
    Hierarchical matching engine with intelligence and performance optimizations.
    
    INTELLIGENCE FEATURES:
    1. Attribute hierarchy (name → email → domain → phone → location)
    2. Smart early stopping (high-confidence matches stop search)
    3. Multi-target search (searches companies, contacts, deals)
    4. Relationship tracking (deal→company, contact→company)
    5. Privacy-compliant (no PII in ML training)
    
    PERFORMANCE FEATURES:
    1. Multi-target candidate blocking (10k+ → ~50 candidates)
    2. Already-matched detection (skips processed entities)
    3. Idempotency checks (prevents duplicate matches)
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
        
        # candidate blocker (initialized during initialize())
        self.blocker: Optional[MultiTargetCandidateBlocker] = None
        
        # xgboost model (optional)
        self.xgb_model = None
        self.use_ml = False
        
        try:
            self.xgb_model = xgb.XGBClassifier()
            self.xgb_model.load_model("entity_matching_xgb.model")
            self.use_ml = True
            logger.info("✓ XGBoost model loaded - using ML scoring for companies/contacts")
        
        except Exception as e:
            logger.info("⚠ XGBoost unavailable - using rule-based scoring")
    

    
    def initialize(self, db: DuckDBClient):
        """
        Loads signal weights and target entities.
        Builds candidate blocker for performance.
        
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
        

        # build candidate blocker (CRITICAL OPTIMIZATION)
        self.blocker = MultiTargetCandidateBlocker(
            self.companies,
            self.contacts,
            self.deals
        )
        
        logger.info("✓ Multi-target candidate blocker initialized")
    

    # this one has self coz its inside MATCHER 
    def _get_table_names(self, entity_type) -> tuple:
        """
        Returns appropriate table names based on entity type.
        
        Returns:
            (matches_table, verified_matches_table)
        """
        # convert string to enum if needed
        if isinstance(entity_type, str):
            try:
                entity_type = EntityType(entity_type)  # "transactions" → EntityType.TRANSACTIONS
            
            except ValueError:
                raise Exception("Invalid type") 
        else:
            entity_type = entity_type


        if entity_type == EntityType.TRANSACTIONS:
            return (TRANSACTION_MATCHES, VERIFIED_TRANSACTION_MATCHES)
        
        elif entity_type == EntityType.CUSTOMERS:
            return (CUSTOMER_MATCHES, VERIFIED_CUSTOMER_MATCHES)
        
        else:
            return (None, None)
        

    def _get_already_matched_entities(
        self, 
        db: DuckDBClient, 
        entity_type: str | EntityType
    ) -> Set[UUID]:
        """
        Gets set of entity IDs that already have matches.
        
        CRITICAL OPTIMIZATION: Prevents re-matching already processed entities.
        
        Args:
            db: Database client
            entity_type: "transactions" or "customers"
        
        Returns:
            Set of UUIDs that already have matches
        """

        if isinstance(entity_type, str):
            id_column = f"{entity_type[:-1]}_id"  # transactions → transaction_id

        else:     
            id_column = f"{entity_type.value[:-1]}_id"  # transactions → transaction_id


        table_name, verified_table_name = self._get_table_names(entity_type)

        query = f"SELECT DISTINCT {id_column} FROM {table_name}"
        
        result = db.execute(query)
        already_matched = {row[id_column] for row in result}
        
        logger.info(f"✓ Found {len(already_matched)} already-matched {entity_type}")
        
        return already_matched
    
    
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
        Matches a single input entity to best target using hierarchical search WITH BLOCKING.
        
        Process:
        1. Get candidate targets using blocker (10k+ → ~50)
        2. Search by name (all targets)
        3. If high confidence → stop and return
        4. Search by email (contacts only)
        5. If high confidence → stop and return
        6. Search by domain (companies only)
        7. If high confidence → stop and return
        8. Search by phone (companies + contacts)
        9. If high confidence → stop and return
        10. Search by location (companies only)
        11. Return best match found
        
        Returns:
            Best MatchCandidate or None
        """

        best_match = None
        relationship_context = self._build_relationship_context(db)
        
        # iterate through attribute hierarchy
        for attribute in self.ATTRIBUTE_HIERARCHY:
            logger.debug(f"Searching by {attribute} for entity {input_entity.id}")
            
            # search across BLOCKED candidates for this attribute
            candidates = self._search_by_attribute_with_blocking(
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
                    f"✓ Early stop: {attribute} match with {top_candidate.final_confidence:.2%} confidence "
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
    

    
    def _search_by_attribute_with_blocking(
        self,
        input_entity: InputEntity,
        attribute: str,
        relationship_context: Dict
    ) -> List[MatchCandidate]:
        """
        Searches BLOCKED candidates for matches on specific attribute.
        
        CRITICAL: Uses blocker to reduce search space before signal extraction.
        
        Args:
            input_entity: The input to match
            attribute: Which attribute to match on
            relationship_context: Dict with company_domains and contact_emails
        
        Returns:
            List of MatchCandidates
        """
        candidates = []
        
        # get extractors for this attribute
        extractors = self.extractors.get(attribute, [])
        if not extractors:
            return candidates
        
        logger.info('checkpoint main')

        # get BLOCKED candidates for each applicable target type
        blocked_targets = self._get_blocked_targets(input_entity, attribute)

        # search blocked candidates only
        for target_type, targets in blocked_targets:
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
    
    
    def _get_blocked_targets(
        self, 
        input_entity: InputEntity, 
        attribute: str
    ) -> List[Tuple[TargetType, List]]:
        """
        Returns BLOCKED target candidates for given attribute.
        
        Uses blocker to reduce search space dramatically.
        
        Example:
        - "domain" → [(TargetType.COMPANY, <50 blocked companies>)]
        - "email" → [(TargetType.CONTACT, <20 blocked contacts>)]
        - "name" → all three target types, each blocked
        """
        if attribute == "name":
            # name applies to all targets - get blocked candidates for each
            return [
                (TargetType.COMPANY, list(self.blocker.get_company_candidates(input_entity))),
                (TargetType.CONTACT, list(self.blocker.get_contact_candidates(input_entity))),
                (TargetType.DEAL, list(self.blocker.get_deal_candidates(input_entity)))
            ]
        
        elif attribute == "email":
            return [(TargetType.CONTACT, list(self.blocker.get_contact_candidates(input_entity)))]
       
        elif attribute == "domain":
            return [(TargetType.COMPANY, list(self.blocker.get_company_candidates(input_entity)))]
       
        elif attribute == "phone":
            return [
                (TargetType.COMPANY, list(self.blocker.get_company_candidates(input_entity))),
                (TargetType.CONTACT, list(self.blocker.get_contact_candidates(input_entity)))
            ]
        
        elif attribute == "location":
            return [(TargetType.COMPANY, list(self.blocker.get_company_candidates(input_entity)))]
       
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
        Converts candidate to XGBoost feature vector (11 features).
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
        Matches a batch of input entities to targets WITH INTELLIGENT FILTERING.
        
        OPTIMIZATION: Filters out already-matched entities before processing.
        
        Args:
            input_entities: List of entities to match
            entity_type: "transactions" or "customers"
            db: Database client
        
        Returns:
            List of MatchCandidates (one per input entity that matched)
        """

        # get already-matched entities (CRITICAL OPTIMIZATION)
        already_matched = self._get_already_matched_entities(db, entity_type)

        # filter out already-matched entities
        entities_to_match = [
            entity for entity in input_entities 
            if entity.id not in already_matched
        ]
        
        logger.info(
            f"Filtering: {len(input_entities)} total → {len(entities_to_match)} need matching "
            f"({len(already_matched)} already matched)"
        )
        
        results = []
        
        for input_entity in entities_to_match:
            try:
                best_match = self.match_single_entity(input_entity, db)
                if best_match:
                    results.append(best_match)
            except Exception as e:
                logger.error(f"Error matching entity {input_entity.id}: {e}")
                continue
        
        logger.info(f"✓ Matched {len(results)} out of {len(entities_to_match)} entities")
        
        return results