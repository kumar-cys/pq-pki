"""
portal/session_manager.py — Secure server-side session management.

Sessions are stored in-memory (dict) with a signed session-id cookie.
In production this would use Redis for multi-instance support.
"""

import hashlib
import hmac
import os
import secrets
import time
from typing import Optional

from fastapi import Request, Response

SESSION_SECRET = os.getenv("SESSION_SECRET", secrets.token_hex(32))
SESSION_COOKIE = "pqpki_session"
SESSION_MAX_AGE = 7200  # 2 hours

# In-memory session store — {session_id: {data, last_access}}
_sessions: dict[str, dict] = {}


def _sign(session_id: str) -> str:
    """Create an HMAC-SHA256 signature for the session id."""
    return hmac.new(
        SESSION_SECRET.encode(), session_id.encode(), hashlib.sha256
    ).hexdigest()[:16]


def _make_cookie_value(session_id: str) -> str:
    """Return 'session_id.signature' for the cookie."""
    return f"{session_id}.{_sign(session_id)}"


def _verify_cookie(cookie_value: str) -> Optional[str]:
    """Verify cookie signature. Returns session_id or None."""
    if not cookie_value or "." not in cookie_value:
        return None
    session_id, sig = cookie_value.rsplit(".", 1)
    if hmac.compare_digest(sig, _sign(session_id)):
        return session_id
    return None


def create_session(response: Response, data: dict) -> str:
    """Create a new session, set cookie, return session_id."""
    session_id = secrets.token_hex(24)
    _sessions[session_id] = {"data": data, "last_access": time.time()}
    response.set_cookie(
        key=SESSION_COOKIE,
        value=_make_cookie_value(session_id),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE,
        path="/",
    )
    return session_id


def get_session(request: Request) -> Optional[dict]:
    """Retrieve the current session data or None if not authenticated."""
    cookie = request.cookies.get(SESSION_COOKIE)
    if not cookie:
        return None
    session_id = _verify_cookie(cookie)
    if not session_id or session_id not in _sessions:
        return None
    entry = _sessions[session_id]
    # Check expiration
    if time.time() - entry["last_access"] > SESSION_MAX_AGE:
        _sessions.pop(session_id, None)
        return None
    entry["last_access"] = time.time()
    return entry["data"]


def destroy_session(request: Request, response: Response) -> None:
    """Delete session and clear cookie."""
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        session_id = _verify_cookie(cookie)
        if session_id:
            _sessions.pop(session_id, None)
    response.delete_cookie(SESSION_COOKIE, path="/")


def cleanup_expired() -> int:
    """Remove expired sessions. Returns count removed."""
    now = time.time()
    expired = [
        sid for sid, entry in _sessions.items()
        if now - entry["last_access"] > SESSION_MAX_AGE
    ]
    for sid in expired:
        del _sessions[sid]
    return len(expired)
