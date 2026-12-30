"""Tests for Trusted Site Scout MAF workflow, anti-AI-slop/plagiarism guardrails, and Web IQ tools."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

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
        self.fetched_urls: list[str] = []

    async def fetch_page(self, url: str) -> FetchedPage:
        self.fetched_urls.append(url)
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
        max_candidates=10,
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


@pytest.mark.asyncio
async def test_trusted_site_scout_default_max_one_candidate_cooldown_and_clean_idle(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()
        test_settings.site_scout_candidate_cooldown_hours = 24

        slop_url = "https://slop-first.example.net/spam"
        first_legit_url = "https://older-research.example.org/wildfire-study"
        second_legit_url = "https://newer-research.example.org/hail-study"

        # Older crawl discovered slop + first_legit; newer crawl discovered second_legit.
        await repo.save_crawl_item(
            CrawlItem(
                id="crawl-older-001",
                site_id="site-swissre",
                site_name="Swiss Re Institute",
                url="https://www.swissre.com/institute/research/older.html",
                title="Older Catastrophe Roundup",
                published_at="2026-12-08T10:00:00Z",
                crawled_at="2026-12-08T10:05:00Z",
                summary="Older outbound links.",
                full_text="Catastrophe underwriting digest.",
                outbound_links=[slop_url, first_legit_url],
                processed_by_researcher=True,
            )
        )
        await repo.save_crawl_item(
            CrawlItem(
                id="crawl-newer-002",
                site_id="site-iii",
                site_name="Insurance Information Institute",
                url="https://www.iii.org/article/newer",
                title="Newer Hail Roundup",
                published_at="2026-12-09T10:00:00Z",
                crawled_at="2026-12-09T10:05:00Z",
                summary="Newer outbound links.",
                full_text="Hail claims resilience digest.",
                outbound_links=[second_legit_url],
                processed_by_researcher=True,
            )
        )

        clean_text = (
            "Empirical 2026 property insurance underwriting and actuarial studies quantify how impact-resistant "
            "roofing and ember-resistant wildfire zones reduce residential loss severity and combined ratios "
            "across catastrophe-exposed states for homeowners insurers and reinsurers."
        )
        crawler = _CandidateMockCrawler(
            {
                slop_url: FetchedPage(
                    url=slop_url,
                    final_url=slop_url,
                    status_code=200,
                    title="Synergy Insurance Spam",
                    summary="In today's fast-paced world, delve into synergy.",
                    text=(
                        "In today's fast-paced world, we delve into the realm of insurance to unlock the full "
                        "potential of modern risk. It is a game-changer to harness the power of synergy and "
                        "revolutionize the landscape. In conclusion, it is clear that this is a testament to "
                        "the transformative future."
                    ),
                ),
                first_legit_url: FetchedPage(
                    url=first_legit_url,
                    final_url=first_legit_url,
                    status_code=200,
                    title="Older Building Science Lab",
                    summary="Wildfire ember mitigation testing for homeowners insurers.",
                    text=clean_text,
                ),
                second_legit_url: FetchedPage(
                    url=second_legit_url,
                    final_url=second_legit_url,
                    status_code=200,
                    title="Newer Hail Mitigation Institute",
                    summary="Hail roof resilience testing for property underwriting.",
                    text=clean_text,
                ),
            }
        )
        decision_requests: list[dict[str, Any]] = []
        llm, chat = make_test_llm(test_settings)
        decision = make_decision_client(
            test_settings,
            always_pass=True,
            recorded_requests=decision_requests,
        )
        t0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

        # Tick 1 (default max_candidates=1): inspects ONLY slop-first (oldest crawl, first link), rejects it,
        # records 24h cooldown, and skips LLM/Eval since 0 vetted candidates remain.
        run1 = await run_trusted_site_scout(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            crawler=crawler,
            now=t0,
        )
        assert run1.status == "succeeded"
        assert run1.evaluation is None
        assert run1.artifacts_created == 0
        assert run1.details["candidates_inspected"] == 1
        assert len(run1.details["rejected_candidates"]) == 1
        assert crawler.fetched_urls == [slop_url]
        assert chat.prompts_seen == []
        # Stage 1b calls Decision-1.1 once for candidate page quality vetting, while skipping EvalAgent.
        assert len(decision_requests) == 1
        assert set(decision_requests[0]["body"]["questions"]) == {
            "goal_relevant",
            "ai_slop_risk",
            "plagiarism_risk",
        }

        inspections_1 = await repo.get_candidate_inspections()
        assert "slop-first.example.net" in inspections_1
        assert inspections_1["slop-first.example.net"].cooldown_until == t0 + timedelta(hours=24)

        # Tick 2 (+1 min, using max_items=1 alias): skips slop-first (in cooldown!) and inspects ONLY first_legit_url.
        run2 = await run_trusted_site_scout(
            test_settings,
            repo,
            max_items=1,
            llm=llm,
            decision_client=decision,
            crawler=crawler,
            now=t0 + timedelta(minutes=1),
        )
        assert run2.status == "succeeded"
        assert run2.evaluation is not None and run2.evaluation.passed is True
        assert run2.artifacts_created == 1
        assert run2.details["candidates_inspected"] == 1
        assert crawler.fetched_urls == [slop_url, first_legit_url]

        # Tick 3 (+2 min): inspects ONLY second_legit_url.
        run3 = await run_trusted_site_scout(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            crawler=crawler,
            now=t0 + timedelta(minutes=2),
        )
        assert run3.status == "succeeded"
        assert run3.artifacts_created == 1
        assert crawler.fetched_urls == [slop_url, first_legit_url, second_legit_url]

        # Tick 4 (+3 min): 0 eligible candidates (slop-first in cooldown, legit domains already saved) -> clean idle!
        prompts_before = len(chat.prompts_seen)
        evals_before = len(decision_requests)
        fetches_before = len(crawler.fetched_urls)

        run4 = await run_trusted_site_scout(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            crawler=crawler,
            now=t0 + timedelta(minutes=3),
        )
        assert run4.status == "succeeded"
        assert run4.evaluation is None
        assert run4.artifacts_created == 0
        assert run4.details["idle"] is True
        assert run4.details["nothing_to_do"] is True
        assert run4.details["candidates_inspected"] == 0
        assert run4.summary == "No candidate sites to evaluate (idle)"
        assert len(chat.prompts_seen) == prompts_before
        assert len(decision_requests) == evals_before
        assert len(crawler.fetched_urls) == fetches_before

        # Tick 5 (+25h): cooldown expired -> slop-first is eligible again (and force=True also bypasses cooldown).
        run5 = await run_trusted_site_scout(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            crawler=crawler,
            now=t0 + timedelta(hours=25),
        )
        assert run5.status == "succeeded"
        assert run5.details["candidates_inspected"] == 1
        assert crawler.fetched_urls[-1] == slop_url
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_trusted_site_scout_single_flight_lease_skips_when_held(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()
        t0 = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)
        assert await repo.acquire_workflow_lease("trusted_site_scout", "run-scout-other", 300, now=t0) is True

        decision_requests: list[dict[str, Any]] = []
        llm, chat = make_test_llm(test_settings)
        decision = make_decision_client(
            test_settings,
            always_pass=True,
            recorded_requests=decision_requests,
        )
        crawler = _CandidateMockCrawler({})

        skipped = await run_trusted_site_scout(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            crawler=crawler,
            now=t0 + timedelta(seconds=30),
        )
        assert skipped.status == "succeeded"
        assert skipped.evaluation is None
        assert skipped.details["skipped"] is True
        assert skipped.details["reason"] == "lease_held"
        assert skipped.details["idle"] is True
        assert crawler.fetched_urls == []
        assert chat.prompts_seen == []
        assert decision_requests == []

        # Original lease remains held until released.
        active = await repo.list_active_leases(now=t0 + timedelta(seconds=45))
        assert len(active) == 1 and active[0].owner_run_id == "run-scout-other"
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_trusted_site_scout_records_eval_trend_on_active_run_only(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()
        llm, _chat = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True)
        t0 = datetime(2026, 12, 10, 16, 0, tzinfo=UTC)

        # Idle run with zero crawl items must NOT record an eval trend outcome.
        idle_run = await run_trusted_site_scout(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            crawler=_CandidateMockCrawler({}),
            now=t0,
        )
        assert idle_run.details["idle"] is True
        assert (await repo.get_eval_trend_state("trusted_site_scout")).total_runs_recorded == 0

        # Active run inspects 1 clean candidate, passes Decision 1.1, and records 1 eval trend outcome.
        candidate_url = "https://actuarial-lab.example.org/reserving"
        await repo.save_crawl_item(
            CrawlItem(
                id="crawl-trend-001",
                site_id="site-iii",
                site_name="Insurance Information Institute",
                url="https://www.iii.org/article/trend-test",
                title="Reserving Roundup",
                published_at="2026-12-10T10:00:00Z",
                crawled_at="2026-12-10T10:05:00Z",
                summary="Actuarial reserving roundup.",
                full_text="Property insurance underwriting and reserving.",
                outbound_links=[candidate_url],
                processed_by_researcher=True,
            )
        )
        crawler = _CandidateMockCrawler(
            {
                candidate_url: FetchedPage(
                    url=candidate_url,
                    final_url=candidate_url,
                    status_code=200,
                    title="Actuarial Reserving Lab",
                    summary="Independent actuarial reserving benchmarks for property insurers.",
                    text=(
                        "Peer-reviewed 2026 insurance underwriting, catastrophe reinsurance, and actuarial "
                        "reserving analysis evaluates how Class A impact-resistant roofing, wildfire perimeter "
                        "mitigation, and updated retention schedules cut homeowners claims severity by 32% "
                        "and stabilize policyholder combined ratios across regulated property markets."
                    ),
                )
            }
        )
        active_run = await run_trusted_site_scout(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            crawler=crawler,
            now=t0 + timedelta(minutes=5),
        )
        assert active_run.status == "succeeded"
        assert active_run.artifacts_created == 1
        assert active_run.details["eval_trend"]["recorded"] is True

        trend = await repo.get_eval_trend_state("trusted_site_scout")
        assert trend.total_runs_recorded == 1
        assert trend.recent_runs[0].workflow_name == "trusted_site_scout"
        assert trend.recent_runs[0].passed is True
    finally:
        await repo.close()
