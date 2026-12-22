"""Token-verification tests covering BOTH Supabase signing models.

Legacy projects sign with a shared HS256 secret; newer projects sign with
asymmetric keys (RS256/ES256) published at a JWKS endpoint. The backend must
verify whichever the project uses, pin the algorithm, check audience/expiry,
and fail closed when the needed config is missing. These tests lock that in so
a change can't quietly break real logins (or weaken verification).
"""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

import auth

SECRET = "test-jwt-secret-for-regression-suite"  # matches conftest
USER = "11111111-1111-1111-1111-111111111111"


def _claims(**over):
    c = {"sub": USER, "aud": "authenticated", "exp": int(time.time()) + 3600}
    c.update(over)
    return c


# ---- legacy HS256 -------------------------------------------------------

def test_hs256_valid_token_returns_sub(monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    token = jwt.encode(_claims(), SECRET, algorithm="HS256")
    assert auth.verify_token(token) == USER


def test_hs256_wrong_secret_is_rejected(monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    token = jwt.encode(_claims(), "a-different-secret", algorithm="HS256")
    with pytest.raises(HTTPException) as e:
        auth.verify_token(token)
    assert e.value.status_code == 401


def test_hs256_but_secret_unset_fails_closed(monkeypatch):
    monkeypatch.delenv("SUPABASE_JWT_SECRET", raising=False)
    token = jwt.encode(_claims(), SECRET, algorithm="HS256")
    with pytest.raises(HTTPException) as e:
        auth.verify_token(token)
    assert e.value.status_code == 401


def test_expired_token_is_rejected(monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    token = jwt.encode(_claims(exp=int(time.time()) - 10), SECRET, algorithm="HS256")
    with pytest.raises(HTTPException):
        auth.verify_token(token)


def test_wrong_audience_is_rejected(monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    token = jwt.encode(_claims(aud="anon"), SECRET, algorithm="HS256")
    with pytest.raises(HTTPException):
        auth.verify_token(token)


def test_malformed_token_is_rejected():
    with pytest.raises(HTTPException):
        auth.verify_token("not-a-jwt")


def test_alg_none_is_rejected(monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    token = jwt.encode(_claims(), None, algorithm="none")
    with pytest.raises(HTTPException):
        auth.verify_token(token)


# ---- newer asymmetric (RS256 via JWKS) ----------------------------------

@pytest.fixture
def rsa_keys():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, priv.public_key()


def test_rs256_valid_token_via_jwks(monkeypatch, rsa_keys):
    priv, pub = rsa_keys
    monkeypatch.setattr(auth, "_resolve_asym_key", lambda token: pub)
    token = jwt.encode(_claims(), priv, algorithm="RS256")
    assert auth.verify_token(token) == USER


def test_rs256_wrong_key_is_rejected(monkeypatch, rsa_keys):
    priv, _ = rsa_keys
    other_pub = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
    monkeypatch.setattr(auth, "_resolve_asym_key", lambda token: other_pub)
    token = jwt.encode(_claims(), priv, algorithm="RS256")
    with pytest.raises(HTTPException):
        auth.verify_token(token)


def test_rs256_but_no_jwks_configured_fails_closed(monkeypatch, rsa_keys):
    priv, _ = rsa_keys
    monkeypatch.setattr(auth, "_resolve_asym_key", lambda token: None)
    token = jwt.encode(_claims(), priv, algorithm="RS256")
    with pytest.raises(HTTPException) as e:
        auth.verify_token(token)
    assert e.value.status_code == 401
