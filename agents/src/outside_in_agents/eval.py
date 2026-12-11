"""Evaluator Agent (`EvalAgent`) backed by Microsoft Decision 1.1 (SystemOne API).

Every workflow wires `primary_agent -> EvalAgent` with a conditional retry edge
`EvalAgent -> primary_agent` up to 4 total evaluation passes (`max_attempts=4`,
matching `agent -> eval [-> agent -> eval [-> agent -> eval [-> agent -> eval]]]`).

Workflow edges carry ONLY lightweight storage references (`DraftArtifactRef`,
`EvalOutcomeRef`) — never full articles or crawl bodies. `EvalAgent` invokes its
bound MAF storage tools (`read_storage_artifact`, `read_goals`,
`read_agent_addendums`, `write_storage_artifact`) to read the candidate artifact
from disk/Azure Blob Storage, evaluate it with Microsoft Decision 1.1 using the
workflow's `eval_instructions` rubric, and persist the evaluation receipt back
to durable storage.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from agent_framework import Executor, WorkflowContext, handler

from outside_in_agents.helpers.models import (
    AddendumRule,
    EvaluationCheck,
    EvaluationResult,
    GoalConfig,
    WorkflowStatus,
)
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.storage_tools import StorageToolSet, build_eval_storage_tools
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient

DEFAULT_MAX_ATTEMPTS = 4  # 1 initial pass + up to 3 revisions = 4 total agent->eval cycles

PreEvalValidator = Callable[
    [dict[str, Any], "DraftArtifactRef"],
    EvaluationResult | None | Awaitable[EvaluationResult | None],
]

BASE_EVALUATION_QUESTIONS: dict[str, dict[str, Any]] = {
    "format_match": {
        "type": "choice",
        "instructions": "Did the candidate artifact match all required structural and format instructions?",
        "criteria": {
            "yes": "All required fields, sections, and structural constraints in the workflow rubric are satisfied.",
            "no": "Required fields, sections, or structural constraints are missing, malformed, or incomplete.",
        },
    },
    "goal_alignment": {
        "type": "choice",
        "instructions": "Is the candidate artifact clearly connected to the owner's stated industry focus and goals?",
        "criteria": {
            "yes": "The artifact directly addresses or advances the owner's stated goals and industry focus.",
            "no": "The artifact is off-topic, generic, or disconnected from the owner's stated goals.",
        },
    },
    "language_match": {
        "type": "choice",
        "instructions": "Is the candidate artifact written in the language defined by the owner?",
        "criteria": {
            "yes": "All user-facing prose is written naturally in the owner's configured language.",
            "no": "The artifact uses a different language or mixes unintended languages.",
        },
    },
    "instruction_compliance": {
        "type": "choice",
        "instructions": "Did the agent follow its workflow rubric, core constraints, and every active Storage addendum?",
        "criteria": {
            "yes": "Core workflow rules and all active owner feedback addendums are respected.",
            "no": "The artifact violates a core workflow constraint or ignores an active feedback addendum.",
        },
    },
}


@dataclass(slots=True)
class WorkflowStart:
    """Lightweight trigger message entering a primary agent (storage path only)."""

    run_id: str
    workflow_name: str
    input_path: str
    attempt: int = 1


@dataclass(slots=True)
class DraftArtifactRef:
    """Lightweight reference sent from Primary Agent -> EvalAgent (zero content blobs)."""

    run_id: str
    workflow_name: str
    agent_name: str
    attempt: int
    draft_path: str
    input_path: str


@dataclass(slots=True)
class EvalOutcomeRef:
    """Lightweight verdict + storage paths sent from EvalAgent -> Primary Agent or workflow output."""

    run_id: str
    workflow_name: str
    agent_name: str
    attempt: int
    draft_path: str
    eval_path: str
    input_path: str
    passed: bool
    status: WorkflowStatus
    evaluation: EvaluationResult
    critique: str = ""
    trace: list[dict[str, Any]] = field(default_factory=list)
    evaluations: list[EvaluationResult] = field(default_factory=list)


def build_eval_questions(eval_instructions: str) -> dict[str, dict[str, Any]]:
    """Attach the workflow's `eval_instructions` rubric to the 4 Decision-1.1 binary questions."""
    rubric = eval_instructions.strip()
    questions: dict[str, dict[str, Any]] = {}
    for key, spec in BASE_EVALUATION_QUESTIONS.items():
        questions[key] = {
            "type": "choice",
            "instructions": f"{spec['instructions']} Workflow rubric: {rubric}",
            "criteria": dict(spec["criteria"]),
        }
    return questions


def _build_revision_feedback(
    checks: dict[str, EvaluationCheck],
    eval_instructions: str,
) -> str:
    """Convert failed non-generative Decision-1.1 choice checks into actionable revision guidance."""
    failed: list[str] = []
    for name, check in checks.items():
        if not check.passed:
            p_no = check.probabilities.get("no", check.confidence)
            failed.append(
                f"[{name}] failed Decision-1.1 check (p_no={p_no:.2f}, confidence={check.confidence:.2f}): "
                f"{BASE_EVALUATION_QUESTIONS[name]['criteria']['yes']}"
            )
    if not failed:
        return ""
    return " ".join(failed) + f" Rubric reminder: {eval_instructions.strip()}"


class EvalAgent(Executor):
    """Explicit MAF Evaluator Agent backed by Microsoft Decision 1.1 and durable storage tools."""

    def __init__(
        self,
        *,
        eval_instructions: str,
        decision_client: SystemOneDecisionClient,
        storage: StorageRepository,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        executor_id: str = "eval_agent",
        pre_eval_validator: PreEvalValidator | None = None,
    ) -> None:
        super().__init__(id=executor_id)
        if not eval_instructions.strip():
            raise ValueError("eval_instructions rubric must not be empty.")
        if max_attempts < 1:
            raise ValueError(f"max_attempts must be >= 1, got {max_attempts}")
        self.eval_instructions = eval_instructions.strip()
        self.decision_client = decision_client
        self.max_attempts = max_attempts
        self.pre_eval_validator = pre_eval_validator
        self.storage_tools: StorageToolSet = build_eval_storage_tools(storage)
        self.tools = self.storage_tools.as_list()
        self._questions = build_eval_questions(self.eval_instructions)
        self._trace: list[dict[str, Any]] = []
        self._evaluations: list[EvaluationResult] = []
        self._last_run_id: str | None = None

    @property
    def evaluations(self) -> list[EvaluationResult]:
        """Return all `EvaluationResult` attempts recorded for the current workflow run."""
        return list(self._evaluations)

    @property
    def trace(self) -> list[dict[str, Any]]:
        """Return the per-attempt evaluation trace for the current workflow run."""
        return list(self._trace)

    @handler
    async def evaluate(
        self,
        ref: DraftArtifactRef,
        ctx: WorkflowContext[EvalOutcomeRef, EvalOutcomeRef],
    ) -> None:
        """Read the candidate artifact from storage via tools, score with Decision 1.1, and route."""
        if self._last_run_id is not None and self._last_run_id != ref.run_id:
            self._trace.clear()
            self._evaluations.clear()
        self._last_run_id = ref.run_id

        # STAGE 1: Read candidate draft, owner goals, and active addendums from durable storage via tools.
        raw_draft = await self.storage_tools.read_storage_artifact(path=ref.draft_path)
        candidate = json.loads(raw_draft) if isinstance(raw_draft, str) else raw_draft
        if not isinstance(candidate, dict):
            raise RuntimeError(f"Expected JSON object artifact at storage path {ref.draft_path!r}.")

        raw_goals = await self.storage_tools.read_goals()
        goals = GoalConfig.model_validate(json.loads(raw_goals) if isinstance(raw_goals, str) else raw_goals)

        raw_addendums = await self.storage_tools.read_agent_addendums(agent_name=ref.agent_name)
        addendum_items = json.loads(raw_addendums) if isinstance(raw_addendums, str) else raw_addendums
        addendums = [AddendumRule.model_validate(rule) for rule in addendum_items]

        if ref.draft_path.startswith("drafts/"):
            eval_path = ref.draft_path.replace("drafts/", "evaluations/", 1)
        else:
            eval_path = f"evaluations/{ref.workflow_name}/{ref.run_id}/attempt-{ref.attempt}.json"

        # STAGE 1.5: Optional deterministic code-side pre-eval validator (runs BEFORE Decision 1.1
        # and counts toward the bounded 4-cycle limit when failing).
        if self.pre_eval_validator is not None:
            maybe_pre = self.pre_eval_validator(candidate, ref)
            pre_result = await maybe_pre if inspect.isawaitable(maybe_pre) else maybe_pre
            if pre_result is not None and not pre_result.passed:
                revisions_done = ref.attempt - 1
                critique = (
                    pre_result.revision_feedback.strip()
                    or "; ".join(
                        c.rationale for c in pre_result.checks.values() if not c.passed and c.rationale
                    )
                    or "Deterministic pre-evaluation validation failed."
                )
                evaluation = pre_result.model_copy(
                    update={"revisions": revisions_done, "revision_feedback": critique}
                )
                await self.storage_tools.write_storage_artifact(
                    path=eval_path,
                    payload_json=json.dumps(
                        {
                            "run_id": ref.run_id,
                            "workflow_name": ref.workflow_name,
                            "agent_name": ref.agent_name,
                            "attempt": ref.attempt,
                            "draft_path": ref.draft_path,
                            "passed": False,
                            "deterministic_validator": True,
                            "critique": critique,
                            "evaluation": evaluation.model_dump(mode="json"),
                        },
                        ensure_ascii=False,
                    ),
                )
                self._evaluations.append(evaluation)
                self._trace.append(
                    {
                        "attempt": ref.attempt,
                        "draft_path": ref.draft_path,
                        "eval_path": eval_path,
                        "passed": False,
                        "deterministic_validator": True,
                        "failed_checks": [k for k, v in evaluation.checks.items() if not v.passed],
                        "revision_feedback": critique,
                    }
                )
                outcome = EvalOutcomeRef(
                    run_id=ref.run_id,
                    workflow_name=ref.workflow_name,
                    agent_name=ref.agent_name,
                    attempt=ref.attempt,
                    draft_path=ref.draft_path,
                    eval_path=eval_path,
                    input_path=ref.input_path,
                    passed=False,
                    status="needs_review",
                    evaluation=evaluation,
                    critique=critique,
                    trace=list(self._trace),
                    evaluations=list(self._evaluations),
                )
                if ref.attempt >= self.max_attempts:
                    await ctx.yield_output(outcome)
                await ctx.send_message(outcome)
                return

        # STAGE 2: Call Microsoft Decision 1.1 SystemOne with the workflow rubric and durable state.
        state_payload = {
            "agent_name": ref.agent_name,
            "workflow_name": ref.workflow_name,
            "attempt": ref.attempt,
            "eval_instructions": self.eval_instructions,
            "owner_name": goals.owner_name,
            "industry_focus": goals.industry_focus,
            "goals": goals.goals,
            "language": goals.language,
            "active_addendums": [rule.rule_text for rule in addendums if rule.active],
            "candidate_output": candidate,
        }
        decision = await self.decision_client.ask_choices(state=state_payload, questions=self._questions)

        checks: dict[str, EvaluationCheck] = {}
        for name, answer in decision.answers.items():
            passed_check = answer.choice == "yes"
            rationale = (
                f"Decision-1.1 selected '{answer.choice}' "
                f"(p_yes={answer.probabilities.get('yes', 0.0):.2f}, confidence={answer.confidence:.2f})."
            )
            checks[name] = EvaluationCheck(
                passed=passed_check,
                confidence=answer.confidence,
                rationale=rationale,
                probabilities=dict(answer.probabilities),
            )

        passed = all(c.passed for c in checks.values()) and len(checks) == len(self._questions)
        revisions_done = ref.attempt - 1
        critique = "" if passed else _build_revision_feedback(checks, self.eval_instructions)
        evaluation = EvaluationResult(
            passed=passed,
            revisions=revisions_done,
            model=decision.model or self.decision_client.model_name,
            checks=checks,
            revision_feedback=critique,
            request_id=decision.request_id,
        )

        # STAGE 3: Persist the evaluation receipt to durable storage via tool and emit lightweight ref.
        await self.storage_tools.write_storage_artifact(
            path=eval_path,
            payload_json=json.dumps(
                {
                    "run_id": ref.run_id,
                    "workflow_name": ref.workflow_name,
                    "agent_name": ref.agent_name,
                    "attempt": ref.attempt,
                    "draft_path": ref.draft_path,
                    "passed": passed,
                    "critique": critique,
                    "evaluation": evaluation.model_dump(mode="json"),
                },
                ensure_ascii=False,
            ),
        )

        self._evaluations.append(evaluation)
        self._trace.append(
            {
                "attempt": ref.attempt,
                "draft_path": ref.draft_path,
                "eval_path": eval_path,
                "passed": passed,
                "failed_checks": [k for k, v in checks.items() if not v.passed],
                "revision_feedback": critique,
            }
        )

        status: WorkflowStatus = "succeeded" if passed else "needs_review"
        outcome = EvalOutcomeRef(
            run_id=ref.run_id,
            workflow_name=ref.workflow_name,
            agent_name=ref.agent_name,
            attempt=ref.attempt,
            draft_path=ref.draft_path,
            eval_path=eval_path,
            input_path=ref.input_path,
            passed=passed,
            status=status,
            evaluation=evaluation,
            critique=critique,
            trace=list(self._trace),
            evaluations=list(self._evaluations),
        )
        if passed or ref.attempt >= self.max_attempts:
            await ctx.yield_output(outcome)
        # Emit to MAF conditional retry edge: routes back to primary agent only if failed & attempt < max.
        await ctx.send_message(outcome)
