"""Test setup shared by the backend test suite.

These run with no real Supabase project and no real Groq key, so we set dummy
values before the app is imported. The app only *reads* SUPABASE_JWT_SECRET to
verify tokens (no network), and we mint test tokens with the same secret.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

os.environ.setdefault("SUPABASE_JWT_SECRET", "test-jwt-secret-for-regression-suite")
os.environ.setdefault("SUPABASE_URL", "http://localhost")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role")
os.environ.setdefault("GROQ_API_KEY", "test-groq-key")
