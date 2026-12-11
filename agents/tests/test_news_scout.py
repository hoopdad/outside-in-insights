"""Tests for News Scout MAF workflow, 3-day error pause, Web IQ tool invocation, and disk handoffs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_doubles import make_decision_client, make_test_llm

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.models import SiteRecord
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.helpers.web_crawler import FetchedPage, WebCrawler
from outside_in_agents.news_scout_workflow import run_news_scout


class _FailingCrawler(WebCrawler):
    def __init__(self, error_msg: str = "HTTP 503 Origin Timeout") -> None:
        super().__init__(resolve_dns=False)
        self.error_msg = error_msg
        self.calls: list[str] = []

    async def fetch_page(self, url: str) -> FetchedPage:
        self.calls.append(url)
        raise ConnectionError(self.error_msg)


class _RecoveringCrawler(WebCrawler):
    def __init__(self) -> None:
        super().__init__(resolve_dns=False)
        self.calls: list[str] = []

    async def fetch_page(self, url: str) -> FetchedPage:
        self.calls.append(url)
        return FetchedPage(
            url=url,
            final_url=f"{url.rstrip('/')}/actuarial-reserving-2026",
            status_code=200,
            title="Actuarial Reserving Guidance for Severe Convective Storm Portfolios",
            summary="New peer-reviewed actuarial paper quantifying secondary-peril loss reserving across U.S. property insurers.",
            text=(
                "The Casualty Actuarial Society published a peer-reviewed insurance underwriting and reserving study "
                "detailing how severe convective storm loss patterns affect homeowners combined ratios and reinsurance attachment levels."
            ),
            outbound_links=["https://www.actuary.org/publications"],
        )


@pytest.mark.asyncio
async def test_news_scout_three_consecutive_days_pauses_and_alerts_then_retry_recovers(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    target = SiteRecord(
        id="site-test-flaky",
        name="Actuarial Research Feed",
        domain="research.example.org",
        url="https://research.example.org/insurance",
        status="trusted",
        in_web_iq=True,
        description="Test actuarial feed.",
        goal_relevance_score=90,
    )
    await seeded_storage.save_site(target)

    llm, _chat = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)
    failing = _FailingCrawler("HTTP 504 Gateway Timeout")
    base_day = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)

    await run_news_scout(
        test_settings,
        seeded_storage,
        site_ids=[target.id],
        llm=llm,
        decision_client=decision,
        crawler=failing,
        now=base_day,
    )
    day1 = await seeded_storage.get_site(target.id)
    assert day1 is not None
    assert day1.consecutive_error_days == 1
    assert day1.paused is False
    assert "504" in (day1.last_error or "")

    await run_news_scout(
        test_settings,
        seeded_storage,
        site_ids=[target.id],
        llm=llm,
        decision_client=decision,
        crawler=failing,
        now=base_day + timedelta(days=1),
    )
    day2 = await seeded_storage.get_site(target.id)
    assert day2 is not None
    assert day2.consecutive_error_days == 2
    assert day2.paused is False

    run3 = await run_news_scout(
        test_settings,
        seeded_storage,
        site_ids=[target.id],
        llm=llm,
        decision_client=decision,
        crawler=failing,
        now=base_day + timedelta(days=2),
    )
    day3 = await seeded_storage.get_site(target.id)
    assert day3 is not None
    assert day3.consecutive_error_days == 3
    assert day3.paused is True
    assert target.id in run3.details["newly_paused_site_ids"]
    assert run3.status == "succeeded"
    assert run3.evaluation is None
    assert run3.details["idle"] is True
    assert run3.details["nothing_to_do"] is True

    alerts = await seeded_storage.list_unreachable_alerts(threshold_days=3)
    assert any(a.site_id == target.id and a.paused and a.consecutive_error_days == 3 for a in alerts)

    failing.calls.clear()
    run4 = await run_news_scout(
        test_settings,
        seeded_storage,
        llm=llm,
        decision_client=decision,
        crawler=failing,
        now=base_day + timedelta(days=3),
    )
    assert target.id in run4.details["skipped_paused"]
    assert target.url not in failing.calls

    recovering = _RecoveringCrawler()
    retry_run = await run_news_scout(
        test_settings,
        seeded_storage,
        site_ids=[target.id],
        llm=llm,
        decision_client=decision,
        crawler=recovering,
        now=base_day + timedelta(days=4),
    )
    recovered = await seeded_storage.get_site(target.id)
    assert recovered is not None
    assert recovered.paused is False
    assert recovered.consecutive_error_days == 0
    assert recovered.last_error is None
    assert recovered.first_failed_at is None
    assert retry_run.artifacts_created == 1
    assert retry_run.evaluation is not None and retry_run.evaluation.passed is True

    assert await seeded_storage.read_artifact(retry_run.details["draft_path"]) is not None
    assert await seeded_storage.read_artifact(retry_run.details["eval_path"]) is not None

    alerts_after = await seeded_storage.list_unreachable_alerts(threshold_days=3)
    assert all(a.site_id != target.id for a in alerts_after)
    crawls = await seeded_storage.list_crawl_items(site_id=target.id)
    assert len(crawls) == 1
    assert "Actuarial Reserving" in crawls[0].title


class _MockWebIQClient(FoundryIQClient):
    """Simulates live Azure Web IQ responses to verify Web IQ tool invocation and metadata cleaning."""

    def __init__(
        self,
        settings: Settings,
        storage: LocalFileStorageRepository,
        responses_by_domain: dict[str, dict[str, Any]],
    ) -> None:
        super().__init__(settings, storage=storage)
        self._responses_by_domain = responses_by_domain
        self.web_iq_queries: list[tuple[str, list[str] | None]] = []

    @property
    def is_live_azure(self) -> bool:
        return True

    async def retrieve_from_web_iq(
        self,
        query: str,
        allowed_domains: list[str] | None = None,
        top: int = 5,
    ) -> list[dict[str, Any]]:
        self.web_iq_queries.append((query, allowed_domains))
        domain = (allowed_domains or [""])[0]
        raw = self._responses_by_domain.get(domain)
        if not raw:
            return []
        return self._normalize_retrieve_response(raw, top=top)


@pytest.mark.asyncio
async def test_news_scout_web_iq_tool_capture_cleans_metadata_and_writes_to_disk(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()
        test_settings.allow_direct_internet = False

        mock_web_iq = _MockWebIQClient(
            test_settings,
            repo,
            responses_by_domain={
                "www.iii.org": {
                    "references": [
                        {
                            "docKey": "ref-0",
                            "title": "Wildfire &amp; Hail Deductible Shifts in 2026  ",
                            "url": "https://www.iii.org/article/wildfire-hail-deductibles-2026#top",
                            "content": (
                                "Property insurers report stronger combined-ratio stability after adopting "
                                "percentage hail deductibles, citing testing from https://www.ibhs.org/hail/ "
                                "while ignoring internal http://127.0.0.1/private references."
                            ),
                            "sourceData": {
                                "publishedDate": "2026-12-09T14:30:00Z",
                                "outboundLinks": ["https://www.actuary.org/publications"],
                            },
                        },
                        {
                            "docKey": "ref-1",
                            "title": "ref-1",
                            "url": "https://www.swissre.com/institute/sigma-catastrophe-outlook-2026.html",
                            "snippet": "Swiss Re Institute projects $145B in global insured catastrophe losses.",
                        },
                        {
                            "docKey": "ref-bad",
                            "title": "Internal Metadata",
                            "url": "http://169.254.169.254/latest/meta-data/",
                            "snippet": "Should never be stored.",
                        },
                    ]
                },
                "www.swissre.com": {
                    "references": [
                        {
                            "docKey": "ref-dup",
                            "title": "Sigma Catastrophe Outlook 2026",
                            "url": "https://www.swissre.com/institute/sigma-catastrophe-outlook-2026.html",
                            "snippet": "Duplicate entry.",
                        }
                    ]
                },
            },
        )
        llm, chat = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True)

        run = await run_news_scout(
            test_settings,
            repo,
            site_ids=["site-iii", "site-swissre"],
            max_items=5,
            foundry_iq=mock_web_iq,
            llm=llm,
            decision_client=decision,
        )

        assert run.status == "succeeded"
        assert run.artifacts_created == 2
        assert len(mock_web_iq.web_iq_queries) == 2
        tool_names = [name for name, _ in chat.tool_calls_made]
        assert "read_storage_artifact" in tool_names
        assert "write_storage_artifact" in tool_names

        crawls = await repo.list_crawl_items()
        assert len(crawls) == 2
        by_url = {c.url: c for c in crawls}

        iii_item = by_url["https://www.iii.org/article/wildfire-hail-deductibles-2026"]
        assert iii_item.site_id == "site-iii"
        assert iii_item.site_name == "Insurance Information Institute"
        assert iii_item.title == "Wildfire & Hail Deductible Shifts in 2026"
        assert iii_item.published_at == "2026-12-09T14:30:00Z"
        assert "https://www.ibhs.org/hail/" in iii_item.outbound_links
        assert "https://www.actuary.org/publications" in iii_item.outbound_links
        assert all("127.0.0.1" not in link for link in iii_item.outbound_links)

        swissre_item = by_url["https://www.swissre.com/institute/sigma-catastrophe-outlook-2026.html"]
        assert swissre_item.site_id == "site-swissre"
        assert swissre_item.site_name == "Swiss Re Institute"
        assert swissre_item.title == "Sigma Catastrophe Outlook 2026"
        assert "169.254.169.254" not in by_url
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_news_scout_default_max_one_item_fair_round_robin_cooldown_and_clean_idle(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()
        test_settings.allow_direct_internet = False
        test_settings.news_scout_site_cooldown_minutes = 60

        site_alpha = SiteRecord(
            id="site-alpha",
            name="Alpha Insurance Journal",
            domain="alpha.example.org",
            url="https://alpha.example.org/news",
            status="trusted",
            in_web_iq=True,
        )
        site_beta = SiteRecord(
            id="site-beta",
            name="Beta Reinsurance Review",
            domain="beta.example.org",
            url="https://beta.example.org/news",
            status="trusted",
            in_web_iq=True,
        )
        await repo.save_sites([site_alpha, site_beta])

        responses: dict[str, dict[str, Any]] = {
            "alpha.example.org": {
                "references": [
                    {
                        "docKey": "a-1",
                        "title": "Alpha Wildfire Deductible Update",
                        "url": "https://alpha.example.org/articles/wildfire-1",
                        "content": "Alpha study on residential wildfire deductibles and combined ratios.",
                    },
                    {
                        "docKey": "a-2",
                        "title": "Alpha Flood Reinsurance Update",
                        "url": "https://alpha.example.org/articles/flood-2",
                        "content": "Alpha second story should wait for a later tick due to max_items=1.",
                    },
                ]
            },
            "beta.example.org": {
                "references": [
                    {
                        "docKey": "b-1",
                        "title": "Beta Catastrophe Bond Pricing",
                        "url": "https://beta.example.org/articles/cat-bond-1",
                        "content": "Beta report on catastrophe bond spreads and attachment layers.",
                    },
                    {
                        "docKey": "b-2",
                        "title": "Beta Cyber Underwriting Shift",
                        "url": "https://beta.example.org/articles/cyber-2",
                        "content": "Beta second story should wait for a later tick due to max_items=1.",
                    },
                ]
            },
        }
        mock_web_iq = _MockWebIQClient(test_settings, repo, responses_by_domain=responses)
        decision_requests: list[dict[str, Any]] = []
        llm, chat = make_test_llm(test_settings)
        decision = make_decision_client(
            test_settings,
            always_pass=True,
            recorded_requests=decision_requests,
        )

        t0 = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

        # Tick 1: default max_items=1 polls ONLY site-alpha (unpolled, sorted by id) and captures 1 item.
        run1 = await run_news_scout(
            test_settings,
            repo,
            foundry_iq=mock_web_iq,
            llm=llm,
            decision_client=decision,
            now=t0,
        )
        assert run1.status == "succeeded"
        assert run1.artifacts_created == 1
        assert run1.details["idle"] is False
        assert run1.details["polled_site_ids"] == ["site-alpha"]
        assert len(mock_web_iq.web_iq_queries) == 1

        refreshed_alpha = await repo.get_site("site-alpha")
        refreshed_beta = await repo.get_site("site-beta")
        assert refreshed_alpha is not None and refreshed_alpha.last_polled_at == t0
        assert refreshed_beta is not None and refreshed_beta.last_polled_at is None

        # Tick 2 (+1 min): site-alpha is in 60-minute cooldown, so scheduler rotates fairly to site-beta.
        run2 = await run_news_scout(
            test_settings,
            repo,
            foundry_iq=mock_web_iq,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(minutes=1),
        )
        assert run2.status == "succeeded"
        assert run2.artifacts_created == 1
        assert run2.details["polled_site_ids"] == ["site-beta"]
        assert "site-alpha" in run2.details["skipped_cooldown"]
        assert len(mock_web_iq.web_iq_queries) == 2

        refreshed_beta_2 = await repo.get_site("site-beta")
        assert refreshed_beta_2 is not None and refreshed_beta_2.last_polled_at == t0 + timedelta(minutes=1)

        # Tick 3 (+2 min): both sites are in cooldown -> clean non-error idle, ZERO LLM/Eval/Web IQ calls!
        prompts_before = len(chat.prompts_seen)
        evals_before = len(decision_requests)
        queries_before = len(mock_web_iq.web_iq_queries)

        run3 = await run_news_scout(
            test_settings,
            repo,
            foundry_iq=mock_web_iq,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(minutes=2),
        )
        assert run3.status == "succeeded"
        assert run3.evaluation is None
        assert run3.artifacts_created == 0
        assert run3.details["idle"] is True
        assert run3.details["nothing_to_do"] is True
        assert run3.details["captured_count"] == 0
        assert run3.summary == "No new items to process (idle)"
        assert set(run3.details["skipped_cooldown"]) == {"site-alpha", "site-beta"}
        assert len(chat.prompts_seen) == prompts_before
        assert len(decision_requests) == evals_before
        assert len(mock_web_iq.web_iq_queries) == queries_before

        # Tick 4 (+61 min): cooldown elapsed, site-alpha returns 0 new hits -> updates last_polled_at & clean idle!
        responses["alpha.example.org"] = {"references": []}
        run4 = await run_news_scout(
            test_settings,
            repo,
            foundry_iq=mock_web_iq,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(minutes=61),
        )
        assert run4.status == "succeeded"
        assert run4.evaluation is None
        assert run4.details["idle"] is True
        assert run4.details["nothing_to_do"] is True
        assert run4.details["captured_count"] == 0
        assert run4.details["polled_site_ids"] == ["site-alpha"]
        assert len(chat.prompts_seen) == prompts_before
        assert len(decision_requests) == evals_before

        refreshed_alpha_4 = await repo.get_site("site-alpha")
        assert refreshed_alpha_4 is not None
        assert refreshed_alpha_4.last_polled_at == t0 + timedelta(minutes=61)

        # Tick 5 (+62 min): because site-alpha's last_polled_at advanced, site-beta is fairly selected next!
        run5 = await run_news_scout(
            test_settings,
            repo,
            foundry_iq=mock_web_iq,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(minutes=62),
        )
        assert run5.status == "succeeded"
        assert run5.artifacts_created == 1
        assert run5.details["polled_site_ids"] == ["site-beta"]
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_news_scout_single_flight_lease_skips_and_releases(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()
        t0 = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)
        assert await repo.acquire_workflow_lease("news_scout", "run-other-active", 300, now=t0) is True

        decision_requests: list[dict[str, Any]] = []
        llm, chat = make_test_llm(test_settings)
        decision = make_decision_client(
            test_settings,
            always_pass=True,
            recorded_requests=decision_requests,
        )
        crawler = _RecoveringCrawler()

        skipped = await run_news_scout(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            crawler=crawler,
            now=t0 + timedelta(seconds=30),
        )
        assert skipped.status == "succeeded"
        assert skipped.evaluation is None
        assert skipped.artifacts_created == 0
        assert skipped.details["skipped"] is True
        assert skipped.details["reason"] == "lease_held"
        assert skipped.details["idle"] is True
        assert skipped.summary == "Skipped: another news_scout run is active"
        assert crawler.calls == []
        assert chat.prompts_seen == []
        assert decision_requests == []

        # Original lease must remain untouched.
        active = await repo.list_active_leases(now=t0 + timedelta(seconds=45))
        assert len(active) == 1 and active[0].owner_run_id == "run-other-active"

        # Once released, a new run executes and releases its own lease in finally.
        await repo.release_workflow_lease("news_scout", "run-other-active", now=t0 + timedelta(seconds=50))
        completed = await run_news_scout(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            crawler=crawler,
            now=t0 + timedelta(seconds=60),
        )
        assert completed.status == "succeeded"
        assert completed.artifacts_created == 1
        assert await repo.list_active_leases(now=t0 + timedelta(seconds=65)) == []
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_news_scout_records_eval_trend_on_active_run_only(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()
        test_settings.allow_direct_internet = False
        llm, _chat = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True)

        # Idle run (no live Web IQ & no direct crawl) must NOT record an eval trend outcome.
        idle_run = await run_news_scout(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            now=datetime(2026, 12, 10, 15, 0, tzinfo=UTC),
        )
        assert idle_run.details["idle"] is True
        trend_after_idle = await repo.get_eval_trend_state("news_scout")
        assert trend_after_idle.total_runs_recorded == 0

        # Active run captures 1 item, runs Decision 1.1, and records 1 eval trend outcome.
        test_settings.allow_direct_internet = True
        active_run = await run_news_scout(
            test_settings,
            repo,
            force=True,
            llm=llm,
            decision_client=decision,
            crawler=_RecoveringCrawler(),
            now=datetime(2026, 12, 10, 15, 5, tzinfo=UTC),
        )
        assert active_run.status == "succeeded"
        assert active_run.artifacts_created == 1
        assert active_run.details["eval_trend"]["recorded"] is True

        trend_after_active = await repo.get_eval_trend_state("news_scout")
        assert trend_after_active.total_runs_recorded == 1
        assert trend_after_active.recent_runs[0].workflow_name == "news_scout"
        assert trend_after_active.recent_runs[0].passed is True
    finally:
        await repo.close()
