from fastapi import APIRouter, Depends, HTTPException
from models.schemas import SessionCreate, SessionUpdate
from db.supabase_client import get_supabase
from auth import require_user, assert_owns_session
from datetime import datetime, timezone

router = APIRouter()


@router.post("/sessions")
def create_session(body: SessionCreate, user_id: str = Depends(require_user)):
    """Create a new conversation session for the authenticated user."""
    db = get_supabase()
    result = db.table("sessions").insert({
        "user_id": user_id,
        "scenario_id": body.scenario_id,
        "personality_type": body.personality_type.value,
        "difficulty": body.difficulty.value,
        "language": body.language.value,
        "context": body.context,
        "user_goal": body.user_goal,
        "status": "active",
    }).execute()

    if not result.data:
        raise HTTPException(status_code=500, detail="Failed to create session")

    return result.data[0]


@router.patch("/sessions/{session_id}")
def update_session(
    session_id: str,
    body: SessionUpdate,
    user_id: str = Depends(require_user),
):
    """Mark the caller's own session as completed or abandoned."""
    db = get_supabase()
    assert_owns_session(db, session_id, user_id)

    update_data: dict = {"status": body.status}
    if body.status in ("completed", "abandoned"):
        update_data["ended_at"] = datetime.now(timezone.utc).isoformat()

    result = db.table("sessions").update(update_data).eq("id", session_id).execute()

    if not result.data:
        raise HTTPException(status_code=404, detail="Session not found")

    return result.data[0]


@router.get("/sessions/{session_id}")
def get_session(session_id: str, user_id: str = Depends(require_user)):
    """Get the caller's own session with its messages."""
    db = get_supabase()
    session = assert_owns_session(db, session_id, user_id)

    messages = db.table("messages").select("*").eq("session_id", session_id).order("created_at").execute()

    return {**session, "messages": messages.data or []}


@router.get("/sessions")
def list_sessions(user_id: str = Depends(require_user)):
    """List the authenticated user's sessions, most recent first."""
    db = get_supabase()
    result = (
        db.table("sessions")
        .select("*, scenarios(title, category)")
        .eq("user_id", user_id)
        .order("started_at", desc=True)
        .execute()
    )
    return result.data or []
