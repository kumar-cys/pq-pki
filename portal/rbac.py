"""
portal/rbac.py — Role-Based Access Control middleware and utilities.

Roles:
    STUDENT     — Browse courses, enroll, take assessments
    INSTRUCTOR  — Create courses, grade submissions
    ADMIN       — Full system administration

Dependencies are FastAPI-compatible and can be used with Depends().
"""

import functools
import logging
from enum import Enum
from typing import Optional

from fastapi import HTTPException, Request, status

from session_manager import get_session

logger = logging.getLogger(__name__)


class Role(str, Enum):
    STUDENT = "STUDENT"
    INSTRUCTOR = "INSTRUCTOR"
    ADMIN = "ADMIN"


# ── FastAPI Dependencies ──────────────────────────────────────────────────────


def get_current_user(request: Request) -> dict:
    """
    Dependency: retrieve the authenticated user from the session.
    Raises HTTP 401 if not logged in.
    """
    session = get_session(request)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
        )
    return session


def require_role(*allowed_roles: Role):
    """
    Dependency factory: returns a FastAPI dependency that checks if the
    authenticated user has one of the allowed roles.

    Usage:
        @app.get("/admin", dependencies=[Depends(require_role(Role.ADMIN))])
    """

    def _dependency(request: Request) -> dict:
        user = get_current_user(request)
        user_role = user.get("role", "STUDENT")
        if user_role not in [r.value for r in allowed_roles]:
            logger.warning(
                "RBAC denied: user=%s role=%s required=%s",
                user.get("email", "?"),
                user_role,
                [r.value for r in allowed_roles],
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required role: {', '.join(r.value for r in allowed_roles)}",
            )
        return user

    return _dependency


def get_optional_user(request: Request) -> Optional[dict]:
    """Dependency: retrieve the authenticated user or None (no error)."""
    return get_session(request)
