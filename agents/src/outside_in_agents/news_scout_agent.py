"""Explicit MAF News Scout Agent owning Storage and Web IQ tools."""

from __future__ import annotations

from agent_framework import Executor, WorkflowContext, handler

from outside_in_agents.eval import DraftArtifactRef, EvalOutcomeRef, WorkflowStart
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.storage_tools import StorageToolSet
from outside_in_agents.helpers.web_iq_tools import WebIQToolSet

AGENT_INSTRUCTIONS = (
    "You are the News Scout Agent for Outside-in Insights. "
    "Use your storage tools (`read_goals`, `read_agent_addendums`, `read_storage_artifact`, "
    "`list_trusted_sites`, `write_storage_artifact`) and Web IQ tool (`search_web_iq`) to review "
    "newly polled updates from trusted sites. Produce clean, factual summaries in the owner's language "
    "preserving exact item IDs, site IDs, and URLs, and save the JSON capture manifest to the requested "
    "draft storage path."
)

NEWS_SCOUT_INSTRUCTIONS = AGENT_INSTRUCTIONS


def build_news_scout_prompt(
    input_path: str,
    draft_path: str,
    attempt: int,
    prior_review: EvalOutcomeRef | None,
) -> str:
    """Build the tool-driven News Scout prompt referencing durable storage paths only."""
    revision_block = (
        f"This is revision attempt {attempt}. First read your previous draft at `{prior_review.draft_path}` "
        f"and the Decision-1.1 critique at `{prior_review.eval_path}`: {prior_review.critique}\n"
        if prior_review is not None
        else "This is initial attempt 1.\n"
    )
    return (
        f"{revision_block}"
        f"1. Call `read_goals`, `read_agent_addendums(agent_name='news_scout')`, and "
        f"`read_storage_artifact(path='{input_path}')` to load the polled site results.\n"
        "2. Refine the run `summary` and each item's concise `summary` in the owner's language while "
        "preserving exact `id`, `site_id`, `site_name`, `url`, and `title` values.\n"
        f"3. Save the resulting JSON object (`summary`, `captured_items`, `errors`, `newly_paused_site_ids`) "
        f"via `write_storage_artifact(path='{draft_path}', payload_json=...)` and return the same JSON object."
    )


class NewsScoutAgent(Executor):
    """Explicit MAF News Scout Agent owning Storage + Web IQ tools and disk-backed handoffs."""

    def __init__(
        self,
        *,
        llm: FoundryLLMClient,
        storage_tools: StorageToolSet,
        web_tools: WebIQToolSet,
    ) -> None:
        super().__init__(id="news_scout_agent")
        self._llm = llm
        self.storage_tools = storage_tools
        self.web_tools = web_tools
        self.tools = [*storage_tools.as_list(), *web_tools.as_list()]
        self.agent = llm.create_agent(
            name="news_scout",
            description="Summarizes newly polled trusted-site updates using Storage and Web IQ tools.",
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
        draft_path = f"drafts/{workflow_name}/{run_id}/attempt-{attempt}.json"
        prompt = build_news_scout_prompt(input_path, draft_path, attempt, prior_review)
        await self._llm.run_agent_to_artifact(
            self.agent, prompt, storage_tools=self.storage_tools, draft_path=draft_path
        )
        await ctx.send_message(
            DraftArtifactRef(
                run_id=run_id,
                workflow_name=workflow_name,
                agent_name="news_scout",
                attempt=attempt,
                draft_path=draft_path,
                input_path=input_path,
            )
        )
