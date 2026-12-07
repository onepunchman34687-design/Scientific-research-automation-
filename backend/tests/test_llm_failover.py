"""Provider routing and failover for the LLM client."""
from __future__ import annotations

from app.config import Settings
from app.llm import LLMClient


class _Response:
    def __init__(self, status_code: int, content: str = "ok") -> None:
        self.status_code = status_code
        self._content = content

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}

    def raise_for_status(self) -> None:
        return None


def _client(monkeypatch, statuses: dict[str, int], calls: list[str]) -> LLMClient:
    class _FakeHttpx:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def post(self, url, headers=None, json=None):
            calls.append(url)
            status = next((value for key, value in statuses.items() if url.startswith(key)), 200)
            return _Response(status)

    monkeypatch.setattr("app.llm.httpx.Client", _FakeHttpx)
    monkeypatch.setattr("app.llm.time.sleep", lambda *_args: None)
    return LLMClient(
        Settings(groq_api_key=None),
        overrides=[
            {
                "provider": "gemini",
                "base_url": "https://gemini.example/v1",
                "model": "gemini-test",
                "api_key": "k-gemini",
            },
            {
                "provider": "groq",
                "base_url": "https://groq.example/v1",
                "model": "llama-test",
                "api_key": "k-groq",
            },
        ],
    )


def test_client_falls_over_to_next_provider_on_rate_limit(monkeypatch):
    calls: list[str] = []
    client = _client(monkeypatch, {"https://gemini.example": 429}, calls)
    client.use_role("report")  # report prefers sambanova, absent -> chain order kept

    result = client.complete("system", "prompt")

    assert result is not None
    assert result.provider == "groq"
    assert result.engine == "llm:llama-test"
    assert calls[0].startswith("https://gemini.example")
    assert calls[-1].startswith("https://groq.example")


def test_client_falls_over_when_key_is_rejected(monkeypatch):
    calls: list[str] = []
    client = _client(monkeypatch, {"https://gemini.example": 401}, calls)

    result = client.complete("system", "prompt")

    assert result is not None and result.provider == "groq"


def test_client_reports_when_every_provider_fails(monkeypatch):
    calls: list[str] = []
    client = _client(monkeypatch, {"https://gemini.example": 429, "https://groq.example": 500}, calls)

    assert client.complete("system", "prompt") is None
    assert client.last_error and "All 2 configured providers failed" in client.last_error


def test_agent_role_puts_its_preferred_provider_first(monkeypatch):
    calls: list[str] = []
    client = _client(monkeypatch, {}, calls)

    client.use_role("hypothesis_generation")  # prefers groq
    assert client.model == "llama-test"
    assert client.model_info()["provider"] == "groq"
    assert client.model_info()["fallback_providers"] == ["gemini"]

    client.use_role("critic")  # prefers nvidia, not saved -> saved order kept
    assert client.model_info()["provider"] == "gemini"
