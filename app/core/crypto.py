"""
Counting House: Field level Cryptography

One MASTER_KEY, purpose-bound subkeys (HKDF):
  encrypt/decrypt  -> fernet (names, emails, phones, stripe api keys)
  hash_text        -> hmac-sha256 (join/group on pii without storing it)

  
NOTE:
- Hashes depend on the master key | rotating it means re-hashing pii columns
"""

import base64
import hashlib
import hmac
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import settings


def _subkey(
    master: str, 
    purpose: str

) -> bytes:
    
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b'stripe-intel',
        info=purpose.encode()  
    ).derive(master.encode())




class Crypto:
    def __init__(
        self, 
        master_key: str

    ):
        
        self._fernet = Fernet(
                            base64.urlsafe_b64encode(
                                _subkey(master_key, 'fernet')
                        ))
        
        self._hash_key = _subkey(master_key, 'hash')



    # 1. reversible encryption
    def encrypt(
        self, 
        text: Optional[str]

    ) -> Optional[str]:
        
        if text is None or text == '':
            return None
        
        return self._fernet.encrypt(text.encode()).decode()


    def decrypt(
        self, 
        token: Optional[str]

    ) -> Optional[str]:
        
        if not token:
            return None
        
        try:
            return self._fernet.decrypt(token.encode()).decode()
       
        except InvalidToken:
            return None



    # 2. one way hashing (deterministic, keyed)
    def hash_text(
        self, 
        text: Optional[str], 
        purpose: str = 'pii'

    ) -> Optional[str]:
        
        if text is None or text == '':
            return None
       
        return hmac.new(
            self._hash_key, 
            f'{purpose}:{text}'.encode(), 
            hashlib.sha256
        
        ).hexdigest()






def get_crypto() -> Crypto:
    return Crypto(
        settings.MASTER_KEY
    )


def mask_email(
    email: Optional[str]
) -> Optional[str]:
    
    if not email or '@' not in email:
        return email
    
    local, domain = email.split('@', 1)
    
    return f'{local[:1]}***@{domain}'
