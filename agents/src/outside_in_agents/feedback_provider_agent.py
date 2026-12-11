"""Explicit MAF Feedback Provider Agent owning Storage tools and guardrail enforcement."""

from __future__ import annotations

from agent_framework import Executor, WorkflowContext, handler

from outside_in_agents.eval import DraftArtifactRef, EvalOutcomeRef, WorkflowStart
from outside_in_agents.helpers.feedback_support import (
    FeedbackGuardrail,
    enforce_feedback_guardrails,
)
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.storage_tools import StorageToolSet

AGENT_INSTRUCTIONS = (
    "You are the Feedback Provider Agent for Outside-in Insights. "
    "Use your storage tools (`read_goals`, `read_all_agent_addendums`, `read_storage_artifact`, "
    "`write_storage_artifact`) to process single-turn owner feedback. Route accepted feedback to the right "
    "agent(s), enforce conflict/redundancy/core-goal rejections, write a clear 1-paragraph outcome impact "
    "assessment, and save the JSON artifact to the requested draft storage path."
)


def build_feedback_prompt(
    input_path: str,
    draft_path: str,
    attempt: int,
    prior_review: EvalOutcomeRef | None,
) -> str:
    """Build the tool-driven Feedback Provider prompt referencing durable storage paths only."""
    revision_block = (
        f"This is revision attempt {attempt}. Read your prior draft at `{prior_review.draft_path}` "
        f"and the Decision-1.1 critique at `{prior_review.eval_path}`: {prior_review.critique}\n"
        if prior_review is not None
        else "This is initial attempt 1.\n"
    )
    return (
        f"{revision_block}"
        f"1. Call `read_goals`, `read_all_agent_addendums`, and `read_storage_artifact(path='{input_path}')` "
        "to inspect the submitted feedback and deterministic guardrail audit.\n"
        "2. Draft JSON with keys: `included` (bool), `status`, `routed_agents`, "
        "`assessment_paragraph` (exactly ONE paragraph explaining outcome impact or rejection reason), "
        "`addendum_summary` (short string or null), `rule_text` (actionable rule or null), `error_message`.\n"
        f"3. Save the JSON object via `write_storage_artifact(path='{draft_path}', payload_json=...)` "
        "and return the same JSON object."
    )


class FeedbackProviderAgent(Executor):
    """Explicit MAF Feedback Provider Agent owning Storage tools and disk-backed handoffs."""

    def __init__(
        self,
        *,
        llm: FoundryLLMClient,
        storage_tools: StorageToolSet,
        guardrail: FeedbackGuardrail,
    ) -> None:
        super().__init__(id="feedback_provider_agent")
        self._llm = llm
        self.storage_tools = storage_tools
        self.guardrail = guardrail
        self.tools = storage_tools.as_list()
        self.agent = llm.create_agent(
            name="feedback_provider",
            description="Routes single-turn owner feedback and prevents conflicting or off-goal rules.",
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
        prompt = build_feedback_prompt(input_path, draft_path, attempt, prior_review)
        await self._llm.run_agent_to_artifact(
            self.agent,
            prompt,
            storage_tools=self.storage_tools,
            draft_path=draft_path,
            postprocess=lambda d: enforce_feedback_guardrails(d, self.guardrail),
        )
        await ctx.send_message(
            DraftArtifactRef(
                run_id=run_id,
                workflow_name=workflow_name,
                agent_name="feedback_provider",
                attempt=attempt,
                draft_path=draft_path,
                input_path=input_path,
            )
        )
