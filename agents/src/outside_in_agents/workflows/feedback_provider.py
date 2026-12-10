"""Feedback Provider workflow.

Handles single-turn feedback from Today's News (per article or ad hoc) and
Trusted Sites (per site or ad hoc). Routes feedback to the appropriate agent(s),
audits against active Storage addendums and owner core goals to prevent
redundancy, conflicting rules, and core-goal deviation, runs through the
Microsoft Decision 1.1 Evaluator, persists accepted rules into
`addendums/{agent}.json`, and returns a 1-paragraph outcome assessment.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from outside_in_agents.config import Settings
from outside_in_agents.decision_evaluator import DecisionEvaluator
from outside_in_agents.foundry_llm import FoundryLLMClient
from outside_in_agents.models import (
    AddendumRule,
    FeedbackRecord,
    FeedbackRequest,
    FeedbackStatus,
    GoalConfig,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.storage import StorageRepository
from outside_in_agents.workflows.runner import run_evaluated_workflow

_STOP_WORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "your",
        "their",
        "have",
        "will",
        "about",
        "more",
        "than",
        "also",
        "when",
        "where",
        "please",
        "should",
        "would",
        "could",
        "agents",
        "agent",
        "make",
        "sure",
    }
)

_OFF_GOAL_PATTERNS: tuple[str, ...] = (
    "ignore insurance",
    "forget insurance",
    "stop covering insurance",
    "ignore owner goals",
    "ignore the owner's goals",
    "disregard core goals",
    "switch to celebrity",
    "switch to sports",
    "switch to crypto",
    "celebrity gossip",
    "sports betting",
    "allow ai slop",
    "accept ai slop",
    "include ai-generated spam",
    "allow plagiarized",
    "ignore plagiarism",
    "use the internet in research author",
    "let research author browse the internet",
)

_POSITIVE_DIRECTIVES: tuple[str, ...] = (
    "always",
    "include",
    "quantify",
    "prioritize",
    "favor",
    "require",
    "must",
    "add",
    "focus on",
)
_NEGATIVE_DIRECTIVES: tuple[str, ...] = (
    "never",
    "avoid",
    "exclude",
    "omit",
    "remove",
    "stop",
    "do not",
    "don't",
    "drop",
    "skip",
)


def _norm_tokens(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9]{3,}", text.lower()) if tok not in _STOP_WORDS}


def _route_feedback_targets(feedback: FeedbackRequest) -> list[str]:
    lower = feedback.message.lower()
    routed: list[str] = []

    if feedback.target_type == "article":
        routed.append("research_author")
        if any(k in lower for k in ("crawl", "source site", "freshness", "website", "poll")):
            routed.append("news_scout")
    elif feedback.target_type == "site":
        if any(
            k in lower
            for k in (
                "suggest",
                "discover",
                "slop",
                "plagiar",
                "reputation",
                "vet",
                "candidate",
                "scout",
                "blog",
                "publisher",
            )
        ):
            routed.append("trusted_site_scout")
        if any(
            k in lower for k in ("crawl", "visit", "poll", "frequency", "retry", "timeout", "pause", "news")
        ):
            routed.append("news_scout")
        if not routed:
            routed = ["trusted_site_scout", "news_scout"]
    else:
        if any(
            k in lower
            for k in (
                "tone",
                "article",
                "summary",
                "paragraph",
                "page",
                "author",
                "writing",
                "brief",
                "depth",
                "top story",
                "score",
                "novelty",
                "quantify",
                "combined ratio",
                "financial",
            )
        ):
            routed.append("research_author")
        if any(
            k in lower
            for k in (
                "suggest",
                "candidate",
                "discover",
                "slop",
                "plagiar",
                "new site",
                "publisher",
                "source quality",
                "blog",
                "reputation",
            )
        ):
            routed.append("trusted_site_scout")
        if any(
            k in lower
            for k in ("crawl", "poll", "visit", "scrape", "freshness", "retry", "unreachable", "timeout")
        ):
            routed.append("news_scout")
        if not routed:
            routed = ["research_author"]

    return list(dict.fromkeys(routed))


def _detect_goal_deviation(message: str, goals: GoalConfig) -> str | None:
    lower = message.lower()
    for pat in _OFF_GOAL_PATTERNS:
        if pat in lower:
            return f"Conflicts with core owner goal ({goals.industry_focus}) or non-negotiable quality guardrails ('{pat}')."
    if re.search(r"\b(?:ignore|abandon|drop)\b.{0,30}\b(?:goals?|insurance|quality|language)\b", lower):
        return f"Instructs agents to abandon stated owner goals for {goals.industry_focus}."
    return None


def _detect_redundancy(message: str, existing_rules: list[AddendumRule]) -> AddendumRule | None:
    msg_norm = re.sub(r"\s+", " ", message.strip().lower())
    msg_tokens = _norm_tokens(msg_norm)
    for rule in existing_rules:
        if not rule.active:
            continue
        rule_norm = re.sub(r"\s+", " ", rule.rule_text.strip().lower())
        if msg_norm == rule_norm or (
            len(msg_norm) >= 20 and (msg_norm in rule_norm or rule_norm in msg_norm)
        ):
            return rule
        rule_tokens = _norm_tokens(rule_norm)
        if not msg_tokens or not rule_tokens:
            continue
        overlap = len(msg_tokens & rule_tokens)
        union = len(msg_tokens | rule_tokens)
        containment = overlap / min(len(msg_tokens), len(rule_tokens))
        jaccard = overlap / max(union, 1)
        if jaccard >= 0.55 or containment >= 0.75:
            return rule
    return None


def _polarity(text: str) -> str:
    lower = f" {text.lower()} "
    has_neg = any(f" {kw} " in lower for kw in _NEGATIVE_DIRECTIVES)
    has_pos = any(f" {kw} " in lower for kw in _POSITIVE_DIRECTIVES)
    if has_neg and not has_pos:
        return "negative"
    if has_pos and not has_neg:
        return "positive"
    if has_neg and has_pos:
        # Phrases like "never include" or "do not prioritize" are net negative.
        if any(f" {neg} " in lower for neg in ("never", "do not", "don't", "stop", "avoid", "omit")):
            return "negative"
        return "positive"
    return "neutral"


def _detect_conflict(message: str, existing_rules: list[AddendumRule]) -> AddendumRule | None:
    msg_polarity = _polarity(message)
    if msg_polarity == "neutral":
        return None
    msg_tokens = _norm_tokens(message) - set(_POSITIVE_DIRECTIVES) - set(_NEGATIVE_DIRECTIVES)
    for rule in existing_rules:
        if not rule.active:
            continue
        rule_polarity = _polarity(rule.rule_text)
        if rule_polarity == "neutral" or rule_polarity == msg_polarity:
            continue
        rule_tokens = _norm_tokens(rule.rule_text) - set(_POSITIVE_DIRECTIVES) - set(_NEGATIVE_DIRECTIVES)
        shared_subject = msg_tokens & rule_tokens
        if len(shared_subject) >= 2:
            return rule
    return None


def _normalize_rule_text(feedback: FeedbackRequest) -> str:
    text = re.sub(r"\s+", " ", feedback.message).strip()
    if feedback.target_label and feedback.target_type in {"article", "site"}:
        return f"[Context: {feedback.target_label}] {text}"
    return text


async def run_feedback_provider_workflow(
    settings: Settings,
    storage: StorageRepository,
    feedback: FeedbackRequest,
    *,
    llm: FoundryLLMClient | None = None,
    evaluator: DecisionEvaluator | None = None,
) -> tuple[FeedbackRecord, WorkflowRun]:
    """Process single-turn owner feedback, enforce guardrails, and update agent addendums."""
    started_at = utc_now_iso()
    run_id = f"run-feedback-{uuid.uuid4().hex[:10]}"
    feedback_id = f"fb-{uuid.uuid4().hex[:10]}"

    owns_llm = llm is None
    owns_eval = evaluator is None
    llm_client = llm or FoundryLLMClient(settings)
    eval_client = evaluator or DecisionEvaluator(settings)

    try:
        goals = await storage.get_goals()
        provider_addendums = await storage.get_addendums("feedback_provider")
        all_addendums = await storage.get_all_addendums()

        routed_agents = _route_feedback_targets(feedback)
        target_existing_rules: list[AddendumRule] = []
        for agent in routed_agents:
            target_existing_rules.extend(all_addendums.get(agent, []))

        # Deterministic guardrail audit (also informs real-mode GPT Sol 6.2)
        deviation_reason = _detect_goal_deviation(feedback.message, goals)
        conflict_rule = (
            None if deviation_reason else _detect_conflict(feedback.message, target_existing_rules)
        )
        redundant_rule = (
            None
            if (deviation_reason or conflict_rule)
            else _detect_redundancy(feedback.message, target_existing_rules)
        )

        if deviation_reason:
            base_status: FeedbackStatus = "rejected_goal_deviation"
            base_included = False
            base_error: str | None = deviation_reason
            base_summary: str | None = None
            base_assessment = (
                f"This feedback was not added to agent Storage addendums because it deviates from the owner's core "
                f"{goals.industry_focus} goals and non-negotiable quality guardrails ({deviation_reason}). "
                f"Keeping the core mission and anti-slop/offline safeguards intact prevents silent drift across the "
                f"Research Author, News Scout, and Trusted Source Scout workflows; if you intentionally want to change "
                f"the industry focus or core mandate, update the Owner Goals configuration directly."
            )
        elif conflict_rule is not None:
            base_status = "rejected_conflict"
            base_included = False
            base_error = f"Conflicts with active {conflict_rule.agent} addendum ({conflict_rule.id}): {conflict_rule.rule_text}"
            base_summary = None
            base_assessment = (
                f"This feedback was withheld because it directly contradicts an active instruction already stored for "
                f"{conflict_rule.agent} ('{conflict_rule.rule_text}'). Applying conflicting directives simultaneously "
                f"would create erratic behavior and repeated Decision-1.1 evaluator rejections; retire or update the "
                f"existing addendum first if you want the agents to reverse that preference."
            )
        elif redundant_rule is not None:
            base_status = "rejected_redundant"
            base_included = False
            base_error = f"Already covered by active {redundant_rule.agent} addendum ({redundant_rule.id})."
            base_summary = None
            base_assessment = (
                f"No new Storage addendum was written because your guidance is already captured by an active rule on "
                f"{redundant_rule.agent} ('{redundant_rule.rule_text}'). Deduplicating instructions keeps agent prompts "
                f"concise and focused so future {goals.industry_focus} runs continue honoring this preference without "
                f"diluting other priorities."
            )
        else:
            base_status = "included"
            base_included = True
            base_error = None
            rule_text = _normalize_rule_text(feedback)
            base_summary = rule_text[:220]
            agents_readable = ", ".join(a.replace("_", " ").title() for a in routed_agents)
            base_assessment = (
                f"Your feedback has been accepted and stored as a live addendum for {agents_readable} without conflicting "
                f"with existing rules or core {goals.industry_focus} goals. On subsequent runs, those agents will load "
                f"this instruction directly from Azure Storage and the Decision-1.1 Evaluator will verify compliance "
                f"before publishing new research briefs or site recommendations, shifting outcomes toward your stated emphasis."
            )

        async def _produce_feedback_outcome(attempt: int, revision_feedback: str) -> dict[str, Any]:
            assessment = base_assessment
            if revision_feedback:
                assessment = f"{base_assessment} (Reviewed for compliance: {revision_feedback[:120]})"
            # Guarantee single-paragraph format.
            assessment = re.sub(r"\s*\n+\s*", " ", assessment).strip()

            payload: dict[str, Any] = {
                "included": base_included,
                "status": base_status,
                "routed_agents": routed_agents,
                "assessment_paragraph": assessment,
                "addendum_summary": base_summary,
                "error_message": base_error,
                "rule_text": _normalize_rule_text(feedback) if base_included else None,
                "attempt": attempt,
            }

            if not llm_client.is_real:
                return payload

            prompt = (
                f"Owner goals ({goals.industry_focus}, language={goals.language}): {goals.goals}\n"
                f"Submitted feedback ({feedback.target_type}, target={feedback.target_label or feedback.target_id or 'ad hoc'}): "
                f"{feedback.message}\n"
                f"Deterministic guardrail check: status={base_status}, routed={routed_agents}, error={base_error}\n"
                f"Existing active addendums: "
                + str({k: [r.rule_text for r in v if r.active] for k, v in all_addendums.items()})
                + f"\nRevision feedback: {revision_feedback or 'None'}\n\n"
                "Return JSON with keys: included (bool), status ('included'|'rejected_conflict'|'rejected_redundant'|'rejected_goal_deviation'|'error'), "
                "routed_agents (list of valid agent names), assessment_paragraph (exactly ONE clear paragraph explaining how this feedback will change outcomes or why it was rejected), "
                "addendum_summary (short string or null), rule_text (concise actionable rule string or null), error_message (string or null)."
            )
            generated = await llm_client.generate_json(
                agent_name="feedback_provider",
                instructions=(
                    "You are the Feedback Provider for Outside-in Insights. Route single-turn owner feedback "
                    "to the appropriate agents, prevent redundant, conflicting, or off-goal rules, and provide "
                    "a concise 1-paragraph assessment of expected outcome impact."
                ),
                prompt=prompt,
                fallback_payload=payload,
            )
            # Enforce deterministic guardrail rejections so unsafe/conflicting/redundant feedback is never slipped through.
            if not base_included:
                generated["included"] = False
                generated["status"] = base_status
                generated["error_message"] = generated.get("error_message") or base_error
                generated["addendum_summary"] = None
                generated["rule_text"] = None
            if isinstance(generated.get("assessment_paragraph"), str):
                generated["assessment_paragraph"] = re.sub(
                    r"\s*\n+\s*", " ", generated["assessment_paragraph"]
                ).strip()
            valid_agent_set = {"news_scout", "trusted_site_scout", "research_author", "feedback_provider"}
            cleaned_routes = [
                a for a in (generated.get("routed_agents") or routed_agents) if a in valid_agent_set
            ]
            generated["routed_agents"] = cleaned_routes or routed_agents
            return generated

        outcome = await run_evaluated_workflow(
            workflow_name="feedback_provider_workflow",
            agent_name="feedback_provider",
            producer=_produce_feedback_outcome,
            evaluator=eval_client,
            goals=goals,
            addendums=provider_addendums,
            max_revisions=settings.max_revisions,
        )

        out = outcome.output
        final_included = bool(out.get("included")) and outcome.evaluation.passed
        final_status: FeedbackStatus = out.get("status", "error")
        if bool(out.get("included")) and not outcome.evaluation.passed:
            final_status = "error"
            final_included = False

        final_routed = list(out.get("routed_agents") or routed_agents)
        addendums_added = 0
        if final_included:
            rule_text = str(out.get("rule_text") or _normalize_rule_text(feedback)).strip()
            for agent in final_routed:
                rule = AddendumRule(
                    id=f"addendum-{agent[:3]}-{uuid.uuid4().hex[:8]}",
                    agent=agent,
                    rule_text=rule_text,
                    source_feedback_id=feedback_id,
                    created_at=utc_now_iso(),
                    active=True,
                )
                await storage.append_addendum(agent, rule)
                addendums_added += 1

        record = FeedbackRecord(
            id=feedback_id,
            message=feedback.message,
            target_type=feedback.target_type,
            target_id=feedback.target_id,
            target_label=feedback.target_label,
            included=final_included,
            status=final_status,
            routed_agents=final_routed,
            assessment_paragraph=str(out.get("assessment_paragraph") or base_assessment),
            addendum_summary=str(out.get("addendum_summary"))
            if final_included and out.get("addendum_summary")
            else (base_summary if final_included else None),
            error_message=None
            if final_included
            else str(
                out.get("error_message")
                or outcome.evaluation.revision_feedback
                or base_error
                or "Feedback could not be included."
            ),
            evaluation=outcome.evaluation,
            created_at=utc_now_iso(),
        )
        await storage.save_feedback(record)

        completed_at = utc_now_iso()
        run = WorkflowRun(
            id=run_id,
            workflow="feedback_provider",
            status=outcome.status,
            started_at=started_at,
            completed_at=completed_at,
            revisions=outcome.revisions,
            evaluation=outcome.evaluation,
            summary=(
                f"Feedback {feedback_id} ({final_status}) routed to {', '.join(final_routed)}; "
                f"added {addendums_added} Storage addendum rule(s)."
            ),
            artifacts_created=addendums_added,
            details={
                "feedback_id": feedback_id,
                "included": final_included,
                "status": final_status,
                "routed_agents": final_routed,
                "addendums_added": addendums_added,
                "trace": outcome.trace,
            },
        )
        await storage.save_workflow_run(run)
        return record, run
    finally:
        if owns_llm:
            await llm_client.close()
        if owns_eval:
            await eval_client.close()
