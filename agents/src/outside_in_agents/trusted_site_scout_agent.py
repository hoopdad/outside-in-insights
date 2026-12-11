"""Explicit MAF Trusted Site Scout Agent owning Storage and Web IQ (`web_search`) vetting tools."""

from __future__ import annotations

import json

from agent_framework import Executor, WorkflowContext, handler

from outside_in_agents.eval import DraftArtifactRef, EvalOutcomeRef, WorkflowStart
from outside_in_agents.helpers.crawl_support import enforce_site_guardrails
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.storage_tools import StorageToolSet
from outside_in_agents.helpers.web_iq_tools import WebIQToolSet

AGENT_INSTRUCTIONS = (
    "You are the Trusted Source Scout Agent for Outside-in Insights. "
    "Use your storage tools (`read_goals`, `read_agent_addendums`, `read_storage_artifact`, "
    "`list_known_sites`, `list_crawled_items`, `list_companion_candidates`, `write_storage_artifact`) "
    "and Web IQ tools (`search_web_iq`, `inspect_candidate_site`, `verify_site_auto_approval`) to "
    "evaluate candidate public websites discovered from News Scout open companion searches and "
    "trusted-site outbound links. Recommend only goal-relevant, original, low-AI-slop sources; "
    "candidates passing `.gov`, Fortune 500 SSL-vs-.gov corporate filing, or bounded trusted-parent "
    "`trust_linked_sites` verification are automatically promoted to `trusted` (included in News "
    "Scout's Web IQ `allowed_domains`), while other legitimate sources are surfaced as `suggested` "
    "for owner review. Write the JSON manifest to the requested draft storage path."
)

TRUSTED_SITE_SCOUT_INSTRUCTIONS = AGENT_INSTRUCTIONS


def build_trusted_site_scout_prompt(
    input_path: str,
    draft_path: str,
    attempt: int,
    prior_review: EvalOutcomeRef | None,
) -> str:
    """Build the tool-driven Trusted Site Scout prompt referencing durable storage paths only."""
    revision_block = (
        f"This is revision attempt {attempt}. Read your previous draft at `{prior_review.draft_path}` "
        f"and the Decision-1.1 critique at `{prior_review.eval_path}`: {prior_review.critique}\n"
        if prior_review is not None
        else "This is initial attempt 1.\n"
    )
    return (
        f"{revision_block}"
        f"1. Call `read_goals`, `read_agent_addendums(agent_name='trusted_site_scout')`, and "
        f"`read_storage_artifact(path='{input_path}')` to inspect vetted candidate sites from "
        "open companion searches and trusted outbound links.\n"
        "2. Select only authoritative, non-slop, non-plagiarized candidate domains aligned with owner goals.\n"
        f"3. Save the JSON object (`summary`, `suggestions`, `rejected`) via "
        f"`write_storage_artifact(path='{draft_path}', payload_json=...)` and return the same JSON object."
    )


class TrustedSiteScoutAgent(Executor):
    """Explicit MAF Trusted Site Scout Agent owning Storage + Web IQ (`web_search`) vetting tools."""

    def __init__(
        self,
        *,
        llm: FoundryLLMClient,
        storage_tools: StorageToolSet,
        web_tools: WebIQToolSet,
    ) -> None:
        super().__init__(id="trusted_site_scout_agent")
        self._llm = llm
        self.storage_tools = storage_tools
        self.web_tools = web_tools
        self.tools = [*storage_tools.as_list(), *web_tools.as_list()]
        self.agent = llm.create_agent(
            name="trusted_site_scout",
            description="Vets candidate public sites from companion search and outbound links.",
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
        draft_path = f"drafts/{workflow_name}/{run_id}/attempt-{attempt}.json"
        prompt = build_trusted_site_scout_prompt(input_path, draft_path, attempt, prior_review)
        await self._llm.run_agent_to_artifact(
            self.agent,
            prompt,
            storage_tools=self.storage_tools,
            draft_path=draft_path,
            postprocess=lambda d: enforce_site_guardrails(
                d,
                inspected_candidates=list(context.get("inspected_candidates") or []),
                rejected_candidates=list(context.get("rejected_candidates") or []),
            ),
        )
        await ctx.send_message(
            DraftArtifactRef(
                run_id=run_id,
                workflow_name=workflow_name,
                agent_name="trusted_site_scout",
                attempt=attempt,
                draft_path=draft_path,
                input_path=input_path,
            )
        )
