import re
import jellyfish

from typing import Optional

from matching.stripe.core.types import (
    MatchStrategy, 
    MatchSignal, 
    InputEntityProtocol, 
    CompanyProtocol, 
    ContactProtocol,
    DealProtocol
)



class BaseSignal:
    """
    Abstract base class for all signal extractors.
    """
    def extract(
        self, 
        input_entity: InputEntityProtocol, 
        target: CompanyProtocol | ContactProtocol | DealProtocol,
        context: dict = None
    ) -> Optional[MatchSignal]:
        raise NotImplementedError




# =============================================================================
# SIGNAL 1: NAME EXACT MATCH
# =============================================================================

class NameExactSignal(BaseSignal):
    """
    Exact name match after normalization.
    
    Confidence: 95% (very high - exact matches are strong)
    
    Example: "Acme Corp" (normalized: "acmecorp") matches "acmecorp"
    """
    
    def extract(
        self, 
        input_entity: InputEntityProtocol, 
        target: CompanyProtocol | ContactProtocol | DealProtocol,
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not input_entity.name_normalized or not target.name_normalized:
            return None
        
        if input_entity.name_normalized == target.name_normalized:
            return MatchSignal(
                strategy=MatchStrategy.NAME_EXACT,
                confidence=0.95,
                evidence={
                    "input_name": input_entity.name,
                    "target_name": target.name,
                    "match_type": "exact"
                },
                attribute="name"
            )
        
        return None




# =============================================================================
# SIGNAL 2: NAME SIMILARITY
# =============================================================================

class NameSimilaritySignal(BaseSignal):
    """
    Fuzzy name matching using jaro-winkler similarity.
    
    Confidence: 70-90% (based on similarity score)
    
    Example: "Acme Corporation" vs "Acme Corp" (similarity: 0.87 → confidence: 83%)
    """
    
    def extract(
        self, 
        input_entity: InputEntityProtocol, 
        target: CompanyProtocol | ContactProtocol | DealProtocol,
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not input_entity.name_normalized or not target.name_normalized:
            return None
        
        input_name = input_entity.name_normalized
        target_name = target.name_normalized
        
        # jaro-winkler similarity
        similarity = jellyfish.jaro_winkler_similarity(input_name, target_name)
        
        # check substring containment
        contains_match = (input_name in target_name) or (target_name in input_name)
        
        # confidence determination
        confidence = 0.0
        
        if contains_match and similarity > 0.6:
            confidence = 0.90  # substring match with decent similarity
        elif similarity > 0.85:
            confidence = similarity * 0.95  # very high similarity
        elif similarity > 0.75:
            confidence = similarity * 0.88  # good similarity
        elif similarity > 0.70:
            confidence = similarity * 0.85  # acceptable similarity
        
        if confidence > 0:
            return MatchSignal(
                strategy=MatchStrategy.NAME_SIMILARITY,
                confidence=confidence,
                evidence={
                    "input_name": input_entity.name,
                    "target_name": target.name,
                    "similarity_score": round(similarity, 3),
                    "contains_match": contains_match
                },
                attribute="name"
            )
        
        return None




# =============================================================================
# SIGNAL 3: EMAIL EXACT MATCH
# =============================================================================

class EmailExactSignal(BaseSignal):
    """
    Exact email match (for contacts only).
    
    Confidence: 98% (highest - email is unique identifier)
    
    Example: "john@acme.com" matches "john@acme.com"
    """
    
    def extract(
        self, 
        input_entity: InputEntityProtocol, 
        target: CompanyProtocol | ContactProtocol | DealProtocol,
        context: dict = None
    ) -> Optional[MatchSignal]:
        # only applicable to contacts
        if not isinstance(target, ContactProtocol):
            return None
        
        if not input_entity.email or not target.email_normalized:
            return None
        
        input_email = input_entity.email.lower().strip()
        target_email = target.email_normalized.strip()
        
        if input_email == target_email:
            return MatchSignal(
                strategy=MatchStrategy.EMAIL_EXACT,
                confidence=0.98,
                evidence={
                    "email": input_email,
                    "match_type": "exact"
                },
                attribute="email"
            )
        
        return None




# =============================================================================
# SIGNAL 4: EMAIL DOMAIN MATCH
# =============================================================================

class EmailDomainSignal(BaseSignal):
    """
    Email domain matches company domain.
    
    Confidence: 92% (very high - strong identifier)
    
    Example: "john@acme.com" → domain "acme.com" matches company domain "acme.com"
    """
    
    def extract(
        self, 
        input_entity: InputEntityProtocol, 
        target: CompanyProtocol | ContactProtocol | DealProtocol,
        context: dict = None
    ) -> Optional[MatchSignal]:
        # only applicable to companies
        if not isinstance(target, CompanyProtocol):
            return None
        
        if not input_entity.email_domain or not target.domain_normalized:
            return None
        
        # extract root domain from input
        input_domain = self._extract_root_domain(input_entity.email_domain)
        target_domain = self._extract_root_domain(target.domain_normalized)
        
        if input_domain == target_domain:
            return MatchSignal(
                strategy=MatchStrategy.EMAIL_DOMAIN,
                confidence=0.92,
                evidence={
                    "input_domain": input_domain,
                    "company_domain": target_domain,
                    "match_type": "exact"
                },
                attribute="domain"
            )
        
        return None
    
    
    @staticmethod
    def _extract_root_domain(domain: str) -> str:
        """
        Extracts root domain, ignoring subdomains.
        
        Example: "sales.acme-corp.com" → "acme-corp.com"
        """
        if not domain:
            return ""
        
        # simple extraction: take last 2 parts (domain.tld)
        parts = domain.split('.')
        if len(parts) >= 2:
            return '.'.join(parts[-2:])
        return domain




# =============================================================================
# SIGNAL 5: PHONE EXACT MATCH
# =============================================================================

class PhoneExactSignal(BaseSignal):
    """
    Exact phone number match.
    
    Confidence: 90% (high - phones are fairly unique)
    
    Example: "14155551234" matches "14155551234"
    """
    
    def extract(
        self, 
        input_entity: InputEntityProtocol, 
        target: CompanyProtocol | ContactProtocol | DealProtocol,
        context: dict = None
    ) -> Optional[MatchSignal]:
        # only applicable to companies and contacts
        if isinstance(target, DealProtocol):
            return None
        
        if not input_entity.phone_normalized or not target.phone_normalized:
            return None
        
        if input_entity.phone_normalized == target.phone_normalized:
            return MatchSignal(
                strategy=MatchStrategy.PHONE_EXACT,
                confidence=0.90,
                evidence={
                    "phone": input_entity.phone_normalized,
                    "match_type": "exact"
                },
                attribute="phone"
            )
        
        return None




# =============================================================================
# SIGNAL 6: PHONE AREA CODE MATCH
# =============================================================================

class PhoneAreaCodeSignal(BaseSignal):
    """
    Phone area code match (weaker signal).
    
    Confidence: 55% (weak - many entities share area codes)
    
    Example: "+1-415-XXX-XXXX" matches "+1-415-YYY-YYYY"
    """
    
    @staticmethod
    def extract_area_code(phone: str) -> Optional[str]:
        """
        Extracts 3-digit area code from normalized phone number.
        Handles +1 US country code prefix.
        """
        if not phone:
            return None
        
        digits = ''.join(c for c in phone if c.isdigit())
        
        # remove leading 1 if present (US country code)
        if digits.startswith('1') and len(digits) == 11:
            digits = digits[1:]
        
        if len(digits) >= 10:
            return digits[:3]
        
        return None
    
    
    def extract(
        self, 
        input_entity: InputEntityProtocol, 
        target: CompanyProtocol | ContactProtocol | DealProtocol,
        context: dict = None
    ) -> Optional[MatchSignal]:
        # only applicable to companies and contacts
        if isinstance(target, DealProtocol):
            return None
        
        if not input_entity.phone_normalized or not target.phone_normalized:
            return None
        
        input_area = self.extract_area_code(input_entity.phone_normalized)
        target_area = self.extract_area_code(target.phone_normalized)
        
        if input_area and target_area and input_area == target_area:
            return MatchSignal(
                strategy=MatchStrategy.PHONE_AREA_CODE,
                confidence=0.55,
                evidence={
                    "area_code": input_area,
                    "interpretation": "same_geographic_region"
                },
                attribute="phone"
            )
        
        return None




# =============================================================================
# SIGNAL 7: LOCATION SIMILARITY
# =============================================================================

class LocationSimilaritySignal(BaseSignal):
    """
    Geographic location matching (for companies only).
    
    Confidence: 50-65% (moderate - location alone is weak)
    
    Example: "San Francisco, CA" matches "San Francisco, California"
    """
    
    def extract(
        self, 
        input_entity: InputEntityProtocol, 
        target: CompanyProtocol | ContactProtocol | DealProtocol,
        context: dict = None
    ) -> Optional[MatchSignal]:
        # only applicable to companies
        if not isinstance(target, CompanyProtocol):
            return None
        
        if not input_entity.location_normalized or not target.location_normalized:
            return None
        
        # check zip code match first (stronger)
        zip_pattern = r'\b\d{5}\b'
        input_zip = re.search(zip_pattern, input_entity.location_normalized)
        target_zip = re.search(zip_pattern, target.location_normalized)
        
        if input_zip and target_zip and input_zip.group() == target_zip.group():
            return MatchSignal(
                strategy=MatchStrategy.LOCATION_SIMILARITY,
                confidence=0.65,
                evidence={
                    "input_location": input_entity.location,
                    "target_location": target.location,
                    "shared_zip": input_zip.group(),
                    "match_type": "zip_exact"
                },
                attribute="location"
            )
        
        # fallback to city fuzzy match
        similarity = jellyfish.jaro_winkler_similarity(
            input_entity.location_normalized,
            target.location_normalized
        )
        
        if similarity > 0.85:
            return MatchSignal(
                strategy=MatchStrategy.LOCATION_SIMILARITY,
                confidence=similarity * 0.60,
                evidence={
                    "input_location": input_entity.location,
                    "target_location": target.location,
                    "similarity_score": round(similarity, 3),
                    "match_type": "city_fuzzy"
                },
                attribute="location"
            )
        
        return None




# =============================================================================
# SIGNAL 8: TEMPORAL PROXIMITY
# =============================================================================

class TemporalProximitySignal(BaseSignal):
    """
    Timestamp-based matching (entities created around same time).
    
    Confidence: 40-60% (weak - but useful for batch imports)
    
    Example: Both created within 1 hour → 55% confidence
    """
    
    def extract(
        self, 
        input_entity: InputEntityProtocol, 
        target: CompanyProtocol | ContactProtocol | DealProtocol,
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not input_entity.created_at or not target.created_at:
            return None
        
        # calculate time delta in seconds
        delta_seconds = abs((input_entity.created_at - target.created_at).total_seconds())
        
        # very close (< 2 seconds) - likely same batch import
        if delta_seconds < 2.0:
            return MatchSignal(
                strategy=MatchStrategy.TEMPORAL_PROXIMITY,
                confidence=0.60,
                evidence={
                    "delta_seconds": round(delta_seconds, 3),
                    "interpretation": "simultaneous_creation"
                },
                attribute="temporal"
            )
        
        # same hour - possible related import
        elif delta_seconds < 3600:
            return MatchSignal(
                strategy=MatchStrategy.TEMPORAL_PROXIMITY,
                confidence=0.45,
                evidence={
                    "delta_seconds": round(delta_seconds, 1),
                    "interpretation": "temporal_proximity"
                },
                attribute="temporal"
            )
        
        # same day - weak signal
        elif delta_seconds < 86400:
            return MatchSignal(
                strategy=MatchStrategy.TEMPORAL_PROXIMITY,
                confidence=0.30,
                evidence={
                    "delta_seconds": round(delta_seconds, 1),
                    "interpretation": "same_day_creation"
                },
                attribute="temporal"
            )
        
        return None




# =============================================================================
# SIGNAL 9: RELATIONSHIP BOOST
# =============================================================================

class RelationshipBoostSignal(BaseSignal):
    """
    Boosts confidence when relationships confirm match.
    
    Example: Deal belongs to company, and input email domain matches company domain
    
    Confidence: Multiplier (1.1x - 1.3x)
    """
    
    def extract(
        self, 
        input_entity: InputEntityProtocol, 
        target: CompanyProtocol | ContactProtocol | DealProtocol,
        context: dict = None
    ) -> Optional[MatchSignal]:
        if not context:
            return None
        
        boost_confidence = 0.0
        evidence = {}
        
        # scenario 1: deal has company_id, check if input domain matches company
        if isinstance(target, DealProtocol) and target.company_id:
            company_domain = context.get('company_domains', {}).get(str(target.company_id))
            if company_domain and input_entity.email_domain:
                input_domain = EmailDomainSignal._extract_root_domain(input_entity.email_domain)
                company_domain_root = EmailDomainSignal._extract_root_domain(company_domain)
                
                if input_domain == company_domain_root:
                    boost_confidence = 0.85
                    evidence = {
                        "boost_type": "deal_company_domain_match",
                        "deal_company_id": str(target.company_id),
                        "matched_domain": input_domain
                    }
        
        # scenario 2: contact has company_id, check if input domain matches company
        elif isinstance(target, ContactProtocol) and target.company_id:
            company_domain = context.get('company_domains', {}).get(str(target.company_id))
            if company_domain and input_entity.email_domain:
                input_domain = EmailDomainSignal._extract_root_domain(input_entity.email_domain)
                company_domain_root = EmailDomainSignal._extract_root_domain(company_domain)
                
                if input_domain == company_domain_root:
                    boost_confidence = 0.80
                    evidence = {
                        "boost_type": "contact_company_domain_match",
                        "contact_company_id": str(target.company_id),
                        "matched_domain": input_domain
                    }
        
        # scenario 3: deal has contact_id, check if input email matches contact
        elif isinstance(target, DealProtocol) and target.contact_id:
            contact_email = context.get('contact_emails', {}).get(str(target.contact_id))
            if contact_email and input_entity.email:
                if input_entity.email.lower() == contact_email.lower():
                    boost_confidence = 0.90
                    evidence = {
                        "boost_type": "deal_contact_email_match",
                        "deal_contact_id": str(target.contact_id)
                    }
        
        if boost_confidence > 0:
            return MatchSignal(
                strategy=MatchStrategy.RELATIONSHIP_BOOST,
                confidence=boost_confidence,
                evidence=evidence,
                attribute="relationship"
            )
        
        return None