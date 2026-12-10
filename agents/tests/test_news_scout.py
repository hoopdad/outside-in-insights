"""Tests for News Scout 3-consecutive-day error pause, alert surfacing, and owner retry."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from outside_in_agents.config import Settings
from outside_in_agents.models import SiteRecord
from outside_in_agents.storage import LocalFileStorageRepository
from outside_in_agents.web_crawler import FetchedPage, WebCrawler
from outside_in_agents.workflows.news_scout import run_news_scout_workflow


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
    stub_settings: Settings,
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

    failing = _FailingCrawler("HTTP 504 Gateway Timeout")
    base_day = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)

    # Day 1 failure -> consecutive_error_days=1, NOT paused yet
    await run_news_scout_workflow(
        stub_settings,
        seeded_storage,
        site_ids=[target.id],
        crawler=failing,
        now=base_day,
    )
    day1 = await seeded_storage.get_site(target.id)
    assert day1 is not None
    assert day1.consecutive_error_days == 1
    assert day1.paused is False
    assert "504" in (day1.last_error or "")

    # Day 2 failure -> consecutive_error_days=2, NOT paused yet
    await run_news_scout_workflow(
        stub_settings,
        seeded_storage,
        site_ids=[target.id],
        crawler=failing,
        now=base_day + timedelta(days=1),
    )
    day2 = await seeded_storage.get_site(target.id)
    assert day2 is not None
    assert day2.consecutive_error_days == 2
    assert day2.paused is False

    # Day 3 failure -> consecutive_error_days=3, AUTO-PAUSED + UnreachableAlert surfaced
    run3 = await run_news_scout_workflow(
        stub_settings,
        seeded_storage,
        site_ids=[target.id],
        crawler=failing,
        now=base_day + timedelta(days=2),
    )
    day3 = await seeded_storage.get_site(target.id)
    assert day3 is not None
    assert day3.consecutive_error_days == 3
    assert day3.paused is True
    assert target.id in run3.details["newly_paused_site_ids"]

    alerts = await seeded_storage.list_unreachable_alerts(threshold_days=3)
    assert any(a.site_id == target.id and a.paused and a.consecutive_error_days == 3 for a in alerts)

    # Day 4 routine run (no explicit site_ids) MUST skip the paused site automatically
    failing.calls.clear()
    run4 = await run_news_scout_workflow(
        stub_settings,
        seeded_storage,
        crawler=failing,
        now=base_day + timedelta(days=3),
    )
    assert target.id in run4.details["skipped_paused"]
    assert target.url not in failing.calls

    # Owner triggers explicit Retry -> site recovers, counters & alert reset, CrawlItem saved
    recovering = _RecoveringCrawler()
    retry_run = await run_news_scout_workflow(
        stub_settings,
        seeded_storage,
        site_ids=[target.id],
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

    alerts_after = await seeded_storage.list_unreachable_alerts(threshold_days=3)
    assert all(a.site_id != target.id for a in alerts_after)
    crawls = await seeded_storage.list_crawl_items(site_id=target.id)
    assert len(crawls) == 1
    assert "Actuarial Reserving" in crawls[0].title
