"""Agent -> Eval trend detection and live instruction refinement loop.

Observes recurring evaluation failures across a sliding window of recent runs
(default: >= 11 out of 20 runs, i.e., > 50%). Each workflow run contributes at
most one vote per feedback theme regardless of how many retry attempts happened
inside that run. When a recurring theme crosses the threshold (outside cooldown),
the reasoning LLM (`gpt-6.2-sol`) synthesizes a concise instruction addendum,
validates it against Owner Goals and conflict/redundancy guardrails, persists it
as a live `AddendumRule(source="eval_trend")`, and emits a durable
`UserNotification(kind="instruction_updated")` with one-click revert provenance.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.feedback_support import validate_proposed_addendum_rule
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.models import (
    AddendumRule,
    AgentEvalTrendSummary,
    EvalRunOutcome,
    EvalTrendState,
    EvalTrendTriggerRecord,
    EvaluationResult,
    GoalConfig,
    UserNotification,
    utc_now_iso,
)
from outside_in_agents.helpers.storage import KNOWN_AGENTS, StorageRepository

logger = logging.getLogger(__name__)

AGENT_DISPLAY_LABELS: dict[str, str] = {
    "news_scout": "News Scout",
    "trusted_site_scout": "Trusted Site Scout",
    "research_author": "Research Author",
    "feedback_provider": "Feedback Provider",
    "podcast_producer": "Podcast Producer",
    "action_agent": "Action Agent",
}


def format_agent_display_label(agent_name: str) -> str:
    """Return a human-friendly display label for a tracked agent."""
    return AGENT_DISPLAY_LABELS.get(agent_name, agent_name.replace("_", " ").title())


EVAL_TREND_REFINER_INSTRUCTIONS = (
    "You are the Eval Trend Instruction Refiner for Outside-in Insights. "
    "Given a recurring evaluation failure theme observed across multiple recent agent runs, "
    "synthesize ONE concise, concrete, actionable instruction addendum (<= 400 characters) that "
    "fixes the root cause without contradicting active addendums or deviating from the owner's core goals. "
    "Respond with ONLY one JSON object containing keys: "
    "`rule_text` (string, <= 400 chars), "
    "`rationale` (string explaining why this prevents the recurring failure), "
    "`user_summary` (1-2 clear sentences notifying the owner what changed and why), and "
    "`replaces_addendum_id` (existing active `eval_trend` addendum ID string to supersede, or null — "
    "NEVER reference an `owner_feedback` rule)."
)

_DECISION_BOILERPLATE_RE = re.compile(
    r"Decision-1\.1\s+selected\s+'[^']+'\s*\([^)]*\)\.?",
    re.IGNORECASE,
)
_RUBRIC_REMINDER_RE = re.compile(r"Rubric reminder:.*$", re.IGNORECASE | re.DOTALL)
_DEFAULT_CHECK_FEEDBACK_RE = re.compile(
    r"\[[a-z0-9_]+\]\s+failed\s+Decision-1\.1\s+check\s*\([^)]*\):\s*"
    r"(?:"
    r"All required fields, sections, and structural constraints in the workflow rubric are satisfied\.|"
    r"The artifact directly addresses or advances the owner's stated goals and industry focus\.|"
    r"All user-facing prose is written naturally in the owner's configured language\.|"
    r"Core workflow rules and all active owner feedback addendums are respected\."
    r")",
    re.IGNORECASE,
)

# Deterministic sub-theme matchers applied to non-boilerplate rationales & critiques.
_SUB_THEME_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "story_transitions",
        re.compile(
            r"\b(?:transitions?|segues?|between\s+stories|story\s+bridge|narrative\s+bridge|flow\s+between)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "source_attribution",
        re.compile(
            r"\b(?:citations?|cite|cited|attributions?|references?|grounded\s+urls?|inline\s+sources?|missing\s+sources?|source\s+links?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "conciseness_or_length",
        re.compile(
            r"\b(?:concise|conciseness|too\s+long|too\s+short|too\s+brief|word\s+count|verbose|wordy|brevity|length|"
            r"(?:sentence|paragraph)\s+(?:count|limit|length)|"
            r"(?:too\s+many|too\s+few|fewer|more|exactly|only|wrong\s+number\s+of|must\s+be|had|exceeded|over|under)\s+"
            r"(?:\d+\s+|two\s+)?(?:sentences?|paragraphs?))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "json_structure",
        re.compile(
            r"\b(?:json|schema|malformed|missing\s+keys?|structured\s+output|"
            r"(?:required|missing|invalid|extra|unexpected|malformed|schema|json)\s+fields?)\b",
            re.IGNORECASE,
        ),
    ),
)

_MAX_CRITIQUES_PER_RUN = 6
_MAX_CRITIQUE_CHARS = 500


def _strip_eval_boilerplate(text: str) -> str:
    """Remove standard Decision-1.1 wrapper text so sub-theme matching inspects real critiques only."""
    if not text:
        return ""
    cleaned = _RUBRIC_REMINDER_RE.sub("", text)
    cleaned = _DEFAULT_CHECK_FEEDBACK_RE.sub("", cleaned)
    cleaned = _DECISION_BOILERPLATE_RE.sub("", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _detect_sub_themes(text: str) -> list[str]:
    """Return deterministic sub-themes detected in cleaned rationale/critique text."""
    if not text:
        return []
    matched: list[str] = []
    for theme_name, pattern in _SUB_THEME_PATTERNS:
        if pattern.search(text):
            matched.append(theme_name)
    return matched


def extract_feedback_themes(
    evaluations: list[EvaluationResult],
) -> tuple[list[str], list[str], list[str]]:
    """Extract deduplicated `(failed_criteria, feedback_themes, critiques)` across one run's attempts.

    Because themes are deduplicated per run, multiple failed retry attempts inside the
    same workflow run contribute only ONE vote per theme in the sliding trend window.
    """
    failed_criteria: list[str] = []
    seen_criteria: set[str] = set()

    feedback_themes: list[str] = []
    seen_themes: set[str] = set()

    critiques: list[str] = []
    seen_critiques: set[str] = set()

    def _add_criterion(name: str) -> None:
        cleaned = name.strip().lower()
        if cleaned and cleaned not in seen_criteria:
            seen_criteria.add(cleaned)
            failed_criteria.append(cleaned)

    def _add_theme(theme: str) -> None:
        cleaned = theme.strip().lower()
        if cleaned and cleaned not in seen_themes:
            seen_themes.add(cleaned)
            feedback_themes.append(cleaned)

    def _add_critique(raw: str) -> None:
        cleaned = re.sub(r"\s+", " ", (raw or "")).strip()[:_MAX_CRITIQUE_CHARS]
        if cleaned and cleaned not in seen_critiques and len(critiques) < _MAX_CRITIQUES_PER_RUN:
            seen_critiques.add(cleaned)
            critiques.append(cleaned)

    for ev in evaluations:
        failed_checks = [(name, check) for name, check in ev.checks.items() if not check.passed]
        if ev.passed and not failed_checks:
            continue

        raw_feedback = (ev.revision_feedback or "").strip()
        cleaned_feedback = _strip_eval_boilerplate(raw_feedback)
        if raw_feedback:
            _add_critique(raw_feedback)

        if failed_checks:
            for check_name, check in failed_checks:
                _add_criterion(check_name)
                raw_rationale = (check.rationale or "").strip()
                cleaned_rationale = _strip_eval_boilerplate(raw_rationale)
                if cleaned_rationale:
                    _add_critique(raw_rationale)

                combined_signal = f"{cleaned_rationale} {cleaned_feedback}".strip()
                sub_themes = _detect_sub_themes(combined_signal)
                if sub_themes:
                    for sub in sub_themes:
                        _add_theme(sub)
                else:
                    _add_theme(check_name)
        else:
            sub_themes = _detect_sub_themes(cleaned_feedback)
            if sub_themes:
                for sub in sub_themes:
                    _add_theme(sub)
            else:
                _add_theme("instruction_compliance")

    return failed_criteria, feedback_themes, critiques


def _build_refinement_prompt(
    *,
    agent_name: str,
    theme: str,
    count: int,
    window_size: int,
    sample_critiques: list[str],
    goals: GoalConfig,
    active_addendums: list[AddendumRule],
    base_instructions: str,
) -> str:
    addendums_block = (
        "\n".join(f"- [{r.id}] ({r.source}) {r.rule_text}" for r in active_addendums if r.active)
        or "- (none)"
    )
    critiques_block = "\n".join(f"- {c}" for c in sample_critiques[:6]) or f"- Recurring '{theme}' failures."
    goals_block = "\n".join(f"- {g}" for g in goals.goals)
    base_excerpt = (base_instructions or "").strip()[:2000] or "(not provided)"
    return (
        f"Target agent: {agent_name}\n"
        f"Recurring evaluation theme: {theme}\n"
        f"Observed frequency: {count} out of the last {window_size} runs\n\n"
        f"Owner focus: {goals.industry_focus} (language: {goals.language})\n"
        f"Owner goals:\n{goals_block}\n\n"
        f"Agent base instructions:\n{base_excerpt}\n\n"
        f"Currently active addendums:\n{addendums_block}\n\n"
        f"Recent evaluation critiques:\n{critiques_block}\n\n"
        "Propose ONE concise, non-redundant live instruction addendum (<= 400 characters) that fixes "
        "this recurring failure while strictly respecting Owner Goals and existing active rules. "
        "`replaces_addendum_id` may ONLY reference a prior `eval_trend` addendum ID "
        "(never an `owner_feedback` rule), or null. "
        "Return ONLY JSON: "
        '{"rule_text": "...", "rationale": "...", "user_summary": "...", "replaces_addendum_id": null}'
    )


async def refine_instructions_from_trend(
    *,
    storage: StorageRepository,
    llm: FoundryLLMClient,
    settings: Settings,
    agent_name: str,
    theme: str,
    count: int,
    window_size: int,
    sample_critiques: list[str],
    goals: GoalConfig,
    active_addendums: list[AddendumRule],
    base_instructions: str = "",
    total_runs_recorded: int | None = None,
) -> dict[str, Any]:
    """Use the reasoning LLM to synthesize, validate, and apply a live instruction refinement."""
    refiner_agent = llm.create_agent(
        name="eval_trend_refiner",
        description="Synthesizes concise live agent instruction addendums from recurring eval trends.",
        instructions=EVAL_TREND_REFINER_INSTRUCTIONS,
    )
    prompt = _build_refinement_prompt(
        agent_name=agent_name,
        theme=theme,
        count=count,
        window_size=window_size,
        sample_critiques=sample_critiques,
        goals=goals,
        active_addendums=active_addendums,
        base_instructions=base_instructions,
    )
    proposal = await llm.run_agent_for_json(refiner_agent, prompt)

    rule_text = str(proposal.get("rule_text") or "").strip()
    rationale = str(proposal.get("rationale") or "").strip()
    user_summary = str(proposal.get("user_summary") or "").strip()
    raw_replace = proposal.get("replaces_addendum_id")
    replace_candidate = (
        str(raw_replace).strip()
        if raw_replace is not None and str(raw_replace).strip().lower() not in {"", "null", "none"}
        else None
    )
    active_trend_ids = {r.id for r in active_addendums if r.active and r.source == "eval_trend"}
    matched_replace_id = replace_candidate if replace_candidate in active_trend_ids else None

    guardrail = validate_proposed_addendum_rule(
        rule_text,
        agent_name=agent_name,
        goals=goals,
        active_addendums=active_addendums,
        max_length=400,
        ignore_addendum_ids={matched_replace_id} if matched_replace_id else None,
    )
    if not guardrail.allowed:
        logger.warning(
            "Rejected eval-trend refinement for agent=%s theme=%s (%s): %s",
            agent_name,
            theme,
            guardrail.status,
            guardrail.error_message,
        )
        return {
            "applied": False,
            "status": guardrail.status,
            "reason": guardrail.error_message,
            "theme": theme,
        }

    if matched_replace_id is not None:
        await storage.retire_addendum_rule(
            agent_name,
            matched_replace_id,
            reason="superseded_by_eval_trend",
        )

    now_dt = datetime.now(UTC)
    trend_id = f"trend-{agent_name[:4]}-{uuid.uuid4().hex[:8]}"
    addendum_id = f"addendum-trend-{agent_name[:3]}-{uuid.uuid4().hex[:8]}"
    final_rule_text = guardrail.normalized_rule_text or rule_text
    final_rationale = (
        rationale
        or f"Synthesized automatically after '{theme}' recurred in {count} of the last {window_size} runs."
    )

    new_rule = AddendumRule(
        id=addendum_id,
        agent=agent_name,
        rule_text=final_rule_text,
        source_feedback_id=trend_id,
        source="eval_trend",
        source_trend_id=trend_id,
        rationale=final_rationale,
        trigger_theme=theme,
        trigger_count=count,
        trigger_window=window_size,
        created_at=utc_now_iso(),
        active=True,
    )
    await storage.append_addendum(
        agent_name,
        new_rule,
        max_active=settings.max_active_addendums_per_agent,
    )

    pretty_agent = format_agent_display_label(agent_name)
    pretty_theme = theme.replace("_", " ")
    notification = UserNotification(
        id=f"notif-{uuid.uuid4().hex[:10]}",
        kind="instruction_updated",
        severity="info",
        agent_name=agent_name,
        title=f"{pretty_agent} instructions refined for '{pretty_theme}'",
        message=user_summary
        or (
            f"Automatically refined {pretty_agent} live instructions after '{pretty_theme}' recurred "
            f"in {count} of the last {window_size} runs: {final_rule_text}"
        ),
        details={
            "theme": theme,
            "count": count,
            "window_size": window_size,
            "rule_text": final_rule_text,
            "rationale": final_rationale,
            "sample_critiques": list(sample_critiques[:5]),
            "replaces_addendum_id": matched_replace_id,
            "source_trend_id": trend_id,
        },
        addendum_id=new_rule.id,
        created_at=now_dt,
    )
    await storage.save_notification(
        notification,
        max_retained=settings.max_notifications_retained,
    )

    def _record_trigger(state: EvalTrendState) -> EvalTrendState:
        runs_seen = total_runs_recorded if total_runs_recorded is not None else state.total_runs_recorded
        updated_triggers = dict(state.triggered_themes)
        updated_triggers[theme] = EvalTrendTriggerRecord(
            theme=theme,
            triggered_at=now_dt,
            runs_seen_at_trigger=runs_seen,
            addendum_id=new_rule.id,
            notification_id=notification.id,
            count=count,
            window_size=window_size,
        )
        return state.model_copy(update={"triggered_themes": updated_triggers})

    await storage.update_eval_trend_state(agent_name, _record_trigger)

    return {
        "applied": True,
        "status": "applied",
        "theme": theme,
        "addendum": new_rule,
        "addendum_id": new_rule.id,
        "notification": notification,
        "notification_id": notification.id,
        "replaced_addendum_id": matched_replace_id,
    }


async def record_eval_run_and_check_trends(
    storage: StorageRepository,
    llm: FoundryLLMClient,
    settings: Settings,
    *,
    workflow_name: str,
    agent_name: str,
    run_id: str,
    evaluations: list[EvaluationResult],
    base_instructions: str = "",
) -> dict[str, Any]:
    """Record one workflow run's evaluation attempts and trigger live refinement on recurring trends.

    Never raises on transient LLM refinement errors so the parent workflow's completed
    artifacts and recorded eval outcome are always preserved.
    """
    if not evaluations:
        return {
            "recorded": False,
            "triggered_themes": [],
            "notifications_created": [],
            "addendums_added": [],
        }

    failed_criteria, feedback_themes, critiques = extract_feedback_themes(evaluations)
    outcome = EvalRunOutcome(
        id=f"eval-outcome-{uuid.uuid4().hex[:10]}",
        run_id=run_id,
        workflow_name=workflow_name,
        agent_name=agent_name,
        created_at=datetime.now(UTC),
        passed=bool(evaluations[-1].passed),
        attempts=len(evaluations),
        failed_criteria=failed_criteria,
        feedback_themes=feedback_themes,
        critiques=critiques,
    )

    window_size = max(1, int(settings.eval_trend_window_size))
    threshold = max(1, int(settings.eval_trend_threshold))
    cooldown_runs = max(0, int(settings.eval_trend_cooldown_runs))
    max_retained = max(50, window_size * 2)

    state = await storage.record_eval_run_outcome(
        agent_name,
        outcome,
        max_retained=max_retained,
    )

    window = state.recent_runs[-window_size:]
    theme_counts: Counter[str] = Counter()
    for run_outcome in window:
        # Enforce 1 vote per run per theme even if persisted outcomes contain duplicates.
        for theme in dict.fromkeys(run_outcome.feedback_themes):
            theme_counts[theme] += 1

    eligible_themes = sorted(
        [(theme, cnt) for theme, cnt in theme_counts.items() if cnt >= threshold],
        key=lambda pair: (-pair[1], pair[0]),
    )

    triggered_themes: list[str] = []
    notifications_created: list[str] = []
    addendums_added: list[str] = []
    rejected_themes: list[dict[str, Any]] = []
    errors: list[str] = []

    if eligible_themes:
        goals = await storage.get_goals()
        for theme, count in eligible_themes:
            prev_trigger = state.triggered_themes.get(theme)
            if prev_trigger is not None:
                runs_since = state.total_runs_recorded - prev_trigger.runs_seen_at_trigger
                if runs_since < cooldown_runs:
                    continue

            sample_critiques: list[str] = []
            seen_sample: set[str] = set()
            for run_outcome in reversed(window):
                if theme in run_outcome.feedback_themes:
                    for critique in run_outcome.critiques:
                        if critique not in seen_sample:
                            seen_sample.add(critique)
                            sample_critiques.append(critique)
                            if len(sample_critiques) >= 6:
                                break
                if len(sample_critiques) >= 6:
                    break

            active_addendums = [r for r in await storage.get_addendums(agent_name) if r.active]
            try:
                result = await refine_instructions_from_trend(
                    storage=storage,
                    llm=llm,
                    settings=settings,
                    agent_name=agent_name,
                    theme=theme,
                    count=count,
                    window_size=window_size,
                    sample_critiques=sample_critiques,
                    goals=goals,
                    active_addendums=active_addendums,
                    base_instructions=base_instructions,
                    total_runs_recorded=state.total_runs_recorded,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Eval trend refinement failed for agent=%s theme=%s; preserving recorded outcome: %s",
                    agent_name,
                    theme,
                    exc,
                )
                errors.append(f"{theme}: {exc}")
                continue

            if result.get("applied"):
                triggered_themes.append(theme)
                if result.get("addendum_id"):
                    addendums_added.append(str(result["addendum_id"]))
                if result.get("notification_id"):
                    notifications_created.append(str(result["notification_id"]))
            else:
                rejected_themes.append(
                    {
                        "theme": theme,
                        "status": result.get("status"),
                        "reason": result.get("reason"),
                    }
                )

    summary: dict[str, Any] = {
        "recorded": True,
        "outcome_id": outcome.id,
        "total_runs_recorded": state.total_runs_recorded,
        "triggered_themes": triggered_themes,
        "notifications_created": notifications_created,
        "addendums_added": addendums_added,
    }
    if rejected_themes:
        summary["rejected_themes"] = rejected_themes
    if errors:
        summary["errors"] = errors
    return summary


async def build_agent_trend_summaries(
    storage: StorageRepository,
    settings: Settings,
) -> list[AgentEvalTrendSummary]:
    """Build read-only evaluation trend summaries across all tracked agents."""
    window_size = max(1, int(settings.eval_trend_window_size))
    threshold = max(1, int(settings.eval_trend_threshold))

    agent_names: list[str] = list(KNOWN_AGENTS)
    for key in await storage.list_artifacts("eval_trends"):
        if key.startswith("eval_trends/") and key.endswith(".json"):
            candidate = key[len("eval_trends/") : -len(".json")]
            if candidate and candidate not in agent_names:
                agent_names.append(candidate)

    summaries: list[AgentEvalTrendSummary] = []
    for agent_name in agent_names:
        state = await storage.get_eval_trend_state(agent_name)
        window = state.recent_runs[-window_size:]
        window_runs = len(window)
        pass_rate = round(sum(1 for r in window if r.passed) / window_runs, 4) if window_runs > 0 else 0.0

        counts: Counter[str] = Counter()
        for run_outcome in window:
            for theme in dict.fromkeys(run_outcome.feedback_themes):
                counts[theme] += 1

        top_themes = [
            {
                "theme": theme,
                "count": cnt,
                "window_size": window_size,
                "threshold": threshold,
                "triggered": theme in state.triggered_themes,
            }
            for theme, cnt in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:5]
        ]

        addendums = await storage.get_addendums(agent_name)
        auto_count = max(
            sum(1 for r in addendums if r.source == "eval_trend"),
            len(state.triggered_themes),
        )

        summaries.append(
            AgentEvalTrendSummary(
                agent_name=agent_name,
                total_runs=state.total_runs_recorded,
                window_size=window_size,
                threshold=threshold,
                window_runs=window_runs,
                pass_rate=pass_rate,
                top_themes=top_themes,
                auto_refinements_count=auto_count,
            )
        )

    return summaries
