"""Comprehensive FastAPI integration tests for Personas, Actions, Artifacts, and Action Agent dispatch."""

from __future__ import annotations

import asyncio
import email
import email.policy
import hashlib
import io
import json
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from app.deps import AppContainer, create_container
from app.hosted_client import HostedAgentClient
from app.main import create_app
from docx import Document
from fastapi.testclient import TestClient
from outside_in_agents.helpers.action_artifacts import (
    CONTENT_TYPE_DOCX,
    CONTENT_TYPE_EML,
    CONTENT_TYPE_PPTX,
    GeneratedArtifact,
    materialize_action_artifact,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import (
    ActionItem,
    ActionReviewRecord,
    ActionSourceType,
    ActionStatus,
    ActionType,
    ArtifactRef,
    EvaluationCheck,
    EvaluationResult,
    EvidenceSummaryRef,
    PersonaId,
    ResearchArticle,
    SourceRef,
    UserNotification,
    WorkflowRun,
)
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.helpers.web_search_client import WebSearchClient
from pptx import Presentation

_AGENTS_TESTS = Path(__file__).resolve().parents[2] / "agents" / "tests"
if str(_AGENTS_TESTS) not in sys.path:
    sys.path.insert(0, str(_AGENTS_TESTS))

from test_doubles import (
    make_decision_client,
    make_test_llm,
    make_test_tts_client,
    seed_test_corpus,
)


class _FakeResponsesAPI:
    """Minimal fake Responses API client ensuring zero live network calls in API tests."""

    async def create(self, **kwargs: Any) -> dict[str, Any]:
        return {
            "output": [],
            "tool_usage": {"web_search": {"num_requests": 0}},
            "usage": {"input_tokens": 0, "output_tokens": 0},
        }

    async def close(self) -> None:
        return None


class _FakeOpenAIClient:
    def __init__(self) -> None:
        self.responses = _FakeResponsesAPI()

    async def close(self) -> None:
        await self.responses.close()


def _make_passed_eval() -> EvaluationResult:
    return EvaluationResult(
        passed=True,
        revisions=0,
        model="microsoft-decision-1.1",
        checks={
            "format_match": EvaluationCheck(
                passed=True, confidence=0.96, probabilities={"yes": 0.98, "no": 0.02}
            ),
            "goal_alignment": EvaluationCheck(
                passed=True, confidence=0.95, probabilities={"yes": 0.97, "no": 0.03}
            ),
            "language_match": EvaluationCheck(
                passed=True,
                confidence=0.99,
                probabilities={"yes": 0.995, "no": 0.005},
            ),
            "instruction_compliance": EvaluationCheck(
                passed=True, confidence=0.94, probabilities={"yes": 0.97, "no": 0.03}
            ),
        },
    )


def _make_evidence_refs() -> list[EvidenceSummaryRef]:
    return [
        EvidenceSummaryRef(
            id="ev-act-001",
            claim="Gulf port warehouse excess property policies moved to 3%-5% named-storm deductibles.",
            quote="Excess commercial property carriers are holding 3% to 5% named-storm deductibles across Gulf hubs.",
            url="https://www.iii.org/news/gulf-flood-deductibles-2026",
            title="III Commercial Flood Deductible Study",
            domain="iii.org",
            reported_published_at="2026-12-12",
            facet="Catastrophe loss trends",
        ),
        EvidenceSummaryRef(
            id="ev-act-002",
            claim="Parametric flood and wind gauge triggers settle liquidity payouts within 10 business days.",
            quote="Index-triggered flood covers bridge NFIP $500K commercial limits with rapid verified payouts.",
            url="https://www.swissre.com/institute/parametric-flood-2026",
            title="Swiss Re Parametric Liquidity Outlook",
            domain="swissre.com",
            reported_published_at="2026-12-13",
            facet="Parametric risk transfer",
        ),
    ]


def _make_actionable_article(
    article_id: str = "art-gulf-flood-deductibles-2026",
) -> ResearchArticle:
    ev_refs = _make_evidence_refs()
    return ResearchArticle(
        id=article_id,
        title="Gulf Commercial Flood Deductibles Tighten Ahead of Q3 Renewals",
        published_at="2026-12-14T12:00:00Z",
        two_sentences=(
            "Commercial property underwriters across Gulf logistics corridors are holding 3%-5% named-storm deductibles. "
            "Mid-market accounts with NFIP caps are increasingly pairing excess towers with index-triggered parametric layers."
        ),
        two_paragraphs=(
            "Verified reporting from the Insurance Information Institute confirms rising named-storm deductibles "
            "across Gulf warehouse hubs.\n\n"
            "Swiss Re Institute analysis highlights rapid 10-day settlement for NOAA and USGS parametric triggers."
        ),
        two_pages="## Gulf Commercial Property Market\n\nDeductible retentions continue climbing across coastal logistics hubs.",
        breadth_of_impact_score=88,
        novelty_score=82,
        importance_score=86.0,
        is_top_story_of_day=True,
        is_new_highlight=True,
        topics=["Parametric Insurance", "Catastrophe Risk", "Commercial Property"],
        source_site_ids=["site-iii", "site-swissre"],
        source_urls=[
            SourceRef(
                title="III Commercial Flood Deductible Study",
                url="https://www.iii.org/news/gulf-flood-deductibles-2026",
                site_name="Insurance Information Institute",
                published_at="2026-12-12T10:00:00Z",
                excerpt="Excess commercial property carriers are holding 3% to 5% named-storm deductibles across Gulf hubs.",
            )
        ],
        evidence_refs=ev_refs,
        evaluation=_make_passed_eval(),
    )


def _sample_payload(action_type: ActionType) -> dict[str, Any]:
    if action_type == "pitch_deck":
        return {
            "deck_title": "CrestGuard Parametric Renewal Briefing for Harborline",
            "subtitle": "Prepared for David Morales, CFO — Harborline Logistics",
            "audience": "Harborline Logistics",
            "sharepoint_library_id": "lib-proposals",
            "slides": [
                {
                    "title": "Gulf Port Deductible Pressure",
                    "bullets": [
                        "Named-storm deductibles hold at 3% to 5% across Gulf excess property towers.",
                        "Harborline holds $8.5M inventory exposure above its $500K primary NFIP cap.",
                    ],
                    "speaker_notes": "Connect Gulf deductible shifts directly to Harborline's Q3 renewal committee.",
                    "citation_ids": ["ev-act-001"],
                },
                {
                    "title": "CrestGuard Parametric Wind & Flood Layer",
                    "bullets": [
                        "NOAA and USGS gauge triggers settle payouts within 10 business days.",
                        "Step payout schedule fills the gap beneath the 3% excess deductible.",
                    ],
                    "speaker_notes": "Review gauge-trigger basis-risk expectations with treasury.",
                    "citation_ids": ["ev-act-002"],
                },
                {
                    "title": "Binding Timeline & CyberShield Bundle",
                    "bullets": [
                        "Geocoded Houston and Mobile SOVs qualify for 48-hour indicative terms.",
                        "Bundling $10M CyberShield Excess Layer captures a 7% preferred control credit.",
                    ],
                    "speaker_notes": "Confirm attachment limits before board review.",
                    "citation_ids": ["ev-act-001"],
                },
            ],
        }

    if action_type == "proposal_doc":
        return {
            "document_title": "Q2 Reserve Sensitivity & Secondary-Peril Treaty Memo",
            "document_kind": "Actuarial Sensitivity Memo",
            "subtitle": "Severe Convective Storm Impact on 2026 Property Catastrophe XOL Treaty",
            "audience": "CFO & Q2 Reserve Committee",
            "sharepoint_library_id": "lib-reserves-pricing",
            "executive_summary": (
                "Verified catastrophe loss reporting confirms sustained named-storm and secondary-peril "
                "severity across Gulf and Midwest commercial property portfolios, warranting updated Q2 "
                "IBNR sensitivity exhibits ahead of mid-year reinsurance discussions."
            ),
            "sections": [
                {
                    "heading": "Treaty Attachment Sensitivity",
                    "body": "Working-layer catastrophe retentions below the $45M per-occurrence attachment require refreshed loss distributions.",
                    "bullets": [
                        "Stress-test Midwest SCS frequency uplift at +12% and +18%.",
                        "Validate aggregate stop-loss pricing with Northstar Re Advisory.",
                    ],
                },
                {
                    "heading": "Combined Ratio & Capital Outlook",
                    "body": "Aligning parametric deductible buy-downs with Cat Model v4.2 calibration protects target RBC ratios.",
                    "bullets": [
                        "Publish updated loss-ratio sensitivity table for Q2 Reserve Committee.",
                    ],
                },
            ],
            "recommended_next_steps": [
                "Approve Q2 IBNR stress-test parameters prior to Friday reserve committee review.",
                "Share Cat Model v4.2 exhibit with Northstar Re Advisory.",
            ],
        }

    if action_type == "calendar_invite":
        return {
            "subject": "Harborline CrestGuard Parametric Renewal Walkthrough",
            "start_iso": "2026-12-16T15:00:00Z",
            "end_iso": "2026-12-16T15:45:00Z",
            "location": "Microsoft Teams",
            "attendees": [
                {
                    "name": "David Morales",
                    "email": "david.morales@harborline-logistics.example",
                },
                {
                    "name": "Rachel Kim",
                    "email": "rachel.kim@alderbirch-brokers.example",
                },
            ],
            "agenda": [
                "Review Gulf commercial flood deductible shifts",
                "Walk through CrestGuard Parametric trigger tiers for Houston and Mobile",
                "Confirm 48-hour indicative quote timeline",
            ],
        }

    if action_type == "email_draft":
        return {
            "to": ["david.morales@harborline-logistics.example"],
            "cc": ["rachel.kim@alderbirch-brokers.example"],
            "subject": "CrestGuard Parametric Wind & Flood Options for Houston & Mobile Hubs",
            "greeting": "Hi David,",
            "body_text": (
                "Following up on your Q3 renewal inquiry covering Harborline's $8.5M Houston and Mobile "
                "inventory exposure, I prepared the attached CrestGuard Parametric briefing deck outlining "
                "index-triggered flood layers above your $500K NFIP cap."
            ),
            "key_points": [
                "Houston and Mobile SOVs are geocoded for 48-hour indicative pricing.",
                "Verified NOAA and USGS gauge triggers settle within 10 business days.",
            ],
            "call_to_action": "Let me know if Wednesday at 15:00 UTC works for a walkthrough.",
        }

    if action_type == "teams_message":
        return {
            "channel_id": "ch-commercial-sales-desk",
            "channel_name": "#commercial-sales-desk",
            "headline": "Gulf Flood Deductible Shift — CrestGuard Pitch Ready for Harborline",
            "body_markdown": (
                "Verified market reporting confirms 3%-5% named-storm deductibles across Gulf excess "
                "property towers. Our CrestGuard Parametric briefing deck is ready for review ahead of "
                "the Harborline Q3 committee."
            ),
            "mentions": ["Owen Grant", "Hannah Park"],
        }

    # sharepoint_brief
    return {
        "page_title": "NAIC AI Governance & Commercial Property Model Filing Advisory",
        "page_kind": "Compliance Advisory",
        "category": "Regulatory Advisory",
        "sharepoint_library_id": "lib-regulatory-advisories",
        "summary": (
            "Actionable guidance translating recent state DOI model governance and catastrophe "
            "transparency expectations into Crestline AI Governance Policy v2.1 control evidence."
        ),
        "sections": [
            {
                "heading": "Third-Party Vendor Model Oversight",
                "body": "Document contractual audit rights and bias-testing artifacts for every external underwriting model.",
                "bullets": [
                    "Map third-party vendor attestations to the 30-day State DOI inquiry checklist.",
                    "Confirm quarterly sign-off with Internal Audit ahead of Q2 Audit Committee.",
                ],
            },
            {
                "heading": "Multi-State Rate Filing Documentation",
                "body": "Attach catastrophe-model validation summaries to commercial property rate filings.",
            },
        ],
        "key_takeaways": [
            "Complete vendor model inventory validation within 14 days.",
            "Publish updated filing checklist to the Legal & Regulatory Compliance Portal.",
        ],
    }


async def _seed_action_item(
    storage: LocalFileStorageRepository,
    *,
    action_id: str,
    persona_id: PersonaId = "commercial_ae",
    action_type: ActionType = "pitch_deck",
    title: str | None = None,
    payload: dict[str, Any] | None = None,
    source_type: ActionSourceType = "article",
    source_id: str = "art-gulf-flood-deductibles-2026",
    source_title: str = "Gulf Commercial Flood Deductibles Tighten Ahead of Q3 Renewals",
    review_id: str = "rev-seed-001",
    status: ActionStatus = "draft_ready",
    attached_artifact_ids: list[str] | None = None,
    materialize: bool = True,
    override_filename: str | None = None,
) -> ActionItem:
    persona = await storage.get_persona(persona_id)
    assert persona is not None
    evidence_refs = _make_evidence_refs()
    effective_title = (
        title or f"Draft {action_type.replace('_', ' ').title()} ({action_id})"
    )
    effective_payload = (
        dict(payload) if payload is not None else _sample_payload(action_type)
    )

    companion_artifacts: list[GeneratedArtifact] = []
    for companion_id in attached_artifact_ids or []:
        companion = await storage.get_action_item(companion_id)
        if companion is not None and companion.artifact is not None:
            raw = await storage.read_action_artifact_bytes(
                companion.artifact.storage_key
            )
            if raw is not None:
                companion_artifacts.append(
                    GeneratedArtifact(
                        filename=companion.artifact.filename,
                        content_type=companion.artifact.content_type,
                        data=raw,
                        size_bytes=len(raw),
                        sha256=companion.artifact.sha256,
                    )
                )

    artifact_ref: ArtifactRef | None = None
    if materialize:
        generated = materialize_action_artifact(
            action_type=action_type,
            title=effective_title,
            payload=effective_payload,
            persona=persona.model_dump(mode="json"),
            source={
                "id": source_id,
                "title": source_title,
                "source_type": source_type,
                "published_at": "2026-12-14T12:00:00Z",
            },
            evidence_refs=[ref.model_dump(mode="json") for ref in evidence_refs],
            companion_attachments=companion_artifacts or None,
        )
        storage_key = await storage.save_action_artifact_bytes(
            action_id,
            generated.filename,
            generated.data,
            generated.content_type,
        )
        artifact_ref = ArtifactRef(
            filename=override_filename or generated.filename,
            content_type=generated.content_type,
            size_bytes=generated.size_bytes,
            storage_key=storage_key,
            sha256=generated.sha256,
            download_url=f"/api/actions/{action_id}/artifact",
            attached_artifact_ids=list(attached_artifact_ids or []),
        )

    item = ActionItem(
        id=action_id,
        review_id=review_id,
        persona_id=persona.id,
        persona_name=persona.name,
        persona_role=persona.role_title,
        source_type=source_type,
        source_id=source_id,
        source_title=source_title,
        source_published_at="2026-12-14T12:00:00Z",
        source_importance_score=86.0,
        source_novelty_score=82,
        source_breadth_score=88,
        action_type=action_type,
        title=effective_title,
        rationale=(
            f"Prepared draft awaiting {persona.name}'s review and approval before committing."
        ),
        workspace_context_used=["Outlook thread: Q3 Property Renewal"],
        status=status,
        approved_at="2026-12-14T13:00:00Z" if status == "approved" else None,
        dismissed_at="2026-12-14T13:05:00Z" if status == "dismissed" else None,
        dismiss_reason="Covered in prior call" if status == "dismissed" else None,
        payload=effective_payload,
        evidence_ids=[ref.id for ref in evidence_refs],
        evidence_refs=evidence_refs,
        artifact=artifact_ref,
        evaluation=_make_passed_eval(),
    )
    return await storage.save_action_item(item)


def _action_agent_draft_builder(
    system_text: str,
    bundle: dict[str, Any],
    _attempt: int,
) -> dict[str, Any]:
    """Produce valid offline drafts for ActionAgent while delegating FeedbackProvider."""
    ctx = bundle["context"]
    if "Feedback Provider Agent" in system_text:
        guard = dict(ctx.get("guardrail") or {})
        allowed = bool(guard.get("allowed", False))
        routed = list(guard.get("routed_agents") or ["action_agent"])
        if allowed:
            return {
                "included": True,
                "status": "included",
                "routed_agents": routed,
                "assessment_paragraph": (
                    f"Accepted owner feedback and stored an active addendum for {', '.join(routed)} "
                    "aligned with Crestline insurance goals and verified by Decision 1.1."
                ),
                "addendum_summary": str(guard.get("normalized_rule_text") or "")[:220],
                "rule_text": guard.get("normalized_rule_text"),
                "error_message": None,
            }
        return {
            "included": False,
            "status": str(guard.get("status") or "error"),
            "routed_agents": routed,
            "assessment_paragraph": "Feedback did not pass guardrails and was not stored.",
            "addendum_summary": None,
            "rule_text": None,
            "error_message": guard.get("error_message"),
        }

    # Persona Action Agent draft tailored to whichever persona is being reviewed.
    persona = ctx.get("persona") if isinstance(ctx.get("persona"), dict) else {}
    persona_id = str(persona.get("id") or "commercial_ae")
    ev_ids = list(ctx.get("valid_evidence_ids") or ["ev-act-001"])
    first_ev = ev_ids[0]
    slots = list(ctx.get("open_calendar_slots") or [])
    slot = (
        slots[0]
        if slots
        else {
            "start_iso": "2026-12-16T15:00:00Z",
            "end_iso": "2026-12-16T15:45:00Z",
        }
    )

    if persona_id == "chief_risk_actuary":
        return {
            "relevant": True,
            "no_action_rationale": "",
            "used_internet": False,
            "actions": [
                {
                    "action_type": "proposal_doc",
                    "title": "Q2 Reserve Sensitivity & Secondary-Peril Treaty Memo",
                    "rationale": (
                        "Prepared draft actuarial memo awaiting Marcus's approval ahead of the Q2 "
                        "Reserve Committee review."
                    ),
                    "workspace_context_used": [
                        "SharePoint: 2026 Property Catastrophe XOL Treaty Program"
                    ],
                    "evidence_ids": ev_ids[:2],
                    "payload": _sample_payload("proposal_doc"),
                }
            ],
        }

    if persona_id == "regulatory_counsel":
        return {
            "relevant": True,
            "no_action_rationale": "",
            "used_internet": False,
            "actions": [
                {
                    "action_type": "sharepoint_brief",
                    "title": "NAIC AI Governance & Commercial Property Model Filing Advisory",
                    "rationale": (
                        "Prepared draft compliance advisory awaiting Priya's approval for the "
                        "Legal & Regulatory Compliance Portal."
                    ),
                    "workspace_context_used": [
                        "SharePoint: Crestline AI Governance Policy v2.1"
                    ],
                    "evidence_ids": ev_ids[:2],
                    "payload": _sample_payload("sharepoint_brief"),
                }
            ],
        }

    cal_payload = dict(_sample_payload("calendar_invite"))
    cal_payload["start_iso"] = slot["start_iso"]
    cal_payload["end_iso"] = slot["end_iso"]

    return {
        "relevant": True,
        "no_action_rationale": "",
        "used_internet": False,
        "actions": [
            {
                "action_type": "email_draft",
                "title": "Follow-Up Email to Harborline CFO with CrestGuard Deck",
                "rationale": (
                    "Prepared draft outreach awaiting Elena's approval to address Harborline's "
                    "Gulf flood deductible gap ahead of Q3 renewal committee."
                ),
                "workspace_context_used": [
                    "Outlook thread: Q3 Property Renewal — Gulf Warehouse Flood Deductible Gap"
                ],
                "evidence_ids": ev_ids[:2],
                "payload": _sample_payload("email_draft"),
            },
            {
                "action_type": "pitch_deck",
                "title": "CrestGuard Parametric Renewal Briefing for Harborline Logistics",
                "rationale": (
                    "Prepared draft executive presentation awaiting Elena's approval for David "
                    "Morales and Alder & Birch."
                ),
                "workspace_context_used": [
                    "SharePoint: CrestGuard Parametric Wind & Flood — 2026 Product Sheet"
                ],
                "evidence_ids": ev_ids[:2],
                "payload": _sample_payload("pitch_deck"),
            },
            {
                "action_type": "calendar_invite",
                "title": "Harborline CrestGuard Parametric Renewal Walkthrough",
                "rationale": (
                    "Prepared draft calendar invitation awaiting Elena's approval using an open "
                    "weekday slot."
                ),
                "workspace_context_used": ["Outlook Calendar open weekday slot"],
                "evidence_ids": [first_ev],
                "payload": cal_payload,
            },
        ],
    }


@pytest.fixture()
def actions_client(tmp_path: Path) -> Iterator[TestClient]:
    """Isolated FastAPI TestClient wired with offline DI doubles and seeded personas."""
    data_dir = tmp_path / "actions-data"
    settings = Settings(
        storage_mode="local",
        local_data_dir=str(data_dir),
        workflow_backend="local",
        auth_mode="local-cli",
        foundry_openai_endpoint="https://example-foundry.openai.azure.com",
        foundry_services_endpoint="https://example-foundry.services.ai.azure.com",
        allow_direct_internet=False,
    )
    storage = LocalFileStorageRepository(data_dir, settings=settings)
    asyncio.run(seed_test_corpus(storage))
    asyncio.run(storage.save_article(_make_actionable_article()))

    llm, _chat = make_test_llm(
        settings, custom_draft_builder=_action_agent_draft_builder
    )
    decision = make_decision_client(settings, always_pass=True)
    tts = make_test_tts_client(settings)
    web_search_client = WebSearchClient(settings, responses_client=_FakeOpenAIClient())

    container = create_container(
        settings=settings,
        storage=storage,
        web_search_client=web_search_client,
        llm=llm,
        decision_client=decision,
        tts_client=tts,
    )
    app = create_app(settings=settings, container=container)
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# 1. GET /api/personas
# ---------------------------------------------------------------------------


def test_list_personas_returns_three_seeded_personas_counts_and_workspace_counts(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container

    res = actions_client.get("/api/personas")
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 3
    ids = [item["id"] for item in body["items"]]
    assert ids == ["commercial_ae", "chief_risk_actuary", "regulatory_counsel"]

    for item in body["items"]:
        assert item["profile"]["id"] == item["id"]
        assert item["company_name"] == "Crestline Specialty Insurance"
        assert item["draft_ready_count"] == 0
        assert item["approved_count"] == 0
        assert item["dismissed_count"] == 0
        wc = item["workspace_counts"]
        assert wc["emails"] >= 1
        assert wc["teams_messages"] >= 1
        assert wc["calendar_events"] >= 1
        assert wc["sharepoint_items"] >= 1

    # Seed actions across statuses and confirm persona counts update accurately.
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-cnt-draft",
            persona_id="commercial_ae",
            action_type="pitch_deck",
            status="draft_ready",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-cnt-approved",
            persona_id="commercial_ae",
            action_type="email_draft",
            status="approved",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-cnt-dismissed",
            persona_id="chief_risk_actuary",
            action_type="proposal_doc",
            status="dismissed",
        )
    )

    updated = actions_client.get("/api/personas").json()
    by_id = {item["id"]: item for item in updated["items"]}
    assert by_id["commercial_ae"]["draft_ready_count"] == 1
    assert by_id["commercial_ae"]["approved_count"] == 1
    assert by_id["commercial_ae"]["dismissed_count"] == 0
    assert by_id["chief_risk_actuary"]["dismissed_count"] == 1
    assert by_id["regulatory_counsel"]["draft_ready_count"] == 0


# ---------------------------------------------------------------------------
# 2. GET /api/personas/{id}/workspace & POST /api/personas/{id}/workspace/reset
# ---------------------------------------------------------------------------


def test_persona_workspace_get_404_and_reset_restores_clean_seeded_state(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container

    # Invalid persona returns 404 on both GET and reset.
    assert (
        actions_client.get("/api/personas/not_a_real_persona/workspace").status_code
        == 404
    )
    assert (
        actions_client.post(
            "/api/personas/not_a_real_persona/workspace/reset"
        ).status_code
        == 404
    )

    # Valid seeded workspace loads cleanly.
    before_res = actions_client.get("/api/personas/commercial_ae/workspace")
    assert before_res.status_code == 200
    before = before_res.json()
    assert before["persona_id"] == "commercial_ae"
    base_emails = len(before["outlook_emails"])
    base_teams = sum(len(ch["messages"]) for ch in before["teams_channels"])
    base_cal = len(before["calendar_events"])
    base_sp = len(before["sharepoint_items"])
    assert base_emails > 0 and base_teams > 0 and base_cal > 0 and base_sp > 0

    # Commit one action per M365 surface into commercial_ae's workspace.
    for aid, atype in (
        ("act-rst-mail", "email_draft"),
        ("act-rst-teams", "teams_message"),
        ("act-rst-cal", "calendar_invite"),
        ("act-rst-deck", "pitch_deck"),
    ):
        asyncio.run(
            _seed_action_item(
                container.storage,
                action_id=aid,
                persona_id="commercial_ae",
                action_type=atype,
            )
        )
        approve = actions_client.post(f"/api/actions/{aid}/approve")
        assert approve.status_code == 200

    dirty = actions_client.get("/api/personas/commercial_ae/workspace").json()
    assert len(dirty["outlook_emails"]) == base_emails + 1
    assert sum(len(ch["messages"]) for ch in dirty["teams_channels"]) == base_teams + 1
    assert len(dirty["calendar_events"]) == base_cal + 1
    assert len(dirty["sharepoint_items"]) == base_sp + 1
    assert any(
        m.get("source_action_id") == "act-rst-mail" for m in dirty["outlook_emails"]
    )

    # Reset restores the clean seeded workspace without committed action items.
    reset_res = actions_client.post("/api/personas/commercial_ae/workspace/reset")
    assert reset_res.status_code == 200
    reset_body = reset_res.json()
    assert reset_body["persona_id"] == "commercial_ae"
    assert "clean seeded state" in reset_body["message"]

    restored = reset_body["workspace"]
    assert len(restored["outlook_emails"]) == base_emails
    assert sum(len(ch["messages"]) for ch in restored["teams_channels"]) == base_teams
    assert len(restored["calendar_events"]) == base_cal
    assert len(restored["sharepoint_items"]) == base_sp
    assert all(m.get("source_action_id") is None for m in restored["outlook_emails"])
    assert all(ev.get("source_action_id") is None for ev in restored["calendar_events"])
    assert all(
        sp.get("source_action_id") is None for sp in restored["sharepoint_items"]
    )
    for ch in restored["teams_channels"]:
        assert all(msg.get("source_action_id") is None for msg in ch["messages"])

    # Verify reset persisted across subsequent GET.
    after_get = actions_client.get("/api/personas/commercial_ae/workspace").json()
    assert len(after_get["outlook_emails"]) == base_emails
    assert len(after_get["sharepoint_items"]) == base_sp


# ---------------------------------------------------------------------------
# 3. GET /api/actions filtering + counts_by_source + counts_by_persona
# ---------------------------------------------------------------------------


def test_list_actions_filters_and_counts_by_source_and_persona(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container

    # Seed matching reviews and diverse actions across personas, sources, statuses, and types.
    asyncio.run(
        container.storage.save_action_review(
            ActionReviewRecord(
                id="rev-filter-ae",
                persona_id="commercial_ae",
                source_type="article",
                source_id="art-src-alpha",
                source_title="Alpha Flood Story",
                status="completed",
                action_ids=["act-f-1", "act-f-2"],
            )
        )
    )
    asyncio.run(
        container.storage.save_action_review(
            ActionReviewRecord(
                id="rev-filter-actuary",
                persona_id="chief_risk_actuary",
                source_type="weekly_trend",
                source_id="ep-trend-001",
                source_title="Weekly Trends — SCS Severity",
                status="completed",
                action_ids=["act-f-3", "act-f-4"],
            )
        )
    )

    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-f-1",
            review_id="rev-filter-ae",
            persona_id="commercial_ae",
            action_type="pitch_deck",
            source_type="article",
            source_id="art-src-alpha",
            status="draft_ready",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-f-2",
            review_id="rev-filter-ae",
            persona_id="commercial_ae",
            action_type="email_draft",
            source_type="article",
            source_id="art-src-alpha",
            status="approved",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-f-3",
            review_id="rev-filter-actuary",
            persona_id="chief_risk_actuary",
            action_type="proposal_doc",
            source_type="weekly_trend",
            source_id="ep-trend-001",
            status="draft_ready",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-f-4",
            review_id="rev-filter-actuary",
            persona_id="chief_risk_actuary",
            action_type="teams_message",
            source_type="weekly_trend",
            source_id="ep-trend-001",
            status="dismissed",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-f-5",
            review_id="rev-filter-counsel",
            persona_id="regulatory_counsel",
            action_type="sharepoint_brief",
            source_type="article",
            source_id="art-src-beta",
            status="draft_ready",
        )
    )

    # Unfiltered list + global counts
    all_res = actions_client.get("/api/actions")
    assert all_res.status_code == 200
    all_body = all_res.json()
    assert all_body["total"] == 5
    # counts_by_source excludes dismissed items (act-f-4 is dismissed).
    assert all_body["counts_by_source"] == {
        "art-src-alpha": 2,
        "ep-trend-001": 1,
        "art-src-beta": 1,
    }
    assert all_body["counts_by_persona"] == {
        "commercial_ae": {"draft_ready": 1, "approved": 1, "dismissed": 0},
        "chief_risk_actuary": {"draft_ready": 1, "approved": 0, "dismissed": 1},
        "regulatory_counsel": {"draft_ready": 1, "approved": 0, "dismissed": 0},
    }

    # Filter by persona_id
    by_persona = actions_client.get(
        "/api/actions", params={"persona_id": "commercial_ae"}
    ).json()
    assert {i["id"] for i in by_persona["items"]} == {"act-f-1", "act-f-2"}
    assert [r["id"] for r in by_persona["reviews"]] == ["rev-filter-ae"]

    # Filter by source_type
    by_stype = actions_client.get(
        "/api/actions", params={"source_type": "weekly_trend"}
    ).json()
    assert {i["id"] for i in by_stype["items"]} == {"act-f-3", "act-f-4"}
    assert [r["id"] for r in by_stype["reviews"]] == ["rev-filter-actuary"]

    # Filter by source_id
    by_sid = actions_client.get(
        "/api/actions", params={"source_id": "art-src-beta"}
    ).json()
    assert [i["id"] for i in by_sid["items"]] == ["act-f-5"]

    # Filter by status
    by_status = actions_client.get(
        "/api/actions", params={"status": "dismissed"}
    ).json()
    assert [i["id"] for i in by_status["items"]] == ["act-f-4"]

    # Filter by action_type
    by_type = actions_client.get(
        "/api/actions", params={"action_type": "proposal_doc"}
    ).json()
    assert [i["id"] for i in by_type["items"]] == ["act-f-3"]

    # Combined filters
    combo = actions_client.get(
        "/api/actions",
        params={
            "persona_id": "commercial_ae",
            "source_type": "article",
            "source_id": "art-src-alpha",
            "status": "approved",
            "action_type": "email_draft",
        },
    ).json()
    assert [i["id"] for i in combo["items"]] == ["act-f-2"]


# ---------------------------------------------------------------------------
# 4. GET /api/actions/{id}
# ---------------------------------------------------------------------------


def test_get_action_detail_200_and_404(actions_client: TestClient) -> None:
    container: AppContainer = actions_client.app.state.container
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-detail-01",
            persona_id="commercial_ae",
            action_type="pitch_deck",
            title="Harborline Parametric Executive Deck",
        )
    )

    ok = actions_client.get("/api/actions/act-detail-01")
    assert ok.status_code == 200
    body = ok.json()
    assert body["id"] == "act-detail-01"
    assert body["title"] == "Harborline Parametric Executive Deck"
    assert body["artifact"]["filename"].endswith(".pptx")
    assert body["artifact"]["download_url"] == "/api/actions/act-detail-01/artifact"
    assert len(body["evidence_refs"]) == 2

    assert actions_client.get("/api/actions/act-does-not-exist").status_code == 404


# ---------------------------------------------------------------------------
# 5. PATCH /api/actions/{id} — real binary regeneration & 409 on non-draft
# ---------------------------------------------------------------------------


def test_patch_action_regenerates_pptx_docx_eml_artifacts_and_rejects_non_draft(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container

    # Seed .pptx, .docx, and .eml (with companion .pptx attached) drafts.
    deck = asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-edit-pptx",
            persona_id="commercial_ae",
            action_type="pitch_deck",
            title="Initial Harborline Deck",
        )
    )
    doc = asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-edit-docx",
            persona_id="chief_risk_actuary",
            action_type="proposal_doc",
            title="Initial Q2 Reserve Memo",
        )
    )
    mail = asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-edit-eml",
            persona_id="commercial_ae",
            action_type="email_draft",
            title="Initial Harborline Outreach",
            attached_artifact_ids=["act-edit-pptx"],
        )
    )
    assert deck.artifact and doc.artifact and mail.artifact

    # 1. PATCH pitch_deck -> new sha256 & updated text inside parsed .pptx
    old_deck_key = deck.artifact.storage_key
    new_deck_payload = _sample_payload("pitch_deck")
    new_deck_payload["deck_title"] = "Revised CrestGuard Parametric Deck 2026"
    new_deck_payload["slides"][0]["title"] = (
        "Updated Gulf Hurricane Deductible Exposure"
    )
    new_deck_payload["slides"][0]["bullets"].append(
        "Parametric attachment option calibrated to $250K per-occurrence threshold."
    )

    patch_deck = actions_client.patch(
        "/api/actions/act-edit-pptx",
        json={
            "title": "Revised CrestGuard Parametric Deck 2026",
            "payload": new_deck_payload,
        },
    )
    assert patch_deck.status_code == 200
    updated_deck = patch_deck.json()["action"]
    assert updated_deck["title"] == "Revised CrestGuard Parametric Deck 2026"
    assert updated_deck["artifact"]["sha256"] != deck.artifact.sha256

    pptx_resp = actions_client.get("/api/actions/act-edit-pptx/artifact")
    assert pptx_resp.status_code == 200
    assert (
        hashlib.sha256(pptx_resp.content).hexdigest()
        == updated_deck["artifact"]["sha256"]
    )
    assert len(pptx_resp.content) == updated_deck["artifact"]["size_bytes"]
    prs = Presentation(io.BytesIO(pptx_resp.content))
    all_slide_text = "\n".join(
        shape.text
        for slide in prs.slides
        for shape in slide.shapes
        if getattr(shape, "has_text_frame", False)
    )
    assert "Revised CrestGuard Parametric Deck 2026" in all_slide_text
    assert "Updated Gulf Hurricane Deductible Exposure" in all_slide_text
    assert "calibrated to $250K per-occurrence threshold" in all_slide_text
    if updated_deck["artifact"]["storage_key"] != old_deck_key:
        assert asyncio.run(container.storage.read_binary(old_deck_key)) is None

    # 2. PATCH proposal_doc -> new sha256 & updated text inside parsed .docx
    new_doc_payload = _sample_payload("proposal_doc")
    new_doc_payload["document_title"] = (
        "Revised Q2 Catastrophe Reserve Sensitivity Memo"
    )
    new_doc_payload["executive_summary"] = (
        "Updated executive finding: Midwest convective storm severity warrants +18% stress calibration."
    )
    patch_doc = actions_client.patch(
        "/api/actions/act-edit-docx",
        json={
            "title": "Revised Q2 Catastrophe Reserve Sensitivity Memo",
            "payload": new_doc_payload,
        },
    )
    assert patch_doc.status_code == 200
    updated_doc = patch_doc.json()["action"]
    assert updated_doc["artifact"]["sha256"] != doc.artifact.sha256

    docx_resp = actions_client.get("/api/actions/act-edit-docx/artifact")
    assert docx_resp.status_code == 200
    assert (
        hashlib.sha256(docx_resp.content).hexdigest()
        == updated_doc["artifact"]["sha256"]
    )
    parsed_doc = Document(io.BytesIO(docx_resp.content))
    doc_text = "\n".join(p.text for p in parsed_doc.paragraphs)
    assert "Revised Q2 Catastrophe Reserve Sensitivity Memo" in doc_text
    assert (
        "Midwest convective storm severity warrants +18% stress calibration" in doc_text
    )

    # 3. PATCH email_draft -> new sha256, updated RFC 5322 subject/body, companion .pptx preserved
    new_mail_payload = _sample_payload("email_draft")
    new_mail_payload["subject"] = "Updated CrestGuard Terms for Houston & Mobile Hubs"
    new_mail_payload["body_text"] = (
        "David, attached is the refreshed CrestGuard Parametric briefing incorporating your "
        "$250K attachment option and updated 10-day NOAA payout trigger schedule."
    )
    patch_mail = actions_client.patch(
        "/api/actions/act-edit-eml",
        json={
            "title": "Updated Harborline Outreach Email",
            "payload": new_mail_payload,
        },
    )
    assert patch_mail.status_code == 200
    updated_mail = patch_mail.json()["action"]
    assert updated_mail["artifact"]["sha256"] != mail.artifact.sha256

    eml_resp = actions_client.get("/api/actions/act-edit-eml/artifact")
    assert eml_resp.status_code == 200
    assert (
        hashlib.sha256(eml_resp.content).hexdigest()
        == updated_mail["artifact"]["sha256"]
    )
    parsed_eml = email.message_from_bytes(eml_resp.content, policy=email.policy.default)
    assert parsed_eml["X-Unsent"] == "1"
    assert parsed_eml["Subject"] == "Updated CrestGuard Terms for Houston & Mobile Hubs"
    plain_part = parsed_eml.get_body(preferencelist=("plain",))
    assert plain_part is not None
    assert "refreshed CrestGuard Parametric briefing" in plain_part.get_content()
    attachment_names = [att.get_filename() for att in parsed_eml.iter_attachments()]
    assert any(
        isinstance(name, str) and name.endswith(".pptx") for name in attachment_names
    )

    # 4. 409 Conflict when editing approved or dismissed actions
    assert actions_client.post("/api/actions/act-edit-pptx/approve").status_code == 200
    conflict_approved = actions_client.patch(
        "/api/actions/act-edit-pptx",
        json={"title": "Cannot Edit Approved", "payload": new_deck_payload},
    )
    assert conflict_approved.status_code == 409

    assert (
        actions_client.post(
            "/api/actions/act-edit-docx/dismiss",
            json={"reason": "Superseded by revised exhibit"},
        ).status_code
        == 200
    )
    conflict_dismissed = actions_client.patch(
        "/api/actions/act-edit-docx",
        json={"title": "Cannot Edit Dismissed", "payload": new_doc_payload},
    )
    assert conflict_dismissed.status_code == 409

    # 5. Validation & 404 checks
    assert (
        actions_client.patch(
            "/api/actions/act-edit-eml",
            json={"title": "   ", "payload": new_mail_payload},
        ).status_code
        == 422
    )
    assert (
        actions_client.patch(
            "/api/actions/act-missing",
            json={"title": "Missing", "payload": {}},
        ).status_code
        == 404
    )


# ---------------------------------------------------------------------------
# 6. POST /api/actions/{id}/approve — all 6 types, idempotency, 409 on dismissed
# ---------------------------------------------------------------------------


def test_approve_action_commits_all_six_types_idempotently_and_rejects_dismissed(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container

    # Seed all 6 action types across their natural personas.
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-app-deck",
            persona_id="commercial_ae",
            action_type="pitch_deck",
            title="Harborline Parametric Pitch Deck",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-app-email",
            persona_id="commercial_ae",
            action_type="email_draft",
            title="Harborline Follow-Up Email",
            attached_artifact_ids=["act-app-deck"],
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-app-teams",
            persona_id="commercial_ae",
            action_type="teams_message",
            title="Sales Desk Gulf Flood Alert",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-app-cal",
            persona_id="commercial_ae",
            action_type="calendar_invite",
            title="Harborline Renewal Walkthrough",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-app-doc",
            persona_id="chief_risk_actuary",
            action_type="proposal_doc",
            title="Q2 Reserve Sensitivity Memo",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-app-sp",
            persona_id="regulatory_counsel",
            action_type="sharepoint_brief",
            title="NAIC AI Governance Advisory Page",
        )
    )

    # 1. pitch_deck -> SharePoint document
    r_deck = actions_client.post("/api/actions/act-app-deck/approve")
    assert r_deck.status_code == 200
    d_body = r_deck.json()
    assert d_body["action"]["status"] == "approved"
    assert d_body["action"]["approved_at"] is not None
    sp_deck = next(
        item
        for item in d_body["workspace"]["sharepoint_items"]
        if item.get("source_action_id") == "act-app-deck"
    )
    assert sp_deck["id"] == d_body["action"]["committed_workspace_ref"]
    assert sp_deck["item_type"] == "document"
    assert sp_deck["library_id"] == "lib-proposals"
    assert sp_deck["filename"].endswith(".pptx")
    assert sp_deck["download_url"] == "/api/actions/act-app-deck/artifact"

    # 2. email_draft -> Outlook Sent with companion .pptx attachment metadata
    r_mail = actions_client.post("/api/actions/act-app-email/approve")
    assert r_mail.status_code == 200
    m_body = r_mail.json()
    sent_mail = next(
        mail
        for mail in m_body["workspace"]["outlook_emails"]
        if mail.get("source_action_id") == "act-app-email"
    )
    assert sent_mail["id"] == m_body["action"]["committed_workspace_ref"]
    assert sent_mail["folder"] == "sent"
    assert sent_mail["from_email"] == "elena.vance@crestline-ins.example"
    assert sent_mail["to"] == ["david.morales@harborline-logistics.example"]
    assert sent_mail["cc"] == ["rachel.kim@alderbirch-brokers.example"]
    assert len(sent_mail["attachments"]) == 1
    assert (
        sent_mail["attachments"][0]["download_url"]
        == "/api/actions/act-app-deck/artifact"
    )

    # 3. teams_message -> matched Teams channel
    r_teams = actions_client.post("/api/actions/act-app-teams/approve")
    assert r_teams.status_code == 200
    t_body = r_teams.json()
    sales_ch = next(
        ch
        for ch in t_body["workspace"]["teams_channels"]
        if ch["id"] == "ch-commercial-sales-desk"
    )
    posted = next(
        msg
        for msg in sales_ch["messages"]
        if msg.get("source_action_id") == "act-app-teams"
    )
    assert posted["id"] == t_body["action"]["committed_workspace_ref"]
    assert posted["author_name"] == "Elena Vance"
    assert posted["mentions"] == ["Owen Grant", "Hannah Park"]

    # 4. calendar_invite -> Outlook Calendar event
    r_cal = actions_client.post("/api/actions/act-app-cal/approve")
    assert r_cal.status_code == 200
    c_body = r_cal.json()
    cal_ev = next(
        ev
        for ev in c_body["workspace"]["calendar_events"]
        if ev.get("source_action_id") == "act-app-cal"
    )
    assert cal_ev["id"] == c_body["action"]["committed_workspace_ref"]
    assert cal_ev["status"] == "confirmed"
    assert cal_ev["location"] == "Microsoft Teams"
    assert len(cal_ev["attendees"]) == 2
    assert len(cal_ev["agenda"]) == 3

    # 5. proposal_doc -> SharePoint document in chief_risk_actuary's workspace
    r_doc = actions_client.post("/api/actions/act-app-doc/approve")
    assert r_doc.status_code == 200
    doc_body = r_doc.json()
    sp_doc = next(
        item
        for item in doc_body["workspace"]["sharepoint_items"]
        if item.get("source_action_id") == "act-app-doc"
    )
    assert sp_doc["id"] == doc_body["action"]["committed_workspace_ref"]
    assert sp_doc["item_type"] == "document"
    assert sp_doc["library_id"] == "lib-reserves-pricing"
    assert sp_doc["filename"].endswith(".docx")

    # 6. sharepoint_brief -> SharePoint page in regulatory_counsel's workspace
    r_sp = actions_client.post("/api/actions/act-app-sp/approve")
    assert r_sp.status_code == 200
    sp_body = r_sp.json()
    sp_page = next(
        item
        for item in sp_body["workspace"]["sharepoint_items"]
        if item.get("source_action_id") == "act-app-sp"
    )
    assert sp_page["id"] == sp_body["action"]["committed_workspace_ref"]
    assert sp_page["item_type"] == "page"
    assert sp_page["library_id"] == "lib-regulatory-advisories"
    assert sp_page["filename"].endswith(".html")

    # Idempotency: repeat approve on every committed action must NOT duplicate workspace items.
    ae_ws_before = actions_client.get("/api/personas/commercial_ae/workspace").json()
    for aid, orig_ref in (
        ("act-app-deck", d_body["action"]["committed_workspace_ref"]),
        ("act-app-email", m_body["action"]["committed_workspace_ref"]),
        ("act-app-teams", t_body["action"]["committed_workspace_ref"]),
        ("act-app-cal", c_body["action"]["committed_workspace_ref"]),
    ):
        repeat = actions_client.post(f"/api/actions/{aid}/approve")
        assert repeat.status_code == 200
        assert repeat.json()["action"]["committed_workspace_ref"] == orig_ref
        assert "already approved" in repeat.json()["message"]

    ae_ws_after = actions_client.get("/api/personas/commercial_ae/workspace").json()
    assert len(ae_ws_after["outlook_emails"]) == len(ae_ws_before["outlook_emails"])
    assert len(ae_ws_after["calendar_events"]) == len(ae_ws_before["calendar_events"])
    assert len(ae_ws_after["sharepoint_items"]) == len(ae_ws_before["sharepoint_items"])
    assert sum(len(ch["messages"]) for ch in ae_ws_after["teams_channels"]) == sum(
        len(ch["messages"]) for ch in ae_ws_before["teams_channels"]
    )

    # 409 Conflict when approving a dismissed action
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-app-dismissed",
            persona_id="commercial_ae",
            action_type="email_draft",
            status="dismissed",
        )
    )
    assert (
        actions_client.post("/api/actions/act-app-dismissed/approve").status_code == 409
    )
    assert actions_client.post("/api/actions/act-unknown/approve").status_code == 404


# ---------------------------------------------------------------------------
# 7. POST /api/actions/{id}/dismiss
# ---------------------------------------------------------------------------


def test_dismiss_action_records_reason_and_conflicts_on_approved(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-dis-draft",
            persona_id="chief_risk_actuary",
            action_type="proposal_doc",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-dis-approved",
            persona_id="commercial_ae",
            action_type="teams_message",
            status="approved",
        )
    )

    res = actions_client.post(
        "/api/actions/act-dis-draft/dismiss",
        json={"reason": "Already addressed during Q2 reserve committee review."},
    )
    assert res.status_code == 200
    body = res.json()["action"]
    assert body["status"] == "dismissed"
    assert body["dismissed_at"] is not None
    assert (
        body["dismiss_reason"]
        == "Already addressed during Q2 reserve committee review."
    )

    # Repeat dismiss is idempotent and preserves dismissed status.
    repeat = actions_client.post("/api/actions/act-dis-draft/dismiss")
    assert repeat.status_code == 200
    assert repeat.json()["action"]["status"] == "dismissed"

    # 409 Conflict on already-approved action; 404 on unknown action.
    assert (
        actions_client.post(
            "/api/actions/act-dis-approved/dismiss",
            json={"reason": "Too late"},
        ).status_code
        == 409
    )
    assert actions_client.post("/api/actions/act-missing/dismiss").status_code == 404


# ---------------------------------------------------------------------------
# 8. GET /api/actions/{id}/artifact — binary downloads & security headers
# ---------------------------------------------------------------------------


def test_download_action_artifact_all_formats_and_security_headers(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container

    specs: list[tuple[str, PersonaId, ActionType, str, str]] = [
        ("act-dl-pptx", "commercial_ae", "pitch_deck", ".pptx", CONTENT_TYPE_PPTX),
        (
            "act-dl-docx",
            "chief_risk_actuary",
            "proposal_doc",
            ".docx",
            CONTENT_TYPE_DOCX,
        ),
        ("act-dl-ics", "commercial_ae", "calendar_invite", ".ics", "text/calendar"),
        ("act-dl-eml", "commercial_ae", "email_draft", ".eml", CONTENT_TYPE_EML),
        ("act-dl-md", "commercial_ae", "teams_message", ".md", "text/markdown"),
        ("act-dl-html", "regulatory_counsel", "sharepoint_brief", ".html", "text/html"),
    ]
    for aid, pid, atype, _ext, _mime in specs:
        asyncio.run(
            _seed_action_item(
                container.storage,
                action_id=aid,
                persona_id=pid,
                action_type=atype,
            )
        )

    for aid, _pid, atype, ext, expected_mime in specs:
        resp = actions_client.get(f"/api/actions/{aid}/artifact")
        assert resp.status_code == 200, f"Download failed for {atype}"
        assert resp.headers["x-content-type-options"] == "nosniff"
        disposition = resp.headers["content-disposition"]
        assert disposition.startswith('attachment; filename="')
        assert disposition.endswith(f'{ext}"')
        assert resp.headers["content-type"].startswith(expected_mime)
        assert len(resp.content) > 0

        if atype == "sharepoint_brief":
            assert (
                resp.headers.get("content-security-policy")
                == "default-src 'none'; style-src 'unsafe-inline'; sandbox"
            )
            html_text = resp.content.decode("utf-8")
            assert "<!DOCTYPE html>" in html_text
            assert "<script" not in html_text.lower()
        else:
            assert "content-security-policy" not in resp.headers

        if atype == "pitch_deck":
            prs = Presentation(io.BytesIO(resp.content))
            assert len(prs.slides) >= 4
        elif atype == "proposal_doc":
            doc = Document(io.BytesIO(resp.content))
            assert any("Treaty Attachment" in p.text for p in doc.paragraphs)
        elif atype == "calendar_invite":
            ics = resp.content.decode("utf-8")
            assert "BEGIN:VCALENDAR" in ics
            assert "BEGIN:VEVENT" in ics
            assert "END:VCALENDAR" in ics
        elif atype == "email_draft":
            msg = email.message_from_bytes(resp.content, policy=email.policy.default)
            assert msg["X-Unsent"] == "1"
            assert msg["Subject"]
        elif atype == "teams_message":
            md = resp.content.decode("utf-8")
            assert "#commercial-sales-desk" in md

    # Sanitization check: unsafe characters and path traversal in stored filename are stripped.
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-dl-unsafe",
            persona_id="regulatory_counsel",
            action_type="sharepoint_brief",
            override_filename='../../evil;name"bad.html',
        )
    )
    unsafe_resp = actions_client.get("/api/actions/act-dl-unsafe/artifact")
    assert unsafe_resp.status_code == 200
    disp = unsafe_resp.headers["content-disposition"]
    assert disp.startswith('attachment; filename="')
    assert ".." not in disp
    assert "/" not in disp
    assert ";" not in disp.split('filename="', 1)[1]
    assert (
        unsafe_resp.headers["content-security-policy"]
        == "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    )

    # Action with no artifact or missing action returns 404.
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-dl-none",
            persona_id="commercial_ae",
            action_type="teams_message",
            materialize=False,
        )
    )
    assert actions_client.get("/api/actions/act-dl-none/artifact").status_code == 404
    assert actions_client.get("/api/actions/act-dl-missing/artifact").status_code == 404


# ---------------------------------------------------------------------------
# 9. POST /api/actions/review & POST /api/workflows/action_agent/run (local & hosted)
# ---------------------------------------------------------------------------


def test_action_review_and_workflow_run_local_dispatch(
    actions_client: TestClient,
) -> None:
    # 1. Trigger targeted offline ActionAgent review via POST /api/actions/review.
    review_res = actions_client.post(
        "/api/actions/review",
        json={
            "persona_id": "commercial_ae",
            "source_type": "article",
            "source_id": "art-gulf-flood-deductibles-2026",
            "force": True,
            "max_items": 1,
        },
    )
    assert review_res.status_code == 200
    run_body = review_res.json()
    assert run_body["workflow"] == "action_agent"
    assert run_body["status"] == "succeeded"
    assert run_body["artifacts_created"] >= 3

    # Verify actions persisted and companion .pptx auto-attached to .eml.
    listed = actions_client.get(
        "/api/actions",
        params={
            "persona_id": "commercial_ae",
            "source_id": "art-gulf-flood-deductibles-2026",
        },
    ).json()
    types = {item["action_type"] for item in listed["items"]}
    assert {"pitch_deck", "email_draft", "calendar_invite"}.issubset(types)

    eml_item = next(
        item for item in listed["items"] if item["action_type"] == "email_draft"
    )
    deck_item = next(
        item for item in listed["items"] if item["action_type"] == "pitch_deck"
    )
    assert deck_item["id"] in eml_item["artifact"]["attached_artifact_ids"]

    dl_eml = actions_client.get(f"/api/actions/{eml_item['id']}/artifact")
    assert dl_eml.status_code == 200
    parsed_eml = email.message_from_bytes(dl_eml.content, policy=email.policy.default)
    assert any(
        (att.get_filename() or "").endswith(".pptx")
        for att in parsed_eml.iter_attachments()
    )

    # 2. Trigger via POST /api/workflows/action_agent/run for another persona.
    wf_res = actions_client.post(
        "/api/workflows/action_agent/run",
        json={
            "persona_id": "chief_risk_actuary",
            "source_type": "article",
            "source_id": "art-gulf-flood-deductibles-2026",
            "force": True,
            "max_items": 1,
        },
    )
    assert wf_res.status_code == 200
    wf_body = wf_res.json()
    assert wf_body["workflow"] == "action_agent"
    assert wf_body["status"] == "succeeded"
    assert wf_body["artifacts_created"] >= 1

    actuary_actions = actions_client.get(
        "/api/actions", params={"persona_id": "chief_risk_actuary"}
    ).json()["items"]
    assert any(a["action_type"] == "proposal_doc" for a in actuary_actions)


def test_action_agent_local_dispatch_stays_strictly_offline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Confirm dispatcher never passes web_search_client into run_action_agent."""
    data_dir = tmp_path / "offline-isolation"
    settings = Settings(
        storage_mode="local",
        local_data_dir=str(data_dir),
        workflow_backend="local",
        auth_mode="local-cli",
        foundry_openai_endpoint="https://example-foundry.openai.azure.com",
        foundry_services_endpoint="https://example-foundry.services.ai.azure.com",
        allow_direct_internet=False,
    )
    storage = LocalFileStorageRepository(data_dir, settings=settings)
    asyncio.run(storage.ensure_seeded())

    captured: dict[str, Any] = {}

    async def _spy_action_agent(
        cfg: Settings,
        repo: LocalFileStorageRepository,
        *,
        persona_id: str | None = None,
        source_type: str | None = None,
        source_id: str | None = None,
        force: bool = False,
        max_items: int | None = None,
        llm: Any = None,
        decision_client: Any = None,
        **extra: Any,
    ) -> WorkflowRun:
        captured.update(
            {
                "persona_id": persona_id,
                "source_type": source_type,
                "source_id": source_id,
                "force": force,
                "max_items": max_items,
                "extra_keys": sorted(extra.keys()),
            }
        )
        return WorkflowRun(
            id="run-action-spy-01",
            workflow="action_agent",
            status="succeeded",
            started_at="2026-12-14T10:00:00Z",
            completed_at="2026-12-14T10:00:02Z",
            revisions=0,
            summary="Offline spy run.",
            artifacts_created=0,
            details={},
        )

    import app.deps as deps_mod

    monkeypatch.setattr(deps_mod, "run_action_agent", _spy_action_agent)

    container = create_container(
        settings=settings,
        storage=storage,
        web_search_client=WebSearchClient(
            settings, responses_client=_FakeOpenAIClient()
        ),
    )
    app = create_app(settings=settings, container=container)
    with TestClient(app) as api_client:
        res = api_client.post(
            "/api/workflows/action_agent/run",
            json={"persona_id": "all", "force": True, "max_items": 2},
        )
        assert res.status_code == 200
        assert captured["persona_id"] is None
        assert captured["force"] is True
        assert captured["max_items"] == 2
        assert "web_search_client" not in captured["extra_keys"]


def test_action_review_and_workflow_run_hosted_dispatch(tmp_path: Path) -> None:
    data_dir = tmp_path / "hosted-actions"
    settings = Settings(
        storage_mode="local",
        local_data_dir=str(data_dir),
        workflow_backend="hosted",
        auth_mode="local-cli",
        foundry_openai_endpoint="https://example-foundry.openai.azure.com",
        foundry_services_endpoint="https://example-foundry.services.ai.azure.com",
        foundry_project_endpoint="https://example-foundry.services.ai.azure.com/api/projects/example-project",
        allow_direct_internet=False,
    )
    storage = LocalFileStorageRepository(data_dir, settings=settings)
    asyncio.run(storage.ensure_seeded())

    captured_calls: list[tuple[str, dict[str, Any]]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_calls.append((str(request.url), body))
        idx = len(captured_calls)
        return httpx.Response(
            200,
            json={
                "id": f"run-hosted-action-{idx}",
                "workflow": "action_agent",
                "status": "succeeded",
                "started_at": "2026-12-14T11:00:00Z",
                "completed_at": "2026-12-14T11:00:04Z",
                "revisions": 0,
                "summary": f"Hosted action review #{idx} succeeded.",
                "artifacts_created": 2,
                "details": {"backend": "hosted"},
            },
        )

    async def _fake_token(_scope: str) -> str:
        return "synthetic-test-token"

    hosted_client = HostedAgentClient(
        settings,
        transport=httpx.MockTransport(_handler),
        token_provider=_fake_token,
    )
    container = create_container(
        settings=settings,
        storage=storage,
        hosted_client=hosted_client,
    )
    app = create_app(settings=settings, container=container)
    with TestClient(app) as hosted_api:
        # 1. POST /api/actions/review forwards explicit persona/source filters.
        r1 = hosted_api.post(
            "/api/actions/review",
            json={
                "persona_id": "regulatory_counsel",
                "source_type": "article",
                "source_id": "art-naic-001",
                "force": True,
                "max_items": 1,
            },
        )
        assert r1.status_code == 200
        assert r1.json()["id"] == "run-hosted-action-1"
        assert r1.json()["workflow"] == "action_agent"

        # 2. POST /api/workflows/action_agent/run normalizes persona_id="all" to omitted.
        r2 = hosted_api.post(
            "/api/workflows/action_agent/run",
            json={
                "persona_id": "all",
                "source_type": "weekly_trend",
                "source_id": "ep-weekly-001",
                "force": True,
                "max_items": 3,
            },
        )
        assert r2.status_code == 200
        assert r2.json()["id"] == "run-hosted-action-2"

    assert len(captured_calls) == 2
    assert settings.hosted_action_agent in captured_calls[0][0]
    assert captured_calls[0][1] == {
        "workflow": "action_agent",
        "persona_id": "regulatory_counsel",
        "source_type": "article",
        "source_id": "art-naic-001",
        "force": True,
        "max_items": 1,
    }
    assert settings.hosted_action_agent in captured_calls[1][0]
    assert captured_calls[1][1] == {
        "workflow": "action_agent",
        "source_type": "weekly_trend",
        "source_id": "ep-weekly-001",
        "force": True,
        "max_items": 3,
    }


# ---------------------------------------------------------------------------
# 10. POST /api/actions/reviews/{id}/requeue & quarantine notification ack
# ---------------------------------------------------------------------------


def test_requeue_quarantined_action_review_acknowledges_notification(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container
    now_dt = datetime.now(UTC)

    quarantined_direct = ActionReviewRecord(
        id="rev-quar-direct-01",
        persona_id="commercial_ae",
        source_type="article",
        source_id="art-gulf-flood-deductibles-2026",
        source_title="Gulf Commercial Flood Deductibles Tighten Ahead of Q3 Renewals",
        status="quarantined",
        attempt_count=3,
        last_error="Decision-1.1 rejected 3 consecutive drafts.",
        next_retry_after=now_dt + timedelta(minutes=60),
        quarantined_at=now_dt,
        quarantine_reason="Exceeded max action review attempts",
    )
    quarantined_details = ActionReviewRecord(
        id="rev-quar-details-02",
        persona_id="chief_risk_actuary",
        source_type="weekly_trend",
        source_id="ep-trend-02",
        source_title="Weekly Trends to Watch",
        status="quarantined",
        attempt_count=3,
        last_error="Schema failure across 3 attempts.",
        quarantined_at=now_dt,
        quarantine_reason="Exceeded max action review attempts",
    )
    asyncio.run(container.storage.save_action_review(quarantined_direct))
    asyncio.run(container.storage.save_action_review(quarantined_details))

    notif_direct = UserNotification(
        id="notif-act-quar-01",
        kind="action_review_quarantined",
        severity="warning",
        agent_name="action_agent",
        title="Action review quarantined",
        message="Commercial AE review was quarantined after 3 failures.",
        action_review_id="rev-quar-direct-01",
    )
    notif_via_details = UserNotification(
        id="notif-act-quar-02",
        kind="action_review_quarantined",
        severity="warning",
        agent_name="action_agent",
        title="Action review quarantined (details match)",
        message="Actuary review was quarantined after 3 failures.",
        details={"action_review_id": "rev-quar-details-02"},
    )
    notif_unrelated = UserNotification(
        id="notif-unrelated-dev-01",
        kind="development_quarantined",
        severity="warning",
        agent_name="research_author",
        title="Unrelated development quarantine",
        message="Should remain unacknowledged when requeuing action reviews.",
        development_id="dev-other-01",
    )
    for notif in (notif_direct, notif_via_details, notif_unrelated):
        asyncio.run(container.storage.save_notification(notif))

    # Before requeue: status reports 2 quarantined action reviews.
    before_status = actions_client.get("/api/status").json()
    assert before_status["counts"]["action_reviews_quarantined"] == 2

    # Requeue both reviews.
    req1 = actions_client.post("/api/actions/reviews/rev-quar-direct-01/requeue")
    assert req1.status_code == 200
    r1_review = req1.json()["review"]
    assert r1_review["id"] == "rev-quar-direct-01"
    assert r1_review["status"] == "failed"
    assert r1_review["attempt_count"] == 0
    assert r1_review["last_error"] is None
    assert r1_review["next_retry_after"] is None
    assert r1_review["quarantined_at"] is None
    assert r1_review["quarantine_reason"] is None

    req2 = actions_client.post("/api/actions/reviews/rev-quar-details-02/requeue")
    assert req2.status_code == 200
    assert req2.json()["review"]["status"] == "failed"
    assert req2.json()["review"]["attempt_count"] == 0

    # Both action_review_quarantined notifications were acknowledged; unrelated stays open.
    notifs = actions_client.get(
        "/api/notifications", params={"include_acknowledged": True}
    ).json()
    by_nid = {n["id"]: n for n in notifs["notifications"]}
    assert by_nid["notif-act-quar-01"]["acknowledged"] is True
    assert by_nid["notif-act-quar-02"]["acknowledged"] is True
    assert by_nid["notif-unrelated-dev-01"]["acknowledged"] is False
    assert notifs["unacknowledged_count"] == 1

    # Status reflects 0 quarantined reviews after requeue.
    after_status = actions_client.get("/api/status").json()
    assert after_status["counts"]["action_reviews_quarantined"] == 0

    # Unknown review ID returns 404.
    assert (
        actions_client.post("/api/actions/reviews/rev-nonexistent/requeue").status_code
        == 404
    )


# ---------------------------------------------------------------------------
# 11. POST /api/feedback with target_type="action" -> routes to action_agent
# ---------------------------------------------------------------------------


def test_feedback_target_type_action_routes_to_action_agent(
    actions_client: TestClient,
) -> None:
    res = actions_client.post(
        "/api/feedback",
        json={
            "message": "Always quantify combined-ratio sensitivity when drafting executive pitch decks.",
            "target_type": "action",
            "target_id": "act-deck-001",
            "target_label": "Harborline Parametric Pitch Deck",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["target_type"] == "action"
    assert body["target_id"] == "act-deck-001"
    assert body["included"] is True
    assert body["status"] == "included"
    assert body["routed_agents"] == ["action_agent"]
    assert body["assessment_paragraph"]

    # Confirm the active addendum was persisted under action_agent.
    addendums = actions_client.get(
        "/api/addendums", params={"active_only": True}
    ).json()["agents"]
    assert "action_agent" in addendums
    assert any(
        "combined-ratio sensitivity" in rule["rule_text"].lower()
        for rule in addendums["action_agent"]
    )

    # Also verify workflow endpoint accepts target_type="action".
    wf_fb = actions_client.post(
        "/api/workflows/feedback_provider/run",
        json={
            "message": "Include broker CC contacts when preparing renewal email drafts.",
            "target_type": "action",
            "target_id": "act-email-001",
            "target_label": "Renewal Email Draft",
        },
    )
    assert wf_fb.status_code == 200
    assert wf_fb.json()["workflow"] == "feedback_provider"
    assert wf_fb.json()["status"] == "succeeded"


# ---------------------------------------------------------------------------
# 12. GET /api/status — action_agent schedule, hosted agent, and live counts
# ---------------------------------------------------------------------------


def test_status_exposes_action_agent_schedule_hosted_name_and_counts(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container

    initial = actions_client.get("/api/status")
    assert initial.status_code == 200
    body = initial.json()

    # Schedule & hosted agent wiring
    sched = body["schedules"]["action_agent"]
    assert sched["cron"] == "*/5 * * * *"
    assert sched["timezone"] == "UTC"
    assert "outside-in-action-agent-routine" in sched["label"]
    assert (
        body["integrations"]["hosted_agents"]["action_agent"]
        == container.settings.hosted_action_agent
    )
    assert (
        body["integrations"]["hosted_agents"]["action_agent"]
        == "outside-in-action-agent"
    )

    # Initial zero counts
    assert body["counts"]["actions_draft_ready"] == 0
    assert body["counts"]["actions_approved"] == 0
    assert body["counts"]["action_reviews_quarantined"] == 0
    assert body["system_health"]["actions_draft_ready"] == 0
    assert body["system_health"]["actions_approved"] == 0
    assert body["system_health"]["action_reviews_quarantined"] == 0

    # Seed 2 drafts, approve 1, and quarantine 1 review -> confirm counts update live.
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-st-01",
            persona_id="commercial_ae",
            action_type="pitch_deck",
        )
    )
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-st-02",
            persona_id="chief_risk_actuary",
            action_type="proposal_doc",
        )
    )
    assert actions_client.post("/api/actions/act-st-01/approve").status_code == 200
    asyncio.run(
        container.storage.save_action_review(
            ActionReviewRecord(
                id="rev-st-quar-01",
                persona_id="regulatory_counsel",
                source_type="article",
                source_id="art-gulf-flood-deductibles-2026",
                status="quarantined",
                attempt_count=3,
                quarantined_at=datetime.now(UTC),
                quarantine_reason="Max retries reached",
            )
        )
    )

    updated = actions_client.get("/api/status").json()
    assert updated["counts"]["actions_draft_ready"] == 1
    assert updated["counts"]["actions_approved"] == 1
    assert updated["counts"]["action_reviews_quarantined"] == 1
    assert updated["system_health"]["actions_draft_ready"] == 1
    assert updated["system_health"]["actions_approved"] == 1
    assert updated["system_health"]["action_reviews_quarantined"] == 1


# ---------------------------------------------------------------------------
# 13. Regression Tests — Email/Teams Body Composition, Companion .eml Sync,
#     Workflow Persona Validation, and Concurrent Dismiss/Approve Race Guard
# ---------------------------------------------------------------------------


def test_approve_email_draft_commits_full_composed_body_to_outlook_sent(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container
    email_payload = _sample_payload("email_draft")
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-reg-email-body",
            persona_id="commercial_ae",
            action_type="email_draft",
            title="Harborline Full Email Composition",
            payload=email_payload,
        )
    )

    resp = actions_client.post("/api/actions/act-reg-email-body/approve")
    assert resp.status_code == 200
    body = resp.json()
    sent_mail = next(
        mail
        for mail in body["workspace"]["outlook_emails"]
        if mail.get("source_action_id") == "act-reg-email-body"
    )
    assert sent_mail["folder"] == "sent"
    committed_text = sent_mail["body"]

    greeting = email_payload["greeting"]
    body_text = email_payload["body_text"]
    kp_1, kp_2 = email_payload["key_points"]
    cta = email_payload["call_to_action"]

    assert greeting in committed_text
    assert body_text in committed_text
    assert f"- {kp_1}" in committed_text
    assert f"- {kp_2}" in committed_text
    assert cta in committed_text
    assert (
        committed_text.index(greeting)
        < committed_text.index(body_text)
        < committed_text.index(f"- {kp_1}")
        < committed_text.index(cta)
    )


def test_approve_teams_message_appends_bullets_and_cta_without_duplicating_embedded_bullets(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container

    # 1. Non-empty body_markdown with separate bullets and call_to_action.
    teams_payload = {
        **_sample_payload("teams_message"),
        "bullets": [
            "Excess property carriers hold 3%-5% named-storm deductibles across Gulf hubs.",
            "Harborline geocoded SOVs qualify for 48-hour indicative CrestGuard terms.",
        ],
        "call_to_action": "Confirm underwriting sign-off before Wednesday 15:00 UTC.",
    }
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-reg-teams-full",
            persona_id="commercial_ae",
            action_type="teams_message",
            title="Sales Desk Full Teams Card",
            payload=teams_payload,
        )
    )

    resp = actions_client.post("/api/actions/act-reg-teams-full/approve")
    assert resp.status_code == 200
    sales_ch = next(
        ch
        for ch in resp.json()["workspace"]["teams_channels"]
        if ch["id"] == "ch-commercial-sales-desk"
    )
    posted = next(
        msg
        for msg in sales_ch["messages"]
        if msg.get("source_action_id") == "act-reg-teams-full"
    )
    committed_md = posted["body_markdown"]
    assert teams_payload["body_markdown"] in committed_md
    assert (
        "- Excess property carriers hold 3%-5% named-storm deductibles across Gulf hubs."
        in committed_md
    )
    assert (
        "- Harborline geocoded SOVs qualify for 48-hour indicative CrestGuard terms."
        in committed_md
    )
    assert "Confirm underwriting sign-off before Wednesday 15:00 UTC." in committed_md

    # 2. Bullet already embedded in body_markdown must not be duplicated, while
    #    any unembedded bullet and call_to_action are still appended.
    embedded_bullet = "NOAA gauge triggers settle within 10 business days."
    extra_bullet = "Bundle $10M CyberShield Excess Layer for 7% control credit."
    dedup_payload = {
        **_sample_payload("teams_message"),
        "body_markdown": f"Quick desk update:\n\n- {embedded_bullet}",
        "bullets": [embedded_bullet, extra_bullet],
        "call_to_action": "Reply in thread with pricing approval.",
    }
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-reg-teams-dedup",
            persona_id="commercial_ae",
            action_type="teams_message",
            title="Sales Desk Deduped Teams Card",
            payload=dedup_payload,
        )
    )
    dedup_resp = actions_client.post("/api/actions/act-reg-teams-dedup/approve")
    assert dedup_resp.status_code == 200
    dedup_ch = next(
        ch
        for ch in dedup_resp.json()["workspace"]["teams_channels"]
        if ch["id"] == "ch-commercial-sales-desk"
    )
    dedup_msg = next(
        msg
        for msg in dedup_ch["messages"]
        if msg.get("source_action_id") == "act-reg-teams-dedup"
    )
    assert dedup_msg["body_markdown"].count(embedded_bullet) == 1
    assert f"- {extra_bullet}" in dedup_msg["body_markdown"]
    assert "Reply in thread with pricing approval." in dedup_msg["body_markdown"]


def test_patch_companion_deck_or_proposal_regenerates_draft_email_eml_attachment(
    actions_client: TestClient,
) -> None:
    container: AppContainer = actions_client.app.state.container

    # Seed pitch_deck + draft_ready companion email + approved companion email.
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-sync-deck",
            persona_id="commercial_ae",
            action_type="pitch_deck",
            title="Initial Parametric Deck",
        )
    )
    draft_mail_before = asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-sync-email-draft",
            persona_id="commercial_ae",
            action_type="email_draft",
            title="Harborline Companion Outreach",
            attached_artifact_ids=["act-sync-deck"],
        )
    )
    approved_mail_before = asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-sync-email-approved",
            persona_id="commercial_ae",
            action_type="email_draft",
            title="Already Sent Companion Outreach",
            status="approved",
            attached_artifact_ids=["act-sync-deck"],
        )
    )
    assert draft_mail_before.artifact is not None
    assert approved_mail_before.artifact is not None

    # PATCH only the pitch_deck with a brand-new slide bullet.
    new_bullet = "Revised $175K parametric wind trigger approved for Mobile port hub."
    patched_deck_payload = _sample_payload("pitch_deck")
    patched_deck_payload["deck_title"] = "Updated Parametric Deck v2"
    patched_deck_payload["slides"][0]["bullets"].append(new_bullet)

    patch_resp = actions_client.patch(
        "/api/actions/act-sync-deck",
        json={
            "title": "Updated Parametric Deck v2",
            "payload": patched_deck_payload,
        },
    )
    assert patch_resp.status_code == 200

    # Companion draft_ready email's ArtifactRef and .eml MIME attachment must be refreshed!
    mail_after = actions_client.get("/api/actions/act-sync-email-draft").json()
    assert mail_after["artifact"]["sha256"] != draft_mail_before.artifact.sha256

    eml_resp = actions_client.get("/api/actions/act-sync-email-draft/artifact")
    assert eml_resp.status_code == 200
    assert (
        hashlib.sha256(eml_resp.content).hexdigest() == mail_after["artifact"]["sha256"]
    )
    assert len(eml_resp.content) == mail_after["artifact"]["size_bytes"]

    parsed_eml = email.message_from_bytes(eml_resp.content, policy=email.policy.default)
    pptx_attachments = [
        att
        for att in parsed_eml.iter_attachments()
        if (att.get_filename() or "").endswith(".pptx")
    ]
    assert len(pptx_attachments) == 1
    pptx_bytes = pptx_attachments[0].get_payload(decode=True)
    assert isinstance(pptx_bytes, bytes)

    prs = Presentation(io.BytesIO(pptx_bytes))
    slide_text = "\n".join(
        shape.text
        for slide in prs.slides
        for shape in slide.shapes
        if getattr(shape, "has_text_frame", False)
    )
    assert "Updated Parametric Deck v2" in slide_text
    assert new_bullet in slide_text

    # Already-approved companion email must remain completely untouched.
    approved_mail_after = actions_client.get(
        "/api/actions/act-sync-email-approved"
    ).json()
    assert (
        approved_mail_after["artifact"]["sha256"]
        == approved_mail_before.artifact.sha256
    )

    # Also verify proposal_doc PATCH refreshes its companion draft_ready email's .docx attachment.
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-sync-doc",
            persona_id="chief_risk_actuary",
            action_type="proposal_doc",
            title="Initial Reserve Memo",
        )
    )
    doc_mail_before = asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-sync-doc-email",
            persona_id="chief_risk_actuary",
            action_type="email_draft",
            title="Actuarial Committee Cover Email",
            attached_artifact_ids=["act-sync-doc"],
        )
    )
    assert doc_mail_before.artifact is not None

    patched_doc_payload = _sample_payload("proposal_doc")
    patched_doc_payload["executive_summary"] = (
        "Refreshed Q2 catastrophe IBNR stress factor calibrated to +22% severity."
    )
    assert (
        actions_client.patch(
            "/api/actions/act-sync-doc",
            json={
                "title": "Refreshed Q2 Reserve Memo",
                "payload": patched_doc_payload,
            },
        ).status_code
        == 200
    )

    doc_mail_after = actions_client.get("/api/actions/act-sync-doc-email").json()
    assert doc_mail_after["artifact"]["sha256"] != doc_mail_before.artifact.sha256
    doc_eml_resp = actions_client.get("/api/actions/act-sync-doc-email/artifact")
    assert doc_eml_resp.status_code == 200
    parsed_doc_eml = email.message_from_bytes(
        doc_eml_resp.content, policy=email.policy.default
    )
    docx_attachments = [
        att
        for att in parsed_doc_eml.iter_attachments()
        if (att.get_filename() or "").endswith(".docx")
    ]
    assert len(docx_attachments) == 1
    docx_bytes = docx_attachments[0].get_payload(decode=True)
    assert isinstance(docx_bytes, bytes)
    parsed_docx = Document(io.BytesIO(docx_bytes))
    docx_text = "\n".join(p.text for p in parsed_docx.paragraphs)
    assert "+22% severity" in docx_text


def test_workflow_run_action_agent_rejects_invalid_persona_id_with_422(
    actions_client: TestClient,
) -> None:
    res = actions_client.post(
        "/api/workflows/action_agent/run",
        json={"persona_id": "invalid_role"},
    )
    assert res.status_code == 422


def test_approve_action_concurrent_dismiss_returns_409_and_leaves_workspace_untouched(
    actions_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container: AppContainer = actions_client.app.state.container

    # 1. Direct approve of an already-dismissed action returns 409 and leaves workspace untouched.
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-race-already-dismissed",
            persona_id="commercial_ae",
            action_type="email_draft",
            status="dismissed",
        )
    )
    ws_before_direct = actions_client.get(
        "/api/personas/commercial_ae/workspace"
    ).json()
    direct_res = actions_client.post("/api/actions/act-race-already-dismissed/approve")
    assert direct_res.status_code == 409
    ws_after_direct = actions_client.get("/api/personas/commercial_ae/workspace").json()
    assert len(ws_after_direct["outlook_emails"]) == len(
        ws_before_direct["outlook_emails"]
    )
    assert not any(
        m.get("source_action_id") == "act-race-already-dismissed"
        for m in ws_after_direct["outlook_emails"]
    )

    # 2. Simulated concurrent race: action is draft_ready when approve starts, then gets
    #    dismissed in storage right before approve's atomic claim runs.
    asyncio.run(
        _seed_action_item(
            container.storage,
            action_id="act-race-concurrent",
            persona_id="commercial_ae",
            action_type="email_draft",
            title="Concurrent Race Email",
        )
    )
    ws_before_race = actions_client.get("/api/personas/commercial_ae/workspace").json()
    workspace_update_calls = 0

    orig_get_persona = container.storage.get_persona
    orig_update_workspace = container.storage.update_persona_workspace
    race_injected = False

    async def _get_persona_with_concurrent_dismiss(persona_id: str) -> Any:
        nonlocal race_injected
        persona = await orig_get_persona(persona_id)
        if not race_injected and persona_id == "commercial_ae":
            race_injected = True
            await container.storage.update_action_item(
                "act-race-concurrent",
                lambda current: current.model_copy(
                    update={
                        "status": "dismissed",
                        "dismissed_at": "2026-12-14T18:30:00Z",
                        "dismiss_reason": "Dismissed concurrently by another session",
                    }
                ),
            )
        return persona

    async def _spy_update_workspace(persona_id: str, mutator: Any) -> Any:
        nonlocal workspace_update_calls
        workspace_update_calls += 1
        return await orig_update_workspace(persona_id, mutator)

    monkeypatch.setattr(
        container.storage, "get_persona", _get_persona_with_concurrent_dismiss
    )
    monkeypatch.setattr(
        container.storage, "update_persona_workspace", _spy_update_workspace
    )

    race_res = actions_client.post("/api/actions/act-race-concurrent/approve")
    assert race_res.status_code == 409
    assert race_injected is True
    assert workspace_update_calls == 0

    # Action must remain dismissed (never flipped to approved) and workspace untouched.
    persisted = actions_client.get("/api/actions/act-race-concurrent").json()
    assert persisted["status"] == "dismissed"
    assert persisted["dismiss_reason"] == "Dismissed concurrently by another session"
    assert persisted["approved_at"] is None
    assert persisted["committed_workspace_ref"] is None

    ws_after_race = actions_client.get("/api/personas/commercial_ae/workspace").json()
    assert len(ws_after_race["outlook_emails"]) == len(ws_before_race["outlook_emails"])
    assert not any(
        m.get("source_action_id") == "act-race-concurrent"
        for m in ws_after_race["outlook_emails"]
    )
