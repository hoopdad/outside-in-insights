"""Tests for Trusted Site Scout MAF workflow, anti-AI-slop/plagiarism guardrails, and Web IQ tools."""

from __future__ import annotations

import pytest
from test_doubles import make_decision_client, make_test_llm

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import CrawlItem
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.helpers.web_crawler import FetchedPage, WebCrawler
from outside_in_agents.trusted_site_scout_workflow import run_trusted_site_scout


class _CandidateMockCrawler(WebCrawler):
    def __init__(self, pages: dict[str, FetchedPage]) -> None:
        super().__init__(resolve_dns=False)
        self._pages = pages

    async def fetch_page(self, url: str) -> FetchedPage:
        if url not in self._pages:
            raise KeyError(f"Unexpected URL {url}")
        return self._pages[url]


@pytest.mark.asyncio
async def test_trusted_site_scout_rejects_slop_and_plagiarism_but_suggests_legitimate_site(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    existing_articles = await seeded_storage.list_articles()
    copied_text = existing_articles[0].two_paragraphs + "\n\n" + existing_articles[0].two_pages[:1200]

    slop_url = "https://ai-slop-mill.example.net/insurance-tips"
    plag_url = "https://copycat-syndicate.example.net/repost"
    legit_url = "https://ibhs-research.example.org/wildfire-science"

    await seeded_storage.save_crawl_item(
        CrawlItem(
            id="crawl-outbound-test-001",
            site_id="site-swissre",
            site_name="Swiss Re Institute",
            url="https://www.swissre.com/institute/research/links-digest.html",
            title="Industry Research Digest",
            published_at="2026-12-10T10:00:00Z",
            crawled_at="2026-12-10T10:05:00Z",
            summary="Roundup of outbound insurance risk publications.",
            full_text="Roundup of insurance risk publications covering wildfire, hail, and underwriting science.",
            outbound_links=[slop_url, plag_url, legit_url],
            processed_by_researcher=True,
        )
    )

    crawler = _CandidateMockCrawler(
        {
            slop_url: FetchedPage(
                url=slop_url,
                final_url=slop_url,
                status_code=200,
                title="Unlock Insurance Synergy Today",
                summary="In today's fast-paced world, delve into the realm of insurance.",
                text=(
                    "In today's fast-paced world, we delve into the realm of insurance to unlock the full potential of "
                    "modern risk. It is a game-changer for businesses everywhere to harness the power of synergy and "
                    "revolutionize the landscape. Seamlessly leverage cutting-edge tools in this tapestry of innovation. "
                    "In conclusion, it is clear that this is a testament to the transformative future."
                ),
            ),
            plag_url: FetchedPage(
                url=plag_url,
                final_url=plag_url,
                status_code=200,
                title="Reposted NAIC AI Governance Article",
                summary="Verbatim copy of existing corpus text.",
                text=copied_text,
            ),
            legit_url: FetchedPage(
                url=legit_url,
                final_url=legit_url,
                status_code=200,
                title="IBHS Wildfire & Hail Building Science Institute",
                summary="Full-scale laboratory testing of residential roof hail resilience and ember-resistant wildfire mitigation.",
                text=(
                    "Laboratory wind-tunnel and ember-shower tests conducted in 2025 and 2026 demonstrate that Class A "
                    "impact-resistant roofing, metal gutter guards, and five-foot non-combustible perimeter zones cut "
                    "residential wildfire ignition probabilities by 45% across western U.S. homeowners insurance portfolios. "
                    "Actuarial pricing teams and state regulators increasingly reference these empirical mitigation benchmarks "
                    "when evaluating catastrophe reinsurance retentions and homeowners underwriting credits."
                ),
            ),
        }
    )

    llm, chat = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_trusted_site_scout(
        test_settings,
        seeded_storage,
        llm=llm,
        decision_client=decision,
        crawler=crawler,
    )

    assert run.status == "succeeded"
    assert run.evaluation is not None and run.evaluation.passed is True
    assert run.artifacts_created == 1
    assert await seeded_storage.read_artifact(run.details["draft_path"]) is not None
    assert await seeded_storage.read_artifact(run.details["eval_path"]) is not None

    tool_names = [name for name, _ in chat.tool_calls_made]
    assert "read_storage_artifact" in tool_names
    assert "write_storage_artifact" in tool_names

    suggested = await seeded_storage.list_sites(status="suggested")
    suggested_domains = {s.domain for s in suggested}
    assert "ibhs-research.example.org" in suggested_domains
    assert "ai-slop-mill.example.net" not in suggested_domains
    assert "copycat-syndicate.example.net" not in suggested_domains

    legit_site = next(s for s in suggested if s.domain == "ibhs-research.example.org")
    assert legit_site.in_web_iq is False
    assert legit_site.ai_slop_risk == "low"
    assert legit_site.plagiarism_risk == "low"
    assert legit_site.goal_relevance_score >= 70
    assert legit_site.discovered_from == "Swiss Re Institute"

    rejected = run.details["rejected_candidates"]
    rejected_by_domain = {r["domain"]: r for r in rejected}
    assert rejected_by_domain["ai-slop-mill.example.net"]["ai_slop_risk"] == "high"
    assert rejected_by_domain["copycat-syndicate.example.net"]["plagiarism_risk"] == "high"
