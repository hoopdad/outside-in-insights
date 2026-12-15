"""Unit tests for offline Persona Action Agent artifact builders."""

from __future__ import annotations

import email
import hashlib
import io
import re
from typing import Any

import docx
import pptx
import pytest
from pydantic import BaseModel

from outside_in_agents.helpers.action_artifacts import (
    CONTENT_TYPE_DOCX,
    CONTENT_TYPE_EML,
    CONTENT_TYPE_ICS,
    CONTENT_TYPE_PPTX,
    CONTENT_TYPE_SHAREPOINT_HTML,
    CONTENT_TYPE_TEAMS_MD,
    GeneratedArtifact,
    materialize_action_artifact,
    sanitize_filename,
)

FORBIDDEN_META_WORDS = ("hypothetical", "simulated", "fictional")


@pytest.fixture
def sample_persona() -> dict[str, Any]:
    return {
        "id": "commercial_ae",
        "name": "Elena Vance",
        "role": "Commercial Account Executive",
        "company": "Crestline Specialty Insurance",
        "email": "elena.vance@crestline-ins.example",
    }


@pytest.fixture
def sample_source() -> dict[str, Any]:
    return {
        "id": "art-2026-0510-convective",
        "source_type": "article",
        "title": "Mid-Market Commercial Property Deductibles Jump After Q1 Convective Storms",
        "published_at": "2026-05-10T12:00:00Z",
        "url": "https://reuters.example/insurance/convective-storm-deductibles-2026",
    }


@pytest.fixture
def sample_evidence_refs() -> list[dict[str, Any]]:
    return [
        {
            "id": "ev-001",
            "claim": "US severe convective storm insured losses exceeded $18B in Q1 2026.",
            "quote": "Insured losses from severe convective storms reached $18.4 billion in Q1.",
            "url": "https://insurancejournal.example/news/q1-convective-losses-2026",
            "title": "Q1 Severe Convective Storm Losses Reach $18.4B",
            "domain": "insurancejournal.example",
            "reported_published_at": "2026-05-08",
        },
        {
            "id": "ev-002",
            "claim": "Mid-market coastal property renewals are seeing 2% to 5% named-storm deductibles.",
            "quote": "Underwriters pushed percentage wind/hail deductibles to 2%-5% across Gulf and Midwest hubs.",
            "url": "https://artemis.example/parametric-deductible-buydown-demand",
            "title": "Parametric Deductible Buydowns Gain Mid-Market Adoption",
            "domain": "artemis.example",
            "reported_published_at": "2026-05-09",
        },
    ]


def _extract_pptx_slide_text(slide: Any) -> str:
    parts: list[str] = []
    for shape in slide.shapes:
        if shape.has_text_frame:
            parts.append(shape.text_frame.text)
    return "\n".join(parts)


def _assert_artifact_envelope(artifact: GeneratedArtifact, *, ext: str, content_type: str) -> None:
    assert isinstance(artifact, GeneratedArtifact)
    assert artifact.filename.endswith(f".{ext}")
    assert len(artifact.filename) <= 80
    assert artifact.content_type == content_type
    assert artifact.size_bytes == len(artifact.data)
    assert artifact.size_bytes > 0
    assert artifact.sha256 == hashlib.sha256(artifact.data).hexdigest()


def _assert_no_forbidden_words(text: str) -> None:
    lowered = text.lower()
    for word in FORBIDDEN_META_WORDS:
        assert word not in lowered, f"Forbidden meta word {word!r} leaked into generated artifact"


# ---------------------------------------------------------------------------
# 1. PowerPoint Pitch Deck (.pptx)
# ---------------------------------------------------------------------------


def test_materialize_pitch_deck_pptx(
    sample_persona: dict[str, Any],
    sample_source: dict[str, Any],
    sample_evidence_refs: list[dict[str, Any]],
) -> None:
    payload = {
        "deck_title": "Harborline Logistics — CrestGuard Parametric Deductible Strategy",
        "subtitle": "Closing Gulf & Midwest Wind/Hail Retention Gaps Before Q3 Renewal",
        "audience": "Harborline Logistics CFO & Alder & Birch Risk Partners",
        "slides": [
            {
                "title": "Market Shift: Rising Convective Storm Retentions",
                "subtitle": "Q1 severe convective storm losses are reshaping mid-market renewal terms.",
                "bullets": [
                    "Q1 2026 insured convective storm losses topped $18.4B across core logistics corridors.",
                    "Standard property carriers now impose 2% to 5% wind/hail deductibles on warehouse schedules.",
                    "Unfunded retention exposure threatens Harborline's Q3 working-capital reserves.",
                ],
                "speaker_notes": "Open by connecting Q1 industry loss numbers directly to Harborline's Houston and Dallas hubs.",
                "citation_ids": ["ev-001", "ev-002"],
            },
            {
                "title": "CrestGuard Parametric Wind & Flood Solution",
                "bullets": [
                    "Index-triggered payouts settle within 14 days of verified NOAA wind or gauge thresholds.",
                    "Pairs cleanly alongside primary property policies without sublimit disputes.",
                ],
                "speaker_notes": "Walk through the 14-day settlement cycle and confirm capacity with Underwriting.",
                "citation_ids": ["ev-002"],
            },
        ],
    }

    artifact = materialize_action_artifact(
        action_type="pitch_deck",
        title="Harborline Parametric Deck",
        payload=payload,
        persona=sample_persona,
        source=sample_source,
        evidence_refs=sample_evidence_refs,
    )

    _assert_artifact_envelope(artifact, ext="pptx", content_type=CONTENT_TYPE_PPTX)

    prs = pptx.Presentation(io.BytesIO(artifact.data))
    assert round(prs.slide_width.inches, 3) == 13.333
    assert round(prs.slide_height.inches, 3) == 7.5
    # 1 cover + 2 content + 1 references slide
    assert len(prs.slides) == 4

    cover_text = _extract_pptx_slide_text(prs.slides[0])
    assert "Harborline Logistics — CrestGuard Parametric Deductible Strategy" in cover_text
    assert "Elena Vance" in cover_text
    assert "Crestline Specialty Insurance" in cover_text

    slide2_text = _extract_pptx_slide_text(prs.slides[1])
    assert "Market Shift: Rising Convective Storm Retentions" in slide2_text
    assert "$18.4B" in slide2_text
    assert "[C1] [C2]" in slide2_text
    slide2_notes = prs.slides[1].notes_slide.notes_text_frame.text
    assert "Houston and Dallas hubs" in slide2_notes

    slide3_text = _extract_pptx_slide_text(prs.slides[2])
    assert "CrestGuard Parametric Wind & Flood Solution" in slide3_text
    assert "14 days" in slide3_text
    slide3_notes = prs.slides[2].notes_slide.notes_text_frame.text
    assert "14-day settlement cycle" in slide3_notes

    ref_text = _extract_pptx_slide_text(prs.slides[3])
    assert "Verified Market Evidence & References" in ref_text
    assert "[C1]" in ref_text
    assert "insurancejournal.example" in ref_text
    assert "Q1 Severe Convective Storm Losses Reach $18.4B" in ref_text
    assert "https://insurancejournal.example/news/q1-convective-losses-2026" in ref_text
    assert "2026-05-08" in ref_text
    assert "[C2]" in ref_text

    full_deck_text = "\n".join(
        _extract_pptx_slide_text(s) + "\n" + s.notes_slide.notes_text_frame.text for s in prs.slides
    )
    _assert_no_forbidden_words(full_deck_text)

    # Verify text boxes on every slide are non-overlapping
    for slide in prs.slides:
        text_boxes = [
            (s.left, s.top, s.left + s.width, s.top + s.height)
            for s in slide.shapes
            if s.shape_type == pptx.enum.shapes.MSO_SHAPE_TYPE.TEXT_BOX
        ]
        for i, a in enumerate(text_boxes):
            for b in text_boxes[i + 1 :]:
                overlaps_x = a[0] < b[2] and b[0] < a[2]
                overlaps_y = a[1] < b[3] and b[1] < a[3]
                assert not (overlaps_x and overlaps_y), f"Overlapping textboxes: {a} vs {b}"


# ---------------------------------------------------------------------------
# 2. Word Proposal / Memo (.docx)
# ---------------------------------------------------------------------------


def test_materialize_proposal_docx(
    sample_persona: dict[str, Any],
    sample_source: dict[str, Any],
    sample_evidence_refs: list[dict[str, Any]],
) -> None:
    payload = {
        "document_title": "CrestGuard Parametric Coverage Proposal — Harborline Logistics",
        "subtitle": "Structured Wind & Flood Retention Buydown for 2026 Renewal",
        "document_kind": "Commercial Product Proposal",
        "audience": "Jordan Patel, CFO — Harborline Logistics",
        "executive_summary": (
            "Severe convective storm losses in Q1 2026 have driven standard commercial property "
            "wind/hail deductibles to 2%-5%. CrestGuard Parametric fills this retention gap with "
            "rapid, objective index-based liquidity."
        ),
        "sections": [
            {
                "heading": "Exposure Assessment & Renewal Context",
                "body": "Harborline operates six distribution centers across convective-storm corridors.",
                "bullets": [
                    "Primary property renewal indicates a 3% named-storm deductible increase.",
                    "Uninsured single-event exposure could exceed $2.4M per facility.",
                ],
                "citation_ids": ["ev-001", "ev-002"],
            },
            {
                "heading": "Proposed CrestGuard Program Structure",
                "body": "A $5M aggregate parametric limit triggered by verified wind-speed and rainfall indices.",
                "bullets": [
                    "Automated payout calculation within 14 business days.",
                    "Flexible proceeds usable for deductibles, expedited freight, and temporary warehousing.",
                ],
                "citation_ids": ["ev-002"],
            },
        ],
        "recommended_next_steps": [
            "Confirm updated facility geocodes and insured values with Alder & Birch Risk Partners.",
            "Finalize indicative parametric pricing with Crestline Underwriting by May 18.",
            "Host a 30-minute CFO walkthrough prior to binding primary property renewal.",
        ],
    }

    artifact = materialize_action_artifact(
        action_type="proposal_doc",
        title="Harborline Proposal",
        payload=payload,
        persona=sample_persona,
        source=sample_source,
        evidence_refs=sample_evidence_refs,
    )

    _assert_artifact_envelope(artifact, ext="docx", content_type=CONTENT_TYPE_DOCX)

    doc = docx.Document(io.BytesIO(artifact.data))
    para_texts = [p.text for p in doc.paragraphs if p.text.strip()]
    joined_paras = "\n".join(para_texts)

    assert "CrestGuard Parametric Coverage Proposal — Harborline Logistics" in joined_paras
    assert "Executive Summary" in para_texts
    assert "rapid, objective index-based liquidity" in joined_paras
    assert "Exposure Assessment & Renewal Context" in para_texts
    assert "Proposed CrestGuard Program Structure" in para_texts
    assert "Recommended Next Steps" in para_texts
    assert "Finalize indicative parametric pricing with Crestline Underwriting by May 18." in joined_paras
    assert "Verified Market Evidence" in para_texts

    # Header & footer branding
    header_text = "\n".join(p.text for p in doc.sections[0].header.paragraphs)
    footer_text = "\n".join(p.text for p in doc.sections[0].footer.paragraphs)
    assert "CRESTLINE SPECIALTY INSURANCE" in header_text
    assert "Elena Vance" in footer_text

    # Metadata table + Evidence table
    assert len(doc.tables) == 2
    meta_table_text = "\n".join(cell.text for row in doc.tables[0].rows for cell in row.cells)
    assert "Prepared By" in meta_table_text
    assert "Elena Vance" in meta_table_text
    assert "Jordan Patel, CFO" in meta_table_text
    assert "Commercial Product Proposal" in meta_table_text

    ev_table = doc.tables[1]
    ev_headers = [c.text for c in ev_table.rows[0].cells]
    assert ev_headers == ["ID", "Claim / Excerpt", "Source Domain", "URL"]
    assert len(ev_table.rows) == 3  # header + 2 evidence rows
    ev_text = "\n".join(cell.text for row in ev_table.rows for cell in row.cells)
    assert "[C1]" in ev_text
    assert "insurancejournal.example" in ev_text
    assert "https://insurancejournal.example/news/q1-convective-losses-2026" in ev_text
    assert "[C2]" in ev_text

    _assert_no_forbidden_words(
        joined_paras + "\n" + meta_table_text + "\n" + ev_text + "\n" + header_text + "\n" + footer_text
    )


# ---------------------------------------------------------------------------
# 3. Calendar Invitation (.ics — RFC 5545)
# ---------------------------------------------------------------------------


def test_materialize_calendar_invite_ics(
    sample_persona: dict[str, Any],
    sample_source: dict[str, Any],
    sample_evidence_refs: list[dict[str, Any]],
) -> None:
    payload = {
        "summary": "Harborline Renewal, Parametric Wind/Flood Review; Q3 Options",
        "start_iso": "2026-05-14T10:00:00-04:00",
        "end_iso": "2026-05-14T10:45:00-04:00",
        "location": "Microsoft Teams; Room 4B, Chicago",
        "attendees": [
            {"name": "Jordan Patel", "email": "jordan.patel@harborline-logistics.example"},
            "Maya Lin <maya.lin@alderbirch-brokers.example>",
        ],
        "description": "Review Q1 convective storm trends, deductible exposure; align on pricing.\nBring updated facility schedule.",
        "agenda": [
            "Q1 2026 convective storm loss impact, carrier deductibles, and retention gaps",
            "CrestGuard Parametric trigger mechanics; indicative limit options",
            "Underwriting timeline & next steps",
        ],
    }

    artifact = materialize_action_artifact(
        action_type="calendar_invite",
        title="Harborline Renewal Review",
        payload=payload,
        persona=sample_persona,
        source=sample_source,
        evidence_refs=sample_evidence_refs,
    )

    _assert_artifact_envelope(artifact, ext="ics", content_type=CONTENT_TYPE_ICS)

    raw_bytes = artifact.data
    assert b"\r\n" in raw_bytes
    stripped_crlf = raw_bytes.replace(b"\r\n", b"")
    assert b"\n" not in stripped_crlf
    assert b"\r" not in stripped_crlf

    raw_text = raw_bytes.decode("utf-8")
    physical_lines = raw_text.split("\r\n")
    assert physical_lines[-1] == ""  # trailing CRLF
    for line in physical_lines[:-1]:
        assert len(line.encode("utf-8")) <= 75, f"Line exceeds 75 octets: {line!r}"

    # Verify RFC 5545 escaping directly and after unfolding
    unfolded = raw_text.replace("\r\n ", "")
    assert "BEGIN:VCALENDAR\r\n" in raw_text
    assert "VERSION:2.0\r\n" in raw_text
    assert "PRODID:-//Crestline Specialty Insurance//Outside-in Insights//EN\r\n" in raw_text
    assert "METHOD:REQUEST\r\n" in raw_text
    assert "BEGIN:VEVENT\r\n" in raw_text
    assert "DTSTART:20260514T140000Z\r\n" in raw_text
    assert "DTEND:20260514T144500Z\r\n" in raw_text
    assert "STATUS:TENTATIVE\r\n" in raw_text
    assert 'ORGANIZER;CN="Elena Vance":mailto:elena.vance@crestline-ins.example' in unfolded
    assert 'ATTENDEE;CN="Jordan Patel";RSVP=TRUE:mailto:jordan.patel@harborline-logistics.example' in unfolded
    assert 'ATTENDEE;CN="Maya Lin";RSVP=TRUE:mailto:maya.lin@alderbirch-brokers.example' in unfolded
    assert r"SUMMARY:Harborline Renewal\, Parametric Wind/Flood Review\; Q3 Options" in unfolded
    assert r"LOCATION:Microsoft Teams\; Room 4B\, Chicago" in unfolded
    assert r"\," in unfolded
    assert r"\;" in unfolded
    assert r"\n" in unfolded
    assert "[C1]" in unfolded
    assert "insurancejournal.example" in unfolded
    assert "END:VEVENT\r\n" in raw_text
    assert "END:VCALENDAR\r\n" in raw_text

    _assert_no_forbidden_words(unfolded)


def test_calendar_invite_ics_folds_multibyte_utf8_within_75_octets(
    sample_persona: dict[str, Any],
    sample_source: dict[str, Any],
) -> None:
    artifact = materialize_action_artifact(
        action_type="calendar_invite",
        title="Résumé — Treaty Review",
        payload={
            "summary": "Résumé — Convective Storm Loss Review for €25M Excess Layer & Coastal Treaties",
            "start_iso": "2026-05-15T15:00:00Z",
            "duration_minutes": 30,
            "description": "Review €25M attachment point — café briefing with résumé metrics & naïve baseline; verify Q3 pricing, deductibles, and claims trends.",
        },
        persona=sample_persona,
        source=sample_source,
        evidence_refs=[],
    )
    raw = artifact.data.decode("utf-8")
    for line in raw.split("\r\n")[:-1]:
        assert len(line.encode("utf-8")) <= 75
    unfolded = raw.replace("\r\n ", "")
    assert "€25M" in unfolded
    assert "Résumé" in unfolded


# ---------------------------------------------------------------------------
# 4. Email Draft (.eml) with Companion Attachment
# ---------------------------------------------------------------------------


def test_materialize_email_draft_eml_with_pptx_attachment(
    sample_persona: dict[str, Any],
    sample_source: dict[str, Any],
    sample_evidence_refs: list[dict[str, Any]],
) -> None:
    companion_deck = materialize_action_artifact(
        action_type="pitch_deck",
        title="Harborline Parametric Overview",
        payload={
            "slides": [
                {
                    "title": "Executive Highlight",
                    "bullets": ["Parametric wind/flood buydown protects Q3 renewal cash flow."],
                    "speaker_notes": "Highlight speed of payout.",
                    "citation_ids": ["ev-001"],
                }
            ]
        },
        persona=sample_persona,
        source=sample_source,
        evidence_refs=sample_evidence_refs,
    )

    email_payload = {
        "to": [{"name": "Jordan Patel", "email": "jordan.patel@harborline-logistics.example"}],
        "cc": ["Maya Lin <maya.lin@alderbirch-brokers.example>"],
        "subject": "Protecting Harborline's Q3 Renewal Against Rising Storm Deductibles",
        "greeting": "Hi Jordan,",
        "body": (
            "Following Q1's $18.4B severe convective storm losses, commercial property carriers "
            "are raising percentage wind/hail deductibles across logistics hubs.\n\n"
            "I attached a concise CrestGuard Parametric briefing showing how we can cap your "
            "out-of-pocket retention before your Q3 renewal."
        ),
        "bullets": [
            "14-day index-triggered settlement after verified storm thresholds.",
            "Designed to sit cleanly underneath your primary property deductible.",
        ],
        "call_to_action": "Are you available Thursday at 10:00 AM ET for a 30-minute walkthrough?",
    }

    artifact = materialize_action_artifact(
        action_type="email_draft",
        title="Harborline Outreach Email",
        payload=email_payload,
        persona=sample_persona,
        source=sample_source,
        evidence_refs=sample_evidence_refs,
        companion_attachments=[companion_deck],
    )

    _assert_artifact_envelope(artifact, ext="eml", content_type=CONTENT_TYPE_EML)

    parsed = email.message_from_bytes(artifact.data)
    assert parsed["X-Unsent"] == "1"
    assert "elena.vance@crestline-ins.example" in (parsed["From"] or "")
    assert "jordan.patel@harborline-logistics.example" in (parsed["To"] or "")
    assert "maya.lin@alderbirch-brokers.example" in (parsed["Cc"] or "")
    assert parsed["Subject"] == "Protecting Harborline's Q3 Renewal Against Rising Storm Deductibles"
    assert parsed["Date"]
    assert parsed["Message-ID"]

    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[tuple[str, str, bytes]] = []
    for part in parsed.walk():
        ctype = part.get_content_type()
        disposition = (part.get_content_disposition() or "").lower()
        if disposition == "attachment":
            payload_bytes = part.get_payload(decode=True)
            assert isinstance(payload_bytes, bytes)
            attachments.append((part.get_filename() or "", ctype, payload_bytes))
        elif ctype == "text/plain":
            raw_p = part.get_payload(decode=True)
            assert isinstance(raw_p, bytes)
            plain_parts.append(raw_p.decode("utf-8"))
        elif ctype == "text/html":
            raw_h = part.get_payload(decode=True)
            assert isinstance(raw_h, bytes)
            html_parts.append(raw_h.decode("utf-8"))

    assert len(plain_parts) == 1
    assert len(html_parts) == 1
    assert "Hi Jordan," in plain_parts[0]
    assert "Elena Vance" in plain_parts[0]
    assert "[C1]" in plain_parts[0]

    assert "Crestline Specialty Insurance" in html_parts[0]
    assert "Elena Vance" in html_parts[0]
    assert "[C1]" in html_parts[0]
    assert "<script" not in html_parts[0].lower()

    assert len(attachments) == 1
    att_name, att_ctype, att_bytes = attachments[0]
    assert att_name == companion_deck.filename
    assert att_ctype == CONTENT_TYPE_PPTX
    assert att_bytes == companion_deck.data
    reloaded_deck = pptx.Presentation(io.BytesIO(att_bytes))
    assert len(reloaded_deck.slides) == 3

    _assert_no_forbidden_words(plain_parts[0] + "\n" + html_parts[0])


def test_email_draft_eml_without_attachments_escapes_html(
    sample_persona: dict[str, Any],
    sample_source: dict[str, Any],
    sample_evidence_refs: list[dict[str, Any]],
) -> None:
    artifact = materialize_action_artifact(
        action_type="email_draft",
        title="Underwriting Capacity Check",
        payload={
            "to": "underwriting.desk@crestline-ins.example",
            "subject": "Q2 Parametric Capacity <urgent>",
            "body": "Please confirm capacity for <script>alert(1)</script> coastal accounts.",
        },
        persona=sample_persona,
        source=sample_source,
        evidence_refs=sample_evidence_refs,
    )
    parsed = email.message_from_bytes(artifact.data)
    assert parsed["X-Unsent"] == "1"
    assert parsed.get_content_type() == "multipart/alternative"
    html_part = next(p for p in parsed.walk() if p.get_content_type() == "text/html")
    html_bytes = html_part.get_payload(decode=True)
    assert isinstance(html_bytes, bytes)
    html_body = html_bytes.decode("utf-8")
    assert "<script" not in html_body.lower()
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_body


# ---------------------------------------------------------------------------
# 5. Teams Message (.md)
# ---------------------------------------------------------------------------


def test_materialize_teams_message_md(
    sample_persona: dict[str, Any],
    sample_source: dict[str, Any],
    sample_evidence_refs: list[dict[str, Any]],
) -> None:
    payload = {
        "channel": "commercial-sales-desk",
        "mentions": ["Underwriting Desk", "@Regional Brokers"],
        "headline": "Q1 Convective Storm Deductible Spike — Parametric Capacity Check",
        "summary": "Mid-market logistics renewals are seeing 2%-5% wind/hail deductibles; requesting indicative Q2 CrestGuard capacity for Harborline.",
        "bullets": [
            "Target account: Harborline Logistics (6 hubs, Q3 renewal).",
            "Indicative structure: $5M aggregate wind/hail index buydown.",
        ],
        "call_to_action": "Please confirm Q2 capacity allocation by Friday 2 PM ET.",
    }

    artifact = materialize_action_artifact(
        action_type="teams_message",
        title="Commercial Sales Desk Ping",
        payload=payload,
        persona=sample_persona,
        source=sample_source,
        evidence_refs=sample_evidence_refs,
    )

    _assert_artifact_envelope(artifact, ext="md", content_type=CONTENT_TYPE_TEAMS_MD)

    md = artifact.data.decode("utf-8")
    assert "#commercial-sales-desk" in md
    assert "##commercial-sales-desk" not in md
    assert "@Underwriting Desk" in md
    assert "@Regional Brokers" in md
    assert "@@Regional Brokers" not in md
    assert "**Q1 Convective Storm Deductible Spike — Parametric Capacity Check**" in md
    assert "- Target account: Harborline Logistics" in md
    assert "**[C1]**" in md
    assert "https://insurancejournal.example/news/q1-convective-losses-2026" in md
    assert "**[C2]**" in md

    _assert_no_forbidden_words(md)


# ---------------------------------------------------------------------------
# 6. SharePoint Brief (.html) — Formatting & Strict XSS Hardening
# ---------------------------------------------------------------------------


def test_materialize_sharepoint_brief_html_and_xss_sanitization(
    sample_source: dict[str, Any],
) -> None:
    persona = {
        "name": 'Priya Nair, JD <script>alert("p")</script>',
        "role": "VP, Regulatory & Compliance Counsel",
        "company": "Crestline Specialty Insurance",
        "email": "priya.nair@crestline-ins.example",
    }
    evidence_with_xss = [
        {
            "id": "ev-safe",
            "claim": "State DOIs expanded NAIC AI Model Bulletin audit documentation checks.",
            "url": "https://naic.example/bulletins/ai-governance-2026",
            "title": "NAIC AI Governance Implementation Update",
            "domain": "naic.example",
            "reported_published_at": "2026-05-07",
        },
        {
            "id": "ev-bad-url",
            "claim": "Check <img src=x onerror=alert(1)> vendor controls.",
            "url": "javascript:alert('xss')",
            "title": "<script>evil()</script> Vendor Bulletin",
            "domain": "state-doi.example",
            "reported_published_at": "2026-05-09",
        },
    ]
    payload = {
        "page_title": "NAIC AI Bulletin Compliance Brief <script>alert(1)</script>",
        "site_name": "Legal & Regulatory Compliance Portal",
        "category": "Regulatory Advisory",
        "summary": "Immediate control mapping for third-party AI underwriting models & <script>steal()</script> safeguards.",
        "sections": [
            {
                "heading": "State DOI Documentation Requirements",
                "body": "Underwriting and Actuarial teams must maintain auditable model inventories.",
                "bullets": [
                    "Document third-party data lineage & governance sign-offs.",
                    "Verify <svg onload=alert(2)> vendor questionnaires are signed.",
                ],
                "citation_ids": ["ev-safe", "ev-bad-url"],
            }
        ],
        "related_documents": [
            {
                "title": "Crestline AI Governance Policy v2.1",
                "library": "Compliance Portal",
                "url": "https://crestline-ins.example/sharepoint/ai-governance-v2-1",
            },
            {
                "title": "Untrusted Link Doc",
                "url": "javascript:void(document.cookie)",
            },
            {
                "title": "Data URI Doc",
                "url": "data:text/html,<script>alert(9)</script>",
            },
        ],
    }

    artifact = materialize_action_artifact(
        action_type="sharepoint_brief",
        title="NAIC AI Compliance Brief",
        payload=payload,
        persona=persona,
        source=sample_source,
        evidence_refs=evidence_with_xss,
    )

    _assert_artifact_envelope(artifact, ext="html", content_type=CONTENT_TYPE_SHAREPOINT_HTML)

    html_text = artifact.data.decode("utf-8")
    assert "<!DOCTYPE html>" in html_text
    assert "<style>" in html_text
    assert "Legal &amp; Regulatory Compliance Portal" in html_text
    assert "Executive Summary" in html_text
    assert "State DOI Documentation Requirements" in html_text
    assert "Related Workspace Documents" in html_text
    assert "Crestline AI Governance Policy v2.1" in html_text
    assert "[C1]" in html_text
    assert "[C2]" in html_text
    assert "https://naic.example/bulletins/ai-governance-2026" in html_text
    assert "https://crestline-ins.example/sharepoint/ai-governance-v2-1" in html_text

    # Strict zero-script & XSS assertions
    assert "<script" not in html_text.lower()
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_text
    assert "&lt;svg onload=alert(2)&gt;" in html_text
    assert "javascript:" not in html_text.lower()
    assert "data:text/html" not in html_text.lower()

    _assert_no_forbidden_words(html_text)


# ---------------------------------------------------------------------------
# 7. Filename Sanitization Edge Cases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stem", "ext", "expected"),
    [
        ("../../etc/passwd", "pptx", "etc-passwd.pptx"),
        (r"C:\Windows\System32\..\secret.txt", ".docx", "c-windows-system32-secret-txt.docx"),
        ("Résumé — Été 2026: Q3 Plan!", "PPTX", "resume-ete-2026-q3-plan.pptx"),
        ("日本語🔥🚀", "html", "artifact.html"),
        ("", "eml", "artifact.eml"),
        ("   ...///\\\\   ", "ics", "artifact.ics"),
        ("CON", "md", "con-file.md"),
        ("q2-briefing.pptx", "pptx", "q2-briefing.pptx"),
    ],
)
def test_sanitize_filename_edge_cases(stem: str, ext: str, expected: str) -> None:
    result = sanitize_filename(stem, ext)
    assert result == expected
    assert len(result) <= 80
    assert "/" not in result
    assert "\\" not in result
    assert ".." not in result
    assert re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9]+)?", result)


def test_sanitize_filename_truncates_to_80_chars() -> None:
    long_stem = "harborline-logistics-parametric-catastrophe-deductible-renewal-strategy-" * 4
    result = sanitize_filename(long_stem, "pptx")
    assert len(result) <= 80
    assert result.endswith(".pptx")
    assert not result.removesuffix(".pptx").endswith("-")


# ---------------------------------------------------------------------------
# 8. Dispatcher Aliases, Pydantic Support, & Error Handling
# ---------------------------------------------------------------------------


class _MiniPayload(BaseModel):
    headline: str
    channel_id: str
    body_markdown: str
    bullets: list[str]


class _MiniPersona(BaseModel):
    name: str
    role_title: str
    company_name: str
    email: str
    sharepoint_site_name: str = "Actuarial & Enterprise Risk Library"


def test_materialize_accepts_pydantic_models_and_aliases(
    sample_source: dict[str, Any],
    sample_evidence_refs: list[dict[str, Any]],
) -> None:
    payload_model = _MiniPayload(
        headline="Actuarial Reserve Sensitivity Alert",
        channel_id="#actuarial-cat-modeling",
        body_markdown="Severe convective storm severity trend warrants Q2 loss-pick sensitivity run.",
        bullets=["Re-run secondary peril attachment stress at +15% severity."],
    )
    persona_model = _MiniPersona(
        name="Marcus Thorne, FCAS",
        role_title="Chief Risk & Actuarial Lead",
        company_name="Crestline Specialty Insurance",
        email="marcus.thorne@crestline-ins.example",
    )

    artifact = materialize_action_artifact(
        action_type="teams_post",
        title="Reserve Alert",
        payload=payload_model,  # type: ignore[arg-type]
        persona=persona_model,  # type: ignore[arg-type]
        source=sample_source,
        evidence_refs=sample_evidence_refs,
    )
    assert artifact.filename.endswith(".md")
    text = artifact.data.decode("utf-8")
    assert "Marcus Thorne, FCAS" in text
    assert "Chief Risk & Actuarial Lead" in text
    assert "Crestline Specialty Insurance" in text
    assert "#actuarial-cat-modeling" in text
    assert "Actuarial Reserve Sensitivity Alert" in text
    assert "Q2 loss-pick sensitivity run" in text

    sp_artifact = materialize_action_artifact(
        action_type="sharepoint_brief",
        title="Q2 Secondary Peril Note",
        payload={
            "page_title": "Q2 Secondary Peril Note",
            "summary": "Loss-pick sensitivity baseline following Q1 convective events.",
            "sections": [{"heading": "Attachment Stress", "body": "Evaluate +15% severity tier."}],
        },
        persona=persona_model,  # type: ignore[arg-type]
        source=sample_source,
        evidence_refs=sample_evidence_refs,
    )
    sp_html = sp_artifact.data.decode("utf-8")
    assert "Actuarial &amp; Enterprise Risk Library" in sp_html


def test_materialize_rejects_unknown_action_type(
    sample_persona: dict[str, Any],
    sample_source: dict[str, Any],
) -> None:
    with pytest.raises(ValueError, match="Unsupported action_type"):
        materialize_action_artifact(
            action_type="fax_broadcast",
            title="Unknown",
            payload={},
            persona=sample_persona,
            source=sample_source,
            evidence_refs=[],
        )
