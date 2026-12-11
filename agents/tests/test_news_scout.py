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
    assert run3.evaluation is not None and run3.evaluation.passed is True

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
