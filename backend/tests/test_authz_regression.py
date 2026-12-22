"""Authorization regression test.

This proves the fix for the hole where the backend trusted the client to say
who it was. It is kept so the same hole cannot come back: it must stay green on
every change.

What it checks, for the session / chat / feedback routes:
  1. No token  -> 401 (the backend will not act for an anonymous caller).
  2. Another user's token -> 404 (user B cannot read or change user A's data,
     and a non-owner's /chat never reaches the AI model).
  3. The owner's token -> 200 (the real flow still works), and the server
     derives the user id from the verified token, not from the request body.

On the old code (no auth, user_id taken from the client) steps 1 and 2 return
2xx, so this test fails there. That is the point.
"""
import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

import routers.chat as chat_router
import routers.feedback as feedback_router
import routers.sessions as sessions_router
from main import app

USER_A = "00000000-0000-0000-0000-00000000000a"
USER_B = "00000000-0000-0000-0000-00000000000b"


def _token(user_id: str) -> str:
    secret = os.environ["SUPABASE_JWT_SECRET"]
    return jwt.encode(
        {"sub": user_id, "aud": "authenticated", "exp": int(time.time()) + 3600},
        secret,
        algorithm="HS256",
    )


def _auth(user_id: str) -> dict:
    return {"Authorization": f"Bearer {_token(user_id)}"}


# ---- a tiny in-memory stand-in for the Supabase client -------------------

class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, store, table):
        self._store = store
        self._table = table
        self._filters = []
        self._limit = None
        self._op = "select"
        self._payload = None

    def select(self, *args, **kwargs):
        self._op = "select"
        return self

    def insert(self, row):
        self._op = "insert"
        self._payload = row
        return self

    def update(self, data):
        self._op = "update"
        self._payload = data
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def limit(self, n):
        self._limit = n
        return self

    def order(self, *args, **kwargs):
        return self

    def _match(self, row):
        return all(row.get(col) == val for col, val in self._filters)

    def execute(self):
        rows = self._store.setdefault(self._table, [])
        if self._op == "insert":
            row = dict(self._payload)
            row.setdefault("id", f"{self._table}-{len(rows) + 1}")
            rows.append(row)
            return _Result([row])
        if self._op == "update":
            matched = [r for r in rows if self._match(r)]
            for r in matched:
                r.update(self._payload)
            return _Result(matched)
        matched = [r for r in rows if self._match(r)]
        if self._limit is not None:
            matched = matched[: self._limit]
        return _Result(matched)


class _FakeSupabase:
    def __init__(self, store):
        self._store = store

    def table(self, name):
        return _Query(self._store, name)


@pytest.fixture
def fake_db(monkeypatch):
    store = {
        "sessions": [
            {"id": "sess-A", "user_id": USER_A, "status": "active",
             "scenario_id": "s1", "personality_type": "INTJ",
             "difficulty": "easy", "language": "english",
             "context": "ctx", "user_goal": "goal"},
            {"id": "sess-B", "user_id": USER_B, "status": "active",
             "scenario_id": "s1", "personality_type": "INTJ",
             "difficulty": "easy", "language": "english",
             "context": "ctx", "user_goal": "goal"},
        ],
        "messages": [],
        "feedback": [
            {"id": "fb-A", "session_id": "sess-A", "user_id": USER_A,
             "overall_score": 7},
        ],
    }
    fake = _FakeSupabase(store)
    for mod in (sessions_router, chat_router, feedback_router):
        monkeypatch.setattr(mod, "get_supabase", lambda: fake)

    # Track whether the AI model is ever reached, and never call Groq.
    calls = {"model": 0}

    async def fake_stream(system_prompt, history):
        calls["model"] += 1
        yield "hi"

    monkeypatch.setattr(chat_router, "stream_chat_response", fake_stream)
    store["_model_calls"] = calls
    return store


@pytest.fixture
def client(fake_db):
    return TestClient(app), fake_db


CHAT_BODY = {
    "session_id": "sess-A",
    "message": "hello",
    "conversation_history": [],
    "scenario_title": "Negotiation",
    "personality_type": "INTJ",
    "difficulty": "easy",
    "context": "ctx",
    "user_goal": "goal",
    "language": "english",
}

FEEDBACK_BODY = {
    "session_id": "sess-A",
    "conversation_history": [],
    "scenario_title": "Negotiation",
    "personality_type": "INTJ",
    "user_goal": "goal",
    "language": "english",
}


# ---- 1. no token is refused ----------------------------------------------

def test_unauthenticated_requests_are_blocked(client):
    c, _ = client
    assert c.get("/api/sessions/sess-A").status_code == 401
    assert c.get("/api/sessions").status_code == 401
    assert c.patch("/api/sessions/sess-A", json={"status": "completed"}).status_code == 401
    assert c.post("/api/chat", json=CHAT_BODY).status_code == 401
    assert c.post("/api/feedback", json=FEEDBACK_BODY).status_code == 401
    assert c.get("/api/feedback/sess-A").status_code == 401


def test_a_garbage_token_is_blocked(client):
    c, _ = client
    bad = {"Authorization": "Bearer not-a-real-jwt"}
    assert c.get("/api/sessions/sess-A", headers=bad).status_code == 401


# ---- 2. another user cannot touch user A's data --------------------------

def test_cross_user_read_is_blocked(client):
    c, _ = client
    r = c.get("/api/sessions/sess-A", headers=_auth(USER_B))
    assert r.status_code == 404


def test_cross_user_update_is_blocked(client):
    c, _ = client
    r = c.patch("/api/sessions/sess-A", json={"status": "completed"}, headers=_auth(USER_B))
    assert r.status_code == 404


def test_cross_user_feedback_is_blocked(client):
    c, _ = client
    assert c.get("/api/feedback/sess-A", headers=_auth(USER_B)).status_code == 404
    assert c.post("/api/feedback", json=FEEDBACK_BODY, headers=_auth(USER_B)).status_code == 404


def test_cross_user_chat_is_blocked_before_the_model(client):
    c, store = client
    r = c.post("/api/chat", json=CHAT_BODY, headers=_auth(USER_B))
    assert r.status_code == 404
    # The stranger must not have spent the project's AI quota or written a message.
    assert store["_model_calls"]["model"] == 0
    assert store["messages"] == []


def test_list_only_returns_the_callers_own_sessions(client):
    c, _ = client
    r = c.get("/api/sessions", headers=_auth(USER_B))
    assert r.status_code == 200
    ids = [row["id"] for row in r.json()]
    assert ids == ["sess-B"]


# ---- 3. the owner's real flow still works --------------------------------

def test_owner_can_read_own_session(client):
    c, _ = client
    r = c.get("/api/sessions/sess-A", headers=_auth(USER_A))
    assert r.status_code == 200
    assert r.json()["user_id"] == USER_A


def test_owner_can_read_own_feedback(client):
    c, _ = client
    r = c.get("/api/feedback/sess-A", headers=_auth(USER_A))
    assert r.status_code == 200
    assert r.json()["session_id"] == "sess-A"


def test_created_session_belongs_to_the_token_user_not_the_body(client):
    c, _ = client
    body = {
        "scenario_id": "s1",
        "personality_type": "INTJ",
        "difficulty": "easy",
        "language": "english",
        "context": "ctx",
        "user_goal": "goal",
    }
    r = c.post("/api/sessions", json=body, headers=_auth(USER_A))
    assert r.status_code == 200
    assert r.json()["user_id"] == USER_A


def test_owner_chat_reaches_the_model(client):
    c, store = client
    r = c.post("/api/chat", json=CHAT_BODY, headers=_auth(USER_A))
    assert r.status_code == 200
    assert store["_model_calls"]["model"] == 1
