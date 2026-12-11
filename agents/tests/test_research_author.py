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
