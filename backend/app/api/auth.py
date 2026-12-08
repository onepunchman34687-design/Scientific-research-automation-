"""Authentication endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, rate_limit
from ..models import User
from ..schemas import TokenOut, UserLogin, UserOut, UserRegister
from ..security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _issue(user: User) -> TokenOut:
    return TokenOut(
        access_token=create_access_token(str(user.id)),
        user=UserOut.model_validate(user),
    )


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    rate_limit(f"register:{request.client.host if request.client else 'unknown'}", limit=10)
    existing = (
        db.query(User)
        .filter(or_(User.username == payload.username, User.email == payload.email))
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that username or email already exists",
        )
    user = User(
        username=payload.username,
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _issue(user)


@router.post("/login", response_model=TokenOut)
def login(payload: UserLogin, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    rate_limit(f"login:{request.client.host if request.client else 'unknown'}", limit=20)
    user = (
        db.query(User)
        .filter(or_(User.username == payload.username, User.email == payload.username.lower()))
        .first()
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    return _issue(user)


@router.post("/local", response_model=TokenOut)
def local_session(request: Request, db: Session = Depends(get_db)) -> TokenOut:
    """Issue a session for the local single-user workspace.

    The frontend uses this instead of a sign-in screen. It is limited to
    loopback callers so it cannot be used as a remote authentication bypass.
    """
    client_host = request.client.host if request.client else ""
    if client_host not in {"127.0.0.1", "::1", "localhost"}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    rate_limit(f"local-auth:{client_host}", limit=30)
    user = db.query(User).order_by(User.id).first()
    if user is None:
        user = User(
            username="local",
            email="local@localhost",
            password_hash=hash_password("local-mode-no-password"),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    return _issue(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)
