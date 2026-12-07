"""Integration tests against real providers.

Run with:  GROQ_API_KEY=... pytest -m integration
They are excluded from the default suite so the deterministic tests stay fast.
"""
from __future__ import annotations

import os

import pytest

from app.config import Settings
from app.llm import LLMClient
from app.services.literature import search_literature

pytestmark = pytest.mark.integration


def test_live_literature_retrieval_returns_real_metadata():
    result = search_literature("sleep duration and working memory performance", limit=4)
    if not result["sources_available"]:
        pytest.skip("No bibliographic index reachable from this environment")

    assert result["papers"], "expected at least one record when a source is available"
    for paper in result["papers"]:
        assert paper["title"].strip()
        assert paper["source_api"] in {"openalex", "semantic_scholar", "crossref"}
        assert paper["source_url"] or paper["doi"]
        if paper["doi"]:
            assert "/" in paper["doi"]
        assert 0.0 <= float(paper["relevance"]) <= 1.0
    # Every failed source must be reported, never silently hidden.
    assert set(result["sources"]) == {"openalex", "semantic_scholar", "crossref"}
    for info in result["sources"].values():
        assert info["status"] in {"ok", "unavailable"}


def test_live_llm_provider_returns_structured_json():
    key = os.environ.get("_ORIGINAL_GROQ_API_KEY") or os.environ.get("GROQ_API_KEY")
    if not key:
        pytest.skip("No GROQ_API_KEY configured; live LLM integration test skipped")

    client = LLMClient(Settings(groq_api_key=key))
    assert client.available
    result = client.complete_json(
        "You return strict JSON only.",
        'Return JSON with exactly two keys: {"status": "ok", "topic": "sleep and memory"}.',
        max_tokens=80,
    )
    assert result is not None, f"provider call failed: {client.last_error}"
    assert result.engine.startswith("llm:")
    assert '"status"' in result.text
