"""Tests for Weekly Podcast Producer MAF workflow, Stock & Flow, US->UK->AUS voices, TTS, and retention."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_doubles import make_decision_client, make_test_llm, make_test_tts_client

from outside_in_agents.feedback_provider import run_feedback_provider
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_tts import (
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
    ensure_stock_populated_from_articles,
    record_top_story_inflow,
)
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.podcast_producer import run_podcast_producer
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
