"""Unit tests for the deterministic Persona Action Agent pre-eval validator."""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import BaseModel

from outside_in_agents.eval import DraftArtifactRef
from outside_in_agents.helpers.action_validator import (
    FORBIDDEN_META_PATTERNS,
    VALID_ACTION_TYPES,
    build_action_pre_eval_validator,
    validate_action_draft,
)
from outside_in_agents.helpers.models import EvaluationResult

REFERENCE_NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)  # Tuesday 09:00 UTC
VALID_EVIDENCE_IDS = {"ev-nfip-01", "ev-naic-02", "ev-convective-03"}


def _make_workspace() -> dict[str, Any]:
    """Build a realistic Crestline Specialty Insurance persona M365 workspace fixture."""
    return {
        "persona_id": "commercial_ae",
        "contacts": [
            {"name": "Jordan Patel", "email": "cfo@harborline-logistics.example"},
            {"name": "Hannah Brooks", "email": "h.brooks@alderbirch-brokers.example"},
        ],
        "outlook_emails": [
            {
                "id": "mail-1",
                "from_email": "underwriting.lead@crestline-ins.example",
                "to": ["elena.vance@crestline-ins.example"],
                "cc": ["parametric.desk@crestline-ins.example"],
                "subject": "Q2 CrestGuard Parametric Wind & Flood capacity update",
            }
        ],
        "teams_channels": [
            {
                "id": "ch-commercial-sales",
                "name": "#commercial-sales-desk",
                "members": [
                    "elena.vance@crestline-ins.example",
                    "regional.vp@crestline-ins.example",
                ],
            },
            {
                "id": "ch-uw-broker",
                "name": "#underwriting-broker-sync",
                "members": [
                    "elena.vance@crestline-ins.example",
                    "underwriting.lead@crestline-ins.example",
                ],
            },
        ],
        "calendar_events": [
            {
                "id": "cal-1",
                "subject": "Harborline Renewal Prep",
                "organizer_email": "elena.vance@crestline-ins.example",
                "attendees": [
                    {"name": "Account Analyst", "email": "analyst.ops@crestline-ins.example"},
                ],
                "start_iso": "2026-12-15T10:00:00Z",
                "end_iso": "2026-12-15T11:00:00Z",
            },
            {
                "id": "cal-2",
                "subject": "Underwriting Pipeline Sync",
                "organizer_email": "underwriting.lead@crestline-ins.example",
                "attendees": ["elena.vance@crestline-ins.example"],
                "start_iso": "2026-12-16T14:00:00Z",
                "end_iso": "2026-12-16T15:30:00Z",
            },
        ],
        "sharepoint_libraries": [
            {
                "id": "sp-commercial-hub",
                "name": "Commercial Sales & Product Hub",
            },
            {
                "id": "sp-account-dossiers",
                "name": "Account Dossiers",
            },
        ],
    }


def _make_pitch_deck_action() -> dict[str, Any]:
    return {
        "action_type": "pitch_deck",
        "title": "CrestGuard Parametric Flood Coverage Briefing for Harborline Logistics",
        "rationale": "NFIP solvency and deductible changes create a timely renewal upgrade window.",
        "evidence_ids": ["ev-nfip-01", "ev-convective-03"],
        "payload": {
            "deck_title": "Closing Coastal Flood Deductible Gaps with CrestGuard Parametric",
            "sharepoint_library_id": "sp-commercial-hub",
            "slides": [
                {
                    "title": "Executive Context: Coastal Flood Capacity Tightening",
                    "bullets": [
                        "Recent NFIP funding pressures increase uncertainty for coastal warehouse renewal terms.",
                        "Severe convective storm claims are driving higher property deductibles across mid-market fleets.",
                    ],
                    "speaker_notes": "Open by tying the latest NFIP developments directly to Harborline's Q2 renewal.",
                },
                {
                    "title": "CrestGuard Parametric Wind & Flood Solution",
                    "bullets": [
                        "Index-triggered payouts settle within 15 days of verified surge or rainfall thresholds.",
                        "Fills high-deductible catastrophe retention gaps without duplicative loss adjusting.",
                    ],
                    "speaker_notes": "Highlight payout speed and alignment with Harborline's cash-flow goals.",
                },
                {
                    "title": "Recommended Renewal Timeline & Pricing Next Steps",
                    "bullets": [
                        "Complete exposure geocoding for Gulf and Atlantic terminals this week.",
                        "Deliver bindable excess parametric quote alongside primary renewal terms.",
                    ],
                    "speaker_notes": "Propose a 30-minute pricing review with CFO Jordan Patel and broker Hannah Brooks.",
                },
            ],
        },
    }


def _make_proposal_doc_action() -> dict[str, Any]:
    return {
        "action_type": "proposal_doc",
        "title": "Harborline Logistics Parametric Flood Endorsement Proposal",
        "rationale": "Provides structured coverage terms grounded in verified NFIP regulatory signals.",
        "evidence_ids": ["ev-nfip-01"],
        "payload": {
            "document_title": "CrestGuard Parametric Flood Protection Proposal — Harborline Logistics",
            "sharepoint_library_id": "sp-account-dossiers",
            "executive_summary": (
                "This proposal outlines a $5M CrestGuard Parametric Wind & Flood layer structured to "
                "offset rising coastal property deductibles ahead of Harborline's upcoming renewal."
            ),
            "sections": [
                {
                    "heading": "Market Shift & Exposure Drivers",
                    "body": (
                        "Ongoing NFIP solvency reforms and regional carrier deductible adjustments have "
                        "widened uninsured retention across coastal logistics hubs."
                    ),
                },
                {
                    "heading": "Proposed Parametric Trigger Structure",
                    "bullets": [
                        "NOAA tide-gauge surge trigger calibrated to terminal elevation thresholds.",
                        "Rapid post-event verification with automated payout schedule.",
                    ],
                },
            ],
            "recommended_next_steps": [
                "Confirm terminal address schedule with Harborline risk management.",
                "Review indicative attachment pricing with Crestline Underwriting.",
            ],
        },
    }


def _make_calendar_invite_action() -> dict[str, Any]:
    return {
        "action_type": "calendar_invite",
        "title": "Harborline Flood Coverage Renewal Strategy Call",
        "rationale": "Align CFO and broker on parametric coverage options in an open weekday slot.",
        "evidence_ids": ["ev-nfip-01"],
        "payload": {
            "subject": "Harborline Logistics — Parametric Flood Deductible Options",
            "start_iso": "2026-12-15T11:00:00Z",  # Back-to-back with 10:00-11:00 (zero overlap!)
            "end_iso": "2026-12-15T11:45:00Z",
            "attendees": [
                {"name": "Jordan Patel", "email": "cfo@harborline-logistics.example"},
                "h.brooks@alderbirch-brokers.example",
                "analyst.ops@crestline-ins.example",
            ],
            "agenda": [
                "Review recent NFIP renewal and deductible developments.",
                "Walk through CrestGuard Parametric attachment tiers for coastal terminals.",
                "Agree on exposure data handoff timeline.",
            ],
        },
    }


def _make_email_draft_action() -> dict[str, Any]:
    return {
        "action_type": "email_draft",
        "title": "Follow-up Outreach to Harborline CFO on Coastal Flood Protection",
        "rationale": "Proactively shares concise flood market insights and attaches the briefing deck.",
        "evidence_ids": ["ev-nfip-01", "ev-convective-03"],
        "payload": {
            "to": ["cfo@harborline-logistics.example"],
            "cc": [
                "h.brooks@alderbirch-brokers.example",
                "parametric.desk@crestline-ins.example",
            ],
            "subject": "Preparing Harborline's Coastal Renewal for Rising Flood Deductibles",
            "body_text": (
                "Hi Jordan,\n\n"
                "Following this week's NFIP solvency updates and tightening regional flood deductibles, "
                "I prepared a concise CrestGuard Parametric coverage briefing tailored to Harborline's "
                "coastal terminals. Let us review options on Tuesday at 11:00 UTC.\n\n"
                "Best regards,\nElena Vance"
            ),
        },
    }


def _make_teams_message_action(*, channel_id: str = "ch-commercial-sales") -> dict[str, Any]:
    return {
        "action_type": "teams_message",
        "title": "Alert Commercial Sales Desk on Parametric Capacity Window",
        "rationale": "Flags timely NFIP development for underwriting and sales coordination.",
        "evidence_ids": ["ev-nfip-01", "ev-naic-02"],
        "payload": {
            "channel_id": channel_id,
            "headline": "NFIP Solvency Shifts — Proactive Parametric Outreach for Q2 Renewals",
            "body_markdown": (
                "**Key Signal:** New NFIP solvency proposals are prompting coastal insureds to re-evaluate "
                "high-deductible retention. Coordinating CrestGuard quotes for Harborline this week."
            ),
        },
    }


def _make_sharepoint_brief_action() -> dict[str, Any]:
    return {
        "action_type": "sharepoint_brief",
        "title": "Publish Q2 Coastal Flood Market Advisory to Commercial Hub",
        "rationale": "Creates a reusable reference page for account executives and brokers.",
        "evidence_ids": ["ev-nfip-01", "ev-convective-03"],
        "payload": {
            "page_title": "Q2 Coastal Flood & Convective Storm Market Advisory",
            "summary": (
                "Concise commercial underwriting advisory summarizing recent NFIP reform proposals "
                "and deductible trends impacting mid-market property renewals."
            ),
            "sharepoint_library_id": "sp-commercial-hub",
            "sections": [
                {
                    "heading": "Key Market Developments",
                    "bullets": [
                        "NFIP funding debates are accelerating private parametric market inquiries.",
                        "Severe convective storm losses continue to lift primary property deductibles.",
                    ],
                }
            ],
        },
    }


def test_constants_define_expected_action_types_and_meta_patterns() -> None:
    expected_types = frozenset(
        {
            "pitch_deck",
            "proposal_doc",
            "calendar_invite",
            "email_draft",
            "teams_message",
            "sharepoint_brief",
        }
    )
    assert set(VALID_ACTION_TYPES) == set(expected_types)
    assert isinstance(VALID_ACTION_TYPES, frozenset)
    assert len(FORBIDDEN_META_PATTERNS) >= 6
    for sample in (
        "This is a hypothetical renewal.",
        "A SIMULATED workspace message",
        "fictional carrier details",
        "Insert demo placeholder here",
        "Let's pretend this happened",
        "Our fake company pitch",
    ):
        assert any(pat.search(sample) for pat in FORBIDDEN_META_PATTERNS), f"Expected match for: {sample}"


@pytest.mark.parametrize(
    "draft",
    [
        {
            "relevant": False,
            "no_action_rationale": "European maritime tariff ruling has no bearing on US commercial accounts.",
            "actions": [],
        },
        {
            "no_action_needed": True,
            "no_action_rationale": "Outside Elena Vance's commercial property sales mandate.",
        },
        {
            "relevant": True,
            "actions": [],
            "no_action_rationale": "Monitored for awareness; existing Q2 guidance already covers this update.",
        },
    ],
)
def test_happy_path_no_action_needed_passes(draft: dict[str, Any]) -> None:
    passed, errors = validate_action_draft(
        draft,
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
        reference_now=REFERENCE_NOW,
    )
    assert passed is True
    assert errors == []


def test_non_relevant_draft_requires_valid_rationale_and_empty_actions() -> None:
    workspace = _make_workspace()

    # Empty rationale fails
    passed_empty, errors_empty = validate_action_draft(
        {"relevant": False, "no_action_rationale": "", "actions": []},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
        reference_now=REFERENCE_NOW,
    )
    assert passed_empty is False
    assert any("no_action_rationale" in err for err in errors_empty)

    # Too-short rationale (< 15 chars) fails
    passed_short, errors_short = validate_action_draft(
        {"relevant": False, "no_action_rationale": "too short", "actions": []},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
        reference_now=REFERENCE_NOW,
    )
    assert passed_short is False
    assert any("no_action_rationale" in err for err in errors_short)

    # Contradictory non-empty actions with relevant=False fails
    passed_contradictory, errors_contradictory = validate_action_draft(
        {
            "relevant": False,
            "no_action_rationale": "Valid rationale exceeding fifteen characters.",
            "actions": [{"action_type": "email_draft"}],
        },
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
        reference_now=REFERENCE_NOW,
    )
    assert passed_contradictory is False
    assert any("actions" in err for err in errors_contradictory)

    # Equivalent no_action_needed=True with short rationale also fails
    passed_alias, errors_alias = validate_action_draft(
        {"no_action_needed": True, "no_action_rationale": "short", "actions": []},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
        reference_now=REFERENCE_NOW,
    )
    assert passed_alias is False
    assert any("no_action_rationale" in err for err in errors_alias)

    # Valid non-relevant draft with >= 15-char rationale and empty actions passes cleanly
    passed_valid, errors_valid = validate_action_draft(
        {
            "relevant": False,
            "no_action_rationale": "Valid rationale exceeding fifteen characters.",
            "actions": [],
        },
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
        reference_now=REFERENCE_NOW,
    )
    assert passed_valid is True
    assert errors_valid == []

    # Pre-eval validator reports both issues cleanly under action_schema
    validator = build_action_pre_eval_validator(
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
        reference_now=REFERENCE_NOW,
    )
    result = validator(
        {
            "relevant": False,
            "no_action_rationale": "too short",
            "actions": [{"action_type": "email_draft"}],
        },
        None,
    )
    assert isinstance(result, EvaluationResult)
    assert result.passed is False
    assert result.checks["action_schema"].passed is False
    assert result.checks["citation_grounding"].passed is True
    assert result.checks["no_meta_leakage"].passed is True
    assert result.checks["workspace_targets"].passed is True
    assert "no_action_rationale" in result.checks["action_schema"].rationale
    assert "actions" in result.checks["action_schema"].rationale
    assert "no_action_rationale" in result.revision_feedback
    assert "actions" in result.revision_feedback


def test_happy_path_multi_action_drafts_cover_all_six_action_types() -> None:
    workspace = _make_workspace()

    draft_one = {
        "relevant": True,
        "actions": [
            _make_pitch_deck_action(),
            _make_email_draft_action(),
            _make_calendar_invite_action(),
        ],
    }
    passed_1, errors_1 = validate_action_draft(
        draft_one,
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
        reference_now=REFERENCE_NOW,
    )
    assert passed_1 is True, f"Unexpected errors in draft_one: {errors_1}"
    assert errors_1 == []

    draft_two = {
        "relevant": True,
        "actions": [
            _make_proposal_doc_action(),
            _make_teams_message_action(channel_id="#commercial-sales-desk"),
            _make_sharepoint_brief_action(),
        ],
    }
    passed_2, errors_2 = validate_action_draft(
        draft_two,
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
        reference_now=REFERENCE_NOW,
    )
    assert passed_2 is True, f"Unexpected errors in draft_two: {errors_2}"
    assert errors_2 == []


def test_accepts_pydantic_models_with_model_dump() -> None:
    class _WorkspaceModel(BaseModel):
        contacts: list[dict[str, Any]]
        outlook_emails: list[dict[str, Any]]
        teams_channels: list[dict[str, Any]]
        calendar_events: list[dict[str, Any]]
        sharepoint_libraries: list[dict[str, Any]]

    class _DraftModel(BaseModel):
        relevant: bool
        actions: list[dict[str, Any]]

    class _EvidenceRefModel(BaseModel):
        id: str

    ws_model = _WorkspaceModel(**{k: v for k, v in _make_workspace().items() if k != "persona_id"})
    draft_model = _DraftModel(relevant=True, actions=[_make_teams_message_action()])
    refs = [_EvidenceRefModel(id=eid) for eid in VALID_EVIDENCE_IDS]

    passed, errors = validate_action_draft(
        draft_model,
        workspace=ws_model,
        reference_now=REFERENCE_NOW,
        evidence_refs=refs,
    )
    assert passed is True
    assert errors == []


def test_rejects_unknown_evidence_id() -> None:
    action = _make_email_draft_action()
    action["evidence_ids"] = ["ev-nfip-01", "ev-hallucinated-99"]
    passed, errors = validate_action_draft(
        {"relevant": True, "actions": [action]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
        reference_now=REFERENCE_NOW,
    )
    assert passed is False
    assert any("ev-hallucinated-99" in err for err in errors)


def test_rejects_empty_evidence_ids() -> None:
    action = _make_teams_message_action()
    action["evidence_ids"] = []
    passed, errors = validate_action_draft(
        {"relevant": True, "actions": [action]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
    )
    assert passed is False
    assert any("evidence_ids" in err for err in errors)


def test_rejects_fabricated_evidence_id_when_valid_set_is_empty() -> None:
    action = _make_teams_message_action()
    passed, errors = validate_action_draft(
        {"relevant": True, "actions": [action]},
        valid_evidence_ids=set(),
        workspace=_make_workspace(),
    )
    assert passed is False
    assert any("fabricated" in err.lower() or "evidence_id" in err for err in errors)


def test_rejects_unknown_email_recipients_in_to_and_cc() -> None:
    action_bad_to = _make_email_draft_action()
    action_bad_to["payload"]["to"] = ["stranger@unknown-corp.example"]
    passed_to, errors_to = validate_action_draft(
        {"relevant": True, "actions": [action_bad_to]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
    )
    assert passed_to is False
    assert any("stranger@unknown-corp.example" in err for err in errors_to)

    action_bad_cc = _make_email_draft_action()
    action_bad_cc["payload"]["cc"] = ["unlisted@external.example"]
    passed_cc, errors_cc = validate_action_draft(
        {"relevant": True, "actions": [action_bad_cc]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
    )
    assert passed_cc is False
    assert any("unlisted@external.example" in err for err in errors_cc)


def test_rejects_unknown_teams_channel() -> None:
    action = _make_teams_message_action(channel_id="#random-unseeded-channel")
    passed, errors = validate_action_draft(
        {"relevant": True, "actions": [action]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
    )
    assert passed is False
    assert any("channel_id" in err and "random-unseeded-channel" in err for err in errors)


@pytest.mark.parametrize(
    "action_factory",
    [_make_pitch_deck_action, _make_proposal_doc_action, _make_sharepoint_brief_action],
)
def test_rejects_unknown_sharepoint_library(action_factory: Any) -> None:
    action = action_factory()
    action["payload"]["sharepoint_library_id"] = "sp-nonexistent-library"
    passed, errors = validate_action_draft(
        {"relevant": True, "actions": [action]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
    )
    assert passed is False
    assert any("sp-nonexistent-library" in err for err in errors)


def test_rejects_calendar_conflict_with_busy_meeting() -> None:
    action = _make_calendar_invite_action()
    # Overlaps cal-1 (2026-12-15T10:00:00Z .. 2026-12-15T11:00:00Z)
    action["payload"]["start_iso"] = "2026-12-15T10:30:00Z"
    action["payload"]["end_iso"] = "2026-12-15T11:15:00Z"
    passed, errors = validate_action_draft(
        {"relevant": True, "actions": [action]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
        reference_now=REFERENCE_NOW,
    )
    assert passed is False
    assert any("conflicts" in err.lower() and "Harborline Renewal Prep" in err for err in errors)


def test_rejects_weekend_calendar_slot() -> None:
    action = _make_calendar_invite_action()
    # 2026-12-19 is Saturday
    action["payload"]["start_iso"] = "2026-12-19T13:00:00Z"
    action["payload"]["end_iso"] = "2026-12-19T13:45:00Z"
    passed, errors = validate_action_draft(
        {"relevant": True, "actions": [action]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
        reference_now=REFERENCE_NOW,
    )
    assert passed is False
    assert any("weekend" in err.lower() for err in errors)


def test_rejects_calendar_outside_business_hours_past_duration_and_unknown_attendee() -> None:
    # Outside business hours (starts 07:00 UTC)
    early = _make_calendar_invite_action()
    early["payload"]["start_iso"] = "2026-12-16T07:00:00Z"
    early["payload"]["end_iso"] = "2026-12-16T07:45:00Z"
    passed_early, errors_early = validate_action_draft(
        {"relevant": True, "actions": [early]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
        reference_now=REFERENCE_NOW,
    )
    assert passed_early is False
    assert any("business hours" in err.lower() for err in errors_early)

    # In the past relative to REFERENCE_NOW (09:00 UTC)
    past = _make_calendar_invite_action()
    past["payload"]["start_iso"] = "2026-12-15T08:15:00Z"
    past["payload"]["end_iso"] = "2026-12-15T08:45:00Z"
    passed_past, errors_past = validate_action_draft(
        {"relevant": True, "actions": [past]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
        reference_now=REFERENCE_NOW,
    )
    assert passed_past is False
    assert any("in the past" in err.lower() for err in errors_past)

    # Duration too short (10 minutes) + unknown attendee
    short = _make_calendar_invite_action()
    short["payload"]["start_iso"] = "2026-12-15T12:00:00Z"
    short["payload"]["end_iso"] = "2026-12-15T12:10:00Z"
    short["payload"]["attendees"] = ["ghost@nowhere.example"]
    passed_short, errors_short = validate_action_draft(
        {"relevant": True, "actions": [short]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
        reference_now=REFERENCE_NOW,
    )
    assert passed_short is False
    assert any("duration" in err.lower() for err in errors_short)
    assert any("ghost@nowhere.example" in err for err in errors_short)

    # Duration too long (210 minutes) + within 5-minute past tolerance passes
    too_long = _make_calendar_invite_action()
    too_long["payload"]["start_iso"] = "2026-12-15T12:00:00Z"
    too_long["payload"]["end_iso"] = "2026-12-15T15:30:00Z"
    passed_long, errors_long = validate_action_draft(
        {"relevant": True, "actions": [too_long]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
        reference_now=REFERENCE_NOW,
    )
    assert passed_long is False
    assert any("duration" in err.lower() for err in errors_long)

    within_tolerance = _make_calendar_invite_action()
    within_tolerance["payload"]["start_iso"] = "2026-12-15T08:56:00Z"
    within_tolerance["payload"]["end_iso"] = "2026-12-15T09:30:00Z"
    passed_tol, errors_tol = validate_action_draft(
        {"relevant": True, "actions": [within_tolerance]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
        reference_now=REFERENCE_NOW,
    )
    assert passed_tol is True, f"Expected 4-minute tolerance slot to pass, got: {errors_tol}"


def test_rejects_meta_demo_leakage_in_slide_bullets_email_body_and_title() -> None:
    # "hypothetical" inside nested slide bullet
    deck = _make_pitch_deck_action()
    deck["payload"]["slides"][1]["bullets"][0] = (
        "Under this hypothetical coastal surge scenario, payouts trigger in 15 days."
    )
    passed_deck, errors_deck = validate_action_draft(
        {"relevant": True, "actions": [deck]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
    )
    assert passed_deck is False
    assert any("hypothetical" in err.lower() and "payload.slides[1].bullets[0]" in err for err in errors_deck)

    # "hypothetical" / "simulated" inside email body
    email = _make_email_draft_action()
    email["payload"]["body_text"] = (
        "Hi Jordan, sharing a hypothetical outlook from our simulated account desk for your review."
    )
    passed_email, errors_email = validate_action_draft(
        {"relevant": True, "actions": [email]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
    )
    assert passed_email is False
    assert any("hypothetical" in err.lower() for err in errors_email)
    assert any("simulated" in err.lower() for err in errors_email)

    # Forbidden phrase in title ("fictional")
    brief = _make_sharepoint_brief_action()
    brief["title"] = "Fictional Coastal Flood Market Brief"
    passed_title, errors_title = validate_action_draft(
        {"relevant": True, "actions": [brief]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=_make_workspace(),
    )
    assert passed_title is False
    assert any("fictional" in err.lower() and "title" in err for err in errors_title)


def test_rejects_malformed_slide_proposal_and_top_level_schemas() -> None:
    workspace = _make_workspace()

    # Pitch deck with only 2 slides and missing speaker_notes
    bad_deck = _make_pitch_deck_action()
    bad_deck["payload"]["slides"] = bad_deck["payload"]["slides"][:2]
    passed_deck, errors_deck = validate_action_draft(
        {"relevant": True, "actions": [bad_deck]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
    )
    assert passed_deck is False
    assert any("slides" in err and "3..10" in err for err in errors_deck)

    # Pitch deck with 3 slides where slide #2 lacks speaker_notes and bullets
    bad_slide_fields = _make_pitch_deck_action()
    bad_slide_fields["payload"]["slides"][1]["bullets"] = []
    bad_slide_fields["payload"]["slides"][1]["speaker_notes"] = "   "
    passed_sf, errors_sf = validate_action_draft(
        {"relevant": True, "actions": [bad_slide_fields]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
    )
    assert passed_sf is False
    assert any("bullets" in err for err in errors_sf)
    assert any("speaker_notes" in err for err in errors_sf)

    # Proposal doc with short executive_summary, 1 section without body/bullets, empty next steps
    bad_prop = _make_proposal_doc_action()
    bad_prop["payload"]["executive_summary"] = "Too short."
    bad_prop["payload"]["sections"] = [{"heading": "Only One", "body": ""}]
    bad_prop["payload"]["recommended_next_steps"] = []
    passed_prop, errors_prop = validate_action_draft(
        {"relevant": True, "actions": [bad_prop]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
    )
    assert passed_prop is False
    assert any("executive_summary" in err for err in errors_prop)
    assert any("sections" in err for err in errors_prop)
    assert any("recommended_next_steps" in err for err in errors_prop)

    # Proposal doc with 2 sections where section #2 has neither body nor bullets
    bad_prop_sec = _make_proposal_doc_action()
    bad_prop_sec["payload"]["sections"][1] = {"heading": "Empty Section", "body": "", "bullets": []}
    passed_sec, errors_sec = validate_action_draft(
        {"relevant": True, "actions": [bad_prop_sec]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
    )
    assert passed_sec is False
    assert any("section #2" in err and "body" in err for err in errors_sec)

    # Relevant draft with 0 actions and missing rationale
    passed_empty, errors_empty = validate_action_draft(
        {"relevant": True, "actions": []},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
    )
    assert passed_empty is False
    assert any("1..4" in err for err in errors_empty)

    # Relevant draft with 5 actions (> max 4)
    too_many = [_make_teams_message_action() for _ in range(5)]
    passed_many, errors_many = validate_action_draft(
        {"relevant": True, "actions": too_many},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
    )
    assert passed_many is False
    assert any("1..4" in err for err in errors_many)

    # Short email body, short Teams body, malformed SharePoint brief, and unknown action_type
    bad_email = _make_email_draft_action()
    bad_email["payload"]["body_text"] = "Too brief."
    bad_teams = _make_teams_message_action()
    bad_teams["payload"]["body_markdown"] = "Short ping"
    bad_brief = _make_sharepoint_brief_action()
    bad_brief["payload"]["summary"] = "Short"
    bad_brief["payload"]["sections"] = []
    bad_type = _make_teams_message_action()
    bad_type["action_type"] = "slack_dm"

    passed_misc, errors_misc = validate_action_draft(
        {"relevant": True, "actions": [bad_email, bad_teams, bad_brief, bad_type]},
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
    )
    assert passed_misc is False
    assert any("body_text" in err for err in errors_misc)
    assert any("body_markdown" in err for err in errors_misc)
    assert any("summary" in err for err in errors_misc)
    assert any("sections" in err for err in errors_misc)
    assert any("slack_dm" in err for err in errors_misc)


def test_build_action_pre_eval_validator_returns_none_on_pass_and_failed_result_on_fail() -> None:
    workspace = _make_workspace()
    validator = build_action_pre_eval_validator(
        valid_evidence_ids=VALID_EVIDENCE_IDS,
        workspace=workspace,
        reference_now=REFERENCE_NOW,
    )
    draft_ref = DraftArtifactRef(
        run_id="run-action-001",
        workflow_name="action_agent",
        agent_name="action_agent",
        attempt=2,
        draft_path="drafts/action_agent/run-action-001/attempt-2.json",
        input_path="inputs/action_agent/run-action-001.json",
    )

    valid_draft = {
        "relevant": True,
        "actions": [_make_email_draft_action(), _make_calendar_invite_action()],
    }
    assert validator(valid_draft, draft_ref) is None

    # Introduce citation + target + meta leakage defects
    broken_draft = copy.deepcopy(valid_draft)
    broken_draft["actions"][0]["evidence_ids"] = ["ev-unknown-999"]
    broken_draft["actions"][0]["payload"]["to"] = ["nobody@unknown.example"]
    broken_draft["actions"][0]["payload"]["body_text"] = (
        "Hi Jordan, this hypothetical note from our fake company previews our coverage options."
    )

    result = validator(broken_draft, draft_ref)
    assert isinstance(result, EvaluationResult)
    assert result.passed is False
    assert result.model == "deterministic-action-validator"
    assert result.revisions == 1  # attempt 2 -> 1 prior revision
    assert result.checks["citation_grounding"].passed is False
    assert result.checks["workspace_targets"].passed is False
    assert result.checks["no_meta_leakage"].passed is False
    assert result.checks["action_schema"].passed is True
    assert "- " in result.revision_feedback
    assert "ev-unknown-999" in result.revision_feedback
    assert "nobody@unknown.example" in result.revision_feedback
    assert "hypothetical" in result.revision_feedback.lower()
