import jwt


from jwt import PyJWKClient

from app.core.config import settings



client = PyJWKClient(
    uri=settings.CLERK_JWKS_ENDPOINT,
    cache_keys=True,       # cache the public keys 
    max_cached_keys=16,    # maximum number of keys (in the set) to cache
    cache_jwk_set=True,    # cache the entire JWK set
    lifespan=3600          # the cache refreshes every hour
)




def verify_jwt(token: str) -> dict:
    """
    Verify a JWT token using the JWKS endpoint.

    Returns a dict for the decoded JWT.
    """

    public_key = client.get_signing_key_from_jwt(token)

    payload = jwt.decode(
        token,
        public_key.key,
        algorithms=['RS256'],
        
        issuer=settings.CLERK_URL,      # token must come from our Clerk instance (frontend)
        
        options={
            'verify_aud': False,       # Clerk session tokens carry no audience
            'require': ['exp', 'iat', 'nbf', 'sub', 'iss']  # all these must be present
        }  
    )

    return payload
