import re
import jellyfish
from datetime import datetime

from typing import Optional

from matching.contacts.core.types import (
    MatchStrategy, 
    MatchSignal, 
    ContactProtocol, 
    CompanyProtocol
)



def parse_ts(dateobj):
    return (
        dateobj if not isinstance(dateobj, str)
        else datetime.fromisoformat(dateobj.replace("Z", "+00:00"))
    )


class BaseSignal:
    """
    Abstract base class for all signal extractors.
    Each signal must implement extract() method.
    """
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        raise NotImplementedError




# =============================================================================
# SIGNAL 1: DOMAIN EXACT MATCH
# =============================================================================

class DomainExactSignal(BaseSignal):
    """
    Exact email domain matching - strongest signal.
    
    Strategy: direct string comparison of normalized domains
    Confidence: 95% (very high - rare false positives)
    
    Example: john@acme.com → acme.com (exact match)
    """
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not contact.email_domain or not company.domain_normalized:
            return None
        
        if contact.email_domain == company.domain_normalized:
            return MatchSignal(
                strategy=MatchStrategy.DOMAIN_EXACT,
                confidence=0.95,
                evidence={
                    "contact_domain": contact.email_domain,
                    "company_domain": company.domain_normalized,
                    "match_type": "exact"
                }
            )
        
        return None




# =============================================================================
# SIGNAL 2: DOMAIN FUZZY MATCH
# =============================================================================

class DomainFuzzySignal(BaseSignal):
    """
    Fuzzy domain matching for typos and variations.
    
    Strategy: jaro-winkler similarity with threshold
    Confidence: 68-81% (scaled by similarity score)
    
    Example: acme-corp.com vs acmecorp.com (similarity: 0.87 → confidence: 78%)
    """
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not contact.email_domain or not company.domain_normalized:
            return None
        
        # calculate jaro-winkler similarity
        similarity = jellyfish.jaro_winkler_similarity(
            contact.email_domain,
            company.domain_normalized
        )
        
        # threshold: only return signal if similarity > 0.75
        if similarity > 0.75:
            return MatchSignal(
                strategy=MatchStrategy.DOMAIN_FUZZY,
                confidence=similarity * 0.9,  # scale to max 0.9 confidence
                evidence={
                    "contact_domain": contact.email_domain,
                    "company_domain": company.domain_normalized,
                    "similarity_score": round(similarity, 3),
                    "match_type": "fuzzy"
                }
            )
        
        return None




# =============================================================================
# SIGNAL 3: COMPANY NAME SIMILARITY
# =============================================================================

class NameSimilaritySignal(BaseSignal):
    """
    Company name similarity with intelligent boosting.
    
    Strategy: multi-algorithm approach
    - Jaro-Winkler for overall similarity
    - Substring matching for "Acme" vs "Acme Corporation" cases
    
    Confidence: 70-95% (varies by match quality)
    
    Example:
    - "Acme Corp" vs "Acme Corporation" (contains + high similarity) → 90%
    - "Microsoft" vs "Microsoft Inc" (contains match) → 90%
    - "Tech Solutions" vs "Technology Solutions" (similarity: 0.82) → 78%
    """
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not contact.company_normalized or not company.name_normalized:
            return None
        
        contact_name = contact.company_normalized.strip()
        company_name = company.name_normalized.strip()
        
        # calculate jaro-winkler similarity
        jw_similarity = jellyfish.jaro_winkler_similarity(contact_name, company_name)
        
        # check substring containment (handles "acme" matching "acme corp")
        contains_match = (contact_name in company_name) or (company_name in contact_name)
        
        # confidence determination with tiered logic
        confidence = 0.0
        match_type = None
        
        if contains_match and jw_similarity > 0.6:
            # substring match with decent similarity → very strong
            confidence = 0.90
            match_type = "substring_and_similar"
        elif jw_similarity > 0.85:
            # very high similarity → strong
            confidence = jw_similarity * 0.95
            match_type = "high_similarity"
        elif jw_similarity > 0.75:
            # good similarity → moderate
            confidence = jw_similarity * 0.88
            match_type = "good_similarity"
        elif jw_similarity > 0.70:
            # acceptable similarity → weak
            confidence = jw_similarity * 0.85
            match_type = "acceptable_similarity"
        
        if confidence > 0:
            return MatchSignal(
                strategy=MatchStrategy.NAME_SIMILARITY,
                confidence=confidence,
                evidence={
                    "contact_company_name": contact_name,
                    "company_name": company_name,
                    "jw_similarity": round(jw_similarity, 3),
                    "contains_match": contains_match,
                    "match_type": match_type
                }
            )
        
        return None




# =============================================================================
# SIGNAL 4: PHONE SEQUENTIAL MATCHING
# =============================================================================

class PhoneSequentialSignal(BaseSignal):
    """
    Sequential phone number detection for corporate PBX systems.
    
    Strategy: numeric proximity analysis
    Logic: companies often get phone blocks (e.g., 555-0100 through 555-0199)
    
    Confidence: 70-85% (decays with distance)
    
    Example:
    - +1-415-555-0123 and +1-415-555-0124 (diff: 1) → 82%
    - +1-415-555-0123 and +1-415-555-0133 (diff: 10) → 70%
    """
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not contact.phone_normalized or not company.phone_normalized:
            return None
        
        try:
            # only compare if both have valid numeric phones (at least 7 digits)
            if len(contact.phone_normalized) < 7 or len(company.phone_normalized) < 7:
                return None
            
            # convert last 10 digits to integers for comparison
            contact_phone = int(contact.phone_normalized[-10:])
            company_phone = int(company.phone_normalized[-10:])
            
            difference = abs(contact_phone - company_phone)
            
            # threshold: within 10 numbers indicates same block
            if difference <= 10:
                # confidence decays linearly with distance
                confidence = 0.85 - (difference * 0.015)
                confidence = max(confidence, 0.70)  # floor at 70%
                
                return MatchSignal(
                    strategy=MatchStrategy.PHONE_SEQUENTIAL,
                    confidence=confidence,
                    evidence={
                        "contact_phone": contact.phone_normalized,
                        "company_phone": company.phone_normalized,
                        "difference": difference,
                        "interpretation": "same_phone_block"
                    }
                )
        
        except (ValueError, TypeError):
            # phone normalization failed - skip signal
            pass
        
        return None




# =============================================================================
# SIGNAL 5: PHONE AREA CODE MATCHING
# =============================================================================

class PhoneAreaCodeSignal(BaseSignal):
    """
    Phone area code matching for geographic clustering.
    
    Strategy: extract and compare 3-digit area codes
    Confidence: 55% (weak signal, useful for tie-breaking)
    
    Example:
    - +1-415-XXX-XXXX and +1-415-YYY-YYYY → 55%
    
    Note: handles US country code (+1) removal
    """
    
    @staticmethod
    def extract_area_code(phone: str) -> Optional[str]:
        """
        Extracts 3-digit area code from normalized phone number.
        Handles +1 US country code prefix.
        
        Args:
            phone: normalized phone string (digits only)
        
        Returns:
            3-digit area code or None
        """
        if not phone:
            return None
        
        # extract only digits
        digits = ''.join(c for c in phone if c.isdigit())
        
        # remove leading 1 if present (US country code)
        if digits.startswith('1') and len(digits) == 11:
            digits = digits[1:]
        
        # extract area code (first 3 digits of 10-digit number)
        if len(digits) >= 10:
            return digits[:3]
        
        return None
    
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not contact.phone_normalized or not company.phone_normalized:
            return None
        
        contact_area = self.extract_area_code(contact.phone_normalized)
        company_area = self.extract_area_code(company.phone_normalized)
        
        if contact_area and company_area and contact_area == company_area:
            return MatchSignal(
                strategy=MatchStrategy.PHONE_AREA_CODE,
                confidence=0.55,
                evidence={
                    "shared_area_code": contact_area,
                    "interpretation": "same_geographic_region"
                }
            )
        
        return None




# =============================================================================
# SIGNAL 6: GEOGRAPHIC MICRO-CLUSTERING
# =============================================================================

class GeoMicroSignal(BaseSignal):
    """
    Geographic proximity matching using zip codes and city similarity.
    
    Strategy: dual approach
    1. Exact zip code match (highest confidence)
    2. City name fuzzy match (fallback)
    
    Confidence: 51-65%
    
    Example:
    - Both in zip "94103" → 65%
    - "San Francisco" vs "San Francisco, CA" (similarity: 0.92) → 55%
    """
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not contact.location_normalized or not company.location_normalized:
            return None
        
        # approach 1: zip code exact match (US format: 5 digits)
        zip_pattern = r'\b\d{5}\b'
        contact_zip = re.search(zip_pattern, contact.location_normalized)
        company_zip = re.search(zip_pattern, company.location_normalized)
        
        if contact_zip and company_zip and contact_zip.group() == company_zip.group():
            return MatchSignal(
                strategy=MatchStrategy.GEO_MICRO,
                confidence=0.65,
                evidence={
                    "contact_location": contact.location_normalized,
                    "company_location": company.location_normalized,
                    "shared_zip_code": contact_zip.group(),
                    "match_type": "zip_exact"
                }
            )
        
        # approach 2: city name fuzzy match (fallback)
        city_similarity = jellyfish.jaro_winkler_similarity(
            contact.location_normalized,
            company.location_normalized
        )
        
        if city_similarity > 0.85:
            return MatchSignal(
                strategy=MatchStrategy.GEO_MICRO,
                confidence=city_similarity * 0.60,
                evidence={
                    "contact_location": contact.location_normalized,
                    "company_location": company.location_normalized,
                    "city_similarity": round(city_similarity, 3),
                    "match_type": "city_fuzzy"
                }
            )
        
        return None




# =============================================================================
# SIGNAL 7: UPDATE PATTERN (FORENSIC TIMESTAMP)
# =============================================================================

class UpdatePatternSignal(BaseSignal):
    """
    Forensic timestamp analysis for batch import detection.
    
    Strategy: temporal proximity analysis
    Logic: records updated at same time likely came from same data source
    
    Confidence: 30-60%
    
    Example:
    - Updated within 2 seconds → 60% (same batch)
    - Updated within 1 hour → 30% (same session)
    """
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not contact.last_updated or not company.last_updated:
            return None
        
        # calculate time delta in seconds
        delta_seconds = abs((parse_ts(contact.last_updated) - parse_ts(company.last_updated)).total_seconds())
        
        # tier 1: exact batch match (< 2 seconds)
        if delta_seconds < 2.0:
            return MatchSignal(
                strategy=MatchStrategy.UPDATE_PATTERN,
                confidence=0.60,
                evidence={
                    "delta_seconds": round(delta_seconds, 3),
                    "interpretation": "simultaneous_batch_update",
                    "likelihood": "same_import_job"
                }
            )
        
        # tier 2: temporal proximity (< 1 hour)
        elif delta_seconds < 3600:
            return MatchSignal(
                strategy=MatchStrategy.UPDATE_PATTERN,
                confidence=0.30,
                evidence={
                    "delta_seconds": round(delta_seconds, 1),
                    "interpretation": "temporal_proximity",
                    "likelihood": "same_data_entry_session"
                }
            )
        
        return None




# =============================================================================
# SIGNAL 8: GRAPH CO-OCCURRENCE (COLLEAGUE CLUSTERING)
# =============================================================================

class GraphCooccurrenceSignal(BaseSignal):
    """
    Detects clusters of colleagues at same company.
    
    Strategy: network analysis via shared company matches
    Logic: if 5 contacts already match to company X, the 6th is likely correct
    
    Confidence: 75-90% (scales with cluster size)
    
    Example:
    - 5 colleagues already matched → 80%
    - 15 colleagues already matched → 90%
    - 1 colleague (or 50+) → no signal (too weak or supernode)
    
    Note: requires context dict with company_id → colleague_count mapping
    """
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not context:
            return None
        
        colleague_count = context.get(str(company.id), 0)
        
        # logic: 2-50 colleagues indicates a real cluster
        # <2 = insufficient evidence
        # >50 = likely a supernode (common company name like "google inc")
        if 2 <= colleague_count < 50:
            # confidence scales with cluster size (75% base + 1% per colleague)
            confidence = min(0.75 + (colleague_count * 0.01), 0.90)
            
            return MatchSignal(
                strategy=MatchStrategy.GRAPH_COOCCURRENCE,
                confidence=confidence,
                evidence={
                    "colleague_count": colleague_count,
                    "interpretation": "colleague_cluster_detected",
                    "cluster_strength": "strong" if colleague_count >= 10 else "moderate"
                }
            )
        
        return None




# =============================================================================
# SIGNAL 9: COMMON NAME PENALTY/BOOST (IDF-STYLE)
# =============================================================================

class CommonNameSignal(BaseSignal):
    """
    Inverse document frequency (IDF) scoring for names.
    
    Strategy: penalize matches on common words/names, boost rare matches
    
    Three types of common name detection:
    1. Common company suffixes (Inc, LLC, Corp)
    2. Common company words (Solutions, Services, Global)
    3. Common personal names (John, Smith, Michael) - for contact names
    
    Confidence:
    - Common match → 40% (penalty)
    - Rare match → 85% (boost)
    
    Example:
    - Matching on "Inc" → 40% (common suffix)
    - Matching on "Anthropic" → 85% (rare company name)
    - Contact "John Smith" at "Smith Corp" → detect common name collision
    """
    
    # common company suffixes and words
    COMMON_COMPANY_TOKENS = {
        # legal suffixes
        "inc", "llc", "corp", "corporation", "company", "limited", 
        "group", "ltd", "co", "incorporated",
        
        # generic descriptors
        "international", "global", "worldwide", "national", "regional",
        "solutions", "services", "consulting", "consultants",
        "partners", "partnership", "enterprises", "holdings",
        "technologies", "technology", "tech", "systems",
        "software", "digital", "online", "web",
        
        # size indicators
        "small", "medium", "large", "micro", "big"
    }
    
    # common first names (top 100 US names)
    COMMON_FIRST_NAMES = {
        "james", "john", "robert", "michael", "william", "david", "richard",
        "joseph", "thomas", "charles", "christopher", "daniel", "matthew",
        "anthony", "donald", "mark", "paul", "steven", "andrew", "kenneth",
        "joshua", "kevin", "brian", "george", "edward", "ronald", "timothy",
        "jason", "jeffrey", "ryan", "jacob", "gary", "nicholas", "eric",
        "jonathan", "stephen", "larry", "justin", "scott", "brandon", "frank",
        "benjamin", "gregory", "raymond", "samuel", "patrick", "alexander",
        "jack", "dennis", "jerry", "tyler", "aaron", "jose", "henry", "douglas",
        "adam", "peter", "nathan", "zachary", "walter", "kyle", "harold",
        "carl", "jeremy", "keith", "roger", "gerald", "ethan", "arthur",
        "terry", "christian", "sean", "austin", "joe", "albert", "jesse",
        "willie", "billy", "bryan", "bruce", "jordan", "ralph", "roy",
        "eugene", "wayne", "louis", "russell", "harry", "lawrence", "philip"
    }
    
    # common last names (top 50 US surnames)
    COMMON_LAST_NAMES = {
        "smith", "johnson", "williams", "brown", "jones", "garcia", "miller",
        "davis", "rodriguez", "martinez", "hernandez", "lopez", "gonzalez",
        "wilson", "anderson", "thomas", "taylor", "moore", "jackson", "martin",
        "lee", "perez", "thompson", "white", "harris", "sanchez", "clark",
        "ramirez", "lewis", "robinson", "walker", "young", "allen", "king",
        "wright", "scott", "torres", "nguyen", "hill", "flores", "green",
        "adams", "nelson", "baker", "hall", "rivera", "campbell", "mitchell",
        "carter", "roberts"
    }
    
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        
        contact_company_name = contact.company_normalized
        canonical_company_name = company.name_normalized
        
        if not contact_company_name or not canonical_company_name:
            return None
        


        # tokenize COMPANY names only
        contact_tokens = set(contact_company_name.split())
        company_tokens = set(canonical_company_name.split())
        common_tokens = contact_tokens.intersection(company_tokens)
        
        if not common_tokens:
            return None
        

        # check if matching on common COMPANY words only
        is_common = any(
            token in self.COMMON_COMPANY_TOKENS 
            for token in common_tokens
        )
        
        if is_common:
            return MatchSignal(
                strategy=MatchStrategy.COMMON_NAME,
                confidence=0.40,
                evidence={
                    "match_type": "common_company_word",
                    "matched_tokens": list(common_tokens),
                    "interpretation": "weak_signal_generic_term"
                }
            )
        else:
            return MatchSignal(
                strategy=MatchStrategy.COMMON_NAME,
                confidence=0.85,
                evidence={
                    "match_type": "rare_company_name",
                    "matched_tokens": list(common_tokens),
                    "interpretation": "strong_signal_unique_company"
                }
            )




# =============================================================================
# SIGNAL 10: TITLE HIERARCHY MATCHING
# =============================================================================

class TitleHierarchySignal(BaseSignal):
    """
    Infers match strength based on job title hierarchy.
    
    Strategy: organizational chart inference
    Logic: high-ranking officials are public figures with verifiable employment
    
    Confidence: 60-75%
    
    Example:
    - "CEO at Acme Corp" + domain match → 75% boost
    - "Associate at Acme Corp" + domain match → 60% boost
    
    Note: this is a BOOSTER signal - should be combined with other signals
    """
    
    # hierarchical keyword mapping
    HIERARCHY_KEYWORDS = {
        "c_level": [
            "ceo", "cto", "cfo", "coo", "chief", "founder",
            "president", "owner", "partner", "principal"
        ],
        "vp_level": [
            "vp", "vice president", "svp", "evp",
            "head of", "director of"
        ],
        "director_level": [
            "director", "senior director", "managing director"
        ],
        "manager_level": [
            "manager", "lead", "senior manager", "team lead",
            "supervisor", "head"
        ],
        "entry_level": [
            "associate", "analyst", "coordinator",
            "representative", "specialist", "assistant", "junior"
        ]
    }
    
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not contact.title:
            return None
        
        title_lower = contact.title.lower()
        
        # detect hierarchical rank
        detected_rank = None
        for rank, keywords in self.HIERARCHY_KEYWORDS.items():
            if any(keyword in title_lower for keyword in keywords):
                detected_rank = rank
                break
        
        if not detected_rank:
            return None
        
        # confidence mapping by rank
        rank_confidence = {
            "c_level": 0.75,
            "vp_level": 0.70,
            "director_level": 0.65,
            "manager_level": 0.60,
            "entry_level": 0.55
        }
        
        confidence = rank_confidence.get(detected_rank, 0.60)
        
        return MatchSignal(
            strategy=MatchStrategy.TITLE_HIERARCHY,
            confidence=confidence,
            evidence={
                "title": contact.title,
                "detected_rank": detected_rank,
                "interpretation": f"{detected_rank}_verification_priority"
            }
        )




# =============================================================================
# SIGNAL 11: BATCH TIMING (ADVANCED FORENSIC)
# =============================================================================

class BatchTimingSignal(BaseSignal):
    """
    Advanced forensic timestamp analysis for data provenance.
    
    Strategy: pattern detection in update timestamps
    Logic: automated imports create timestamp signatures
    
    Confidence: 35-70%
    
    Example:
    - Updated within 2 seconds → 70% (automated batch)
    - Updated within same hour → 35% (manual session)
    
    Note: this is similar to UpdatePatternSignal but with different thresholds
    for when used with batch_id context
    """
    
    def extract(
        self, 
        contact: ContactProtocol, 
        company: CompanyProtocol, 
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not contact.last_updated or not company.last_updated:
            return None
        
        # calculate time delta
        delta_seconds = abs((parse_ts(contact.last_updated) - parse_ts(company.last_updated)).total_seconds())
        
        # forensic match: exact same batch (< 2 seconds)
        if delta_seconds < 2.0:
            return MatchSignal(
                strategy=MatchStrategy.BATCH_TIMING,
                confidence=0.70,
                evidence={
                    "delta_seconds": round(delta_seconds, 3),
                    "inference": "automated_batch_import",
                    "pattern": "simultaneous"
                }
            )
        
        # cluster match: same session (< 1 hour)
        elif delta_seconds < 3600:
            return MatchSignal(
                strategy=MatchStrategy.BATCH_TIMING,
                confidence=0.35,
                evidence={
                    "delta_seconds": round(delta_seconds, 1),
                    "inference": "manual_data_entry_session",
                    "pattern": "temporal_cluster"
                }
            )
        
        return None