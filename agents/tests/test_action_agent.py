"""Tests for the strictly offline Persona Action Agent MAF workflow."""

from __future__ import annotations

import email
import io
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from agent_framework import tool
from docx import Document
from pptx import Presentation
from test_doubles import make_decision_client, make_test_llm

from outside_in_agents.action_agent import ActionAgent, compute_open_calendar_slots
from outside_in_agents.action_agent_workflow import run_action_agent
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import (
    ClaimCitation,
    EvaluationCheck,
    EvaluationResult,
    EvidenceSummaryRef,
    PodcastEpisode,
    PodcastStorySegment,
    PodcastTrendsSegment,
    ResearchArticle,
    SourceRef,
)
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.helpers.storage_tools import StorageToolSet, build_action_agent_storage_tools


def _passed_eval() -> EvaluationResult:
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
                passed=True, confidence=0.99, probabilities={"yes": 0.995, "no": 0.005}
            ),
            "instruction_compliance": EvaluationCheck(
                passed=True, confidence=0.94, probabilities={"yes": 0.97, "no": 0.03}
            ),
        },
    )


def _make_article(
    *,
    article_id: str = "art-gulf-flood-deductibles-2026",
    title: str = "Gulf Commercial Flood Deductibles Tighten Ahead of Q3 Renewals",
    importance_score: float = 86.0,
    novelty_score: int = 82,
    breadth_score: int = 88,
    is_top_story: bool = True,
    with_evidence_refs: bool = True,
) -> ResearchArticle:
    ev_refs = (
        [
            EvidenceSummaryRef(
                id="ev-flood-001",
                claim="Gulf port warehouse excess property policies moved to 3%-5% named-storm deductibles.",
                quote="Excess commercial property carriers are holding 3% to 5% named-storm deductibles across Gulf hubs.",
                url="https://www.iii.org/news/gulf-flood-deductibles-2026",
                title="III Commercial Flood Deductible Study",
                domain="iii.org",
                reported_published_at="2026-12-12",
                facet="catastrophe",
            ),
            EvidenceSummaryRef(
                id="ev-flood-002",
                claim="Parametric flood and wind gauge triggers settle liquidity payouts within 10 business days.",
                quote="Index-triggered flood covers bridge NFIP $500K commercial limits with rapid verified payouts.",
                url="https://www.swissre.com/institute/parametric-flood-2026",
                title="Swiss Re Parametric Liquidity Outlook",
                domain="swissre.com",
                reported_published_at="2026-12-13",
                facet="parametric",
            ),
        ]
        if with_evidence_refs
        else []
    )
    return ResearchArticle(
        id=article_id,
        title=title,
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
        breadth_of_impact_score=breadth_score,
        novelty_score=novelty_score,
        importance_score=importance_score,
        is_top_story_of_day=is_top_story,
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
        evaluation=_passed_eval(),
    )


def _valid_commercial_ae_draft(
    _system_text: str,
    bundle: dict[str, Any],
    _attempt: int,
) -> dict[str, Any]:
    ctx = bundle["context"]
    ev_ids = list(ctx.get("valid_evidence_ids") or [])
    first_ev = ev_ids[0]
    slots = list(ctx.get("open_calendar_slots") or [])
    slot = slots[0]

    # Intentionally list email_draft BEFORE pitch_deck so the test proves the workflow
    # orders substantive deliverables first and auto-attaches the .pptx to the .eml!
    return {
        "relevant": True,
        "no_action_rationale": "",
        "used_internet": False,
        "actions": [
            {
                "action_type": "email_draft",
                "title": "Follow-Up Email to Harborline CFO with CrestGuard Parametric Deck",
                "rationale": (
                    "Prepared draft outreach awaiting Elena's approval to address David Morales's "
                    "Gulf warehouse NFIP deductible gap before Q3 renewal committee."
                ),
                "workspace_context_used": [
                    "Outlook thread: Q3 Property Renewal — Gulf Warehouse Flood Deductible Gap"
                ],
                "evidence_ids": ev_ids[:2] or [first_ev],
                "payload": {
                    "to": ["david.morales@harborline-logistics.example"],
                    "cc": ["rachel.kim@alderbirch-brokers.example"],
                    "subject": "CrestGuard Parametric Wind & Flood Options for Houston & Mobile Hubs",
                    "greeting": "Hi David,",
                    "body_text": (
                        "Following up on your Q3 renewal inquiry covering Harborline's $8.5M Houston "
                        "and Mobile inventory exposure, I prepared the attached CrestGuard Parametric "
                        "briefing deck detailing index-triggered wind and flood layers above your $500K NFIP cap."
                    ),
                    "key_points": [
                        "Both Houston and Mobile SOVs are geocoded for 48-hour indicative pricing.",
                        "Verified NOAA and USGS gauge triggers settle liquidity payouts within 10 business days.",
                    ],
                    "call_to_action": "Let me know if our proposed Teams slot works for a 45-minute walkthrough.",
                },
            },
            {
                "action_type": "pitch_deck",
                "title": "CrestGuard Parametric Renewal Briefing for Harborline Logistics",
                "rationale": (
                    "Prepared draft executive presentation awaiting Elena's approval for David Morales "
                    "and Alder & Birch ahead of Q3 renewal committee."
                ),
                "workspace_context_used": [
                    "SharePoint: CrestGuard Parametric Wind & Flood — 2026 Product Sheet",
                    "Teams #commercial-sales-desk: Harborline Logistics SOV Geocoding Complete",
                ],
                "evidence_ids": ev_ids[:2] or [first_ev],
                "payload": {
                    "deck_title": "Bridging Harborline's Gulf Flood Deductible Gap with CrestGuard",
                    "subtitle": "Prepared for David Morales, CFO — Harborline Logistics",
                    "audience": "Harborline Logistics",
                    "sharepoint_library_id": "lib-proposals",
                    "slides": [
                        {
                            "title": "Gulf Port Deductible Pressure & NFIP Cap Exposure",
                            "bullets": [
                                "Named-storm deductibles across Gulf excess towers hold at 3% to 5%.",
                                "Harborline's $8.5M warehouse inventory sits largely above the $500K primary NFIP cap.",
                            ],
                            "speaker_notes": "Ground the discussion in verified Gulf deductible data and David's Q3 committee timeline.",
                            "citation_ids": [first_ev],
                        },
                        {
                            "title": "CrestGuard Parametric Wind & Flood Trigger Design",
                            "bullets": [
                                "Gauge and wind-speed triggers settle within 10 business days of verified readings.",
                                "Transparent step payout tiers minimize basis-risk surprises for treasury teams.",
                            ],
                            "speaker_notes": "Include Marcus Thorne's basis-risk guidance comparing step payouts vs. indemnity adjustment.",
                            "citation_ids": ev_ids[:2] or [first_ev],
                        },
                        {
                            "title": "48-Hour Indicative Quote & Optional CyberShield Bundle",
                            "bullets": [
                                "Underwriting already completed geocoding on Houston and Mobile warehouse schedules.",
                                "Bundling $10M CyberShield Excess Layer captures a 7% preferred EDR and offline backup credit.",
                            ],
                            "speaker_notes": "Close by confirming target attachment limits and booking the technical pricing review.",
                            "citation_ids": [first_ev],
                        },
                    ],
                },
            },
            {
                "action_type": "calendar_invite",
                "title": "Harborline CrestGuard Parametric Renewal Walkthrough",
                "rationale": (
                    "Prepared draft calendar invitation awaiting Elena's approval using an open "
                    "conflict-free weekday slot."
                ),
                "workspace_context_used": ["Outlook Calendar open weekday slot"],
                "evidence_ids": [first_ev],
                "payload": {
                    "subject": "Harborline Gulf Flood Gap & CrestGuard Parametric Walkthrough",
                    "start_iso": slot["start_iso"],
                    "end_iso": slot["end_iso"],
                    "location": "Microsoft Teams",
                    "attendees": [
                        {"name": "David Morales", "email": "david.morales@harborline-logistics.example"},
                        {"name": "Rachel Kim", "email": "rachel.kim@alderbirch-brokers.example"},
                    ],
                    "agenda": [
                        "Review Gulf commercial flood deductible market shifts",
                        "Walk through CrestGuard Parametric trigger structures for Houston and Mobile",
                        "Confirm 48-hour indicative quote assumptions before Q3 renewal committee",
                    ],
                },
            },
        ],
    }


@pytest.mark.asyncio
async def test_action_agent_happy_path_generates_real_artifacts_and_attaches_pptx_to_eml(
    test_settings: Settings,
) -> None:
    storage = LocalFileStorageRepository(test_settings.local_data_dir)
    await storage.ensure_seeded()
    article = _make_article()
    await storage.save_article(article)

    llm, fake_chat = make_test_llm(test_settings, custom_draft_builder=_valid_commercial_ae_draft)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        max_items=1,
        llm=llm,
        decision_client=decision,
    )

    assert run.status == "succeeded"
    assert run.workflow == "action_agent"
    assert run.artifacts_created == 3
    assert run.details["offline_only"] is True
    assert run.details["completed_reviews"] == 1
    assert len(fake_chat.tool_calls_made) >= 3

    items = await storage.list_action_items(persona_id="commercial_ae")
    assert len(items) == 3
    by_type = {item.action_type: item for item in items}
    assert set(by_type.keys()) == {"pitch_deck", "email_draft", "calendar_invite"}

    # 1. Real .pptx persisted and parseable by python-pptx
    deck_item = by_type["pitch_deck"]
    assert deck_item.status == "draft_ready"
    assert deck_item.artifact is not None
    assert deck_item.artifact.filename.endswith(".pptx")
    assert deck_item.artifact.download_url == f"/api/actions/{deck_item.id}/artifact"
    assert deck_item.evidence_ids == ["ev-flood-001", "ev-flood-002"]
    pptx_bytes = await storage.read_action_artifact_bytes(deck_item.artifact.storage_key)
    assert pptx_bytes is not None and len(pptx_bytes) > 1000
    prs = Presentation(io.BytesIO(pptx_bytes))
    assert len(prs.slides) >= 5  # cover + 3 content slides + references

    # 2. Real .eml persisted with X-Unsent: 1 AND companion .pptx attached!
    email_item = by_type["email_draft"]
    assert email_item.artifact is not None
    assert email_item.artifact.filename.endswith(".eml")
    assert deck_item.id in email_item.artifact.attached_artifact_ids
    eml_bytes = await storage.read_action_artifact_bytes(email_item.artifact.storage_key)
    assert eml_bytes is not None
    parsed_eml = email.message_from_bytes(eml_bytes)
    assert parsed_eml["X-Unsent"] == "1"
    attachments = [
        (part.get_filename(), part.get_payload(decode=True))
        for part in parsed_eml.walk()
        if part.get_content_disposition() == "attachment"
    ]
    assert len(attachments) == 1
    assert attachments[0][0] == deck_item.artifact.filename
    assert attachments[0][1] == pptx_bytes

    # 3. Real .ics persisted and valid RFC 5545 (CRLF + 75-octet folding)
    cal_item = by_type["calendar_invite"]
    assert cal_item.artifact is not None
    assert cal_item.artifact.filename.endswith(".ics")
    ics_bytes = await storage.read_action_artifact_bytes(cal_item.artifact.storage_key)
    assert ics_bytes is not None
    ics_text = ics_bytes.decode("utf-8")
    assert "\r\n" in ics_text
    ics_unfolded = ics_text.replace("\r\n ", "")
    assert "BEGIN:VCALENDAR" in ics_unfolded
    assert "BEGIN:VEVENT" in ics_unfolded
    assert "david.morales@harborline-logistics.example" in ics_unfolded

    # 4. ActionReviewRecord, EvalTrendState, heartbeat, and released lease verified
    review = await storage.find_action_review("commercial_ae", "article", article.id)
    assert review is not None
    assert review.status == "completed"
    assert set(review.action_ids) == {item.id for item in items}

    trend_state = await storage.get_eval_trend_state("action_agent")
    assert trend_state.total_runs_recorded == 1

    heartbeat = await storage.get_workflow_heartbeat("action_agent")
    assert heartbeat is not None and heartbeat.id == run.id

    active_leases = await storage.list_active_leases()
    assert not any(lease.workflow_name == "action_agent" for lease in active_leases)

    await storage.close()


@pytest.mark.asyncio
async def test_action_agent_synthesizes_evidence_refs_for_legacy_articles(
    test_settings: Settings,
) -> None:
    storage = LocalFileStorageRepository(test_settings.local_data_dir)
    await storage.ensure_seeded()
    legacy_article = _make_article(
        article_id="art-legacy-no-evrefs",
        with_evidence_refs=False,
    )
    await storage.save_article(legacy_article)

    seen_evidence_ids: list[str] = []

    def _capture_builder(sys_text: str, bundle: dict[str, Any], attempt: int) -> dict[str, Any]:
        seen_evidence_ids.extend(bundle["context"].get("valid_evidence_ids") or [])
        return _valid_commercial_ae_draft(sys_text, bundle, attempt)

    llm, _ = make_test_llm(test_settings, custom_draft_builder=_capture_builder)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        source_type="article",
        source_id=legacy_article.id,
        llm=llm,
        decision_client=decision,
    )
    assert run.status == "succeeded"
    assert run.artifacts_created == 3
    assert seen_evidence_ids == ["ev-src-1"]

    await storage.close()


@pytest.mark.asyncio
async def test_action_agent_weekly_trend_review_generates_docx_and_html(
    test_settings: Settings,
) -> None:
    storage = LocalFileStorageRepository(test_settings.local_data_dir)
    await storage.ensure_seeded()

    episode = PodcastEpisode(
        id="ep-2026-w50",
        title="Outside-in Insights Weekly — Week of December 14, 2026",
        week_label="Week of December 14, 2026",
        voice_name="Andrew",
        voice_id="en-US-AndrewMultilingualNeural",
        voice_region="US",
        voice_locale="en-US",
        voice_family="Multilingual",
        greeting_text="Hi friend, this is Andrew.",
        closing_text="See you next week!",
        summary="Weekly insurance roundup.",
        story_count=1,
        stories=[
            PodcastStorySegment(
                article_id="art-scs-001",
                title="Midwest Severe Convective Storm Severity Trends",
                published_at="2026-12-12T10:00:00Z",
                topics=["Catastrophe Risk", "Reinsurance"],
                importance_score=88.0,
                script_text="Severe convective storms are driving elevated loss severity.",
            )
        ],
        audio_blob_path="podcasts/audio/ep-2026-w50.mp3",
        audio_url="/api/podcasts/ep-2026-w50/audio",
        trends_to_watch=PodcastTrendsSegment(
            title="Trends to Watch",
            transition_in="Looking ahead with Trends to Watch.",
            spoken_script=(
                "Severe convective storm loss frequency rose 18% year-over-year across Midwest commercial "
                "property portfolios, pressuring working-layer catastrophe retentions."
            ),
            claims=[
                ClaimCitation(
                    sentence="Severe convective storm loss frequency rose 18% year-over-year across Midwest commercial property portfolios.",
                    evidence_ids=["ev-trend-scs-1"],
                    section="trends_to_watch",
                )
            ],
            evidence_refs=[
                EvidenceSummaryRef(
                    id="ev-trend-scs-1",
                    claim="Midwest commercial severe convective storm frequency increased 18% YoY.",
                    quote="Commercial SCS frequency climbed 18% year-over-year across Midwest portfolios.",
                    url="https://www.swissre.com/institute/scs-trend-2026",
                    title="Swiss Re Secondary Peril Monitor",
                    domain="swissre.com",
                    reported_published_at="2026-12-13",
                    facet="catastrophe",
                )
            ],
        ),
    )
    await storage.save_podcast_episode_with_retention(episode, b"ID3fake-mp3-bytes", max_episodes=4)

    def _actuary_draft(_sys: str, bundle: dict[str, Any], _attempt: int) -> dict[str, Any]:
        ctx = bundle["context"]
        assert ctx["source"]["source_type"] == "weekly_trend"
        assert ctx["source"]["source_id"] == episode.id
        ev_id = ctx["valid_evidence_ids"][0]
        return {
            "relevant": True,
            "no_action_rationale": "",
            "used_internet": False,
            "actions": [
                {
                    "action_type": "proposal_doc",
                    "title": "Q2 IBNR Sensitivity & SCS Treaty Attachment Memo",
                    "rationale": (
                        "Prepared draft actuarial memo awaiting Marcus's approval ahead of the "
                        "Q2 Reserve Committee and Northstar Re treaty review."
                    ),
                    "workspace_context_used": [
                        "SharePoint: 2026 Cat Treaty Attachment Summary",
                        "Outlook: CFO Q2 Reserve Committee agenda",
                    ],
                    "evidence_ids": [ev_id],
                    "payload": {
                        "document_title": "Q2 Reserve Sensitivity — Midwest SCS Frequency Uplift",
                        "document_kind": "Actuarial Sensitivity Memo",
                        "audience": "Katherine Wu (CFO) & Reserve Committee",
                        "sharepoint_library_id": "lib-reserves-pricing",
                        "executive_summary": (
                            "Weekly secondary-peril trend analysis indicates an 18% year-over-year rise in "
                            "Midwest commercial severe convective storm frequency, increasing working-layer "
                            "exposure below Crestline's $45M XOL attachment point."
                        ),
                        "sections": [
                            {
                                "heading": "Working-Layer Retention & Combined Ratio Impact",
                                "body": "Higher Midwest SCS frequency increases retained attritional catastrophe load prior to XOL recovery.",
                                "bullets": [
                                    "Stress-test Q2 IBNR reserves under +15% and +20% SCS frequency scenarios.",
                                    "Benchmark Cat Model v4.2 uplifts against Q1 paid-to-incurred emergence.",
                                ],
                                "citation_ids": [ev_id],
                            },
                            {
                                "heading": "Mid-Year Reinsurance & Underwriting Coordination",
                                "body": "Share aggregate stop-loss exhibits with Northstar Re Advisory and align Midwest deductible schedules.",
                                "bullets": [
                                    "Prepare aggregate cover pricing scenarios with Jonathan Reid.",
                                    "Confirm Midwest percentage wind/hail deductible adequacy with Owen Grant.",
                                ],
                                "citation_ids": [ev_id],
                            },
                        ],
                        "recommended_next_steps": [
                            "Circulate Q2 IBNR stress table to CFO Katherine Wu before Reserve Committee.",
                            "Request aggregate protection quotes from Northstar Re Advisory.",
                        ],
                    },
                },
                {
                    "action_type": "sharepoint_brief",
                    "title": "Secondary Peril Frequency Advisory — Q2 Pricing Baseline",
                    "rationale": (
                        "Prepared draft SharePoint advisory awaiting Marcus's approval to keep actuarial "
                        "and underwriting teams aligned on updated SCS loss trends."
                    ),
                    "workspace_context_used": ["SharePoint: Actuarial & Enterprise Risk Library"],
                    "evidence_ids": [ev_id],
                    "payload": {
                        "page_title": "Midwest SCS Frequency Trend — Actuarial Advisory",
                        "category": "Actuarial Advisory",
                        "sharepoint_library_id": "lib-treaty-risk",
                        "summary": (
                            "Summary of the 18% YoY Midwest severe convective storm frequency increase "
                            "and recommended Q2 pricing and treaty attachment guardrails."
                        ),
                        "sections": [
                            {
                                "heading": "Key Signals for Q2 Pricing & Treaty Planning",
                                "body": "Working-layer catastrophe volatility requires disciplined deductible attachment and updated Cat Model v4.2 calibration.",
                                "bullets": [
                                    "Track Midwest commercial property loss ratios weekly.",
                                    "Review aggregate treaty options ahead of renewal.",
                                ],
                                "citation_ids": [ev_id],
                            }
                        ],
                        "recommended_next_steps": [
                            "Review updated loss-ratio baseline at next Actuarial Cat Modeling sync."
                        ],
                    },
                },
            ],
        }

    llm, _ = make_test_llm(test_settings, custom_draft_builder=_actuary_draft)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_action_agent(
        test_settings,
        storage,
        persona_id="chief_risk_actuary",
        source_type="weekly_trend",
        source_id=episode.id,
        llm=llm,
        decision_client=decision,
    )

    assert run.status == "succeeded"
    assert run.artifacts_created == 2

    items = await storage.list_action_items(
        persona_id="chief_risk_actuary",
        source_type="weekly_trend",
        source_id=episode.id,
    )
    assert len(items) == 2
    by_type = {i.action_type: i for i in items}

    docx_bytes = await storage.read_action_artifact_bytes(by_type["proposal_doc"].artifact.storage_key)  # type: ignore[union-attr]
    assert docx_bytes is not None
    doc = Document(io.BytesIO(docx_bytes))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "Midwest SCS Frequency Uplift" in full_text

    html_bytes = await storage.read_action_artifact_bytes(by_type["sharepoint_brief"].artifact.storage_key)  # type: ignore[union-attr]
    assert html_bytes is not None
    html_text = html_bytes.decode("utf-8")
    assert "<!DOCTYPE html>" in html_text
    assert "<script" not in html_text.lower()

    review = await storage.find_action_review("chief_risk_actuary", "weekly_trend", episode.id)
    assert review is not None and review.status == "completed"

    await storage.close()


@pytest.mark.asyncio
async def test_action_agent_genuine_no_action_needed_path(test_settings: Settings) -> None:
    storage = LocalFileStorageRepository(test_settings.local_data_dir)
    await storage.ensure_seeded()
    article = _make_article(
        article_id="art-marine-cargo-niche",
        title="Baltic Bulk Carrier Hull Classification Rule Revision",
    )
    await storage.save_article(article)

    def _no_action_draft(_sys: str, _bundle: dict[str, Any], _attempt: int) -> dict[str, Any]:
        return {
            "relevant": False,
            "no_action_rationale": (
                "Ocean bulk-carrier hull classification rules fall outside Crestline's commercial "
                "property, parametric wind/flood, excess cyber, and regional fleet portfolio."
            ),
            "actions": [],
            "used_internet": False,
        }

    llm, _ = make_test_llm(test_settings, custom_draft_builder=_no_action_draft)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        source_type="article",
        source_id=article.id,
        llm=llm,
        decision_client=decision,
    )

    assert run.status == "succeeded"
    assert run.artifacts_created == 0
    assert run.details["no_action_reviews"] == 1
    assert await storage.list_action_items(persona_id="commercial_ae") == []

    review = await storage.find_action_review("commercial_ae", "article", article.id)
    assert review is not None
    assert review.status == "no_action_needed"
    assert "bulk-carrier" in review.no_action_rationale

    await storage.close()


@pytest.mark.asyncio
async def test_action_agent_idle_tick_and_round_robin_fairness(test_settings: Settings) -> None:
    storage = LocalFileStorageRepository(test_settings.local_data_dir)
    await storage.ensure_seeded()

    # Save one low-score ineligible article first: idle tick should make ZERO LLM / eval calls.
    low_article = _make_article(
        article_id="art-low-priority",
        title="Minor Regional Trade Association Conference Summary",
        importance_score=35.0,
        novelty_score=30,
        breadth_score=30,
        is_top_story=False,
    )
    await storage.save_article(low_article)

    recorded_decision_reqs: list[dict[str, Any]] = []
    llm, fake_chat = make_test_llm(
        test_settings,
        custom_draft_builder=lambda _s, _b, _a: {
            "relevant": False,
            "no_action_rationale": "Routine summary does not require follow-up work for this persona.",
            "actions": [],
            "used_internet": False,
        },
    )
    decision = make_decision_client(
        test_settings,
        always_pass=True,
        recorded_requests=recorded_decision_reqs,
    )

    idle_run = await run_action_agent(test_settings, storage, llm=llm, decision_client=decision)
    assert idle_run.status == "succeeded"
    assert idle_run.artifacts_created == 0
    assert idle_run.details["idle"] is True
    assert len(fake_chat.prompts_seen) == 0
    assert len(recorded_decision_reqs) == 0

    # Now add 1 eligible article and run 3 scheduled ticks (default max_items=1):
    # round-robin fairness should review all 3 distinct personas (1 per tick), then 4th tick is idle!
    eligible = _make_article(article_id="art-eligible-rr")
    await storage.save_article(eligible)

    reviewed_personas: list[str] = []
    for _ in range(3):
        tick_run = await run_action_agent(test_settings, storage, llm=llm, decision_client=decision)
        assert tick_run.status == "succeeded"
        assert tick_run.details["reviews_processed"] == 1
        reviewed_personas.append(tick_run.details["reviews"][0]["persona_id"])

    assert set(reviewed_personas) == {"commercial_ae", "chief_risk_actuary", "regulatory_counsel"}

    prompts_before_idle = len(fake_chat.prompts_seen)
    reqs_before_idle = len(recorded_decision_reqs)
    fourth_tick = await run_action_agent(test_settings, storage, llm=llm, decision_client=decision)
    assert fourth_tick.status == "succeeded"
    assert fourth_tick.details["idle"] is True
    assert len(fake_chat.prompts_seen) == prompts_before_idle
    assert len(recorded_decision_reqs) == reqs_before_idle

    # Force re-review when all pairs are already completed cleanly re-reviews top eligible source.
    forced_run = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        force=True,
        max_items=1,
        llm=llm,
        decision_client=decision,
    )
    assert forced_run.status == "succeeded"
    assert forced_run.details["reviews_processed"] == 1
    assert len(fake_chat.prompts_seen) == prompts_before_idle + 1

    await storage.close()


@pytest.mark.asyncio
async def test_action_agent_pre_eval_validator_catches_bad_draft_and_repairs_on_attempt_2(
    test_settings: Settings,
) -> None:
    storage = LocalFileStorageRepository(test_settings.local_data_dir)
    await storage.ensure_seeded()
    article = _make_article(article_id="art-validator-repair")
    await storage.save_article(article)

    workspace = await storage.get_persona_workspace("commercial_ae")
    busy_event = workspace.calendar_events[0]

    def _bad_then_good_draft(sys_text: str, bundle: dict[str, Any], attempt: int) -> dict[str, Any]:
        if attempt == 1:
            # Violates 3 deterministic rules simultaneously:
            # 1) meta-demo word "hypothetical" in title & payload
            # 2) fabricated evidence_id not in source evidence_refs
            # 3) conflicting calendar slot overlapping existing workspace meeting!
            return {
                "relevant": True,
                "no_action_rationale": "",
                "used_internet": False,
                "actions": [
                    {
                        "action_type": "calendar_invite",
                        "title": "Hypothetical Harborline Renewal Meeting",
                        "rationale": "Prepared draft awaiting approval.",
                        "evidence_ids": ["ev-fabricated-999"],
                        "payload": {
                            "subject": "Hypothetical Gulf Flood Walkthrough",
                            "start_iso": busy_event.start_iso,
                            "end_iso": busy_event.end_iso,
                            "location": "Microsoft Teams",
                            "attendees": [
                                {
                                    "name": "David Morales",
                                    "email": "david.morales@harborline-logistics.example",
                                }
                            ],
                            "agenda": ["Discuss flood deductibles"],
                        },
                    }
                ],
            }
        # Attempt 2: verify critique arrived in prompt and return fully valid draft!
        prompt = bundle["prompt"]
        assert "hypothetical" in prompt.lower()
        assert "ev-fabricated-999" in prompt
        assert "conflict" in prompt.lower()
        return _valid_commercial_ae_draft(sys_text, bundle, attempt)

    recorded_decision_reqs: list[dict[str, Any]] = []
    llm, _ = make_test_llm(test_settings, custom_draft_builder=_bad_then_good_draft)
    decision = make_decision_client(
        test_settings,
        always_pass=True,
        recorded_requests=recorded_decision_reqs,
    )

    run = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        source_type="article",
        source_id=article.id,
        llm=llm,
        decision_client=decision,
    )

    assert run.status == "succeeded"
    assert run.revisions == 1
    assert run.artifacts_created == 3
    # Attempt 1 was blocked deterministically BEFORE calling Decision-1.1; only attempt 2 called Decision-1.1!
    assert len(recorded_decision_reqs) == 1
    assert run.details["trace"][0]["deterministic_validator"] is True
    assert run.details["trace"][0]["passed"] is False
    assert run.details["trace"][1]["passed"] is True

    await storage.close()


@pytest.mark.asyncio
async def test_action_agent_three_strike_quarantine_and_requeue_restores_eligibility(
    test_settings: Settings,
) -> None:
    storage = LocalFileStorageRepository(test_settings.local_data_dir)
    await storage.ensure_seeded()
    article = _make_article(article_id="art-quarantine-test")
    await storage.save_article(article)

    llm, fake_chat = make_test_llm(test_settings, custom_draft_builder=_valid_commercial_ae_draft)
    failing_decision = make_decision_client(test_settings, always_pass=False)

    # Strike 1 -> status="failed", attempt_count=1, exponential backoff = 15 minutes
    run1 = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        llm=llm,
        decision_client=failing_decision,
    )
    assert run1.status == "needs_review"
    rev1 = await storage.find_action_review("commercial_ae", "article", article.id)
    assert rev1 is not None
    assert rev1.status == "failed"
    assert rev1.attempt_count == 1
    assert rev1.next_retry_after is not None
    assert rev1.next_retry_after > datetime.now(UTC) + timedelta(minutes=10)

    # Immediate non-forced tick respects backoff and makes zero LLM calls
    prompts_before_skip = len(fake_chat.prompts_seen)
    backoff_tick = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        llm=llm,
        decision_client=failing_decision,
    )
    assert backoff_tick.details["idle"] is True
    assert backoff_tick.details["backoff_skipped"] == 1
    assert len(fake_chat.prompts_seen) == prompts_before_skip

    # Expire backoff and trigger Strike 2 -> status="failed", attempt_count=2, backoff = 30 minutes
    await storage.save_action_review(
        rev1.model_copy(update={"next_retry_after": datetime.now(UTC) - timedelta(minutes=1)})
    )
    run2 = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        llm=llm,
        decision_client=failing_decision,
    )
    assert run2.status == "needs_review"
    rev2 = await storage.find_action_review("commercial_ae", "article", article.id)
    assert rev2 is not None
    assert rev2.status == "failed"
    assert rev2.attempt_count == 2
    assert rev2.next_retry_after is not None
    assert rev2.next_retry_after > datetime.now(UTC) + timedelta(minutes=25)

    # Expire backoff and trigger Strike 3 -> status="quarantined" + UserNotification!
    await storage.save_action_review(
        rev2.model_copy(update={"next_retry_after": datetime.now(UTC) - timedelta(minutes=1)})
    )
    run3 = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        llm=llm,
        decision_client=failing_decision,
    )
    assert run3.status == "needs_review"
    assert len(run3.details["quarantined_review_ids"]) == 1
    assert len(run3.details["quarantine_notification_ids"]) == 1

    rev3 = await storage.find_action_review("commercial_ae", "article", article.id)
    assert rev3 is not None
    assert rev3.status == "quarantined"
    assert rev3.attempt_count == 3
    assert rev3.quarantined_at is not None

    notifications = await storage.list_notifications(include_acknowledged=True)
    quarantine_notifs = [n for n in notifications if n.kind == "action_review_quarantined"]
    assert len(quarantine_notifs) == 1
    assert quarantine_notifs[0].severity == "action_required"
    assert quarantine_notifs[0].agent_name == "action_agent"
    assert quarantine_notifs[0].action_review_id == rev3.id

    # Quarantined review is skipped on subsequent non-forced ticks
    prompts_before_q_skip = len(fake_chat.prompts_seen)
    q_skip_run = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        llm=llm,
        decision_client=failing_decision,
    )
    assert q_skip_run.details["idle"] is True
    assert q_skip_run.details["quarantined_skipped"] == 1
    assert len(fake_chat.prompts_seen) == prompts_before_q_skip

    # Requeue restores immediate eligibility, and a passing Decision-1.1 completes the review!
    requeued = await storage.requeue_action_review(rev3.id)
    assert requeued is not None
    assert requeued.attempt_count == 0
    assert requeued.next_retry_after is None
    assert requeued.quarantined_at is None

    passing_decision = make_decision_client(test_settings, always_pass=True)
    recovered_run = await run_action_agent(
        test_settings,
        storage,
        persona_id="commercial_ae",
        llm=llm,
        decision_client=passing_decision,
    )
    assert recovered_run.status == "succeeded"
    assert recovered_run.artifacts_created == 3
    final_rev = await storage.get_action_review(rev3.id)
    assert final_rev is not None and final_rev.status == "completed"

    await storage.close()


@pytest.mark.asyncio
async def test_action_agent_single_flight_lease_skips_overlapping_run(test_settings: Settings) -> None:
    storage = LocalFileStorageRepository(test_settings.local_data_dir)
    await storage.ensure_seeded()
    await storage.save_article(_make_article(article_id="art-lease-test"))

    acquired = await storage.acquire_workflow_lease("action_agent", "other-active-run", ttl_seconds=300)
    assert acquired is True

    recorded_decision_reqs: list[dict[str, Any]] = []
    llm, fake_chat = make_test_llm(test_settings, custom_draft_builder=_valid_commercial_ae_draft)
    decision = make_decision_client(
        test_settings,
        always_pass=True,
        recorded_requests=recorded_decision_reqs,
    )

    run = await run_action_agent(test_settings, storage, llm=llm, decision_client=decision)
    assert run.status == "succeeded"
    assert run.artifacts_created == 0
    assert "lease held" in run.summary.lower()
    assert run.details["skipped"] is True
    assert run.details["reason"] == "lease_held"
    assert len(fake_chat.prompts_seen) == 0
    assert len(recorded_decision_reqs) == 0

    # Confirm the other run's lease was NOT disturbed or released.
    leases = await storage.list_active_leases()
    assert any(
        lease.workflow_name == "action_agent" and lease.owner_run_id == "other-active-run" for lease in leases
    )

    heartbeat = await storage.get_workflow_heartbeat("action_agent")
    assert heartbeat is not None and heartbeat.id == run.id

    await storage.close()


@pytest.mark.asyncio
async def test_action_agent_enforces_strictly_offline_tools_and_valid_open_slots(
    test_settings: Settings,
) -> None:
    storage = LocalFileStorageRepository(test_settings.local_data_dir)
    await storage.ensure_seeded()
    base_tools = build_action_agent_storage_tools(storage)
    tool_names = {t.name for t in base_tools.as_list()}
    assert tool_names == {
        "read_goals",
        "read_agent_addendums",
        "read_storage_artifact",
        "write_storage_artifact",
        "read_persona_workspace",
        "list_recent_actions_for_persona",
    }

    @tool(name="search_web_forbidden", description="Disallowed online tool.")
    async def search_web_forbidden(query: str) -> str:
        return query

    bad_toolset = StorageToolSet(
        read_goals=base_tools.read_goals,
        read_agent_addendums=base_tools.read_agent_addendums,
        read_storage_artifact=base_tools.read_storage_artifact,
        write_storage_artifact=base_tools.write_storage_artifact,
        extras=(search_web_forbidden,),
    )
    llm, _ = make_test_llm(test_settings)
    with pytest.raises(ValueError, match="strictly offline"):
        ActionAgent(llm=llm, storage_tools=bad_toolset)

    # Verify unknown persona_id raises ValueError cleanly
    decision = make_decision_client(test_settings, always_pass=True)
    with pytest.raises(ValueError, match="Unknown persona_id"):
        await run_action_agent(
            test_settings,
            storage,
            persona_id="unknown_role",
            llm=llm,
            decision_client=decision,
        )

    # Verify computed open calendar slots never conflict with workspace events and fall on weekdays
    now = datetime.now(UTC)
    for persona in await storage.list_personas():
        ws = await storage.get_persona_workspace(persona.id)
        slots = compute_open_calendar_slots(ws, reference_now=now)
        assert len(slots) >= 5
        for slot in slots:
            s_dt = datetime.fromisoformat(slot["start_iso"].replace("Z", "+00:00"))
            e_dt = datetime.fromisoformat(slot["end_iso"].replace("Z", "+00:00"))
            assert s_dt.weekday() < 5
            assert s_dt.hour >= 8 and e_dt.hour <= 18
            for ev in ws.calendar_events:
                ev_s = datetime.fromisoformat(ev.start_iso.replace("Z", "+00:00"))
                ev_e = datetime.fromisoformat(ev.end_iso.replace("Z", "+00:00"))
                assert not (s_dt < ev_e and e_dt > ev_s)

    await storage.close()
