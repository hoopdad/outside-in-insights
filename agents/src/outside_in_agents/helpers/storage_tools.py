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

    @tool(
        name="list_facet_cooldowns",
        description="Read per-facet 24h sweep cooldown records from durable storage.",
    )
    async def list_facet_cooldowns() -> str:
        cooldowns = await storage.get_facet_cooldowns()
        return _to_json({k: v.model_dump(mode="json") for k, v in cooldowns.items()})

    @tool(
        name="list_recent_evidence",
        description="List recent evidence ledger records (optionally filtered by facet) to inspect coverage.",
    )
    async def list_recent_evidence(facet: str = "", limit: int = 25) -> str:
        records = await storage.list_evidence(
            facet=facet.strip() or None,
            limit=max(1, min(limit, 100)),
        )
        return _to_json([r.model_dump(mode="json") for r in records])

    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
        extras=(list_trusted_sites, list_facet_cooldowns, list_recent_evidence),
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

    @tool(
        name="list_companion_candidates",
        description="List non-trusted candidate domains queued from News Scout open companion searches.",
    )
    async def list_companion_candidates(unconsumed_only: bool = True, limit: int = 25) -> str:
        candidates = await storage.list_companion_candidates(unconsumed_only=unconsumed_only)
        return _to_json([c.model_dump(mode="json") for c in candidates[: max(1, min(limit, 50))]])

    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
        extras=(list_known_sites, list_crawled_items, list_companion_candidates),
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

    @tool(
        name="list_unclustered_sweeps",
        description="List completed News Scout facet sweeps awaiting offline development clustering.",
    )
    async def list_unclustered_sweeps(limit: int = 20) -> str:
        sweeps = await storage.list_sweep_runs(unclustered_only=True, limit=max(1, min(limit, 50)))
        return _to_json([s.model_dump(mode="json") for s in sweeps])

    @tool(
        name="list_developments",
        description="List clustered developments from durable storage (optionally filtered by status).",
    )
    async def list_developments(status: str = "", limit: int = 25) -> str:
        cleaned = status.strip()
        dev_status = cleaned if cleaned in {"pending_draft", "drafted", "failed", "quarantined"} else None
        devs = await storage.list_developments(
            status=dev_status,  # type: ignore[arg-type]
            limit=max(1, min(limit, 100)),
        )
        return _to_json([d.model_dump(mode="json") for d in devs])

    @tool(
        name="read_development",
        description="Read one clustered Development from durable storage by development_id.",
    )
    async def read_development(development_id: str) -> str:
        dev = await storage.get_development(development_id)
        return _to_json(dev.model_dump(mode="json") if dev is not None else None)

    @tool(
        name="read_evidence_records",
        description="Read claim-level EvidenceRecord objects from durable storage by a JSON list or comma-separated list of IDs.",
    )
    async def read_evidence_records(evidence_ids_json: str) -> str:
        raw = evidence_ids_json.strip()
        if raw.startswith("["):
            parsed = json.loads(raw)
            id_list = [str(item).strip() for item in parsed if str(item).strip()]
        else:
            id_list = [part.strip() for part in raw.split(",") if part.strip()]
        records = await storage.get_evidence_by_ids(id_list)
        return _to_json([rec.model_dump(mode="json") for rec in records.values()])

    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
        extras=(
            list_unprocessed_crawled_items,
            read_crawled_item,
            list_unclustered_sweeps,
            list_developments,
            read_development,
            read_evidence_records,
        ),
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

    @tool(
        name="list_recent_developments",
        description="List drafted developments from durable storage for weekly podcast re-ranking and Trends to Watch.",
    )
    async def list_recent_developments(limit: int = 25) -> str:
        devs = await storage.list_developments(status="drafted", limit=max(1, min(limit, 100)))
        return _to_json([d.model_dump(mode="json") for d in devs])

    @tool(
        name="read_evidence_records",
        description="Read claim-level EvidenceRecord objects from durable storage by JSON list or comma-separated IDs.",
    )
    async def read_evidence_records(evidence_ids_json: str) -> str:
        raw = evidence_ids_json.strip()
        if raw.startswith("["):
            parsed = json.loads(raw)
            id_list = [str(item).strip() for item in parsed if str(item).strip()]
        else:
            id_list = [part.strip() for part in raw.split(",") if part.strip()]
        records = await storage.get_evidence_by_ids(id_list)
        return _to_json([rec.model_dump(mode="json") for rec in records.values()])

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
            list_recent_developments,
            read_evidence_records,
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


def build_action_agent_storage_tools(storage: StorageRepository) -> StorageToolSet:
    """Build strictly offline storage tools for `ActionAgent` (zero internet/HTTP/crawler bindings)."""
    read_goals, read_addendums, read_artifact, write_artifact = _make_base_tools(storage)

    @tool(
        name="read_persona_workspace",
        description=(
            "Read a persona's simulated Microsoft 365 workspace (Outlook Mail, Teams channels, "
            "Outlook Calendar events, contacts, and SharePoint libraries/items) from durable storage."
        ),
    )
    async def read_persona_workspace(persona_id: str) -> str:
        workspace = await storage.get_persona_workspace(persona_id)
        return _to_json(workspace.model_dump(mode="json"))

    @tool(
        name="list_recent_actions_for_persona",
        description=(
            "List recent drafted, approved, or dismissed ActionItems for a persona from durable "
            "storage to avoid duplicate or redundant next steps."
        ),
    )
    async def list_recent_actions_for_persona(persona_id: str, limit: int = 15) -> str:
        items = await storage.list_action_items(
            persona_id=persona_id.strip() or None,
            limit=max(1, min(limit, 50)),
        )
        return _to_json(
            [
                {
                    "id": item.id,
                    "source_type": item.source_type,
                    "source_id": item.source_id,
                    "source_title": item.source_title,
                    "action_type": item.action_type,
                    "title": item.title,
                    "rationale": item.rationale,
                    "status": item.status,
                    "created_at": item.created_at,
                }
                for item in items
            ]
        )

    return StorageToolSet(
        read_goals=read_goals,
        read_agent_addendums=read_addendums,
        read_storage_artifact=read_artifact,
        write_storage_artifact=write_artifact,
        extras=(read_persona_workspace, list_recent_actions_for_persona),
    )
