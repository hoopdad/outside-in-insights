"""Tests for Microsoft Decision 1.1 SystemOne contract, EvalAgent storage tools, and 4-pass MAF loops."""

from __future__ import annotations

import json
import ssl
from pathlib import Path
from typing import Any

import httpx
import pytest
from agent_framework import Executor, WorkflowBuilder, WorkflowContext, handler
from test_doubles import make_decision_client, make_systemone_choice_response

from outside_in_agents.eval import (
    DEFAULT_MAX_ATTEMPTS,
    DraftArtifactRef,
    EvalAgent,
    EvalOutcomeRef,
    WorkflowStart,
    build_eval_questions,
)
from outside_in_agents.helpers.auth import (
    COGNITIVE_SERVICES_SCOPE,
    get_entra_credential,
    sandbox_ssl_context,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.helpers.systemone_client import (
    MAX_STATE_CHARS,
    DecisionBackpressure,
    DecisionProviderError,
    SystemOneDecisionClient,
    bound_state_json,
    parse_systemone_response,
    strict_parse_json,
)


class _DiskWritingPrimaryAgent(Executor):
    """Minimal explicit MAF Executor proving disk-backed handoffs (zero content in edge messages)."""

    def __init__(self, storage: LocalFileStorageRepository) -> None:
        super().__init__(id="test_primary_agent")
        self._storage = storage
        self.received_messages: list[Any] = []
        self.attempts_seen: list[int] = []

    @handler
    async def draft(self, start: WorkflowStart, ctx: WorkflowContext[DraftArtifactRef]) -> None:
        self.received_messages.append(start)
        await self._write_and_handoff(start.run_id, start.workflow_name, start.input_path, 1, ctx)

    @handler
    async def revise(self, review: EvalOutcomeRef, ctx: WorkflowContext[DraftArtifactRef]) -> None:
        self.received_messages.append(review)
        prior_draft = await self._storage.read_artifact(review.draft_path)
        prior_eval = await self._storage.read_artifact(review.eval_path)
        assert isinstance(prior_draft, dict)
        assert isinstance(prior_eval, dict) and prior_eval["passed"] is False
        await self._write_and_handoff(
            review.run_id, review.workflow_name, review.input_path, review.attempt + 1, ctx
        )

    async def _write_and_handoff(
        self,
        run_id: str,
        workflow_name: str,
        input_path: str,
        attempt: int,
        ctx: WorkflowContext[DraftArtifactRef],
    ) -> None:
        self.attempts_seen.append(attempt)
        draft_path = f"drafts/{workflow_name}/{run_id}/attempt-{attempt}.json"
        await self._storage.write_artifact(
            draft_path,
            {"title": f"Insurance Brief Draft Attempt {attempt}", "attempt": attempt, "body": "x" * 2000},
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


@pytest.mark.asyncio
async def test_maf_workflow_passes_on_cycle_1_using_disk_handoffs_and_eval_tools(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    recorded_http: list[dict[str, Any]] = []
    decision_client = make_decision_client(test_settings, always_pass=True, recorded_requests=recorded_http)
    primary = _DiskWritingPrimaryAgent(seeded_storage)
    evaluator = EvalAgent(
        eval_instructions="Verify strict 2-sentence, 2-paragraph, and 2-page insurance formatting.",
        decision_client=decision_client,
        storage=seeded_storage,
        max_attempts=DEFAULT_MAX_ATTEMPTS,
    )

    workflow = (
        WorkflowBuilder(
            start_executor=primary,
            max_iterations=DEFAULT_MAX_ATTEMPTS * 4,
            name="test_cycle_1_pass",
            output_from=[evaluator],
        )
        .add_edge(primary, evaluator)
        .add_edge(
            evaluator,
            primary,
            condition=lambda outcome: not outcome.passed and outcome.attempt < DEFAULT_MAX_ATTEMPTS,
        )
        .build()
    )

    input_path = await seeded_storage.write_artifact("contexts/test/run-1/input.json", {"task": "draft"})
    result = await workflow.run(WorkflowStart(run_id="run-1", workflow_name="test", input_path=input_path))
    outcome: EvalOutcomeRef = result.get_outputs()[-1]

    assert outcome.passed is True
    assert outcome.status == "succeeded"
    assert outcome.attempt == 1
    assert outcome.evaluation.revisions == 0
    assert primary.attempts_seen == [1]

    # Verify EvalAgent invoked its explicit storage tools and persisted receipt to disk!
    assert evaluator.storage_tools.read_storage_artifact.invocation_count == 1
    assert evaluator.storage_tools.read_goals.invocation_count == 1
    assert evaluator.storage_tools.read_agent_addendums.invocation_count == 1
    assert evaluator.storage_tools.write_storage_artifact.invocation_count == 1
    assert (Path(seeded_storage.base_dir) / Path(*outcome.draft_path.split("/"))).is_file()
    assert (Path(seeded_storage.base_dir) / Path(*outcome.eval_path.split("/"))).is_file()

    # Verify lightweight handoff carries ONLY paths & verdict (zero raw draft content!).
    assert not hasattr(outcome, "body")
    assert not hasattr(outcome, "candidate_output")

    # Verify exact Decision 1.1 SystemOne wire request matching ../think-fast/!
    assert len(recorded_http) == 1
    req = recorded_http[0]
    assert req["method"] == "POST"
    assert req["url"] == "https://example-foundry.services.ai.azure.com/providers/microsoft/v1/systemone"
    assert "api-version" not in req["url"]
    assert req["headers"]["authorization"] == "Bearer synthetic-test-entra-token"
    assert req["body"]["model"] == "Decision-1.1"
    state = json.loads(req["body"]["state"])
    assert state["eval_instructions"].startswith("Verify strict 2-sentence")
    assert state["candidate_output"]["attempt"] == 1
    assert set(req["body"]["questions"].keys()) == {
        "format_match",
        "goal_alignment",
        "language_match",
        "instruction_compliance",
    }
    assert all("Workflow rubric:" in q["instructions"] for q in req["body"]["questions"].values())


@pytest.mark.asyncio
async def test_maf_workflow_revises_via_conditional_edge_and_passes_on_attempt_3(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    decision_client = make_decision_client(test_settings, pass_on_attempt=3)
    primary = _DiskWritingPrimaryAgent(seeded_storage)
    evaluator = EvalAgent(
        eval_instructions="Verify combined-ratio quantification and active addendums.",
        decision_client=decision_client,
        storage=seeded_storage,
        max_attempts=4,
    )
    workflow = (
        WorkflowBuilder(
            start_executor=primary,
            max_iterations=16,
            name="test_revise_3",
            output_from=[evaluator],
        )
        .add_edge(primary, evaluator)
        .add_edge(
            evaluator,
            primary,
            condition=lambda outcome: not outcome.passed and outcome.attempt < 4,
        )
        .build()
    )

    input_path = await seeded_storage.write_artifact("contexts/test/run-rev3/input.json", {"task": "revise"})
    result = await workflow.run(WorkflowStart(run_id="run-rev3", workflow_name="test", input_path=input_path))
    outcome: EvalOutcomeRef = result.get_outputs()[-1]

    assert outcome.passed is True
    assert outcome.status == "succeeded"
    assert outcome.attempt == 3
    assert outcome.evaluation.revisions == 2
    assert primary.attempts_seen == [1, 2, 3]
    assert len(outcome.trace) == 3
    assert len(outcome.evaluations) == 3
    assert len(evaluator.evaluations) == 3
    assert [ev.passed for ev in evaluator.evaluations] == [False, False, True]
    assert [ev.revisions for ev in outcome.evaluations] == [0, 1, 2]
    assert outcome.trace[0]["passed"] is False
    assert outcome.trace[1]["passed"] is False
    assert outcome.trace[2]["passed"] is True
    for n in (1, 2, 3):
        assert await seeded_storage.read_artifact(f"drafts/test/run-rev3/attempt-{n}.json") is not None
        assert await seeded_storage.read_artifact(f"evaluations/test/run-rev3/attempt-{n}.json") is not None


@pytest.mark.asyncio
async def test_maf_workflow_stops_bounded_after_4_total_agent_eval_cycles(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    """Matches exact notation agent->eval[->agent->eval[->agent->eval[->agent->eval]]] (max 4 cycles)."""
    assert test_settings.max_revisions == 3
    assert test_settings.max_eval_attempts == 4

    decision_client = make_decision_client(test_settings, always_pass=False)
    primary = _DiskWritingPrimaryAgent(seeded_storage)
    evaluator = EvalAgent(
        eval_instructions="Strict test rubric.",
        decision_client=decision_client,
        storage=seeded_storage,
        max_attempts=test_settings.max_eval_attempts,
    )
    workflow = (
        WorkflowBuilder(
            start_executor=primary,
            max_iterations=16,
            name="test_bounded_4",
            output_from=[evaluator],
        )
        .add_edge(primary, evaluator)
        .add_edge(
            evaluator,
            primary,
            condition=lambda outcome: (
                not outcome.passed and outcome.attempt < test_settings.max_eval_attempts
            ),
        )
        .build()
    )

    input_path = await seeded_storage.write_artifact("contexts/test/run-cap/input.json", {"task": "cap"})
    result = await workflow.run(WorkflowStart(run_id="run-cap", workflow_name="test", input_path=input_path))
    outcome: EvalOutcomeRef = result.get_outputs()[-1]

    assert outcome.passed is False
    assert outcome.status == "needs_review"
    assert outcome.attempt == 4
    assert outcome.evaluation.revisions == 3
    assert primary.attempts_seen == [1, 2, 3, 4]
    assert len(outcome.trace) == 4
    assert len(outcome.evaluations) == 4
    assert len(evaluator.evaluations) == 4
    assert all(not ev.passed for ev in evaluator.evaluations)
    assert outcome.critique != ""
    for n in (1, 2, 3, 4):
        assert await seeded_storage.read_artifact(f"drafts/test/run-cap/attempt-{n}.json") is not None
        assert await seeded_storage.read_artifact(f"evaluations/test/run-cap/attempt-{n}.json") is not None


@pytest.mark.asyncio
async def test_systemone_client_contract_matches_think_fast_and_rejects_malformed_responses(
    test_settings: Settings,
) -> None:
    questions = build_eval_questions("Verify strict insurance report schema.")
    scopes_requested: list[str] = []

    async def _token(scope: str) -> str:
        scopes_requested.append(scope)
        return "secret-bearer-token-never-leaked"

    valid_body = make_systemone_choice_response(
        {q: ("yes", 0.99) for q in questions},
        model="microsoft-decision-1.1",
        model_version="1.1",
    )
    client = SystemOneDecisionClient(
        test_settings,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(
                200,
                headers={"x-request-id": "prov-req-123"},
                json=valid_body,
            )
        ),
        token_provider=_token,
    )
    try:
        parsed = await client.ask_choices(state={"candidate_output": {"title": "Test"}}, questions=questions)
        assert scopes_requested == [COGNITIVE_SERVICES_SCOPE]
        assert parsed.model == "microsoft-decision-1.1"
        assert parsed.model_version == "1.1"
        assert parsed.request_id == "prov-req-123"
        assert parsed.usage.input_tokens == 128
        assert parsed.usage.output_tokens == 4
        assert parsed.usage.cached_tokens is None
    finally:
        await client.close()

    client_429 = SystemOneDecisionClient(
        test_settings,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(429, headers={"Retry-After": "12"}, text="secret-upstream-detail")
        ),
        token_provider=_token,
    )
    try:
        with pytest.raises(DecisionBackpressure) as exc_429:
            await client_429.ask_choices(state={"candidate_output": {}}, questions=questions)
        assert exc_429.value.retry_after == 12.0
        assert "secret-upstream-detail" not in str(exc_429.value)
    finally:
        await client_429.close()

    client_500 = SystemOneDecisionClient(
        test_settings,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(500, text="internal secret-bearer-token-never-leaked")
        ),
        token_provider=_token,
    )
    try:
        with pytest.raises(DecisionProviderError) as exc_500:
            await client_500.ask_choices(state={"candidate_output": {}}, questions=questions)
        assert "secret-bearer-token-never-leaked" not in str(exc_500.value)
    finally:
        await client_500.close()


@pytest.mark.parametrize(
    "bad_body",
    [
        {"refusal": "unsupported"},
        {"model": "unknown-model", "answers": {}},
        {
            "model": "microsoft-decision-1.1",
            "answers": {
                "format_match": {
                    "type": "choice",
                    "choice": "yes",
                    "confidence": 0.9,
                    "probabilities": {"yes": 0.2, "no": 0.2},
                }
            },
        },
        {
            "model": "microsoft-decision-1.1",
            "answers": {
                "format_match": {
                    "type": "choice",
                    "choice": "no",
                    "confidence": 0.9,
                    "probabilities": {"yes": 0.95, "no": 0.05},
                }
            },
        },
    ],
)
def test_parse_systemone_response_rejects_invalid_envelopes(bad_body: dict[str, Any]) -> None:
    questions = {"format_match": build_eval_questions("rubric")["format_match"]}
    with pytest.raises(DecisionProviderError):
        parse_systemone_response(bad_body, expected_questions=questions)


@pytest.mark.parametrize("raw", [b'{"a":1,"a":2}', b'{"p":NaN}', b'{"p":Infinity}'])
def test_strict_json_rejects_duplicates_and_nonfinite(raw: bytes) -> None:
    with pytest.raises(ValueError):
        strict_parse_json(raw)


def test_bound_state_json_caps_oversized_candidate_while_preserving_goals() -> None:
    huge = {
        "eval_instructions": "Important rubric",
        "goals": ["Track insurance underwriting"],
        "candidate_output": {"two_pages": "A" * 50_000},
    }
    bounded = bound_state_json(huge)
    assert len(bounded) <= MAX_STATE_CHARS
    parsed = json.loads(bounded)
    assert parsed["eval_instructions"] == "Important rubric"
    assert parsed["goals"] == ["Track insurance underwriting"]
    assert parsed["candidate_output"]["_truncated"] is True


def test_auth_fail_closed_in_cloud_runtime_and_strict_tls() -> None:
    cfg = Settings(auth_mode="local-cli")
    with pytest.raises(RuntimeError, match="Refusing OUTSIDE_IN_AUTH_MODE=local-cli"):
        get_entra_credential(cfg, environ={"CONTAINER_APP_NAME": "my-aca-app"})
    with pytest.raises(RuntimeError, match="Refusing OUTSIDE_IN_AUTH_MODE=local-cli"):
        get_entra_credential(cfg, environ={"FOUNDRY_AGENT_NAME": "outside-in-news-scout"})

    ctx = sandbox_ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
