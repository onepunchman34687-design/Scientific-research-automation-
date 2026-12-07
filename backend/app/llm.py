"""Configurable LLM client with provider routing and automatic failover.

All scientific numbers, statistics and citations are produced by deterministic
code (statistics engines and live literature APIs).  The LLM is used only for
narrative wording and structured reasoning.  When no provider key is configured
the agents use transparent rule-based narrative paths, and every output records
which reasoning engine produced it, so nothing is silently simulated.

Several OpenAI-compatible credentials can be supplied at once.  Each agent asks
for the provider best suited to its job (see `AGENT_PROVIDER_PREFERENCES`), and
if that provider rate-limits, errors or is not configured, the next available
credential is tried automatically instead of failing the agent.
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

# Which provider each agent should prefer; anything else saved is a fallback.
AGENT_PROVIDER_PREFERENCES: dict[str, str] = {
    "research_lead": "gemini",
    "literature_review": "gemini",
    "data_analysis": "gemini",
    "hypothesis_generation": "groq",
    "experiment": "openrouter",
    "critic": "nvidia",
    "report": "sambanova",
}


@dataclass
class LLMResult:
    text: str
    engine: str  # "llm:<model>" or "deterministic-rules"
    model: str
    provider: str = ""


@dataclass
class _Candidate:
    provider: str
    base_url: str
    model: str
    api_key: str
    source: str  # "user" | "server"


class LLMClient:
    """OpenAI-compatible chat completions client with bounded retries and failover."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        override: dict[str, Any] | None = None,
        overrides: list[dict[str, Any]] | None = None,
    ) -> None:
        """`overrides` is an ordered credential chain (user keys, then server key).

        `override` is kept for single-key callers such as the Settings probe.
        """
        self.settings = settings or get_settings()
        raw = list(overrides or [])
        if override:
            raw.insert(0, override)
        self._candidates: list[_Candidate] = []
        seen: set[tuple[str, str, str]] = set()
        for item in raw:
            candidate = self._candidate(item)
            if candidate is None:
                continue
            signature = (candidate.provider, candidate.base_url, candidate.model)
            if signature in seen:
                continue
            seen.add(signature)
            self._candidates.append(candidate)
        if not self._candidates and self.settings.groq_api_key:
            fallback = self._candidate(
                {
                    "provider": self.settings.llm_provider,
                    "base_url": self.settings.groq_base_url,
                    "model": self.settings.llm_model,
                    "api_key": self.settings.groq_api_key,
                    "source": "server",
                }
            )
            if fallback is not None:
                self._candidates = [fallback]
        self.role: str | None = None
        self.last_error: str | None = None
        self.last_engine: str | None = None
        self.calls = 0

    @staticmethod
    def _candidate(item: dict[str, Any]) -> _Candidate | None:
        api_key = str(item.get("api_key") or "").strip()
        if not api_key:
            return None
        return _Candidate(
            provider=str(item.get("provider") or "custom"),
            base_url=str(item.get("base_url") or "").rstrip("/"),
            model=str(item.get("model") or ""),
            api_key=api_key,
            source=str(item.get("source") or "user"),
        )

    # ------------------------------------------------------------------ routing
    def _ordered(self) -> list[_Candidate]:
        """Preferred provider for the current role first, then the saved order."""
        if not self.role:
            return list(self._candidates)
        preferred = AGENT_PROVIDER_PREFERENCES.get(self.role)
        if not preferred:
            return list(self._candidates)
        return sorted(self._candidates, key=lambda item: 0 if item.provider == preferred else 1)

    def use_role(self, role: str | None) -> None:
        """Point the client at the provider that should serve `role` first."""
        self.role = role

    @property
    def _primary(self) -> _Candidate | None:
        ordered = self._ordered()
        return ordered[0] if ordered else None

    @property
    def available(self) -> bool:
        primary = self._primary
        return bool(primary) and primary.provider.lower() != "none"

    @property
    def provider(self) -> str:
        primary = self._primary
        return primary.provider if primary else self.settings.llm_provider

    @property
    def base_url(self) -> str:
        primary = self._primary
        return primary.base_url if primary else self.settings.groq_base_url

    @property
    def model(self) -> str:
        primary = self._primary
        return primary.model if primary else self.settings.llm_model

    @property
    def api_key(self) -> str | None:
        primary = self._primary
        return primary.api_key if primary else None

    @property
    def credential_source(self) -> str:
        primary = self._primary
        return primary.source if primary else "none"

    @property
    def engine_label(self) -> str:
        return f"llm:{self.model}" if self.available else "deterministic-rules"

    def model_info(self) -> dict[str, Any]:
        primary = self._primary
        return {
            "provider": self.provider,
            "model": self.model if self.available else None,
            "mode": "llm" if self.available else "deterministic-rules",
            "endpoint": self.base_url if self.available else None,
            "credential_source": self.credential_source,
            "fallback_providers": [item.provider for item in self._ordered()[1:]],
            "last_engine": self.last_engine,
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
        candidates = self._ordered()
        # One retry per candidate when there are alternatives, so a run is not
        # stuck on a provider that is rate-limiting while others are idle.
        attempts = self.settings.llm_max_retries + 1 if len(candidates) == 1 else 2
        failures: list[str] = []
        for candidate in candidates:
            result = self._call(
                candidate,
                system,
                prompt,
                json_mode=json_mode,
                temperature=temperature,
                max_tokens=max_tokens,
                attempts=attempts,
            )
            if result is not None:
                self.last_engine = result.engine
                if len(failures) > 0:
                    logger.info(
                        "LLM failover: %s answered after %d provider(s) failed", candidate.provider, len(failures)
                    )
                return result
            failures.append(f"{candidate.provider}: {self.last_error}")
        self.last_error = (
            f"All {len(failures)} configured providers failed. Last error: {failures[-1]}"
            if len(failures) > 1
            else failures[-1] if failures else self.last_error
        )
        return None

    def _call(
        self,
        candidate: _Candidate,
        system: str,
        prompt: str,
        *,
        json_mode: bool,
        temperature: float,
        max_tokens: int,
        attempts: int,
    ) -> LLMResult | None:
        url = f"{candidate.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": candidate.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        for attempt in range(attempts):
            try:
                with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                    response = client.post(
                        url,
                        headers={
                            "Authorization": f"Bearer {candidate.api_key}",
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
                        f"'{candidate.model}'."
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
                    engine=f"llm:{candidate.model}",
                    model=candidate.model,
                    provider=candidate.provider,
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
