"""Microsoft Agent Framework (`@tool`) Web IQ (`web_search`) and safe-crawler tool factories.

Bound EXCLUSIVELY to `NewsScoutAgent` and `TrustedSiteScoutAgent`.
NEVER imported or bound by `ResearchAuthorAgent` (which is strictly offline).

Web IQ runs via Microsoft Foundry Responses API ``web_search`` (``WebSearchClient``),
retiring the legacy Azure AI Search ``outside-in-web-iq`` / ``outside-in-web-kb`` path.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime

from agent_framework import FunctionTool, tool

from outside_in_agents.helpers.citation_validator import canonicalize_host
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.site_trust import evaluate_site_auto_approval
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.helpers.web_crawler import (
    UnsafeUrlError,
    WebCrawler,
    assess_candidate_quality,
    assess_candidate_quality_with_decision,
    validate_public_url,
)
from outside_in_agents.helpers.web_search_client import WebSearchClient


@dataclass(frozen=True, slots=True)
class WebIQToolSet:
    """Scoped set of MAF `FunctionTool` instances for Foundry Web IQ (`web_search`) inspection."""

    search_web_iq: FunctionTool
    extras: tuple[FunctionTool, ...] = ()

    def as_list(self) -> list[FunctionTool]:
        return [self.search_web_iq, *self.extras]


def _parse_iso_utc(raw: str | None) -> datetime:
    cleaned = (raw or "").strip()
    if not cleaned:
        return datetime.now(UTC)
    parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def build_news_scout_web_tools(
    web_search_client: WebSearchClient,
    settings: Settings,
) -> WebIQToolSet:
    """Build Foundry Responses API Web IQ (`web_search`) tools for `NewsScoutAgent`."""

    @tool(
        name="search_web_iq",
        description=(
            "Query Microsoft Web IQ via Foundry Responses API `web_search` scoped to a trusted domain "
            "or topic."
        ),
    )
    async def search_web_iq(query: str, domain: str = "", top: int = 5) -> str:
        target_domain = canonicalize_host(domain) if domain.strip() else ""
        if target_domain:
            report = await web_search_client.inspect_candidate_domain(
                domain=target_domain,
                owner_context=query,
                language="en",
            )
            hits = [
                {
                    "url": cit["url"],
                    "title": cit.get("title") or report.get("title") or target_domain,
                    "snippet": report.get("summary") or "",
                    "content": report.get("output_text") or "",
                }
                for cit in (report.get("cited_urls") or [])[: max(1, top)]
            ]
            return json.dumps(hits, ensure_ascii=False)
        return json.dumps([], ensure_ascii=False)

    @tool(
        name="sweep_facet_web_search",
        description=(
            "Execute a daily Web IQ (`web_search`) facet sweep across all trusted allowed_domains "
            "(chunked at <= 100) with deterministic citation and trusted-domain guardrails."
        ),
    )
    async def sweep_facet_web_search(
        facet: str,
        owner_context: str,
        language: str,
        trusted_domains_json: str,
        domain_to_site_id_json: str,
        window_start_iso: str,
        sweep_run_id: str,
        addendums_json: str = "[]",
        revision_feedback: str = "",
        now_iso: str = "",
    ) -> str:
        trusted_domains = json.loads(trusted_domains_json) if trusted_domains_json else []
        domain_to_site_id = json.loads(domain_to_site_id_json) if domain_to_site_id_json else {}
        addendums = json.loads(addendums_json) if addendums_json else []
        window_start = _parse_iso_utc(window_start_iso)
        now_dt = _parse_iso_utc(now_iso) if now_iso else datetime.now(UTC)

        result = await web_search_client.sweep_facet(
            facet=facet,
            owner_context=owner_context,
            language=language,
            trusted_domains=trusted_domains,
            domain_to_site_id=domain_to_site_id,
            window_start=window_start,
            sweep_run_id=sweep_run_id,
            addendums=addendums,
            revision_feedback=revision_feedback.strip() or None,
            now=now_dt,
        )
        return json.dumps(
            {
                "evidence": [ev.model_dump(mode="json") for ev in result.evidence],
                "dropped_uncited_count": result.dropped_uncited_count,
                "dropped_untrusted_count": result.dropped_untrusted_count,
                "web_search_requests": result.web_search_requests,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "reasoning_tokens": result.reasoning_tokens,
                "domain_chunks": result.domain_chunks,
                "search_queries": result.search_queries,
                "consulted_sources": result.consulted_sources,
                "development_hints": result.development_hints,
                "raw_citations": result.raw_citations,
                "allowed_domains": result.allowed_domains,
            },
            ensure_ascii=False,
        )

    @tool(
        name="run_open_companion_web_search",
        description=(
            "Run one unrestricted open companion `web_search` to surface non-trusted candidate domains "
            "for Trusted Source Scout (NEVER written to the Evidence Ledger)."
        ),
    )
    async def run_open_companion_web_search(
        facet: str,
        development_hints_json: str,
        owner_context: str,
        trusted_domains_json: str,
        excluded_domains_json: str,
        window_start_iso: str,
        sweep_run_id: str,
        now_iso: str = "",
    ) -> str:
        hints = json.loads(development_hints_json) if development_hints_json else []
        trusted_domains = json.loads(trusted_domains_json) if trusted_domains_json else []
        excluded_domains = json.loads(excluded_domains_json) if excluded_domains_json else []
        window_start = _parse_iso_utc(window_start_iso)
        now_dt = _parse_iso_utc(now_iso) if now_iso else datetime.now(UTC)

        result = await web_search_client.run_open_companion_search(
            facet=facet,
            development_hints=hints,
            owner_context=owner_context,
            trusted_domains=trusted_domains,
            excluded_domains=excluded_domains,
            window_start=window_start,
            sweep_run_id=sweep_run_id,
            now=now_dt,
        )
        return json.dumps(
            {
                "candidates": [c.model_dump(mode="json") for c in result.candidates],
                "web_search_requests": result.web_search_requests,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "reasoning_tokens": result.reasoning_tokens,
                "search_queries": result.search_queries,
                "consulted_sources": result.consulted_sources,
            },
            ensure_ascii=False,
        )

    _ = settings  # Kept on signature for symmetry across tool builders.
    return WebIQToolSet(
        search_web_iq=search_web_iq,
        extras=(sweep_facet_web_search, run_open_companion_web_search),
    )


def build_trusted_site_scout_web_tools(
    web_search_client: WebSearchClient | None,
    crawler: WebCrawler | None,
    storage: StorageRepository,
    settings: Settings,
    decision_client: SystemOneDecisionClient | None = None,
) -> WebIQToolSet:
    """Build Web IQ (`web_search`) + candidate-site vetting tools for `TrustedSiteScoutAgent`."""

    @tool(
        name="search_web_iq",
        description=(
            "Query Microsoft Web IQ via Foundry Responses API `web_search` for public domain "
            "background, regulatory filings, and candidate site context."
        ),
    )
    async def search_web_iq(query: str, domain: str = "", top: int = 3) -> str:
        if web_search_client is None:
            return json.dumps([], ensure_ascii=False)
        target_domain = canonicalize_host(domain) if domain.strip() else "sec.gov"
        if not target_domain:
            return json.dumps([], ensure_ascii=False)
        goals = await storage.get_goals()
        report = await web_search_client.inspect_candidate_domain(
            domain=target_domain,
            owner_context=f"{goals.owner_name} — {goals.industry_focus}. Query: {query}",
            language=goals.language,
        )
        cited = list(report.get("cited_urls") or [])[: max(1, top)]
        hits = [
            {
                "url": cit["url"],
                "title": cit.get("title") or report.get("title") or target_domain,
                "snippet": report.get("summary") or "",
                "content": report.get("output_text") or report.get("excerpt") or "",
            }
            for cit in cited
        ]
        return json.dumps(hits, ensure_ascii=False)

    @tool(
        name="inspect_candidate_site",
        description=(
            "Inspect and assess a candidate public website for goal relevance, AI-slop risk, "
            "and plagiarism via Web IQ (`web_search`) or safe crawler."
        ),
    )
    async def inspect_candidate_site(url: str) -> str:
        try:
            safe_url = validate_public_url(url, resolve_dns=False)
        except UnsafeUrlError as exc:
            return json.dumps({"ok": False, "error": str(exc)})

        goals = await storage.get_goals()
        page_title = ""
        page_summary = ""
        page_text = ""
        page_published_at: str | None = None

        if crawler is not None and settings.allow_direct_internet:
            try:
                fetched = await crawler.fetch_page(safe_url)
                page_title = fetched.title
                page_summary = fetched.summary
                page_text = fetched.text
                page_published_at = fetched.published_at
            except Exception as exc:
                return json.dumps({"ok": False, "error": f"Unreachable during candidate vetting: {exc}"})
        elif web_search_client is not None:
            domain = canonicalize_host(safe_url)
            try:
                report = await web_search_client.inspect_candidate_domain(
                    domain=domain,
                    owner_context=f"{goals.owner_name} — {goals.industry_focus}",
                    language=goals.language,
                )
            except Exception as exc:
                return json.dumps({"ok": False, "error": f"Web IQ domain inspection failed: {exc}"})
            if not report.get("ok"):
                return json.dumps({"ok": False, "error": "No Web IQ content available for candidate domain."})
            page_title = str(report.get("title") or domain)
            page_summary = str(report.get("summary") or "")
            page_text = "\n\n".join(
                part
                for part in (
                    str(report.get("summary") or "").strip(),
                    str(report.get("excerpt") or "").strip(),
                    str(report.get("output_text") or "").strip(),
                )
                if part
            )
        else:
            return json.dumps(
                {
                    "ok": False,
                    "error": "Direct internet is disabled and WebSearchClient is not configured.",
                }
            )

        crawl_items = await storage.list_crawl_items()
        articles = await storage.list_articles()
        evidence = await storage.list_evidence(limit=200)
        corpus = [
            *(c.full_text for c in crawl_items if c.full_text),
            *(f"{a.two_paragraphs}\n{a.two_pages}" for a in articles),
            *(f"{e.claim} {e.quote}" for e in evidence),
        ]
        if decision_client is not None:
            quality = await assess_candidate_quality_with_decision(
                page_text,
                corpus,
                decision_client=decision_client,
                goals=goals,
                title=page_title,
                summary=page_summary,
                published_at=page_published_at,
            )
        else:
            quality = assess_candidate_quality(page_text, corpus, goals=goals)
        return json.dumps(
            {
                "ok": True,
                "url": safe_url,
                "title": page_title,
                "summary": page_summary,
                "excerpt": page_text[:2500],
                "goal_relevance_score": quality.goal_relevance_score,
                "ai_slop_risk": quality.ai_slop_risk,
                "plagiarism_risk": quality.plagiarism_risk,
                "rationale": quality.rationale,
            },
            ensure_ascii=False,
        )

    web_tool_holder: dict[str, WebIQToolSet] = {}

    @tool(
        name="verify_site_auto_approval",
        description=(
            "Check whether a candidate public site qualifies for automatic Trusted Site approval "
            "via .gov domain verification, Fortune 500 TLS-cert vs .gov corporate filing match, "
            "or a trusted parent site's trust_linked_sites setting."
        ),
    )
    async def verify_site_auto_approval(url: str, parent_site_id: str = "") -> str:
        existing_sites = await storage.list_sites()
        cleaned_parent_id = parent_site_id.strip()
        parent = (
            next((site for site in existing_sites if site.id == cleaned_parent_id), None)
            if cleaned_parent_id
            else None
        )
        check = await evaluate_site_auto_approval(
            url,
            parent_site=parent,
            settings=settings,
            web_tools=web_tool_holder.get("set"),
            existing_sites=existing_sites,
        )
        return json.dumps(
            {
                "eligible": check.eligible,
                "rule": check.rule,
                "reason": check.reason,
                "ssl_cert_org": check.ssl_cert_org,
                "gov_filing_reference": check.gov_filing_reference,
                "trusted_via_parent_site_id": check.trusted_via_parent_site_id,
                "trusted_via_parent_name": check.trusted_via_parent_name,
                "trust_depth": check.trust_depth,
            },
            ensure_ascii=False,
        )

    tool_set = WebIQToolSet(
        search_web_iq=search_web_iq,
        extras=(inspect_candidate_site, verify_site_auto_approval),
    )
    web_tool_holder["set"] = tool_set
    return tool_set
