"""Durable storage abstraction for Outside-in Insights (Local JSON & Azure Blob Storage).

All inter-agent artifacts are persisted to durable storage rather than passed
in memory across workflow edges:
- config/goals.json
- sites/registry.json
- addendums/{agent}.json
- crawls/{site_id}/{item_id}.json
- crawls/_index.json
- articles/{article_id}.json
- feedback/{feedback_id}.json
- workflows/{ts_compact}_{run_id}.json (backwards-compatible with legacy workflows/{run_id}.json)
- workflow_heartbeats/{workflow_name}.json
- leases/{workflow_name}.json
- eval_trends/{agent_name}.json
- notifications/notifications.json
- site_scout/inspections.json
- site_scout/companion_candidates.json
- evidence/{evidence_id}.json
- evidence/_index.json
- news_scout/sweeps/{sweep_id}.json
- news_scout/sweeps/_index.json
- news_scout/facet_cooldowns.json
- developments/{development_id}.json
- developments/_index.json
- podcast/top_story_stock.json
- podcast/voice_rotation.json
- podcasts/episodes/{episode_id}.json
- podcasts/audio/{episode_id}.mp3
- podcasts/segments/{episode_id}/*.mp3
- personas/profiles.json
- personas/{persona_id}/workspace.json
- actions/reviews/{review_id}.json
- actions/reviews/_index.json
- actions/items/{action_id}.json
- actions/items/_index.json
- actions/artifacts/{action_id}/{filename}
- state/last_user.json
- contexts/{workflow}/{run_id}/*.json
- drafts/{workflow}/{run_id}/*.json
- evaluations/{workflow}/{run_id}/*.json
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import mimetypes
import os
import re
import threading
import time
import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, TypeAdapter

from outside_in_agents.helpers.auth import get_entra_credential
from outside_in_agents.helpers.citation_validator import (
    canonicalize_host,
    compute_evidence_dedupe_key,
    strip_www,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import (
    ActionItem,
    ActionReviewRecord,
    AddendumRule,
    CandidateInspectionRecord,
    CompanionCandidateRecord,
    CrawlItem,
    Development,
    DevelopmentStatus,
    EvalRunOutcome,
    EvalTrendState,
    EvidenceRecord,
    FacetCooldownRecord,
    FacetSweepRecord,
    FeedbackRecord,
    GoalConfig,
    LastUserProfile,
    PersonaId,
    PersonaProfile,
    PersonaWorkspace,
    PodcastEpisode,
    ResearchArticle,
    SiteRecord,
    SiteStatus,
    SystemHealthMetrics,
    TopStoryStock,
    UnreachableAlert,
    UserNotification,
    VoiceRotationState,
    WorkflowLease,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.helpers.persona_seed_data import build_seed_personas, build_seed_workspace
from outside_in_agents.helpers.seed_data import build_initial_trusted_sites, build_seed_goals

TModel = TypeVar("TModel", bound=BaseModel)

KNOWN_AGENTS: tuple[str, ...] = (
    "news_scout",
    "trusted_site_scout",
    "research_author",
    "feedback_provider",
    "podcast_producer",
    "action_agent",
)

_SITES_ADAPTER = TypeAdapter(list[SiteRecord])
_ADDENDUMS_ADAPTER = TypeAdapter(list[AddendumRule])
_NOTIFICATIONS_ADAPTER = TypeAdapter(list[UserNotification])
_INSPECTIONS_ADAPTER = TypeAdapter(dict[str, CandidateInspectionRecord])
_FACET_COOLDOWNS_ADAPTER = TypeAdapter(dict[str, FacetCooldownRecord])
_COMPANION_CANDIDATES_ADAPTER = TypeAdapter(dict[str, CompanionCandidateRecord])
_PERSONAS_ADAPTER = TypeAdapter(list[PersonaProfile])
_VALID_PERSONA_IDS: frozenset[str] = frozenset(p.id for p in build_seed_personas())

_PATH_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.RLock] = {}

_WORKFLOW_TS_KEY_RE = re.compile(r"^workflows/(\d{8}T\d{12}Z)_(.+)\.json$")
_CRAWL_INDEX_KEY = "crawls/_index.json"
_EVIDENCE_INDEX_KEY = "evidence/_index.json"
_SWEEP_INDEX_KEY = "news_scout/sweeps/_index.json"
_FACET_COOLDOWNS_KEY = "news_scout/facet_cooldowns.json"
_COMPANION_CANDIDATES_KEY = "site_scout/companion_candidates.json"
_DEVELOPMENT_INDEX_KEY = "developments/_index.json"
_PERSONA_PROFILES_KEY = "personas/profiles.json"
_ACTION_REVIEWS_INDEX_KEY = "actions/reviews/_index.json"
_ACTION_ITEMS_INDEX_KEY = "actions/items/_index.json"


def facet_key_for(facet: str) -> str:
    """Compute a deterministic storage-safe key for an owner goal facet string."""
    normalized = " ".join((facet or "").strip().lower().split())
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")[:32] or "facet"
    digest = hashlib.sha256(normalized.encode()).hexdigest()[:10]
    return f"facet-{slug}-{digest}"


def _parse_workflow_key_timestamp(key: str) -> tuple[datetime, str] | None:
    """Parse `(started_at_utc, run_id_part)` from a timestamp-prefixed workflow key, or None if legacy."""
    match = _WORKFLOW_TS_KEY_RE.match(key)
    if not match:
        return None
    ts_str, run_id_part = match.group(1), match.group(2)
    try:
        dt = datetime.strptime(ts_str, "%Y%m%dT%H%M%S%fZ").replace(tzinfo=UTC)
    except ValueError:
        return None
    return dt, run_id_part


class _SkipWriteType:
    """Internal sentinel returned by an `update_json` mutator to skip writing."""


_SKIP_WRITE = _SkipWriteType()


def _get_path_lock(path: Path) -> threading.RLock:
    """Return a process-wide reentrant lock for a normalized filesystem path."""
    key = os.path.normcase(os.path.abspath(str(path)))
    with _PATH_LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PATH_LOCKS[key] = lock
        return lock


def _as_utc(value: datetime | str | None) -> datetime | None:
    """Parse or normalize a datetime/ISO timestamp into a timezone-aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        dt = value
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _safe_segment(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in value.strip())
    if not cleaned or cleaned in {".", ".."} or "/" in cleaned or "\\" in cleaned:
        raise ValueError(f"Unsafe storage path segment: {value!r}")
    return cleaned


def normalize_storage_key(key: str) -> str:
    """Validate and normalize a logical POSIX-style storage key (prevents traversal)."""
    raw = (key or "").strip().replace("\\", "/").lstrip("/")
    if not raw:
        raise ValueError("Storage artifact path must not be empty.")
    parts = [part for part in raw.split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        raise ValueError(f"Unsafe storage artifact path: {key!r}")
    safe_parts = [_safe_segment(part) for part in parts]
    return "/".join(safe_parts)


class StorageRepository(ABC):
    """Async durable repository shared by LocalFile and AzureBlob backends."""

    _settings: Settings | None = None

    def _retention_settings(self) -> Settings:
        return self._settings if self._settings is not None else Settings()

    @abstractmethod
    async def _read_json(self, key: str) -> Any | None:
        """Read and parse JSON at logical key, or return None if missing."""

    @abstractmethod
    async def _write_json(self, key: str, payload: Any) -> None:
        """Persist JSON atomically at logical key."""

    @abstractmethod
    async def update_json(
        self,
        path: str,
        mutator: Callable[[Any | None], Any],
    ) -> Any:
        """Atomically read-modify-write JSON at logical path under concurrency control."""

    @abstractmethod
    async def _list_keys(self, prefix: str) -> list[str]:
        """List logical JSON keys under prefix (POSIX forward-slash separated)."""

    @abstractmethod
    async def _list_all_keys(self, prefix: str) -> list[str]:
        """List all logical keys (JSON and binary) under prefix."""

    @abstractmethod
    async def write_binary(
        self,
        path: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        """Persist binary bytes (e.g., MP3 audio) and return its normalized logical path."""

    @abstractmethod
    async def read_binary(self, path: str) -> bytes | None:
        """Read binary bytes at logical path, or return None if missing."""

    @abstractmethod
    async def get_binary_metadata(self, path: str) -> tuple[int, str] | None:
        """Return (size_bytes, content_type) for a binary blob, or None if missing."""

    @abstractmethod
    def iter_binary_range(
        self,
        path: str,
        start: int,
        end: int,
        chunk_size: int = 65536,
    ) -> AsyncIterator[bytes]:
        """Stream an inclusive byte range [start, end] from a binary blob in bounded chunks."""

    @abstractmethod
    async def delete_blob(self, path: str) -> bool:
        """Delete a JSON or binary blob at logical path; return True if deleted."""

    @abstractmethod
    async def close(self) -> None:
        """Release underlying clients/credentials."""

    async def read_artifact(self, path: str) -> Any | None:
        """Read a durable JSON artifact written to disk or Azure Blob Storage."""
        return await self._read_json(normalize_storage_key(path))

    async def write_artifact(self, path: str, payload: Any) -> str:
        """Persist a durable JSON artifact and return its normalized storage path."""
        key = normalize_storage_key(path)
        await self._write_json(key, payload)
        return key

    async def list_artifacts(self, prefix: str) -> list[str]:
        """List durable JSON artifact keys under a logical prefix."""
        norm = normalize_storage_key(prefix.rstrip("/")) + "/" if prefix.strip("/") else ""
        return await self._list_keys(norm)

    async def ensure_seeded(self) -> bool:
        """Seed ONLY Owner Goals, initial Web IQ trusted sites, and fixed Insurance personas/workspaces.

        Never seeds demo articles, fake suggested sites, fake unreachable alerts,
        fake crawl items, fake actions, or fake workflow history, and never
        overwrites existing user or workspace state.
        """
        seeded_any = False

        existing_goals = await self._read_json("config/goals.json")
        if existing_goals is None:
            await self.save_goals(build_seed_goals())
            seeded_any = True

        existing_sites = await self._read_json("sites/registry.json")
        if existing_sites is None:
            await self.save_sites(build_initial_trusted_sites())
            seeded_any = True

        seed_personas = build_seed_personas()
        existing_personas = await self._read_json(_PERSONA_PROFILES_KEY)
        if existing_personas is None:
            await self._write_json(
                _PERSONA_PROFILES_KEY,
                [p.model_dump(mode="json") for p in seed_personas],
            )
            seeded_any = True

        for persona in seed_personas:
            ws_key = f"personas/{_safe_segment(persona.id)}/workspace.json"
            if await self._read_json(ws_key) is None:
                workspace = build_seed_workspace(persona.id)
                await self._write_json(ws_key, workspace.model_dump(mode="json"))
                seeded_any = True

        return seeded_any

    async def get_goals(self) -> GoalConfig:
        raw = await self._read_json("config/goals.json")
        if raw is None:
            goals = build_seed_goals()
            await self.save_goals(goals)
            return goals
        return GoalConfig.model_validate(raw)

    async def save_goals(self, goals: GoalConfig) -> GoalConfig:
        await self._write_json("config/goals.json", goals.model_dump(mode="json"))
        return goals

    async def list_sites(self, status: SiteStatus | None = None) -> list[SiteRecord]:
        raw = await self._read_json("sites/registry.json")
        if raw is None:
            return []
        sites = _SITES_ADAPTER.validate_python(raw)
        if status is not None:
            return [site for site in sites if site.status == status]
        return sites

    async def get_site(self, site_id: str) -> SiteRecord | None:
        for site in await self.list_sites():
            if site.id == site_id:
                return site
        return None

    async def save_sites(self, sites: list[SiteRecord]) -> list[SiteRecord]:
        payload = [site.model_dump(mode="json") for site in sites]
        await self.update_json("sites/registry.json", lambda _current: payload)
        return sites

    async def save_site(self, site: SiteRecord) -> SiteRecord:
        def _mutate(raw: Any | None) -> list[dict[str, Any]]:
            sites = _SITES_ADAPTER.validate_python(raw) if raw is not None else []
            replaced = False
            updated: list[SiteRecord] = []
            for existing in sites:
                if existing.id == site.id:
                    updated.append(site)
                    replaced = True
                else:
                    updated.append(existing)
            if not replaced:
                updated.append(site)
            return [s.model_dump(mode="json") for s in updated]

        await self.update_json("sites/registry.json", _mutate)
        return site

    async def delete_site(self, site_id: str) -> bool:
        deleted = [False]

        def _mutate(raw: Any | None) -> Any:
            deleted[0] = False
            if raw is None:
                return _SKIP_WRITE
            sites = _SITES_ADAPTER.validate_python(raw)
            remaining = [s for s in sites if s.id != site_id]
            if len(remaining) == len(sites):
                return _SKIP_WRITE
            deleted[0] = True
            return [s.model_dump(mode="json") for s in remaining]

        await self.update_json("sites/registry.json", _mutate)
        return deleted[0]

    async def list_unreachable_alerts(self, threshold_days: int = 3) -> list[UnreachableAlert]:
        sites = await self.list_sites(status="trusted")
        alerts: list[UnreachableAlert] = []
        for site in sites:
            if site.alert_acknowledged:
                continue
            if site.paused or site.consecutive_error_days >= threshold_days:
                alerts.append(
                    UnreachableAlert(
                        site_id=site.id,
                        site_name=site.name,
                        url=site.url,
                        consecutive_error_days=max(site.consecutive_error_days, 1),
                        last_error=site.last_error,
                        paused=site.paused,
                        first_failed_at=site.first_failed_at,
                        last_attempted_at=site.last_attempted_at,
                    )
                )
        alerts.sort(key=lambda a: (-a.consecutive_error_days, a.site_name.lower()))
        return alerts

    async def get_unreachable_alerts(self, threshold_days: int = 3) -> list[UnreachableAlert]:
        """Alias for `list_unreachable_alerts` excluding acknowledged paused sites."""
        return await self.list_unreachable_alerts(threshold_days=threshold_days)

    async def get_addendums(self, agent: str) -> list[AddendumRule]:
        raw = await self._read_json(f"addendums/{_safe_segment(agent)}.json")
        if raw is None:
            return []
        return _ADDENDUMS_ADAPTER.validate_python(raw)

    async def get_all_addendums(self) -> dict[str, list[AddendumRule]]:
        result: dict[str, list[AddendumRule]] = {}
        for agent in KNOWN_AGENTS:
            result[agent] = await self.get_addendums(agent)
        return result

    async def save_addendums(self, agent: str, rules: list[AddendumRule]) -> list[AddendumRule]:
        payload = [rule.model_dump(mode="json") for rule in rules]
        await self.update_json(f"addendums/{_safe_segment(agent)}.json", lambda _current: payload)
        return rules

    async def append_addendum(
        self,
        agent: str,
        rule: AddendumRule,
        *,
        max_active: int | None = None,
    ) -> list[AddendumRule]:
        cap = max(
            1,
            int(
                max_active
                if max_active is not None
                else self._retention_settings().max_active_addendums_per_agent
            ),
        )

        def _mutate(raw: Any | None) -> list[dict[str, Any]]:
            existing = _ADDENDUMS_ADAPTER.validate_python(raw) if raw is not None else []
            existing.append(rule)
            active_indices = [idx for idx, item in enumerate(existing) if item.active]
            if len(active_indices) > cap:
                now_dt = datetime.now(UTC)
                overflow = len(active_indices) - cap
                # Retire oldest active rules first (preserving the newly appended rule).
                candidates = [idx for idx in active_indices if idx != len(existing) - 1]
                candidates.sort(
                    key=lambda idx: (
                        _as_utc(existing[idx].created_at) or datetime.min.replace(tzinfo=UTC),
                        idx,
                    )
                )
                for idx in candidates[:overflow]:
                    existing[idx] = existing[idx].model_copy(
                        update={
                            "active": False,
                            "retired_at": now_dt,
                            "retired_reason": "capacity_cap",
                        }
                    )
            return [r.model_dump(mode="json") for r in existing]

        updated_raw = await self.update_json(f"addendums/{_safe_segment(agent)}.json", _mutate)
        return _ADDENDUMS_ADAPTER.validate_python(updated_raw)

    async def revert_addendum_rule(
        self,
        agent: str,
        addendum_id: str,
        *,
        reason: str = "reverted_by_owner",
        reactivate_superseded_id: str | None = None,
    ) -> AddendumRule | None:
        reverted_box: list[AddendumRule | None] = [None]

        def _mutate(raw: Any | None) -> Any:
            reverted_box[0] = None
            if raw is None:
                return _SKIP_WRITE
            rules = _ADDENDUMS_ADAPTER.validate_python(raw)
            now_dt = datetime.now(UTC)
            changed = False
            for idx, existing in enumerate(rules):
                if existing.id == addendum_id:
                    updated_rule = existing.model_copy(
                        update={
                            "active": False,
                            "retired_at": existing.retired_at or now_dt,
                            "retired_reason": reason,
                        }
                    )
                    rules[idx] = updated_rule
                    reverted_box[0] = updated_rule
                    changed = True
                    break
            if not changed:
                return _SKIP_WRITE
            if reactivate_superseded_id and reactivate_superseded_id != addendum_id:
                for idx, existing in enumerate(rules):
                    if (
                        existing.id == reactivate_superseded_id
                        and existing.retired_reason == "superseded_by_eval_trend"
                    ):
                        rules[idx] = existing.model_copy(
                            update={
                                "active": True,
                                "retired_at": None,
                                "retired_reason": None,
                            }
                        )
                        break
            return [r.model_dump(mode="json") for r in rules]

        await self.update_json(f"addendums/{_safe_segment(agent)}.json", _mutate)
        return reverted_box[0]

    async def retire_addendum_rule(
        self,
        agent: str,
        addendum_id: str,
        *,
        reason: str = "superseded_by_eval_trend",
    ) -> AddendumRule | None:
        """Retire an active addendum rule (for example when superseded by eval-trend refinement)."""
        return await self.revert_addendum_rule(agent, addendum_id, reason=reason)

    async def list_crawl_items(
        self,
        *,
        unprocessed_only: bool = False,
        site_id: str | None = None,
    ) -> list[CrawlItem]:
        prefix = f"crawls/{_safe_segment(site_id)}/" if site_id else "crawls/"
        keys = [
            k
            for k in await self._list_keys(prefix)
            if k.endswith(".json") and k != _CRAWL_INDEX_KEY and not k.endswith("/_index.json")
        ]
        index: dict[str, Any] | None = None
        if unprocessed_only and keys:
            raw_index = await self._read_json(_CRAWL_INDEX_KEY)
            if isinstance(raw_index, dict):
                index = raw_index

        items: list[CrawlItem] = []
        for key in keys:
            if unprocessed_only and index is not None:
                meta = index.get(key)
                if isinstance(meta, dict) and meta.get("processed") is True:
                    continue
            raw = await self._read_json(key)
            if raw is None:
                continue
            item = CrawlItem.model_validate(raw)
            if unprocessed_only and item.processed_by_researcher:
                continue
            items.append(item)
        items.sort(key=lambda c: c.crawled_at, reverse=True)
        return items

    async def get_crawl_item(self, site_id: str, item_id: str) -> CrawlItem | None:
        raw = await self._read_json(f"crawls/{_safe_segment(site_id)}/{_safe_segment(item_id)}.json")
        if raw is None:
            return None
        return CrawlItem.model_validate(raw)

    async def save_crawl_item(
        self,
        item: CrawlItem,
        *,
        max_retained: int | None = None,
    ) -> CrawlItem:
        key = f"crawls/{_safe_segment(item.site_id)}/{_safe_segment(item.id)}.json"
        await self._write_json(key, item.model_dump(mode="json"))

        cap = max(
            1,
            int(
                max_retained
                if max_retained is not None
                else self._retention_settings().max_crawled_items_retained
            ),
        )
        entry = {
            "id": item.id,
            "site_id": item.site_id,
            "crawled_at": item.crawled_at,
            "processed": bool(item.processed_by_researcher),
            "quarantined": bool(item.quarantined),
        }

        stale_keys_box: list[str] = []
        needs_bootstrap = [False]

        def _prune_entries(entries: dict[str, dict[str, Any]], protected_key: str) -> list[str]:
            if len(entries) <= cap:
                return []
            excess = len(entries) - cap
            # Prune oldest processed or quarantined items first; never drop active unprocessed backlog.
            prunable = [
                (k, meta)
                for k, meta in entries.items()
                if k != protected_key
                and isinstance(meta, dict)
                and (bool(meta.get("processed")) or bool(meta.get("quarantined")))
            ]
            prunable.sort(
                key=lambda pair: (
                    _as_utc(pair[1].get("crawled_at")) or datetime.min.replace(tzinfo=UTC),
                    pair[0],
                )
            )
            stale = [k for k, _meta in prunable[:excess]]
            for k in stale:
                entries.pop(k, None)
            return stale

        def _mutate_index(raw: Any | None) -> dict[str, dict[str, Any]]:
            stale_keys_box.clear()
            needs_bootstrap[0] = False
            if isinstance(raw, dict):
                entries: dict[str, dict[str, Any]] = dict(raw)
            else:
                entries = {}
                needs_bootstrap[0] = True
            entries[key] = entry
            stale_keys_box.extend(_prune_entries(entries, key))
            return entries

        await self.update_json(_CRAWL_INDEX_KEY, _mutate_index)

        if needs_bootstrap[0]:
            # One-time backfill if pre-existing crawl blobs existed before `crawls/_index.json`.
            existing_keys = [
                k
                for k in await self._list_keys("crawls/")
                if k.endswith(".json")
                and k != _CRAWL_INDEX_KEY
                and not k.endswith("/_index.json")
                and k != key
            ]
            if existing_keys:
                backfilled: dict[str, dict[str, Any]] = {}
                for k in existing_keys:
                    raw_item = await self._read_json(k)
                    if raw_item is None:
                        continue
                    parsed = CrawlItem.model_validate(raw_item)
                    backfilled[k] = {
                        "id": parsed.id,
                        "site_id": parsed.site_id,
                        "crawled_at": parsed.crawled_at,
                        "processed": bool(parsed.processed_by_researcher),
                        "quarantined": bool(parsed.quarantined),
                    }
                if backfilled:

                    def _merge_backfill(raw: Any | None) -> dict[str, dict[str, Any]]:
                        stale_keys_box.clear()
                        merged: dict[str, dict[str, Any]] = dict(backfilled)
                        if isinstance(raw, dict):
                            merged.update(raw)
                        stale_keys_box.extend(_prune_entries(merged, key))
                        return merged

                    await self.update_json(_CRAWL_INDEX_KEY, _merge_backfill)

        for stale_key in stale_keys_box:
            await self.delete_blob(stale_key)

        return item

    async def save_crawled_item(
        self,
        item: CrawlItem,
        *,
        max_retained: int | None = None,
    ) -> CrawlItem:
        """Alias for `save_crawl_item`."""
        return await self.save_crawl_item(item, max_retained=max_retained)

    async def list_articles(self) -> list[ResearchArticle]:
        keys = await self._list_keys("articles/")
        articles: list[ResearchArticle] = []
        for key in keys:
            if not key.endswith(".json"):
                continue
            raw = await self._read_json(key)
            if raw is None:
                continue
            articles.append(ResearchArticle.model_validate(raw))
        articles.sort(key=lambda a: (a.published_at, a.importance_score), reverse=True)
        return articles

    async def get_article(self, article_id: str) -> ResearchArticle | None:
        raw = await self._read_json(f"articles/{_safe_segment(article_id)}.json")
        if raw is None:
            return None
        return ResearchArticle.model_validate(raw)

    async def save_article(self, article: ResearchArticle) -> ResearchArticle:
        key = f"articles/{_safe_segment(article.id)}.json"
        await self._write_json(key, article.model_dump(mode="json"))
        return article

    async def list_feedback(self, limit: int | None = None) -> list[FeedbackRecord]:
        keys = await self._list_keys("feedback/")
        records: list[FeedbackRecord] = []
        for key in keys:
            if not key.endswith(".json"):
                continue
            raw = await self._read_json(key)
            if raw is None:
                continue
            records.append(FeedbackRecord.model_validate(raw))
        records.sort(key=lambda r: r.created_at, reverse=True)
        if limit is not None:
            return records[:limit]
        return records

    async def save_feedback(self, record: FeedbackRecord) -> FeedbackRecord:
        key = f"feedback/{_safe_segment(record.id)}.json"
        await self._write_json(key, record.model_dump(mode="json"))
        return record

    async def save_workflow_heartbeat(self, run: WorkflowRun) -> None:
        """Persist the latest idle/lease-skipped heartbeat per workflow outside `workflows/`."""
        key = f"workflow_heartbeats/{_safe_segment(run.workflow)}.json"
        await self._write_json(key, run.model_dump(mode="json"))

    async def get_workflow_heartbeat(self, workflow_name: str) -> WorkflowRun | None:
        """Read the latest persisted heartbeat for `workflow_name`, or None if never recorded."""
        raw = await self._read_json(f"workflow_heartbeats/{_safe_segment(workflow_name)}.json")
        if raw is None:
            return None
        return WorkflowRun.model_validate(raw)

    async def get_workflow_run(self, run_id: str) -> WorkflowRun | None:
        """Look up a persisted workflow run by ID without scanning all run payloads."""
        safe_id = _safe_segment(run_id)
        legacy_key = f"workflows/{safe_id}.json"
        ts_suffix = f"_{safe_id}.json"
        for key in await self._list_keys("workflows/"):
            if key == legacy_key or key.endswith(ts_suffix):
                raw = await self._read_json(key)
                if raw is not None:
                    return WorkflowRun.model_validate(raw)
        return None

    async def list_workflow_runs(self, limit: int | None = None) -> list[WorkflowRun]:
        if limit is not None and limit <= 0:
            return []
        keys = [k for k in await self._list_keys("workflows/") if k.endswith(".json")]
        if not keys:
            return []

        legacy_keys: list[str] = []
        timestamped_keys: list[tuple[datetime, str, str]] = []
        for key in keys:
            parsed_ts = _parse_workflow_key_timestamp(key)
            if parsed_ts is not None:
                timestamped_keys.append((parsed_ts[0], parsed_ts[1], key))
            else:
                legacy_keys.append(key)

        if not legacy_keys:
            timestamped_keys.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
            runs: list[WorkflowRun] = []
            for _dt, _rid, key in timestamped_keys:
                if limit is not None and len(runs) >= limit:
                    break
                raw = await self._read_json(key)
                if raw is None:
                    continue
                runs.append(WorkflowRun.model_validate(raw))
            runs.sort(
                key=lambda r: (_as_utc(r.started_at) or datetime.min.replace(tzinfo=UTC), r.id),
                reverse=True,
            )
            return runs[:limit] if limit is not None else runs

        # Mixed or legacy keys: read only legacy blobs for timestamp discovery, then read only the
        # timestamped blobs that land within `limit`.
        candidates: list[tuple[datetime, str, str, WorkflowRun | None]] = [
            (dt, rid, key, None) for dt, rid, key in timestamped_keys
        ]
        for key in legacy_keys:
            raw = await self._read_json(key)
            if raw is None:
                continue
            wf_run = WorkflowRun.model_validate(raw)
            dt = _as_utc(wf_run.started_at) or datetime.min.replace(tzinfo=UTC)
            candidates.append((dt, wf_run.id, key, wf_run))

        candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
        runs = []
        for _dt, _rid, key, loaded_run in candidates:
            if limit is not None and len(runs) >= limit:
                break
            if loaded_run is not None:
                runs.append(loaded_run)
            else:
                raw = await self._read_json(key)
                if raw is None:
                    continue
                runs.append(WorkflowRun.model_validate(raw))

        runs.sort(
            key=lambda r: (_as_utc(r.started_at) or datetime.min.replace(tzinfo=UTC), r.id),
            reverse=True,
        )
        return runs[:limit] if limit is not None else runs

    async def save_workflow_run(
        self,
        run: WorkflowRun,
        *,
        max_retained: int | None = None,
    ) -> WorkflowRun:
        started_dt = _as_utc(run.started_at) or datetime.now(UTC)
        ts_compact = started_dt.astimezone(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        key = f"workflows/{ts_compact}_{_safe_segment(run.id)}.json"
        await self._write_json(key, run.model_dump(mode="json"))

        cap = max(
            1,
            int(
                max_retained
                if max_retained is not None
                else self._retention_settings().max_workflow_runs_retained
            ),
        )
        all_keys = [k for k in await self._list_keys("workflows/") if k.endswith(".json")]
        if len(all_keys) > cap:
            legacy_keys: list[str] = []
            timestamped: list[tuple[datetime, str, str]] = []
            for k in all_keys:
                parsed_ts = _parse_workflow_key_timestamp(k)
                if parsed_ts is not None:
                    timestamped.append((parsed_ts[0], parsed_ts[1], k))
                else:
                    legacy_keys.append(k)

            if not legacy_keys:
                # Steady state: delete oldest excess keys directly by sorted timestamp prefix (0 GETs).
                timestamped.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
                for _dt, _rid, stale_key in timestamped[cap:]:
                    if stale_key != key:
                        await self.delete_blob(stale_key)
            else:
                # Backwards compatibility when legacy non-timestamped keys exist: download only legacy blobs.
                sortable: list[tuple[datetime, str, str]] = list(timestamped)
                for k in legacy_keys:
                    raw = await self._read_json(k)
                    if raw is None:
                        continue
                    wf_run = WorkflowRun.model_validate(raw)
                    run_dt = _as_utc(wf_run.started_at) or datetime.min.replace(tzinfo=UTC)
                    sortable.append((run_dt, wf_run.id, k))
                sortable.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
                for _dt, _rid, stale_key in sortable[cap:]:
                    if stale_key != key:
                        await self.delete_blob(stale_key)

        return run

    # ------------------------------------------------------------------
    # Distributed Workflow Leases
    # ------------------------------------------------------------------

    async def acquire_workflow_lease(
        self,
        workflow_name: str,
        run_id: str,
        ttl_seconds: int = 300,
        *,
        now: datetime | None = None,
    ) -> bool:
        """Atomically acquire or renew a workflow lease; return False if held by another active run."""
        key = f"leases/{_safe_segment(workflow_name)}.json"
        current_dt = _as_utc(now) or datetime.now(UTC)
        ttl = max(1, int(ttl_seconds))
        acquired = [False]

        def _mutate(raw: Any | None) -> Any:
            acquired[0] = False
            if raw is not None:
                existing = WorkflowLease.model_validate(raw)
                exp = _as_utc(existing.expires_at)
                if exp is not None and exp > current_dt and existing.owner_run_id != run_id:
                    return _SKIP_WRITE
            lease = WorkflowLease(
                workflow_name=workflow_name,
                owner_run_id=run_id,
                acquired_at=current_dt,
                expires_at=current_dt + timedelta(seconds=ttl),
            )
            acquired[0] = True
            return lease.model_dump(mode="json")

        await self.update_json(key, _mutate)
        return acquired[0]

    async def release_workflow_lease(
        self,
        workflow_name: str,
        run_id: str,
        *,
        now: datetime | None = None,
    ) -> None:
        """Release a workflow lease only if currently owned by `run_id`."""
        key = f"leases/{_safe_segment(workflow_name)}.json"
        current_dt = _as_utc(now) or datetime.now(UTC)

        def _mutate(raw: Any | None) -> Any:
            if raw is None:
                return _SKIP_WRITE
            existing = WorkflowLease.model_validate(raw)
            if existing.owner_run_id != run_id:
                return _SKIP_WRITE
            expired = existing.model_copy(update={"expires_at": current_dt - timedelta(seconds=1)})
            return expired.model_dump(mode="json")

        await self.update_json(key, _mutate)

    async def list_active_leases(self, *, now: datetime | None = None) -> list[WorkflowLease]:
        """Return all currently unexpired workflow leases."""
        current_dt = _as_utc(now) or datetime.now(UTC)
        keys = await self._list_keys("leases/")
        active: list[WorkflowLease] = []
        for key in keys:
            if not key.endswith(".json"):
                continue
            raw = await self._read_json(key)
            if raw is None:
                continue
            lease = WorkflowLease.model_validate(raw)
            exp = _as_utc(lease.expires_at)
            if exp is not None and exp > current_dt:
                active.append(lease)
        active.sort(key=lambda item: item.workflow_name)
        return active

    # ------------------------------------------------------------------
    # Eval Trends, User Notifications, Candidate Inspections & Health Metrics
    # ------------------------------------------------------------------

    async def get_eval_trend_state(self, agent_name: str) -> EvalTrendState:
        raw = await self._read_json(f"eval_trends/{_safe_segment(agent_name)}.json")
        if raw is None:
            return EvalTrendState(agent_name=agent_name)
        return EvalTrendState.model_validate(raw)

    async def update_eval_trend_state(
        self,
        agent_name: str,
        mutator: Callable[[EvalTrendState], EvalTrendState],
    ) -> EvalTrendState:
        key = f"eval_trends/{_safe_segment(agent_name)}.json"

        def _mutate(raw: Any | None) -> dict[str, Any]:
            current = (
                EvalTrendState.model_validate(raw)
                if raw is not None
                else EvalTrendState(agent_name=agent_name)
            )
            updated = mutator(current)
            return updated.model_dump(mode="json")

        saved_raw = await self.update_json(key, _mutate)
        return EvalTrendState.model_validate(saved_raw)

    async def save_eval_trend_state(self, state: EvalTrendState) -> EvalTrendState:
        return await self.update_eval_trend_state(state.agent_name, lambda _current: state)

    async def record_eval_run_outcome(
        self,
        agent_name: str,
        outcome: EvalRunOutcome,
        *,
        max_retained: int = 50,
    ) -> EvalTrendState:
        cap = max(1, int(max_retained))

        def _mutate(state: EvalTrendState) -> EvalTrendState:
            updated_runs = [*state.recent_runs, outcome][-cap:]
            return state.model_copy(
                update={
                    "total_runs_recorded": state.total_runs_recorded + 1,
                    "recent_runs": updated_runs,
                }
            )

        return await self.update_eval_trend_state(agent_name, _mutate)

    async def list_notifications(
        self,
        *,
        include_acknowledged: bool = True,
    ) -> list[UserNotification]:
        raw = await self._read_json("notifications/notifications.json")
        if raw is None:
            return []
        notifications = _NOTIFICATIONS_ADAPTER.validate_python(raw)
        if not include_acknowledged:
            notifications = [n for n in notifications if not n.acknowledged]
        notifications.sort(
            key=lambda n: (_as_utc(n.created_at) or datetime.min.replace(tzinfo=UTC), n.id),
            reverse=True,
        )
        return notifications

    async def save_notification(
        self,
        notification: UserNotification,
        *,
        max_retained: int | None = None,
    ) -> UserNotification:
        cap = max(
            1,
            int(
                max_retained
                if max_retained is not None
                else self._retention_settings().max_notifications_retained
            ),
        )

        def _mutate(raw: Any | None) -> list[dict[str, Any]]:
            existing = _NOTIFICATIONS_ADAPTER.validate_python(raw) if raw is not None else []
            replaced = False
            for idx, item in enumerate(existing):
                if item.id == notification.id:
                    existing[idx] = notification
                    replaced = True
                    break
            if not replaced:
                existing.append(notification)

            if len(existing) > cap:
                overflow = len(existing) - cap
                # Prune oldest acknowledged notifications first, never pruning the just-saved notification.
                ack_candidates = [
                    idx
                    for idx, item in enumerate(existing)
                    if item.acknowledged and item.id != notification.id
                ]
                ack_candidates.sort(
                    key=lambda idx: (
                        _as_utc(existing[idx].created_at) or datetime.min.replace(tzinfo=UTC),
                        idx,
                    )
                )
                to_drop: set[int] = set(ack_candidates[:overflow])
                remaining_overflow = overflow - len(to_drop)
                if remaining_overflow > 0:
                    other_candidates = [
                        idx
                        for idx, item in enumerate(existing)
                        if idx not in to_drop and item.id != notification.id
                    ]
                    other_candidates.sort(
                        key=lambda idx: (
                            _as_utc(existing[idx].created_at) or datetime.min.replace(tzinfo=UTC),
                            idx,
                        )
                    )
                    to_drop.update(other_candidates[:remaining_overflow])
                existing = [item for idx, item in enumerate(existing) if idx not in to_drop]

            return [item.model_dump(mode="json") for item in existing]

        await self.update_json("notifications/notifications.json", _mutate)
        return notification

    async def acknowledge_notification(self, notification_id: str) -> UserNotification | None:
        updated_box: list[UserNotification | None] = [None]

        def _mutate(raw: Any | None) -> Any:
            updated_box[0] = None
            if raw is None:
                return _SKIP_WRITE
            existing = _NOTIFICATIONS_ADAPTER.validate_python(raw)
            now_dt = datetime.now(UTC)
            for idx, item in enumerate(existing):
                if item.id == notification_id:
                    updated = item.model_copy(
                        update={
                            "acknowledged": True,
                            "acknowledged_at": item.acknowledged_at or now_dt,
                        }
                    )
                    existing[idx] = updated
                    updated_box[0] = updated
                    return [n.model_dump(mode="json") for n in existing]
            return _SKIP_WRITE

        await self.update_json("notifications/notifications.json", _mutate)
        return updated_box[0]

    async def revert_instruction_notification(
        self,
        notification_id: str,
    ) -> tuple[UserNotification | None, AddendumRule | None]:
        """Revert an instruction-update notification and deactivate its linked addendum rule."""
        updated_box: list[UserNotification | None] = [None]

        def _mutate(raw: Any | None) -> Any:
            updated_box[0] = None
            if raw is None:
                return _SKIP_WRITE
            existing = _NOTIFICATIONS_ADAPTER.validate_python(raw)
            now_dt = datetime.now(UTC)
            for idx, item in enumerate(existing):
                if item.id == notification_id:
                    updated = item.model_copy(
                        update={
                            "reverted": True,
                            "reverted_at": item.reverted_at or now_dt,
                            "acknowledged": True,
                            "acknowledged_at": item.acknowledged_at or now_dt,
                        }
                    )
                    existing[idx] = updated
                    updated_box[0] = updated
                    return [n.model_dump(mode="json") for n in existing]
            return _SKIP_WRITE

        await self.update_json("notifications/notifications.json", _mutate)
        notif = updated_box[0]
        if notif is None:
            return None, None

        reverted_rule: AddendumRule | None = None
        if notif.addendum_id:
            raw_superseded = (
                (notif.details or {}).get("replaces_addendum_id")
                if notif.kind == "instruction_updated"
                else None
            )
            superseded_id = (
                raw_superseded.strip() if isinstance(raw_superseded, str) and raw_superseded.strip() else None
            )
            candidate_agents: list[str] = []
            if notif.agent_name:
                candidate_agents.append(notif.agent_name)
            for known in KNOWN_AGENTS:
                if known not in candidate_agents:
                    candidate_agents.append(known)
            for agent_name in candidate_agents:
                reverted_rule = await self.revert_addendum_rule(
                    agent_name,
                    notif.addendum_id,
                    reason="reverted_by_owner",
                    reactivate_superseded_id=superseded_id,
                )
                if reverted_rule is not None:
                    break
        return notif, reverted_rule

    async def get_candidate_inspections(self) -> dict[str, CandidateInspectionRecord]:
        raw = await self._read_json("site_scout/inspections.json")
        if raw is None:
            return {}
        return _INSPECTIONS_ADAPTER.validate_python(raw)

    async def record_candidate_inspection(
        self,
        record: CandidateInspectionRecord,
        *,
        max_retained: int = 500,
        now: datetime | None = None,
    ) -> CandidateInspectionRecord:
        cap = max(1, int(max_retained))
        current_dt = _as_utc(now) or datetime.now(UTC)
        domain_key = record.domain.strip().lower()

        def _mutate(raw: Any | None) -> dict[str, Any]:
            records = _INSPECTIONS_ADAPTER.validate_python(raw) if raw is not None else {}
            records[domain_key] = record
            # Prune expired records first, preserving the just-recorded entry.
            if len(records) > cap:
                expired_keys = [
                    k
                    for k, item in records.items()
                    if k != domain_key
                    and (_as_utc(item.cooldown_until) or datetime.min.replace(tzinfo=UTC)) <= current_dt
                ]
                for k in expired_keys:
                    records.pop(k, None)
            if len(records) > cap:
                overflow = len(records) - cap
                oldest_keys = sorted(
                    (k for k in records if k != domain_key),
                    key=lambda k: (
                        _as_utc(records[k].last_inspected_at) or datetime.min.replace(tzinfo=UTC),
                        k,
                    ),
                )
                for k in oldest_keys[:overflow]:
                    records.pop(k, None)
            return {k: v.model_dump(mode="json") for k, v in records.items()}

        await self.update_json("site_scout/inspections.json", _mutate)
        return record

    # ------------------------------------------------------------------
    # Evidence Ledger, Facet Sweeps, Cooldowns, Companion Candidates & Developments
    # ------------------------------------------------------------------

    async def upsert_evidence_records(
        self,
        records: Sequence[EvidenceRecord],
    ) -> tuple[list[EvidenceRecord], int]:
        """Atomically insert new evidence records deduplicated by ``dedupe_key``.

        Returns ``(inserted_records, deduped_count)``. Existing records with the same
        normalized URL + claim ``dedupe_key`` are skipped rather than overwritten.
        """
        if not records:
            return [], 0

        normalized_batch: list[EvidenceRecord] = []
        seen_batch_keys: set[str] = set()
        intra_batch_dupes = 0
        for rec in records:
            dk = rec.dedupe_key.strip() if rec.dedupe_key else compute_evidence_dedupe_key(rec.url, rec.claim)
            if dk in seen_batch_keys:
                intra_batch_dupes += 1
                continue
            seen_batch_keys.add(dk)
            normalized_batch.append(
                rec if rec.dedupe_key == dk else rec.model_copy(update={"dedupe_key": dk})
            )

        raw_index = await self._read_json(_EVIDENCE_INDEX_KEY)
        existing_dedupe_keys: dict[str, str] = (
            dict(raw_index.get("dedupe_keys") or {}) if isinstance(raw_index, dict) else {}
        )

        to_write: list[EvidenceRecord] = []
        pre_deduped = intra_batch_dupes
        for rec in normalized_batch:
            if rec.dedupe_key in existing_dedupe_keys:
                pre_deduped += 1
                continue
            to_write.append(rec)

        if not to_write:
            return [], pre_deduped

        for rec in to_write:
            await self._write_json(f"evidence/{_safe_segment(rec.id)}.json", rec.model_dump(mode="json"))

        inserted_box: list[EvidenceRecord] = []
        race_deduped_box = [0]

        def _mutate_index(raw: Any | None) -> dict[str, Any]:
            inserted_box.clear()
            race_deduped_box[0] = 0
            if isinstance(raw, dict):
                idx_records: dict[str, dict[str, Any]] = dict(raw.get("records") or {})
                idx_dedupe: dict[str, str] = dict(raw.get("dedupe_keys") or {})
            else:
                idx_records = {}
                idx_dedupe = {}

            for rec in to_write:
                if rec.dedupe_key in idx_dedupe:
                    race_deduped_box[0] += 1
                    continue
                idx_dedupe[rec.dedupe_key] = rec.id
                idx_records[rec.id] = {
                    "id": rec.id,
                    "dedupe_key": rec.dedupe_key,
                    "facet": rec.facet,
                    "url": rec.url,
                    "domain": rec.domain,
                    "sweep_run_id": rec.sweep_run_id,
                    "first_seen_at": (_as_utc(rec.first_seen_at) or datetime.now(UTC)).isoformat(),
                }
                inserted_box.append(rec)
            return {"records": idx_records, "dedupe_keys": idx_dedupe}

        await self.update_json(_EVIDENCE_INDEX_KEY, _mutate_index)
        return list(inserted_box), pre_deduped + race_deduped_box[0]

    async def get_evidence(self, evidence_id: str) -> EvidenceRecord | None:
        raw = await self._read_json(f"evidence/{_safe_segment(evidence_id)}.json")
        if raw is None:
            return None
        return EvidenceRecord.model_validate(raw)

    async def get_evidence_by_ids(self, evidence_ids: Sequence[str]) -> dict[str, EvidenceRecord]:
        found: dict[str, EvidenceRecord] = {}
        for ev_id in evidence_ids:
            cleaned = (ev_id or "").strip()
            if not cleaned or cleaned in found:
                continue
            record = await self.get_evidence(cleaned)
            if record is not None:
                found[record.id] = record
        return found

    async def list_evidence(
        self,
        *,
        facet: str | None = None,
        sweep_run_id: str | None = None,
        since: datetime | None = None,
        limit: int | None = None,
    ) -> list[EvidenceRecord]:
        if limit is not None and limit <= 0:
            return []
        since_dt = _as_utc(since)
        facet_norm = facet.strip() if isinstance(facet, str) and facet.strip() else None
        sweep_norm = sweep_run_id.strip() if isinstance(sweep_run_id, str) and sweep_run_id.strip() else None

        raw_index = await self._read_json(_EVIDENCE_INDEX_KEY)
        records_map = raw_index.get("records") if isinstance(raw_index, dict) else None

        records: list[EvidenceRecord] = []
        if isinstance(records_map, dict):
            candidate_ids: list[tuple[datetime, str]] = []
            for ev_id, meta in records_map.items():
                if not isinstance(meta, dict):
                    continue
                if facet_norm is not None and meta.get("facet") != facet_norm:
                    continue
                if sweep_norm is not None and meta.get("sweep_run_id") != sweep_norm:
                    continue
                first_dt = _as_utc(meta.get("first_seen_at")) or datetime.min.replace(tzinfo=UTC)
                if since_dt is not None and first_dt < since_dt:
                    continue
                candidate_ids.append((first_dt, ev_id))
            candidate_ids.sort(key=lambda item: (item[0], item[1]), reverse=True)
            for _dt, ev_id in candidate_ids:
                if limit is not None and len(records) >= limit:
                    break
                rec = await self.get_evidence(ev_id)
                if rec is not None:
                    records.append(rec)
        else:
            keys = [
                k
                for k in await self._list_keys("evidence/")
                if k.endswith(".json") and k != _EVIDENCE_INDEX_KEY and not k.endswith("/_index.json")
            ]
            for key in keys:
                raw = await self._read_json(key)
                if raw is None:
                    continue
                rec = EvidenceRecord.model_validate(raw)
                if facet_norm is not None and rec.facet != facet_norm:
                    continue
                if sweep_norm is not None and rec.sweep_run_id != sweep_norm:
                    continue
                first_dt = _as_utc(rec.first_seen_at) or datetime.min.replace(tzinfo=UTC)
                if since_dt is not None and first_dt < since_dt:
                    continue
                records.append(rec)

        records.sort(
            key=lambda r: (_as_utc(r.first_seen_at) or datetime.min.replace(tzinfo=UTC), r.id),
            reverse=True,
        )
        return records[:limit] if limit is not None else records

    async def save_sweep_run(
        self,
        sweep: FacetSweepRecord,
        *,
        max_retained: int = 200,
    ) -> FacetSweepRecord:
        key = f"news_scout/sweeps/{_safe_segment(sweep.id)}.json"
        await self._write_json(key, sweep.model_dump(mode="json"))

        cap = max(1, int(max_retained))
        stale_keys_box: list[str] = []

        def _mutate_index(raw: Any | None) -> dict[str, dict[str, Any]]:
            stale_keys_box.clear()
            entries: dict[str, dict[str, Any]] = dict(raw) if isinstance(raw, dict) else {}
            entries[sweep.id] = {
                "id": sweep.id,
                "facet": sweep.facet,
                "facet_key": sweep.facet_key,
                "started_at": (_as_utc(sweep.started_at) or datetime.now(UTC)).isoformat(),
                "completed_at": (_as_utc(sweep.completed_at) or datetime.now(UTC)).isoformat(),
                "clustered": bool(sweep.clustered),
                "web_search_requests": int(sweep.web_search_requests),
                "companion_web_search_requests": int(sweep.companion_web_search_requests),
                "evidence_count": len(sweep.evidence_ids),
            }
            if len(entries) > cap:
                excess = len(entries) - cap
                prunable = [
                    (sid, meta)
                    for sid, meta in entries.items()
                    if sid != sweep.id and isinstance(meta, dict) and bool(meta.get("clustered"))
                ]
                prunable.sort(
                    key=lambda pair: (
                        _as_utc(pair[1].get("completed_at")) or datetime.min.replace(tzinfo=UTC),
                        pair[0],
                    )
                )
                for sid, _meta in prunable[:excess]:
                    entries.pop(sid, None)
                    stale_keys_box.append(f"news_scout/sweeps/{_safe_segment(sid)}.json")
            return entries

        await self.update_json(_SWEEP_INDEX_KEY, _mutate_index)
        for stale_key in stale_keys_box:
            await self.delete_blob(stale_key)
        return sweep

    async def get_sweep_run(self, sweep_id: str) -> FacetSweepRecord | None:
        raw = await self._read_json(f"news_scout/sweeps/{_safe_segment(sweep_id)}.json")
        if raw is None:
            return None
        return FacetSweepRecord.model_validate(raw)

    async def list_sweep_runs(
        self,
        *,
        unclustered_only: bool = False,
        facet_key: str | None = None,
        since: datetime | None = None,
        limit: int | None = None,
    ) -> list[FacetSweepRecord]:
        if limit is not None and limit <= 0:
            return []
        since_dt = _as_utc(since)
        fk_norm = facet_key.strip() if isinstance(facet_key, str) and facet_key.strip() else None

        raw_index = await self._read_json(_SWEEP_INDEX_KEY)
        sweeps: list[FacetSweepRecord] = []
        if isinstance(raw_index, dict):
            candidates: list[tuple[datetime, str]] = []
            for sid, meta in raw_index.items():
                if not isinstance(meta, dict):
                    continue
                if unclustered_only and bool(meta.get("clustered")):
                    continue
                if fk_norm is not None and meta.get("facet_key") != fk_norm:
                    continue
                comp_dt = _as_utc(meta.get("completed_at")) or datetime.min.replace(tzinfo=UTC)
                if since_dt is not None and comp_dt < since_dt:
                    continue
                candidates.append((comp_dt, sid))
            candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
            for _dt, sid in candidates:
                if limit is not None and len(sweeps) >= limit:
                    break
                sweep = await self.get_sweep_run(sid)
                if sweep is None:
                    continue
                if unclustered_only and sweep.clustered:
                    continue
                sweeps.append(sweep)
        else:
            keys = [
                k
                for k in await self._list_keys("news_scout/sweeps/")
                if k.endswith(".json") and k != _SWEEP_INDEX_KEY and not k.endswith("/_index.json")
            ]
            for key in keys:
                raw = await self._read_json(key)
                if raw is None:
                    continue
                sweep = FacetSweepRecord.model_validate(raw)
                if unclustered_only and sweep.clustered:
                    continue
                if fk_norm is not None and sweep.facet_key != fk_norm:
                    continue
                comp_dt = _as_utc(sweep.completed_at) or datetime.min.replace(tzinfo=UTC)
                if since_dt is not None and comp_dt < since_dt:
                    continue
                sweeps.append(sweep)

        sweeps.sort(
            key=lambda s: (_as_utc(s.completed_at) or datetime.min.replace(tzinfo=UTC), s.id),
            reverse=True,
        )
        return sweeps[:limit] if limit is not None else sweeps

    async def mark_sweep_clustered(
        self,
        sweep_id: str,
        *,
        clustered_at: datetime | None = None,
    ) -> FacetSweepRecord | None:
        now_dt = _as_utc(clustered_at) or datetime.now(UTC)
        key = f"news_scout/sweeps/{_safe_segment(sweep_id)}.json"
        updated_box: list[FacetSweepRecord | None] = [None]

        def _mutate_sweep(raw: Any | None) -> Any:
            updated_box[0] = None
            if raw is None:
                return _SKIP_WRITE
            existing = FacetSweepRecord.model_validate(raw)
            updated = existing.model_copy(
                update={
                    "clustered": True,
                    "clustered_at": existing.clustered_at or now_dt,
                }
            )
            updated_box[0] = updated
            return updated.model_dump(mode="json")

        await self.update_json(key, _mutate_sweep)
        saved = updated_box[0]
        if saved is None:
            return None

        def _mutate_index(raw: Any | None) -> dict[str, dict[str, Any]]:
            entries: dict[str, dict[str, Any]] = dict(raw) if isinstance(raw, dict) else {}
            entries[saved.id] = {
                "id": saved.id,
                "facet": saved.facet,
                "facet_key": saved.facet_key,
                "started_at": (_as_utc(saved.started_at) or now_dt).isoformat(),
                "completed_at": (_as_utc(saved.completed_at) or now_dt).isoformat(),
                "clustered": True,
                "web_search_requests": int(saved.web_search_requests),
                "companion_web_search_requests": int(saved.companion_web_search_requests),
                "evidence_count": len(saved.evidence_ids),
            }
            return entries

        await self.update_json(_SWEEP_INDEX_KEY, _mutate_index)
        return saved

    async def get_facet_cooldowns(self) -> dict[str, FacetCooldownRecord]:
        raw = await self._read_json(_FACET_COOLDOWNS_KEY)
        if raw is None:
            return {}
        return _FACET_COOLDOWNS_ADAPTER.validate_python(raw)

    async def record_facet_sweep_cooldown(
        self,
        record: FacetCooldownRecord,
    ) -> FacetCooldownRecord:
        fk = record.facet_key.strip() or facet_key_for(record.facet)
        normalized = record if record.facet_key == fk else record.model_copy(update={"facet_key": fk})

        def _mutate(raw: Any | None) -> dict[str, Any]:
            existing = _FACET_COOLDOWNS_ADAPTER.validate_python(raw) if raw is not None else {}
            existing[fk] = normalized
            return {k: v.model_dump(mode="json") for k, v in existing.items()}

        await self.update_json(_FACET_COOLDOWNS_KEY, _mutate)
        return normalized

    async def select_due_facet(
        self,
        goals: GoalConfig | Sequence[str],
        *,
        cooldown_hours: int = 24,
        now: datetime | None = None,
        force: bool = False,
        target_facets: Sequence[str] | None = None,
    ) -> tuple[str, str, FacetCooldownRecord | None] | None:
        """Select the single next due owner goal facet (oldest-swept-first, respecting cooldown)."""
        current_dt = _as_utc(now) or datetime.now(UTC)
        cooldown_delta = timedelta(hours=max(0, int(cooldown_hours)))
        cooldowns = await self.get_facet_cooldowns()

        raw_facets = goals.goals if isinstance(goals, GoalConfig) else goals
        ordered_facets: list[tuple[int, str, str]] = []
        seen_keys: set[str] = set()
        for idx, raw_facet in enumerate(raw_facets):
            cleaned = str(raw_facet or "").strip()
            if not cleaned:
                continue
            fk = facet_key_for(cleaned)
            if fk in seen_keys:
                continue
            seen_keys.add(fk)
            ordered_facets.append((idx, cleaned, fk))

        if target_facets:
            requested_keys = {facet_key_for(t) for t in target_facets if str(t or "").strip()}
            requested_raw = {str(t).strip() for t in target_facets if str(t or "").strip()}
            ordered_facets = [
                item
                for item in ordered_facets
                if item[2] in requested_keys or item[2] in requested_raw or item[1] in requested_raw
            ]

        eligible: list[tuple[int, datetime, int, str, str, FacetCooldownRecord | None]] = []
        for idx, facet_text, fk in ordered_facets:
            prior = cooldowns.get(fk)
            last_swept = _as_utc(prior.last_swept_at) if prior is not None else None
            if not force and last_swept is not None and (current_dt - last_swept) < cooldown_delta:
                continue
            eligible.append(
                (
                    0 if last_swept is None else 1,
                    last_swept or datetime.min.replace(tzinfo=UTC),
                    idx,
                    facet_text,
                    fk,
                    prior,
                )
            )

        if not eligible:
            return None
        eligible.sort(key=lambda item: (item[0], item[1], item[2]))
        chosen = eligible[0]
        return (chosen[3], chosen[4], chosen[5])

    async def enqueue_companion_candidates(
        self,
        candidates: Sequence[CompanionCandidateRecord],
        *,
        max_retained: int = 500,
    ) -> list[CompanionCandidateRecord]:
        """Atomically enqueue non-trusted companion candidate domains for Trusted Source Scout."""
        if not candidates:
            return []
        cap = max(1, int(max_retained))
        enqueued_box: list[CompanionCandidateRecord] = []

        def _mutate(raw: Any | None) -> dict[str, Any]:
            enqueued_box.clear()
            existing = _COMPANION_CANDIDATES_ADAPTER.validate_python(raw) if raw is not None else {}
            protected_keys: set[str] = set()

            for cand in candidates:
                dom_key = strip_www(canonicalize_host(cand.domain or cand.url))
                if not dom_key:
                    continue
                prior = existing.get(dom_key)
                if prior is not None and prior.consumed_at is None:
                    continue
                existing[dom_key] = cand
                protected_keys.add(dom_key)
                enqueued_box.append(cand)

            if len(existing) > cap:
                overflow = len(existing) - cap
                consumed_keys = sorted(
                    (k for k, v in existing.items() if k not in protected_keys and v.consumed_at is not None),
                    key=lambda k: (
                        _as_utc(existing[k].consumed_at) or datetime.min.replace(tzinfo=UTC),
                        k,
                    ),
                )
                for k in consumed_keys[:overflow]:
                    existing.pop(k, None)
                if len(existing) > cap:
                    remaining_overflow = len(existing) - cap
                    oldest_keys = sorted(
                        (k for k in existing if k not in protected_keys),
                        key=lambda k: (
                            _as_utc(existing[k].discovered_at) or datetime.min.replace(tzinfo=UTC),
                            k,
                        ),
                    )
                    for k in oldest_keys[:remaining_overflow]:
                        existing.pop(k, None)

            return {k: v.model_dump(mode="json") for k, v in existing.items()}

        await self.update_json(_COMPANION_CANDIDATES_KEY, _mutate)
        return list(enqueued_box)

    async def list_companion_candidates(
        self,
        *,
        unconsumed_only: bool = True,
    ) -> list[CompanionCandidateRecord]:
        raw = await self._read_json(_COMPANION_CANDIDATES_KEY)
        if raw is None:
            return []
        mapping = _COMPANION_CANDIDATES_ADAPTER.validate_python(raw)
        items = list(mapping.values())
        if unconsumed_only:
            items = [c for c in items if c.consumed_at is None]
        items.sort(
            key=lambda c: (
                _as_utc(c.discovered_at) or datetime.min.replace(tzinfo=UTC),
                strip_www(canonicalize_host(c.domain or c.url)),
            )
        )
        return items

    async def mark_companion_candidate_consumed(
        self,
        domain: str,
        *,
        consumed_at: datetime | None = None,
    ) -> CompanionCandidateRecord | None:
        dom_key = strip_www(canonicalize_host(domain))
        if not dom_key:
            return None
        now_dt = _as_utc(consumed_at) or datetime.now(UTC)
        updated_box: list[CompanionCandidateRecord | None] = [None]

        def _mutate(raw: Any | None) -> Any:
            updated_box[0] = None
            if raw is None:
                return _SKIP_WRITE
            existing = _COMPANION_CANDIDATES_ADAPTER.validate_python(raw)
            target_key = dom_key if dom_key in existing else None
            if target_key is None:
                for k, v in existing.items():
                    if strip_www(canonicalize_host(v.domain or v.url)) == dom_key:
                        target_key = k
                        break
            if target_key is None:
                return _SKIP_WRITE
            updated = existing[target_key].model_copy(
                update={"consumed_at": existing[target_key].consumed_at or now_dt}
            )
            existing[target_key] = updated
            updated_box[0] = updated
            return {k: v.model_dump(mode="json") for k, v in existing.items()}

        await self.update_json(_COMPANION_CANDIDATES_KEY, _mutate)
        return updated_box[0]

    async def save_development(self, development: Development) -> Development:
        key = f"developments/{_safe_segment(development.id)}.json"
        await self._write_json(key, development.model_dump(mode="json"))

        def _mutate_index(raw: Any | None) -> dict[str, dict[str, Any]]:
            entries: dict[str, dict[str, Any]] = dict(raw) if isinstance(raw, dict) else {}
            entries[development.id] = {
                "id": development.id,
                "status": development.status,
                "title": development.title,
                "first_seen_at": (_as_utc(development.first_seen_at) or datetime.now(UTC)).isoformat(),
                "last_updated_at": (_as_utc(development.last_updated_at) or datetime.now(UTC)).isoformat(),
                "importance_score": float(development.importance_score),
                "article_id": development.article_id,
                "story_parent_id": development.story_parent_id,
            }
            return entries

        await self.update_json(_DEVELOPMENT_INDEX_KEY, _mutate_index)
        return development

    async def get_development(self, development_id: str) -> Development | None:
        raw = await self._read_json(f"developments/{_safe_segment(development_id)}.json")
        if raw is None:
            return None
        return Development.model_validate(raw)

    async def list_developments(
        self,
        *,
        status: DevelopmentStatus | None = None,
        since: datetime | None = None,
        limit: int | None = None,
    ) -> list[Development]:
        if limit is not None and limit <= 0:
            return []
        since_dt = _as_utc(since)

        raw_index = await self._read_json(_DEVELOPMENT_INDEX_KEY)
        developments: list[Development] = []
        if isinstance(raw_index, dict):
            candidates: list[tuple[datetime, str]] = []
            for dev_id, meta in raw_index.items():
                if not isinstance(meta, dict):
                    continue
                if status is not None and meta.get("status") != status:
                    continue
                upd_dt = _as_utc(meta.get("last_updated_at")) or datetime.min.replace(tzinfo=UTC)
                first_dt = _as_utc(meta.get("first_seen_at")) or upd_dt
                if since_dt is not None and max(upd_dt, first_dt) < since_dt:
                    continue
                candidates.append((upd_dt, dev_id))
            candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
            for _dt, dev_id in candidates:
                if limit is not None and len(developments) >= limit:
                    break
                dev = await self.get_development(dev_id)
                if dev is None:
                    continue
                if status is not None and dev.status != status:
                    continue
                developments.append(dev)
        else:
            keys = [
                k
                for k in await self._list_keys("developments/")
                if k.endswith(".json") and k != _DEVELOPMENT_INDEX_KEY and not k.endswith("/_index.json")
            ]
            for key in keys:
                raw = await self._read_json(key)
                if raw is None:
                    continue
                dev = Development.model_validate(raw)
                if status is not None and dev.status != status:
                    continue
                upd_dt = _as_utc(dev.last_updated_at) or datetime.min.replace(tzinfo=UTC)
                first_dt = _as_utc(dev.first_seen_at) or upd_dt
                if since_dt is not None and max(upd_dt, first_dt) < since_dt:
                    continue
                developments.append(dev)

        developments.sort(
            key=lambda d: (_as_utc(d.last_updated_at) or datetime.min.replace(tzinfo=UTC), d.id),
            reverse=True,
        )
        return developments[:limit] if limit is not None else developments

    async def requeue_development(
        self,
        development_id: str,
        *,
        now: datetime | None = None,
    ) -> Development | None:
        """Reset a failed or quarantined development back to ``pending_draft``."""
        now_dt = _as_utc(now) or datetime.now(UTC)
        key = f"developments/{_safe_segment(development_id)}.json"
        updated_box: list[Development | None] = [None]

        def _mutate_dev(raw: Any | None) -> Any:
            updated_box[0] = None
            if raw is None:
                return _SKIP_WRITE
            existing = Development.model_validate(raw)
            updated = existing.model_copy(
                update={
                    "status": "pending_draft",
                    "attempt_count": 0,
                    "last_error": None,
                    "next_retry_after": None,
                    "quarantined_at": None,
                    "quarantine_reason": None,
                    "last_updated_at": now_dt,
                }
            )
            updated_box[0] = updated
            return updated.model_dump(mode="json")

        await self.update_json(key, _mutate_dev)
        saved = updated_box[0]
        if saved is None:
            return None

        def _mutate_index(raw: Any | None) -> dict[str, dict[str, Any]]:
            entries: dict[str, dict[str, Any]] = dict(raw) if isinstance(raw, dict) else {}
            entries[saved.id] = {
                "id": saved.id,
                "status": saved.status,
                "title": saved.title,
                "first_seen_at": (_as_utc(saved.first_seen_at) or now_dt).isoformat(),
                "last_updated_at": now_dt.isoformat(),
                "importance_score": float(saved.importance_score),
                "article_id": saved.article_id,
                "story_parent_id": saved.story_parent_id,
            }
            return entries

        await self.update_json(_DEVELOPMENT_INDEX_KEY, _mutate_index)
        return saved

    async def prune_evidence_ledger(self, *, max_retained: int = 2000) -> int:
        """Prune oldest unreferenced evidence records beyond ``max_retained``.

        Never deletes evidence referenced by any active development or published article.
        """
        cap = max(1, int(max_retained))
        protected_ids: set[str] = set()
        for dev in await self.list_developments():
            protected_ids.update(dev.evidence_ids)
        for article in await self.list_articles():
            for ref in article.evidence_refs:
                protected_ids.add(ref.id)
            for claim in article.claims:
                protected_ids.update(claim.evidence_ids)

        stale_ids_box: list[str] = []

        def _mutate_index(raw: Any | None) -> Any:
            stale_ids_box.clear()
            if not isinstance(raw, dict):
                return _SKIP_WRITE
            idx_records: dict[str, dict[str, Any]] = dict(raw.get("records") or {})
            idx_dedupe: dict[str, str] = dict(raw.get("dedupe_keys") or {})
            if len(idx_records) <= cap:
                return _SKIP_WRITE

            excess = len(idx_records) - cap
            prunable = [
                (ev_id, meta)
                for ev_id, meta in idx_records.items()
                if ev_id not in protected_ids and isinstance(meta, dict)
            ]
            prunable.sort(
                key=lambda pair: (
                    _as_utc(pair[1].get("first_seen_at")) or datetime.min.replace(tzinfo=UTC),
                    pair[0],
                )
            )
            to_drop = prunable[:excess]
            if not to_drop:
                return _SKIP_WRITE
            for ev_id, meta in to_drop:
                idx_records.pop(ev_id, None)
                dk = meta.get("dedupe_key")
                if isinstance(dk, str) and idx_dedupe.get(dk) == ev_id:
                    idx_dedupe.pop(dk, None)
                stale_ids_box.append(ev_id)
            return {"records": idx_records, "dedupe_keys": idx_dedupe}

        await self.update_json(_EVIDENCE_INDEX_KEY, _mutate_index)
        for ev_id in stale_ids_box:
            await self.delete_blob(f"evidence/{_safe_segment(ev_id)}.json")
        return len(stale_ids_box)

    async def prune_sweep_runs(self, *, max_retained: int = 200) -> int:
        """Prune oldest clustered sweep runs beyond ``max_retained`` (protects unclustered sweeps)."""
        cap = max(1, int(max_retained))
        stale_ids_box: list[str] = []

        def _mutate_index(raw: Any | None) -> Any:
            stale_ids_box.clear()
            if not isinstance(raw, dict) or len(raw) <= cap:
                return _SKIP_WRITE
            entries: dict[str, dict[str, Any]] = dict(raw)
            excess = len(entries) - cap
            prunable = [
                (sid, meta)
                for sid, meta in entries.items()
                if isinstance(meta, dict) and bool(meta.get("clustered"))
            ]
            prunable.sort(
                key=lambda pair: (
                    _as_utc(pair[1].get("completed_at")) or datetime.min.replace(tzinfo=UTC),
                    pair[0],
                )
            )
            to_drop = prunable[:excess]
            if not to_drop:
                return _SKIP_WRITE
            for sid, _meta in to_drop:
                entries.pop(sid, None)
                stale_ids_box.append(sid)
            return entries

        await self.update_json(_SWEEP_INDEX_KEY, _mutate_index)
        for sid in stale_ids_box:
            await self.delete_blob(f"news_scout/sweeps/{_safe_segment(sid)}.json")
        return len(stale_ids_box)

    async def prune_developments(self, *, max_retained: int = 500) -> int:
        """Prune oldest drafted developments beyond ``max_retained`` not referenced by stored articles."""
        cap = max(1, int(max_retained))
        protected_dev_ids: set[str] = set()
        for article in await self.list_articles():
            if article.development_id:
                protected_dev_ids.add(article.development_id)
            if article.story_parent_id:
                protected_dev_ids.add(article.story_parent_id)

        stale_ids_box: list[str] = []

        def _mutate_index(raw: Any | None) -> Any:
            stale_ids_box.clear()
            if not isinstance(raw, dict) or len(raw) <= cap:
                return _SKIP_WRITE
            entries: dict[str, dict[str, Any]] = dict(raw)
            excess = len(entries) - cap
            prunable = [
                (dev_id, meta)
                for dev_id, meta in entries.items()
                if dev_id not in protected_dev_ids
                and isinstance(meta, dict)
                and meta.get("status") == "drafted"
            ]
            prunable.sort(
                key=lambda pair: (
                    _as_utc(pair[1].get("last_updated_at")) or datetime.min.replace(tzinfo=UTC),
                    pair[0],
                )
            )
            to_drop = prunable[:excess]
            if not to_drop:
                return _SKIP_WRITE
            for dev_id, _meta in to_drop:
                entries.pop(dev_id, None)
                stale_ids_box.append(dev_id)
            return entries

        await self.update_json(_DEVELOPMENT_INDEX_KEY, _mutate_index)
        for dev_id in stale_ids_box:
            await self.delete_blob(f"developments/{_safe_segment(dev_id)}.json")
        return len(stale_ids_box)

    async def get_system_health_metrics(self, settings: Settings) -> SystemHealthMetrics:
        """Compute a unified Systems Thinking health snapshot across all durable stocks."""
        from outside_in_agents.helpers.eval_trends import build_agent_trend_summaries

        now_dt = datetime.now(UTC)
        sites = await self.list_sites()
        active_trusted_sites = sum(1 for s in sites if s.status == "trusted" and not s.paused)
        paused_sites = sum(1 for s in sites if s.status == "trusted" and s.paused)

        crawls = await self.list_crawl_items()
        unprocessed = [c for c in crawls if not c.processed_by_researcher and not c.quarantined]
        quarantined_count = sum(1 for c in crawls if c.quarantined)
        oldest_age_minutes: float | None = None
        if unprocessed:
            parsed_times = [ts for ts in (_as_utc(c.crawled_at) for c in unprocessed) if ts is not None]
            if parsed_times:
                oldest_dt = min(parsed_times)
                oldest_age_minutes = round(max(0.0, (now_dt - oldest_dt).total_seconds() / 60.0), 2)

        stock = await self.get_top_story_stock()
        episodes = await self.list_podcast_episodes()
        all_addendums = await self.get_all_addendums()
        active_addendums_by_agent = {
            agent: sum(1 for rule in rules if rule.active) for agent, rules in all_addendums.items()
        }
        unack_notifications = await self.list_notifications(include_acknowledged=False)
        active_leases = await self.list_active_leases(now=now_dt)
        eval_trends = await build_agent_trend_summaries(self, settings)

        # Evidence Ledger count (fast path via index)
        raw_ev_index = await self._read_json(_EVIDENCE_INDEX_KEY)
        if isinstance(raw_ev_index, dict) and isinstance(raw_ev_index.get("records"), dict):
            evidence_count = len(raw_ev_index["records"])
        else:
            evidence_count = len(await self.list_evidence())

        # Development counts (fast path via index)
        raw_dev_index = await self._read_json(_DEVELOPMENT_INDEX_KEY)
        if isinstance(raw_dev_index, dict):
            dev_metas = [m for m in raw_dev_index.values() if isinstance(m, dict)]
            developments_pending = sum(1 for m in dev_metas if m.get("status") in {"pending_draft", "failed"})
            developments_drafted = sum(1 for m in dev_metas if m.get("status") == "drafted")
            developments_quarantined = sum(1 for m in dev_metas if m.get("status") == "quarantined")
        else:
            all_devs = await self.list_developments()
            developments_pending = sum(1 for d in all_devs if d.status in {"pending_draft", "failed"})
            developments_drafted = sum(1 for d in all_devs if d.status == "drafted")
            developments_quarantined = sum(1 for d in all_devs if d.status == "quarantined")

        # Facet sweep backlog and Web IQ request telemetry (fast path via index)
        seven_days_ago = now_dt - timedelta(days=7)
        raw_sweep_index = await self._read_json(_SWEEP_INDEX_KEY)
        if isinstance(raw_sweep_index, dict):
            sweep_metas = [m for m in raw_sweep_index.values() if isinstance(m, dict)]
            unclustered_sweeps = sum(1 for m in sweep_metas if not bool(m.get("clustered")))
            sorted_sweeps = sorted(
                sweep_metas,
                key=lambda m: (
                    _as_utc(m.get("completed_at")) or datetime.min.replace(tzinfo=UTC),
                    str(m.get("id") or ""),
                ),
                reverse=True,
            )
            last_sweep_web_search_requests = (
                int(sorted_sweeps[0].get("web_search_requests") or 0)
                + int(sorted_sweeps[0].get("companion_web_search_requests") or 0)
                if sorted_sweeps
                else 0
            )
            total_web_search_requests_7d = sum(
                int(m.get("web_search_requests") or 0) + int(m.get("companion_web_search_requests") or 0)
                for m in sweep_metas
                if (_as_utc(m.get("completed_at")) or datetime.min.replace(tzinfo=UTC)) >= seven_days_ago
            )
        else:
            all_sweeps = await self.list_sweep_runs()
            unclustered_sweeps = sum(1 for s in all_sweeps if not s.clustered)
            last_sweep_web_search_requests = (
                all_sweeps[0].web_search_requests + all_sweeps[0].companion_web_search_requests
                if all_sweeps
                else 0
            )
            total_web_search_requests_7d = sum(
                s.web_search_requests + s.companion_web_search_requests
                for s in all_sweeps
                if (_as_utc(s.completed_at) or datetime.min.replace(tzinfo=UTC)) >= seven_days_ago
            )

        # Action items & quarantined action reviews (fast path via index)
        raw_action_items_index = await self._read_json(_ACTION_ITEMS_INDEX_KEY)
        if isinstance(raw_action_items_index, dict):
            action_metas = [m for m in raw_action_items_index.values() if isinstance(m, dict)]
            actions_draft_ready = sum(1 for m in action_metas if m.get("status") == "draft_ready")
            actions_approved = sum(1 for m in action_metas if m.get("status") == "approved")
        else:
            all_actions = await self.list_action_items(limit=10000)
            actions_draft_ready = sum(1 for a in all_actions if a.status == "draft_ready")
            actions_approved = sum(1 for a in all_actions if a.status == "approved")

        raw_action_reviews_index = await self._read_json(_ACTION_REVIEWS_INDEX_KEY)
        if isinstance(raw_action_reviews_index, dict):
            review_metas = [m for m in raw_action_reviews_index.values() if isinstance(m, dict)]
            action_reviews_quarantined = sum(1 for m in review_metas if m.get("status") == "quarantined")
        else:
            all_reviews = await self.list_action_reviews(limit=10000)
            action_reviews_quarantined = sum(1 for r in all_reviews if r.status == "quarantined")

        return SystemHealthMetrics(
            active_trusted_sites=active_trusted_sites,
            paused_sites=paused_sites,
            unprocessed_crawl_items=len(unprocessed),
            oldest_unprocessed_age_minutes=oldest_age_minutes,
            quarantined_crawl_items=quarantined_count,
            top_story_stock_count=len(stock.entries),
            top_story_stock_capacity=stock.max_size,
            podcast_episodes_retained=len(episodes),
            active_addendums_by_agent=active_addendums_by_agent,
            unacknowledged_notifications=len(unack_notifications),
            active_leases=[lease.workflow_name for lease in active_leases],
            eval_trends=eval_trends,
            evidence_count=evidence_count,
            developments_pending=developments_pending,
            developments_drafted=developments_drafted,
            developments_quarantined=developments_quarantined,
            unclustered_sweeps=unclustered_sweeps,
            last_sweep_web_search_requests=last_sweep_web_search_requests,
            total_web_search_requests_7d=total_web_search_requests_7d,
            actions_draft_ready=actions_draft_ready,
            actions_approved=actions_approved,
            action_reviews_quarantined=action_reviews_quarantined,
        )

    async def get_system_health(self, settings: Settings) -> SystemHealthMetrics:
        """Alias for ``get_system_health_metrics``."""
        return await self.get_system_health_metrics(settings)

    # ------------------------------------------------------------------
    # Weekly Podcast Stock & Flow, Voice Rotation, Listener & Episodes
    # ------------------------------------------------------------------

    async def get_top_story_stock(self) -> TopStoryStock:
        raw = await self._read_json("podcast/top_story_stock.json")
        if raw is None:
            return TopStoryStock()
        return TopStoryStock.model_validate(raw)

    async def save_top_story_stock(self, stock: TopStoryStock) -> TopStoryStock:
        payload = stock.model_dump(mode="json")
        await self.update_json("podcast/top_story_stock.json", lambda _current: payload)
        return stock

    async def update_top_story_stock(
        self,
        mutator: Callable[[TopStoryStock], TopStoryStock],
    ) -> TopStoryStock:
        """Atomically read-modify-write the Top-Story Stock under concurrency control."""

        def _mutate(raw: Any | None) -> dict[str, Any]:
            current = TopStoryStock.model_validate(raw) if raw is not None else TopStoryStock()
            updated = mutator(current)
            return updated.model_dump(mode="json")

        saved_raw = await self.update_json("podcast/top_story_stock.json", _mutate)
        return TopStoryStock.model_validate(saved_raw)

    async def get_voice_rotation(self) -> VoiceRotationState:
        raw = await self._read_json("podcast/voice_rotation.json")
        if raw is None:
            return VoiceRotationState()
        return VoiceRotationState.model_validate(raw)

    async def save_voice_rotation(self, state: VoiceRotationState) -> VoiceRotationState:
        await self._write_json("podcast/voice_rotation.json", state.model_dump(mode="json"))
        return state

    async def get_last_user(self) -> LastUserProfile | None:
        raw = await self._read_json("state/last_user.json")
        if raw is None:
            return None
        return LastUserProfile.model_validate(raw)

    async def save_last_user(self, profile: LastUserProfile) -> LastUserProfile:
        await self._write_json("state/last_user.json", profile.model_dump(mode="json"))
        return profile

    async def list_podcast_episodes(self, limit: int | None = None) -> list[PodcastEpisode]:
        keys = await self._list_keys("podcasts/episodes/")
        episodes: list[PodcastEpisode] = []
        for key in keys:
            if not key.endswith(".json"):
                continue
            raw = await self._read_json(key)
            if raw is None:
                continue
            episodes.append(PodcastEpisode.model_validate(raw))
        episodes.sort(key=lambda ep: (ep.published_at, ep.id), reverse=True)
        if limit is not None:
            return episodes[:limit]
        return episodes

    async def get_podcast_episode(self, episode_id: str) -> PodcastEpisode | None:
        raw = await self._read_json(f"podcasts/episodes/{_safe_segment(episode_id)}.json")
        if raw is None:
            return None
        return PodcastEpisode.model_validate(raw)

    async def save_podcast_episode_with_retention(
        self,
        episode: PodcastEpisode,
        audio_bytes: bytes,
        *,
        max_episodes: int = 4,
    ) -> tuple[PodcastEpisode, list[str]]:
        """Persist episode MP3 + metadata and prune older episodes beyond retention limit."""
        audio_path = normalize_storage_key(
            episode.audio_blob_path or f"podcasts/audio/{_safe_segment(episode.id)}.mp3"
        )
        content_type = episode.audio_content_type or "audio/mpeg"
        await self.write_binary(audio_path, audio_bytes, content_type=content_type)

        stored_episode = episode.model_copy(
            update={
                "audio_blob_path": audio_path,
                "audio_size_bytes": len(audio_bytes),
                "story_count": len(episode.stories),
            }
        )
        ep_key = f"podcasts/episodes/{_safe_segment(stored_episode.id)}.json"
        await self._write_json(ep_key, stored_episode.model_dump(mode="json"))

        retained_limit = max(1, int(max_episodes))
        all_episodes = await self.list_podcast_episodes()
        pruned_ids: list[str] = []
        for stale in all_episodes[retained_limit:]:
            pruned_ids.append(stale.id)
            await self.delete_blob(f"podcasts/episodes/{_safe_segment(stale.id)}.json")
            if stale.audio_blob_path:
                await self.delete_blob(stale.audio_blob_path)
            else:
                await self.delete_blob(f"podcasts/audio/{_safe_segment(stale.id)}.mp3")
            seg_prefix = f"podcasts/segments/{_safe_segment(stale.id)}/"
            for seg_key in await self._list_all_keys(seg_prefix):
                await self.delete_blob(seg_key)
        return stored_episode, pruned_ids

    async def cleanup_orphaned_podcast_segments(self, valid_episode_ids: set[str]) -> int:
        """Delete `podcasts/segments/<ep_id>/...` blobs not referenced by any retained episode."""
        safe_valid = set(valid_episode_ids)
        for ep_id in valid_episode_ids:
            try:
                safe_valid.add(_safe_segment(ep_id))
            except ValueError:
                continue

        deleted = 0
        for key in await self._list_all_keys("podcasts/segments/"):
            parts = key.split("/")
            if len(parts) < 3 or parts[0] != "podcasts" or parts[1] != "segments":
                continue
            episode_dir = parts[2]
            if episode_dir not in safe_valid and await self.delete_blob(key):
                deleted += 1
        return deleted

    # ------------------------------------------------------------------
    # Persona Profiles, Workspaces, Action Reviews, Action Items & Artifacts
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_persona_id(persona_id: str) -> PersonaId:
        cleaned = (persona_id or "").strip()
        if cleaned not in _VALID_PERSONA_IDS:
            raise ValueError(
                f"Unknown persona_id {persona_id!r}; expected one of {sorted(_VALID_PERSONA_IDS)}"
            )
        return cleaned  # type: ignore[return-value]

    async def list_personas(self) -> list[PersonaProfile]:
        raw = await self._read_json(_PERSONA_PROFILES_KEY)
        if raw is None:
            personas = build_seed_personas()
            await self._write_json(
                _PERSONA_PROFILES_KEY,
                [p.model_dump(mode="json") for p in personas],
            )
            return personas
        return _PERSONAS_ADAPTER.validate_python(raw)

    async def get_persona(self, persona_id: str) -> PersonaProfile | None:
        cleaned = (persona_id or "").strip()
        for persona in await self.list_personas():
            if persona.id == cleaned:
                return persona
        return None

    async def get_persona_workspace(self, persona_id: str) -> PersonaWorkspace:
        valid_id = self._validate_persona_id(persona_id)
        ws_key = f"personas/{_safe_segment(valid_id)}/workspace.json"
        raw = await self._read_json(ws_key)
        if raw is None:
            workspace = build_seed_workspace(valid_id)
            await self._write_json(ws_key, workspace.model_dump(mode="json"))
            return workspace
        return PersonaWorkspace.model_validate(raw)

    async def save_persona_workspace(self, workspace: PersonaWorkspace) -> PersonaWorkspace:
        valid_id = self._validate_persona_id(workspace.persona_id)
        ws_key = f"personas/{_safe_segment(valid_id)}/workspace.json"
        payload = workspace.model_dump(mode="json")
        await self.update_json(ws_key, lambda _current: payload)
        return workspace

    async def update_persona_workspace(
        self,
        persona_id: str,
        mutator: Callable[[PersonaWorkspace], PersonaWorkspace],
    ) -> PersonaWorkspace:
        """Atomically read-modify-write a persona's M365 workspace under concurrency control."""
        valid_id = self._validate_persona_id(persona_id)
        ws_key = f"personas/{_safe_segment(valid_id)}/workspace.json"

        def _mutate(raw: Any | None) -> dict[str, Any]:
            current = (
                PersonaWorkspace.model_validate(raw) if raw is not None else build_seed_workspace(valid_id)
            )
            updated = mutator(current)
            if updated.updated_at == current.updated_at:
                updated = updated.model_copy(update={"updated_at": utc_now_iso()})
            return updated.model_dump(mode="json")

        saved_raw = await self.update_json(ws_key, _mutate)
        return PersonaWorkspace.model_validate(saved_raw)

    async def reset_persona_workspace(self, persona_id: str) -> PersonaWorkspace:
        """Reset a persona's workspace back to fresh seeded state with rolling 5-business-day calendar."""
        valid_id = self._validate_persona_id(persona_id)
        fresh = build_seed_workspace(valid_id)
        return await self.save_persona_workspace(fresh)

    @staticmethod
    def _action_review_index_entry(review: ActionReviewRecord) -> dict[str, Any]:
        return {
            "id": review.id,
            "persona_id": review.persona_id,
            "source_type": review.source_type,
            "source_id": review.source_id,
            "source_title": review.source_title,
            "status": review.status,
            "attempt_count": int(review.attempt_count),
            "created_at": review.created_at,
            "updated_at": review.updated_at,
        }

    async def save_action_review(self, review: ActionReviewRecord) -> ActionReviewRecord:
        key = f"actions/reviews/{_safe_segment(review.id)}.json"
        await self._write_json(key, review.model_dump(mode="json"))

        entry = self._action_review_index_entry(review)

        def _mutate_index(raw: Any | None) -> dict[str, dict[str, Any]]:
            entries: dict[str, dict[str, Any]] = dict(raw) if isinstance(raw, dict) else {}
            entries[review.id] = entry
            return entries

        await self.update_json(_ACTION_REVIEWS_INDEX_KEY, _mutate_index)
        return review

    async def get_action_review(self, review_id: str) -> ActionReviewRecord | None:
        raw = await self._read_json(f"actions/reviews/{_safe_segment(review_id)}.json")
        if raw is None:
            return None
        return ActionReviewRecord.model_validate(raw)

    async def find_action_review(
        self,
        persona_id: str,
        source_type: str,
        source_id: str,
    ) -> ActionReviewRecord | None:
        pid = (persona_id or "").strip()
        stype = (source_type or "").strip()
        sid = (source_id or "").strip()
        if not pid or not stype or not sid:
            return None

        raw_index = await self._read_json(_ACTION_REVIEWS_INDEX_KEY)
        if isinstance(raw_index, dict):
            candidates: list[tuple[datetime, datetime, str]] = []
            for rev_id, meta in raw_index.items():
                if not isinstance(meta, dict):
                    continue
                if (
                    meta.get("persona_id") == pid
                    and meta.get("source_type") == stype
                    and meta.get("source_id") == sid
                ):
                    upd_dt = _as_utc(meta.get("updated_at")) or datetime.min.replace(tzinfo=UTC)
                    cre_dt = _as_utc(meta.get("created_at")) or upd_dt
                    candidates.append((upd_dt, cre_dt, rev_id))
            candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
            for _upd, _cre, rev_id in candidates:
                review = await self.get_action_review(rev_id)
                if (
                    review is not None
                    and review.persona_id == pid
                    and review.source_type == stype
                    and review.source_id == sid
                ):
                    return review
            return None

        matches: list[ActionReviewRecord] = []
        keys = [
            k
            for k in await self._list_keys("actions/reviews/")
            if k.endswith(".json") and k != _ACTION_REVIEWS_INDEX_KEY and not k.endswith("/_index.json")
        ]
        for key in keys:
            raw = await self._read_json(key)
            if raw is None:
                continue
            review = ActionReviewRecord.model_validate(raw)
            if review.persona_id == pid and review.source_type == stype and review.source_id == sid:
                matches.append(review)
        if not matches:
            return None
        matches.sort(
            key=lambda r: (
                _as_utc(r.updated_at) or datetime.min.replace(tzinfo=UTC),
                _as_utc(r.created_at) or datetime.min.replace(tzinfo=UTC),
                r.id,
            ),
            reverse=True,
        )
        return matches[0]

    async def list_action_reviews(
        self,
        *,
        persona_id: str | None = None,
        status: str | None = None,
        limit: int = 200,
    ) -> list[ActionReviewRecord]:
        if limit <= 0:
            return []
        pid = persona_id.strip() if isinstance(persona_id, str) and persona_id.strip() else None
        st = status.strip() if isinstance(status, str) and status.strip() else None

        raw_index = await self._read_json(_ACTION_REVIEWS_INDEX_KEY)
        reviews: list[ActionReviewRecord] = []
        if isinstance(raw_index, dict):
            candidates: list[tuple[datetime, str]] = []
            for rev_id, meta in raw_index.items():
                if not isinstance(meta, dict):
                    continue
                if pid is not None and meta.get("persona_id") != pid:
                    continue
                if st is not None and meta.get("status") != st:
                    continue
                sort_dt = (
                    _as_utc(meta.get("updated_at"))
                    or _as_utc(meta.get("created_at"))
                    or datetime.min.replace(tzinfo=UTC)
                )
                candidates.append((sort_dt, rev_id))
            candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
            for _dt, rev_id in candidates:
                if len(reviews) >= limit:
                    break
                review = await self.get_action_review(rev_id)
                if review is None:
                    continue
                if pid is not None and review.persona_id != pid:
                    continue
                if st is not None and review.status != st:
                    continue
                reviews.append(review)
        else:
            keys = [
                k
                for k in await self._list_keys("actions/reviews/")
                if k.endswith(".json") and k != _ACTION_REVIEWS_INDEX_KEY and not k.endswith("/_index.json")
            ]
            for key in keys:
                raw = await self._read_json(key)
                if raw is None:
                    continue
                review = ActionReviewRecord.model_validate(raw)
                if pid is not None and review.persona_id != pid:
                    continue
                if st is not None and review.status != st:
                    continue
                reviews.append(review)

        reviews.sort(
            key=lambda r: (
                _as_utc(r.updated_at) or _as_utc(r.created_at) or datetime.min.replace(tzinfo=UTC),
                r.id,
            ),
            reverse=True,
        )
        return reviews[:limit]

    async def requeue_action_review(self, review_id: str) -> ActionReviewRecord | None:
        """Reset a quarantined or failed action review so ActionAgent retries it on the next tick.

        Preserves the review record ID and source provenance while resetting ``status`` to
        ``"failed"`` with ``attempt_count=0``, ``last_error=None``, ``next_retry_after=None``,
        ``quarantined_at=None``, and ``quarantine_reason=None`` so retry eligibility treats the
        tuple as immediately due with a fresh failure budget.
        """
        key = f"actions/reviews/{_safe_segment(review_id)}.json"
        updated_box: list[ActionReviewRecord | None] = [None]
        now_iso = utc_now_iso()

        def _mutate_review(raw: Any | None) -> Any:
            updated_box[0] = None
            if raw is None:
                return _SKIP_WRITE
            existing = ActionReviewRecord.model_validate(raw)
            updated = existing.model_copy(
                update={
                    "status": "failed",
                    "attempt_count": 0,
                    "last_error": None,
                    "next_retry_after": None,
                    "quarantined_at": None,
                    "quarantine_reason": None,
                    "updated_at": now_iso,
                }
            )
            updated_box[0] = updated
            return updated.model_dump(mode="json")

        await self.update_json(key, _mutate_review)
        saved = updated_box[0]
        if saved is None:
            return None

        entry = self._action_review_index_entry(saved)

        def _mutate_index(raw: Any | None) -> dict[str, dict[str, Any]]:
            entries: dict[str, dict[str, Any]] = dict(raw) if isinstance(raw, dict) else {}
            entries[saved.id] = entry
            return entries

        await self.update_json(_ACTION_REVIEWS_INDEX_KEY, _mutate_index)
        return saved

    @staticmethod
    def _action_item_index_entry(item: ActionItem) -> dict[str, Any]:
        return {
            "id": item.id,
            "review_id": item.review_id,
            "persona_id": item.persona_id,
            "source_type": item.source_type,
            "source_id": item.source_id,
            "action_type": item.action_type,
            "status": item.status,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
            "artifact_storage_key": item.artifact.storage_key if item.artifact is not None else None,
        }

    async def save_action_item(
        self,
        item: ActionItem,
        *,
        max_retained: int | None = None,
    ) -> ActionItem:
        key = f"actions/items/{_safe_segment(item.id)}.json"
        await self._write_json(key, item.model_dump(mode="json"))

        cap = max(
            1,
            int(
                max_retained if max_retained is not None else self._retention_settings().max_actions_retained
            ),
        )
        entry = self._action_item_index_entry(item)
        stale_box: list[tuple[str, str | None]] = []

        status_priority = {"dismissed": 0, "approved": 1, "draft_ready": 2}

        def _mutate_index(raw: Any | None) -> dict[str, dict[str, Any]]:
            stale_box.clear()
            entries: dict[str, dict[str, Any]] = dict(raw) if isinstance(raw, dict) else {}
            entries[item.id] = entry
            if len(entries) > cap:
                excess = len(entries) - cap
                prunable = [
                    (aid, meta) for aid, meta in entries.items() if aid != item.id and isinstance(meta, dict)
                ]
                prunable.sort(
                    key=lambda pair: (
                        status_priority.get(str(pair[1].get("status") or ""), 2),
                        _as_utc(pair[1].get("created_at")) or datetime.min.replace(tzinfo=UTC),
                        pair[0],
                    )
                )
                for aid, meta in prunable[:excess]:
                    entries.pop(aid, None)
                    art_key = meta.get("artifact_storage_key")
                    stale_box.append((aid, art_key if isinstance(art_key, str) else None))
            return entries

        await self.update_json(_ACTION_ITEMS_INDEX_KEY, _mutate_index)

        for stale_id, stale_art_key in stale_box:
            await self.delete_blob(f"actions/items/{_safe_segment(stale_id)}.json")
            if stale_art_key and stale_art_key.startswith("actions/artifacts/"):
                await self.delete_blob(stale_art_key)
            art_prefix = f"actions/artifacts/{_safe_segment(stale_id)}/"
            for art_blob in await self._list_all_keys(art_prefix):
                await self.delete_blob(art_blob)

        return item

    async def get_action_item(self, action_id: str) -> ActionItem | None:
        raw = await self._read_json(f"actions/items/{_safe_segment(action_id)}.json")
        if raw is None:
            return None
        return ActionItem.model_validate(raw)

    async def list_action_items(
        self,
        *,
        persona_id: str | None = None,
        source_type: str | None = None,
        source_id: str | None = None,
        status: str | None = None,
        action_type: str | None = None,
        limit: int = 200,
    ) -> list[ActionItem]:
        if limit <= 0:
            return []
        pid = persona_id.strip() if isinstance(persona_id, str) and persona_id.strip() else None
        stype = source_type.strip() if isinstance(source_type, str) and source_type.strip() else None
        sid = source_id.strip() if isinstance(source_id, str) and source_id.strip() else None
        st = status.strip() if isinstance(status, str) and status.strip() else None
        atype = action_type.strip() if isinstance(action_type, str) and action_type.strip() else None

        raw_index = await self._read_json(_ACTION_ITEMS_INDEX_KEY)
        items: list[ActionItem] = []
        if isinstance(raw_index, dict):
            candidates: list[tuple[datetime, str]] = []
            for aid, meta in raw_index.items():
                if not isinstance(meta, dict):
                    continue
                if pid is not None and meta.get("persona_id") != pid:
                    continue
                if stype is not None and meta.get("source_type") != stype:
                    continue
                if sid is not None and meta.get("source_id") != sid:
                    continue
                if st is not None and meta.get("status") != st:
                    continue
                if atype is not None and meta.get("action_type") != atype:
                    continue
                cre_dt = _as_utc(meta.get("created_at")) or datetime.min.replace(tzinfo=UTC)
                candidates.append((cre_dt, aid))
            candidates.sort(key=lambda pair: (pair[0], pair[1]), reverse=True)
            for _dt, aid in candidates:
                if len(items) >= limit:
                    break
                item = await self.get_action_item(aid)
                if item is None:
                    continue
                if pid is not None and item.persona_id != pid:
                    continue
                if stype is not None and item.source_type != stype:
                    continue
                if sid is not None and item.source_id != sid:
                    continue
                if st is not None and item.status != st:
                    continue
                if atype is not None and item.action_type != atype:
                    continue
                items.append(item)
        else:
            keys = [
                k
                for k in await self._list_keys("actions/items/")
                if k.endswith(".json") and k != _ACTION_ITEMS_INDEX_KEY and not k.endswith("/_index.json")
            ]
            for key in keys:
                raw = await self._read_json(key)
                if raw is None:
                    continue
                item = ActionItem.model_validate(raw)
                if pid is not None and item.persona_id != pid:
                    continue
                if stype is not None and item.source_type != stype:
                    continue
                if sid is not None and item.source_id != sid:
                    continue
                if st is not None and item.status != st:
                    continue
                if atype is not None and item.action_type != atype:
                    continue
                items.append(item)

        items.sort(
            key=lambda a: (_as_utc(a.created_at) or datetime.min.replace(tzinfo=UTC), a.id),
            reverse=True,
        )
        return items[:limit]

    async def update_action_item(
        self,
        action_id: str,
        mutator: Callable[[ActionItem], ActionItem],
    ) -> ActionItem | None:
        """Atomically update an ActionItem blob and synchronize the action item index."""
        key = f"actions/items/{_safe_segment(action_id)}.json"
        updated_box: list[ActionItem | None] = [None]

        def _mutate_item(raw: Any | None) -> Any:
            updated_box[0] = None
            if raw is None:
                return _SKIP_WRITE
            current = ActionItem.model_validate(raw)
            updated = mutator(current)
            if updated.updated_at == current.updated_at:
                updated = updated.model_copy(update={"updated_at": utc_now_iso()})
            updated_box[0] = updated
            return updated.model_dump(mode="json")

        await self.update_json(key, _mutate_item)
        saved = updated_box[0]
        if saved is None:
            return None

        entry = self._action_item_index_entry(saved)

        def _mutate_index(raw: Any | None) -> dict[str, dict[str, Any]]:
            entries: dict[str, dict[str, Any]] = dict(raw) if isinstance(raw, dict) else {}
            entries[saved.id] = entry
            return entries

        await self.update_json(_ACTION_ITEMS_INDEX_KEY, _mutate_index)
        return saved

    async def save_action_artifact_bytes(
        self,
        action_id: str,
        filename: str,
        data: bytes,
        content_type: str,
    ) -> str:
        """Persist an offline-generated action artifact and return its logical storage key."""
        raw_name = (filename or "").strip()
        if not raw_name or "/" in raw_name or "\\" in raw_name or raw_name in {".", ".."} or ".." in raw_name:
            raise ValueError(f"Unsafe action artifact filename: {filename!r}")
        safe_filename = _safe_segment(raw_name)
        storage_key = f"actions/artifacts/{_safe_segment(action_id)}/{safe_filename}"
        return await self.write_binary(storage_key, data, content_type=content_type)

    async def read_action_artifact_bytes(self, storage_key: str) -> bytes | None:
        """Read an offline-generated action artifact strictly under ``actions/artifacts/``."""
        norm_key = normalize_storage_key(storage_key)
        if not norm_key.startswith("actions/artifacts/"):
            raise ValueError(f"Invalid action artifact storage key: {storage_key!r}")
        return await self.read_binary(norm_key)

    async def get_action_counts_by_source(self) -> dict[str, int]:
        """Return counts of non-dismissed ActionItems grouped by ``source_id``."""
        raw_index = await self._read_json(_ACTION_ITEMS_INDEX_KEY)
        counts: dict[str, int] = {}
        if isinstance(raw_index, dict):
            for meta in raw_index.values():
                if not isinstance(meta, dict):
                    continue
                if meta.get("status") == "dismissed":
                    continue
                sid = str(meta.get("source_id") or "").strip()
                if sid:
                    counts[sid] = counts.get(sid, 0) + 1
            return counts
        for item in await self.list_action_items(limit=10000):
            if item.status == "dismissed":
                continue
            counts[item.source_id] = counts.get(item.source_id, 0) + 1
        return counts

    async def get_action_counts_by_persona(self) -> dict[str, dict[str, int]]:
        """Return per-persona ActionItem counts broken down by ``draft_ready``, ``approved``, and ``dismissed``."""
        counts: dict[str, dict[str, int]] = {
            persona.id: {"draft_ready": 0, "approved": 0, "dismissed": 0} for persona in build_seed_personas()
        }
        raw_index = await self._read_json(_ACTION_ITEMS_INDEX_KEY)
        if isinstance(raw_index, dict):
            for meta in raw_index.values():
                if not isinstance(meta, dict):
                    continue
                pid = str(meta.get("persona_id") or "").strip()
                status = str(meta.get("status") or "").strip()
                if not pid or status not in {"draft_ready", "approved", "dismissed"}:
                    continue
                bucket = counts.setdefault(pid, {"draft_ready": 0, "approved": 0, "dismissed": 0})
                bucket[status] += 1
            return counts
        for item in await self.list_action_items(limit=10000):
            bucket = counts.setdefault(item.persona_id, {"draft_ready": 0, "approved": 0, "dismissed": 0})
            if item.status in bucket:
                bucket[item.status] += 1
        return counts


class LocalFileStorageRepository(StorageRepository):
    """Filesystem JSON repository for local development and automated testing."""

    def __init__(self, base_dir: str | Path, *, settings: Settings | None = None) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._settings = settings

    def _resolve_path(self, key: str) -> Path:
        raw_base = os.path.abspath(str(self.base_dir))
        candidate = Path(os.path.abspath(os.path.join(raw_base, *key.split("/"))))
        try:
            candidate.relative_to(Path(raw_base))
        except ValueError as exc:
            raise ValueError(f"Storage key escapes base directory: {key!r}") from exc
        return candidate

    async def _read_json(self, key: str) -> Any | None:
        path = self._resolve_path(key)
        lock = _get_path_lock(path)

        def _locked_read() -> Any | None:
            with lock:
                if not path.is_file():
                    return None
                try:
                    content = path.read_text(encoding="utf-8")
                except FileNotFoundError:
                    return None
                return json.loads(content)

        return await asyncio.to_thread(_locked_read)

    async def _write_json(self, key: str, payload: Any) -> None:
        path = self._resolve_path(key)
        lock = _get_path_lock(path)
        serialized = json.dumps(payload, indent=2, ensure_ascii=False)

        def _locked_write() -> None:
            with lock:
                self._atomic_write(path, serialized)

        await asyncio.to_thread(_locked_write)

    async def update_json(
        self,
        path: str,
        mutator: Callable[[Any | None], Any],
    ) -> Any:
        key = normalize_storage_key(path)
        target = self._resolve_path(key)
        lock = _get_path_lock(target)

        def _locked_update() -> Any:
            with lock:
                if target.is_file():
                    try:
                        current = json.loads(target.read_text(encoding="utf-8"))
                    except FileNotFoundError:
                        current = None
                else:
                    current = None
                updated = mutator(current)
                if updated is _SKIP_WRITE:
                    return current
                serialized = json.dumps(updated, indent=2, ensure_ascii=False)
                self._atomic_write(target, serialized)
                return updated

        return await asyncio.to_thread(_locked_update)

    @staticmethod
    def _atomic_write(path: Path, serialized: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
        try:
            tmp_path.write_text(serialized, encoding="utf-8")
            for attempt in range(6):
                try:
                    os.replace(tmp_path, path)
                    return
                except PermissionError:
                    if attempt == 5:
                        raise
                    time.sleep(0.005 * (attempt + 1))
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    async def _list_keys(self, prefix: str) -> list[str]:
        norm_prefix = prefix.rstrip("/")
        target_dir = self._resolve_path(norm_prefix) if norm_prefix else self.base_dir
        if not target_dir.exists():
            return []

        def _scan() -> list[str]:
            found: list[str] = []
            for p in target_dir.rglob("*.json"):
                if p.is_file() and not p.name.startswith("."):
                    rel = p.relative_to(self.base_dir).as_posix()
                    found.append(rel)
            return sorted(found)

        return await asyncio.to_thread(_scan)

    async def _list_all_keys(self, prefix: str) -> list[str]:
        norm_prefix = prefix.rstrip("/")
        target_dir = self._resolve_path(norm_prefix) if norm_prefix else self.base_dir
        if not target_dir.exists():
            return []

        def _scan_all() -> list[str]:
            found: list[str] = []
            for p in target_dir.rglob("*"):
                if p.is_file() and not p.name.startswith("."):
                    rel = p.relative_to(self.base_dir).as_posix()
                    found.append(rel)
            return sorted(found)

        return await asyncio.to_thread(_scan_all)

    @staticmethod
    def _atomic_write_bytes(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
        try:
            tmp_path.write_bytes(data)
            for attempt in range(6):
                try:
                    os.replace(tmp_path, path)
                    return
                except PermissionError:
                    if attempt == 5:
                        raise
                    time.sleep(0.005 * (attempt + 1))
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    @staticmethod
    def _guess_content_type(path: Path) -> str:
        suffix = path.suffix.lower()
        explicit = {
            ".mp3": "audio/mpeg",
            ".json": "application/json; charset=utf-8",
            ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".ics": "text/calendar; charset=utf-8",
            ".eml": "message/rfc822",
            ".md": "text/markdown; charset=utf-8",
            ".html": "text/html; charset=utf-8",
        }
        if suffix in explicit:
            return explicit[suffix]
        guessed, _ = mimetypes.guess_type(path.name)
        return guessed or "application/octet-stream"

    async def write_binary(
        self,
        path: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        del content_type
        key = normalize_storage_key(path)
        target = self._resolve_path(key)
        lock = _get_path_lock(target)

        def _locked_write_bytes() -> None:
            with lock:
                self._atomic_write_bytes(target, data)

        await asyncio.to_thread(_locked_write_bytes)
        return key

    async def read_binary(self, path: str) -> bytes | None:
        target = self._resolve_path(normalize_storage_key(path))
        lock = _get_path_lock(target)

        def _locked_read_bytes() -> bytes | None:
            with lock:
                if not target.is_file():
                    return None
                try:
                    return target.read_bytes()
                except FileNotFoundError:
                    return None

        return await asyncio.to_thread(_locked_read_bytes)

    async def get_binary_metadata(self, path: str) -> tuple[int, str] | None:
        target = self._resolve_path(normalize_storage_key(path))
        if not target.is_file():
            return None
        stat = await asyncio.to_thread(target.stat)
        return (int(stat.st_size), self._guess_content_type(target))

    async def iter_binary_range(
        self,
        path: str,
        start: int,
        end: int,
        chunk_size: int = 65536,
    ) -> AsyncIterator[bytes]:
        if start < 0 or end < start:
            raise ValueError(f"Invalid byte range [{start}, {end}]")
        target = self._resolve_path(normalize_storage_key(path))
        if not target.is_file():
            raise FileNotFoundError(f"Binary blob not found: {path}")

        step = max(1024, int(chunk_size))
        offset = start
        remaining = end - start + 1

        def _read_slice(pos: int, size: int) -> bytes:
            with target.open("rb") as fh:
                fh.seek(pos)
                return fh.read(size)

        while remaining > 0:
            to_read = min(step, remaining)
            chunk = await asyncio.to_thread(_read_slice, offset, to_read)
            if not chunk:
                break
            yield chunk
            offset += len(chunk)
            remaining -= len(chunk)

    async def delete_blob(self, path: str) -> bool:
        target = self._resolve_path(normalize_storage_key(path))
        lock = _get_path_lock(target)

        def _locked_delete() -> bool:
            with lock:
                if not target.is_file():
                    return False
                target.unlink(missing_ok=True)
                return True

        return await asyncio.to_thread(_locked_delete)

    async def close(self) -> None:
        return None


class AzureBlobStorageRepository(StorageRepository):
    """Azure Blob Storage repository using Entra ID RBAC (no shared keys or SAS)."""

    def __init__(self, settings: Settings) -> None:
        if not settings.storage_account_url:
            raise ValueError(
                "OUTSIDE_IN_STORAGE_ACCOUNT_URL is required when OUTSIDE_IN_STORAGE_MODE=azure_blob"
            )
        from azure.storage.blob.aio import BlobServiceClient

        self._settings = settings
        self._credential = get_entra_credential(settings)
        self._service_client = BlobServiceClient(
            account_url=settings.storage_account_url,
            credential=self._credential,
        )
        self._container_client = self._service_client.get_container_client(settings.storage_container)
        self._container_checked = False

    async def _ensure_container(self) -> None:
        if self._container_checked:
            return
        from azure.core.exceptions import ResourceExistsError

        try:
            await self._container_client.create_container()
        except ResourceExistsError:
            pass
        except Exception:
            # In RBAC-scoped deployments where container already exists and Data Contributor
            # does not grant container creation permission, proceed cleanly.
            pass
        self._container_checked = True

    async def _read_json(self, key: str) -> Any | None:
        from azure.core.exceptions import ResourceNotFoundError

        await self._ensure_container()
        blob = self._container_client.get_blob_client(key)
        try:
            downloader = await blob.download_blob()
            raw_bytes = await downloader.readall()
            return json.loads(raw_bytes.decode("utf-8"))
        except ResourceNotFoundError:
            return None

    async def _write_json(self, key: str, payload: Any) -> None:
        from azure.storage.blob import ContentSettings

        await self._ensure_container()
        blob = self._container_client.get_blob_client(key)
        data = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        await blob.upload_blob(
            data,
            overwrite=True,
            content_settings=ContentSettings(content_type="application/json; charset=utf-8"),
        )

    async def update_json(
        self,
        path: str,
        mutator: Callable[[Any | None], Any],
        *,
        max_retries: int = 5,
    ) -> Any:
        from azure.core import MatchConditions
        from azure.core.exceptions import (
            ResourceExistsError,
            ResourceModifiedError,
            ResourceNotFoundError,
        )
        from azure.storage.blob import ContentSettings

        await self._ensure_container()
        key = normalize_storage_key(path)
        blob = self._container_client.get_blob_client(key)
        retries = max(1, int(max_retries))

        for attempt in range(retries):
            etag: str | None = None
            current: Any | None = None
            try:
                downloader = await blob.download_blob()
                etag = getattr(getattr(downloader, "properties", None), "etag", None)
                raw_bytes = await downloader.readall()
                current = json.loads(raw_bytes.decode("utf-8"))
            except ResourceNotFoundError:
                etag = None
                current = None

            updated = mutator(current)
            if updated is _SKIP_WRITE:
                return current

            data = json.dumps(updated, indent=2, ensure_ascii=False).encode("utf-8")
            content_settings = ContentSettings(content_type="application/json; charset=utf-8")
            try:
                if etag is not None:
                    await blob.upload_blob(
                        data,
                        overwrite=True,
                        etag=etag,
                        match_condition=MatchConditions.IfNotModified,
                        content_settings=content_settings,
                    )
                else:
                    await blob.upload_blob(
                        data,
                        overwrite=False,
                        match_condition=MatchConditions.IfMissing,
                        content_settings=content_settings,
                    )
                return updated
            except (ResourceModifiedError, ResourceExistsError):
                if attempt + 1 >= retries:
                    raise
                await asyncio.sleep(0.05 * (attempt + 1))

        raise RuntimeError(f"Exhausted optimistic concurrency retries updating blob '{key}'.")

    async def _list_keys(self, prefix: str) -> list[str]:
        await self._ensure_container()
        keys: list[str] = []
        async for blob_props in self._container_client.list_blobs(name_starts_with=prefix):
            if blob_props.name.endswith(".json"):
                keys.append(blob_props.name)
        return sorted(keys)

    async def _list_all_keys(self, prefix: str) -> list[str]:
        await self._ensure_container()
        keys: list[str] = []
        async for blob_props in self._container_client.list_blobs(name_starts_with=prefix):
            keys.append(blob_props.name)
        return sorted(keys)

    async def write_binary(
        self,
        path: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        from azure.storage.blob import ContentSettings

        await self._ensure_container()
        key = normalize_storage_key(path)
        blob = self._container_client.get_blob_client(key)
        await blob.upload_blob(
            data,
            overwrite=True,
            content_settings=ContentSettings(content_type=content_type),
        )
        return key

    async def read_binary(self, path: str) -> bytes | None:
        from azure.core.exceptions import ResourceNotFoundError

        await self._ensure_container()
        blob = self._container_client.get_blob_client(normalize_storage_key(path))
        try:
            downloader = await blob.download_blob()
            return await downloader.readall()
        except ResourceNotFoundError:
            return None

    async def get_binary_metadata(self, path: str) -> tuple[int, str] | None:
        from azure.core.exceptions import ResourceNotFoundError

        await self._ensure_container()
        blob = self._container_client.get_blob_client(normalize_storage_key(path))
        try:
            props = await blob.get_blob_properties()
            ctype = (
                props.content_settings.content_type
                if props.content_settings and props.content_settings.content_type
                else "application/octet-stream"
            )
            return (int(props.size), str(ctype))
        except ResourceNotFoundError:
            return None

    async def iter_binary_range(
        self,
        path: str,
        start: int,
        end: int,
        chunk_size: int = 65536,
    ) -> AsyncIterator[bytes]:
        if start < 0 or end < start:
            raise ValueError(f"Invalid byte range [{start}, {end}]")
        await self._ensure_container()
        key = normalize_storage_key(path)
        blob = self._container_client.get_blob_client(key)
        length = end - start + 1
        downloader = await blob.download_blob(offset=start, length=length)
        step = max(1024, int(chunk_size))
        async for raw_chunk in downloader.chunks():
            if not raw_chunk:
                continue
            if len(raw_chunk) <= step:
                yield raw_chunk
            else:
                for pos in range(0, len(raw_chunk), step):
                    yield raw_chunk[pos : pos + step]

    async def delete_blob(self, path: str) -> bool:
        from azure.core.exceptions import ResourceNotFoundError

        await self._ensure_container()
        blob = self._container_client.get_blob_client(normalize_storage_key(path))
        try:
            await blob.delete_blob()
            return True
        except ResourceNotFoundError:
            return False

    async def close(self) -> None:
        await self._service_client.close()
        if hasattr(self._credential, "close"):
            await self._credential.close()


# Backwards- and cross-module aliases matching documentation terminology.
LocalJsonStorage = LocalFileStorageRepository
AzureBlobStorage = AzureBlobStorageRepository


def create_storage_repository(settings: Settings) -> StorageRepository:
    """Instantiate the configured storage backend (local JSON or Azure Blob Storage)."""
    if settings.storage_mode == "azure_blob":
        return AzureBlobStorageRepository(settings)
    return LocalFileStorageRepository(settings.local_data_dir, settings=settings)
