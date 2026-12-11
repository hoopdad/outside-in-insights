"""Microsoft Agent Framework (`@tool`) storage tool factories.

Every agent — including `EvalAgent` — reads inputs and writes artifacts through
explicit MAF `FunctionTool` instances bound to durable Storage (local JSON on
disk or Azure Blob Storage). Workflow edges carry only lightweight paths, never
full article payloads.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agent_framework import FunctionTool, tool

from outside_in_agents.helpers.storage import StorageRepository


def _to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


@dataclass(frozen=True, slots=True)
class StorageToolSet:
    """Scoped set of MAF `FunctionTool` objects bound to a `StorageRepository`."""

    read_goals: FunctionTool
    read_agent_addendums: FunctionTool
    read_storage_artifact: FunctionTool
    write_storage_artifact: FunctionTool
    extras: tuple[FunctionTool, ...] = ()

    def as_list(self) -> list[FunctionTool]:
        return [
            self.read_goals,
            self.read_agent_addendums,
            self.read_storage_artifact,
            self.write_storage_artifact,
            *self.extras,
        ]


def _make_base_tools(
    storage: StorageRepository,
) -> tuple[FunctionTool, FunctionTool, FunctionTool, FunctionTool]:
    @tool(
        name="read_goals",
        description="Read the owner's industry focus, language, and core goals from durable storage.",
    )
    async def read_goals() -> str:
        goals = await storage.get_goals()
        return _to_json(goals.model_dump(mode="json"))

    @tool(
        name="read_agent_addendums",
        description="Read active feedback-driven instruction addendums for an agent from durable storage.",
    )
    async def read_agent_addendums(agent_name: str) -> str:
        rules = await storage.get_addendums(agent_name)
        return _to_json([r.model_dump(mode="json") for r in rules if r.active])

    @tool(
        name="read_storage_artifact",
        description="Read a JSON artifact from durable disk/Azure Blob storage by logical path.",
    )
    async def read_storage_artifact(path: str) -> str:
        data = await storage.read_artifact(path)
        return _to_json(data)

    @tool(
        name="write_storage_artifact",
        description="Write a JSON object artifact to durable disk/Azure Blob storage at the given logical path.",
    )
    async def write_storage_artifact(path: str, payload_json: str) -> str:
        parsed = json.loads(payload_json) if isinstance(payload_json, str) else payload_json
        saved_key = await storage.write_artifact(path, parsed)
        return _to_json({"saved_path": saved_key})

    return read_goals, read_agent_addendums, read_storage_artifact, write_storage_artifact


def build_eval_storage_tools(storage: StorageRepository) -> StorageToolSet:
    """Build storage tools for `EvalAgent` (reads drafts/goals/addendums, writes evaluation receipts)."""
    read_goals, read_addendums, read_artifact, write_artifact = _make_base_tools(storage)
    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
    )


def build_news_scout_storage_tools(storage: StorageRepository) -> StorageToolSet:
    """Build storage tools for `NewsScoutAgent`."""
    read_goals, read_addendums, read_artifact, write_artifact = _make_base_tools(storage)

    @tool(
        name="list_trusted_sites",
        description="List trusted websites and their visit/error state from durable storage.",
    )
    async def list_trusted_sites() -> str:
        sites = await storage.list_sites(status="trusted")
        return _to_json([s.model_dump(mode="json") for s in sites])

    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
        extras=(list_trusted_sites,),
    )


def build_trusted_site_scout_storage_tools(storage: StorageRepository) -> StorageToolSet:
    """Build storage tools for `TrustedSiteScoutAgent`."""
    read_goals, read_addendums, read_artifact, write_artifact = _make_base_tools(storage)

    @tool(
        name="list_known_sites",
        description="List all trusted, suggested, and excluded sites currently registered in storage.",
    )
    async def list_known_sites() -> str:
        sites = await storage.list_sites()
        return _to_json([{"id": s.id, "domain": s.domain, "status": s.status} for s in sites])

    @tool(
        name="list_crawled_items",
        description="List crawled news items from storage (including outbound links for discovery).",
    )
    async def list_crawled_items(limit: int = 25) -> str:
        items = await storage.list_crawl_items()
        return _to_json(
            [
                {
                    "id": item.id,
                    "site_id": item.site_id,
                    "site_name": item.site_name,
                    "title": item.title,
                    "outbound_links": item.outbound_links,
                }
                for item in items[: max(1, min(limit, 50))]
            ]
        )

    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
        extras=(list_known_sites, list_crawled_items),
    )


def build_research_author_storage_tools(storage: StorageRepository) -> StorageToolSet:
    """Build strictly offline storage tools for `ResearchAuthorAgent`."""
    read_goals, read_addendums, read_artifact, write_artifact = _make_base_tools(storage)

    @tool(
        name="list_unprocessed_crawled_items",
        description="List unprocessed crawled news item references stored on disk/blob.",
    )
    async def list_unprocessed_crawled_items() -> str:
        items = await storage.list_crawl_items(unprocessed_only=True)
        return _to_json(
            [
                {
                    "site_id": c.site_id,
                    "item_id": c.id,
                    "site_name": c.site_name,
                    "title": c.title,
                    "published_at": c.published_at,
                }
                for c in items
            ]
        )

    @tool(
        name="read_crawled_item",
        description="Read a full crawled news item from durable storage by site_id and item_id.",
    )
    async def read_crawled_item(site_id: str, item_id: str) -> str:
        item = await storage.get_crawl_item(site_id, item_id)
        return _to_json(item.model_dump(mode="json") if item is not None else None)

    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
        extras=(list_unprocessed_crawled_items, read_crawled_item),
    )


def build_feedback_storage_tools(storage: StorageRepository) -> StorageToolSet:
    """Build storage tools for `FeedbackProviderAgent`."""
    read_goals, read_addendums, read_artifact, write_artifact = _make_base_tools(storage)

    @tool(
        name="read_all_agent_addendums",
        description="Read active feedback addendums across all agents to check conflicts and redundancy.",
    )
    async def read_all_agent_addendums() -> str:
        all_rules = await storage.get_all_addendums()
        return _to_json(
            {
                agent: [r.model_dump(mode="json") for r in rules if r.active]
                for agent, rules in all_rules.items()
            }
        )

    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
        extras=(read_all_agent_addendums,),
    )


def build_podcast_producer_storage_tools(storage: StorageRepository) -> StorageToolSet:
    """Build strictly offline storage tools for `PodcastProducerAgent`."""
    read_goals, read_addendums, read_artifact, write_artifact = _make_base_tools(storage)

    @tool(
        name="read_top_story_stock",
        description="Read the durable Top-Story Stock & Flow queue (bounded at 7 recent Top Stories).",
    )
    async def read_top_story_stock() -> str:
        stock = await storage.get_top_story_stock()
        return _to_json(stock.model_dump(mode="json"))

    @tool(
        name="read_research_article",
        description="Read a full grounded ResearchArticle from durable storage by article_id.",
    )
    async def read_research_article(article_id: str) -> str:
        article = await storage.get_article(article_id)
        return _to_json(article.model_dump(mode="json") if article is not None else None)

    @tool(
        name="read_last_listener_profile",
        description="Read the last authenticated listener's first name (or 'friend' when no user has logged in).",
    )
    async def read_last_listener_profile() -> str:
        profile = await storage.get_last_user()
        if profile is None or not profile.first_name.strip():
            return _to_json({"display_name": "friend", "first_name": "friend"})
        return _to_json(profile.model_dump(mode="json"))

    @tool(
        name="read_voice_rotation_state",
        description="Read the durable US -> UK -> AUS voice host rotation index and recent greetings.",
    )
    async def read_voice_rotation_state() -> str:
        state = await storage.get_voice_rotation()
        return _to_json(state.model_dump(mode="json"))

    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
        extras=(
            read_top_story_stock,
            read_research_article,
            read_last_listener_profile,
            read_voice_rotation_state,
        ),
    )


def build_eval_trend_storage_tools(storage: StorageRepository) -> StorageToolSet:
    """Build read-focused storage tools for eval-trend inspection and live instruction refinement."""
    read_goals, read_addendums, read_artifact, write_artifact = _make_base_tools(storage)

    @tool(
        name="read_eval_trend_state",
        description="Read the sliding-window evaluation trend state for an agent from durable storage.",
    )
    async def read_eval_trend_state(agent_name: str) -> str:
        state = await storage.get_eval_trend_state(agent_name)
        return _to_json(state.model_dump(mode="json"))

    @tool(
        name="read_notifications",
        description="Read durable user notifications (such as instruction updates and system health alerts).",
    )
    async def read_notifications(include_acknowledged: bool = False) -> str:
        items = await storage.list_notifications(include_acknowledged=include_acknowledged)
        return _to_json([n.model_dump(mode="json") for n in items])

    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
        extras=(read_eval_trend_state, read_notifications),
    )
