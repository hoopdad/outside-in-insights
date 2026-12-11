"""Durable storage abstraction for Outside-in Insights (Local JSON & Azure Blob Storage).

All inter-agent artifacts are persisted to durable storage rather than passed
in memory across workflow edges:
- config/goals.json
- sites/registry.json
- addendums/{agent}.json
- crawls/{site_id}/{item_id}.json
- articles/{article_id}.json
- feedback/{feedback_id}.json
- workflows/{run_id}.json
- podcast/top_story_stock.json
- podcast/voice_rotation.json
- podcasts/episodes/{episode_id}.json
- podcasts/audio/{episode_id}.mp3
- podcasts/segments/{episode_id}/*.mp3
- state/last_user.json
- contexts/{workflow}/{run_id}/*.json
- drafts/{workflow}/{run_id}/*.json
- evaluations/{workflow}/{run_id}/*.json
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, TypeAdapter

from outside_in_agents.helpers.auth import get_entra_credential
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import (
    AddendumRule,
    CrawlItem,
    FeedbackRecord,
    GoalConfig,
    LastUserProfile,
    PodcastEpisode,
    ResearchArticle,
    SiteRecord,
    SiteStatus,
    TopStoryStock,
    UnreachableAlert,
    VoiceRotationState,
    WorkflowRun,
)
from outside_in_agents.helpers.seed_data import build_initial_trusted_sites, build_seed_goals

TModel = TypeVar("TModel", bound=BaseModel)

KNOWN_AGENTS: tuple[str, ...] = (
    "news_scout",
    "trusted_site_scout",
    "research_author",
    "feedback_provider",
    "podcast_producer",
)

_SITES_ADAPTER = TypeAdapter(list[SiteRecord])
_ADDENDUMS_ADAPTER = TypeAdapter(list[AddendumRule])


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

    @abstractmethod
    async def _read_json(self, key: str) -> Any | None:
        """Read and parse JSON at logical key, or return None if missing."""

    @abstractmethod
    async def _write_json(self, key: str, payload: Any) -> None:
        """Persist JSON atomically at logical key."""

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
        """Seed ONLY Owner Goals and the 7 healthy initial Web IQ trusted sites.

        Never seeds demo articles, fake suggested sites, fake unreachable alerts,
        fake crawl items, or fake workflow history.
        """
        existing_goals = await self._read_json("config/goals.json")
        existing_sites = await self._read_json("sites/registry.json")
        if existing_goals is not None and existing_sites is not None:
            return False

        if existing_goals is None:
            await self.save_goals(build_seed_goals())
        if existing_sites is None:
            await self.save_sites(build_initial_trusted_sites())
        return True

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
        await self._write_json(
            "sites/registry.json",
            [site.model_dump(mode="json") for site in sites],
        )
        return sites

    async def save_site(self, site: SiteRecord) -> SiteRecord:
        sites = await self.list_sites()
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
        await self.save_sites(updated)
        return site

    async def delete_site(self, site_id: str) -> bool:
        sites = await self.list_sites()
        remaining = [s for s in sites if s.id != site_id]
        if len(remaining) == len(sites):
            return False
        await self.save_sites(remaining)
        return True

    async def list_unreachable_alerts(self, threshold_days: int = 3) -> list[UnreachableAlert]:
        sites = await self.list_sites(status="trusted")
        alerts: list[UnreachableAlert] = []
        for site in sites:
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
        await self._write_json(
            f"addendums/{_safe_segment(agent)}.json",
            [rule.model_dump(mode="json") for rule in rules],
        )
        return rules

    async def append_addendum(self, agent: str, rule: AddendumRule) -> list[AddendumRule]:
        existing = await self.get_addendums(agent)
        existing.append(rule)
        return await self.save_addendums(agent, existing)

    async def list_crawl_items(
        self,
        *,
        unprocessed_only: bool = False,
        site_id: str | None = None,
    ) -> list[CrawlItem]:
        prefix = f"crawls/{_safe_segment(site_id)}/" if site_id else "crawls/"
        keys = await self._list_keys(prefix)
        items: list[CrawlItem] = []
        for key in keys:
            if not key.endswith(".json"):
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

    async def save_crawl_item(self, item: CrawlItem) -> CrawlItem:
        key = f"crawls/{_safe_segment(item.site_id)}/{_safe_segment(item.id)}.json"
        await self._write_json(key, item.model_dump(mode="json"))
        return item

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

    async def list_workflow_runs(self, limit: int | None = None) -> list[WorkflowRun]:
        keys = await self._list_keys("workflows/")
        runs: list[WorkflowRun] = []
        for key in keys:
            if not key.endswith(".json"):
                continue
            raw = await self._read_json(key)
            if raw is None:
                continue
            runs.append(WorkflowRun.model_validate(raw))
        runs.sort(key=lambda r: r.started_at, reverse=True)
        if limit is not None:
            return runs[:limit]
        return runs

    async def save_workflow_run(self, run: WorkflowRun) -> WorkflowRun:
        key = f"workflows/{_safe_segment(run.id)}.json"
        await self._write_json(key, run.model_dump(mode="json"))
        return run

    # ------------------------------------------------------------------
    # Weekly Podcast Stock & Flow, Voice Rotation, Listener & Episodes
    # ------------------------------------------------------------------

    async def get_top_story_stock(self) -> TopStoryStock:
        raw = await self._read_json("podcast/top_story_stock.json")
        if raw is None:
            return TopStoryStock()
        return TopStoryStock.model_validate(raw)

    async def save_top_story_stock(self, stock: TopStoryStock) -> TopStoryStock:
        await self._write_json("podcast/top_story_stock.json", stock.model_dump(mode="json"))
        return stock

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


class LocalFileStorageRepository(StorageRepository):
    """Filesystem JSON repository for local development and automated testing."""

    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._lock = asyncio.Lock()

    def _resolve_path(self, key: str) -> Path:
        candidate = (self.base_dir / Path(*key.split("/"))).resolve()
        try:
            candidate.relative_to(self.base_dir)
        except ValueError as exc:
            raise ValueError(f"Storage key escapes base directory: {key!r}") from exc
        return candidate

    async def _read_json(self, key: str) -> Any | None:
        path = self._resolve_path(key)
        if not path.is_file():
            return None
        content = await asyncio.to_thread(path.read_text, encoding="utf-8")
        return json.loads(content)

    async def _write_json(self, key: str, payload: Any) -> None:
        path = self._resolve_path(key)
        serialized = json.dumps(payload, indent=2, ensure_ascii=False)
        async with self._lock:
            await asyncio.to_thread(self._atomic_write, path, serialized)

    @staticmethod
    def _atomic_write(path: Path, serialized: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
        try:
            tmp_path.write_text(serialized, encoding="utf-8")
            os.replace(tmp_path, path)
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
            os.replace(tmp_path, path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    @staticmethod
    def _guess_content_type(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix == ".mp3":
            return "audio/mpeg"
        if suffix == ".json":
            return "application/json; charset=utf-8"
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
        async with self._lock:
            await asyncio.to_thread(self._atomic_write_bytes, target, data)
        return key

    async def read_binary(self, path: str) -> bytes | None:
        target = self._resolve_path(normalize_storage_key(path))
        if not target.is_file():
            return None
        return await asyncio.to_thread(target.read_bytes)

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
        if not target.is_file():
            return False
        async with self._lock:
            await asyncio.to_thread(target.unlink, True)
        return True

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


def create_storage_repository(settings: Settings) -> StorageRepository:
    """Instantiate the configured storage backend (local JSON or Azure Blob Storage)."""
    if settings.storage_mode == "azure_blob":
        return AzureBlobStorageRepository(settings)
    return LocalFileStorageRepository(settings.local_data_dir)
