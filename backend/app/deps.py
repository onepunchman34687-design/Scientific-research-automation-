"""Shared FastAPI dependencies: authentication, ownership, rate limiting."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import ResearchProject, User
from .security import decode_access_token

settings = get_settings()
bearer_scheme = HTTPBearer(auto_error=False)

_rate_window: dict[str, deque[float]] = defaultdict(deque)
_rate_lock = Lock()


def rate_limit(key: str, limit: int | None = None, window_seconds: float = 60.0) -> None:
    """Sliding-window limiter. Raises HTTP 429 when the caller exceeds its budget."""
    if settings.disable_rate_limit:
        return
    limit = limit or settings.rate_limit_per_minute
    now = time.monotonic()
    with _rate_lock:
        bucket = _rate_window[key]
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please retry shortly.",
            )
        bucket.append(now)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    subject = decode_access_token(credentials.credentials)
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user_id = int(subject)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    if credentials is None:
        return None
    subject = decode_access_token(credentials.credentials)
    if not subject:
        return None
    try:
        return db.get(User, int(subject))
    except ValueError:
        return None


def get_owned_project(
    research_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResearchProject:
    project = db.get(ResearchProject, research_id)
    if project is None or project.user_id != user.id:
        # Do not reveal whether a foreign project exists.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research project not found")
    return project


def pagination(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> tuple[int, int]:
    return limit, offset
