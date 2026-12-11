"""Weekly Podcast Producer workflow (`PodcastProducerAgent -> EvalAgent`, up to 4 bounded passes).

Lifecycle:
1. Acquire a distributed `podcast_producer` workflow lease (skipping cleanly if another run holds
   it), inspect the Systems Dynamics Top-Story Stock (backfilling from existing ResearchArticles if
   empty), short-circuit cleanly when zero stories are available, read the last authenticated
   listener name (default `"friend"`), and peek the next Microsoft Foundry neural voice in the
   US -> UK -> AUS rotation. Stage lightweight refs on disk.
2. Run the MAF `PodcastProducerAgent -> EvalAgent` loop (up to 4 passes via Decision 1.1) and
   record the evaluation outcome into the eval-trend refinement loop.
3. On Decision-1.1 PASS:
   - Synthesize the intro segment (`greeting_text`) via Microsoft Foundry Speech TTS.
   - Drain the Top-Story Stock **one story at a time** via `drain_next_top_story`, synthesizing
     each story's spoken `transition_in` + `<break time="450ms"/>` + `script_text` and persisting
     each MP3 segment to durable storage as each story drains.
   - Synthesize the closing farewell segment (`closing_text`).
   - Assemble intro + story segments + closing into ONE browser-streamable MP3 with 350 ms pauses
     around intro/closing and distinct 850 ms acoustic pauses between consecutive stories
     (`podcasts/audio/<episode_id>.mp3`).
   - Save `PodcastEpisode` metadata, enforce the 4-episode retention limit, prune orphaned segment
     blobs, and advance US -> UK -> AUS voice rotation & `recent_greetings`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from agent_framework import Workflow, WorkflowBuilder

from outside_in_agents.eval import (
    DEFAULT_MAX_ATTEMPTS,
    EvalAgent,
    EvalOutcomeRef,
    WorkflowStart,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.eval_trends import record_eval_run_and_check_trends
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.foundry_tts import (
    DEFAULT_SEGMENT_PAUSE_MS,
    STORY_BOUNDARY_PAUSE_MS,
    FoundryTTSClient,
    advance_voice_rotation,
    assemble_mp3_segments,
    estimate_mp3_duration_seconds,
    peek_next_voice,
)
from outside_in_agents.helpers.models import (
    PodcastEpisode,
    PodcastStorySegment,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.helpers.podcast_stock import (
    drain_next_top_story,
    ensure_stock_populated_from_articles,
)
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.storage_tools import build_podcast_producer_storage_tools
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.podcast_producer_agent import (
    PODCAST_PRODUCER_INSTRUCTIONS,
    PodcastProducerAgent,
    split_story_transition_and_body,
)

DEFAULT_PODCAST_RETENTION_LIMIT = 4

EVAL_INSTRUCTIONS = (
    "Evaluate the Weekly Podcast Producer script stored on disk. Verify that: "
    "(1) when stories exist, `greeting_text` greets the listener by their Entra first name (or 'friend'), "
    "introduces the selected voice host by first name, and is noticeably varied from `recent_greetings` "
    "(or, when zero stories exist, `no_stories=true` with a clear `summary`); "
    "(2) each entry in `story_segments` includes `article_id`, `title`, `transition_in`, and `script_text` "
    "faithfully summarizing its grounded `ResearchArticle` from storage in warm, natural spoken podcast "
    "prose aligned with the owner's industry focus and goals; "
    "(3) whenever multiple stories are present (`len(story_segments) > 1`), EVERY transition between "
    "consecutive stories (`transition_in` / story handoff) clearly and unmistakably signals that the "
    "previous story has concluded and a new story is beginning so listeners always know when one story "
    "ends and the next begins (and single-story episodes do NOT fabricate a 'next story' transition); "
    "(4) `closing_text` ends with a friendly 'see you next week' farewell in the owner's configured "
    "language; and (5) all active `podcast_producer` Storage addendums and owner goals are honored."
)


def _format_week_label(dt: datetime) -> str:
    return f"Week of {dt.strftime('%B %d, %Y').replace(' 0', ' ')}"


def _build_script_markdown(
    *,
    greeting_text: str,
    stories: list[PodcastStorySegment],
    closing_text: str,
) -> str:
    sections: list[str] = [f"### Opening\n\n{greeting_text}"]
    for idx, story in enumerate(stories, start=1):
        if idx > 1:
            sections.append("---")
        transition_part, body_part = split_story_transition_and_body(
            story.transition_in,
            story.script_text,
        )
        story_parts: list[str] = [f"### Story {idx}: {story.title}"]
        if transition_part:
            story_parts.append(f"*{transition_part}*")
        if body_part:
            story_parts.append(body_part)
        sections.append("\n\n".join(story_parts))
    sections.append(f"### Closing\n\n{closing_text}")
    return "\n\n".join(sections)


def build_podcast_producer_workflow(
    *,
    llm: FoundryLLMClient,
    decision_client: SystemOneDecisionClient,
    storage: StorageRepository,
    settings: Settings,
    max_attempts: int | None = None,
) -> tuple[Workflow, PodcastProducerAgent, EvalAgent]:
    """Build the MAF graph: `PodcastProducerAgent -> EvalAgent` with conditional retry <= 4 cycles."""
    limit = max_attempts if max_attempts is not None else settings.max_eval_attempts
    storage_tools = build_podcast_producer_storage_tools(storage)
    agent = PodcastProducerAgent(llm=llm, storage_tools=storage_tools)
    evaluator = EvalAgent(
        eval_instructions=EVAL_INSTRUCTIONS,
        decision_client=decision_client,
        storage=storage,
        max_attempts=limit,
        executor_id="podcast_producer_eval",
    )
    workflow = (
        WorkflowBuilder(
            start_executor=agent,
            max_iterations=max(limit, DEFAULT_MAX_ATTEMPTS) * 4,
            name="podcast_producer_workflow",
            description="Weekly Podcast Producer agent gated by Microsoft Decision 1.1 EvalAgent.",
            output_from=[evaluator],
        )
        .add_edge(agent, evaluator)
        .add_edge(
            evaluator,
            agent,
            condition=lambda outcome: not outcome.passed and outcome.attempt < limit,
        )
        .build()
    )
    return workflow, agent, evaluator


async def run_podcast_producer(
    settings: Settings,
    storage: StorageRepository,
    *,
    llm: FoundryLLMClient | None = None,
    decision_client: SystemOneDecisionClient | None = None,
    tts_client: FoundryTTSClient | None = None,
    max_episodes_retained: int = DEFAULT_PODCAST_RETENTION_LIMIT,
    now: datetime | None = None,
) -> WorkflowRun:
    """Produce one Weekly Podcast MP3 episode by draining the Top-Story Stock via MAF + Foundry TTS."""
    started_at = utc_now_iso()
    run_id = f"run-podcast-{uuid.uuid4().hex[:10]}"
    current_dt = now or datetime.now(UTC)
    week_label = _format_week_label(current_dt)

    owns_llm = llm is None
    owns_decision = decision_client is None
    owns_tts = tts_client is None
    llm_client = llm or FoundryLLMClient(settings)
    decision = decision_client or SystemOneDecisionClient(settings)
    tts = tts_client or FoundryTTSClient(settings)

    lease_ttl = max(settings.workflow_lease_ttl_seconds, 900)
    lease_acquired = False
    try:
        lease_acquired = await storage.acquire_workflow_lease(
            "podcast_producer",
            run_id,
            ttl_seconds=lease_ttl,
            now=now,
        )
        if not lease_acquired:
            run = WorkflowRun(
                id=run_id,
                workflow="podcast_producer",
                status="succeeded",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary=(
                    "Podcast Producer skipped: another podcast_producer run currently holds the "
                    "distributed workflow lease."
                ),
                artifacts_created=0,
                details={
                    "skipped": True,
                    "skip_reason": "lease_held",
                    "episode_id": None,
                    "stories_drained": 0,
                },
            )
            await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
            return run

        # STAGE 1: Load Top-Story Stock (backfilling if empty), last listener name, and next voice.
        goals = await storage.get_goals()
        stock = await ensure_stock_populated_from_articles(storage)
        last_user = await storage.get_last_user()
        listener_name = (
            last_user.first_name.strip()
            if last_user is not None and last_user.first_name.strip()
            else "friend"
        )
        rotation = await storage.get_voice_rotation()
        voice = peek_next_voice(rotation)

        story_refs = [ref.model_dump(mode="json") for ref in stock.entries]
        if not story_refs:
            run = WorkflowRun(
                id=run_id,
                workflow="podcast_producer",
                status="succeeded",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary="No Top Stories available in storage to produce a weekly podcast episode yet.",
                artifacts_created=0,
                details={
                    "skipped": True,
                    "skip_reason": "empty_stock",
                    "episode_id": None,
                    "listener_name": listener_name,
                    "voice_name": voice.voice_name,
                    "voice_id": voice.voice_id,
                    "voice_region": voice.voice_region,
                    "stories_drained": 0,
                    "stock_remaining": 0,
                },
            )
            await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
            return run

        input_path = await storage.write_artifact(
            f"contexts/podcast_producer/{run_id}/input.json",
            {
                "run_id": run_id,
                "week_label": week_label,
                "language": goals.language,
                "no_stories": False,
                "listener_name": listener_name,
                "voice": voice.model_dump(mode="json"),
                "recent_greetings": list(rotation.recent_greetings),
                "story_refs": story_refs,
            },
        )

        # STAGE 2: Run MAF `PodcastProducerAgent -> EvalAgent` script review loop (<= 4 passes).
        workflow, _agent, eval_agent = build_podcast_producer_workflow(
            llm=llm_client,
            decision_client=decision,
            storage=storage,
            settings=settings,
        )
        run_result = await workflow.run(
            WorkflowStart(run_id=run_id, workflow_name="podcast_producer", input_path=input_path)
        )
        outputs = run_result.get_outputs()
        if not outputs or not isinstance(outputs[-1], EvalOutcomeRef):
            raise RuntimeError("Podcast Producer MAF workflow terminated without yielding an EvalOutcomeRef.")
        outcome: EvalOutcomeRef = outputs[-1]
        draft_out: dict[str, Any] = await storage.read_artifact(outcome.draft_path) or {}

        # Record eval outcome and trigger live instruction refinement if a recurring trend crosses threshold.
        eval_attempts = eval_agent.evaluations or outcome.evaluations
        eval_trend_result: dict[str, Any] = {}
        if eval_attempts:
            eval_trend_result = await record_eval_run_and_check_trends(
                storage,
                llm_client,
                settings,
                workflow_name="podcast_producer",
                agent_name="podcast_producer",
                run_id=run_id,
                evaluations=eval_attempts,
                base_instructions=PODCAST_PRODUCER_INSTRUCTIONS,
            )

        if not outcome.passed:
            run = WorkflowRun(
                id=run_id,
                workflow="podcast_producer",
                status=outcome.status,
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=outcome.evaluation.revisions,
                evaluation=outcome.evaluation,
                summary=(
                    f"Podcast script required review after {outcome.evaluation.revisions} revision(s): "
                    f"{outcome.evaluation.revision_feedback}"
                ),
                artifacts_created=0,
                details={
                    "episode_id": None,
                    "listener_name": listener_name,
                    "voice_name": voice.voice_name,
                    "voice_id": voice.voice_id,
                    "voice_region": voice.voice_region,
                    "stories_drained": 0,
                    "stock_remaining": len(stock.entries),
                    "input_path": input_path,
                    "draft_path": outcome.draft_path,
                    "eval_path": outcome.eval_path,
                    "trace": outcome.trace,
                    "eval_trends": eval_trend_result,
                },
            )
            await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
            return run

        # STAGE 3: Synthesize intro, drain Stock ONE story at a time to durable MP3 segments,
        # synthesize closing, assemble ONE MP3, enforce retention + orphan cleanup, advance rotation.
        episode_id = f"ep-{current_dt.strftime('%Y%m%d')}-{uuid.uuid4().hex[:8]}"
        greeting_text = str(draft_out["greeting_text"]).strip()
        closing_text = str(draft_out["closing_text"]).strip()
        episode_title = str(draft_out.get("title") or f"Outside-in Insights Weekly — {week_label}").strip()
        episode_summary = str(draft_out.get("summary") or "").strip()

        raw_segments = draft_out.get("story_segments") or []
        segments_by_article_id: dict[str, dict[str, str]] = {
            str(seg["article_id"]): {
                "transition_in": str(seg.get("transition_in") or "").strip(),
                "script_text": str(seg.get("script_text") or "").strip(),
            }
            for seg in raw_segments
            if isinstance(seg, dict) and seg.get("article_id")
        }

        all_audio_segments: list[bytes] = []

        # 3a. Intro segment
        intro_bytes = await tts.synthesize_text(greeting_text, voice, language=goals.language)
        intro_seg_path = f"podcasts/segments/{episode_id}/00-intro.mp3"
        await storage.write_binary(intro_seg_path, intro_bytes, content_type="audio/mpeg")
        all_audio_segments.append(intro_bytes)

        # 3b. Single-item durable Stock outflow: synthesize each story's transition + body, then drain it!
        published_stories: list[PodcastStorySegment] = []
        current_stock = stock
        is_english = ((goals.language or "").strip().lower() or "en").startswith("en")
        for seg_idx, planned_ref in enumerate(stock.entries, start=1):
            await storage.acquire_workflow_lease(
                "podcast_producer",
                run_id,
                ttl_seconds=lease_ttl,
                now=now,
            )
            seg_data = segments_by_article_id.get(planned_ref.article_id) or {}
            script_text = seg_data.get("script_text") or (
                f"Here is a key story from this week: {planned_ref.title}."
                if is_english
                else planned_ref.title
            )
            transition_in = seg_data.get("transition_in") or ""
            if is_english and seg_idx > 1 and not transition_in:
                prev_clean = published_stories[-1].title.strip().rstrip(".")
                curr_clean = planned_ref.title.strip().rstrip(".")
                transition_in = (
                    f"That wraps up our look at {prev_clean}. Turning now to our next story: {curr_clean}."
                )

            transition_part, body_part = split_story_transition_and_body(transition_in, script_text)
            seg_bytes = await tts.synthesize_text(
                body_part,
                voice,
                language=goals.language,
                transition_in=transition_part or None,
            )
            seg_path = f"podcasts/segments/{episode_id}/{seg_idx:02d}-{planned_ref.article_id}.mp3"
            await storage.write_binary(seg_path, seg_bytes, content_type="audio/mpeg")
            seg_duration = estimate_mp3_duration_seconds(seg_bytes)
            all_audio_segments.append(seg_bytes)

            drained_ref, current_stock = await drain_next_top_story(
                storage,
                expected_article_id=planned_ref.article_id,
            )
            active_ref = drained_ref or planned_ref
            published_stories.append(
                PodcastStorySegment(
                    article_id=active_ref.article_id,
                    title=active_ref.title,
                    published_at=active_ref.published_at,
                    topics=list(active_ref.topics),
                    importance_score=float(active_ref.importance_score),
                    script_text=script_text,
                    transition_in=transition_part,
                    segment_blob_path=seg_path,
                    duration_seconds=seg_duration,
                )
            )

        # 3c. Closing segment
        closing_bytes = await tts.synthesize_text(closing_text, voice, language=goals.language)
        closing_seg_path = f"podcasts/segments/{episode_id}/99-closing.mp3"
        await storage.write_binary(closing_seg_path, closing_bytes, content_type="audio/mpeg")
        all_audio_segments.append(closing_bytes)

        # 3d. Assemble ONE browser-streamable MP3 with distinct inter-story boundary pauses (850 ms)
        # between consecutive stories and crisp 350 ms pauses around intro/closing.
        segment_pauses_ms = (
            [DEFAULT_SEGMENT_PAUSE_MS]
            + [STORY_BOUNDARY_PAUSE_MS] * max(0, len(published_stories) - 1)
            + [DEFAULT_SEGMENT_PAUSE_MS]
        )
        final_mp3, total_duration = assemble_mp3_segments(
            all_audio_segments,
            pause_ms=DEFAULT_SEGMENT_PAUSE_MS,
            story_boundary_pause_ms=STORY_BOUNDARY_PAUSE_MS,
            segment_pauses_ms=segment_pauses_ms,
        )
        audio_blob_path = f"podcasts/audio/{episode_id}.mp3"

        episode = PodcastEpisode(
            id=episode_id,
            title=episode_title,
            published_at=utc_now_iso(),
            week_label=week_label,
            listener_name=listener_name,
            voice_name=voice.voice_name,
            voice_id=voice.voice_id,
            voice_region=voice.voice_region,
            voice_locale=voice.voice_locale,
            voice_family=voice.voice_family,
            greeting_text=greeting_text,
            closing_text=closing_text,
            script_markdown=_build_script_markdown(
                greeting_text=greeting_text,
                stories=published_stories,
                closing_text=closing_text,
            ),
            summary=episode_summary,
            story_count=len(published_stories),
            stories=published_stories,
            audio_blob_path=audio_blob_path,
            audio_url=f"/api/podcasts/{episode_id}/audio",
            audio_content_type="audio/mpeg",
            audio_size_bytes=len(final_mp3),
            duration_seconds=total_duration,
            language=goals.language,
            evaluation=outcome.evaluation,
        )
        saved_episode, pruned_ids = await storage.save_podcast_episode_with_retention(
            episode,
            final_mp3,
            max_episodes=max_episodes_retained,
        )
        retained_episodes = await storage.list_podcast_episodes()
        valid_episode_ids = {ep.id for ep in retained_episodes}
        valid_episode_ids.add(saved_episode.id)
        orphaned_segments_cleaned = await storage.cleanup_orphaned_podcast_segments(valid_episode_ids)

        next_rotation = await advance_voice_rotation(storage, greeting_used=greeting_text)
        next_voice = peek_next_voice(next_rotation)

        # STAGE 4: Persist durable WorkflowRun audit receipt.
        run = WorkflowRun(
            id=run_id,
            workflow="podcast_producer",
            status="succeeded",
            started_at=started_at,
            completed_at=utc_now_iso(),
            revisions=outcome.evaluation.revisions,
            evaluation=outcome.evaluation,
            summary=(
                f"Produced weekly podcast '{saved_episode.title}' hosted by {voice.voice_name} "
                f"({voice.voice_region}, {voice.voice_family}) for {listener_name}: drained "
                f"{len(published_stories)} top story(ies), assembled {saved_episode.audio_size_bytes} bytes "
                f"({saved_episode.duration_seconds}s MP3), next host {next_voice.voice_name}."
            ),
            artifacts_created=1,
            details={
                "episode_id": saved_episode.id,
                "title": saved_episode.title,
                "audio_blob_path": saved_episode.audio_blob_path,
                "audio_url": saved_episode.audio_url,
                "audio_size_bytes": saved_episode.audio_size_bytes,
                "duration_seconds": saved_episode.duration_seconds,
                "listener_name": listener_name,
                "voice_name": voice.voice_name,
                "voice_id": voice.voice_id,
                "voice_region": voice.voice_region,
                "voice_family": voice.voice_family,
                "next_voice_name": next_voice.voice_name,
                "next_voice_region": next_voice.voice_region,
                "stories_drained": len(published_stories),
                "stock_remaining": len(current_stock.entries),
                "stock_drained_total": current_stock.drained_total,
                "pruned_episode_ids": pruned_ids,
                "orphaned_segments_cleaned": orphaned_segments_cleaned,
                "input_path": input_path,
                "draft_path": outcome.draft_path,
                "eval_path": outcome.eval_path,
                "trace": outcome.trace,
                "eval_trends": eval_trend_result,
            },
        )
        await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
        return run
    finally:
        if lease_acquired:
            await storage.release_workflow_lease("podcast_producer", run_id, now=now)
        if owns_llm:
            await llm_client.close()
        if owns_decision:
            await decision.close()
        if owns_tts:
            await tts.close()
