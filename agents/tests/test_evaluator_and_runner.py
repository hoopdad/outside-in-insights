"""Tests for Microsoft Decision 1.1 Evaluator, MAF revision loop, and Entra auth guardrails."""

from __future__ import annotations

import json
import ssl

import pytest

from outside_in_agents.auth import get_entra_credential, sandbox_ssl_context
from outside_in_agents.config import Settings
from outside_in_agents.decision_evaluator import EVALUATION_QUESTIONS, DecisionEvaluator
from outside_in_agents.models import AddendumRule, GoalConfig
from outside_in_agents.workflows.runner import run_evaluated_workflow


@pytest.mark.asyncio
async def test_evaluator_revision_loop_fails_then_passes(stub_settings: Settings) -> None:
    evaluator = DecisionEvaluator(stub_settings)
    goals = GoalConfig(
        owner_name="Test Owner",
        industry_focus="Insurance Industry",
        goals=[
            "Track underwriting and catastrophe modeling trends in the insurance industry.",
        ],
        language="en",
    )
    addendums = [
        AddendumRule(
            id="add-1",
            agent="research_author",
            rule_text='Always include "combined ratio" in underwriting analyses.',
            source_feedback_id="fb-1",
        )
    ]

    received_feedback: list[str] = []

    async def producer(attempt: int, revision_feedback: str) -> dict:
        received_feedback.append(revision_feedback)
        if attempt == 1:
            # Deliberately violate format (single paragraph, short 2-page) and addendum phrase.
            return {
                "title": "Short Draft",
                "two_sentences": "Too short.",
                "two_paragraphs": "Only one paragraph about insurance.",
                "two_pages": "Very short body.",
                "used_internet": False,
            }

        # Second attempt addresses Evaluator's revision feedback cleanly.
        deep_body = (
            "## Executive Context\n\n"
            + (
                "Insurance carriers are modernizing catastrophe underwriting and combined ratio management across property portfolios. "
                * 22
            )
            + "\n\n## Portfolio Implications\n\n"
            + (
                "Actuarial teams validate parcel-level mitigation credits and reinsurance retention sensitivity across state rate filings. "
                * 18
            )
        )
        return {
            "title": "Parcel-Level Catastrophe Underwriting Improves Combined Ratio Resilience",
            "two_sentences": (
                "Property insurers deploying parcel-level catastrophe analytics are reducing severe convective storm volatility. "
                "These underwriting gains translate into measurable combined ratio protection across high-frequency hail states."
            ),
            "two_paragraphs": (
                "Insurance carriers facing elevated secondary-peril losses are combining geospatial roof telemetry with updated deductible schedules. "
                "Early actuarial portfolios demonstrate durable combined ratio stability even under tighter reinsurance attachment points.\n\n"
                "State regulators continue reviewing catastrophe modeling exhibits for fairness and explainability. "
                "Carriers documenting model governance and mitigation discounts cleanly are earning faster filing approvals."
            ),
            "two_pages": deep_body,
            "used_internet": False,
        }

    outcome = await run_evaluated_workflow(
        workflow_name="test_research_revision_loop",
        agent_name="research_author",
        producer=producer,
        evaluator=evaluator,
        goals=goals,
        addendums=addendums,
        max_revisions=3,
    )

    assert outcome.status == "succeeded"
    assert outcome.evaluation.passed is True
    assert outcome.revisions == 1
    assert len(outcome.trace) == 2
    assert outcome.trace[0]["passed"] is False
    assert "format_match" in outcome.trace[0]["failed_checks"]
    assert "instruction_compliance" in outcome.trace[0]["failed_checks"]
    assert outcome.trace[1]["passed"] is True
    assert received_feedback[0] == ""
    assert "format_match" in received_feedback[1]
    assert "combined ratio" in received_feedback[1].lower()


@pytest.mark.asyncio
async def test_evaluator_stops_bounded_at_max_revisions(stub_settings: Settings) -> None:
    evaluator = DecisionEvaluator(stub_settings)
    goals = GoalConfig(
        owner_name="Test Owner",
        industry_focus="Insurance Industry",
        goals=["Monitor insurance regulation and underwriting trends."],
        language="en",
    )

    calls = 0

    async def always_off_topic(attempt: int, revision_feedback: str) -> dict:
        nonlocal calls
        calls += 1
        return {
            "title": "Celebrity Red Carpet Outfits",
            "two_sentences": "Hollywood stars walked the red carpet in designer couture last night. Fashion critics praised bold evening silhouettes.",
            "two_paragraphs": "First fashion paragraph.\n\nSecond fashion paragraph.",
            "two_pages": "## Fashion\n\n"
            + ("Designer shoes and cinema gossip dominated entertainment blogs. " * 45),
        }

    outcome = await run_evaluated_workflow(
        workflow_name="test_bounded_failure",
        agent_name="research_author",
        producer=always_off_topic,
        evaluator=evaluator,
        goals=goals,
        addendums=[],
        max_revisions=2,
    )

    assert outcome.status == "needs_review"
    assert outcome.evaluation.passed is False
    assert outcome.revisions == 2
    assert calls == 3  # initial attempt + 2 revisions
    assert outcome.evaluation.checks["goal_alignment"].passed is False


def test_decision_systemone_wire_payload(stub_settings: Settings) -> None:
    evaluator = DecisionEvaluator(stub_settings)
    goals = GoalConfig(
        owner_name="Owner",
        industry_focus="Insurance Industry",
        goals=["Track catastrophe risk."],
        language="en",
    )
    payload = evaluator.build_systemone_payload(
        agent_name="research_author",
        goals=goals,
        addendums=[],
        candidate_output={"title": "Catastrophe Brief"},
    )
    assert payload["model"] == "Decision-1.1"
    parsed_state = json.loads(payload["state"])
    assert parsed_state["agent_name"] == "research_author"
    assert parsed_state["language"] == "en"
    assert set(payload["questions"].keys()) == set(EVALUATION_QUESTIONS.keys())


def test_auth_fail_closed_in_cloud_runtime_and_strict_tls() -> None:
    cfg = Settings(auth_mode="local-cli")
    with pytest.raises(RuntimeError, match="Refusing OUTSIDE_IN_AUTH_MODE=local-cli"):
        get_entra_credential(cfg, environ={"CONTAINER_APP_NAME": "my-aca-app"})
    with pytest.raises(RuntimeError, match="Refusing OUTSIDE_IN_AUTH_MODE=local-cli"):
        get_entra_credential(cfg, environ={"FOUNDRY_AGENT_NAME": "outside-in-news-scout"})

    ctx = sandbox_ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
