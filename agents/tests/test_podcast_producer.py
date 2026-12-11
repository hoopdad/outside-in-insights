"""Tests for Weekly Podcast Producer MAF workflow, Stock & Flow, US->UK->AUS voices, TTS, and retention."""

from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_doubles import make_decision_client, make_test_llm, make_test_tts_client

from outside_in_agents.feedback_provider import run_feedback_provider
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_tts import (
    DEFAULT_SEGMENT_PAUSE_MS,
    STORY_BOUNDARY_PAUSE_MS,
    VOICE_ROTATION_ROSTER,
    assemble_mp3_segments,
    build_ssml,
    estimate_mp3_duration_seconds,
    generate_silent_mp3_frames,
    peek_next_voice,
    strip_mp3_tags,
)
from outside_in_agents.helpers.models import (
    EvaluationResult,
    FeedbackRequest,
    LastUserProfile,
    ResearchArticle,
    TopStoryRef,
)
from outside_in_agents.helpers.podcast_stock import (
    drain_next_top_story,
    enqueue_top_story,
    ensure_stock_populated_from_articles,
    record_top_story_inflow,
)
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.podcast_producer import EVAL_INSTRUCTIONS, run_podcast_producer
from outside_in_agents.podcast_producer_agent import (
    PODCAST_PRODUCER_INSTRUCTIONS,
    build_podcast_prompt,
    compose_story_spoken_text,
    enforce_podcast_script_guardrails,
)
from outside_in_agents.research_author import run_research_author


def _make_article(idx: int, *, is_top: bool = True, importance: float = 85.0) -> ResearchArticle:
    day = 1 + (idx % 25)
    return ResearchArticle(
        id=f"art-stock-{idx:02d}",
        title=f"Insurance Underwriting Insight #{idx}",
        published_at=f"2026-11-{day:02d}T12:00:00Z",
        two_sentences=(
            f"Insight #{idx} tracks insurance combined-ratio resilience and catastrophe pricing. "
            "Actuarial teams are revising secondary-peril retentions for upcoming renewals."
        ),
        two_paragraphs=(
            f"First paragraph summarizing insurance insight #{idx} with regulatory context.\n\n"
            "Second paragraph detailing underwriting and capital reserve impacts."
        ),
        two_pages=f"## Executive Context\n\nDetailed briefing for story #{idx}.",
        breadth_of_impact_score=88,
        novelty_score=80,
        importance_score=importance,
        is_top_story_of_day=is_top,
        is_new_highlight=False,
        topics=["Underwriting", "Catastrophe Risk"],
        source_site_ids=["site-iii"],
        source_urls=[],
        related_articles=[],
        evaluation=EvaluationResult(passed=True, revisions=0, model="microsoft-decision-1.1"),
    )


@pytest.mark.asyncio
async def test_stock_and_flow_caps_at_7_deduplicates_and_drains_one_at_a_time(
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        # Inflow 10 distinct Top Stories -> Stock must cap at the 7 most recent distinct stories.
        for i in range(1, 11):
            stock = await record_top_story_inflow(
                repo,
                TopStoryRef(
                    article_id=f"art-{i:02d}",
                    title=f"Daily Top Story {i}",
                    published_at=f"2026-12-{i:02d}T07:00:00Z",
                    topics=["Underwriting"],
                    importance_score=80.0 + i,
                ),
            )
            assert len(stock.entries) <= 7

        final_stock = await repo.get_top_story_stock()
        assert final_stock.max_size == 7
        assert final_stock.inflow_total == 10
        assert final_stock.drained_total == 0
        assert len(final_stock.inflow_queue) == 10
        assert [e.article_id for e in final_stock.entries] == [
            "art-04",
            "art-05",
            "art-06",
            "art-07",
            "art-08",
            "art-09",
            "art-10",
        ]

        # Re-flowing an existing article_id deduplicates instead of duplicating entries.
        dedup_stock = await record_top_story_inflow(
            repo,
            TopStoryRef(
                article_id="art-05",
                title="Daily Top Story 5 (Updated)",
                published_at="2026-12-05T07:00:00Z",
                topics=["Underwriting"],
                importance_score=95.0,
            ),
        )
        assert len(dedup_stock.entries) == 7
        assert dedup_stock.inflow_total == 11
        assert dedup_stock.entries[-1].article_id == "art-05"
        assert len({e.article_id for e in dedup_stock.entries}) == 7

        # Outflow drains strictly ONE story at a time (FIFO) and persists immediately.
        drained_ids: list[str] = []
        for expected_remaining in range(6, -1, -1):
            drained, after = await drain_next_top_story(repo)
            assert drained is not None
            drained_ids.append(drained.article_id)
            persisted = await repo.get_top_story_stock()
            assert len(persisted.entries) == expected_remaining
            assert persisted.drained_total == after.drained_total == len(drained_ids)

        assert drained_ids == [
            "art-04",
            "art-06",
            "art-07",
            "art-08",
            "art-09",
            "art-10",
            "art-05",
        ]

        # Draining an empty stock returns (None, stock) cleanly.
        none_drained, empty_stock = await drain_next_top_story(repo)
        assert none_drained is None
        assert empty_stock.entries == []
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_ensure_stock_populated_backfills_only_when_empty(work_dir: Path) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        for i in range(1, 10):
            await repo.save_article(_make_article(i, is_top=(i >= 4), importance=70.0 + i))

        backfilled = await ensure_stock_populated_from_articles(repo)
        assert len(backfilled.entries) == 7
        # Prioritizes is_top_story_of_day (4..9) plus highest non-top (3), ordered FIFO oldest->newest.
        assert [e.article_id for e in backfilled.entries] == [
            "art-stock-03",
            "art-stock-04",
            "art-stock-05",
            "art-stock-06",
            "art-stock-07",
            "art-stock-08",
            "art-stock-09",
        ]

        # Calling again when non-empty does NOT duplicate or reset the stock.
        again = await ensure_stock_populated_from_articles(repo)
        assert again.inflow_total == backfilled.inflow_total
        assert [e.article_id for e in again.entries] == [e.article_id for e in backfilled.entries]
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_research_author_automatically_records_top_story_inflow(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_research_author(
        test_settings,
        seeded_storage,
        llm=llm,
        decision_client=decision,
    )
    assert run.status == "succeeded"
    top_id = run.details["top_story_article_id"]
    assert top_id is not None

    stock = await seeded_storage.get_top_story_stock()
    assert stock.inflow_total >= 1
    assert any(entry.article_id == top_id for entry in stock.entries)
    assert run.details["top_story_stock_count"] == len(stock.entries)


def test_mp3_tag_stripping_single_file_assembly_and_duration() -> None:
    frames_a = generate_silent_mp3_frames(duration_ms=240)
    frames_b = generate_silent_mp3_frames(duration_ms=480)

    payload = b"TIT2\x00\x00\x00\x05\x00\x00\x03Demo"
    sz = len(payload)
    syncsafe = bytes([(sz >> 21) & 0x7F, (sz >> 14) & 0x7F, (sz >> 7) & 0x7F, sz & 0x7F])
    tagged_a = b"ID3\x04\x00\x00" + syncsafe + payload + frames_a + b"TAG" + (b"\x00" * 125)
    tagged_b = b"ID3\x03\x00\x00" + syncsafe + payload + frames_b + b"TAG" + (b"\x00" * 125)

    assert strip_mp3_tags(tagged_a) == frames_a
    assert strip_mp3_tags(tagged_b) == frames_b

    combined, duration = assemble_mp3_segments([tagged_a, tagged_b], pause_ms=350)
    assert not combined.startswith(b"ID3")
    assert b"TAG" not in combined[-128:]
    assert combined[:2] == b"\xff\xf3"
    # 240ms + ~360ms (15 frames * 24ms) + 480ms = 1.08s
    assert 1.0 <= duration <= 1.2
    assert estimate_mp3_duration_seconds(combined) == duration


@pytest.mark.asyncio
async def test_foundry_tts_wire_contract_and_resource_id_header(work_dir: Path) -> None:
    # 1. With foundry_resource_id -> Bearer aad#{resource_id}#{token} & derived speech endpoint
    cfg_with_res = Settings(
        local_data_dir=str(work_dir),
        foundry_services_endpoint="https://example-foundry.services.ai.azure.com",
        foundry_resource_id="/subscriptions/example-sub/resourceGroups/example-rg/providers/Microsoft.CognitiveServices/accounts/example-foundry",
    )
    assert cfg_with_res.foundry_speech_endpoint == "https://example-foundry.cognitiveservices.azure.com"

    recorded: list[dict[str, Any]] = []
    tts = make_test_tts_client(cfg_with_res, recorded_requests=recorded)
    try:
        harper = VOICE_ROTATION_ROSTER[3]  # US MAI-Voice-2.1 narrator style
        mp3 = await tts.synthesize_text("Hello friend & welcome to Outside-in Insights.", harper)
        assert len(mp3) > 0
        assert not mp3.startswith(b"ID3")
        assert len(recorded) == 1
        req = recorded[0]
        assert req["url"] == "https://example-foundry.cognitiveservices.azure.com/tts/cognitiveservices/v1"
        assert req["headers"]["authorization"] == (
            "Bearer aad#/subscriptions/example-sub/resourceGroups/example-rg/"
            "providers/Microsoft.CognitiveServices/accounts/example-foundry#synthetic-test-speech-token"
        )
        assert req["headers"]["content-type"] == "application/ssml+xml"
        assert req["headers"]["x-microsoft-outputformat"] == "audio-24khz-160kbitrate-mono-mp3"
        assert req["headers"]["user-agent"] == "OutsideInInsightsPodcast"
        assert 'name="en-US-Harper:MAI-Voice-2.1"' in req["ssml"]
        assert '<mstts:express-as style="narrator">' in req["ssml"]
        assert "&amp;" in req["ssml"]
    finally:
        await tts.close()

    # 2. Without foundry_resource_id -> plain Bearer {token}
    cfg_plain = Settings(
        local_data_dir=str(work_dir),
        foundry_openai_endpoint="https://example-foundry.openai.azure.com",
    )
    recorded_plain: list[dict[str, Any]] = []
    tts_plain = make_test_tts_client(cfg_plain, recorded_requests=recorded_plain)
    try:
        andrew = VOICE_ROTATION_ROSTER[0]
        assert "<mstts:express-as" not in build_ssml("Hello", andrew)
        await tts_plain.synthesize_text("Hello", andrew)
        assert recorded_plain[0]["headers"]["authorization"] == "Bearer synthetic-test-speech-token"
    finally:
        await tts_plain.close()


@pytest.mark.asyncio
async def test_podcast_producer_rotates_us_uk_aus_varies_greetings_uses_friend_vs_entra_and_enforces_4_episode_retention(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    llm, chat = make_test_llm(test_settings)
    # Fail attempt 1 on the first episode, pass attempt 2 -> proves MAF retry loop works!
    decision = make_decision_client(test_settings, pass_on_attempt=2)
    recorded_tts: list[dict[str, Any]] = []
    tts = make_test_tts_client(test_settings, recorded_requests=recorded_tts)

    # Episode 1: no logged-in user yet -> must greet "friend" using Voice 0 (Andrew, US).
    base_dt = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)
    run1 = await run_podcast_producer(
        test_settings,
        seeded_storage,
        llm=llm,
        decision_client=decision,
        tts_client=tts,
        now=base_dt,
    )
    assert run1.status == "succeeded"
    assert run1.revisions == 1
    assert run1.artifacts_created == 1
    assert run1.details["listener_name"] == "friend"
    assert run1.details["voice_name"] == "Andrew"
    assert run1.details["voice_region"] == "US"
    assert run1.details["stories_drained"] == 2
    assert run1.details["stock_remaining"] == 0

    ep1 = await seeded_storage.get_podcast_episode(run1.details["episode_id"])
    assert ep1 is not None
    assert ep1.listener_name == "friend"
    assert "friend" in ep1.greeting_text.lower()
    assert "andrew" in ep1.greeting_text.lower()
    assert "next week" in ep1.closing_text.lower()
    assert ep1.audio_size_bytes > 0
    assert ep1.duration_seconds > 0
    assert await seeded_storage.read_binary(ep1.audio_blob_path) is not None

    tool_names = [name for name, _ in chat.tool_calls_made]
    assert "read_research_article" in tool_names
    assert "write_storage_artifact" in tool_names

    # Now simulate an authenticated Entra ID user ("Mike") and produce 5 more episodes
    # to test full 6-voice US -> UK -> AUS rotation, varied greetings, and 4-episode retention!
    await seeded_storage.save_last_user(LastUserProfile(display_name="Mike Olivieri", first_name="Mike"))
    decision_pass = make_decision_client(test_settings, always_pass=True)

    episode_ids: list[str] = [ep1.id]
    voices_seen: list[tuple[str, str, str]] = [(ep1.voice_name, ep1.voice_region, ep1.voice_id)]
    greetings_seen: list[str] = [ep1.greeting_text]

    for week_idx in range(1, 6):
        art = _make_article(20 + week_idx, is_top=True, importance=90.0)
        await seeded_storage.save_article(art)
        await record_top_story_inflow(seeded_storage, art)

        run_n = await run_podcast_producer(
            test_settings,
            seeded_storage,
            llm=llm,
            decision_client=decision_pass,
            tts_client=tts,
            now=base_dt + timedelta(days=7 * week_idx),
        )
        assert run_n.status == "succeeded"
        ep_n = await seeded_storage.get_podcast_episode(run_n.details["episode_id"])
        assert ep_n is not None
        assert ep_n.listener_name == "Mike"
        assert "mike" in ep_n.greeting_text.lower()
        assert ep_n.voice_name.lower() in ep_n.greeting_text.lower()
        episode_ids.append(ep_n.id)
        voices_seen.append((ep_n.voice_name, ep_n.voice_region, ep_n.voice_id))
        greetings_seen.append(ep_n.greeting_text)

    # Verify exact 6-voice US -> UK -> AUS -> US -> UK -> AUS sequence!
    assert voices_seen == [
        ("Andrew", "US", "en-US-Andrew:DragonHDV3Neural"),
        ("Sonia", "UK", "en-GB-Sonia:DragonHDV3Neural"),
        ("Isla", "AUS", "en-AU-Isla:MAI-Voice-2.1"),
        ("Harper", "US", "en-US-Harper:MAI-Voice-2.1"),
        ("Harry", "UK", "en-GB-Harry:MAI-Voice-2.1"),
        ("Sienna", "AUS", "en-au-siennatopaz:DragonHDOmniLatestNeural"),
    ]
    # Next voice wraps cleanly back to Andrew (US).
    rotation_after = await seeded_storage.get_voice_rotation()
    assert peek_next_voice(rotation_after).voice_name == "Andrew"
    assert len(set(greetings_seen)) == 6
    assert len(rotation_after.recent_greetings) == 6

    # Verify 4-episode retention: only the 4 most recent remain; oldest 2 metadata & audio blobs deleted!
    retained = await seeded_storage.list_podcast_episodes()
    assert len(retained) == 4
    assert [ep.id for ep in retained] == list(reversed(episode_ids[-4:]))
    for pruned_id in episode_ids[:2]:
        assert await seeded_storage.get_podcast_episode(pruned_id) is None
        assert await seeded_storage.read_binary(f"podcasts/audio/{pruned_id}.mp3") is None


@pytest.mark.asyncio
async def test_feedback_provider_routes_podcast_feedback_to_podcast_producer(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)

    req = FeedbackRequest(
        message="Keep each weekly podcast audio episode upbeat with crisp voice transitions between top stories.",
        target_type="adhoc",
    )
    record, run = await run_feedback_provider(
        test_settings,
        seeded_storage,
        req,
        llm=llm,
        decision_client=decision,
    )
    assert record.included is True
    assert "podcast_producer" in record.routed_agents
    assert run.status == "succeeded"
    pod_rules = await seeded_storage.get_addendums("podcast_producer")
    assert any("podcast" in r.rule_text.lower() for r in pod_rules)


def test_eval_and_agent_instructions_require_story_transitions() -> None:
    eval_lower = EVAL_INSTRUCTIONS.lower()
    assert "transition" in eval_lower
    assert "previous story" in eval_lower or "one story ends" in eval_lower
    assert "single-story" in eval_lower

    agent_lower = PODCAST_PRODUCER_INSTRUCTIONS.lower()
    assert "transition_in" in agent_lower
    assert "previous story" in agent_lower
    assert "single-story" in agent_lower


def test_ssml_transition_break_escaping_and_custom_segment_pauses() -> None:
    andrew = VOICE_ROTATION_ROSTER[0]
    harper = VOICE_ROTATION_ROSTER[3]  # narrator style

    ssml_plain = build_ssml(
        "Carriers raised retentions > 10% & tightened terms.",
        andrew,
        transition_in="That wraps up A & B. Turning now to our next story <Catastrophe Risk>.",
    )
    assert '<break time="450ms"/>' in ssml_plain
    assert "&amp;" in ssml_plain
    assert "&lt;Catastrophe Risk&gt;" in ssml_plain
    assert "&gt;" in ssml_plain
    # Must parse as strictly valid XML.
    ET.fromstring(ssml_plain)

    ssml_styled = build_ssml(
        "Body prose here.",
        harper,
        transition_in="Moving on from pricing, our next story covers claims.",
    )
    assert '<mstts:express-as style="narrator">' in ssml_styled
    assert '<break time="450ms"/>' in ssml_styled
    ET.fromstring(ssml_styled)

    # Custom segment_pauses_ms produces measurably longer acoustic separation between stories than default 350ms.
    intro = generate_silent_mp3_frames(duration_ms=240)
    story1 = generate_silent_mp3_frames(duration_ms=240)
    story2 = generate_silent_mp3_frames(duration_ms=240)
    story3 = generate_silent_mp3_frames(duration_ms=240)
    closing = generate_silent_mp3_frames(duration_ms=240)

    uniform_mp3, uniform_dur = assemble_mp3_segments(
        [intro, story1, story2, story3, closing],
        pause_ms=DEFAULT_SEGMENT_PAUSE_MS,
    )
    separated_mp3, separated_dur = assemble_mp3_segments(
        [intro, story1, story2, story3, closing],
        pause_ms=DEFAULT_SEGMENT_PAUSE_MS,
        story_boundary_pause_ms=STORY_BOUNDARY_PAUSE_MS,
        segment_pauses_ms=[
            DEFAULT_SEGMENT_PAUSE_MS,
            STORY_BOUNDARY_PAUSE_MS,
            STORY_BOUNDARY_PAUSE_MS,
            DEFAULT_SEGMENT_PAUSE_MS,
        ],
    )
    # Two inter-story boundaries upgraded from 350ms -> 850ms add ~1.0s of clean silent MP3 frames.
    assert len(separated_mp3) > len(uniform_mp3)
    assert separated_dur - uniform_dur >= 0.85

    with pytest.raises(ValueError, match="segment_pauses_ms"):
        assemble_mp3_segments([intro, story1, closing], segment_pauses_ms=[350])


@pytest.mark.asyncio
async def test_multi_story_transitions_both_llm_authored_and_guardrail_synthesized(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    await repo.ensure_seeded()
    try:
        articles = [
            _make_article(1, is_top=True, importance=92.0).model_copy(
                update={"id": "art-trans-1", "title": "Cyber War Exclusions Rewrite Policy Wordings"}
            ),
            _make_article(2, is_top=True, importance=90.0).model_copy(
                update={"id": "art-trans-2", "title": "Convective Storm Retentions Climb Across Midwest"}
            ),
            _make_article(3, is_top=True, importance=88.0).model_copy(
                update={"id": "art-trans-3", "title": "Actuarial AI Governance Audits Expand Nationwide"}
            ),
        ]
        for art in articles:
            await repo.save_article(art)
            await enqueue_top_story(repo, art)

        # Case 1: LLM supplies explicit clear transitions between Story 1->2 and Story 2->3.
        def _explicit_transition_builder(
            _system: str,
            data: dict[str, Any],
            _attempt: int,
        ) -> dict[str, Any]:
            refs = data["context"]["story_refs"]
            return {
                "no_stories": False,
                "title": "Outside-in Insights Weekly — Explicit Transitions",
                "summary": "Three key insurance shifts with explicit transitions.",
                "greeting_text": "Hi friend, this is Andrew welcoming you to this week's briefing.",
                "story_segments": [
                    {
                        "article_id": refs[0]["article_id"],
                        "title": refs[0]["title"],
                        "transition_in": "Let's dive into our first story of the week.",
                        "script_text": "Cyber underwriters are standardizing nation-state exclusion language.",
                    },
                    {
                        "article_id": refs[1]["article_id"],
                        "title": refs[1]["title"],
                        "transition_in": (
                            "That wraps up our look at cyber war exclusions. "
                            "Now, turning to our next story on convective storm retentions."
                        ),
                        "script_text": "Midwest carriers are raising roof-age thresholds and deductibles.",
                    },
                    {
                        "article_id": refs[2]["article_id"],
                        "title": refs[2]["title"],
                        "transition_in": (
                            "Moving on from storm retentions, our final story takes us to "
                            "actuarial AI governance audits."
                        ),
                        "script_text": "State examiners now expect documented model lineage across pricing models.",
                    },
                ],
                "closing_text": "Thanks for listening, friend — see you next week!",
                "used_internet": False,
            }

        llm_explicit, _ = make_test_llm(test_settings, custom_draft_builder=_explicit_transition_builder)
        decision = make_decision_client(test_settings, always_pass=True)
        recorded_tts_1: list[dict[str, Any]] = []
        tts_1 = make_test_tts_client(test_settings, recorded_requests=recorded_tts_1)

        run_explicit = await run_podcast_producer(
            test_settings,
            repo,
            llm=llm_explicit,
            decision_client=decision,
            tts_client=tts_1,
            now=datetime(2026, 12, 6, 8, 0, tzinfo=UTC),
        )
        assert run_explicit.status == "succeeded"
        ep_explicit = await repo.get_podcast_episode(run_explicit.details["episode_id"])
        assert ep_explicit is not None
        assert len(ep_explicit.stories) == 3

        assert ep_explicit.stories[0].transition_in == "Let's dive into our first story of the week."
        assert "That wraps up our look at cyber war exclusions." in ep_explicit.stories[1].transition_in
        assert "Moving on from storm retentions" in ep_explicit.stories[2].transition_in

        # Transcript markdown renders explicit horizontal dividers `---` and every transition line.
        assert ep_explicit.script_markdown.count("\n\n---\n\n") == 2
        for seg in ep_explicit.stories:
            assert seg.transition_in in ep_explicit.script_markdown

        # End-to-end audio includes 850ms inter-story acoustic separation (5*240ms + 350+850+850+350ms ~= 3.6s).
        assert ep_explicit.duration_seconds >= 3.4

        # Story TTS requests embed <break time="450ms"/> between transition_in and body.
        story_ssmls_1 = [req["ssml"] for req in recorded_tts_1[1:4]]
        assert all('<break time="450ms"/>' in ssml for ssml in story_ssmls_1)
        assert "That wraps up our look at cyber war exclusions." in story_ssmls_1[1]
        assert "Moving on from storm retentions" in story_ssmls_1[2]

        # Case 2: Abrupt LLM draft (omits transition_in and jumps straight into facts) -> guardrail synthesizes bridges!
        for art in articles:
            await enqueue_top_story(repo, art)

        def _abrupt_draft_builder(
            _system: str,
            data: dict[str, Any],
            _attempt: int,
        ) -> dict[str, Any]:
            refs = data["context"]["story_refs"]
            return {
                "no_stories": False,
                "title": "Outside-in Insights Weekly — Abrupt Draft Repaired",
                "summary": "Three stories drafted abruptly without transitions.",
                "greeting_text": "Welcome back friend, Sonia here with this week's edition.",
                "story_segments": [
                    {
                        "article_id": refs[0]["article_id"],
                        "title": refs[0]["title"],
                        "script_text": "Cyber exclusions tightened sharply in Q4 renewals.",
                    },
                    {
                        "article_id": refs[1]["article_id"],
                        "title": refs[1]["title"],
                        "transition_in": "",
                        "script_text": "Severe hail pushed Midwest retentions higher.",
                    },
                    {
                        "article_id": refs[2]["article_id"],
                        "title": refs[2]["title"],
                        "transition_in": "Audits.",  # Abrupt non-transition label -> must be replaced!
                        "script_text": "Regulators expanded model-audit reviews across 20 states.",
                    },
                ],
                "closing_text": "Stay sharp, friend — see you next week!",
                "used_internet": False,
            }

        llm_abrupt, _ = make_test_llm(test_settings, custom_draft_builder=_abrupt_draft_builder)
        recorded_tts_2: list[dict[str, Any]] = []
        tts_2 = make_test_tts_client(test_settings, recorded_requests=recorded_tts_2)

        run_abrupt = await run_podcast_producer(
            test_settings,
            repo,
            llm=llm_abrupt,
            decision_client=decision,
            tts_client=tts_2,
            now=datetime(2026, 12, 13, 8, 0, tzinfo=UTC),
        )
        assert run_abrupt.status == "succeeded"
        ep_abrupt = await repo.get_podcast_episode(run_abrupt.details["episode_id"])
        assert ep_abrupt is not None
        assert len(ep_abrupt.stories) == 3

        assert ep_abrupt.stories[0].transition_in == "Let's dive into our first story."
        # Guardrail synthesized unmistakable Story 1->2 and Story 2->3 bridges referencing both titles.
        assert "That wraps up our look at Cyber War Exclusions Rewrite Policy Wordings" in (
            ep_abrupt.stories[1].transition_in
        )
        assert "Turning now to our next story: Convective Storm Retentions Climb Across Midwest" in (
            ep_abrupt.stories[1].transition_in
        )
        assert "That wraps up our look at Convective Storm Retentions Climb Across Midwest" in (
            ep_abrupt.stories[2].transition_in
        )
        assert "Turning now to our next story: Actuarial AI Governance Audits Expand Nationwide" in (
            ep_abrupt.stories[2].transition_in
        )
        assert ep_abrupt.script_markdown.count("\n\n---\n\n") == 2
        for seg in ep_abrupt.stories:
            assert seg.transition_in in ep_abrupt.script_markdown

        story_ssmls_2 = [req["ssml"] for req in recorded_tts_2[1:4]]
        assert all('<break time="450ms"/>' in ssml for ssml in story_ssmls_2)
        assert "That wraps up our look at Cyber War Exclusions" in story_ssmls_2[1]
        assert "That wraps up our look at Convective Storm Retentions" in story_ssmls_2[2]

        # Duplicate transition prefix in script_text must never be spoken twice.
        deduped = enforce_podcast_script_guardrails(
            {
                "greeting_text": "Hi friend, I'm Andrew.",
                "closing_text": "See you next week!",
                "story_segments": [
                    {
                        "article_id": "a1",
                        "title": "Story One",
                        "transition_in": "Let's dive into our first story.",
                        "script_text": "Let's dive into our first story. First story details.",
                    },
                    {
                        "article_id": "a2",
                        "title": "Story Two",
                        "transition_in": "That wraps up Story One. Turning now to our next story: Story Two.",
                        "script_text": (
                            "That wraps up Story One. Turning now to our next story: Story Two. "
                            "Second story details."
                        ),
                    },
                ],
            },
            {
                "no_stories": False,
                "listener_name": "friend",
                "voice": {"voice_name": "Andrew"},
                "story_refs": [
                    {"article_id": "a1", "title": "Story One"},
                    {"article_id": "a2", "title": "Story Two"},
                ],
            },
        )
        spoken_2 = compose_story_spoken_text(
            deduped["story_segments"][1]["transition_in"],
            deduped["story_segments"][1]["script_text"],
        )
        assert spoken_2.count("That wraps up Story One.") == 1
        assert "Second story details." in spoken_2

        # Inline clear transition inside script_text (with empty transition_in) is preserved without synthesizing a duplicate.
        inline_trans = enforce_podcast_script_guardrails(
            {
                "greeting_text": "Hi friend, I'm Andrew.",
                "closing_text": "See you next week!",
                "story_segments": [
                    {
                        "article_id": "a1",
                        "title": "Story One",
                        "script_text": "Let's dive into our first story about underwriting discipline.",
                    },
                    {
                        "article_id": "a2",
                        "title": "Story Two",
                        "transition_in": "",
                        "script_text": (
                            "Moving on from underwriting discipline, our next big story takes us to catastrophe pricing. "
                            "Reinsurers raised attachment points heading into January renewals."
                        ),
                    },
                ],
            },
            {
                "no_stories": False,
                "listener_name": "friend",
                "voice": {"voice_name": "Andrew"},
                "story_refs": [
                    {"article_id": "a1", "title": "Story One"},
                    {"article_id": "a2", "title": "Story Two"},
                ],
            },
        )
        assert inline_trans["story_segments"][0]["transition_in"] == ""
        assert (
            inline_trans["story_segments"][1]["transition_in"]
            == "Moving on from underwriting discipline, our next big story takes us to catastrophe pricing."
        )
        assert (
            inline_trans["story_segments"][1]["script_text"]
            == "Reinsurers raised attachment points heading into January renewals."
        )
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_single_story_episode_does_not_fabricate_next_story_transition(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    await repo.ensure_seeded()
    try:
        sole_art = _make_article(1, is_top=True, importance=95.0).model_copy(
            update={"id": "art-solo-1", "title": "Sole Insurance Headline of the Week"}
        )
        await repo.save_article(sole_art)
        await enqueue_top_story(repo, sole_art)

        # Even if LLM accidentally puts a bogus "next story" transition on a 1-story episode, guardrail removes it!
        def _bad_single_story_builder(
            _system: str,
            data: dict[str, Any],
            _attempt: int,
        ) -> dict[str, Any]:
            ref = data["context"]["story_refs"][0]
            return {
                "no_stories": False,
                "title": "Outside-in Insights Weekly — Solo Story",
                "summary": "One top story this week.",
                "greeting_text": "Hi friend, Andrew here with this week's single top story.",
                "story_segments": [
                    {
                        "article_id": ref["article_id"],
                        "title": ref["title"],
                        "transition_in": "That wraps up our last story. Moving on to our next story!",
                        "script_text": "Underwriters adjusted property limits across coastal tiers.",
                    }
                ],
                "closing_text": "Thanks for listening, friend — see you next week!",
                "used_internet": False,
            }

        llm, _ = make_test_llm(test_settings, custom_draft_builder=_bad_single_story_builder)
        decision = make_decision_client(test_settings, always_pass=True)
        tts = make_test_tts_client(test_settings)

        run = await run_podcast_producer(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            tts_client=tts,
            now=datetime(2026, 12, 13, 8, 0, tzinfo=UTC),
        )
        assert run.status == "succeeded"
        ep = await repo.get_podcast_episode(run.details["episode_id"])
        assert ep is not None
        assert len(ep.stories) == 1
        trans_lower = ep.stories[0].transition_in.lower()
        assert "next story" not in trans_lower
        assert "wraps up" not in trans_lower
        assert "moving on" not in trans_lower
        assert ep.stories[0].transition_in == "Let's dive into this week's top story."
        assert "---" not in ep.script_markdown
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_podcast_producer_records_eval_trends_and_cleans_orphaned_segments(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    # Seed orphaned segment blobs from an interrupted/crashed earlier run.
    orphan_a = "podcasts/segments/ep-interrupted-crash/00-intro.mp3"
    orphan_b = "podcasts/segments/ep-interrupted-crash/01-art-stale.mp3"
    await seeded_storage.write_binary(orphan_a, b"orphan-audio-a", content_type="audio/mpeg")
    await seeded_storage.write_binary(orphan_b, b"orphan-audio-b", content_type="audio/mpeg")

    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, pass_on_attempt=2)
    tts = make_test_tts_client(test_settings)

    run_dt = datetime(2026, 12, 13, 8, 0, tzinfo=UTC)
    run = await run_podcast_producer(
        test_settings,
        seeded_storage,
        llm=llm,
        decision_client=decision,
        tts_client=tts,
        now=run_dt,
    )
    assert run.status == "succeeded"
    assert run.details["orphaned_segments_cleaned"] == 2
    assert run.details["eval_trends"]["recorded"] is True

    # Orphaned segment blobs were removed, while the newly published episode's segments remain intact.
    assert await seeded_storage.read_binary(orphan_a) is None
    assert await seeded_storage.read_binary(orphan_b) is None
    ep = await seeded_storage.get_podcast_episode(run.details["episode_id"])
    assert ep is not None
    assert await seeded_storage.read_binary(f"podcasts/segments/{ep.id}/00-intro.mp3") is not None

    # Eval outcome was persisted into eval_trends/podcast_producer.json.
    trend_raw = await seeded_storage.read_artifact("eval_trends/podcast_producer.json")
    assert trend_raw is not None
    assert trend_raw["agent_name"] == "podcast_producer"
    assert trend_raw["total_runs_recorded"] == 1
    assert len(trend_raw["recent_runs"]) == 1
    assert trend_raw["recent_runs"][0]["run_id"] == run.id
    assert trend_raw["recent_runs"][0]["passed"] is True
    assert trend_raw["recent_runs"][0]["attempts"] == 2

    # Lease must be released cleanly after completion.
    assert await seeded_storage.list_active_leases(now=run_dt) == []


@pytest.mark.asyncio
async def test_podcast_producer_lease_contention_and_empty_stock_short_circuit(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    await repo.ensure_seeded()
    try:
        llm, chat = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=False)
        tts_requests: list[dict[str, Any]] = []
        tts = make_test_tts_client(test_settings, recorded_requests=tts_requests)

        # 1. Empty stock (and zero articles in storage) -> clean non-error short-circuit, zero LLM/TTS calls.
        empty_run = await run_podcast_producer(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            tts_client=tts,
        )
        assert empty_run.status == "succeeded"
        assert empty_run.artifacts_created == 0
        assert empty_run.details["skipped"] is True
        assert empty_run.details["skip_reason"] == "empty_stock"
        assert empty_run.details["episode_id"] is None
        assert len(chat.tool_calls_made) == 0
        assert len(tts_requests) == 0
        # Voice rotation was NOT consumed.
        assert peek_next_voice(await repo.get_voice_rotation()).voice_name == "Andrew"

        # 2. Lease held by another runner -> clean non-error skip, zero LLM/TTS calls, stock untouched.
        art = _make_article(1, is_top=True, importance=90.0)
        await repo.save_article(art)
        await enqueue_top_story(repo, art)
        assert await repo.acquire_workflow_lease("podcast_producer", "run-other-active", ttl_seconds=300)

        skipped_run = await run_podcast_producer(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            tts_client=tts,
        )
        assert skipped_run.status == "succeeded"
        assert skipped_run.artifacts_created == 0
        assert skipped_run.details["skipped"] is True
        assert skipped_run.details["skip_reason"] == "lease_held"
        assert len(chat.tool_calls_made) == 0
        assert len(tts_requests) == 0
        # Existing runner's lease and stock remain intact.
        assert len((await repo.get_top_story_stock()).entries) == 1
        active_leases = await repo.list_active_leases()
        assert len(active_leases) == 1
        assert active_leases[0].owner_run_id == "run-other-active"
    finally:
        await repo.close()


def test_atomic_concurrent_enqueue_and_drain_never_loses_or_double_drains(work_dir: Path) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        # Concurrent enqueue of 12 distinct stories loses zero inflows.
        def _enqueue_worker(idx: int) -> None:
            ref = TopStoryRef(
                article_id=f"art-atomic-{idx:02d}",
                title=f"Atomic Story {idx}",
                published_at=f"2026-12-{(idx % 28) + 1:02d}T07:00:00Z",
                importance_score=80.0 + idx,
            )
            asyncio.run(enqueue_top_story(repo, ref, max_size=7))

        with ThreadPoolExecutor(max_workers=6) as pool:
            for fut in [pool.submit(_enqueue_worker, i) for i in range(12)]:
                fut.result()

        stock_after_enqueue = asyncio.run(repo.get_top_story_stock())
        assert stock_after_enqueue.inflow_total == 12
        assert len(stock_after_enqueue.entries) == 7
        expected_ids = {e.article_id for e in stock_after_enqueue.entries}

        # Concurrent drain of 10 workers against 7 stocked stories: exactly 7 unique stories drained, zero duplicates!
        def _drain_worker() -> str | None:
            drained, _ = asyncio.run(drain_next_top_story(repo))
            return drained.article_id if drained is not None else None

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = [fut.result() for fut in [pool.submit(_drain_worker) for _ in range(10)]]

        non_none = [art_id for art_id in results if art_id is not None]
        assert len(non_none) == 7
        assert set(non_none) == expected_ids

        final_stock = asyncio.run(repo.get_top_story_stock())
        assert final_stock.entries == []
        assert final_stock.drained_total == 7
    finally:
        asyncio.run(repo.close())


@pytest.mark.asyncio
async def test_spanish_multi_story_podcast_preserves_localized_transitions_without_english_overwrite(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    await repo.ensure_seeded()
    try:
        goals = (await repo.get_goals()).model_copy(update={"language": "es"})
        await repo.save_goals(goals)

        articles = [
            _make_article(1, is_top=True, importance=92.0).model_copy(
                update={"id": "art-es-1", "title": "Exclusiones cibernéticas en renovaciones de seguros"}
            ),
            _make_article(2, is_top=True, importance=90.0).model_copy(
                update={"id": "art-es-2", "title": "Retenciones por tormentas convectivas en aumento"}
            ),
        ]
        for art in articles:
            await repo.save_article(art)
            await enqueue_top_story(repo, art)

        spanish_transition_1 = "Comencemos con nuestra primera historia de la semana."
        spanish_transition_2 = (
            "Con esto cerramos nuestro análisis de exclusiones cibernéticas. "
            "Ahora pasemos a nuestra siguiente historia sobre tormentas convectivas."
        )

        def _spanish_draft_builder(
            _system: str,
            data: dict[str, Any],
            _attempt: int,
        ) -> dict[str, Any]:
            assert data["context"]["language"] == "es"
            refs = data["context"]["story_refs"]
            return {
                "no_stories": False,
                "title": "Resumen Semanal Outside-in Insights",
                "summary": "Dos historias clave del sector asegurador en español.",
                "greeting_text": "¡Hola amigo! Soy Andrew y te traigo las historias clave de la semana.",
                "story_segments": [
                    {
                        "article_id": refs[0]["article_id"],
                        "title": refs[0]["title"],
                        "transition_in": spanish_transition_1,
                        "script_text": "Las aseguradoras están aclarando las cláusulas de exclusión cibernética.",
                    },
                    {
                        "article_id": refs[1]["article_id"],
                        "title": refs[1]["title"],
                        "transition_in": spanish_transition_2,
                        "script_text": "Las retenciones por granizo subieron con fuerza en la última renovación.",
                    },
                ],
                "closing_text": "Gracias por escuchar, amigo. ¡Nos vemos la próxima semana!",
                "used_internet": False,
            }

        llm, _ = make_test_llm(test_settings, custom_draft_builder=_spanish_draft_builder)
        decision = make_decision_client(test_settings, always_pass=True)
        recorded_tts: list[dict[str, Any]] = []
        tts = make_test_tts_client(test_settings, recorded_requests=recorded_tts)

        run_dt = datetime(2026, 12, 13, 8, 0, tzinfo=UTC)
        run = await run_podcast_producer(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            tts_client=tts,
            now=run_dt,
        )
        assert run.status == "succeeded"

        staged_input = await repo.read_artifact(run.details["input_path"])
        assert staged_input is not None
        assert staged_input["language"] == "es"

        ep = await repo.get_podcast_episode(run.details["episode_id"])
        assert ep is not None
        assert ep.language == "es"
        assert len(ep.stories) == 2
        assert ep.stories[0].transition_in == spanish_transition_1
        assert ep.stories[1].transition_in == spanish_transition_2
        assert ep.greeting_text == "¡Hola amigo! Soy Andrew y te traigo las historias clave de la semana."
        assert "That wraps up" not in ep.stories[1].transition_in
        assert "Turning now to our next story" not in ep.stories[1].transition_in
        assert "Let's dive into" not in ep.stories[0].transition_in
        assert "Hi friend" not in ep.greeting_text
        assert spanish_transition_1 in ep.script_markdown
        assert spanish_transition_2 in ep.script_markdown

        story_ssmls = [req["ssml"] for req in recorded_tts[1:3]]
        assert spanish_transition_1 in story_ssmls[0]
        assert spanish_transition_2 in story_ssmls[1]
        assert "That wraps up" not in story_ssmls[1]

        # Direct guardrail checks: non-English missing transitions stay empty rather than injecting English.
        missing_es = enforce_podcast_script_guardrails(
            {
                "greeting_text": "¡Hola amigo! Soy Andrew.",
                "closing_text": "¡Hasta la próxima semana!",
                "story_segments": [
                    {
                        "article_id": "a1",
                        "title": "Historia Uno",
                        "transition_in": "",
                        "script_text": "Detalles de la primera historia.",
                    },
                    {
                        "article_id": "a2",
                        "title": "Historia Dos",
                        "transition_in": "",
                        "script_text": "Detalles de la segunda historia.",
                    },
                ],
            },
            {
                "language": "es",
                "no_stories": False,
                "listener_name": "friend",
                "voice": {"voice_name": "Andrew"},
                "story_refs": [
                    {"article_id": "a1", "title": "Historia Uno"},
                    {"article_id": "a2", "title": "Historia Dos"},
                ],
            },
        )
        assert missing_es["story_segments"][0]["transition_in"] == ""
        assert missing_es["story_segments"][1]["transition_in"] == ""

        # Prompt explicitly instructs localized transition_in.
        prompt = build_podcast_prompt("contexts/in.json", "drafts/out.json", 1, None)
        assert "configured language" in prompt.lower()
        assert "transition_in" in prompt
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_podcast_producer_lease_ttl_900s_renewal_and_injected_now(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    assert test_settings.workflow_lease_ttl_seconds == 300

    class _SpyStorage(LocalFileStorageRepository):
        def __init__(self, root: Path, *, settings: Settings) -> None:
            super().__init__(root, settings=settings)
            self.acquire_calls: list[dict[str, Any]] = []
            self.release_calls: list[dict[str, Any]] = []

        async def acquire_workflow_lease(
            self,
            workflow_name: str,
            run_id: str,
            ttl_seconds: int = 300,
            *,
            now: datetime | None = None,
        ) -> bool:
            self.acquire_calls.append(
                {
                    "workflow_name": workflow_name,
                    "run_id": run_id,
                    "ttl_seconds": ttl_seconds,
                    "now": now,
                }
            )
            return await super().acquire_workflow_lease(
                workflow_name, run_id, ttl_seconds=ttl_seconds, now=now
            )

        async def release_workflow_lease(
            self,
            workflow_name: str,
            run_id: str,
            *,
            now: datetime | None = None,
        ) -> None:
            self.release_calls.append(
                {
                    "workflow_name": workflow_name,
                    "run_id": run_id,
                    "now": now,
                }
            )
            await super().release_workflow_lease(workflow_name, run_id, now=now)

    repo = _SpyStorage(work_dir, settings=test_settings)
    await repo.ensure_seeded()
    try:
        for i in (1, 2):
            art = _make_article(i, is_top=True, importance=90.0)
            await repo.save_article(art)
            await enqueue_top_story(repo, art)

        t0 = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)
        # Active lease from another run relative to injected `t0` blocks run_podcast_producer at `t0`.
        assert await repo.acquire_workflow_lease(
            "podcast_producer", "run-other-holder", ttl_seconds=60, now=t0
        )

        llm, _ = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True)
        tts = make_test_tts_client(test_settings)

        blocked_run = await run_podcast_producer(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            tts_client=tts,
            now=t0 + timedelta(seconds=30),
        )
        assert blocked_run.details["skipped"] is True
        assert blocked_run.details["skip_reason"] == "lease_held"

        # Once injected `now` advances past the other lease's expiry, podcast_producer acquires
        # with TTL >= 900s, renews before each story TTS call, and releases with injected `now`.
        repo.acquire_calls.clear()
        repo.release_calls.clear()
        t_run = t0 + timedelta(seconds=65)
        run = await run_podcast_producer(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
            tts_client=tts,
            now=t_run,
        )
        assert run.status == "succeeded"
        assert run.details["stories_drained"] == 2

        # 1 initial acquire + 2 per-story renewals = 3 acquire calls, all TTL >= 900 and using `t_run`.
        assert len(repo.acquire_calls) == 3
        for call in repo.acquire_calls:
            assert call["workflow_name"] == "podcast_producer"
            assert call["run_id"] == run.id
            assert call["ttl_seconds"] >= 900
            assert call["now"] == t_run

        assert len(repo.release_calls) == 1
        assert repo.release_calls[0]["run_id"] == run.id
        assert repo.release_calls[0]["now"] == t_run

        # Lease is cleanly expired at `t_run`.
        assert await repo.list_active_leases(now=t_run) == []
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_podcast_producer_weekly_rerank_top_7_and_trends_to_watch_citation_validation(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    from outside_in_agents.helpers.models import Development, EvidenceRecord

    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    await repo.ensure_seeded()
    try:
        now = datetime(2026, 12, 13, 8, 0, tzinfo=UTC)

        # Seed 10 drafted developments inside the last 7 days + 2 older (>7 days) developments.
        # Highest 7 within window should be selected by (importance_score, novelty * breadth)!
        seeded_ev_ids: list[str] = []
        for idx in range(1, 13):
            is_old = idx >= 11
            ts = now - timedelta(days=10 if is_old else (idx % 6) + 1)
            ts_iso = ts.replace(microsecond=0).isoformat().replace("+00:00", "Z")
            ev_id = f"ev-week-{idx:02d}"
            ev = EvidenceRecord(
                id=ev_id,
                facet="Catastrophe trends",
                claim=f"Verified development #{idx} shifted underwriting retentions by {idx} percent.",
                quote=f"Underwriting retention shifted by {idx}% in Q4.",
                url=f"https://www.swissre.com/institute/dev-{idx:02d}.html",
                title=f"Swiss Re Report #{idx}",
                domain="www.swissre.com",
                site_id="site-swissre",
                reported_published_at="2026-12-10",
                first_seen_at=ts,
                sweep_run_id="sweep-week",
            )
            await repo.upsert_evidence_records([ev])
            seeded_ev_ids.append(ev_id)

            # Give idx=11,12 very high importance (99) to prove >7-day developments are EXCLUDED!
            # Give idx=1..10 scores 71..80 so top 7 are idx=10,9,8,7,6,5,4!
            breadth = 99 if is_old else (70 + idx)
            novelty = 99 if is_old else (70 + idx)
            importance = round(0.6 * breadth + 0.4 * novelty, 1)

            art = _make_article(idx, is_top=True, importance=importance).model_copy(
                update={
                    "id": f"art-dev-{idx:02d}",
                    "title": f"Weekly Development #{idx}",
                    "published_at": ts_iso,
                    "breadth_of_impact_score": breadth,
                    "novelty_score": novelty,
                    "importance_score": importance,
                    "development_id": f"dev-week-{idx:02d}",
                }
            )
            await repo.save_article(art)
            await repo.save_development(
                Development(
                    id=f"dev-week-{idx:02d}",
                    facets=["Catastrophe trends"],
                    title=art.title,
                    evidence_ids=[ev_id],
                    status="drafted",
                    article_id=art.id,
                    first_seen_at=ts,
                    last_updated_at=ts,
                    importance_score=importance,
                    breadth_score=float(breadth),
                    novelty_score=float(novelty),
                )
            )

        # Case 1 (Fail-then-fix Trends to Watch citations):
        # Attempt 1 emits an unmapped sentence -> deterministic validator rejects BEFORE Decision-1.1!
        # Attempt 2 provides valid citations -> passes deterministic validator + Decision-1.1!
        def _trends_fail_then_fix(
            system_text: str,
            data: dict[str, Any],
            attempt: int,
        ) -> dict[str, Any]:
            from test_doubles import _build_default_draft

            draft = _build_default_draft(
                system_text,
                data["context"],
                data["crawl_docs"],
                data["fiq_hits"],
                data["goals"],
                article_docs=data["article_docs"],
                evidence_docs=data["evidence_docs"],
            )
            if attempt == 1:
                draft["trends_to_watch"] = {
                    "title": "Trends to Watch",
                    "transition_in": "Before we wrap up, here are our Trends to Watch.",
                    "spoken_script": "Retentions are rising fast. Uncited speculation with no evidence.",
                    "claims": [
                        {
                            "sentence": "Retentions are rising fast.",
                            "evidence_ids": [data["context"]["evidence_ids"][0]],
                            "section": "trends_to_watch",
                        }
                    ],
                }
            else:
                assert "Trends to Watch citation validation failed" in data["prompt"]
            return draft

        decision_reqs: list[dict[str, Any]] = []
        llm_fix, chat_fix = make_test_llm(test_settings, custom_draft_builder=_trends_fail_then_fix)
        decision = make_decision_client(test_settings, always_pass=True, recorded_requests=decision_reqs)
        tts_reqs: list[dict[str, Any]] = []
        tts = make_test_tts_client(test_settings, recorded_requests=tts_reqs)

        run = await run_podcast_producer(
            test_settings,
            repo,
            llm=llm_fix,
            decision_client=decision,
            tts_client=tts,
            now=now,
        )
        assert run.status == "succeeded"
        assert run.revisions == 1
        assert run.details["selection_mode"] == "weekly_rerank"
        assert run.details["stories_drained"] == 7
        assert run.details["has_trends_to_watch"] is True
        assert run.details["trends_claims_count"] >= 2
        # Decision-1.1 was NOT called on attempt 1 (deterministic citation failure), called ONCE on attempt 2!
        assert len(decision_reqs) == 1
        assert "read_evidence_records" in [name for name, _ in chat_fix.tool_calls_made]

        ep = await repo.get_podcast_episode(run.details["episode_id"])
        assert ep is not None
        assert ep.selection_mode == "weekly_rerank"
        assert len(ep.stories) == 7
        # Exact top 7 from last 7 days (idx=10 down to idx=4; older idx=11,12 excluded!).
        assert [s.article_id for s in ep.stories] == [f"art-dev-{i:02d}" for i in range(10, 3, -1)]
        assert [s.development_id for s in ep.stories] == [f"dev-week-{i:02d}" for i in range(10, 3, -1)]
        assert ep.trends_to_watch is not None
        assert ep.trends_to_watch.title == "Trends to Watch"
        assert len(ep.trends_to_watch.claims) >= 2
        assert len(ep.trends_to_watch.evidence_refs) >= 1
        assert all(
            ref.quote_source_label == "quoted by agent from source"
            for ref in ep.trends_to_watch.evidence_refs
        )
        assert "### Trends to Watch" in ep.script_markdown
        # TTS synthesized: 1 intro + 7 stories + 1 Trends to Watch + 1 closing = 10 segments!
        assert len(tts_reqs) == 10
        assert "Trends to Watch" in tts_reqs[8]["ssml"]
        assert '<break time="450ms"/>' in tts_reqs[8]["ssml"]

        # Case 2 (Persistent citation failure across all 4 cycles):
        # Stops bounded at 4 cycles, 0 Decision-1.1 calls, 0 TTS calls, returns needs_review!
        def _always_bad_trends(system_text: str, data: dict[str, Any], _attempt: int) -> dict[str, Any]:
            from test_doubles import _build_default_draft

            draft = _build_default_draft(
                system_text,
                data["context"],
                data["crawl_docs"],
                data["fiq_hits"],
                data["goals"],
                article_docs=data["article_docs"],
                evidence_docs=data["evidence_docs"],
            )
            draft["trends_to_watch"] = {
                "title": "Trends to Watch",
                "spoken_script": "Completely fabricated trend with bad id.",
                "claims": [
                    {
                        "sentence": "Completely fabricated trend with bad id.",
                        "evidence_ids": ["ev-does-not-exist"],
                        "section": "trends_to_watch",
                    }
                ],
            }
            return draft

        bad_decision_reqs: list[dict[str, Any]] = []
        bad_tts_reqs: list[dict[str, Any]] = []
        llm_bad, _ = make_test_llm(test_settings, custom_draft_builder=_always_bad_trends)
        bad_decision = make_decision_client(
            test_settings, always_pass=True, recorded_requests=bad_decision_reqs
        )
        bad_tts = make_test_tts_client(test_settings, recorded_requests=bad_tts_reqs)

        failed_run = await run_podcast_producer(
            test_settings,
            repo,
            llm=llm_bad,
            decision_client=bad_decision,
            tts_client=bad_tts,
            now=now + timedelta(minutes=10),
        )
        assert failed_run.status == "needs_review"
        assert failed_run.revisions == 3  # 4 total cycles!
        assert failed_run.artifacts_created == 0
        assert bad_decision_reqs == []
        assert bad_tts_reqs == []
    finally:
        await repo.close()
