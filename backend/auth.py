"""Authentication for the API.

The frontend signs users in with Supabase and receives a JWT. Every request to a
route that touches a user's data must carry that JWT as `Authorization: Bearer <token>`.
We verify it here and derive the user id from the token itself, so the client can
never choose which user it is acting as.

Supabase signs its auth JWTs with the project's JWT secret (HS256). We verify the
signature locally with that secret, so no network call is needed.
"""
import os

import jwt
from fastapi import Depends, Header, HTTPException

_UNAUTHORIZED = HTTPException(status_code=401, detail="Not authenticated")


def _jwt_secret() -> str:
    secret = os.getenv("SUPABASE_JWT_SECRET")
    if not secret:
        # A misconfigured server must fail closed, never open.
        raise RuntimeError("SUPABASE_JWT_SECRET must be set")
    return secret


def verify_token(token: str) -> str:
    """Verify a Supabase access token and return the user id (the `sub` claim)."""
    try:
        payload = jwt.decode(
            token,
            _jwt_secret(),
            algorithms=["HS256"],
            audience="authenticated",
        )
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
