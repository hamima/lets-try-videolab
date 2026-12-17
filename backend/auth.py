"""
backend/auth.py — Google Sign-In verification, session management, and the
admins.conf allowlist for VidLife.

Sessions live in memory (same pattern as tasks.py's _active_runs) but are
mirrored to a JSON file on DATA_DIR (same persistent volume settings.py's
settings.json and tasks.py's workspace runs already use — see
docs/deployment-oracle-cloud.md) so a container restart/redeploy doesn't
silently log everyone out. This is a flat file, not a real session store:
fine for this app's scale, not meant to handle concurrent writes from
multiple backend processes.

See docs/authentication.md for the full design/rationale.
"""

import json
import os
import secrets
import threading
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from pydantic import BaseModel

BASE_DIR = Path(__file__).parent.parent
ADMINS_FILE = BASE_DIR / "admins.conf"

# DATA_DIR defaults to BASE_DIR (today's behavior) — mirrors settings.py's and
# tasks.py's override so sessions land on the same persistent volume.
DATA_DIR      = Path(os.environ.get("DATA_DIR", BASE_DIR))
SESSIONS_FILE = DATA_DIR / "sessions.json"

SESSION_COOKIE_NAME = "vidlife_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 30  # 30 days


# ─────────────────────────────────────────────────────────────
# admins.conf
# ─────────────────────────────────────────────────────────────

def _parse_admins() -> set[str]:
    if not ADMINS_FILE.exists():
        return set()
    admins: set[str] = set()
    for line in ADMINS_FILE.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            admins.add(line.lower())
    return admins


def is_admin(email: str) -> bool:
    return email.lower() in _parse_admins()


def user_id_from_email(email: str) -> str:
    """Everything before '@', used as-is — no further normalization."""
    return email.split("@", 1)[0]


# ─────────────────────────────────────────────────────────────
# Sessions (in-memory, mirrored to SESSIONS_FILE)
# ─────────────────────────────────────────────────────────────

def _load_sessions() -> dict[str, dict]:
    if not SESSIONS_FILE.exists():
        return {}
    try:
        return json.loads(SESSIONS_FILE.read_text())
    except Exception:
        return {}


_sessions: dict[str, dict] = _load_sessions()
_sessions_lock = threading.Lock()


def _save_sessions() -> None:
    """Caller must hold _sessions_lock."""
    try:
        SESSIONS_FILE.write_text(json.dumps(_sessions))
    except OSError:
        pass  # best-effort — a failed write just means a restart will lose sessions, as before


def create_session(email: str) -> str:
    session_id = secrets.token_urlsafe(32)
    with _sessions_lock:
        _sessions[session_id] = {"email": email, "user_id": user_id_from_email(email)}
        _save_sessions()
    return session_id


def destroy_session(session_id: Optional[str]) -> None:
    if not session_id:
        return
    with _sessions_lock:
        _sessions.pop(session_id, None)
        _save_sessions()


def _get_session(session_id: Optional[str]) -> Optional[dict]:
    if not session_id:
        return None
    with _sessions_lock:
        return _sessions.get(session_id)


# ─────────────────────────────────────────────────────────────
# Current-user dependency
# ─────────────────────────────────────────────────────────────

class CurrentUser(BaseModel):
    email: str
    user_id: str
    is_admin: bool


def _current_user_from_email(email: str) -> CurrentUser:
    return CurrentUser(email=email, user_id=user_id_from_email(email), is_admin=is_admin(email))


def get_current_user(vidlife_session: Optional[str] = Cookie(default=None)) -> CurrentUser:
    session = _get_session(vidlife_session)
    if not session:
        raise HTTPException(status_code=401, detail="Not signed in")
    return _current_user_from_email(session["email"])


def require_admin(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user


def _open_workspaces() -> bool:
    """OPEN_WORKSPACES (Settings UI: "Allow all users to see and edit every
    workspace") — default False, matching every other bool setting's
    falsy-by-default fallback in settings.load(). Lazy import mirrors
    _google_client_id() to avoid a circular import with settings.py."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    import settings as _settings
    return bool(_settings.load().get("OPEN_WORKSPACES", False))


def can_see_all_workspaces(current_user: CurrentUser) -> bool:
    """Whether current_user may view/act on every user's workspace, not just
    their own — true for admins always, and for everyone when OPEN_WORKSPACES
    is on. This does NOT grant other admin-only capabilities (e.g. Settings
    access stays gated by require_admin/admins.conf regardless)."""
    return current_user.is_admin or _open_workspaces()


def resolve_owner(current_user: CurrentUser, owner_param: Optional[str]) -> str:
    """Admins (or anyone, when OPEN_WORKSPACES is on) may act on behalf of
    another user via the `owner` query param; everyone else is always scoped
    to their own workspace regardless of what they pass — `owner_param` is
    never trusted as an override otherwise."""
    if can_see_all_workspaces(current_user) and owner_param:
        return owner_param
    return current_user.user_id


# ─────────────────────────────────────────────────────────────
# Google ID token verification
# ─────────────────────────────────────────────────────────────

def _google_client_id() -> str:
    # Lazy import to avoid a circular import with settings.py (which depends
    # on this module for its own admin gate) — mirrors tasks.py's _cfg().
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    import settings as _settings
    return _settings.load().get("GOOGLE_CLIENT_ID", "")


def verify_google_id_token(credential: str) -> dict:
    """Verify a Google ID token's signature, audience, and issuer. Raises on
    any failure (bad signature, wrong/missing audience, expired, ...)."""
    client_id = _google_client_id()
    if not client_id:
        raise HTTPException(status_code=500, detail="GOOGLE_CLIENT_ID is not configured")
    try:
        return google_id_token.verify_oauth2_token(credential, google_requests.Request(), client_id)
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Invalid Google credential: {exc}")


# ─────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────

router = APIRouter(tags=["auth"])


class GoogleSignInRequest(BaseModel):
    credential: str


@router.post("/auth/google")
def google_sign_in(body: GoogleSignInRequest, response: Response) -> CurrentUser:
    claims = verify_google_id_token(body.credential)

    if not claims.get("email_verified"):
        raise HTTPException(status_code=403, detail="Google account email is not verified")

    email = claims.get("email", "")
    if not email.lower().endswith("@gmail.com"):
        raise HTTPException(status_code=403, detail="Only @gmail.com accounts are supported")

    session_id = create_session(email)
    response.set_cookie(
        SESSION_COOKIE_NAME,
        session_id,
        httponly=True,
        # Frontend (Cloudflare Workers) and backend (api.videolife.app) are
        # different sites, so the cookie must be sent cross-site — that
        # requires SameSite=None, which browsers only honor alongside Secure.
        samesite="none",
        secure=True,
        max_age=SESSION_MAX_AGE_SECONDS,
        path="/",
    )
    return _current_user_from_email(email)


@router.get("/auth/me")
def auth_me(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    return current_user


@router.post("/auth/logout")
def auth_logout(response: Response, vidlife_session: Optional[str] = Cookie(default=None)) -> dict:
    destroy_session(vidlife_session)
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return {"message": "Signed out"}
