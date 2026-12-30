"""Tests for Systems Thinking storage concurrency, leases, retention, alerts, and health metrics."""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import (
    AddendumRule,
    CandidateInspectionRecord,
    CrawlItem,
    SiteRecord,
    TopStoryRef,
    TopStoryStock,
    UserNotification,
    WorkflowRun,
)
from outside_in_agents.helpers.storage import (
    AzureBlobStorageRepository,
    LocalFileStorageRepository,
)


def _make_site(idx: int) -> SiteRecord:
    return SiteRecord(
        id=f"site-concurrent-{idx:02d}",
        name=f"Concurrent Publisher {idx}",
        domain=f"publisher-{idx}.example.org",
        url=f"https://publisher-{idx}.example.org/news",
        status="trusted",
        in_web_iq=True,
    )


def _make_crawl(
    idx: int,
    *,
    processed: bool = False,
    quarantined: bool = False,
    crawled_at: datetime | None = None,
) -> CrawlItem:
    ts = (
        (crawled_at or (datetime(2026, 12, 1, tzinfo=UTC) + timedelta(minutes=idx)))
        .isoformat()
        .replace("+00:00", "Z")
    )
    return CrawlItem(
        id=f"crawl-{idx:03d}",
        site_id="site-iii",
        site_name="III",
        url=f"https://www.iii.org/story-{idx}",
        title=f"Story {idx}",
        published_at=ts,
        crawled_at=ts,
        summary=f"Summary {idx}",
        full_text=f"Full body {idx}",
        processed_by_researcher=processed,
        quarantined=quarantined,
        quarantine_reason="Repeated failure" if quarantined else None,
    )


def _make_workflow_run(idx: int) -> WorkflowRun:
    ts = (datetime(2026, 12, 1, tzinfo=UTC) + timedelta(minutes=idx)).isoformat().replace("+00:00", "Z")
    return WorkflowRun(
        id=f"run-ret-{idx:03d}",
        workflow="news_scout",
        status="succeeded",
        started_at=ts,
        completed_at=ts,
        summary=f"Run {idx}",
    )


def test_concurrent_save_site_append_addendum_and_top_story_stock_lose_zero_updates(
    work_dir: Path,
) -> None:
    """Concurrent ThreadPoolExecutor RMW calls across separate event loops lose ZERO updates."""
    repo = LocalFileStorageRepository(work_dir)
    site_count = 20
    addendum_count = 16
    stock_updates = 12

    def _save_site_worker(idx: int) -> None:
        asyncio.run(repo.save_site(_make_site(idx)))

    def _append_addendum_worker(idx: int) -> None:
        rule = AddendumRule(
            id=f"add-conc-{idx:02d}",
            agent="research_author",
            rule_text=f"Concurrent research rule #{idx} requiring explicit reserve verification.",
            source_feedback_id=f"fb-conc-{idx:02d}",
        )
        asyncio.run(repo.append_addendum("research_author", rule, max_active=50))

    def _update_stock_worker(idx: int) -> None:
        ref = TopStoryRef(
            article_id=f"art-conc-{idx:02d}",
            title=f"Concurrent Top Story {idx}",
            published_at=f"2026-12-{(idx % 28) + 1:02d}T12:00:00Z",
            importance_score=80.0 + idx,
        )

        def _mutate_stock(stock: TopStoryStock) -> TopStoryStock:
            entries = [*stock.entries, ref]
            return stock.model_copy(
                update={
                    "max_size": 30,
                    "entries": entries,
                    "inflow_queue": [*stock.inflow_queue, ref],
                    "inflow_total": stock.inflow_total + 1,
                }
            )

        asyncio.run(repo.update_top_story_stock(_mutate_stock))

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs_sites = [pool.submit(_save_site_worker, i) for i in range(site_count)]
        futs_add = [pool.submit(_append_addendum_worker, i) for i in range(addendum_count)]
        futs_stock = [pool.submit(_update_stock_worker, i) for i in range(stock_updates)]
        for fut in [*futs_sites, *futs_add, *futs_stock]:
            fut.result()

    # Also verify concurrent direct `save_top_story_stock` calls never corrupt JSON or raise on Windows.
    def _direct_save_stock_worker(idx: int) -> None:
        stock = TopStoryStock(
            max_size=7,
            entries=[
                TopStoryRef(
                    article_id=f"art-direct-{idx:02d}",
                    title=f"Direct Stock {idx}",
                    published_at="2026-12-10T12:00:00Z",
                )
            ],
            inflow_total=idx + 1,
        )
        asyncio.run(repo.save_top_story_stock(stock))

    sites = asyncio.run(repo.list_sites())
    addendums = asyncio.run(repo.get_addendums("research_author"))
    stock = asyncio.run(repo.get_top_story_stock())

    assert len(sites) == site_count
    assert {s.id for s in sites} == {f"site-concurrent-{i:02d}" for i in range(site_count)}

    assert len(addendums) == addendum_count
    assert {r.id for r in addendums} == {f"add-conc-{i:02d}" for i in range(addendum_count)}

    assert stock.inflow_total == stock_updates
    assert {e.article_id for e in stock.entries} == {f"art-conc-{i:02d}" for i in range(stock_updates)}

    with ThreadPoolExecutor(max_workers=6) as pool:
        for fut in [pool.submit(_direct_save_stock_worker, i) for i in range(10)]:
            fut.result()
    final_stock = asyncio.run(repo.get_top_story_stock())
    assert len(final_stock.entries) == 1
    assert final_stock.entries[0].article_id.startswith("art-direct-")


@pytest.mark.asyncio
async def test_distributed_workflow_lease_lifecycle_and_expiration(work_dir: Path) -> None:
    repo = LocalFileStorageRepository(work_dir)
    t0 = datetime(2026, 12, 11, 10, 0, 0, tzinfo=UTC)

    # First runner acquires lease cleanly.
    assert await repo.acquire_workflow_lease("news_scout", "run-A", ttl_seconds=120, now=t0) is True
    active = await repo.list_active_leases(now=t0 + timedelta(seconds=10))
    assert [lease.workflow_name for lease in active] == ["news_scout"]
    assert active[0].owner_run_id == "run-A"

    # Competing runner is rejected while lease is active.
    assert (
        await repo.acquire_workflow_lease(
            "news_scout", "run-B", ttl_seconds=120, now=t0 + timedelta(seconds=30)
        )
        is False
    )

    # Same owner can renew its own lease.
    assert (
        await repo.acquire_workflow_lease(
            "news_scout", "run-A", ttl_seconds=120, now=t0 + timedelta(seconds=30)
        )
        is True
    )

    # Non-owner release MUST be ignored!
    await repo.release_workflow_lease("news_scout", "run-B", now=t0 + timedelta(seconds=40))
    assert (
        await repo.acquire_workflow_lease(
            "news_scout", "run-B", ttl_seconds=120, now=t0 + timedelta(seconds=45)
        )
        is False
    )

    # Owner release frees the lease immediately.
    await repo.release_workflow_lease("news_scout", "run-A", now=t0 + timedelta(seconds=50))
    assert await repo.list_active_leases(now=t0 + timedelta(seconds=50)) == []
    assert (
        await repo.acquire_workflow_lease(
            "news_scout", "run-B", ttl_seconds=60, now=t0 + timedelta(seconds=51)
        )
        is True
    )

    # Expired lease can be reclaimed without manual release.
    t_expired = t0 + timedelta(seconds=200)
    assert await repo.list_active_leases(now=t_expired) == []
    assert await repo.acquire_workflow_lease("news_scout", "run-C", ttl_seconds=60, now=t_expired) is True
    active_after = await repo.list_active_leases(now=t_expired + timedelta(seconds=5))
    assert len(active_after) == 1
    assert active_after[0].owner_run_id == "run-C"


@pytest.mark.asyncio
async def test_addendum_capacity_cap_retires_oldest_active_rule(work_dir: Path) -> None:
    settings = Settings(local_data_dir=str(work_dir), max_active_addendums_per_agent=3)
    repo = LocalFileStorageRepository(work_dir, settings=settings)

    base = datetime(2026, 12, 1, 8, 0, 0, tzinfo=UTC)
    for idx in range(5):
        rule = AddendumRule(
            id=f"add-cap-{idx}",
            agent="research_author",
            rule_text=f"Rule {idx}",
            source_feedback_id=f"fb-{idx}",
            created_at=(base + timedelta(hours=idx)).isoformat().replace("+00:00", "Z"),
            active=True,
        )
        await repo.append_addendum("research_author", rule)

    all_rules = await repo.get_addendums("research_author")
    active_rules = [r for r in all_rules if r.active]
    retired_rules = [r for r in all_rules if not r.active]

    assert [r.id for r in active_rules] == ["add-cap-2", "add-cap-3", "add-cap-4"]
    assert [r.id for r in retired_rules] == ["add-cap-0", "add-cap-1"]
    assert all(r.retired_reason == "capacity_cap" and r.retired_at is not None for r in retired_rules)


@pytest.mark.asyncio
async def test_workflow_runs_crawled_items_and_notifications_retention_pruning(work_dir: Path) -> None:
    settings = Settings(
        local_data_dir=str(work_dir),
        max_workflow_runs_retained=3,
        max_crawled_items_retained=4,
        max_notifications_retained=3,
    )
    repo = LocalFileStorageRepository(work_dir, settings=settings)

    # 1. Workflow runs retention keeps 3 newest.
    for idx in range(6):
        await repo.save_workflow_run(_make_workflow_run(idx))
    retained_runs = await repo.list_workflow_runs()
    assert len(retained_runs) == 3
    assert [r.id for r in retained_runs] == ["run-ret-005", "run-ret-004", "run-ret-003"]

    # 2. Crawl items retention prunes oldest processed/quarantined first and NEVER drops unprocessed backlog.
    # Add 3 processed + 1 quarantined + 3 active unprocessed (= 7 total, cap = 4 -> 3 processed/quarantined pruned, all 3 unprocessed kept!).
    await repo.save_crawl_item(_make_crawl(1, processed=True))
    await repo.save_crawl_item(_make_crawl(2, quarantined=True))
    await repo.save_crawl_item(_make_crawl(3, processed=True))
    await repo.save_crawl_item(_make_crawl(4, processed=True))
    await repo.save_crawl_item(_make_crawl(5, processed=False))
    await repo.save_crawl_item(_make_crawl(6, processed=False))
    await repo.save_crawl_item(_make_crawl(7, processed=False))

    retained_crawls = await repo.list_crawl_items()
    unprocessed_ids = {c.id for c in retained_crawls if not c.processed_by_researcher and not c.quarantined}
    assert unprocessed_ids == {"crawl-005", "crawl-006", "crawl-007"}
    assert len(retained_crawls) == 4

    # Even if unprocessed backlog itself exceeds cap, active unprocessed items are NEVER dropped.
    await repo.save_crawl_item(_make_crawl(8, processed=False))
    await repo.save_crawl_item(_make_crawl(9, processed=False))
    all_after = await repo.list_crawl_items()
    assert {c.id for c in all_after} == {"crawl-005", "crawl-006", "crawl-007", "crawl-008", "crawl-009"}

    # 3. Notifications retention prunes oldest acknowledged notifications first.
    t0 = datetime(2026, 12, 10, 0, 0, 0, tzinfo=UTC)
    for idx, ack in [(1, True), (2, False), (3, True), (4, False)]:
        await repo.save_notification(
            UserNotification(
                id=f"notif-{idx}",
                kind="system_health",
                title=f"Notice {idx}",
                message=f"Body {idx}",
                created_at=t0 + timedelta(minutes=idx),
                acknowledged=ack,
                acknowledged_at=(t0 + timedelta(minutes=idx)) if ack else None,
            )
        )
    retained_notifs = await repo.list_notifications(include_acknowledged=True)
    assert len(retained_notifs) == 3
    assert {n.id for n in retained_notifs} == {"notif-2", "notif-3", "notif-4"}


@pytest.mark.asyncio
async def test_acknowledged_paused_sites_excluded_from_unreachable_alerts(work_dir: Path) -> None:
    repo = LocalFileStorageRepository(work_dir)
    now = datetime.now(UTC)

    await repo.save_sites(
        [
            SiteRecord(
                id="site-ack-paused",
                name="Acknowledged Paused Site",
                domain="ack.example.org",
                url="https://ack.example.org/",
                status="trusted",
                paused=True,
                consecutive_error_days=5,
                alert_acknowledged=True,
                alert_acknowledged_at=now,
            ),
            SiteRecord(
                id="site-unack-paused",
                name="Unacknowledged Paused Site",
                domain="unack-paused.example.org",
                url="https://unack-paused.example.org/",
                status="trusted",
                paused=True,
                consecutive_error_days=4,
                alert_acknowledged=False,
            ),
            SiteRecord(
                id="site-unack-3days",
                name="Degraded 3-Day Site",
                domain="degraded.example.org",
                url="https://degraded.example.org/",
                status="trusted",
                paused=False,
                consecutive_error_days=3,
                alert_acknowledged=False,
            ),
            SiteRecord(
                id="site-healthy",
                name="Healthy Site",
                domain="healthy.example.org",
                url="https://healthy.example.org/",
                status="trusted",
                paused=False,
                consecutive_error_days=0,
            ),
        ]
    )

    alerts = await repo.get_unreachable_alerts(threshold_days=3)
    assert [a.site_id for a in alerts] == ["site-unack-paused", "site-unack-3days"]


@pytest.mark.asyncio
async def test_cleanup_orphaned_podcast_segments(work_dir: Path) -> None:
    repo = LocalFileStorageRepository(work_dir)
    await repo.write_binary("podcasts/segments/ep-valid-1/intro.mp3", b"abc", content_type="audio/mpeg")
    await repo.write_binary("podcasts/segments/ep-valid-1/story-1.mp3", b"def", content_type="audio/mpeg")
    await repo.write_binary("podcasts/segments/ep-orphan-a/intro.mp3", b"ghi", content_type="audio/mpeg")
    await repo.write_binary("podcasts/segments/ep-orphan-b/story-1.mp3", b"jkl", content_type="audio/mpeg")

    deleted = await repo.cleanup_orphaned_podcast_segments({"ep-valid-1"})
    assert deleted == 2
    assert await repo.read_binary("podcasts/segments/ep-valid-1/intro.mp3") == b"abc"
    assert await repo.read_binary("podcasts/segments/ep-valid-1/story-1.mp3") == b"def"
    assert await repo.read_binary("podcasts/segments/ep-orphan-a/intro.mp3") is None
    assert await repo.read_binary("podcasts/segments/ep-orphan-b/story-1.mp3") is None


@pytest.mark.asyncio
async def test_candidate_inspections_and_system_health_metrics(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    now = datetime.now(UTC)
    await seeded_storage.record_candidate_inspection(
        CandidateInspectionRecord(
            domain="Example.ORG",
            url="https://example.org/news",
            last_inspected_at=now,
            outcome="rejected_low_relevance",
            cooldown_until=now + timedelta(hours=24),
        )
    )
    inspections = await seeded_storage.get_candidate_inspections()
    assert "example.org" in inspections
    assert inspections["example.org"].outcome == "rejected_low_relevance"

    await seeded_storage.acquire_workflow_lease("research_author", "run-health-1", ttl_seconds=120)
    await seeded_storage.save_notification(
        UserNotification(
            id="notif-health-1",
            kind="quarantine_alert",
            severity="warning",
            title="Quarantined item",
            message="One crawl item reached max retry attempts.",
            created_at=now,
        )
    )
    await seeded_storage.save_crawl_item(_make_crawl(99, quarantined=True))

    metrics = await seeded_storage.get_system_health_metrics(test_settings)
    assert metrics.active_trusted_sites >= 1
    assert metrics.paused_sites == 1  # seeded paused site
    assert metrics.unprocessed_crawl_items == 1  # seeded unprocessed item
    assert metrics.oldest_unprocessed_age_minutes is not None
    assert metrics.quarantined_crawl_items == 1
    assert metrics.top_story_stock_capacity == 7
    assert metrics.active_addendums_by_agent["research_author"] == 1
    assert metrics.unacknowledged_notifications == 1
    assert metrics.active_leases == ["research_author"]
    assert len(metrics.eval_trends) >= 5


@pytest.mark.asyncio
async def test_azure_blob_update_json_uses_etag_optimistic_concurrency_and_retries() -> None:
    """Verify AzureBlobStorageRepository.update_json uses IfMissing / IfNotModified and retries on conflict."""

    class _FakeDownloader:
        def __init__(self, payload: bytes, etag: str) -> None:
            self._payload = payload
            self.properties = SimpleNamespace(etag=etag)

        async def readall(self) -> bytes:
            return self._payload

    class _FakeBlobClient:
        def __init__(self, store: dict[str, tuple[bytes, int]], key: str) -> None:
            self._store = store
            self._key = key
            self.upload_calls: list[dict[str, Any]] = []
            self.fail_next_conflict = False

        async def download_blob(self) -> _FakeDownloader:
            if self._key not in self._store:
                raise ResourceNotFoundError("not found")
            data, version = self._store[self._key]
            return _FakeDownloader(data, etag=f'"v{version}"')

        async def upload_blob(self, data: bytes, **kwargs: Any) -> None:
            self.upload_calls.append(dict(kwargs))
            mc = kwargs.get("match_condition")
            etag = kwargs.get("etag")
            if self.fail_next_conflict:
                self.fail_next_conflict = False
                if mc == MatchConditions.IfMissing:
                    self._store[self._key] = (json.dumps({"items": ["other"]}).encode("utf-8"), 1)
                    raise ResourceExistsError("already exists")
                raise ResourceModifiedError("etag mismatch")
            if mc == MatchConditions.IfMissing:
                if self._key in self._store:
                    raise ResourceExistsError("already exists")
                self._store[self._key] = (data, 1)
            elif mc == MatchConditions.IfNotModified:
                cur_data, cur_ver = self._store[self._key]
                del cur_data
                if etag != f'"v{cur_ver}"':
                    raise ResourceModifiedError("etag mismatch")
                self._store[self._key] = (data, cur_ver + 1)
            else:
                self._store[self._key] = (data, 1)

    store: dict[str, tuple[bytes, int]] = {}
    fake_blob = _FakeBlobClient(store, "state/test.json")
    fake_blob.fail_next_conflict = True

    repo = object.__new__(AzureBlobStorageRepository)
    repo._settings = Settings()
    repo._container_checked = True
    repo._container_client = SimpleNamespace(get_blob_client=lambda _k: fake_blob)

    def _append_item(current: Any | None) -> dict[str, Any]:
        items = list((current or {}).get("items") or [])
        items.append("mine")
        return {"items": items}

    result = await repo.update_json("state/test.json", _append_item)
    assert result == {"items": ["other", "mine"]}
    assert len(fake_blob.upload_calls) == 2
    assert fake_blob.upload_calls[0]["match_condition"] == MatchConditions.IfMissing
    assert fake_blob.upload_calls[1]["match_condition"] == MatchConditions.IfNotModified
    assert fake_blob.upload_calls[1]["etag"] == '"v1"'


def test_config_loads_all_systems_thinking_env_overrides() -> None:
    cfg = Settings.from_env(
        {
            "OUTSIDE_IN_EVAL_TREND_WINDOW_SIZE": "30",
            "OUTSIDE_IN_EVAL_TREND_THRESHOLD": "16",
            "OUTSIDE_IN_EVAL_TREND_COOLDOWN_RUNS": "12",
            "OUTSIDE_IN_MAX_ACTIVE_ADDENDUMS": "25",
            "OUTSIDE_IN_WORKFLOW_LEASE_TTL_SECONDS": "600",
            "OUTSIDE_IN_NEWS_SCOUT_SITE_COOLDOWN_MINUTES": "45",
            "OUTSIDE_IN_SITE_SCOUT_CANDIDATE_COOLDOWN_HOURS": "48",
            "OUTSIDE_IN_RESEARCH_MAX_ITEM_FAILURES": "5",
            "OUTSIDE_IN_RESEARCH_RETRY_BACKOFF_MINUTES": "30",
            "OUTSIDE_IN_MAX_LINKED_SITES_PER_PARENT": "8",
            "OUTSIDE_IN_MAX_TRUST_PROPAGATION_DEPTH": "2",
            "OUTSIDE_IN_MAX_WORKFLOW_RUNS_RETAINED": "150",
            "OUTSIDE_IN_MAX_CRAWLED_ITEMS_RETAINED": "400",
            "OUTSIDE_IN_MAX_NOTIFICATIONS_RETAINED": "80",
        }
    )
    assert cfg.eval_trend_window_size == 30
    assert cfg.eval_trend_threshold == 16
    assert cfg.eval_trend_cooldown_runs == 12
    assert cfg.max_active_addendums_per_agent == 25
    assert cfg.workflow_lease_ttl_seconds == 600
    assert cfg.news_scout_site_cooldown_minutes == 45
    assert cfg.site_scout_candidate_cooldown_hours == 48
    assert cfg.research_max_item_failures == 5
    assert cfg.research_retry_backoff_minutes == 30
    assert cfg.max_linked_sites_per_parent == 8
    assert cfg.max_trust_propagation_depth == 2
    assert cfg.max_workflow_runs_retained == 150
    assert cfg.max_crawled_items_retained == 400
    assert cfg.max_notifications_retained == 80
