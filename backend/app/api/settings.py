"""Settings endpoints: per-user LLM API credentials.

Each provider's key is encrypted before storage and returned only as a masked
hint. One provider is active at a time and is what that user's research runs
use; the key is never written to logs or reports. When nothing is saved the
platform uses the server default, or the labelled deterministic-rules path.
"""
from __future__ import annotations

import ipaddress
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, rate_limit
from ..llm import AGENT_PROVIDER_PREFERENCES, LLMClient
from ..models import User
from ..schemas import LLMAgentRoute, LLMApiKeyIn, LLMApiKeyOut, LLMApiSettingsOut, LLMApiTestOut
from ..workflow.state import AGENT_LABELS
from ..services.api_keys import (
    PROVIDER_DEFAULTS,
    activate_provider,
    delete_user_api_settings,
    list_user_api_settings,
    llm_override,
    provider_defaults,
    provider_presets,
    save_user_api_settings,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])
settings = get_settings()

_BLOCKED_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "host.docker.internal"}


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


def _validated_provider(provider: str) -> str:
    if provider not in PROVIDER_DEFAULTS:
        raise _unprocessable(f"Unknown provider '{provider}'")
    return provider


def _validated_base_url(raw: str | None, provider: str) -> str:
    value = (raw or provider_defaults(provider)["base_url"]).strip().rstrip("/")
    if not value:
        raise _unprocessable("A base URL is required for a custom provider")
    parts = urlsplit(value)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        raise _unprocessable("Base URL must be a public https:// endpoint")
    if host in _BLOCKED_HOSTS or host.endswith((".local", ".internal")):
        raise _unprocessable("Base URL must be a public https:// endpoint")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and (
        address.is_private or address.is_loopback or address.is_link_local or address.is_reserved
    ):
        raise _unprocessable("Base URL must be a public https:// endpoint")
    return value


def _validated_model(raw: str | None, provider: str) -> str:
    value = (raw or provider_defaults(provider)["model"]).strip()
    if not value:
        raise _unprocessable("A model name is required for a custom provider")
    return value


def _payload(db: Session, user: User) -> LLMApiSettingsOut:
    override = llm_override(db, user.id)
    info = LLMClient(settings, overrides=[override] if override else []).model_info()
    return LLMApiSettingsOut(
        keys=[
            LLMApiKeyOut(
                provider=row.provider,
                base_url=row.base_url,
                model=row.model,
                key_hint=row.key_hint,
                is_active=row.is_active,
                updated_at=row.updated_at,
            )
            for row in list_user_api_settings(db, user.id)
        ],
        server_default_configured=bool(settings.groq_api_key),
        engine={
            "mode": info["mode"],
            "provider": info["provider"],
            "model": info["model"],
            "credential_source": info["credential_source"],
        },
        providers=provider_presets(),
        routing=[
            LLMAgentRoute(
                agent=agent,
                label=AGENT_LABELS.get(agent, agent.replace("_", " ").title()),
                provider=provider,
                provider_label=PROVIDER_DEFAULTS[provider]["label"],
            )
            for agent, provider in AGENT_PROVIDER_PREFERENCES.items()
        ],
    )


@router.get("/api", response_model=LLMApiSettingsOut)
def read_api_settings(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LLMApiSettingsOut:
    return _payload(db, user)


@router.put("/api", response_model=LLMApiSettingsOut)
def save_api_settings(
    payload: LLMApiKeyIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LLMApiSettingsOut:
    rate_limit(f"settings-api:{request.client.host if request.client else 'unknown'}:{user.id}", limit=30)
    provider = _validated_provider(payload.provider)
    save_user_api_settings(
        db,
        user.id,
        provider=provider,
        api_key=payload.api_key,
        base_url=_validated_base_url(payload.base_url, provider),
        model=_validated_model(payload.model, provider),
    )
    return _payload(db, user)


@router.post("/api/{provider}/activate", response_model=LLMApiSettingsOut)
def activate_api_settings(
    provider: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LLMApiSettingsOut:
    if not activate_provider(db, user.id, _validated_provider(provider)):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No saved key for that provider")
    return _payload(db, user)


@router.delete("/api/{provider}", response_model=LLMApiSettingsOut)
def remove_api_settings(
    provider: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LLMApiSettingsOut:
    delete_user_api_settings(db, user.id, _validated_provider(provider))
    return _payload(db, user)


@router.post("/api/test", response_model=LLMApiTestOut)
def test_api_settings(
    request: Request,
    payload: LLMApiKeyIn | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LLMApiTestOut:
    """Make one tiny live request to the provider so a bad key is caught here."""
    rate_limit(f"settings-test:{request.client.host if request.client else 'unknown'}:{user.id}", limit=10)
    if payload is not None:
        provider = _validated_provider(payload.provider)
        override = {
            "provider": provider,
            "api_key": payload.api_key,
            "base_url": _validated_base_url(payload.base_url, provider),
            "model": _validated_model(payload.model, provider),
        }
    else:
        override = llm_override(db, user.id)
    if not override:
        raise _unprocessable("Save an API key first, then test the connection")
    client = LLMClient(settings, overrides=[override] if override else [])
    started = time.monotonic()
    result = client.complete(
        "You are a connectivity probe. Reply with exactly the word: ok",
        "Reply with exactly the word: ok",
        temperature=0.0,
        max_tokens=8,
    )
    latency = int((time.monotonic() - started) * 1000)
    if result is None:
        return LLMApiTestOut(
            ok=False,
            model=client.model,
            latency_ms=latency,
            detail=client.last_error or "The provider rejected the request",
        )
    return LLMApiTestOut(
        ok=True,
        model=result.model,
        latency_ms=latency,
        detail=f"Provider responded using {result.model}",
    )

