"""Configurable LLM client.

All scientific numbers, statistics and citations are produced by deterministic code
(statistics engines and live literature APIs).  The LLM is used only for narrative
wording and structured reasoning.  When no provider key is configured the agents use
transparent rule-based narrative paths, and every output records which reasoning
engine produced it, so nothing is silently simulated.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from .config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass
class LLMResult:
    text: str
    engine: str  # "llm:<model>" or "deterministic-rules"
    model: str


class LLMClient:
    """OpenAI-compatible chat completions client with bounded retries."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        override: dict[str, Any] | None = None,
    ) -> None:
        """`override` carries per-user credentials saved in Settings, so a run can
        use a workspace key without restarting the server or touching the env."""
        self.settings = settings or get_settings()
        override = override or {}
        self.provider = str(override.get("provider") or self.settings.llm_provider)
        self.base_url = str(override.get("base_url") or self.settings.groq_base_url).rstrip("/")
        self.model = str(override.get("model") or self.settings.llm_model)
        key = override.get("api_key") or self.settings.groq_api_key
        self.api_key = key.strip() if key else None
        self.credential_source = "user" if override.get("api_key") else ("server" if self.settings.groq_api_key else "none")
        self.last_error: str | None = None
        self.calls = 0

    @property
    def available(self) -> bool:
        return bool(self.api_key) and self.provider.lower() != "none"

    @property
    def engine_label(self) -> str:
        return f"llm:{self.model}" if self.available else "deterministic-rules"

    def model_info(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model if self.available else None,
            "mode": "llm" if self.available else "deterministic-rules",
            "endpoint": self.base_url if self.available else None,
            "credential_source": self.credential_source,
        }

    # ------------------------------------------------------------------ core
    def complete(
        self,
        system: str,
        prompt: str,
        *,
        json_mode: bool = False,
        temperature: float = 0.2,
        max_tokens: int = 1600,
    ) -> LLMResult | None:
        if not self.available:
            return None
        url = f"{self.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        attempts = max(1, self.settings.llm_max_retries + 1)
        for attempt in range(attempts):
            try:
                with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                    response = client.post(
                        url,
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                self.calls += 1
                if response.status_code == 429 or response.status_code >= 500:
                    self.last_error = f"LLM provider HTTP {response.status_code}"
                    if attempt < attempts - 1:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    return None
                if response.status_code in (401, 403):
                    self.last_error = (
                        f"The provider rejected this API key (HTTP {response.status_code}). "
                        "Check the key, provider and base URL."
                    )
                    return None
                if response.status_code == 404:
                    self.last_error = (
                        f"Endpoint or model not found (HTTP 404). Check the base URL and model name "
                        f"'{self.model}'."
                    )
                    return None
                response.raise_for_status()
                data = response.json()
                text = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
                if not text.strip():
                    self.last_error = "Empty completion"
                    return None
                self.last_error = None
                return LLMResult(
                    text=text.strip(),
                    engine=f"llm:{self.model}",
                    model=self.model,
                )
            except httpx.TimeoutException:
                self.last_error = "LLM request timed out"
            except httpx.HTTPError as exc:
                self.last_error = f"LLM request failed: {exc.__class__.__name__}"
                logger.warning("LLM request failed: %s", exc)
            except Exception as exc:  # pragma: no cover - defensive
                self.last_error = f"LLM error: {exc.__class__.__name__}"
                logger.warning("LLM error: %s", exc)
            if attempt < attempts - 1:
                time.sleep(1.0 * (attempt + 1))
        return None

    def complete_json(
        self,
        system: str,
        prompt: str,
        *,
        temperature: float = 0.1,
        max_tokens: int = 1800,
    ) -> LLMResult | None:
        result = self.complete(
            system, prompt, json_mode=True, temperature=temperature, max_tokens=max_tokens
        )
        if result is None:
            return None
        parsed = extract_json(result.text)
        if parsed is None:
            self.last_error = "LLM returned malformed JSON"
            return None
        # Return raw text replaced with normalised JSON so callers can json.loads it.
        result.text = json.dumps(parsed)
        return result


def extract_json(text: str) -> Any | None:
    """Best-effort JSON extraction from a model response."""
    if not text:
        return None
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError:
            return None
    return None
