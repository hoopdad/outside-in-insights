"""Tests for the strictly offline Research Author MAF workflow, FIFO single-item cadence,
single-flight leases, poison-pill backoff/quarantine, eval trends, and hosted max_items forwarding.
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_doubles import _build_default_draft, make_decision_client, make_test_llm

from outside_in_agents import research_author, research_author_agent
from outside_in_agents.helpers import foundry_iq_tools, hosted_entrypoint, research_support
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.hosted_entrypoint import dispatch_invocation
from outside_in_agents.helpers.models import CrawlItem, WorkflowRun, utc_now_iso
from outside_in_agents.helpers.research_support import select_unprocessed_crawl_batches
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.research_author import build_research_author_workflow, run_research_author


class _SpyFoundryIQ(FoundryIQClient):
    """Spy verifying Research Author ONLY calls offline Foundry IQ (never Web IQ)."""

    def __init__(self, settings: Settings, storage: LocalFileStorageRepository) -> None:
        super().__init__(settings, storage=storage)
        self.foundry_iq_calls: list[str] = []
        self.web_iq_calls: list[str] = []

    async def retrieve_from_foundry_iq(
        self,
        query: str,
        top: int = 5,
        exclude_article_ids: set[str] | None = None,
    ) -> list[dict]:
        self.foundry_iq_calls.append(query)
        return await super().retrieve_from_foundry_iq(query, top=top, exclude_article_ids=exclude_article_ids)

    async def retrieve_from_web_iq(
        self,
        query: str,
        allowed_domains: list[str] | None = None,
        top: int = 5,
    ) -> list[dict]:
        self.web_iq_calls.append(query)
        raise AssertionError("Research Author MUST NOT call Web IQ / internet retrieval!")


def test_research_author_has_zero_internet_imports_or_web_tools(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    sig = inspect.signature(run_research_author)
    assert "crawler" not in sig.parameters
    for mod in (research_author, research_author_agent, research_support, foundry_iq_tools):
        source_code = Path(mod.__file__).read_text(encoding="utf-8")
        assert "web_crawler" not in source_code
        assert "web_iq_tools" not in source_code
        assert "web_search_client" not in source_code
        assert "WebSearchClient" not in source_code
        assert "import httpx" not in source_code
        assert "retrieve_from_web_iq" not in source_code

    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings)
    fiq = FoundryIQClient(test_settings, storage=seeded_storage)
    _wf, agent, _evaluator = build_research_author_workflow(
        llm=llm,
        decision_client=decision,
        storage=seeded_storage,
        foundry_iq=fiq,
        settings=test_settings,
    )
    tool_names = {t.name for t in agent.tools}
    assert "search_foundry_iq_related_articles" in tool_names
    assert "read_crawled_item" in tool_names
    assert "write_storage_artifact" in tool_names
    assert "search_web_iq" not in tool_names
    assert "fetch_trusted_site_page" not in tool_names
    assert research_author_agent.RESEARCH_AUTHOR_INSTRUCTIONS == research_author_agent.AGENT_INSTRUCTIONS


@pytest.mark.asyncio
async def test_research_author_reads_disk_calls_foundry_iq_tool_and_publishes_top_story(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    recorded_decision_requests: list[dict[str, Any]] = []
    spy_fiq = _SpyFoundryIQ(test_settings, seeded_storage)
    llm, chat = make_test_llm(test_settings)
    decision = make_decision_client(
        test_settings,
        always_pass=True,
        recorded_requests=recorded_decision_requests,
    )

    unprocessed_before = await seeded_storage.list_crawl_items(unprocessed_only=True)
    assert len(unprocessed_before) >= 1

    run = await run_research_author(
        test_settings,
        seeded_storage,
        foundry_iq=spy_fiq,
        llm=llm,
        decision_client=decision,
    )

    assert run.status == "succeeded"
    assert run.artifacts_created == 1
    assert run.details["offline_only"] is True
    assert len(spy_fiq.foundry_iq_calls) == 1
    assert len(spy_fiq.web_iq_calls) == 0

    tool_names = [name for name, _ in chat.tool_calls_made]
    assert "read_goals" in tool_names
    assert "read_storage_artifact" in tool_names
    assert "read_crawled_item" in tool_names
    assert "search_foundry_iq_related_articles" in tool_names
    assert "write_storage_artifact" in tool_names

    article_id = run.details["article_id"]
    assert article_id is not None
    article = await seeded_storage.get_article(article_id)
    assert article is not None

    assert len(article.two_sentences.split()) >= 15
    paragraphs = [p.strip() for p in article.two_paragraphs.split("\n\n") if p.strip()]
    assert len(paragraphs) == 2
    assert len(article.two_pages.split()) >= 280
    assert "## Connections to Prior Research" in article.two_pages

    assert len(article.related_articles) >= 1
    assert 1 <= article.breadth_of_impact_score <= 100
    assert 1 <= article.novelty_score <= 100
    expected_importance = round(0.6 * article.breadth_of_impact_score + 0.4 * article.novelty_score, 1)
    assert article.importance_score == expected_importance
    assert article.is_new_highlight is True
    assert article.evaluation.passed is True

    all_articles = await seeded_storage.list_articles()
    today_prefix = article.published_at[:10]
    today_articles = [a for a in all_articles if a.published_at[:10] == today_prefix]
    top_today = [a for a in today_articles if a.is_top_story_of_day]
    assert len(top_today) == 1
    assert top_today[0].importance_score == max(a.importance_score for a in today_articles)

    assert await seeded_storage.list_crawl_items(unprocessed_only=True) == []
    assert len(article.source_urls) == 1
    src_ref = article.source_urls[0]
    src_item = unprocessed_before[0]
    assert src_ref.title == src_item.title
    assert src_ref.url == src_item.url
    assert src_ref.site_name == src_item.site_name
    assert src_ref.published_at == src_item.published_at
    assert src_ref.crawled_at == src_item.crawled_at
    assert src_ref.excerpt == src_item.summary[:240]

    # Eval outcome recorded in eval_trends/research_author.json
    trend_state = await seeded_storage.get_eval_trend_state("research_author")
    assert trend_state.total_runs_recorded == 1
    assert len(trend_state.recent_runs) == 1
    assert trend_state.recent_runs[0].passed is True
    assert trend_state.recent_runs[0].run_id == run.id

    # Second run with 0 unprocessed items short-circuits cleanly with 0 LLM and 0 Eval calls!
    prompts_before_idle = len(chat.prompts_seen)
    tools_before_idle = len(chat.tool_calls_made)
    evals_before_idle = len(recorded_decision_requests)

    run_empty = await run_research_author(
        test_settings,
        seeded_storage,
        foundry_iq=spy_fiq,
        llm=llm,
        decision_client=decision,
    )
    assert run_empty.status == "succeeded"
    assert run_empty.artifacts_created == 0
    assert run_empty.evaluation is None
    assert run_empty.details["idle"] is True
    assert run_empty.details["nothing_to_do"] is True
    assert run_empty.details["articles_created"] == 0
    assert run_empty.summary == "No unprocessed crawl items to research (idle)"
    assert len(chat.prompts_seen) == prompts_before_idle
    assert len(chat.tool_calls_made) == tools_before_idle
    assert len(recorded_decision_requests) == evals_before_idle
    assert (await seeded_storage.get_eval_trend_state("research_author")).total_runs_recorded == 1


@pytest.mark.asyncio
async def test_research_author_groups_many_crawl_items_and_ignores_fabricated_urls(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()
        assert await repo.list_articles() == []

        topics_seed = [
            (
                "wildfire",
                "site-swissre",
                "Swiss Re Institute",
                "https://www.swissre.com/institute/research/wildfire-mitigation",
                "Wildfire Ember Mitigation & WUI Parcel Underwriting Study",
                "Parcel-level wildfire ember protection cuts WUI homeowners losses by 45% across western carriers.",
            ),
            (
                "ai-gov",
                "site-naic",
                "NAIC Newsroom",
                "https://content.naic.org/newsroom/ai-governance-bulletin",
                "NAIC AI Governance Model Bulletin & Unfair Discrimination Audit Rules",
                "State regulators publish enforceable NAIC model governance checklists for third-party AI underwriting tools.",
            ),
            (
                "cyber",
                "site-munichre",
                "Munich Re Topics & Insights",
                "https://www.munichre.com/en/insights/cyber-outage-aggregation",
                "Systemic Cyber Cloud Outage Waiting Periods & Ransomware Aggregation",
                "Cyber reinsurers standardize systemic cloud-outage waiting periods and ransomware accumulation sublimits.",
            ),
            (
                "parametric",
                "site-artemis",
                "Artemis — Catastrophe Bonds & ILS",
                "https://www.artemis.bm/news/parametric-ils-trigger-index",
                "Parametric Trigger Index Innovations Expand Cat Bond ILS Capacity",
                "Institutional ILS investors deploy parametric hurricane and earthquake index triggers to speed post-event payouts.",
            ),
        ]

        counts = [4, 4, 3, 3]
        total_seeded_crawls = 0
        for (slug, site_id, site_name, base_url, base_title, base_summary), count in zip(
            topics_seed, counts, strict=True
        ):
            for idx in range(count):
                total_seeded_crawls += 1
                await repo.save_crawl_item(
                    CrawlItem(
                        id=f"crawl-{slug}-{idx}",
                        site_id=site_id,
                        site_name=site_name,
                        url=f"{base_url}-{idx}.html",
                        title=f"{base_title} (Part {idx + 1})",
                        published_at=f"2026-12-10T0{idx}:30:00Z",
                        crawled_at=f"2026-12-10T1{idx}:00:00Z",
                        summary=f"{base_summary} Technical exhibit {idx + 1} quantifies combined-ratio improvements.",
                        full_text=(
                            f"{base_summary} Detailed insurance underwriting analysis {idx + 1} covering actuarial "
                            "reserving, catastrophe retention layers, and state regulatory compliance."
                        ),
                        outbound_links=[],
                        processed_by_researcher=False,
                    )
                )

        def _draft_with_fabricated_url(
            system_text: str, data: dict[str, Any], attempt: int
        ) -> dict[str, Any]:
            draft = _build_default_draft(
                system_text,
                data["context"],
                data["crawl_docs"],
                data["fiq_hits"],
                data["goals"],
            )
            draft["source_urls"] = [
                {"title": "Hallucinated Source", "url": "https://fabricated.example.invalid/fake"}
            ]
            return draft

        llm, _chat = make_test_llm(test_settings, custom_draft_builder=_draft_with_fabricated_url)
        decision = make_decision_client(test_settings, always_pass=True)

        run = await run_research_author(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            max_articles_per_run=4,
            max_items_per_article=4,
        )

        assert run.status == "succeeded"
        assert run.artifacts_created == 4
        assert len(run.details["article_ids"]) == 4
        assert len(run.details["source_crawl_ids"]) == total_seeded_crawls
        assert run.details["remaining_unprocessed_items"] == 0
        assert await repo.list_crawl_items(unprocessed_only=True) == []

        articles = await repo.list_articles()
        assert len(articles) == 4
        all_attributed_urls: set[str] = set()
        for article in articles:
            assert article.is_new_highlight is True
            assert 3 <= len(article.source_urls) <= 4
            for ref in article.source_urls:
                assert "fabricated.example.invalid" not in ref.url
                assert ref.site_name is not None
                assert ref.published_at is not None
                assert ref.crawled_at is not None
                assert ref.excerpt is not None and len(ref.excerpt) <= 240
                all_attributed_urls.add(ref.url)
            assert any(f"[{ref.site_name}]" in article.two_paragraphs for ref in article.source_urls)
            assert any(f"[{ref.site_name}]" in article.two_pages for ref in article.source_urls)

        assert len(all_attributed_urls) == total_seeded_crawls
        top_articles = [a for a in articles if a.is_top_story_of_day]
        assert len(top_articles) == 1
        assert run.details["top_story_article_id"] == top_articles[0].id
    finally:
        await repo.close()


def _make_crawl(
    item_id: str,
    *,
    crawled_at: str,
    title: str,
    site_id: str = "site-swissre",
    site_name: str = "Swiss Re Institute",
    quarantined: bool = False,
    next_retry_at: datetime | None = None,
) -> CrawlItem:
    return CrawlItem(
        id=item_id,
        site_id=site_id,
        site_name=site_name,
        url=f"https://www.swissre.com/institute/{item_id}.html",
        title=title,
        published_at=crawled_at,
        crawled_at=crawled_at,
        summary=f"{title}: underwriting resilience, catastrophe retention layers, and combined-ratio impact.",
        full_text=(
            f"{title}: Detailed actuarial and P&C underwriting research quantifying wildfire, "
            "convective storm, and reinsurance treaty renewal pricing changes."
        ),
        outbound_links=[],
        processed_by_researcher=False,
        quarantined=quarantined,
        next_retry_at=next_retry_at,
    )


@pytest.mark.asyncio
async def test_research_author_default_one_item_per_run_and_fifo_oldest_first(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()
        now = datetime(2026, 12, 11, 12, 0, 0, tzinfo=UTC)

        # Seed out of order: newest, oldest tie-breaker B, oldest tie-breaker A, quarantined, and backed-off.
        items = [
            _make_crawl(
                "crawl-newest",
                crawled_at="2026-12-11T11:55:00Z",
                title="Newest Cyber Reinsurance Pricing Update",
            ),
            _make_crawl(
                "crawl-oldest-b",
                crawled_at="2026-12-11T08:00:00Z",
                title="Oldest Tie-Breaker B Wildfire Study",
            ),
            _make_crawl(
                "crawl-oldest-a",
                crawled_at="2026-12-11T08:00:00Z",
                title="Oldest Tie-Breaker A Catastrophe Study",
            ),
            _make_crawl(
                "crawl-quarantined",
                crawled_at="2026-12-10T01:00:00Z",
                title="Quarantined Poison Item",
                quarantined=True,
            ),
            _make_crawl(
                "crawl-backoff",
                crawled_at="2026-12-10T02:00:00Z",
                title="Backed-Off Retry Item",
                next_retry_at=now + timedelta(minutes=10),
            ),
        ]
        for item in items:
            await repo.save_crawled_item(item)

        # Direct selector check: excludes quarantined & backed-off, defaults to 1 item, strictly FIFO.
        selected_default = select_unprocessed_crawl_batches(items, now=now)
        assert [[c.id for c in batch] for batch in selected_default] == [["crawl-oldest-a"]]

        llm, _chat = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True)

        # Default run processes AT MOST 1 item / 1 article, picking strictly oldest-first (`crawl-oldest-a`).
        run1 = await run_research_author(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            now=now,
        )
        assert run1.status == "succeeded"
        assert run1.artifacts_created == 1
        assert run1.details["source_crawl_ids"] == ["crawl-oldest-a"]

        # `max_items=2` caps to 2 articles of 1 item each in strict FIFO order (`crawl-oldest-b`, then `crawl-newest`).
        run2 = await run_research_author(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            max_items=2,
            now=now + timedelta(minutes=1),
        )
        assert run2.status == "succeeded"
        assert run2.artifacts_created == 2
        assert run2.details["source_crawl_ids"] == ["crawl-oldest-b", "crawl-newest"]
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_research_author_single_flight_lease_skips_cleanly_and_releases_after_run(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    now = datetime(2026, 12, 11, 14, 0, 0, tzinfo=UTC)
    recorded_evals: list[dict[str, Any]] = []
    llm, chat = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True, recorded_requests=recorded_evals)

    # Simulate another active research_author run holding the single-flight lease.
    assert (
        await seeded_storage.acquire_workflow_lease(
            "research_author",
            "run-other-active",
            ttl_seconds=300,
            now=now,
        )
        is True
    )

    skipped_run = await run_research_author(
        test_settings,
        seeded_storage,
        llm=llm,
        decision_client=decision,
        now=now + timedelta(seconds=10),
    )
    assert skipped_run.status == "succeeded"
    assert skipped_run.artifacts_created == 0
    assert skipped_run.evaluation is None
    assert skipped_run.details["skipped"] is True
    assert skipped_run.details["reason"] == "lease_held"
    assert skipped_run.details["idle"] is True
    assert skipped_run.summary == "Skipped: another research_author run is active"
    assert len(chat.prompts_seen) == 0
    assert len(recorded_evals) == 0

    # Active owner's lease MUST remain intact after the competing run skips.
    active_leases = await seeded_storage.list_active_leases(now=now + timedelta(seconds=15))
    assert len(active_leases) == 1
    assert active_leases[0].owner_run_id == "run-other-active"

    # Once released, the next run acquires the lease, succeeds, and releases its lease in `finally`.
    await seeded_storage.release_workflow_lease(
        "research_author",
        "run-other-active",
        now=now + timedelta(seconds=20),
    )
    normal_run = await run_research_author(
        test_settings,
        seeded_storage,
        llm=llm,
        decision_client=decision,
        now=now + timedelta(seconds=25),
    )
    assert normal_run.status == "succeeded"
    assert normal_run.artifacts_created == 1
    assert await seeded_storage.list_active_leases(now=now + timedelta(seconds=30)) == []


@pytest.mark.asyncio
async def test_research_author_poison_pill_backoff_quarantine_notification_and_eval_trends(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    try:
        await repo.ensure_seeded()
        t0 = datetime(2026, 12, 11, 15, 0, 0, tzinfo=UTC)

        poison_item = _make_crawl(
            "crawl-poison",
            crawled_at="2026-12-11T09:00:00Z",
            title="Poison Item Failing Evaluation Repeatedly",
        )
        healthy_item = _make_crawl(
            "crawl-healthy",
            crawled_at="2026-12-11T10:00:00Z",
            title="Healthy Item Behind Poison Item",
        )
        await repo.save_crawled_item(poison_item)
        await repo.save_crawled_item(healthy_item)

        llm, chat = make_test_llm(test_settings)
        failing_evals: list[dict[str, Any]] = []
        failing_decision = make_decision_client(
            test_settings, always_pass=False, recorded_requests=failing_evals
        )
        passing_decision = make_decision_client(test_settings, always_pass=True)

        # Attempt 1 failure at t0 -> fail-closed (not processed), attempts=1, 15m exponential backoff.
        run1 = await run_research_author(
            test_settings,
            repo,
            llm=llm,
            decision_client=failing_decision,
            now=t0,
        )
        assert run1.status == "needs_review"
        assert run1.artifacts_created == 0
        assert await repo.list_articles() == []

        after_fail_1 = await repo.get_crawl_item(poison_item.site_id, poison_item.id)
        assert after_fail_1 is not None
        assert after_fail_1.processed_by_researcher is False
        assert after_fail_1.processing_attempts == 1
        assert after_fail_1.quarantined is False
        assert after_fail_1.last_error
        assert after_fail_1.next_retry_at == t0 + timedelta(minutes=15)

        # Failed run MUST still be recorded in eval_trends/research_author.json!
        trends_1 = await repo.get_eval_trend_state("research_author")
        assert trends_1.total_runs_recorded == 1
        assert trends_1.recent_runs[-1].passed is False
        assert (work_dir / "eval_trends" / "research_author.json").is_file()

        # Immediate next minute (t0 + 1m): poison item is in backoff, so healthy item is NOT starved!
        run2 = await run_research_author(
            test_settings,
            repo,
            llm=llm,
            decision_client=passing_decision,
            now=t0 + timedelta(minutes=1),
        )
        assert run2.status == "succeeded"
        assert run2.artifacts_created == 1
        assert run2.details["source_crawl_ids"] == ["crawl-healthy"]

        # Still inside poison item's 15m backoff (t0 + 5m) with no other items -> clean idle (0 LLM/Eval calls)!
        prompts_before = len(chat.prompts_seen)
        evals_before = len(failing_evals)
        run_idle = await run_research_author(
            test_settings,
            repo,
            llm=llm,
            decision_client=failing_decision,
            now=t0 + timedelta(minutes=5),
        )
        assert run_idle.status == "succeeded"
        assert run_idle.details["idle"] is True
        assert run_idle.details["nothing_to_do"] is True
        assert run_idle.details["backoff_items"] == 1
        assert len(chat.prompts_seen) == prompts_before
        assert len(failing_evals) == evals_before

        # Attempt 2 failure at t0 + 16m (after 15m backoff) -> attempts=2, 30m backoff (15 * 2^1).
        t2 = t0 + timedelta(minutes=16)
        run3 = await run_research_author(
            test_settings,
            repo,
            llm=llm,
            decision_client=failing_decision,
            now=t2,
        )
        assert run3.status == "needs_review"
        after_fail_2 = await repo.get_crawl_item(poison_item.site_id, poison_item.id)
        assert after_fail_2 is not None
        assert after_fail_2.processing_attempts == 2
        assert after_fail_2.quarantined is False
        assert after_fail_2.next_retry_at == t2 + timedelta(minutes=30)

        # Attempt 3 failure at t2 + 31m -> quarantined=True + durable quarantine_alert UserNotification!
        t3 = t2 + timedelta(minutes=31)
        run4 = await run_research_author(
            test_settings,
            repo,
            llm=llm,
            decision_client=failing_decision,
            now=t3,
        )
        assert run4.status == "needs_review"
        assert run4.details["quarantined_crawl_ids"] == ["crawl-poison"]

        after_fail_3 = await repo.get_crawl_item(poison_item.site_id, poison_item.id)
        assert after_fail_3 is not None
        assert after_fail_3.processed_by_researcher is False
        assert after_fail_3.processing_attempts == 3
        assert after_fail_3.quarantined is True
        assert after_fail_3.next_retry_at is None
        assert after_fail_3.quarantine_reason is not None
        assert after_fail_3.quarantine_reason.startswith("Failed evaluation 3 times:")

        notifications = await repo.list_notifications()
        quarantine_notifs = [n for n in notifications if n.kind == "quarantine_alert"]
        assert len(quarantine_notifs) == 1
        notif = quarantine_notifs[0]
        assert notif.severity == "warning"
        assert notif.agent_name == "research_author"
        assert notif.details["crawl_item_id"] == "crawl-poison"
        assert notif.details["title"] == poison_item.title
        assert notif.details["attempts"] == 3
        assert notif.details["reason"] == after_fail_3.quarantine_reason

        # After quarantine, subsequent runs permanently skip it with 0 LLM and 0 Eval calls!
        prompts_after_q = len(chat.prompts_seen)
        evals_after_q = len(failing_evals)
        run5 = await run_research_author(
            test_settings,
            repo,
            llm=llm,
            decision_client=failing_decision,
            now=t3 + timedelta(hours=2),
        )
        assert run5.status == "succeeded"
        assert run5.details["idle"] is True
        assert run5.details["quarantined_items"] == 1
        assert len(chat.prompts_seen) == prompts_after_q
        assert len(failing_evals) == evals_after_q

        # Verify eval trends recorded all 4 evaluated runs (3 failed + 1 passed), excluding idle runs.
        final_trends = await repo.get_eval_trend_state("research_author")
        assert final_trends.total_runs_recorded == 4
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_hosted_dispatch_invocation_forwards_max_items(
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = LocalFileStorageRepository(test_settings.local_data_dir)
    try:
        await repo.ensure_seeded()
        for idx in range(3):
            await repo.save_crawled_item(
                _make_crawl(
                    f"crawl-hosted-{idx}",
                    crawled_at=f"2026-12-11T0{idx}:00:00Z",
                    title=f"Hosted Research Item {idx}",
                )
            )
    finally:
        await repo.close()

    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)

    # research_author forwards max_items=2 -> authors 2 items out of 3 in FIFO order.
    res = await dispatch_invocation(
        "research_author",
        {"max_items": 2},
        settings=test_settings,
        llm=llm,
        decision_client=decision,
    )
    assert res["workflow"] == "research_author"
    assert res["run"]["status"] == "succeeded"
    assert res["run"]["artifacts_created"] == 2
    assert res["run"]["details"]["source_crawl_ids"] == ["crawl-hosted-0", "crawl-hosted-1"]

    # Invalid max_items raises ValueError (HTTP 422 in hosted server).
    for invalid_value in (0, -2, True, "abc"):
        with pytest.raises(ValueError, match="max_items"):
            await dispatch_invocation(
                "research_author",
                {"max_items": invalid_value},
                settings=test_settings,
                llm=llm,
                decision_client=decision,
            )

    # Verify max_items is forwarded to news_scout and trusted_site_scout when supported.
    seen_calls: list[tuple[str, int | None]] = []

    async def _fake_news(
        cfg: Settings,
        storage: Any,
        *,
        site_ids: list[str] | None = None,
        llm: Any = None,
        decision_client: Any = None,
        max_items: int | None = None,
    ) -> WorkflowRun:
        seen_calls.append(("news_scout", max_items))
        now_iso = utc_now_iso()
        return WorkflowRun(
            id="run-news-fake",
            workflow="news_scout",
            status="succeeded",
            started_at=now_iso,
            completed_at=now_iso,
            summary="Fake news scout run.",
        )

    async def _fake_site_scout(
        cfg: Settings,
        storage: Any,
        *,
        llm: Any = None,
        decision_client: Any = None,
        max_items: int | None = None,
    ) -> WorkflowRun:
        seen_calls.append(("trusted_site_scout", max_items))
        now_iso = utc_now_iso()
        return WorkflowRun(
            id="run-scout-fake",
            workflow="trusted_site_scout",
            status="succeeded",
            started_at=now_iso,
            completed_at=now_iso,
            summary="Fake trusted site scout run.",
        )

    monkeypatch.setattr(hosted_entrypoint, "run_news_scout", _fake_news)
    monkeypatch.setattr(hosted_entrypoint, "run_trusted_site_scout", _fake_site_scout)

    await dispatch_invocation("news_scout", {"max_items": 1}, settings=test_settings)
    await dispatch_invocation("trusted_site_scout", {"max_items": 3}, settings=test_settings)
    assert seen_calls == [("news_scout", 1), ("trusted_site_scout", 3)]


@pytest.mark.asyncio
async def test_research_author_clustering_pass_merges_across_facets_and_links_story_parent(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    from outside_in_agents.helpers.models import Development, EvidenceRecord, FacetSweepRecord
    from outside_in_agents.helpers.storage import facet_key_for

    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)

    # Seed an existing recent (~12h old) Development from Facet 1 (within 48h merge window)
    # and an older (72h old) Development outside the 48h merge window.
    ev_existing = EvidenceRecord(
        id="ev-existing-ai-01",
        facet="Facet 1: Regulatory shifts",
        claim="NAIC adopted AI governance model bulletin guidance across 22 states.",
        quote="Twenty-two state regulators adopted the NAIC AI governance model bulletin.",
        url="https://content.naic.org/newsroom/ai-governance-2026",
        title="NAIC AI Governance Model Bulletin",
        domain="content.naic.org",
        site_id="site-naic",
        reported_published_at="2026-12-10",
        first_seen_at=now - timedelta(hours=12),
        sweep_run_id="sweep-prior-001",
        development_hint="NAIC AI governance bulletin expansion",
    )
    await seeded_storage.upsert_evidence_records([ev_existing])
    existing_dev = Development(
        id="dev-existing-ai",
        facets=["Facet 1: Regulatory shifts"],
        title="NAIC AI governance bulletin expansion",
        summary_hint="State insurance regulators expand NAIC AI governance audits.",
        evidence_ids=[ev_existing.id],
        status="drafted",
        first_seen_at=now - timedelta(hours=12),
        last_updated_at=now - timedelta(hours=12),
    )
    await seeded_storage.save_development(existing_dev)

    # Seed an unclustered sweep from Facet 2 containing:
    # - ev_cross_facet matching the <=48h development (should MERGE across facets!), and
    # - ev_unassigned deliberately omitted by LLM cluster output (deterministic fallback must retain it!).
    ev_cross = EvidenceRecord(
        id="ev-cross-ai-02",
        facet="Facet 2: Actuarial & AI discoveries",
        claim="Carriers are auditing third-party underwriting models under NAIC AI governance.",
        quote="Carriers updated third-party underwriting model audits to satisfy NAIC governance.",
        url="https://www.iii.org/news/ai-underwriting-audits-2026",
        title="III AI Underwriting Audits",
        domain="www.iii.org",
        site_id="site-iii",
        reported_published_at="2026-12-11",
        first_seen_at=now,
        sweep_run_id="sweep-cluster-001",
        development_hint="NAIC AI governance bulletin expansion",
    )
    ev_new = EvidenceRecord(
        id="ev-new-cat-03",
        facet="Facet 2: Actuarial & AI discoveries",
        claim="Parametric hurricane bonds posted record $4.2B Q4 issuance.",
        quote="Parametric hurricane cat bond issuance reached $4.2B in Q4.",
        url="https://www.artemis.bm/news/parametric-q4-2026",
        title="Artemis Parametric Issuance",
        domain="www.artemis.bm",
        site_id="site-artemis",
        reported_published_at="2026-12-11",
        first_seen_at=now,
        sweep_run_id="sweep-cluster-001",
        development_hint="Parametric hurricane bond surge",
    )
    await seeded_storage.upsert_evidence_records([ev_cross, ev_new])
    sweep = FacetSweepRecord(
        id="sweep-cluster-001",
        facet="Facet 2: Actuarial & AI discoveries",
        facet_key=facet_key_for("Facet 2: Actuarial & AI discoveries"),
        started_at=now - timedelta(minutes=2),
        completed_at=now,
        window_start=now - timedelta(hours=26),
        allowed_domains=["content.naic.org", "www.iii.org", "www.artemis.bm"],
        evidence_ids=[ev_cross.id, ev_new.id],
        clustered=False,
    )
    await seeded_storage.save_sweep_run(sweep)

    # Custom cluster builder deliberately omits ev_new so we prove deterministic fallback retains it!
    def _partial_cluster_builder(_sys: str, data: dict[str, Any], _attempt: int) -> dict[str, Any]:
        fiq_hits = data.get("fiq_hits") or []
        parent = fiq_hits[0] if fiq_hits else None
        return {
            "clusters": [
                {
                    "existing_development_id": existing_dev.id,
                    "title": "NAIC AI governance bulletin expansion",
                    "summary_hint": "Expanded multi-facet AI governance audit coverage.",
                    "evidence_ids": [ev_cross.id],
                    "story_parent_article_id": parent["id"] if parent else None,
                    "story_parent_title": parent["title"] if parent else None,
                }
            ],
            "used_internet": False,
        }

    spy_fiq = _SpyFoundryIQ(test_settings, seeded_storage)
    llm, _ = make_test_llm(test_settings, custom_draft_builder=_partial_cluster_builder)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_research_author(
        test_settings,
        seeded_storage,
        foundry_iq=spy_fiq,
        llm=llm,
        decision_client=decision,
        now=now,
    )
    assert run.status == "succeeded"
    assert run.details["pass"] == "clustering"
    assert run.details["sweep_id"] == sweep.id
    assert run.details["offline_only"] is True
    assert len(spy_fiq.foundry_iq_calls) >= 1
    assert len(spy_fiq.web_iq_calls) == 0

    # Sweep is marked clustered!
    updated_sweep = await seeded_storage.get_sweep_run(sweep.id)
    assert updated_sweep is not None and updated_sweep.clustered is True

    # Existing development merged BOTH facets, retained BOTH evidence IDs, reset to pending_draft,
    # and linked story_parent_article_id from Foundry IQ!
    merged = await seeded_storage.get_development(existing_dev.id)
    assert merged is not None
    assert merged.status == "pending_draft"
    assert set(merged.facets) == {"Facet 1: Regulatory shifts", "Facet 2: Actuarial & AI discoveries"}
    assert set(merged.evidence_ids) == {ev_existing.id, ev_cross.id}
    assert merged.story_parent_article_id is not None
    assert merged.story_parent_id is not None

    # Fallback created a new Development for ev_new so ZERO evidence was dropped!
    all_devs = await seeded_storage.list_developments()
    assert any(ev_new.id in d.evidence_ids for d in all_devs)


@pytest.mark.asyncio
async def test_research_author_development_drafting_citation_validator_and_quarantine(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    from outside_in_agents.helpers.models import Development, EvidenceRecord

    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    try:
        await repo.ensure_seeded()
        t0 = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)

        ev1 = EvidenceRecord(
            id="ev-draft-01",
            facet="Regulatory shifts",
            claim="NAIC expanded AI governance audit guidelines to 24 U.S. states.",
            quote="Twenty-four states now require formal AI underwriting governance frameworks.",
            url="https://content.naic.org/newsroom/ai-24-states",
            title="NAIC AI Governance Expansion",
            domain="content.naic.org",
            site_id="site-naic",
            reported_published_at="2026-12-10",
            first_seen_at=t0,
            sweep_run_id="sweep-1",
            development_hint="NAIC AI governance expansion",
        )
        ev2 = EvidenceRecord(
            id="ev-draft-02",
            facet="Actuarial discoveries",
            claim="Carriers adopting transparent AI audits cut rate-filing review times by 18 percent.",
            quote="Transparent model documentation reduced state rate-filing turnaround by 18%.",
            url="https://www.iii.org/news/ai-filing-efficiency",
            title="III Filing Efficiency Study",
            domain="www.iii.org",
            site_id="site-iii",
            reported_published_at="2026-12-10",
            first_seen_at=t0,
            sweep_run_id="sweep-1",
            development_hint="NAIC AI governance expansion",
        )
        await repo.upsert_evidence_records([ev1, ev2])

        dev_ok = Development(
            id="dev-valid-001",
            facets=["Regulatory shifts", "Actuarial discoveries"],
            title="NAIC AI Governance Audits Expand Across 24 States",
            summary_hint="Multi-source regulatory and actuarial synthesis.",
            evidence_ids=[ev1.id, ev2.id],
            status="pending_draft",
            story_parent_id="dev-prior-000",
            story_parent_title="Earlier NAIC Bulletin",
            story_parent_article_id="art-prior-000",
            first_seen_at=t0,
            last_updated_at=t0,
        )
        await repo.save_development(dev_ok)

        # Attempt 1 intentionally omits a sentence from `claims` & includes an unknown evidence ID ->
        # deterministic citation validator MUST reject BEFORE Decision-1.1 and feed critique to attempt 2!
        def _fail_then_fix_builder(system_text: str, data: dict[str, Any], attempt: int) -> dict[str, Any]:
            if attempt == 1:
                return {
                    "title": dev_ok.title,
                    "two_sentences": "NAIC expanded audits to 24 states. Uncited extra sentence here.",
                    "two_paragraphs": "Paragraph one.\n\nParagraph two.",
                    "two_pages": "## Context\n\nDetailed page content.",
                    "claims": [
                        {
                            "sentence": "NAIC expanded audits to 24 states.",
                            "evidence_ids": ["ev-nonexistent-id"],
                            "section": "two_sentences",
                        }
                    ],
                    "topics": ["AI Governance"],
                    "related_articles": [],
                    "used_internet": False,
                }
            # Attempt 2: verify critique reached author and return clean fully-cited draft!
            assert "Citation validation failed" in data["prompt"]
            return _build_default_draft(
                system_text,
                data["context"],
                data["crawl_docs"],
                data["fiq_hits"],
                data["goals"],
                evidence_docs=data["evidence_docs"],
            )

        decision_reqs: list[dict[str, Any]] = []
        llm_fix, _ = make_test_llm(test_settings, custom_draft_builder=_fail_then_fix_builder)
        decision = make_decision_client(test_settings, always_pass=True, recorded_requests=decision_reqs)

        run_ok = await run_research_author(test_settings, repo, llm=llm_fix, decision_client=decision, now=t0)
        assert run_ok.status == "succeeded"
        assert run_ok.details["pass"] == "drafting"
        assert run_ok.revisions == 1
        assert run_ok.artifacts_created == 1
        # Decision-1.1 was SKIPPED on attempt 1 (deterministic validator ran first!), called once for eval
        # on attempt 2 + once for score_importance = 2 total Decision-1.1 requests!
        assert len(decision_reqs) == 2

        article = await repo.get_article(run_ok.details["article_id"])
        assert article is not None
        assert article.development_id == dev_ok.id
        assert article.story_parent_id == "dev-prior-000"
        assert article.story_parent_title == "Earlier NAIC Bulletin"
        assert article.story_parent_article_id == "art-prior-000"
        assert len(article.claims) >= 6
        assert len(article.evidence_refs) == 2
        assert all(r.quote_source_label == "quoted by agent from source" for r in article.evidence_refs)
        assert len(article.source_urls) == 2
        assert article.is_top_story_of_day is True
        # Story parent link did NOT lower novelty score!
        assert article.novelty_score == 82

        drafted_dev = await repo.get_development(dev_ok.id)
        assert drafted_dev is not None
        assert drafted_dev.status == "drafted"
        assert drafted_dev.article_id == article.id
        assert drafted_dev.importance_score == article.importance_score

        # Now test persistent citation failure (untrusted URL on evidence) -> counts toward 4 cycles,
        # skips Decision-1.1 completely, applies exponential backoff, and quarantines after 3 failed runs!
        ev_untrusted = EvidenceRecord(
            id="ev-untrusted-99",
            facet="Regulatory shifts",
            claim="Rumor from untrusted site.",
            quote="Unverified quote.",
            url="https://untrusted-rumor.example.net/post",
            title="Untrusted Post",
            domain="untrusted-rumor.example.net",
            site_id=None,
            reported_published_at="2026-12-11",
            first_seen_at=t0,
            sweep_run_id="sweep-bad",
        )
        await repo.upsert_evidence_records([ev_untrusted])
        dev_bad = Development(
            id="dev-untrusted-002",
            facets=["Regulatory shifts"],
            title="Untrusted Development",
            evidence_ids=[ev_untrusted.id],
            status="pending_draft",
            first_seen_at=t0 + timedelta(minutes=1),
            last_updated_at=t0 + timedelta(minutes=1),
        )
        await repo.save_development(dev_bad)

        bad_decision_reqs: list[dict[str, Any]] = []
        llm_default, _ = make_test_llm(test_settings)
        bad_decision = make_decision_client(
            test_settings, always_pass=True, recorded_requests=bad_decision_reqs
        )

        # Run 1 fails all 4 cycles deterministically (0 Decision-1.1 calls!), attempt_count=1, 15m backoff.
        r_fail_1 = await run_research_author(
            test_settings, repo, llm=llm_default, decision_client=bad_decision, now=t0 + timedelta(minutes=5)
        )
        assert r_fail_1.status == "needs_review"
        assert r_fail_1.revisions == 3  # 4 total cycles!
        assert bad_decision_reqs == []  # Decision-1.1 NEVER called when deterministic validator fails!
        d1 = await repo.get_development(dev_bad.id)
        assert d1 is not None and d1.status == "failed" and d1.attempt_count == 1
        assert d1.next_retry_after == t0 + timedelta(minutes=20)

        # Run 2 after 15m backoff -> attempt_count=2, 30m backoff.
        t2 = t0 + timedelta(minutes=21)
        r_fail_2 = await run_research_author(
            test_settings, repo, llm=llm_default, decision_client=bad_decision, now=t2
        )
        assert r_fail_2.status == "needs_review"
        d2 = await repo.get_development(dev_bad.id)
        assert d2 is not None and d2.status == "failed" and d2.attempt_count == 2
        assert d2.next_retry_after == t2 + timedelta(minutes=30)

        # Run 3 after 30m backoff -> quarantined + UserNotification(kind="development_quarantined")!
        t3 = t2 + timedelta(minutes=31)
        r_fail_3 = await run_research_author(
            test_settings, repo, llm=llm_default, decision_client=bad_decision, now=t3
        )
        assert r_fail_3.status == "needs_review"
        assert r_fail_3.details["quarantined_development_ids"] == [dev_bad.id]
        d3 = await repo.get_development(dev_bad.id)
        assert d3 is not None and d3.status == "quarantined" and d3.quarantined_at == t3
        assert d3.quarantine_reason is not None

        notifs = await repo.list_notifications()
        dev_q_notifs = [n for n in notifs if n.kind == "development_quarantined"]
        assert len(dev_q_notifs) == 1
        assert dev_q_notifs[0].development_id == dev_bad.id
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_legacy_crawl_item_research_article_deserializes_cleanly(work_dir: Path) -> None:
    """Legacy ResearchArticle JSON without development_id/claims/evidence_refs/story_parent stays readable."""
    repo = LocalFileStorageRepository(work_dir)
    try:
        legacy_payload = {
            "id": "art-legacy-2025",
            "title": "Legacy Crawl-Based Insurance Brief",
            "published_at": "2025-11-15T12:00:00Z",
            "two_sentences": "Legacy sentence one. Legacy sentence two.",
            "two_paragraphs": "Legacy paragraph one.\n\nLegacy paragraph two.",
            "two_pages": "## Legacy Section\n\nLegacy detailed analysis.",
            "breadth_of_impact_score": 84,
            "novelty_score": 76,
            "importance_score": 80.8,
            "is_top_story_of_day": False,
            "is_new_highlight": False,
            "topics": ["Underwriting"],
            "source_site_ids": ["site-iii"],
            "source_urls": [{"title": "III Legacy", "url": "https://www.iii.org/legacy"}],
            "related_articles": [],
            "evaluation": {"passed": True, "revisions": 0, "model": "Microsoft-Decision-1.1"},
        }
        await repo.write_artifact("articles/art-legacy-2025.json", legacy_payload)

        loaded = await repo.get_article("art-legacy-2025")
        assert loaded is not None
        assert loaded.id == "art-legacy-2025"
        assert loaded.development_id is None
        assert loaded.claims == []
        assert loaded.evidence_refs == []
        assert loaded.story_parent_id is None
        assert any(a.id == "art-legacy-2025" for a in await repo.list_articles())
    finally:
        await repo.close()


def test_deterministic_citation_validator_pass_and_all_failure_modes() -> None:
    from outside_in_agents.helpers.citation_validator import (
        validate_article_citations,
        validate_trends_citations,
    )
    from outside_in_agents.helpers.models import EvidenceRecord

    now = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)
    ev_trusted = EvidenceRecord(
        id="ev-ok-1",
        facet="Regulatory shifts",
        claim="NAIC expanded AI governance audits to 24 states.",
        quote="Twenty-four states adopted the bulletin.",
        url="https://content.naic.org/newsroom/ai-24",
        title="NAIC Bulletin",
        domain="content.naic.org",
        site_id="site-naic",
        reported_published_at="2026-12-10",
        first_seen_at=now,
        sweep_run_id="sweep-1",
    )
    ev_unused = EvidenceRecord(
        id="ev-unused-2",
        facet="Regulatory shifts",
        claim="Unused reference.",
        quote="Unused quote.",
        url="https://www.iii.org/news/unused",
        title="Unused",
        domain="www.iii.org",
        site_id="site-iii",
        reported_published_at="2026-12-10",
        first_seen_at=now,
        sweep_run_id="sweep-1",
    )
    ev_untrusted = EvidenceRecord(
        id="ev-bad-3",
        facet="Regulatory shifts",
        claim="Untrusted blog claim.",
        quote="Untrusted quote.",
        url="https://untrusted-site.example.net/rumor",
        title="Untrusted",
        domain="untrusted-site.example.net",
        reported_published_at="2026-12-10",
        first_seen_at=now,
        sweep_run_id="sweep-1",
    )
    ev_map = {ev.id: ev for ev in (ev_trusted, ev_unused, ev_untrusted)}
    trusted_domains = ["naic.org", "www.iii.org"]

    # 1. Pass case
    ok = validate_article_citations(
        two_sentences="NAIC expanded AI governance audits to 24 states.",
        two_paragraphs="NAIC expanded AI governance audits to 24 states.",
        two_pages="## Overview\n\nNAIC expanded AI governance audits to 24 states.",
        claims=[
            {
                "sentence": "NAIC expanded AI governance audits to 24 states.",
                "evidence_ids": ["ev-ok-1"],
                "section": "two_sentences",
            },
            {
                "sentence": "NAIC expanded AI governance audits to 24 states.",
                "evidence_ids": ["ev-ok-1"],
                "section": "two_paragraphs",
            },
            {
                "sentence": "NAIC expanded AI governance audits to 24 states.",
                "evidence_ids": ["ev-ok-1"],
                "section": "two_pages",
            },
        ],
        evidence_by_id=ev_map,
        trusted_domains=trusted_domains,
        evidence_refs=["ev-ok-1"],
    )
    assert ok.passed is True

    # 2. Missing evidence ID
    missing_id = validate_article_citations(
        two_sentences="NAIC expanded AI governance audits to 24 states.",
        two_paragraphs="NAIC expanded AI governance audits to 24 states.",
        two_pages="NAIC expanded AI governance audits to 24 states.",
        claims=[
            {
                "sentence": "NAIC expanded AI governance audits to 24 states.",
                "evidence_ids": ["ev-unknown-999"],
                "section": "two_sentences",
            }
        ],
        evidence_by_id=ev_map,
        trusted_domains=trusted_domains,
    )
    assert missing_id.passed is False
    assert "ev-unknown-999" in missing_id.orphaned_evidence_ids

    # 3. Unmapped factual sentence
    unmapped = validate_article_citations(
        two_sentences="NAIC expanded AI governance audits to 24 states. Uncited second sentence.",
        two_paragraphs="NAIC expanded AI governance audits to 24 states.",
        two_pages="NAIC expanded AI governance audits to 24 states.",
        claims=[
            {
                "sentence": "NAIC expanded AI governance audits to 24 states.",
                "evidence_ids": ["ev-ok-1"],
                "section": "two_sentences",
            }
        ],
        evidence_by_id=ev_map,
        trusted_domains=trusted_domains,
    )
    assert unmapped.passed is False
    assert any("Uncited factual sentence" in issue for issue in unmapped.issues)

    # 4. Untrusted URL
    untrusted = validate_article_citations(
        two_sentences="Untrusted blog claim.",
        two_paragraphs="Untrusted blog claim.",
        two_pages="Untrusted blog claim.",
        claims=[
            {
                "sentence": "Untrusted blog claim.",
                "evidence_ids": ["ev-bad-3"],
                "section": "two_sentences",
            }
        ],
        evidence_by_id=ev_map,
        trusted_domains=trusted_domains,
    )
    assert untrusted.passed is False
    assert any("untrusted" in issue.lower() for issue in untrusted.issues)

    # 5. Orphaned reference ID (listed in evidence_refs but not cited by any claim)
    orphaned = validate_article_citations(
        two_sentences="NAIC expanded AI governance audits to 24 states.",
        two_paragraphs="NAIC expanded AI governance audits to 24 states.",
        two_pages="NAIC expanded AI governance audits to 24 states.",
        claims=[
            {
                "sentence": "NAIC expanded AI governance audits to 24 states.",
                "evidence_ids": ["ev-ok-1"],
                "section": "two_sentences",
            }
        ],
        evidence_by_id=ev_map,
        trusted_domains=trusted_domains,
        evidence_refs=["ev-ok-1", "ev-unused-2"],
    )
    assert orphaned.passed is False
    assert "ev-unused-2" in orphaned.orphaned_evidence_ids

    # 6. Trends validator pass & fail
    trends_ok = validate_trends_citations(
        spoken_script="Watch AI governance adoption expand across 24 states.",
        claims=[
            {
                "sentence": "Watch AI governance adoption expand across 24 states.",
                "evidence_ids": ["ev-ok-1"],
                "section": "trends_to_watch",
            }
        ],
        evidence_by_id=ev_map,
        trusted_domains=trusted_domains,
    )
    assert trends_ok.passed is True

    trends_fail = validate_trends_citations(
        spoken_script="Watch AI governance adoption expand across 24 states. Uncited claim here.",
        claims=[
            {
                "sentence": "Watch AI governance adoption expand across 24 states.",
                "evidence_ids": ["ev-ok-1"],
                "section": "trends_to_watch",
            }
        ],
        evidence_by_id=ev_map,
        trusted_domains=trusted_domains,
    )
    assert trends_fail.passed is False


@pytest.mark.asyncio
async def test_research_author_redrafting_merged_development_reuses_article_id(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    from outside_in_agents.helpers.models import Development, EvidenceRecord, FacetSweepRecord
    from outside_in_agents.helpers.storage import facet_key_for

    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    try:
        await repo.ensure_seeded()
        t0 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)

        ev1 = EvidenceRecord(
            id="ev-redraft-01",
            facet="Regulatory shifts",
            claim="NAIC expanded AI governance model bulletin reviews to 24 states.",
            quote="Twenty-four states now enforce the NAIC AI governance model bulletin.",
            url="https://content.naic.org/newsroom/ai-bulletin-24-states",
            title="NAIC AI Bulletin 24 States",
            domain="content.naic.org",
            site_id="site-naic",
            reported_published_at="2026-12-10",
            first_seen_at=t0,
            sweep_run_id="sweep-init-1",
            development_hint="NAIC AI governance bulletin expansion",
        )
        await repo.upsert_evidence_records([ev1])
        dev = Development(
            id="dev-redraft-01",
            facets=["Regulatory shifts"],
            title="NAIC AI governance bulletin expansion",
            summary_hint="State regulators expand AI governance reviews.",
            evidence_ids=[ev1.id],
            status="pending_draft",
            first_seen_at=t0,
            last_updated_at=t0,
        )
        await repo.save_development(dev)

        llm, _ = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True)

        # Pass 2 initial draft creates the first article and records dev.article_id.
        run1 = await run_research_author(test_settings, repo, llm=llm, decision_client=decision, now=t0)
        assert run1.status == "succeeded"
        original_article_id = run1.details["article_id"]
        assert original_article_id is not None

        drafted_dev = await repo.get_development(dev.id)
        assert drafted_dev is not None
        assert drafted_dev.status == "drafted"
        assert drafted_dev.article_id == original_article_id

        # Pass 1 merges new 48h evidence into the already-drafted development and resets pending_draft.
        t1 = t0 + timedelta(hours=4)
        ev2 = EvidenceRecord(
            id="ev-redraft-02",
            facet="Actuarial discoveries",
            claim="Carriers adopting NAIC AI governance audits shortened rate filing cycles by 15 percent.",
            quote="Rate filing approval cycles fell 15% for audited AI underwriting models.",
            url="https://www.iii.org/news/ai-governance-filing-speed",
            title="III AI Filing Speed Study",
            domain="www.iii.org",
            site_id="site-iii",
            reported_published_at="2026-12-11",
            first_seen_at=t1,
            sweep_run_id="sweep-merge-2",
            development_hint="NAIC AI governance bulletin expansion",
        )
        await repo.upsert_evidence_records([ev2])
        await repo.save_sweep_run(
            FacetSweepRecord(
                id="sweep-merge-2",
                facet="Actuarial discoveries",
                facet_key=facet_key_for("Actuarial discoveries"),
                started_at=t1 - timedelta(minutes=1),
                completed_at=t1,
                window_start=t1 - timedelta(hours=26),
                allowed_domains=["content.naic.org", "www.iii.org"],
                evidence_ids=[ev2.id],
                clustered=False,
            )
        )

        def _merge_cluster_builder(_sys: str, _data: dict[str, Any], _attempt: int) -> dict[str, Any]:
            return {
                "clusters": [
                    {
                        "existing_development_id": dev.id,
                        "title": "NAIC AI governance bulletin expansion",
                        "summary_hint": "Expanded NAIC AI governance audit and rate-filing coverage.",
                        "evidence_ids": [ev2.id],
                        "story_parent_id": None,
                        "story_parent_title": None,
                        "story_parent_article_id": None,
                    }
                ],
                "used_internet": False,
            }

        llm_cluster, _ = make_test_llm(test_settings, custom_draft_builder=_merge_cluster_builder)
        run_cluster = await run_research_author(
            test_settings, repo, llm=llm_cluster, decision_client=decision, now=t1
        )
        assert run_cluster.details["pass"] == "clustering"
        merged_dev = await repo.get_development(dev.id)
        assert merged_dev is not None
        assert merged_dev.status == "pending_draft"
        assert merged_dev.article_id == original_article_id
        # Cluster-scoped fallback MUST NOT self-link the merged development to its own article!
        assert merged_dev.story_parent_article_id != original_article_id
        assert merged_dev.story_parent_id != dev.id

        # Pass 2 re-drafts the merged development and REUSES original_article_id in place (no duplicate!).
        t2 = t1 + timedelta(minutes=5)
        run_redraft = await run_research_author(
            test_settings, repo, llm=llm, decision_client=decision, now=t2
        )
        assert run_redraft.status == "succeeded"
        assert run_redraft.details["pass"] == "drafting"
        assert run_redraft.details["article_id"] == original_article_id

        dev_articles = [a for a in await repo.list_articles() if a.development_id == dev.id]
        assert len(dev_articles) == 1
        assert dev_articles[0].id == original_article_id
        assert {ref.id for ref in dev_articles[0].evidence_refs} == {ev1.id, ev2.id}
        assert all(rel.id != original_article_id for rel in dev_articles[0].related_articles)
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_research_author_clustering_cluster_scoped_fiq_fallback_does_not_mislink_unrelated(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    from outside_in_agents.helpers.models import EvidenceRecord, FacetSweepRecord
    from outside_in_agents.helpers.storage import facet_key_for

    now = datetime(2026, 12, 11, 13, 0, tzinfo=UTC)
    ev_naic = EvidenceRecord(
        id="ev-scope-naic-01",
        facet="Regulatory shifts",
        claim="NAIC expanded AI governance model bulletin underwriting audits across 25 states.",
        quote="Twenty-five states adopted NAIC AI governance model bulletin underwriting audits.",
        url="https://content.naic.org/newsroom/ai-bulletin-25-states",
        title="NAIC AI Governance Model Bulletin Update",
        domain="content.naic.org",
        site_id="site-naic",
        reported_published_at="2026-12-11",
        first_seen_at=now,
        sweep_run_id="sweep-scope-01",
        development_hint="NAIC AI governance model bulletin audits",
    )
    ev_unrelated = EvidenceRecord(
        id="ev-scope-marine-02",
        facet="Regulatory shifts",
        claim="Rotterdam maritime syndicates launched autonomous container ship hull propeller policies.",
        quote="Autonomous cargo vessels gained specialized hull and propeller maritime coverage.",
        url="https://www.iii.org/news/autonomous-marine-cargo-hull",
        title="Autonomous Marine Cargo Vessel Hull Coverage",
        domain="www.iii.org",
        site_id="site-iii",
        reported_published_at="2026-12-11",
        first_seen_at=now,
        sweep_run_id="sweep-scope-01",
        development_hint="Autonomous marine cargo vessel hull coverage",
    )
    await seeded_storage.upsert_evidence_records([ev_naic, ev_unrelated])
    await seeded_storage.save_sweep_run(
        FacetSweepRecord(
            id="sweep-scope-01",
            facet="Regulatory shifts",
            facet_key=facet_key_for("Regulatory shifts"),
            started_at=now - timedelta(minutes=2),
            completed_at=now,
            window_start=now - timedelta(hours=26),
            allowed_domains=["content.naic.org", "www.iii.org"],
            evidence_ids=[ev_naic.id, ev_unrelated.id],
            clustered=False,
        )
    )

    # Emit two distinct clusters BOTH leaving story_parent unset -> Pass 1 must run cluster-scoped
    # Foundry IQ fallback so ONLY the matching NAIC cluster links to art-naic-ai-governance-2026!
    def _two_clusters_no_parent(_sys: str, _data: dict[str, Any], _attempt: int) -> dict[str, Any]:
        return {
            "clusters": [
                {
                    "existing_development_id": None,
                    "title": "NAIC AI Governance Model Bulletin Underwriting Audits",
                    "summary_hint": "State regulators expand NAIC AI governance model bulletin audits.",
                    "evidence_ids": [ev_naic.id],
                    "story_parent_id": None,
                    "story_parent_title": None,
                    "story_parent_article_id": None,
                },
                {
                    "existing_development_id": None,
                    "title": "Autonomous Marine Cargo Vessel Hull Coverage",
                    "summary_hint": "Maritime syndicates launch autonomous vessel hull policies.",
                    "evidence_ids": [ev_unrelated.id],
                    "story_parent_id": None,
                    "story_parent_title": None,
                    "story_parent_article_id": None,
                },
            ],
            "used_internet": False,
        }

    spy_fiq = _SpyFoundryIQ(test_settings, seeded_storage)
    llm, _ = make_test_llm(test_settings, custom_draft_builder=_two_clusters_no_parent)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_research_author(
        test_settings,
        seeded_storage,
        foundry_iq=spy_fiq,
        llm=llm,
        decision_client=decision,
        now=now,
    )
    assert run.status == "succeeded"
    assert run.details["pass"] == "clustering"

    devs = await seeded_storage.list_developments()
    naic_dev = next(d for d in devs if ev_naic.id in d.evidence_ids)
    marine_dev = next(d for d in devs if ev_unrelated.id in d.evidence_ids)

    assert naic_dev.story_parent_article_id == "art-naic-ai-governance-2026"
    assert naic_dev.story_parent_id == "art-naic-ai-governance-2026"
    assert marine_dev.story_parent_id is None
    assert marine_dev.story_parent_article_id is None
