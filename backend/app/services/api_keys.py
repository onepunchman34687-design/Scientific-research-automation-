"""Per-user LLM credentials.

Keys entered in Settings are encrypted with a Fernet key derived from the app
secret before they are stored, are never returned by the API (only a masked
hint), and are read back only to build an LLM client for that user's own runs.
"""
from __future__ import annotations

import base64
import hashlib
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import UserApiSettings

PROVIDER_DEFAULTS: dict[str, dict[str, str]] = {
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
    },
    "custom": {
        "label": "Custom OpenAI-compatible endpoint",
        "base_url": "",
        "model": "",
    },
}

_PREFIX = "fernet:"


def _cipher() -> Fernet:
    secret = get_settings().secret_key
    digest = hashlib.sha256(f"aperture.llm-credentials|{secret}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_key(plain: str) -> str:
    return _PREFIX + _cipher().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_key(stored: str) -> str | None:
    if not stored.startswith(_PREFIX):
        return None
    try:
        return _cipher().decrypt(stored[len(_PREFIX):].encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None


def key_hint(plain: str) -> str:
    """Masked, human-recognisable form; the full key is never sent back."""
    tail = plain[-4:] if len(plain) >= 4 else ""
    if plain.startswith("gsk_"):
        return f"gsk_…{tail}"
    if plain.startswith("sk-"):
        return f"sk-…{tail}"
    return f"…{tail}"


def provider_defaults(provider: str) -> dict[str, str]:
    return PROVIDER_DEFAULTS.get(provider, PROVIDER_DEFAULTS["custom"])


def get_user_api_settings(db: Session, user_id: int) -> UserApiSettings | None:
    return (
        db.query(UserApiSettings)
        .filter(UserApiSettings.user_id == user_id)
        .one_or_none()
    )


def save_user_api_settings(
    db: Session,
    user_id: int,
    *,
    provider: str,
    api_key: str,
    base_url: str,
    model: str,
) -> UserApiSettings:
    """`base_url` and `model` arrive already resolved and validated by the route."""
    row = get_user_api_settings(db, user_id)
    if row is None:
        row = UserApiSettings(user_id=user_id)
        db.add(row)
    row.provider = provider
    row.base_url = base_url
    row.model = model
    row.api_key_encrypted = encrypt_key(api_key)
    row.key_hint = key_hint(api_key)
    db.commit()
    db.refresh(row)
    return row


def delete_user_api_settings(db: Session, user_id: int) -> None:
    row = get_user_api_settings(db, user_id)
    if row is None:
        return
    db.delete(row)
    db.commit()


def llm_override(db: Session, user_id: int) -> dict[str, Any] | None:
    """Credentials for this user's runs, or None when they use the server default."""
    row = get_user_api_settings(db, user_id)
    if row is None:
        return None
    api_key = decrypt_key(row.api_key_encrypted)
    if not api_key:
        return None
    return {
        "provider": row.provider,
        "base_url": row.base_url,
        "model": row.model,
        "api_key": api_key,
    }
