"""Focused tests for Persona profiles, M365 workspaces, Action storage, and Action settings."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import (
    ActionItem,
    ActionReviewRecord,
    ArtifactRef,
    EvaluationResult,
    PersonaId,
    SimulatedEmail,
    UserNotification,
)
from outside_in_agents.helpers.persona_seed_data import build_seed_personas, build_seed_workspace
from outside_in_agents.helpers.storage import KNOWN_AGENTS, LocalFileStorageRepository

ALLOWED_EXAMPLE_DOMAINS = frozenset(
    {
        "crestline-ins.example",
        "harborline-logistics.example",
        "alderbirch-brokers.example",
        "bluewater-coastal.example",
        "northstar-re.example",
        "summit-mfg.example",
        "meridian-legal.example",
    }
)
FORBIDDEN_META_WORDS_RE = re.compile(r"\b(?:hypothetical|simulated|fictional)\b", re.IGNORECASE)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+)")


def _make_eval() -> EvaluationResult:
    return EvaluationResult(passed=True, revisions=0, model="Microsoft-Decision-1.1")


def _make_action_item(
    action_id: str,
    *,
    review_id: str = "rev-1",
    persona_id: PersonaId = "commercial_ae",
    source_type: str = "article",
    source_id: str = "art-1",
    action_type: str = "email_draft",
    status: str = "draft_ready",
    created_at: str = "2026-06-15T12:00:00Z",
    artifact: ArtifactRef | None = None,
) -> ActionItem:
    return ActionItem(
        id=action_id,
        review_id=review_id,
        persona_id=persona_id,
        persona_name="Elena Vance",
        persona_role="Commercial Account Executive",
        source_type=source_type,  # type: ignore[arg-type]
        source_id=source_id,
        source_title="Gulf Commercial Flood Deductibles Tighten Ahead of Q3",
        action_type=action_type,  # type: ignore[arg-type]
        title=f"Action {action_id}",
        rationale="Directly addresses Harborline Logistics' $8.5M Gulf warehouse flood gap.",
        status=status,  # type: ignore[arg-type]
        created_at=created_at,
        updated_at=created_at,
        payload={"subject": "CrestGuard Parametric Flood Gap Proposal"},
        evidence_ids=["ev-1"],
        artifact=artifact,
        evaluation=_make_eval(),
    )


@pytest.mark.asyncio
async def test_ensure_seeded_personas_and_workspaces_idempotent_and_clean(work_dir: Path) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        assert await repo.ensure_seeded() is True
        assert await repo.ensure_seeded() is False

        personas = await repo.list_personas()
        assert [p.id for p in personas] == [
            "commercial_ae",
            "chief_risk_actuary",
            "regulatory_counsel",
        ]
        assert (await repo.get_persona("chief_risk_actuary")) is not None
        assert (await repo.get_persona("nonexistent")) is None

        # Verify workspace richness, zero forbidden meta words, RFC 2606 .example domains,
        # and complete contact coverage for all 3 personas.
        for persona in personas:
            ws = await repo.get_persona_workspace(persona.id)
            assert ws.persona_id == persona.id
            assert ws.sharepoint_site_name == persona.sharepoint_site_name
            assert len(ws.outlook_emails) == 4
            assert len(ws.teams_channels) == 2
            assert all(len(ch.messages) >= 2 for ch in ws.teams_channels)
            assert len(ws.calendar_events) >= 4
            assert len(ws.sharepoint_libraries) >= 3
            assert len(ws.sharepoint_items) == 4

            serialized = json.dumps(
                {"persona": persona.model_dump(mode="json"), "workspace": ws.model_dump(mode="json")}
            )
            assert FORBIDDEN_META_WORDS_RE.search(serialized) is None

            domains_found = set(EMAIL_RE.findall(serialized))
            assert domains_found
            assert domains_found.issubset(ALLOWED_EXAMPLE_DOMAINS)

            contact_emails = {c["email"] for c in ws.contacts}
            known_emails = contact_emails | {persona.email}
            for email in ws.outlook_emails:
                assert email.from_email in known_emails
                assert set(email.to).issubset(known_emails)
                assert set(email.cc).issubset(known_emails)
            for event in ws.calendar_events:
                assert event.organizer_email in known_emails
                for attendee in event.attendees:
                    assert attendee["email"] in known_emails

        # Commit a user email into commercial_ae workspace, then re-run ensure_seeded():
        # existing workspace state MUST NOT be overwritten.
        committed = SimulatedEmail(
            id="mail-committed-1",
            folder="sent",
            from_name="Elena Vance",
            from_email="elena.vance@crestline-ins.example",
            to=["david.morales@harborline-logistics.example"],
            subject="CrestGuard Parametric Proposal — Approved & Sent",
            body="Attached is our CrestGuard Parametric Wind & Flood proposal.",
            received_at="2026-06-15T15:00:00Z",
            source_action_id="act-committed-1",
        )
        await repo.update_persona_workspace(
            "commercial_ae",
            lambda ws: ws.model_copy(update={"outlook_emails": [*ws.outlook_emails, committed]}),
        )

        assert await repo.ensure_seeded() is False
        reloaded = await repo.get_persona_workspace("commercial_ae")
        assert any(m.id == "mail-committed-1" for m in reloaded.outlook_emails)
    finally:
        await repo.close()


@pytest.mark.parametrize(
    "reference_now",
    [
        datetime(2026, 6, 12, 22, 30, tzinfo=UTC),  # Friday night
        datetime(2026, 6, 13, 10, 0, tzinfo=UTC),  # Saturday morning
        datetime(2026, 6, 15, 8, 15, tzinfo=UTC),  # Monday morning
        datetime(2026, 6, 17, 16, 45, tzinfo=UTC),  # Wednesday afternoon
    ],
)
def test_rolling_five_business_day_calendar_excludes_weekends_and_leaves_open_slots(
    reference_now: datetime,
) -> None:
    for persona in build_seed_personas():
        ws = build_seed_workspace(persona.id, reference_now=reference_now)
        assert len(ws.calendar_events) >= 4

        intervals: list[tuple[datetime, datetime]] = []
        event_dates = set()
        for event in ws.calendar_events:
            start_dt = datetime.fromisoformat(event.start_iso.replace("Z", "+00:00"))
            end_dt = datetime.fromisoformat(event.end_iso.replace("Z", "+00:00"))
            assert end_dt > start_dt
            assert start_dt.weekday() < 5, f"Weekend event scheduled: {event.start_iso}"
            assert end_dt.weekday() < 5, f"Weekend event ends on weekend: {event.end_iso}"
            assert start_dt.date() > reference_now.date()
            intervals.append((start_dt, end_dt))
            event_dates.add(start_dt.date())

        # Check every scheduled weekday has open 1-hour conflict-free slots at 10:00-11:00Z and 14:00-15:00Z.
        for day in sorted(event_dates):
            for open_hour in (10, 14):
                slot_start = datetime.combine(day, time(hour=open_hour, minute=0, tzinfo=UTC))
                slot_end = slot_start + timedelta(hours=1)
                for busy_start, busy_end in intervals:
                    overlaps = slot_start < busy_end and busy_start < slot_end
                    assert not overlaps, (
                        f"Expected open slot {slot_start.isoformat()}..{slot_end.isoformat()} "
                        f"conflicted with {busy_start.isoformat()}..{busy_end.isoformat()}"
                    )


@pytest.mark.asyncio
async def test_workspace_atomic_concurrent_updates_and_reset(work_dir: Path) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()

        async def _append_email(idx: int) -> None:
            msg = SimulatedEmail(
                id=f"mail-concurrent-{idx}",
                folder="sent",
                from_name="Marcus Thorne, FCAS",
                from_email="marcus.thorne@crestline-ins.example",
                to=["katherine.wu@crestline-ins.example"],
                subject=f"Reserve Sensitivity Update #{idx}",
                body=f"Update body {idx}",
                received_at="2026-06-15T14:00:00Z",
                source_action_id=f"act-{idx}",
            )
            await repo.update_persona_workspace(
                "chief_risk_actuary",
                lambda ws: ws.model_copy(update={"outlook_emails": [*ws.outlook_emails, msg]}),
            )

        await asyncio.gather(*(_append_email(i) for i in range(6)))

        updated_ws = await repo.get_persona_workspace("chief_risk_actuary")
        concurrent_ids = {m.id for m in updated_ws.outlook_emails if m.id.startswith("mail-concurrent-")}
        assert concurrent_ids == {f"mail-concurrent-{i}" for i in range(6)}

        reset_ws = await repo.reset_persona_workspace("chief_risk_actuary")
        assert len(reset_ws.outlook_emails) == 4
        assert not any(m.id.startswith("mail-concurrent-") for m in reset_ws.outlook_emails)

        with pytest.raises(ValueError, match="Unknown persona_id"):
            await repo.get_persona_workspace("unknown_persona")
        with pytest.raises(ValueError, match="Unknown persona_id"):
            await repo.reset_persona_workspace("unknown_persona")
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_action_reviews_items_artifacts_counts_and_health_metrics(
    work_dir: Path,
    test_settings: Settings,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    try:
        await repo.ensure_seeded()
        now = datetime.now(UTC)

        # 1. Action reviews: save, get, find, filter, requeue
        rev_completed = ActionReviewRecord(
            id="rev-ae-art1",
            persona_id="commercial_ae",
            source_type="article",
            source_id="art-1",
            source_title="Gulf Flood Deductible Shift",
            status="completed",
            action_ids=["act-1", "act-2"],
            attempt_count=1,
            created_at="2026-06-15T10:00:00Z",
            updated_at="2026-06-15T10:05:00Z",
            evaluation=_make_eval(),
        )
        rev_quarantined = ActionReviewRecord(
            id="rev-reg-trend1",
            persona_id="regulatory_counsel",
            source_type="weekly_trend",
            source_id="ep-2026-w24",
            source_title="Trends to Watch — NAIC AI Bulletin Wave",
            status="quarantined",
            attempt_count=3,
            last_error="Evaluator rejected draft 3 times",
            next_retry_after=now + timedelta(hours=4),
            quarantined_at=now,
            quarantine_reason="Reached max review failures (3)",
            created_at="2026-06-15T11:00:00Z",
            updated_at="2026-06-15T11:30:00Z",
        )
        await repo.save_action_review(rev_completed)
        await repo.save_action_review(rev_quarantined)

        assert (await repo.get_action_review("rev-ae-art1")) == rev_completed
        assert (await repo.get_action_review("rev-missing")) is None
        found = await repo.find_action_review("regulatory_counsel", "weekly_trend", "ep-2026-w24")
        assert found is not None and found.id == "rev-reg-trend1"
        assert (await repo.find_action_review("commercial_ae", "article", "unknown")) is None

        assert [r.id for r in await repo.list_action_reviews(status="quarantined")] == ["rev-reg-trend1"]
        assert [r.id for r in await repo.list_action_reviews(persona_id="commercial_ae")] == ["rev-ae-art1"]

        # 2. Artifacts round-trip & path traversal defense
        payload_bytes = b"PK\x03\x04fake-pptx-binary-content"
        storage_key = await repo.save_action_artifact_bytes(
            "act-1",
            "Harborline Flood Proposal.pptx",
            payload_bytes,
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        )
        assert storage_key == "actions/artifacts/act-1/Harborline_Flood_Proposal.pptx"
        assert await repo.read_action_artifact_bytes(storage_key) == payload_bytes
        assert await repo.read_action_artifact_bytes("actions/artifacts/act-1/missing.pptx") is None

        with pytest.raises(ValueError, match="Unsafe action artifact filename"):
            await repo.save_action_artifact_bytes("act-1", "../escape.pptx", b"x", "application/octet-stream")
        with pytest.raises(ValueError, match="Invalid action artifact storage key"):
            await repo.read_action_artifact_bytes("config/goals.json")

        # 3. Action items: save, filters, reverse-chronological ordering, update, counts
        art_ref = ArtifactRef(
            filename="Harborline_Flood_Proposal.pptx",
            content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            size_bytes=len(payload_bytes),
            storage_key=storage_key,
            download_url="/api/actions/act-1/artifact",
        )
        item1 = _make_action_item(
            "act-1",
            persona_id="commercial_ae",
            source_type="article",
            source_id="art-1",
            action_type="pitch_deck",
            status="draft_ready",
            created_at="2026-06-15T10:01:00Z",
            artifact=art_ref,
        )
        item2 = _make_action_item(
            "act-2",
            persona_id="commercial_ae",
            source_type="article",
            source_id="art-1",
            action_type="email_draft",
            status="approved",
            created_at="2026-06-15T10:02:00Z",
        )
        item3 = _make_action_item(
            "act-3",
            persona_id="chief_risk_actuary",
            source_type="weekly_trend",
            source_id="ep-2026-w24",
            action_type="proposal_doc",
            status="dismissed",
            created_at="2026-06-15T10:03:00Z",
        )
        await repo.save_action_item(item1)
        await repo.save_action_item(item2)
        await repo.save_action_item(item3)

        all_items = await repo.list_action_items()
        assert [a.id for a in all_items] == ["act-3", "act-2", "act-1"]
        assert [
            a.id for a in await repo.list_action_items(persona_id="commercial_ae", status="draft_ready")
        ] == ["act-1"]
        assert [
            a.id for a in await repo.list_action_items(source_type="weekly_trend", source_id="ep-2026-w24")
        ] == ["act-3"]
        assert [a.id for a in await repo.list_action_items(action_type="email_draft")] == ["act-2"]

        # Counts exclude dismissed for source counts, and break down all statuses per persona.
        assert await repo.get_action_counts_by_source() == {"art-1": 2}
        assert await repo.get_action_counts_by_persona() == {
            "commercial_ae": {"draft_ready": 1, "approved": 1, "dismissed": 0},
            "chief_risk_actuary": {"draft_ready": 0, "approved": 0, "dismissed": 1},
            "regulatory_counsel": {"draft_ready": 0, "approved": 0, "dismissed": 0},
        }

        # SystemHealthMetrics reflects draft_ready, approved, quarantined reviews & action_agent presence.
        assert "action_agent" in KNOWN_AGENTS
        notif = UserNotification(
            id="notif-act-q1",
            kind="action_review_quarantined",
            severity="action_required",
            agent_name="action_agent",
            title="Action review quarantined",
            message="Regulatory counsel review reached 3 failures.",
            action_review_id="rev-reg-trend1",
        )
        await repo.save_notification(notif)
        metrics = await repo.get_system_health_metrics(test_settings)
        assert metrics.actions_draft_ready == 1
        assert metrics.actions_approved == 1
        assert metrics.action_reviews_quarantined == 1
        assert "action_agent" in metrics.active_addendums_by_agent
        assert any(t.agent_name == "action_agent" for t in metrics.eval_trends)

        # Atomic update_action_item updates blob + index counts cleanly.
        updated = await repo.update_action_item(
            "act-1",
            lambda a: a.model_copy(update={"status": "approved", "approved_at": "2026-06-15T12:30:00Z"}),
        )
        assert updated is not None and updated.status == "approved"
        assert (await repo.update_action_item("act-missing", lambda a: a)) is None
        assert (await repo.get_action_counts_by_persona())["commercial_ae"] == {
            "draft_ready": 0,
            "approved": 2,
            "dismissed": 0,
        }

        # Requeue quarantined review resets quarantine state & drops quarantined metric to 0.
        requeued = await repo.requeue_action_review("rev-reg-trend1")
        assert requeued is not None
        assert requeued.status == "failed"
        assert requeued.attempt_count == 0
        assert requeued.last_error is None
        assert requeued.next_retry_after is None
        assert requeued.quarantined_at is None
        assert requeued.quarantine_reason is None
        assert await repo.requeue_action_review("rev-missing") is None

        metrics_after = await repo.get_system_health_metrics(test_settings)
        assert metrics_after.actions_draft_ready == 0
        assert metrics_after.actions_approved == 2
        assert metrics_after.action_reviews_quarantined == 0

        # Retention cap prunes dismissed items first and removes orphaned artifacts.
        dismissed_art_key = await repo.save_action_artifact_bytes(
            "act-3",
            "old_memo.docx",
            b"old-docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        await repo.update_action_item(
            "act-3",
            lambda a: a.model_copy(
                update={
                    "artifact": ArtifactRef(
                        filename="old_memo.docx",
                        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        size_bytes=8,
                        storage_key=dismissed_art_key,
                    )
                }
            ),
        )
        item4 = _make_action_item(
            "act-4",
            persona_id="regulatory_counsel",
            source_id="art-2",
            status="draft_ready",
            created_at="2026-06-15T13:00:00Z",
        )
        await repo.save_action_item(item4, max_retained=3)
        remaining_ids = {a.id for a in await repo.list_action_items()}
        assert remaining_ids == {"act-1", "act-2", "act-4"}
        assert await repo.get_action_item("act-3") is None
        assert await repo.read_action_artifact_bytes(dismissed_art_key) is None
    finally:
        await repo.close()


def test_settings_from_env_parses_action_vars_and_validates_bounds() -> None:
    defaults = Settings.from_env({})
    assert defaults.hosted_action_agent == "outside-in-action-agent"
    assert defaults.hosted_agent_name("action_agent") == "outside-in-action-agent"
    assert defaults.action_min_importance_score == 65.0
    assert defaults.action_min_novelty_score == 70
    assert defaults.action_min_breadth_score == 70
    assert defaults.action_max_review_failures == 3
    assert defaults.action_retry_backoff_minutes == 15
    assert defaults.max_actions_retained == 200

    custom = Settings.from_env(
        {
            "OUTSIDE_IN_HOSTED_ACTION_AGENT": "custom-action-agent",
            "OUTSIDE_IN_ACTION_MIN_IMPORTANCE": "72.5",
            "OUTSIDE_IN_ACTION_MIN_NOVELTY": "80",
            "OUTSIDE_IN_ACTION_MIN_BREADTH": "60",
            "OUTSIDE_IN_ACTION_MAX_REVIEW_FAILURES": "5",
            "OUTSIDE_IN_ACTION_RETRY_BACKOFF_MINUTES": "0",
            "OUTSIDE_IN_MAX_ACTIONS_RETAINED": "350",
        }
    )
    assert custom.hosted_action_agent == "custom-action-agent"
    assert custom.hosted_agent_name("action_agent") == "custom-action-agent"
    assert custom.action_min_importance_score == 72.5
    assert custom.action_min_novelty_score == 80
    assert custom.action_min_breadth_score == 60
    assert custom.action_max_review_failures == 5
    assert custom.action_retry_backoff_minutes == 0
    assert custom.max_actions_retained == 350

    # Invalid bounds rejected via both from_env and direct construction
    invalid_env_cases = [
        {"OUTSIDE_IN_ACTION_MIN_IMPORTANCE": "-1"},
        {"OUTSIDE_IN_ACTION_MIN_IMPORTANCE": "100.5"},
        {"OUTSIDE_IN_ACTION_MIN_IMPORTANCE": "nan"},
        {"OUTSIDE_IN_ACTION_MIN_NOVELTY": "-5"},
        {"OUTSIDE_IN_ACTION_MIN_NOVELTY": "101"},
        {"OUTSIDE_IN_ACTION_MIN_BREADTH": "-1"},
        {"OUTSIDE_IN_ACTION_MIN_BREADTH": "105"},
        {"OUTSIDE_IN_ACTION_MAX_REVIEW_FAILURES": "0"},
        {"OUTSIDE_IN_ACTION_RETRY_BACKOFF_MINUTES": "-1"},
        {"OUTSIDE_IN_MAX_ACTIONS_RETAINED": "0"},
    ]
    for bad_env in invalid_env_cases:
        with pytest.raises(ValueError):
            Settings.from_env(bad_env)

    with pytest.raises(ValueError, match="action_min_importance_score"):
        Settings(action_min_importance_score=101.0)
    with pytest.raises(ValueError, match="action_min_novelty_score"):
        Settings(action_min_novelty_score=120)
    with pytest.raises(ValueError, match="action_min_breadth_score"):
        Settings(action_min_breadth_score=-1)
    with pytest.raises(ValueError, match="action_max_review_failures"):
        Settings(action_max_review_failures=0)
    with pytest.raises(ValueError, match="action_retry_backoff_minutes"):
        Settings(action_retry_backoff_minutes=-2)
    with pytest.raises(ValueError, match="max_actions_retained"):
        Settings(max_actions_retained=0)
