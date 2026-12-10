"""Microsoft Agent Framework Primary-Agent <-> Decision-1.1 Evaluator workflow runner.

Implements the bounded cyclic workflow pattern described in README.md using
Microsoft Agent Framework's `WorkflowBuilder`, `Executor`, `WorkflowContext`, and `@handler`:

    PrimaryAgentExecutor ---> EvaluatorExecutor ---> (PASS -> yield output)
             ^                        |
             |--- (FAIL & rev < max) -|
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from agent_framework import Executor, WorkflowBuilder, WorkflowContext, handler

from outside_in_agents.decision_evaluator import DecisionEvaluator
from outside_in_agents.models import (
    AddendumRule,
    EvaluationResult,
    GoalConfig,
    WorkflowStatus,
)

PrimaryProducer = Callable[[int, str], Awaitable[dict[str, Any]]]


@dataclass(slots=True)
class _AttemptEnvelope:
    attempt: int
    revision_feedback: str = ""
    candidate_output: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class WorkflowExecutionOutcome:
    """Result returned when the MAF Primary <-> Evaluator loop terminates."""

    output: dict[str, Any]
    evaluation: EvaluationResult
    revisions: int
    status: WorkflowStatus
    trace: list[dict[str, Any]] = field(default_factory=list)


class _PrimaryAgentExecutor(Executor):
    """MAF Executor wrapping the primary agent's generation/work step."""

    def __init__(self, *, executor_id: str, producer: PrimaryProducer) -> None:
        super().__init__(id=executor_id)
        self._producer = producer

    @handler
    async def produce(
        self,
        envelope: _AttemptEnvelope,
        ctx: WorkflowContext[_AttemptEnvelope],
    ) -> None:
        candidate = await self._producer(envelope.attempt, envelope.revision_feedback)
        await ctx.send_message(
            _AttemptEnvelope(
                attempt=envelope.attempt,
                revision_feedback=envelope.revision_feedback,
                candidate_output=candidate,
            )
        )


class _DecisionEvaluatorExecutor(Executor):
    """MAF Executor wrapping Microsoft Decision 1.1 evaluation and revision routing."""

    def __init__(
        self,
        *,
        executor_id: str,
        agent_name: str,
        evaluator: DecisionEvaluator,
        goals: GoalConfig,
        addendums: list[AddendumRule],
        max_revisions: int,
    ) -> None:
        super().__init__(id=executor_id)
        self._agent_name = agent_name
        self._evaluator = evaluator
        self._goals = goals
        self._addendums = addendums
        self._max_revisions = max_revisions
        self._trace: list[dict[str, Any]] = []

    @handler
    async def evaluate(
        self,
        envelope: _AttemptEnvelope,
        ctx: WorkflowContext[_AttemptEnvelope, WorkflowExecutionOutcome],
    ) -> None:
        revisions_done = envelope.attempt - 1
        result = await self._evaluator.evaluate(
            agent_name=self._agent_name,
            goals=self._goals,
            addendums=self._addendums,
            candidate_output=envelope.candidate_output,
            revisions=revisions_done,
        )
        self._trace.append(
            {
                "attempt": envelope.attempt,
                "passed": result.passed,
                "failed_checks": [k for k, v in result.checks.items() if not v.passed],
                "revision_feedback": result.revision_feedback,
            }
        )

        if result.passed:
            await ctx.yield_output(
                WorkflowExecutionOutcome(
                    output=envelope.candidate_output,
                    evaluation=result,
                    revisions=revisions_done,
                    status="succeeded",
                    trace=list(self._trace),
                )
            )
            return

        if revisions_done >= self._max_revisions:
            await ctx.yield_output(
                WorkflowExecutionOutcome(
                    output=envelope.candidate_output,
                    evaluation=result,
                    revisions=revisions_done,
                    status="needs_review",
                    trace=list(self._trace),
                )
            )
            return

        # Send work back to the primary agent with concrete Decision-1.1 revision feedback.
        await ctx.send_message(
            _AttemptEnvelope(
                attempt=envelope.attempt + 1,
                revision_feedback=result.revision_feedback,
                candidate_output={},
            )
        )


async def run_evaluated_workflow(
    *,
    workflow_name: str,
    agent_name: str,
    producer: PrimaryProducer,
    evaluator: DecisionEvaluator,
    goals: GoalConfig,
    addendums: list[AddendumRule],
    max_revisions: int = 3,
) -> WorkflowExecutionOutcome:
    """Execute a bounded Primary-Agent <-> Decision-1.1 Evaluator MAF workflow."""
    primary_exec = _PrimaryAgentExecutor(
        executor_id=f"{agent_name}_primary",
        producer=producer,
    )
    evaluator_exec = _DecisionEvaluatorExecutor(
        executor_id=f"{agent_name}_evaluator",
        agent_name=agent_name,
        evaluator=evaluator,
        goals=goals,
        addendums=addendums,
        max_revisions=max_revisions,
    )

    workflow = (
        WorkflowBuilder(
            start_executor=primary_exec,
            max_iterations=(max_revisions + 2) * 3,
            name=workflow_name,
            description=f"Outside-in Insights {workflow_name}: {agent_name} gated by Microsoft Decision 1.1.",
            output_from=[evaluator_exec],
        )
        .add_edge(primary_exec, evaluator_exec)
        .add_edge(evaluator_exec, primary_exec)
        .build()
    )

    run_result = await workflow.run(_AttemptEnvelope(attempt=1))
    outputs = run_result.get_outputs()
    if not outputs:
        raise RuntimeError(f"MAF workflow {workflow_name!r} completed without yielding an outcome.")
    outcome = outputs[-1]
    if not isinstance(outcome, WorkflowExecutionOutcome):
        raise TypeError(f"Unexpected workflow outcome type: {type(outcome).__name__}")
    return outcome
