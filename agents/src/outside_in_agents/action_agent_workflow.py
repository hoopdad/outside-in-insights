"""Persona Action Agent workflow (`ActionAgent -> EvalAgent`, STRICTLY OFFLINE).

Converts verified external intelligence (`ResearchArticle` briefs and weekly
`PodcastEpisode.trends_to_watch` segments) into role-specific next steps and real
downloadable offline artifacts (`.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`,
SharePoint `.html`) for the 3 fixed Crestline Specialty Insurance personas.

Bounded Autonomy guarantees:
- Strictly offline by construction: zero `web_search`, HTTP, or crawler imports.
- Single-flight lease (`leases/action_agent.json`) with clean skip + heartbeat.
- Balanced round-robin selection across personas (default `max_items = 1` per tick),
  short-circuiting with ZERO LLM or Decision-1.1 calls when idle.
- Two-stage quality gate up to `max_eval_attempts` (default 4 cycles):
  1. Deterministic pre-eval validator (`action_validator.py`)
  2. `Microsoft-Decision-1.1` `EvalAgent`
- Real offline artifact materialization (`action_artifacts.py`) with automatic
  companion `.pptx`/`.docx` attachment onto `.eml` drafts from the same review.
- Exponential retry backoff (`action_retry_backoff_minutes * 2^(attempt-1)`) and
  3-strike quarantine emitting `UserNotification(kind="action_review_quarantined")`.
- Eval-trend self-adaptation recording into `eval_trends/action_agent.json`.
"""

from __future__ import annotations

import re
import uuid
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from agent_framework import Workflow, WorkflowBuilder

from outside_in_agents.action_agent import (
    ACTION_AGENT_INSTRUCTIONS,
    ActionAgent,
    compute_open_calendar_slots,
)
from outside_in_agents.eval import (
    DEFAULT_MAX_ATTEMPTS,
    EvalAgent,
    EvalOutcomeRef,
    PreEvalValidator,
    WorkflowStart,
)
from outside_in_agents.helpers.action_artifacts import (
    GeneratedArtifact,
    materialize_action_artifact,
)
from outside_in_agents.helpers.action_validator import build_action_pre_eval_validator
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.eval_trends import record_eval_run_and_check_trends
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.models import (
    ActionItem,
    ActionReviewRecord,
    ActionSourceType,
    ArtifactRef,
    EvaluationResult,
    EvidenceSummaryRef,
    PersonaProfile,
    PodcastEpisode,
    ResearchArticle,
    UserNotification,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.helpers.observability import set_span_attributes, start_workflow_span
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.storage_tools import build_action_agent_storage_tools
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient

EVAL_INSTRUCTIONS = (
    "Evaluate the strictly offline Persona Action Agent draft stored on disk. Verify that: "
    "(1) structural format is valid: boolean `relevant` is set; if `relevant` is false, a specific "
    "`no_action_rationale` (>= 15 characters) is provided and `actions` is empty; if `relevant` is true, "
    "`actions` contains 1 to 3 concrete, non-redundant action items with valid `action_type` "
    "(`pitch_deck`, `proposal_doc`, `calendar_invite`, `email_draft`, `teams_message`, or "
    "`sharepoint_brief`), complete structured `payload`, clear `title`, and clear `rationale`; "
    "(2) role relevance and goal alignment are genuine: every action directly serves the persona's "
    "mandate, priorities, and Crestline Specialty Insurance products/policies, connects naturally to "
    "real workspace threads, contacts, channels, SharePoint libraries, or open calendar slots, and "
    "advances the owner's industry focus and stated goals (or legitimately declines with "
    "`relevant=false` when no action is warranted); "
    "(3) all user-facing prose is written naturally in the owner's configured language; and "
    "(4) instruction compliance is strict: `used_internet` is false, ZERO meta-demo words "
    "(`hypothetical`, `simulated`, `fictional`, `pretend`, `demo placeholder`, `fake company`) appear "
    "in any title or payload, every action cites valid `evidence_ids` from the source, every action is "
    "framed as a prepared draft awaiting the user's approval (human-in-control), and every active "
    "`action_agent` Storage addendum is obeyed."
)

_VALID_SOURCE_TYPES: frozenset[str] = frozenset({"article", "weekly_trend"})
_SAFE_TAG_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_MATERIALIZATION_ORDER: dict[str, int] = {
    "pitch_deck": 0,
    "proposal_doc": 1,
    "sharepoint_brief": 2,
    "calendar_invite": 3,
    "teams_message": 4,
    "email_draft": 5,
}
_COMPANION_DOC_TYPES: frozenset[str] = frozenset({"pitch_deck", "proposal_doc"})


@dataclass(slots=True)
class _CandidateSource:
    source_type: ActionSourceType
    source_id: str
    title: str
    published_at: str
    importance_score: float
    novelty_score: int
    breadth_score: int
    is_top_story: bool
    evidence_refs: list[EvidenceSummaryRef]
    article: ResearchArticle | None = None
    episode: PodcastEpisode | None = None


@dataclass(slots=True)
class _WorkUnit:
    persona: PersonaProfile
    source: _CandidateSource
    existing_review: ActionReviewRecord | None


def _as_utc(value: datetime | str | None) -> datetime:
    if value is None:
        return datetime.min.replace(tzinfo=UTC)
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)
    raw = str(value).strip()
    if not raw:
        return datetime.min.replace(tzinfo=UTC)
    normalized = f"{raw[:-1]}+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_tag(value: str, fallback: str = "item") -> str:
    cleaned = _SAFE_TAG_RE.sub("-", (value or "").strip()).strip("-")
    return cleaned[:48] if cleaned else fallback


def _extract_domain(url: str, fallback: str = "verified-source") -> str:
    host = (urlsplit((url or "").strip()).hostname or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host or fallback


def _resolve_article_evidence_refs(article: ResearchArticle) -> list[EvidenceSummaryRef]:
    """Return article evidence refs, synthesizing deterministic fallback refs for legacy articles."""
    if article.evidence_refs:
        return list(article.evidence_refs)

    synthesized: list[EvidenceSummaryRef] = []
    if article.source_urls:
        for idx, sref in enumerate(article.source_urls, start=1):
            claim = (sref.excerpt or "").strip() or article.two_sentences.strip() or article.title
            quote = (sref.excerpt or "").strip() or (sref.title or article.title)
            synthesized.append(
                EvidenceSummaryRef(
                    id=f"ev-src-{idx}",
                    claim=claim,
                    quote=quote,
                    url=sref.url,
                    title=sref.title or article.title,
                    domain=_extract_domain(sref.url, fallback=sref.site_name or "verified-source"),
                    reported_published_at=sref.published_at or article.published_at or "unknown",
                    facet=article.topics[0] if article.topics else "",
                )
            )
        return synthesized

    # Ultimate fallback for minimal legacy articles with neither evidence_refs nor source_urls.
    return [
        EvidenceSummaryRef(
            id="ev-src-1",
            claim=article.two_sentences.strip() or article.title,
            quote=article.two_sentences.strip() or article.title,
            url="",
            title=article.title,
            domain="verified-brief",
            reported_published_at=article.published_at or "unknown",
            facet=article.topics[0] if article.topics else "",
        )
    ]


async def _resolve_weekly_trend_evidence_refs(
    storage: StorageRepository,
    episode: PodcastEpisode,
) -> list[EvidenceSummaryRef]:
    """Return verified evidence refs for a podcast episode's `trends_to_watch` segment."""
    trends = episode.trends_to_watch
    if trends is None:
        return []
    if trends.evidence_refs:
        return list(trends.evidence_refs)

    claim_eids: list[str] = []
    for claim in trends.claims:
        for eid in claim.evidence_ids:
            cleaned = str(eid or "").strip()
            if cleaned and cleaned not in claim_eids:
                claim_eids.append(cleaned)

    if claim_eids:
        records = await storage.get_evidence_by_ids(claim_eids)
        resolved = [
            EvidenceSummaryRef(
                id=rec.id,
                claim=rec.claim,
                quote=rec.quote,
                quote_source_label=rec.quote_source_label,
                url=rec.url,
                title=rec.title,
                domain=rec.domain,
                reported_published_at=rec.reported_published_at,
                facet=rec.facet,
            )
            for eid in claim_eids
            if (rec := records.get(eid)) is not None
        ]
        if resolved:
            return resolved

    synthesized: list[EvidenceSummaryRef] = []
    for idx, claim in enumerate(trends.claims, start=1):
        eid = claim.evidence_ids[0] if claim.evidence_ids else f"ev-trend-{idx}"
        synthesized.append(
            EvidenceSummaryRef(
                id=eid,
                claim=claim.sentence,
                quote=claim.sentence,
                url="",
                title=f"{episode.title} — {trends.title or 'Trends to Watch'}",
                domain="weekly-podcast-trends",
                reported_published_at=episode.published_at or "unknown",
                facet="weekly_trend",
            )
        )
    if synthesized:
        return synthesized

    return [
        EvidenceSummaryRef(
            id="ev-trend-1",
            claim=(trends.spoken_script or episode.summary or episode.title).strip()[:400],
            quote=(trends.spoken_script or episode.title).strip()[:400],
            url="",
            title=f"{episode.title} — {trends.title or 'Trends to Watch'}",
            domain="weekly-podcast-trends",
            reported_published_at=episode.published_at or "unknown",
            facet="weekly_trend",
        )
    ]


def _is_article_eligible(
    article: ResearchArticle,
    settings: Settings,
    *,
    force: bool,
) -> bool:
    if force:
        return True
    return bool(
        article.is_top_story_of_day
        or article.importance_score >= settings.action_min_importance_score
        or article.novelty_score >= settings.action_min_novelty_score
        or article.breadth_of_impact_score >= settings.action_min_breadth_score
    )


def _has_trends_segment(episode: PodcastEpisode) -> bool:
    trends = episode.trends_to_watch
    if trends is None:
        return False
    return bool((trends.spoken_script or "").strip() or trends.claims)


def _build_source_context_dict(source: _CandidateSource) -> dict[str, Any]:
    if source.source_type == "article" and source.article is not None:
        art = source.article
        return {
            "source_type": "article",
            "source_id": art.id,
            "title": art.title,
            "published_at": art.published_at,
            "importance_score": art.importance_score,
            "novelty_score": art.novelty_score,
            "breadth_of_impact_score": art.breadth_of_impact_score,
            "is_top_story_of_day": art.is_top_story_of_day,
            "topics": list(art.topics),
            "two_sentences": art.two_sentences,
            "two_paragraphs": art.two_paragraphs,
            "two_pages": art.two_pages[:6000],
            "url": art.source_urls[0].url if art.source_urls else "",
        }

    ep = source.episode
    assert ep is not None and ep.trends_to_watch is not None
    trends = ep.trends_to_watch
    return {
        "source_type": "weekly_trend",
        "source_id": ep.id,
        "title": source.title,
        "published_at": ep.published_at,
        "week_label": ep.week_label,
        "importance_score": source.importance_score,
        "novelty_score": source.novelty_score,
        "breadth_of_impact_score": source.breadth_score,
        "trends_title": trends.title or "Trends to Watch",
        "spoken_script": trends.spoken_script,
        "claims": [c.model_dump(mode="json") for c in trends.claims],
        "stories_summary": [
            {"article_id": st.article_id, "title": st.title, "topics": list(st.topics)} for st in ep.stories
        ],
        "url": "",
    }


def _select_work_units(
    *,
    target_personas: list[PersonaProfile],
    candidate_sources: list[_CandidateSource],
    reviews_by_tuple: dict[tuple[str, str, str], ActionReviewRecord],
    current_dt: datetime,
    force: bool,
    explicit_source_id: str | None,
    effective_max: int,
) -> tuple[list[_WorkUnit], int, int]:
    """Select up to `effective_max` work units with round-robin fairness across personas."""
    completed_counts: dict[str, int] = {p.id: 0 for p in target_personas}
    for review in reviews_by_tuple.values():
        if review.persona_id in completed_counts and review.status in {"completed", "no_action_needed"}:
            completed_counts[review.persona_id] += 1

    # Balance all personas by placing those with fewer completed reviews first (stable tie-break).
    ordered_personas = [
        persona
        for _idx, persona in sorted(
            enumerate(target_personas),
            key=lambda pair: (completed_counts.get(pair[1].id, 0), pair[0]),
        )
    ]

    quarantined_skipped = 0
    backoff_skipped = 0
    per_persona_queues: list[list[_WorkUnit]] = []

    for persona in ordered_personas:
        queue: list[_WorkUnit] = []
        for source in candidate_sources:
            existing = reviews_by_tuple.get((persona.id, source.source_type, source.source_id))
            if existing is None:
                queue.append(_WorkUnit(persona=persona, source=source, existing_review=None))
                continue

            if existing.status in {"completed", "no_action_needed"}:
                if force and explicit_source_id:
                    queue.append(_WorkUnit(persona=persona, source=source, existing_review=existing))
                continue

            if existing.status == "quarantined":
                if force:
                    queue.append(_WorkUnit(persona=persona, source=source, existing_review=existing))
                else:
                    quarantined_skipped += 1
                continue

            # status == "failed"
            retry_after = existing.next_retry_after
            if not force and retry_after is not None and _as_utc(retry_after) > current_dt:
                backoff_skipped += 1
                continue
            queue.append(_WorkUnit(persona=persona, source=source, existing_review=existing))

        per_persona_queues.append(queue)

    selected: list[_WorkUnit] = []
    if any(per_persona_queues):
        cursor = 0
        while len(selected) < effective_max:
            added_in_round = False
            for queue in per_persona_queues:
                if cursor < len(queue):
                    selected.append(queue[cursor])
                    added_in_round = True
                    if len(selected) >= effective_max:
                        break
            if not added_in_round:
                break
            cursor += 1

    # Forced fallback: when force=True and every eligible pair is already reviewed, re-review the
    # highest-importance eligible source(s) for the target persona(s) cleanly.
    if not selected and force and candidate_sources:
        for source in candidate_sources:
            for persona in ordered_personas:
                existing = reviews_by_tuple.get((persona.id, source.source_type, source.source_id))
                selected.append(_WorkUnit(persona=persona, source=source, existing_review=existing))
                if len(selected) >= effective_max:
                    break
            if len(selected) >= effective_max:
                break

    return selected, quarantined_skipped, backoff_skipped


def build_action_agent_workflow(
    *,
    llm: FoundryLLMClient,
    decision_client: SystemOneDecisionClient,
    storage: StorageRepository,
    settings: Settings,
    max_attempts: int | None = None,
    pre_eval_validator: PreEvalValidator | None = None,
) -> tuple[Workflow, ActionAgent, EvalAgent]:
    """Build the offline MAF graph: `ActionAgent -> EvalAgent` with conditional retry <= 4 cycles."""
    limit = max_attempts if max_attempts is not None else settings.max_eval_attempts
    storage_tools = build_action_agent_storage_tools(storage)
    agent = ActionAgent(llm=llm, storage_tools=storage_tools)
    evaluator = EvalAgent(
        eval_instructions=EVAL_INSTRUCTIONS,
        decision_client=decision_client,
        storage=storage,
        max_attempts=limit,
        executor_id="action_agent_eval",
        pre_eval_validator=pre_eval_validator,
    )
    workflow = (
        WorkflowBuilder(
            start_executor=agent,
            max_iterations=max(limit, DEFAULT_MAX_ATTEMPTS) * 4,
            name="action_agent_workflow",
            description=(
                "Strictly offline Persona Action Agent gated by deterministic pre-eval validation "
                "and Microsoft Decision 1.1."
            ),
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


async def _record_review_failure(
    *,
    storage: StorageRepository,
    settings: Settings,
    unit: _WorkUnit,
    critique: str,
    evaluation: EvaluationResult | None,
    current_dt: datetime,
) -> tuple[ActionReviewRecord, str | None]:
    """Record exponential backoff or 3-strike quarantine + `action_review_quarantined` notification."""
    existing = unit.existing_review
    review_id = existing.id if existing is not None else f"rev-{unit.persona.id[:4]}-{uuid.uuid4().hex[:10]}"
    created_at = existing.created_at if existing is not None else utc_now_iso()
    attempts = (existing.attempt_count if existing is not None else 0) + 1
    trimmed_critique = (critique or "").strip()[:500] or (
        "Failed deterministic validation or Decision-1.1 evaluation after maximum attempts."
    )

    if attempts >= settings.action_max_review_failures:
        quarantine_reason = f"Failed evaluation {attempts} times: {trimmed_critique}"
        review = ActionReviewRecord(
            id=review_id,
            persona_id=unit.persona.id,
            source_type=unit.source.source_type,
            source_id=unit.source.source_id,
            source_title=unit.source.title,
            status="quarantined",
            no_action_rationale="",
            action_ids=list(existing.action_ids) if existing is not None else [],
            attempt_count=attempts,
            last_error=trimmed_critique,
            next_retry_after=None,
            quarantined_at=current_dt,
            quarantine_reason=quarantine_reason,
            evaluation=evaluation,
            created_at=created_at,
            updated_at=utc_now_iso(),
        )
        await storage.save_action_review(review)

        notification = UserNotification(
            id=f"notif-action-quarantine-{uuid.uuid4().hex[:10]}",
            kind="action_review_quarantined",
            severity="action_required",
            agent_name="action_agent",
            title=f"Quarantined action review for {unit.persona.name} after {attempts} failed runs",
            message=(
                f"Action Agent quarantined review of '{unit.source.title}' for {unit.persona.name} "
                f"({unit.persona.role_title}) after {attempts} consecutive failures so it does not "
                f"block the queue. Reason: {quarantine_reason}"
            ),
            action_review_id=review.id,
            details={
                "review_id": review.id,
                "persona_id": unit.persona.id,
                "persona_name": unit.persona.name,
                "source_type": unit.source.source_type,
                "source_id": unit.source.source_id,
                "source_title": unit.source.title,
                "attempts": attempts,
                "reason": quarantine_reason,
                "quarantine_reason": quarantine_reason,
            },
            created_at=current_dt,
        )
        await storage.save_notification(
            notification,
            max_retained=settings.max_notifications_retained,
        )
        return review, notification.id

    backoff_minutes = settings.action_retry_backoff_minutes * (2 ** (attempts - 1))
    retry_after = current_dt + timedelta(minutes=backoff_minutes)
    review = ActionReviewRecord(
        id=review_id,
        persona_id=unit.persona.id,
        source_type=unit.source.source_type,
        source_id=unit.source.source_id,
        source_title=unit.source.title,
        status="failed",
        no_action_rationale="",
        action_ids=list(existing.action_ids) if existing is not None else [],
        attempt_count=attempts,
        last_error=trimmed_critique,
        next_retry_after=retry_after,
        quarantined_at=None,
        quarantine_reason=None,
        evaluation=evaluation,
        created_at=created_at,
        updated_at=utc_now_iso(),
    )
    await storage.save_action_review(review)
    return review, None


async def run_action_agent(
    settings: Settings,
    storage: StorageRepository,
    *,
    persona_id: str | None = None,
    source_type: str | None = None,
    source_id: str | None = None,
    force: bool = False,
    max_items: int | None = None,
    llm: FoundryLLMClient | None = None,
    decision_client: SystemOneDecisionClient | None = None,
) -> WorkflowRun:
    """Review eligible ResearchArticles and Weekly Trends offline and generate persona artifacts."""
    started_at = utc_now_iso()
    run_id = f"run-action-{uuid.uuid4().hex[:10]}"
    current_dt = datetime.now(UTC)

    cleaned_source_type: ActionSourceType | None = None
    if source_type is not None and source_type.strip():
        st = source_type.strip()
        if st not in _VALID_SOURCE_TYPES:
            raise ValueError(
                f"Invalid source_type {source_type!r}; expected one of {sorted(_VALID_SOURCE_TYPES)}"
            )
        cleaned_source_type = st  # type: ignore[assignment]

    cleaned_source_id = source_id.strip() if isinstance(source_id, str) and source_id.strip() else None

    if max_items is not None:
        if isinstance(max_items, bool) or int(max_items) < 1:
            raise ValueError(f"max_items must be an integer >= 1 (got {max_items!r}).")
        effective_max = int(max_items)
    else:
        effective_max = 1

    # Validate persona filter upfront before acquiring the lease so invalid inputs fail fast.
    all_personas = await storage.list_personas()
    cleaned_persona_id = persona_id.strip() if isinstance(persona_id, str) and persona_id.strip() else None
    if cleaned_persona_id is None or cleaned_persona_id.lower() == "all":
        target_personas = list(all_personas)
    else:
        matched_personas = [p for p in all_personas if p.id == cleaned_persona_id]
        if not matched_personas:
            raise ValueError(
                f"Unknown persona_id {persona_id!r}; expected one of {[p.id for p in all_personas]}"
            )
        target_personas = matched_personas

    owns_llm = llm is None
    owns_decision = decision_client is None
    llm_client: FoundryLLMClient | None = llm
    decision: SystemOneDecisionClient | None = decision_client
    lease_acquired = False
    span_stack = ExitStack()
    span_exc: tuple[Any, Any, Any] = (None, None, None)

    try:
        # STAGE 0: Single-flight workflow lease prevents overlapping scheduled/manual ticks.
        lease_acquired = await storage.acquire_workflow_lease(
            "action_agent",
            run_id,
            settings.workflow_lease_ttl_seconds,
            now=current_dt,
        )
        if not lease_acquired:
            run = WorkflowRun(
                id=run_id,
                workflow="action_agent",
                status="succeeded",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary="Skipped: active action_agent lease held by another run",
                artifacts_created=0,
                details={
                    "skipped": True,
                    "reason": "lease_held",
                    "idle": True,
                    "offline_only": True,
                },
            )
            await storage.save_workflow_heartbeat(run)
            return run

        # STAGE 1: Gather eligible published ResearchArticles and PodcastEpisode Trends to Watch.
        candidate_sources: list[_CandidateSource] = []

        if cleaned_source_type in (None, "article"):
            articles = await storage.list_articles()
            for article in articles:
                if cleaned_source_id is not None and article.id != cleaned_source_id:
                    continue
                if not _is_article_eligible(article, settings, force=force):
                    continue
                candidate_sources.append(
                    _CandidateSource(
                        source_type="article",
                        source_id=article.id,
                        title=article.title,
                        published_at=article.published_at,
                        importance_score=float(article.importance_score),
                        novelty_score=int(article.novelty_score),
                        breadth_score=int(article.breadth_of_impact_score),
                        is_top_story=bool(article.is_top_story_of_day),
                        evidence_refs=_resolve_article_evidence_refs(article),
                        article=article,
                    )
                )

        if cleaned_source_type in (None, "weekly_trend"):
            episodes = await storage.list_podcast_episodes()
            for episode in episodes:
                if cleaned_source_id is not None and episode.id != cleaned_source_id:
                    continue
                if not _has_trends_segment(episode):
                    continue
                trends = episode.trends_to_watch
                assert trends is not None
                story_scores = [float(st.importance_score) for st in episode.stories if st.importance_score]
                trend_importance = max(story_scores) if story_scores else 80.0
                trend_ev_refs = await _resolve_weekly_trend_evidence_refs(storage, episode)
                candidate_sources.append(
                    _CandidateSource(
                        source_type="weekly_trend",
                        source_id=episode.id,
                        title=f"{episode.title} — {trends.title or 'Trends to Watch'}",
                        published_at=episode.published_at,
                        importance_score=trend_importance,
                        novelty_score=80,
                        breadth_score=80,
                        is_top_story=False,
                        evidence_refs=trend_ev_refs,
                        episode=episode,
                    )
                )

        candidate_sources.sort(
            key=lambda s: (
                1 if s.is_top_story else 0,
                s.importance_score,
                _as_utc(s.published_at),
                s.source_id,
            ),
            reverse=True,
        )

        # STAGE 2: Filter against existing ActionReviewRecords with round-robin persona fairness.
        existing_reviews = await storage.list_action_reviews(limit=10000)
        reviews_by_tuple: dict[tuple[str, str, str], ActionReviewRecord] = {}
        for rev in existing_reviews:
            key = (rev.persona_id, rev.source_type, rev.source_id)
            if key not in reviews_by_tuple:
                reviews_by_tuple[key] = rev

        selected_units, quarantined_skipped, backoff_skipped = _select_work_units(
            target_personas=target_personas,
            candidate_sources=candidate_sources,
            reviews_by_tuple=reviews_by_tuple,
            current_dt=current_dt,
            force=force,
            explicit_source_id=cleaned_source_id,
            effective_max=effective_max,
        )

        # Clean idle exit BEFORE constructing or invoking Foundry LLM / Decision 1.1.
        if not selected_units:
            run = WorkflowRun(
                id=run_id,
                workflow="action_agent",
                status="succeeded",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary="No eligible unreviewed articles or weekly trends for persona action review (idle).",
                artifacts_created=0,
                details={
                    "idle": True,
                    "nothing_to_do": True,
                    "reviews_processed": 0,
                    "actions_created": 0,
                    "action_ids": [],
                    "review_ids": [],
                    "quarantined_skipped": quarantined_skipped,
                    "backoff_skipped": backoff_skipped,
                    "offline_only": True,
                },
            )
            await storage.save_workflow_heartbeat(run)
            return run

        # STAGE 3: Initialize clients & OpenTelemetry workflow span for active work units.
        if llm_client is None:
            llm_client = FoundryLLMClient(settings)
        if decision is None:
            decision = SystemOneDecisionClient(settings)

        workflow_span = span_stack.enter_context(
            start_workflow_span(
                "action_agent",
                **{
                    "outside_in.run_id": run_id,
                    "outside_in.work_units": len(selected_units),
                    "outside_in.persona_filter": cleaned_persona_id or "all",
                    "outside_in.force": force,
                },
            )
        )

        goals = await storage.get_goals()
        active_addendums = [r for r in await storage.get_addendums("action_agent") if r.active]

        created_actions: list[ActionItem] = []
        saved_reviews: list[ActionReviewRecord] = []
        review_summaries: list[dict[str, Any]] = []
        quarantined_review_ids: list[str] = []
        deferred_review_ids: list[str] = []
        quarantine_notification_ids: list[str] = []
        combined_trace: list[dict[str, Any]] = []
        all_evaluations: list[EvaluationResult] = []
        total_revisions = 0
        last_evaluation: EvaluationResult | None = None
        any_failed = False

        for unit in selected_units:
            persona = unit.persona
            source = unit.source
            workspace = await storage.get_persona_workspace(persona.id)
            recent_actions = await storage.list_action_items(persona_id=persona.id, limit=15)
            open_calendar_slots = compute_open_calendar_slots(
                workspace,
                reference_now=current_dt,
                business_days=5,
                slot_minutes=60,
                max_slots=12,
            )

            source_dict = _build_source_context_dict(source)
            evidence_refs_dicts = [ref.model_dump(mode="json") for ref in source.evidence_refs]
            valid_evidence_ids = {ref.id for ref in source.evidence_refs}
            evidence_by_id = {ref.id: ref for ref in source.evidence_refs}

            input_path = await storage.write_artifact(
                f"contexts/action_agent/{run_id}/{persona.id}-{_safe_tag(source.source_id)}.json",
                {
                    "run_id": run_id,
                    "reference_now_utc": _format_utc(current_dt),
                    "persona": persona.model_dump(mode="json"),
                    "workspace": workspace.model_dump(mode="json"),
                    "open_calendar_slots": open_calendar_slots,
                    "source": source_dict,
                    "evidence_refs": evidence_refs_dicts,
                    "valid_evidence_ids": sorted(valid_evidence_ids),
                    "goals": goals.model_dump(mode="json"),
                    "addendums": [r.model_dump(mode="json") for r in active_addendums],
                    "recent_actions": [
                        {
                            "id": a.id,
                            "source_type": a.source_type,
                            "source_id": a.source_id,
                            "source_title": a.source_title,
                            "action_type": a.action_type,
                            "title": a.title,
                            "status": a.status,
                            "created_at": a.created_at,
                        }
                        for a in recent_actions
                    ],
                },
            )

            pre_eval_validator = build_action_pre_eval_validator(
                valid_evidence_ids=valid_evidence_ids,
                workspace=workspace,
                reference_now=current_dt,
            )
            workflow, _agent, eval_agent = build_action_agent_workflow(
                llm=llm_client,
                decision_client=decision,
                storage=storage,
                settings=settings,
                pre_eval_validator=pre_eval_validator,
            )

            try:
                run_result = await workflow.run(
                    WorkflowStart(
                        run_id=run_id,
                        workflow_name="action_agent",
                        input_path=input_path,
                    )
                )
                outputs = run_result.get_outputs()
                if not outputs or not isinstance(outputs[-1], EvalOutcomeRef):
                    raise RuntimeError(
                        "Action Agent MAF workflow terminated without yielding an EvalOutcomeRef."
                    )
                outcome = outputs[-1]
            except Exception as exc:  # noqa: BLE001 — record backoff/quarantine cleanly
                any_failed = True
                failed_review, notif_id = await _record_review_failure(
                    storage=storage,
                    settings=settings,
                    unit=unit,
                    critique=f"Execution error: {exc}",
                    evaluation=None,
                    current_dt=current_dt,
                )
                saved_reviews.append(failed_review)
                if failed_review.status == "quarantined":
                    quarantined_review_ids.append(failed_review.id)
                    if notif_id:
                        quarantine_notification_ids.append(notif_id)
                else:
                    deferred_review_ids.append(failed_review.id)
                review_summaries.append(
                    {
                        "review_id": failed_review.id,
                        "persona_id": persona.id,
                        "source_type": source.source_type,
                        "source_id": source.source_id,
                        "status": failed_review.status,
                        "action_ids": [],
                        "passed": False,
                        "error": str(exc)[:500],
                    }
                )
                continue

            unit_evaluations = eval_agent.evaluations or outcome.evaluations or [outcome.evaluation]
            all_evaluations.extend(unit_evaluations)
            total_revisions += outcome.evaluation.revisions
            last_evaluation = outcome.evaluation
            for entry in outcome.trace:
                combined_trace.append(
                    {
                        "persona_id": persona.id,
                        "source_type": source.source_type,
                        "source_id": source.source_id,
                        **entry,
                    }
                )

            if not outcome.passed:
                any_failed = True
                critique = (outcome.critique or outcome.evaluation.revision_feedback or "").strip()
                failed_review, notif_id = await _record_review_failure(
                    storage=storage,
                    settings=settings,
                    unit=unit,
                    critique=critique,
                    evaluation=outcome.evaluation,
                    current_dt=current_dt,
                )
                saved_reviews.append(failed_review)
                if failed_review.status == "quarantined":
                    quarantined_review_ids.append(failed_review.id)
                    if notif_id:
                        quarantine_notification_ids.append(notif_id)
                else:
                    deferred_review_ids.append(failed_review.id)
                review_summaries.append(
                    {
                        "review_id": failed_review.id,
                        "persona_id": persona.id,
                        "source_type": source.source_type,
                        "source_id": source.source_id,
                        "status": failed_review.status,
                        "action_ids": [],
                        "revisions": outcome.evaluation.revisions,
                        "draft_path": outcome.draft_path,
                        "eval_path": outcome.eval_path,
                        "passed": False,
                        "revision_feedback": outcome.evaluation.revision_feedback,
                    }
                )
                continue

            # STAGE 4: Post-Approval Offline Materialization of Real Binary/Text Artifacts.
            try:
                draft_out: dict[str, Any] = await storage.read_artifact(outcome.draft_path) or {}
                has_relevant = "relevant" in draft_out
                is_relevant = (
                    bool(draft_out.get("relevant"))
                    if has_relevant
                    else not bool(draft_out.get("no_action_needed", False))
                )
                raw_actions = draft_out.get("actions")
                action_dicts = (
                    [a for a in raw_actions if isinstance(a, dict)] if isinstance(raw_actions, list) else []
                )
                no_action_rationale = str(draft_out.get("no_action_rationale") or "").strip()

                review_id = (
                    unit.existing_review.id
                    if unit.existing_review is not None
                    else f"rev-{persona.id[:4]}-{uuid.uuid4().hex[:10]}"
                )
                review_created_at = (
                    unit.existing_review.created_at if unit.existing_review is not None else utc_now_iso()
                )

                if not is_relevant or not action_dicts:
                    no_action_review = ActionReviewRecord(
                        id=review_id,
                        persona_id=persona.id,
                        source_type=source.source_type,
                        source_id=source.source_id,
                        source_title=source.title,
                        status="no_action_needed",
                        no_action_rationale=(
                            no_action_rationale
                            or "Verified source does not require a role-specific action for this persona."
                        ),
                        action_ids=[],
                        attempt_count=0,
                        last_error=None,
                        next_retry_after=None,
                        quarantined_at=None,
                        quarantine_reason=None,
                        evaluation=outcome.evaluation,
                        created_at=review_created_at,
                        updated_at=utc_now_iso(),
                    )
                    await storage.save_action_review(no_action_review)
                    saved_reviews.append(no_action_review)
                    review_summaries.append(
                        {
                            "review_id": no_action_review.id,
                            "persona_id": persona.id,
                            "source_type": source.source_type,
                            "source_id": source.source_id,
                            "status": "no_action_needed",
                            "no_action_rationale": no_action_review.no_action_rationale,
                            "action_ids": [],
                            "revisions": outcome.evaluation.revisions,
                            "draft_path": outcome.draft_path,
                            "eval_path": outcome.eval_path,
                            "passed": True,
                        }
                    )
                    continue

                # Materialize pitch_deck & proposal_doc FIRST so email_draft attaches them automatically.
                ordered_actions = [
                    act
                    for _idx, act in sorted(
                        enumerate(action_dicts),
                        key=lambda pair: (
                            _MATERIALIZATION_ORDER.get(str(pair[1].get("action_type") or "").strip(), 3),
                            pair[0],
                        ),
                    )
                ]

                persona_dict = persona.model_dump(mode="json")
                companion_docs: list[tuple[str, GeneratedArtifact]] = []
                unit_action_ids: list[str] = []

                for raw_act in ordered_actions:
                    action_id = f"act-{uuid.uuid4().hex[:10]}"
                    action_type = str(raw_act.get("action_type") or "").strip()
                    action_title = str(raw_act.get("title") or "").strip()
                    action_rationale = str(raw_act.get("rationale") or "").strip()
                    action_payload = (
                        dict(raw_act["payload"]) if isinstance(raw_act.get("payload"), dict) else {}
                    )
                    ws_ctx_used = [
                        str(entry).strip()
                        for entry in (raw_act.get("workspace_context_used") or [])
                        if str(entry).strip()
                    ]
                    cited_eids = [
                        eid
                        for eid in dict.fromkeys(
                            str(raw_eid).strip() for raw_eid in (raw_act.get("evidence_ids") or [])
                        )
                        if eid in valid_evidence_ids
                    ]
                    cited_refs = [evidence_by_id[eid] for eid in cited_eids]
                    artifact_ev_refs = [
                        ref.model_dump(mode="json") for ref in (cited_refs or source.evidence_refs)
                    ]

                    companions_for_email: list[GeneratedArtifact] | None = None
                    attached_ids: list[str] = []
                    if action_type == "email_draft" and companion_docs:
                        companions_for_email = [art for _aid, art in companion_docs]
                        attached_ids = [aid for aid, _art in companion_docs]

                    generated = materialize_action_artifact(
                        action_type=action_type,
                        title=action_title,
                        payload=action_payload,
                        persona=persona_dict,
                        source=source_dict,
                        evidence_refs=artifact_ev_refs,
                        companion_attachments=companions_for_email,
                    )
                    storage_key = await storage.save_action_artifact_bytes(
                        action_id,
                        generated.filename,
                        generated.data,
                        generated.content_type,
                    )
                    artifact_ref = ArtifactRef(
                        filename=generated.filename,
                        content_type=generated.content_type,
                        size_bytes=generated.size_bytes,
                        storage_key=storage_key,
                        sha256=generated.sha256,
                        download_url=f"/api/actions/{action_id}/artifact",
                        attached_artifact_ids=attached_ids,
                    )

                    if action_type in _COMPANION_DOC_TYPES:
                        companion_docs.append((action_id, generated))

                    now_iso = utc_now_iso()
                    action_item = ActionItem(
                        id=action_id,
                        review_id=review_id,
                        persona_id=persona.id,
                        persona_name=persona.name,
                        persona_role=persona.role_title,
                        source_type=source.source_type,
                        source_id=source.source_id,
                        source_title=source.title,
                        source_published_at=source.published_at,
                        source_importance_score=source.importance_score,
                        source_novelty_score=source.novelty_score,
                        source_breadth_score=source.breadth_score,
                        action_type=action_type,  # type: ignore[arg-type]
                        title=action_title,
                        rationale=action_rationale,
                        workspace_context_used=ws_ctx_used,
                        status="draft_ready",
                        created_at=now_iso,
                        updated_at=now_iso,
                        payload=action_payload,
                        evidence_ids=cited_eids,
                        evidence_refs=cited_refs,
                        artifact=artifact_ref,
                        evaluation=outcome.evaluation,
                    )
                    await storage.save_action_item(
                        action_item,
                        max_retained=settings.max_actions_retained,
                    )
                    created_actions.append(action_item)
                    unit_action_ids.append(action_item.id)

                completed_review = ActionReviewRecord(
                    id=review_id,
                    persona_id=persona.id,
                    source_type=source.source_type,
                    source_id=source.source_id,
                    source_title=source.title,
                    status="completed",
                    no_action_rationale="",
                    action_ids=unit_action_ids,
                    attempt_count=0,
                    last_error=None,
                    next_retry_after=None,
                    quarantined_at=None,
                    quarantine_reason=None,
                    evaluation=outcome.evaluation,
                    created_at=review_created_at,
                    updated_at=utc_now_iso(),
                )
                await storage.save_action_review(completed_review)
                saved_reviews.append(completed_review)
                review_summaries.append(
                    {
                        "review_id": completed_review.id,
                        "persona_id": persona.id,
                        "source_type": source.source_type,
                        "source_id": source.source_id,
                        "status": "completed",
                        "action_ids": unit_action_ids,
                        "revisions": outcome.evaluation.revisions,
                        "draft_path": outcome.draft_path,
                        "eval_path": outcome.eval_path,
                        "passed": True,
                    }
                )
            except Exception as exc:  # noqa: BLE001 — record materialization failure with backoff
                any_failed = True
                failed_review, notif_id = await _record_review_failure(
                    storage=storage,
                    settings=settings,
                    unit=unit,
                    critique=f"Artifact materialization error: {exc}",
                    evaluation=outcome.evaluation,
                    current_dt=current_dt,
                )
                saved_reviews.append(failed_review)
                if failed_review.status == "quarantined":
                    quarantined_review_ids.append(failed_review.id)
                    if notif_id:
                        quarantine_notification_ids.append(notif_id)
                else:
                    deferred_review_ids.append(failed_review.id)
                review_summaries.append(
                    {
                        "review_id": failed_review.id,
                        "persona_id": persona.id,
                        "source_type": source.source_type,
                        "source_id": source.source_id,
                        "status": failed_review.status,
                        "action_ids": [],
                        "passed": False,
                        "error": str(exc)[:500],
                    }
                )

        # STAGE 5: Record evaluation outcome for 11/20 eval-trend self-adaptation.
        eval_trend_result: dict[str, Any] | None = None
        if all_evaluations:
            eval_trend_result = await record_eval_run_and_check_trends(
                storage,
                llm_client,
                settings,
                workflow_name="action_agent",
                agent_name="action_agent",
                run_id=run_id,
                evaluations=all_evaluations,
                base_instructions=ACTION_AGENT_INSTRUCTIONS,
            )

        artifacts_created = len(created_actions)
        no_action_count = sum(1 for r in saved_reviews if r.status == "no_action_needed")
        completed_count = sum(1 for r in saved_reviews if r.status == "completed")
        workflow_status = "succeeded" if not any_failed else "needs_review"

        if not any_failed and artifacts_created > 0:
            summary = (
                f"Completed {completed_count} persona review(s) strictly offline and prepared "
                f"{artifacts_created} draft action artifact(s) awaiting user approval"
                + (f" ({no_action_count} no-action review(s))." if no_action_count else ".")
            )
        elif not any_failed and no_action_count > 0:
            summary = (
                f"Completed {no_action_count} persona review(s) strictly offline; "
                "no action needed for the evaluated source(s)."
            )
        else:
            feedback_note = (
                last_evaluation.revision_feedback if last_evaluation else "Validation/eval failed."
            )
            summary = (
                f"Action Agent review required attention after {total_revisions} revision(s): {feedback_note}"
            )

        run = WorkflowRun(
            id=run_id,
            workflow="action_agent",
            status=workflow_status,
            started_at=started_at,
            completed_at=utc_now_iso(),
            revisions=total_revisions,
            evaluation=last_evaluation,
            summary=summary,
            artifacts_created=artifacts_created,
            details={
                "idle": False,
                "reviews_processed": len(saved_reviews),
                "completed_reviews": completed_count,
                "no_action_reviews": no_action_count,
                "actions_created": artifacts_created,
                "action_ids": [a.id for a in created_actions],
                "review_ids": [r.id for r in saved_reviews],
                "deferred_review_ids": deferred_review_ids,
                "quarantined_review_ids": quarantined_review_ids,
                "quarantine_notification_ids": quarantine_notification_ids,
                "quarantined_skipped": quarantined_skipped,
                "backoff_skipped": backoff_skipped,
                "reviews": review_summaries,
                "eval_trends": eval_trend_result,
                "offline_only": True,
                "trace": combined_trace,
            },
        )
        await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
        await storage.save_workflow_heartbeat(run)
        set_span_attributes(
            workflow_span,
            {
                "outside_in.run_id": run.id,
                "outside_in.status": run.status,
                "outside_in.artifacts_created": run.artifacts_created,
                "outside_in.reviews_processed": len(saved_reviews),
                "outside_in.idle": False,
                "outside_in.revisions": run.revisions,
                "outside_in.eval.passed": (run.evaluation.passed if run.evaluation is not None else None),
            },
        )
        return run
    except BaseException as exc:
        span_exc = (type(exc), exc, exc.__traceback__)
        raise
    finally:
        span_stack.__exit__(*span_exc)
        if lease_acquired:
            await storage.release_workflow_lease("action_agent", run_id, now=datetime.now(UTC))
        if owns_llm and llm_client is not None:
            await llm_client.close()
        if owns_decision and decision is not None:
            await decision.close()
