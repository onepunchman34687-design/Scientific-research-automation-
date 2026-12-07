"""Per-user LLM credentials: one saved key per provider, one provider active.

Keys entered in Settings are encrypted with a Fernet key derived from the app
secret before they are stored, are never returned by the API (only a masked
hint), and are read back only to build an LLM client for that user's own runs.
Every provider below speaks the OpenAI-compatible chat-completions API that
`LLMClient` already targets, so switching providers only changes the endpoint.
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
    "gemini": {
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-3.5-flash-lite",
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "meta-llama/llama-3.3-70b-instruct:free",
    },
    "cloudflare": {
        "label": "Cloudflare Workers AI",
        "base_url": "https://api.cloudflare.com/client/v4/accounts/YOUR_ACCOUNT_ID/ai/v1",
        "model": "@cf/meta/llama-3.1-8b-instruct",
    },
    "nvidia": {
        "label": "NVIDIA NIM",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "model": "meta/llama-3.1-70b-instruct",
    },
    "cohere": {
        "label": "Cohere",
        "base_url": "https://api.cohere.ai/compatibility/v1",
        "model": "command-a-plus-05-2026",
    },
    "sambanova": {
        "label": "SambaNova Cloud",
        "base_url": "https://api.sambanova.ai/v1",
        "model": "Meta-Llama-3.3-70B-Instruct",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
    },
    "custom": {
        "label": "Custom endpoint",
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
    for prefix in ("gsk_", "sk-", "nvapi-", "csk-", "AIza"):
        if plain.startswith(prefix):
            return f"{prefix}…{tail}"
    return f"…{tail}"


def provider_defaults(provider: str) -> dict[str, str]:
    return PROVIDER_DEFAULTS.get(provider, PROVIDER_DEFAULTS["custom"])


def provider_presets() -> list[dict[str, str]]:
    return [{"id": provider, **values} for provider, values in PROVIDER_DEFAULTS.items()]


def list_user_api_settings(db: Session, user_id: int) -> list[UserApiSettings]:
    return (
        db.query(UserApiSettings)
        .filter(UserApiSettings.user_id == user_id)
        .order_by(UserApiSettings.updated_at.desc())
        .all()
    )


def active_user_api_settings(db: Session, user_id: int) -> UserApiSettings | None:
    """The credential runs use: the flagged row, else the most recently saved."""
    rows = list_user_api_settings(db, user_id)
    for row in rows:
        if row.is_active:
            return row
    return rows[0] if rows else None


def save_user_api_settings(
    db: Session,
    user_id: int,
    *,
    provider: str,
    api_key: str,
    base_url: str,
    model: str,
) -> UserApiSettings:
    """Store (or replace) one provider's key and make it the active provider.

    `base_url` and `model` arrive already resolved and validated by the route.
    """
    rows = list_user_api_settings(db, user_id)
    row = next((item for item in rows if item.provider == provider), None)
    if row is None:
        row = UserApiSettings(user_id=user_id, provider=provider)
        db.add(row)
    for other in rows:
        other.is_active = False
    row.is_active = True
    row.base_url = base_url
    row.model = model
    row.api_key_encrypted = encrypt_key(api_key)
    row.key_hint = key_hint(api_key)
    db.commit()
    db.refresh(row)
    return row


def activate_provider(db: Session, user_id: int, provider: str) -> bool:
    rows = list_user_api_settings(db, user_id)
    if not any(row.provider == provider for row in rows):
        return False
    for row in rows:
        row.is_active = row.provider == provider
    db.commit()
    return True


def delete_user_api_settings(db: Session, user_id: int, provider: str) -> None:
    row = next((item for item in list_user_api_settings(db, user_id) if item.provider == provider), None)
    if row is None:
        return
    db.delete(row)
    db.commit()
    if row.is_active:
        remaining = list_user_api_settings(db, user_id)
        if remaining:
            activate_provider(db, user_id, remaining[0].provider)


def _override_for(row: UserApiSettings) -> dict[str, Any] | None:
    api_key = decrypt_key(row.api_key_encrypted)
    if not api_key:
        return None
    return {
        "provider": row.provider,
        "base_url": row.base_url,
        "model": row.model,
        "api_key": api_key,
        "source": "user",
    }


def llm_override(db: Session, user_id: int) -> dict[str, Any] | None:
    """The active credential for this user, or None when they use the server default."""
    row = active_user_api_settings(db, user_id)
    return _override_for(row) if row is not None else None


def llm_chain(db: Session, user_id: int) -> list[dict[str, Any]]:
    """Every credential a run may use: the active key, then the other saved
    providers, then the server key. Failover walks this list in that order,
    re-ordered per agent by `LLMClient.use_role`."""
    rows = list_user_api_settings(db, user_id)
    active = next((row for row in rows if row.is_active), rows[0] if rows else None)
    ordered = ([active] + [row for row in rows if row is not active]) if active else rows
    chain: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for row in ordered:
        override = _override_for(row)
        if override is None:
            continue
        signature = (override["provider"], override["base_url"], override["model"])
        if signature in seen:
            continue
        seen.add(signature)
        chain.append(override)
    settings = get_settings()
    if settings.groq_api_key:
        signature = (settings.llm_provider, settings.groq_base_url.rstrip("/"), settings.llm_model)
        if signature not in seen:
            chain.append(
                {
                    "provider": settings.llm_provider,
                    "base_url": settings.groq_base_url,
                    "model": settings.llm_model,
                    "api_key": settings.groq_api_key,
                    "source": "server",
                }
            )
    return chain
