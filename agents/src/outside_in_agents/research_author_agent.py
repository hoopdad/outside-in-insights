"""Explicit strictly-offline MAF Research Author Agents (Storage + Foundry IQ tools only)."""

from __future__ import annotations

import json
from typing import Any

from agent_framework import Executor, WorkflowContext, handler

from outside_in_agents.eval import DraftArtifactRef, EvalOutcomeRef, WorkflowStart
from outside_in_agents.helpers.foundry_iq_tools import FoundryIQToolSet
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.storage_tools import StorageToolSet

AGENT_INSTRUCTIONS = (
    "You are the Research Author Agent for Outside-in Insights. You operate STRICTLY OFFLINE — you have "
    "ZERO internet access. Use ONLY your storage tools (`read_goals`, `read_agent_addendums`, "
    "`read_storage_artifact`, `read_development`, `read_evidence_records`, `read_crawled_item`, "
    "`write_storage_artifact`) and your offline Foundry IQ tool (`search_foundry_iq_related_articles`). "
    "When drafting a Development from Evidence Records, synthesize all evidence across its sources into "
    "three clear depths (`two_sentences`, `two_paragraphs`, `two_pages`) and provide an explicit `claims` "
    "array mapping EVERY factual sentence across all three depths to at least one valid `evidence_id` from "
    "that development. NEVER invent URLs, evidence IDs, or unsupported claims. Save the JSON draft to "
    "the requested draft storage path."
)
RESEARCH_AUTHOR_INSTRUCTIONS = AGENT_INSTRUCTIONS

CLUSTER_AGENT_INSTRUCTIONS = (
    "You are the Research Author Clustering Agent for Outside-in Insights. You operate STRICTLY OFFLINE "
    "using ONLY your storage tools (`read_goals`, `read_agent_addendums`, `read_storage_artifact`, "
    "`list_developments`, `read_evidence_records`, `write_storage_artifact`) and offline Foundry IQ tool "
    "(`search_foundry_iq_related_articles`). Group every newly swept EvidenceRecord into either an existing "
    "recent (~48h) Development (merging across goal facets whenever they describe the same underlying "
    "industry event or trend) or a new Development. Query Foundry IQ to link any development that updates "
    "an earlier published story via `story_parent_id`, `story_parent_title`, and `story_parent_article_id`. "
    "NOTE: Linking a prior story parent NEVER reduces a development's novelty score. Assign EVERY evidence "
    "ID from the sweep to a cluster so zero evidence is dropped."
)

_DISALLOWED_ONLINE_TOOL_PREFIXES: tuple[str, ...] = (
    "search_web",
    "sweep_facet",
    "run_open_companion",
    "fetch_",
    "crawl_",
    "inspect_candidate",
    "http_",
)


def _assert_strictly_offline_tools(tools: list[Any], owner_name: str) -> None:
    """Enforce at construction time that offline Research Author agents never bind online tools."""
    for tool in tools:
        tool_name = str(getattr(tool, "name", "")).lower()
        if (
            tool_name.startswith(_DISALLOWED_ONLINE_TOOL_PREFIXES)
            or "web_iq" in tool_name
            or "web_search" in tool_name
        ):
            raise ValueError(f"{owner_name} is strictly offline and forbids online tool {tool_name!r}.")


def build_clustering_prompt(input_path: str, draft_path: str) -> str:
    """Build the strictly offline clustering prompt referencing durable storage paths only."""
    return (
        f"1. Call `read_goals`, `read_agent_addendums(agent_name='research_author')`, and "
        f"`read_storage_artifact(path='{input_path}')` to inspect the sweep's new `evidence_records` "
        "and `existing_developments` from the last merge window.\n"
        "2. Call `search_foundry_iq_related_articles(query=...)` to identify earlier published research "
        "that any clustered development updates (setting `story_parent_article_id`, `story_parent_title`, "
        "and `story_parent_id` when applicable; linking a story parent does NOT lower novelty).\n"
        "3. Merge new evidence into matching `existing_developments` across goal facets when covering "
        "the same underlying development, or create new clusters. EVERY `id` in `evidence_records` MUST "
        "appear in at least one cluster's `evidence_ids`.\n"
        "4. Author JSON with keys: `clusters` (list of `{existing_development_id, title, summary_hint, "
        "evidence_ids, story_parent_id, story_parent_title, story_parent_article_id}`) and "
        "`used_internet: false`.\n"
        f"5. Save the JSON object via `write_storage_artifact(path='{draft_path}', payload_json=...)` "
        "and return the same JSON object."
    )


def build_development_draft_prompt(
    input_path: str,
    draft_path: str,
    attempt: int,
    prior_review: EvalOutcomeRef | None,
) -> str:
    """Build the strictly offline Development drafting prompt with claim-level citation rules."""
    revision_block = (
        f"This is revision attempt {attempt}. First read your prior draft at `{prior_review.draft_path}` "
        f"and the critique at `{prior_review.eval_path}`: {prior_review.critique}\n"
        "Fix every citation, missing evidence_id, unmapped sentence, or formatting issue reported above.\n"
        if prior_review is not None
        else "This is initial attempt 1.\n"
    )
    return (
        f"{revision_block}"
        f"1. Call `read_goals`, `read_agent_addendums(agent_name='research_author')`, and "
        f"`read_storage_artifact(path='{input_path}')` to inspect the target Development.\n"
        "2. Call `read_evidence_records(evidence_ids_json=...)` for the development's `evidence_ids` "
        "AND call `search_foundry_iq_related_articles(query=...)` to find related prior research.\n"
        "3. Synthesize all evidence across sources into JSON with keys:\n"
        "   - `title`: clear, specific headline\n"
        "   - `two_sentences`: exactly 2 crisp factual sentences grounded in the evidence\n"
        "   - `two_paragraphs`: exactly 2 paragraphs separated by a blank line synthesizing all sources\n"
        "   - `two_pages`: detailed multi-section markdown with `##` headings synthesizing all sources "
        "and connections to prior Foundry IQ research\n"
        "   - `claims`: list of `{sentence, evidence_ids, section}` objects where `section` is one of "
        "`two_sentences`, `two_paragraphs`, or `two_pages`. EVERY factual sentence across all three "
        "sections MUST have an entry with >= 1 valid `evidence_id` from this development's evidence set!\n"
        "   - `topics`: list of 2-4 concise topic tags\n"
        "   - `related_articles`: list of `{id, title, connection}` from Foundry IQ\n"
        "   - `used_internet`: false\n"
        f"4. Save the JSON draft via `write_storage_artifact(path='{draft_path}', payload_json=...)` "
        "and return the same JSON object."
    )


def build_research_prompt(
    input_path: str,
    draft_path: str,
    attempt: int,
    prior_review: EvalOutcomeRef | None,
) -> str:
    """Build the strictly offline Research Author prompt for legacy CrawlItem batches."""
    revision_block = (
        f"This is revision attempt {attempt}. Read your prior draft at `{prior_review.draft_path}` "
        f"and the Decision-1.1 critique at `{prior_review.eval_path}`: {prior_review.critique}\n"
        if prior_review is not None
        else "This is initial attempt 1.\n"
    )
    return (
        f"{revision_block}"
        f"1. Call `read_goals`, `read_agent_addendums(agent_name='research_author')`, and "
        f"`read_storage_artifact(path='{input_path}')` to inspect the batch crawl references.\n"
        "2. If `no_new_items` is true, write JSON `{no_new_items: true, summary: ..., used_internet: false}`.\n"
        "3. Otherwise, call `read_crawled_item(site_id=..., item_id=...)` for each crawl reference in the "
        "batch AND call `search_foundry_iq_related_articles(query=...)` to find related prior research.\n"
        "4. Author JSON with keys: `title`, `two_sentences`, `two_paragraphs`, `two_pages` (with `##` headings "
        "and inline `[Source Name]` citations matching the crawl items), `topics`, `related_articles` "
        "(list of `{id, title, connection}`), and `used_internet: false`.\n"
        f"5. Save the JSON draft via `write_storage_artifact(path='{draft_path}', payload_json=...)` "
        "and return the same JSON object."
    )


def enforce_offline_draft(draft: dict[str, Any], foundry_iq_hits: list[dict[str, Any]]) -> dict[str, Any]:
    """Guarantee offline-only flag and attach Foundry IQ connections when found."""
    out = dict(draft)
    out["used_internet"] = False
    if not out.get("no_new_items") and not out.get("related_articles") and foundry_iq_hits:
        out["related_articles"] = [
            {
                "id": str(h.get("id", "")),
                "title": str(h.get("title", "")),
                "connection": "Related prior brief surfaced by offline Foundry IQ retrieval.",
            }
            for h in foundry_iq_hits[:3]
            if h.get("id") and h.get("title")
        ]
    return out


class ResearchAuthorClusterAgent:
    """Strictly offline MAF agent clustering EvidenceRecords into Developments + prior-story links."""

    def __init__(
        self,
        *,
        llm: FoundryLLMClient,
        storage_tools: StorageToolSet,
        foundry_iq_tools: FoundryIQToolSet,
    ) -> None:
        self._llm = llm
        self.storage_tools = storage_tools
        self.foundry_iq_tools = foundry_iq_tools
        self.tools = [*storage_tools.as_list(), *foundry_iq_tools.as_list()]
        _assert_strictly_offline_tools(self.tools, "ResearchAuthorClusterAgent")
        self.agent = llm.create_agent(
            name="research_author_cluster",
            description="Clusters swept EvidenceRecords into Developments offline via Storage + Foundry IQ.",
            instructions=CLUSTER_AGENT_INSTRUCTIONS,
            tools=self.tools,
        )

    async def cluster_sweep(
        self,
        *,
        run_id: str,
        sweep_id: str,
        input_path: str,
        query_hint: str,
    ) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
        """Run offline clustering for one sweep and return `(cluster_json, draft_path, fiq_hits)`."""
        draft_path = f"drafts/research_author/{run_id}/cluster-{sweep_id}.json"
        prompt = build_clustering_prompt(input_path, draft_path)
        before_calls = self.foundry_iq_tools.search_foundry_iq_related_articles.invocation_count
        draft = await self._llm.run_agent_to_artifact(
            self.agent,
            prompt,
            storage_tools=self.storage_tools,
            draft_path=draft_path,
        )
        fiq_hits: list[dict[str, Any]] = []
        if (
            query_hint.strip()
            and self.foundry_iq_tools.search_foundry_iq_related_articles.invocation_count == before_calls
        ):
            raw_hits = await self.foundry_iq_tools.search_foundry_iq_related_articles(
                query=query_hint,
                top=4,
            )
            fiq_hits = json.loads(raw_hits) if isinstance(raw_hits, str) else list(raw_hits or [])
        normalized = dict(draft)
        normalized["used_internet"] = False
        await self.storage_tools.write_storage_artifact(
            path=draft_path,
            payload_json=json.dumps(normalized, ensure_ascii=False),
        )
        return normalized, draft_path, fiq_hits


class ResearchAuthorAgent(Executor):
    """Explicit offline MAF Research Author Agent owning Storage + Foundry IQ tools (zero internet)."""

    def __init__(
        self,
        *,
        llm: FoundryLLMClient,
        storage_tools: StorageToolSet,
        foundry_iq_tools: FoundryIQToolSet,
    ) -> None:
        super().__init__(id="research_author_agent")
        self._llm = llm
        self.storage_tools = storage_tools
        self.foundry_iq_tools = foundry_iq_tools
        self.tools = [*storage_tools.as_list(), *foundry_iq_tools.as_list()]
        _assert_strictly_offline_tools(self.tools, "ResearchAuthorAgent")
        self.agent = llm.create_agent(
            name="research_author",
            description="Authors 2-sentence/2-paragraph/2-page briefs offline via Storage + Foundry IQ.",
            instructions=AGENT_INSTRUCTIONS,
            tools=self.tools,
        )

    @handler
    async def draft(self, start: WorkflowStart, ctx: WorkflowContext[DraftArtifactRef]) -> None:
        await self._run_turn(start.run_id, start.workflow_name, start.input_path, 1, None, ctx)

    @handler
    async def revise(self, review: EvalOutcomeRef, ctx: WorkflowContext[DraftArtifactRef]) -> None:
        await self._run_turn(
            review.run_id, review.workflow_name, review.input_path, review.attempt + 1, review, ctx
        )

    async def _run_turn(
        self,
        run_id: str,
        workflow_name: str,
        input_path: str,
        attempt: int,
        prior_review: EvalOutcomeRef | None,
        ctx: WorkflowContext[DraftArtifactRef],
    ) -> None:
        raw_ctx = await self.storage_tools.read_storage_artifact(path=input_path)
        context = json.loads(raw_ctx) if isinstance(raw_ctx, str) else (raw_ctx or {})

        if context.get("mode") == "development":
            dev_tag = f"dev-{context.get('development_id', 'item')}-"
            draft_path = f"drafts/{workflow_name}/{run_id}/{dev_tag}attempt-{attempt}.json"
            prompt = build_development_draft_prompt(input_path, draft_path, attempt, prior_review)
        else:
            batch_tag = f"batch-{context['batch_index']}-" if context.get("batch_index") else ""
            draft_path = f"drafts/{workflow_name}/{run_id}/{batch_tag}attempt-{attempt}.json"
            prompt = build_research_prompt(input_path, draft_path, attempt, prior_review)

        before_calls = self.foundry_iq_tools.search_foundry_iq_related_articles.invocation_count
        fallback_hits: list[dict[str, Any]] = []
        draft = await self._llm.run_agent_to_artifact(
            self.agent, prompt, storage_tools=self.storage_tools, draft_path=draft_path
        )
        if (
            not context.get("no_new_items")
            and self.foundry_iq_tools.search_foundry_iq_related_articles.invocation_count == before_calls
        ):
            raw_hits = await self.foundry_iq_tools.search_foundry_iq_related_articles(
                query=str(context.get("query_hint") or ""), top=4
            )
            fallback_hits = json.loads(raw_hits) if isinstance(raw_hits, str) else list(raw_hits or [])
        normalized = enforce_offline_draft(draft, fallback_hits)
        await self.storage_tools.write_storage_artifact(
            path=draft_path, payload_json=json.dumps(normalized, ensure_ascii=False)
        )
        await ctx.send_message(
            DraftArtifactRef(
                run_id=run_id,
                workflow_name=workflow_name,
                agent_name="research_author",
                attempt=attempt,
                draft_path=draft_path,
                input_path=input_path,
            )
        )
