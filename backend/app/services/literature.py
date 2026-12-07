"""Live academic literature retrieval: OpenAlex, Semantic Scholar and Crossref.

Only real API responses are used.  Unreachable sources are reported as unavailable;
no citation, DOI, author or abstract is ever invented.
"""
from __future__ import annotations

import html
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import httpx

from ..config import Settings, get_settings

logger = logging.getLogger(__name__)

USER_AGENT = "ApertureResearchPlatform/1.0 (scientific research automation; contact: operator)"
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_DOI_PREFIX_RE = re.compile(r"^https?://(dx\.)?doi\.org/", re.I)
_TITLE_STOP = {"the", "a", "an", "of", "and", "in", "on", "for", "to", "with"}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "does", "have",
    "what", "which", "when", "where", "about", "between", "among", "their", "there",
    "effect", "effects", "role", "study", "using", "based", "can", "how", "why",
    "are", "was", "were", "will", "would", "could", "should", "more", "than",
    "research", "question", "relationship", "impact", "influence",
}

STUDY_TYPE_KEYWORDS = {
    "meta_analysis": {"meta-analysis", "meta analysis", "pooled", "systematic review and meta"},
    "systematic_review": {"systematic review", "systematic literature review"},
    "empirical": {"experiment", "survey", "cohort", "case-control", "randomized", "randomised", "trial", "observational", "cross-sectional", "longitudinal"},
    "theoretical": {"theoretical", "conceptual", "framework", "model", "perspective", "commentary"},
}


def clean_text(value: Any) -> str:
    if not value:
        return ""
    text = html.unescape(str(value))
    text = _TAG_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    cleaned = _DOI_PREFIX_RE.sub("", doi.strip())
    return cleaned.lower() or None


def keywords(text: str) -> set[str]:
    tokens = re.findall(r"[A-Za-z][A-Za-z\-]{2,}", (text or "").lower())
    return {t for t in tokens if t not in STOPWORDS and len(t) > 3}


def _lexical_overlap(query_terms: set[str], paper_text: str) -> float:
    if not query_terms:
        return 0.0
    paper_terms = keywords(paper_text)
    if not paper_terms:
        return 0.0
    return round(len(query_terms & paper_terms) / len(query_terms), 4)


def _authors_from_list(names: list[str]) -> str:
    names = [n for n in names if n]
    if not names:
        return "Authors unavailable"
    if len(names) > 6:
        return ", ".join(names[:6]) + " et al."
    return ", ".join(names)


def _inverted_abstract(index: dict[str, list[int]] | None) -> str:
    if not index:
        return ""
    positions: list[tuple[int, str]] = []
    for word, places in index.items():
        for place in places or []:
            positions.append((place, word))
    positions.sort()
    return _WS_RE.sub(" ", " ".join(word for _, word in positions)).strip()


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(
        timeout=timeout,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        follow_redirects=True,
    )


# ------------------------------------------------------------------ providers
def fetch_openalex(query: str, limit: int, settings: Settings) -> list[dict[str, Any]]:
    params = {
        "search": query,
        "per-page": str(max(1, min(limit, 25))),
        "sort": "relevance_score:desc",
        "select": ",".join(
            [
                "id", "doi", "title", "display_name", "publication_year",
                "authorships", "primary_location", "abstract_inverted_index",
                "cited_by_count", "type",
            ]
        ),
    }
    if settings.openalex_mailto:
        params["mailto"] = settings.openalex_mailto
    with _client(settings.literature_timeout_seconds) as client:
        response = client.get("https://api.openalex.org/works", params=params)
        response.raise_for_status()
        data = response.json()

    papers: list[dict[str, Any]] = []
    for work in data.get("results", [])[:limit]:
        authorships = work.get("authorships") or []
        names = [
            (a.get("author") or {}).get("display_name", "") for a in authorships[:12]
        ]
        location = work.get("primary_location") or {}
        source_url = (
            work.get("doi")
            or location.get("landing_page_url")
            or (location.get("source") or {}).get("homepage_url")
            or work.get("id")
        )
        papers.append(
            {
                "title": clean_text(work.get("display_name") or work.get("title")),
                "authors": _authors_from_list([clean_text(n) for n in names]),
                "publication_year": work.get("publication_year"),
                "doi": normalize_doi(work.get("doi")),
                "source_url": source_url,
                "abstract": _inverted_abstract(work.get("abstract_inverted_index")),
                "source_api": "openalex",
                "external_id": str(work.get("id") or ""),
                "cited_by_count": work.get("cited_by_count"),
                "publication_type": work.get("type"),
            }
        )
    return papers


def fetch_semantic_scholar(query: str, limit: int, settings: Settings) -> list[dict[str, Any]]:
    params = {
        "query": query,
        "limit": str(max(1, min(limit, 20))),
        "fields": "title,authors,year,externalIds,abstract,url,citationCount,venue,publicationTypes",
    }
    with _client(settings.literature_timeout_seconds) as client:
        response = client.get(
            "https://api.semanticscholar.org/graph/v1/paper/search", params=params
        )
        response.raise_for_status()
        data = response.json()

    papers: list[dict[str, Any]] = []
    for item in (data.get("data") or [])[:limit]:
        external = item.get("externalIds") or {}
        papers.append(
            {
                "title": clean_text(item.get("title")),
                "authors": _authors_from_list(
                    [clean_text((a or {}).get("name")) for a in (item.get("authors") or [])]
                ),
                "publication_year": item.get("year"),
                "doi": normalize_doi(external.get("DOI")),
                "source_url": item.get("url") or (
                    f"https://doi.org/{external.get('DOI')}" if external.get("DOI") else None
                ),
                "abstract": clean_text(item.get("abstract")),
                "source_api": "semantic_scholar",
                "external_id": item.get("paperId"),
                "cited_by_count": item.get("citationCount"),
                "publication_type": ", ".join(item.get("publicationTypes") or []),
            }
        )
    return papers


def fetch_crossref(query: str, limit: int, settings: Settings) -> list[dict[str, Any]]:
    params = {
        "query.bibliographic": query,
        "rows": str(max(1, min(limit, 20))),
        "select": "DOI,title,author,issued,abstract,container-title,URL,is-referenced-by-count,type",
    }
    headers = {}
    if settings.openalex_mailto:
        headers["User-Agent"] = f"{USER_AGENT} mailto:{settings.openalex_mailto}"
    with httpx.Client(
        timeout=settings.literature_timeout_seconds,
        headers={"Accept": "application/json", **headers},
        follow_redirects=True,
    ) as client:
        response = client.get("https://api.crossref.org/works", params=params)
        response.raise_for_status()
        data = response.json()

    items = ((data.get("message") or {}).get("items") or [])[:limit]
    papers: list[dict[str, Any]] = []
    for item in items:
        title = (item.get("title") or [""])[0]
        issued = ((item.get("issued") or {}).get("date-parts") or [[None]])[0][0]
        author_names = []
        for author in item.get("author") or []:
            name = " ".join(
                part for part in [author.get("given"), author.get("family")] if part
            ).strip()
            if name:
                author_names.append(name)
        papers.append(
            {
                "title": clean_text(title),
                "authors": _authors_from_list(author_names),
                "publication_year": issued,
                "doi": normalize_doi(item.get("DOI")),
                "source_url": item.get("URL")
                or (
                    f"https://doi.org/{item.get('DOI')}" if item.get("DOI") else None
                ),
                "abstract": clean_text(item.get("abstract")),
                "source_api": "crossref",
                "external_id": item.get("DOI"),
                "cited_by_count": item.get("is-referenced-by-count"),
                "publication_type": item.get("type"),
            }
        )
    return papers


# ------------------------------------------------------------------ classification
def classify_study_type(paper: dict[str, Any]) -> str:
    blob = f"{paper.get('title', '')} {paper.get('abstract', '')} {paper.get('publication_type', '')}".lower()
    for kind, terms in STUDY_TYPE_KEYWORDS.items():
        if any(t in blob for t in terms):
            if kind == "meta_analysis":
                return "meta-analysis"
            if kind == "systematic_review":
                return "systematic review"
            if kind == "empirical":
                return "empirical"
            if kind == "theoretical":
                return "theoretical"
    return "unclassified"


def classify_relevance(paper: dict[str, Any], query_terms: set[str]) -> str:
    title_overlap = _lexical_overlap(query_terms, paper.get("title", ""))
    abstract_overlap = _lexical_overlap(query_terms, paper.get("abstract", "")) if paper.get("abstract") else 0.0
    score = max(title_overlap, abstract_overlap)
    has_abstract = bool(paper.get("abstract"))
    if score >= 0.35 and has_abstract:
        return "highly relevant"
    if score >= 0.18:
        return "moderately relevant"
    if score > 0:
        return "weakly relevant"
    return "irrelevant"


def relevance_reason(paper: dict[str, Any], query_terms: set[str], tier: str) -> str:
    title_overlap = _lexical_overlap(query_terms, paper.get("title", ""))
    abstract_overlap = _lexical_overlap(query_terms, paper.get("abstract", "")) if paper.get("abstract") else 0.0
    parts = [f"title overlap {title_overlap:.2f}"]
    if paper.get("abstract"):
        parts.append(f"abstract overlap {abstract_overlap:.2f}")
    else:
        parts.append("abstract unavailable")
    parts.append(f"study type: {classify_study_type(paper)}")
    return f"{tier} ({'; '.join(parts)})"


# ------------------------------------------------------------------ aggregation
def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (title or "").lower())[:120]


def _dedup_key(paper: dict[str, Any]) -> str:
    return normalize_doi(paper.get("doi")) or _title_key(paper.get("title", ""))


def search_literature(
    query: str,
    limit: int | None = None,
    settings: Settings | None = None,
    queries: list[str] | None = None,
) -> dict[str, Any]:
    """Query all three providers concurrently, deduplicate and rank the results.

    When ``queries`` is provided, each query is run against all providers and the
    results are merged (deduplicated by DOI / normalised title).
    """
    settings = settings or get_settings()
    limit = limit or settings.literature_max_results
    if not queries:
        queries = [query]
    queries = [q for q in queries if q and q.strip()]
    if not queries:
        queries = [query]

    query_terms = keywords(" ".join(queries))
    providers = {
        "openalex": fetch_openalex,
        "semantic_scholar": fetch_semantic_scholar,
        "crossref": fetch_crossref,
    }

    sources: dict[str, dict[str, Any]] = {}
    collected: list[dict[str, Any]] = []

    # Run every (query, provider) combination with bounded concurrency.
    tasks: list[tuple[str, str]] = []
    for q in queries:
        for name in providers:
            tasks.append((q, name))

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {
            pool.submit(providers[name], q, max(3, limit // len(queries) if len(queries) > 1 else limit), settings): (q, name)
            for q, name in tasks
        }
        for future in as_completed(futures):
            q, name = futures[future]
            source_key = f"{name}"
            try:
                papers = future.result()
                sources.setdefault(source_key, {"status": "ok", "count": 0, "error": None})
                sources[source_key]["count"] += len(papers)
                collected.extend(papers)
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code if exc.response is not None else None
                message = f"HTTP {status_code}" if status_code else "HTTP error"
                sources.setdefault(source_key, {"status": "unavailable", "count": 0, "error": None})
                if sources[source_key]["status"] != "ok":
                    sources[source_key] = {"status": "unavailable", "count": 0, "error": message}
                logger.warning("Literature source %s unavailable: %s", name, message)
            except Exception as exc:  # noqa: BLE001 - network failures are expected
                sources.setdefault(source_key, {"status": "unavailable", "count": 0, "error": None})
                if sources[source_key]["status"] != "ok":
                    sources[source_key] = {"status": "unavailable", "count": 0, "error": exc.__class__.__name__}
                logger.warning("Literature source %s failed: %s", name, exc)

    deduped: dict[str, dict[str, Any]] = {}
    for paper in collected:
        if not paper.get("title"):
            continue
        paper["abstract"] = clean_text(paper.get("abstract"))
        paper["relevance"] = _lexical_overlap(
            query_terms, f"{paper.get('title', '')} {paper.get('abstract', '')}"
        )
        paper["has_abstract"] = bool(paper.get("abstract"))
        values = [paper.get("cited_by_count") or 0, paper.get("publication_year") or 0]
        paper["ranking_score"] = round(
            paper["relevance"] * 2.0
            + paper["has_abstract"] * 0.15
            + min(values[0], 5000) / 5000 * 0.3
            + (min(max(values[1] - 1990, 0), 40) / 40) * 0.2,
            4,
        )
        paper["study_type"] = classify_study_type(paper)
        tier = classify_relevance(paper, query_terms)
        paper["relevance_tier"] = tier
        paper["relevance_reason"] = relevance_reason(paper, query_terms, tier)

        key = _dedup_key(paper)
        if key in deduped:
            existing = deduped[key]
            existing.setdefault("also_indexed_in", [])
            if paper["source_api"] not in existing["also_indexed_in"]:
                existing["also_indexed_in"].append(paper["source_api"])
            if not existing.get("abstract") and paper.get("abstract"):
                existing["abstract"] = paper["abstract"]
                existing["has_abstract"] = True
            existing["relevance"] = max(existing["relevance"], paper["relevance"])
            existing["ranking_score"] = max(existing["ranking_score"], paper["ranking_score"])
            # upgrade tier if any instance is more relevant
            tier_rank = {"irrelevant": 0, "weakly relevant": 1, "moderately relevant": 2, "highly relevant": 3}
            if tier_rank.get(paper["relevance_tier"], 0) > tier_rank.get(existing["relevance_tier"], 0):
                existing["relevance_tier"] = paper["relevance_tier"]
                existing["relevance_reason"] = paper["relevance_reason"]
            continue
        paper["also_indexed_in"] = []
        deduped[key] = paper

    papers = sorted(deduped.values(), key=lambda p: p["ranking_score"], reverse=True)[:limit]
    available = [name for name, info in sources.items() if info.get("status") == "ok"]

    # Evidence contribution: only highly/moderately relevant papers.
    primary = [p for p in papers if p.get("relevance_tier") in ("highly relevant", "moderately relevant")]

    return {
        "query": query,
        "queries": queries,
        "papers": papers,
        "primary_papers": primary,
        "sources": sources,
        "sources_available": available,
        "sources_attempted": list(sources.keys()),
        "total_retrieved": len(collected),
        "total_after_deduplication": len(papers),
        "relevance_summary": {
            "highly_relevant": sum(1 for p in papers if p.get("relevance_tier") == "highly relevant"),
            "moderately_relevant": sum(1 for p in papers if p.get("relevance_tier") == "moderately relevant"),
            "weakly_relevant": sum(1 for p in papers if p.get("relevance_tier") == "weakly relevant"),
            "irrelevant": sum(1 for p in papers if p.get("relevance_tier") == "irrelevant"),
        },
        "retrieved_at": None,
        "note": None
        if papers
        else "No live source returned usable records; the literature basis is unavailable.",
    }
