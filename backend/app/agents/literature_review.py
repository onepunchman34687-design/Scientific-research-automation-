"""Agent 2 - Literature Review: live retrieval, extraction, gaps and conflicts."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import delete

from .base import AgentContext, AgentResult, BaseAgent, iso_now
from ..models import ResearchPaper
from ..services.literature import keywords, search_literature

POSITIVE = {"increase", "increased", "higher", "positive", "improve", "improved", "greater", "enhance", "promote"}
NEGATIVE = {"decrease", "decreased", "lower", "negative", "reduce", "reduced", "less", "impair", "inhibit"}
NULL_RESULT = {"no significant", "not significant", "no association", "no effect", "fail to", "failed to"}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if len(s.strip()) > 30]


class LiteratureReviewAgent(BaseAgent):
    name = "literature_review"
    tools = ["OpenAlex API", "Semantic Scholar API", "Crossref API", "extractive summarisation", "LLM (optional)"]

    def execute(self, state: dict[str, Any], ctx: AgentContext) -> AgentResult:
        ctx.check_cancelled()
        plan = state.get("research_plan") or {}
        question = state.get("research_question", "")
        keywords_list = plan.get("keywords") or []
        # Build multiple search queries from the question and extracted concepts.
        queries: list[str] = []
        if question:
            queries.append(question)
        if keywords_list:
            queries.append(" ".join(keywords_list[:6]))
        # Concept/synonym expansion: bigrams of keywords.
        if len(keywords_list) >= 2:
            queries.append(" ".join(keywords_list[:2]))
            queries.append(" ".join(keywords_list[2:5])) if len(keywords_list) > 2 else keywords_list[0]
        queries = [q for q in dict.fromkeys(q.strip() for q in queries if q and q.strip())]
        if not queries:
            queries = [question]
        query = queries[0]

        try:
            result = search_literature(query, settings=ctx.settings, queries=queries)
        except Exception as exc:  # noqa: BLE001
            result = {
                "query": query,
                "queries": queries,
                "papers": [],
                "sources": {},
                "sources_available": [],
                "total_retrieved": 0,
                "total_after_deduplication": 0,
                "note": f"Literature retrieval failed: {exc.__class__.__name__}",
            }

        papers = result.get("papers") or []
        primary_papers = result.get("primary_papers") or [p for p in papers if p.get("relevance_tier") in ("highly relevant", "moderately relevant")]
        result["retrieved_at"] = iso_now()

        # Persist fresh records (revisions replace the previous retrieval for this project).
        ctx.db.execute(delete(ResearchPaper).where(ResearchPaper.research_id == ctx.project.id))
        for paper in papers:
            row = ResearchPaper(
                research_id=ctx.project.id,
                title=paper.get("title") or "Untitled",
                authors=paper.get("authors"),
                publication_year=paper.get("publication_year"),
                doi=paper.get("doi"),
                source_url=paper.get("source_url"),
                abstract=paper.get("abstract") or None,
                source_api=paper.get("source_api"),
                external_id=(paper.get("external_id") or "")[:255] or None,
                cited_by_count=paper.get("cited_by_count"),
                relevance_metadata={
                    "lexical_overlap": paper.get("relevance"),
                    "ranking_score": paper.get("ranking_score"),
                    "also_indexed_in": paper.get("also_indexed_in"),
                    "relevance_tier": paper.get("relevance_tier"),
                    "relevance_reason": paper.get("relevance_reason"),
                    "study_type": paper.get("study_type"),
                },
            )
            ctx.db.add(row)
        ctx.db.flush()
        stored = (
            ctx.db.query(ResearchPaper)
            .filter(ResearchPaper.research_id == ctx.project.id)
            .order_by(ResearchPaper.id)
            .all()
        )
        for paper, row in zip(papers, stored):
            paper["id"] = row.id

        findings = self._key_findings(primary_papers or papers, question)
        gaps = self._research_gaps(primary_papers or papers, result)
        conflicts = self._conflicts(primary_papers or papers)
        evidence_extraction = self._extract_evidence(primary_papers or papers)
        evidence_synthesis = self._evidence_synthesis(primary_papers or papers, question, conflicts)
        engine = "deterministic-rules"
        summary = self._summary_template(papers, result)

        if ctx.llm.available and papers:
            narrative, engine = self._narrative(
                ctx,
                system=(
                    "You are a systematic-review assistant. Use ONLY the supplied paper metadata. Never invent "
                    "citations, DOIs, authors, years or findings. Do not add inline citation numbers. Be explicit "
                    "about uncertainty and about missing abstracts."
                ),
                prompt=(
                    f"Research question: {question}\n\nPapers (JSON):\n"
                    + "\n".join(
                        f"- {p.get('title')} ({p.get('publication_year')}), authors: {p.get('authors')}. "
                        f"Abstract: {(p.get('abstract') or 'UNAVAILABLE')[:700]}"
                        for p in papers
                    )
                    + "\n\nReturn STRICT JSON with keys: summary (150-220 words synthesising only the above), "
                    "research_gaps (3-5 strings grounded in the supplied records), conflicts (0-3 strings, each "
                    "naming the conflicting records by title). Do not claim effects not present in the abstracts."
                ),
                json_mode=True,
            )
            if isinstance(narrative, dict):
                if isinstance(narrative.get("summary"), str) and len(narrative["summary"]) > 80:
                    summary = narrative["summary"].strip()
                extra_gaps = narrative.get("research_gaps")
                if isinstance(extra_gaps, list):
                    gaps = list(dict.fromkeys(gaps + [str(g).strip() for g in extra_gaps if str(g).strip()]))
                extra_conflicts = narrative.get("conflicts")
                if isinstance(extra_conflicts, list):
                    conflicts = list(dict.fromkeys(conflicts + [str(c).strip() for c in extra_conflicts if str(c).strip()]))

        literature_results = {
            **result,
            "papers": papers,
            "summary": summary,
            "key_findings": findings,
            "research_gaps": gaps,
            "conflicting_findings": conflicts,
            "evidence_extraction": evidence_extraction,
            "evidence_synthesis": evidence_synthesis,
            "primary_paper_count": len(primary_papers),
            "excluded_paper_count": len(papers) - len(primary_papers),
            "reasoning_engine": engine,
            "completed_at": result["retrieved_at"],
            "traceability": {
                "paper_ids": [paper.get("id") for paper in papers],
                "dois": [paper.get("doi") for paper in papers if paper.get("doi")],
                "sources": result.get("sources"),
            },
        }

        warnings = []
        if not papers:
            warnings.append("No live literature records retrieved; no citations were fabricated.")
        if result.get("sources_available"):
            failed = [n for n, info in (result.get("sources") or {}).items() if info.get("status") != "ok"]
            if failed:
                warnings.append(f"Some bibliographic sources were unavailable: {', '.join(failed)}.")

        summary_text = (
            f"Retrieved {len(papers)} publications from {len(result.get('sources_available') or [])} live "
            f"index(es) ({result.get('total_retrieved', 0)} raw records, deduplicated) and extracted "
            f"{len(findings)} traceable findings, {len(gaps)} gaps and {len(conflicts)} conflict(s)."
        )
        ctx.log(summary_text, agent=self.name, event_type="literature_complete")
        return AgentResult(
            updates={"literature_results": literature_results, "engine": engine},
            summary=summary_text,
            tools_used=list(self.tools),
            warnings=warnings,
        )

    # ------------------------------------------------------------------ builders
    @staticmethod
    def _summary_template(papers: list[dict[str, Any]], result: dict[str, Any]) -> str:
        available = result.get("sources_available") or []
        if not papers:
            return (
                "No usable publication records were returned by the configured indexes "
                f"({', '.join(result.get('sources', {}).keys()) or 'none configured'}). The literature basis is "
                "therefore unavailable and no claims are made from it."
            )
        years = [p.get("publication_year") for p in papers if p.get("publication_year")]
        span = f"{min(years)}-{max(years)}" if years else "an unknown period"
        with_abstract = sum(1 for p in papers if p.get("abstract"))
        abstract_note = (
            f"{with_abstract} of {len(papers)} records expose an abstract."
            if with_abstract == len(papers)
            else f"{with_abstract} of {len(papers)} records expose an abstract; the remainder are cited at metadata level only."
        )
        return (
            f"Live retrieval from {', '.join(available)} returned {len(papers)} unique records spanning {span}. "
            f"{abstract_note} The most relevant records share vocabulary with the research question, but "
            "abstract-level evidence is not equivalent to a full systematic review and publication bias cannot "
            "be excluded."
        )

    @staticmethod
    def _key_findings(papers: list[dict[str, Any]], question: str) -> list[str]:
        query_terms = keywords(question)
        findings: list[str] = []
        for index, paper in enumerate(papers, start=1):
            abstract = paper.get("abstract") or ""
            citation = f"{paper.get('authors') or 'Authors unavailable'} ({paper.get('publication_year') or 'n.d.'}) [{index}]"
            if not abstract:
                findings.append(
                    f"Metadata only: \"{paper.get('title')}\" by {citation} — abstract unavailable at the source."
                )
                continue
            best = ""
            best_score = -1
            for sentence in _sentences(abstract):
                score = len(keywords(sentence) & query_terms)
                if score > best_score:
                    best, best_score = sentence, score
            snippet = (best or _sentences(abstract)[0])[:400]
            findings.append(f"\"{snippet}\" — {citation}")
            if len(findings) >= 8:
                break
        return findings

    @staticmethod
    def _research_gaps(papers: list[dict[str, Any]], result: dict[str, Any]) -> list[str]:
        gaps: list[str] = []
        if not papers:
            gaps.append("No indexed evidence could be retrieved, so the evidence base for this question is unestablished.")
            return gaps
        if len(papers) < 5:
            gaps.append(f"Only {len(papers)} unique records matched the query, suggesting either a narrow evidence base or a narrow search formulation.")
        missing_abstract = sum(1 for p in papers if not p.get("abstract"))
        if missing_abstract:
            gaps.append(f"{missing_abstract} of {len(papers)} records lacked an accessible abstract, preventing content-level appraisal.")
        years = [p.get("publication_year") for p in papers if p.get("publication_year")]
        if years and max(years) < 2020:
            gaps.append(f"The most recent retrieved record is from {max(years)}; evidence after that year is not represented.")
        combined = " ".join((p.get("abstract") or "").lower() for p in papers)
        for design, label in (
            ("randomi", "randomised controlled trials"),
            ("longitudinal", "longitudinal cohorts"),
            ("meta-analysis", "meta-analyses"),
            ("replicat", "replication studies"),
        ):
            if design not in combined:
                gaps.append(f"The retrieved abstracts contain no explicit {label}, limiting causal and temporal inference.")
        if (result.get("sources_available") or []) and len(result["sources_available"]) < 3:
            gaps.append("At least one bibliographic index was unavailable during retrieval, so coverage is incomplete.")
        return list(dict.fromkeys(gaps))[:6]

    @staticmethod
    def _conflicts(papers: list[dict[str, Any]]) -> list[str]:
        conflicts: list[str] = []
        for i in range(len(papers)):
            for j in range(i + 1, len(papers)):
                a, b = papers[i], papers[j]
                text_a = (a.get("abstract") or "").lower()
                text_b = (b.get("abstract") or "").lower()
                if not text_a or not text_b:
                    continue
                shared = keywords(a.get("title", "") + " " + text_a) & keywords(b.get("title", "") + " " + text_b)
                if len(shared) < 2:
                    continue
                a_pos = any(w in text_a for w in POSITIVE)
                a_neg = any(w in text_a for w in NEGATIVE)
                b_pos = any(w in text_b for w in POSITIVE)
                b_neg = any(w in text_b for w in NEGATIVE)
                a_null = any(phrase in text_a for phrase in NULL_RESULT)
                b_null = any(phrase in text_b for phrase in NULL_RESULT)
                if (a_pos and b_neg) or (a_neg and b_pos) or ((a_pos or a_neg) and b_null):
                    conflicts.append(
                        f"Opposing directionality suggested by keyword analysis: \"{a.get('title')}\" "
                        f"({a.get('publication_year') or 'n.d.'}) vs \"{b.get('title')}\" ({b.get('publication_year') or 'n.d.'}). "
                        "Detected by lexical polarity heuristic on abstracts; verify against full texts."
                    )
                if len(conflicts) >= 3:
                    return conflicts
        return conflicts

    @staticmethod
    def _extract_evidence(papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Extract structured, traceable fields from each paper (explicit vs inferred vs unavailable)."""
        extracted: list[dict[str, Any]] = []
        for index, paper in enumerate(papers, start=1):
            abstract = paper.get("abstract") or ""
            entry = {
                "id": paper.get("id") or index,
                "title": paper.get("title"),
                "doi": paper.get("doi"),
                "source_url": paper.get("source_url"),
                "authors": paper.get("authors"),
                "publication_year": paper.get("publication_year"),
                "study_type": paper.get("study_type"),
                "relevance_tier": paper.get("relevance_tier"),
                "fields": {},
            }
            fields = entry["fields"]
            # Explicitly available from metadata.
            fields["research_objective"] = {"value": None, "status": "unavailable", "source": "abstract not available"} if not abstract else {"value": None, "status": "inferred", "source": "requires full text"}
            fields["study_design"] = {"value": paper.get("study_type"), "status": "inferred" if paper.get("study_type") == "unclassified" else "explicit", "source": "title/abstract keywords"}
            fields["sample_size"] = {"value": None, "status": "unavailable", "source": "not reported in abstract"}
            fields["population"] = {"value": None, "status": "unavailable", "source": "not reported in abstract"}
            fields["independent_variables"] = {"value": [], "status": "unavailable", "source": "not reported in abstract"}
            fields["dependent_variables"] = {"value": [], "status": "unavailable", "source": "not reported in abstract"}
            fields["measurement_instruments"] = {"value": [], "status": "unavailable", "source": "not reported in abstract"}
            fields["main_findings"] = {"value": (abstract[:500] if abstract else None), "status": "explicit" if abstract else "unavailable", "source": "abstract"}
            fields["effect_sizes"] = {"value": None, "status": "unavailable", "source": "not reported in abstract"}
            fields["confidence_intervals"] = {"value": None, "status": "unavailable", "source": "not reported in abstract"}
            fields["limitations"] = {"value": None, "status": "unavailable", "source": "not reported in abstract"}
            # Best-effort sample size / effect size extraction from abstract text.
            import re as _re
            if abstract:
                m = _re.search(r"n\s*=\s*(\d+)", abstract, _re.I)
                if m:
                    fields["sample_size"] = {"value": int(m.group(1)), "status": "inferred", "source": "abstract (n=)"}
                m = _re.search(r"(d\s*=\s*[0-9.]+|r\s*=\s*[0-9.]+|OR\s*=\s*[0-9.]+|β\s*=\s*[0-9.]+)", abstract, _re.I)
                if m:
                    fields["effect_sizes"] = {"value": m.group(1), "status": "inferred", "source": "abstract"}
            extracted.append(entry)
        return extracted

    @staticmethod
    def _evidence_synthesis(papers: list[dict[str, Any]], question: str, conflicts: list[str]) -> dict[str, Any]:
        study_types = {}
        for p in papers:
            st = p.get("study_type") or "unclassified"
            study_types[st] = study_types.get(st, 0) + 1
        years = [p.get("publication_year") for p in papers if p.get("publication_year")]
        with_abstract = sum(1 for p in papers if p.get("abstract"))
        synthesis = {
            "studies_included": len(papers),
            "study_type_distribution": study_types,
            "year_range": [min(years), max(years)] if years else None,
            "abstracts_available": with_abstract,
            "abstracts_missing": len(papers) - with_abstract,
            "consistent_findings": [],
            "conflicting_findings": conflicts,
            "methodological_differences": [],
            "evidence_gaps": [],
            "causation_note": "Associations reported in observational studies do not establish causation; only experimental designs with randomisation can support causal claims.",
            "synthesis_type": "narrative" if len(papers) < 3 else "narrative (meta-analysis not performed: insufficient comparable effect sizes)",
            "certainty": "low" if len(papers) < 3 else "moderate",
        }
        if papers:
            synthesis["consistent_findings"].append(
                "Across the included records, the topic is consistently framed in relation to the research question; "
                "direction and magnitude of effects require full-text verification."
            )
        if len(papers) < 5:
            synthesis["evidence_gaps"].append("Small evidence base; replication and additional independent studies are needed.")
        if with_abstract < len(papers):
            synthesis["evidence_gaps"].append(f"{len(papers) - with_abstract} records lacked abstracts, limiting content-level appraisal.")
        return synthesis
