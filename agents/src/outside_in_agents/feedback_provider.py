"""Feedback Provider workflow (`FeedbackProviderAgent -> EvalAgent`, up to 4 bounded passes).

Lifecycle:
1. Audit single-turn owner feedback against core goals and active Storage addendums, staging context on disk.
2. Execute the MAF `FeedbackProviderAgent -> EvalAgent` review loop via disk-backed references.
3. On Decision-1.1 approval, persist accepted `AddendumRule`s, `FeedbackRecord`, and `WorkflowRun` to storage.
"""

from __future__ import annotations

import uuid
from contextlib import ExitStack
from typing import Any

from agent_framework import Workflow, WorkflowBuilder

from outside_in_agents.eval import (
    DEFAULT_MAX_ATTEMPTS,
    EvalAgent,
    EvalOutcomeRef,
    WorkflowStart,
)
from outside_in_agents.feedback_provider_agent import (
    AGENT_INSTRUCTIONS as FEEDBACK_AGENT_INSTRUCTIONS,
)
from outside_in_agents.feedback_provider_agent import FeedbackProviderAgent
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.eval_trends import record_eval_run_and_check_trends
from outside_in_agents.helpers.feedback_support import (
    FeedbackGuardrail,
    audit_feedback_guardrails,
    normalize_rule_text,
)
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.models import (
    AddendumRule,
    FeedbackRecord,
    FeedbackRequest,
    FeedbackStatus,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.helpers.observability import set_span_attributes, start_workflow_span
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.storage_tools import build_feedback_storage_tools
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient

EVAL_INSTRUCTIONS = (
    "Evaluate the single-turn Feedback Provider decision artifact stored on disk. Verify that: "
    "(1) `status` is one of `included`, `rejected_conflict`, `rejected_redundant`, "
    "`rejected_goal_deviation`, or `error`, `routed_agents` contains valid agent names, and "
    "`assessment_paragraph` is a single concise paragraph explaining how the feedback changes outcomes or "
    "why it was rejected; "
    "(2) core owner goals are protected (accepted feedback aligns with goals; off-goal/conflicting/redundant "
    "feedback is explicitly rejected); "
    "(3) the assessment is written in the owner's configured language; and "
    "(4) all active `feedback_provider` Storage addendums and conflict/deduplication safeguards are followed."
)


def build_feedback_provider_workflow(
    *,
    llm: FoundryLLMClient,
    decision_client: SystemOneDecisionClient,
    storage: StorageRepository,
    guardrail: FeedbackGuardrail,
    settings: Settings,
    max_attempts: int | None = None,
) -> tuple[Workflow, FeedbackProviderAgent, EvalAgent]:
    """Build the MAF graph: `FeedbackProviderAgent -> EvalAgent` with conditional retry up to 4 cycles."""
    limit = max_attempts if max_attempts is not None else settings.max_eval_attempts
    storage_tools = build_feedback_storage_tools(storage)
    agent = FeedbackProviderAgent(llm=llm, storage_tools=storage_tools, guardrail=guardrail)
    evaluator = EvalAgent(
        eval_instructions=EVAL_INSTRUCTIONS,
        decision_client=decision_client,
        storage=storage,
        max_attempts=limit,
        executor_id="feedback_provider_eval",
    )
    workflow = (
        WorkflowBuilder(
            start_executor=agent,
            max_iterations=max(limit, DEFAULT_MAX_ATTEMPTS) * 4,
            name="feedback_provider_workflow",
            description="Feedback Provider agent gated by Microsoft Decision 1.1 EvalAgent.",
            output_from=[evaluator],
        )
        .add_edge(agent, evaluator)
        .add_edge(
            evaluator,
            agent,
            condition=lambda outcome: not outcome.passed and outcome.attempt < limit,
        )
        .build()
    )
    return workflow, agent, evaluator


async def run_feedback_provider(
    settings: Settings,
    storage: StorageRepository,
    feedback: FeedbackRequest,
    *,
    llm: FoundryLLMClient | None = None,
    decision_client: SystemOneDecisionClient | None = None,
) -> tuple[FeedbackRecord, WorkflowRun]:
    """Process single-turn owner feedback via MAF `FeedbackProviderAgent -> EvalAgent` and save addendums."""
    started_at = utc_now_iso()
    run_id = f"run-feedback-{uuid.uuid4().hex[:10]}"
    feedback_id = f"fb-{uuid.uuid4().hex[:10]}"

    owns_llm = llm is None
    owns_decision = decision_client is None
    llm_client = llm or FoundryLLMClient(settings)
    decision = decision_client or SystemOneDecisionClient(settings)

    span_stack = ExitStack()
    span_exc: tuple[Any, Any, Any] = (None, None, None)
    try:
        workflow_span = span_stack.enter_context(
            start_workflow_span(
                "feedback_provider",
                **{
                    "outside_in.run_id": run_id,
                    "outside_in.feedback_id": feedback_id,
                    "outside_in.target_type": feedback.target_type,
                },
            )
        )
        # STAGE 1: Audit deterministic routing/conflict/redundancy/goal guardrails and stage on disk.
        goals = await storage.get_goals()
        all_addendums = await storage.get_all_addendums()
        guardrail = audit_feedback_guardrails(feedback, goals, all_addendums)
        input_path = await storage.write_artifact(
            f"contexts/feedback_provider/{run_id}/input.json",
            {
                "run_id": run_id,
                "feedback_id": feedback_id,
                "feedback": feedback.model_dump(mode="json"),
                "guardrail": {
                    "allowed": guardrail.allowed,
                    "status": guardrail.status,
                    "routed_agents": guardrail.routed_agents,
                    "normalized_rule_text": guardrail.normalized_rule_text,
                    "error_message": guardrail.error_message,
                },
            },
        )

        # STAGE 2: Build and execute the MAF workflow (`FeedbackProviderAgent -> EvalAgent`, <= 4 passes).
        workflow, _agent, _evaluator = build_feedback_provider_workflow(
            llm=llm_client,
            decision_client=decision,
            storage=storage,
            guardrail=guardrail,
            settings=settings,
        )
        run_result = await workflow.run(
            WorkflowStart(run_id=run_id, workflow_name="feedback_provider", input_path=input_path)
        )
        outputs = run_result.get_outputs()
        if not outputs or not isinstance(outputs[-1], EvalOutcomeRef):
            raise RuntimeError(
                "Feedback Provider MAF workflow terminated without yielding an EvalOutcomeRef."
            )
        outcome: EvalOutcomeRef = outputs[-1]

        # STAGE 3: Read final draft from storage and persist approved AddendumRules + FeedbackRecord.
        out: dict[str, Any] = await storage.read_artifact(outcome.draft_path) or {}
        final_included = bool(out.get("included")) and outcome.passed
        final_status: FeedbackStatus = out.get("status", "error")
        if bool(out.get("included")) and not outcome.passed:
            final_status = "error"
            final_included = False

        final_routed = list(out.get("routed_agents") or guardrail.routed_agents)
        addendums_added = 0
        if final_included:
            rule_text = str(out.get("rule_text") or normalize_rule_text(feedback)).strip()
            for agent_name in final_routed:
                rule = AddendumRule(
                    id=f"addendum-{agent_name[:3]}-{uuid.uuid4().hex[:8]}",
                    agent=agent_name,
                    rule_text=rule_text,
                    source_feedback_id=feedback_id,
                    created_at=utc_now_iso(),
                    active=True,
                )
                await storage.append_addendum(
                    agent_name,
                    rule,
                    max_active=settings.max_active_addendums_per_agent,
                )
                addendums_added += 1

        # Record eval outcome and check recurring eval trends for live instruction refinement.
        eval_attempts = outcome.evaluations or [outcome.evaluation]
        eval_trend_result = await record_eval_run_and_check_trends(
            storage,
            llm_client,
            settings,
            workflow_name="feedback_provider",
            agent_name="feedback_provider",
            run_id=run_id,
            evaluations=eval_attempts,
            base_instructions=FEEDBACK_AGENT_INSTRUCTIONS,
        )

        record = FeedbackRecord(
            id=feedback_id,
            message=feedback.message,
            target_type=feedback.target_type,
            target_id=feedback.target_id,
            target_label=feedback.target_label,
            included=final_included,
            status=final_status,
            routed_agents=final_routed,
            assessment_paragraph=str(out.get("assessment_paragraph") or ""),
            addendum_summary=str(out.get("addendum_summary"))
            if final_included and out.get("addendum_summary")
            else None,
            error_message=None
            if final_included
            else str(
                out.get("error_message")
                or outcome.evaluation.revision_feedback
                or guardrail.error_message
                or "Feedback could not be included."
            ),
            evaluation=outcome.evaluation,
            created_at=utc_now_iso(),
        )
        await storage.save_feedback(record)

        # STAGE 4: Persist durable WorkflowRun audit receipt.
        run = WorkflowRun(
            id=run_id,
            workflow="feedback_provider",
            status=outcome.status,
            started_at=started_at,
            completed_at=utc_now_iso(),
            revisions=outcome.evaluation.revisions,
            evaluation=outcome.evaluation,
            summary=(
                f"Feedback {feedback_id} ({final_status}) routed to {', '.join(final_routed)}; "
                f"added {addendums_added} Storage addendum rule(s)."
            ),
            artifacts_created=addendums_added,
            details={
                "feedback_id": feedback_id,
                "included": final_included,
                "status": final_status,
                "routed_agents": final_routed,
                "addendums_added": addendums_added,
                "input_path": input_path,
                "draft_path": outcome.draft_path,
                "eval_path": outcome.eval_path,
                "trace": outcome.trace,
                "eval_trends": eval_trend_result,
            },
        )
        await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
        set_span_attributes(
            workflow_span,
            {
                "outside_in.run_id": run.id,
                "outside_in.status": run.status,
                "outside_in.artifacts_created": run.artifacts_created,
                "outside_in.idle": False,
                "outside_in.revisions": run.revisions,
                "outside_in.eval.passed": (run.evaluation.passed if run.evaluation is not None else None),
                "outside_in.feedback.included": final_included,
                "outside_in.feedback.status": final_status,
            },
        )
        return record, run
    except BaseException as exc:
        span_exc = (type(exc), exc, exc.__traceback__)
        raise
    finally:
        span_stack.__exit__(*span_exc)
        if owns_llm:
            await llm_client.close()
        if owns_decision:
            await decision.close()
