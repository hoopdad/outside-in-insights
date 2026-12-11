"""Microsoft Agent Framework (`@tool`) Web IQ and safe-crawler tool factories.

Bound EXCLUSIVELY to `NewsScoutAgent` and `TrustedSiteScoutAgent`.
NEVER imported or bound by `ResearchAuthorAgent` (which is strictly offline).
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from agent_framework import FunctionTool, tool

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.site_trust import evaluate_site_auto_approval
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.web_crawler import (
    UnsafeUrlError,
    WebCrawler,
    assess_candidate_quality,
    validate_public_url,
)


@dataclass(frozen=True, slots=True)
class WebIQToolSet:
    """Scoped set of MAF `FunctionTool` instances for Web IQ and public web inspection."""

    search_web_iq: FunctionTool
    extras: tuple[FunctionTool, ...] = ()

    def as_list(self) -> list[FunctionTool]:
        return [self.search_web_iq, *self.extras]


def build_news_scout_web_tools(
    foundry_iq: FoundryIQClient,
    crawler: WebCrawler | None,
    settings: Settings,
) -> WebIQToolSet:
    """Build Web IQ + SSRF-guarded crawler tools for `NewsScoutAgent`."""

    @tool(
        name="search_web_iq",
        description="Query Microsoft Web IQ over Private Link for fresh updates from trusted public domains.",
    )
    async def search_web_iq(query: str, domain: str = "", top: int = 3) -> str:
        domains = [domain] if domain.strip() else None
        hits = await foundry_iq.retrieve_from_web_iq(query=query, allowed_domains=domains, top=top)
        return json.dumps(hits, ensure_ascii=False)

    @tool(
        name="fetch_trusted_site_page",
        description="Fetch a trusted public webpage directly when allow_direct_internet is enabled.",
    )
    async def fetch_trusted_site_page(url: str) -> str:
        if not settings.allow_direct_internet or crawler is None:
            return json.dumps(
                {
                    "ok": False,
                    "error": "Direct internet fetch is disabled (allow_direct_internet=false); use search_web_iq.",
                }
            )
        page = await crawler.fetch_page(url)
        return json.dumps(
            {
                "ok": True,
                "url": page.url,
                "final_url": page.final_url,
                "title": page.title,
                "summary": page.summary,
                "text": page.text[:4000],
                "published_at": page.published_at,
                "outbound_links": page.outbound_links,
            },
            ensure_ascii=False,
        )

    return WebIQToolSet(search_web_iq=search_web_iq, extras=(fetch_trusted_site_page,))


def build_trusted_site_scout_web_tools(
    foundry_iq: FoundryIQClient,
    crawler: WebCrawler | None,
    storage: StorageRepository,
    settings: Settings,
) -> WebIQToolSet:
    """Build Web IQ + candidate-site vetting tools for `TrustedSiteScoutAgent`."""

    @tool(
        name="search_web_iq",
        description="Query Microsoft Web IQ for public domain background and candidate site context.",
    )
    async def search_web_iq(query: str, domain: str = "", top: int = 3) -> str:
        domains = [domain] if domain.strip() else None
        hits = await foundry_iq.retrieve_from_web_iq(query=query, allowed_domains=domains, top=top)
        return json.dumps(hits, ensure_ascii=False)

    @tool(
        name="inspect_candidate_site",
        description="Fetch and assess a candidate public website for goal relevance, AI-slop risk, and plagiarism.",
    )
    async def inspect_candidate_site(url: str) -> str:
        try:
            safe_url = validate_public_url(url, resolve_dns=False)
        except UnsafeUrlError as exc:
            return json.dumps({"ok": False, "error": str(exc)})

        page_title = ""
        page_summary = ""
        page_text = ""

        if settings.allow_direct_internet and crawler is not None:
            try:
                fetched = await crawler.fetch_page(safe_url)
                page_title = fetched.title
                page_summary = fetched.summary
                page_text = fetched.text
            except Exception as exc:
                return json.dumps({"ok": False, "error": f"Unreachable during candidate vetting: {exc}"})
        elif foundry_iq.is_live_azure:
            hits = await foundry_iq.retrieve_from_web_iq(query=safe_url, top=2)
            if not hits:
                return json.dumps({"ok": False, "error": "No Web IQ content available for candidate URL."})
            page_title = str(hits[0].get("title") or safe_url)
            page_summary = str(hits[0].get("snippet") or "")
            page_text = "\n\n".join(str(h.get("content") or h.get("snippet") or "") for h in hits)
        else:
            return json.dumps(
                {
                    "ok": False,
                    "error": "Direct internet is disabled and Azure Web IQ is not configured.",
                }
            )

        goals = await storage.get_goals()
        crawl_items = await storage.list_crawl_items()
        articles = await storage.list_articles()
        corpus = [
            *(c.full_text for c in crawl_items if c.full_text),
            *(f"{a.two_paragraphs}\n{a.two_pages}" for a in articles),
        ]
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
