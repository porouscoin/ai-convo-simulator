"""Authentication for the API.

The frontend signs users in with Supabase and receives a JWT. Every request to a
route that touches a user's data must carry that JWT as `Authorization: Bearer <token>`.
We verify it here and derive the user id from the token itself, so the client can
never choose which user it is acting as.

Supabase projects sign auth JWTs in one of two ways, and this verifier handles
both so the same code works whichever a project uses:

  * Legacy: a shared secret, HS256. We verify locally with SUPABASE_JWT_SECRET.
  * Newer: asymmetric signing keys (RS256 / ES256). We fetch the project's
    public keys from its JWKS endpoint and verify against those.

The token's own header says which algorithm it uses; we pick the matching path
and pin the allowed algorithms for that path, so a token can never talk us into
accepting an algorithm we didn't intend. We always check the audience and
expiry, and we fail closed: if the config needed to verify a token is missing,
the request is rejected, never allowed.
"""
import os

import jwt
from fastapi import Depends, Header, HTTPException

_UNAUTHORIZED = HTTPException(status_code=401, detail="Not authenticated")

_HS_ALGS = ["HS256"]
_ASYM_ALGS = ["RS256", "ES256"]
_AUDIENCE = "authenticated"

_jwks_client = None


def _get_jwks_client():
    """A cached PyJWKClient pointed at the project's JWKS endpoint, or None if
    SUPABASE_URL is not configured."""
    global _jwks_client
    if _jwks_client is None:
        url = os.getenv("SUPABASE_URL")
        if not url:
            return None
        from jwt import PyJWKClient

        _jwks_client = PyJWKClient(f"{url.rstrip('/')}/auth/v1/.well-known/jwks.json")
    return _jwks_client


def _resolve_asym_key(token: str):
    """Return the public key that signed this token, from the project's JWKS,
    or None if JWKS is not configured. Isolated so tests can inject a key."""
    client = _get_jwks_client()
    if client is None:
        return None
    return client.get_signing_key_from_jwt(token).key


def verify_token(token: str) -> str:
    """Verify a Supabase access token and return the user id (the `sub` claim).

    Chooses HS256-with-secret or asymmetric-with-JWKS based on the token's
    algorithm, pins the algorithms for that path, and fails closed on missing
    config. Any verification failure is a 401.
    """
    try:
        alg = jwt.get_unverified_header(token).get("alg")
    except jwt.PyJWTError:
        raise _UNAUTHORIZED

    try:
        if alg in _ASYM_ALGS:
            key = _resolve_asym_key(token)
            if key is None:
                # Asymmetric token but no JWKS configured: reject, never allow.
                raise _UNAUTHORIZED
            payload = jwt.decode(token, key, algorithms=_ASYM_ALGS, audience=_AUDIENCE)
        elif alg in _HS_ALGS:
            secret = os.getenv("SUPABASE_JWT_SECRET")
            if not secret:
                # Legacy token but no secret configured: reject, never allow.
                raise _UNAUTHORIZED
            payload = jwt.decode(token, secret, algorithms=_HS_ALGS, audience=_AUDIENCE)
        else:
            # Unknown or "none" algorithm: never accepted.
            raise _UNAUTHORIZED
    except jwt.PyJWTError:
        raise _UNAUTHORIZED

    user_id = payload.get("sub")
    if not user_id:
        raise _UNAUTHORIZED
    return user_id


async def require_user(authorization: str | None = Header(default=None)) -> str:
    """FastAPI dependency: the authenticated user's id, or 401."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _UNAUTHORIZED
    return verify_token(authorization.split(" ", 1)[1].strip())


def assert_owns_session(db, session_id: str, user_id: str) -> dict:
    """Return the session only if it belongs to `user_id`.

    A session owned by someone else is reported as 404, not 403, so the endpoint
    does not reveal which session ids exist.
    """
    result = db.table("sessions").select("*").eq("id", session_id).limit(1).execute()
    row = result.data[0] if result.data else None
    if not row or row.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="Session not found")
    return row


CurrentUser = Depends(require_user)
