"""Explicit strictly-offline MAF Research Author Agent (Storage + Foundry IQ tools only)."""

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
    "ZERO internet or Web IQ access. Use ONLY your storage tools (`read_goals`, `read_agent_addendums`, "
    "`read_storage_artifact`, `read_crawled_item`, `write_storage_artifact`) and your offline Foundry IQ tool "
    "(`search_foundry_iq_related_articles`). Cite source names inline using `[Source Name]` matching the "
    "stored crawl items, NEVER invent URLs or facts, and write your JSON draft to the requested draft path."
)
RESEARCH_AUTHOR_INSTRUCTIONS = AGENT_INSTRUCTIONS

_DISALLOWED_ONLINE_TOOL_PREFIXES: tuple[str, ...] = (
    "search_web",
    "fetch_",
    "crawl_",
    "inspect_candidate",
    "http_",
)


def build_research_prompt(
    input_path: str,
    draft_path: str,
    attempt: int,
    prior_review: EvalOutcomeRef | None,
) -> str:
    """Build the strictly offline Research Author prompt referencing durable storage paths only."""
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
        for tool in self.tools:
            tool_name = str(getattr(tool, "name", "")).lower()
            if tool_name.startswith(_DISALLOWED_ONLINE_TOOL_PREFIXES) or "web_iq" in tool_name:
                raise ValueError(
                    f"ResearchAuthorAgent is strictly offline and forbids online tool {tool_name!r}."
                )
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
