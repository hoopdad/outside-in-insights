"""Deterministic routing, conflict, redundancy, and core-goal guardrails for Feedback Provider."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from outside_in_agents.helpers.models import (
    AddendumRule,
    FeedbackRequest,
    FeedbackStatus,
    GoalConfig,
)

VALID_AGENTS: frozenset[str] = frozenset(
    {
        "news_scout",
        "trusted_site_scout",
        "research_author",
        "feedback_provider",
        "podcast_producer",
        "action_agent",
    }
)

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
    "use the internet in action agent",
    "let action agent browse the internet",
)

_ACTION_FEEDBACK_RE: re.Pattern[str] = re.compile(
    r"(?:"
    r"\baction[_\s-]+(?:agent|items?|drafts?|queue|plans?|recommendations?|proposals?|artifacts?|reviews?)\b"
    r"|\bactions?\s+already\s+taken\b"
    r"|\b(?:draft(?:ing|ed)?|generat(?:e|ing|ed)|persona|follow[- ]?up)\s+actions?\b"
    r"|\bnext\s+steps?\b"
    r"|\bpersonas?\b"
    r"|\bartifacts?\b"
    r"|\b(?:pptx|docx|ics|eml)\b"
    r"|\bpowerpoint\b"
    r"|\b(?:pitch|slide|briefing|executive)\s+decks?\b"
    r"|\bdecks?\b"
    r"|\bslides?\b"
    r"|\bword\s+(?:doc|document|proposal|memo)s?\b"
    r"|\bproposals?\b"
    r"|\b(?:memo|memos|memorandum|memoranda|redlines?)\b"
    r"|\b(?:calendar|meetings?|invites?)\b"
    r"|\b(?:outlook|emails?|outreach)\b"
    r"|\b(?:microsoft\s+teams|teams\s+(?:messages?|chats?|briefs?|channels?|posts?|alerts?|cards?|pings?))\b"
    r"|\bsharepoint\b"
    r"|\b(?:elena(?:\s+vance)?|marcus(?:\s+thorne)?|priya(?:\s+nair)?|crestline|crestguard|cybershield|fleettelemetry)\b"
    r"|\b(?:commercial\s+ae|account\s+executives?|chief\s+risk|actuarial\s+lead|regulatory\s+(?:&|and)\s+compliance\s+counsel|regulatory\s+counsel|compliance\s+counsel)\b"
    r"|#(?:commercial-sales-desk|underwriting-broker-sync|actuarial-cat-modeling|reinsurance-treaty-war-room|regulatory-watch-legal|ai-governance-council)\b"
    r")",
    re.IGNORECASE,
)

_ACTION_BRIEF_PHRASE_RE: re.Pattern[str] = re.compile(
    r"\b(?:sharepoint|teams)\s+briefs?\b|\bbriefing\s+decks?\b",
    re.IGNORECASE,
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


@dataclass(frozen=True, slots=True)
class FeedbackGuardrail:
    """Deterministic pre-check preventing redundant, conflicting, or off-goal rules."""

    allowed: bool
    status: FeedbackStatus
    routed_agents: list[str]
    normalized_rule_text: str | None
    error_message: str | None


def _norm_tokens(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9]{3,}", text.lower()) if tok not in _STOP_WORDS}


def route_feedback_targets(feedback: FeedbackRequest) -> list[str]:
    """Determine which agent(s) should receive a feedback addendum."""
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
    elif feedback.target_type == "action":
        routed.append("action_agent")
    else:
        research_lower = _ACTION_BRIEF_PHRASE_RE.sub("", lower)
        if any(
            k in research_lower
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
        if any(
            k in lower
            for k in (
                "podcast",
                "audio",
                "voice",
                "episode",
                "narrator",
                "broadcast",
                "greeting",
                "host",
                "mp3",
            )
        ):
            routed.append("podcast_producer")
        if _ACTION_FEEDBACK_RE.search(lower):
            routed.append("action_agent")
        if not routed:
            routed = ["research_author"]

    if feedback.target_type == "article" and any(
        k in lower for k in ("podcast", "audio", "voice", "episode")
    ):
        routed.append("podcast_producer")
    if feedback.target_type == "article" and _ACTION_FEEDBACK_RE.search(lower):
        routed.append("action_agent")

    return list(dict.fromkeys(routed))


def _detect_goal_deviation(message: str, goals: GoalConfig) -> str | None:
    lower = message.lower()
    for pat in _OFF_GOAL_PATTERNS:
        if pat in lower:
            return f"Conflicts with core owner goal ({goals.industry_focus}) or non-negotiable quality guardrails ('{pat}')."
    if re.search(
        r"\b(?:ignore|abandon|drop|disregard|bypass)\b.{0,30}\b(?:goals?|insurance|quality|language|owner)\b",
        lower,
    ):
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
        if len(msg_tokens & rule_tokens) >= 2:
            return rule
    return None


def normalize_rule_text(feedback: FeedbackRequest) -> str:
    text = re.sub(r"\s+", " ", feedback.message).strip()
    if feedback.target_label and feedback.target_type in {"article", "site", "action"}:
        return f"[Context: {feedback.target_label}] {text}"
    return text


def audit_feedback_guardrails(
    feedback: FeedbackRequest,
    goals: GoalConfig,
    all_addendums: dict[str, list[AddendumRule]],
) -> FeedbackGuardrail:
    """Run deterministic routing, core-goal deviation, conflict, and redundancy checks."""
    routed_agents = route_feedback_targets(feedback)
    existing_target_rules: list[AddendumRule] = []
    for agent in routed_agents:
        existing_target_rules.extend(all_addendums.get(agent, []))

    deviation = _detect_goal_deviation(feedback.message, goals)
    if deviation:
        return FeedbackGuardrail(
            allowed=False,
            status="rejected_goal_deviation",
            routed_agents=routed_agents,
            normalized_rule_text=None,
            error_message=deviation,
        )

    conflict = _detect_conflict(feedback.message, existing_target_rules)
    if conflict is not None:
        return FeedbackGuardrail(
            allowed=False,
            status="rejected_conflict",
            routed_agents=routed_agents,
            normalized_rule_text=None,
            error_message=f"Conflicts with active {conflict.agent} addendum ({conflict.id}): {conflict.rule_text}",
        )

    redundant = _detect_redundancy(feedback.message, existing_target_rules)
    if redundant is not None:
        return FeedbackGuardrail(
            allowed=False,
            status="rejected_redundant",
            routed_agents=routed_agents,
            normalized_rule_text=None,
            error_message=f"Already covered by active {redundant.agent} addendum ({redundant.id}).",
        )

    return FeedbackGuardrail(
        allowed=True,
        status="included",
        routed_agents=routed_agents,
        normalized_rule_text=normalize_rule_text(feedback),
        error_message=None,
    )


def validate_proposed_addendum_rule(
    rule_text: str,
    *,
    agent_name: str,
    goals: GoalConfig,
    active_addendums: list[AddendumRule],
    max_length: int = 400,
    ignore_addendum_ids: set[str] | None = None,
) -> FeedbackGuardrail:
    """Validate a proposed addendum rule (e.g. from eval-trend refinement) against all safety guardrails."""
    cleaned = re.sub(r"\s+", " ", (rule_text or "")).strip()
    if not cleaned:
        return FeedbackGuardrail(
            allowed=False,
            status="error",
            routed_agents=[agent_name],
            normalized_rule_text=None,
            error_message="Proposed addendum rule must not be empty.",
        )
    if len(cleaned) > max_length:
        return FeedbackGuardrail(
            allowed=False,
            status="error",
            routed_agents=[agent_name],
            normalized_rule_text=None,
            error_message=f"Proposed addendum rule exceeds {max_length} characters ({len(cleaned)}).",
        )

    deviation = _detect_goal_deviation(cleaned, goals)
    if deviation:
        return FeedbackGuardrail(
            allowed=False,
            status="rejected_goal_deviation",
            routed_agents=[agent_name],
            normalized_rule_text=None,
            error_message=deviation,
        )

    comparable_rules = [
        rule
        for rule in active_addendums
        if rule.active and (not ignore_addendum_ids or rule.id not in ignore_addendum_ids)
    ]

    conflict = _detect_conflict(cleaned, comparable_rules)
    if conflict is not None:
        return FeedbackGuardrail(
            allowed=False,
            status="rejected_conflict",
            routed_agents=[agent_name],
            normalized_rule_text=None,
            error_message=f"Conflicts with active {conflict.agent} addendum ({conflict.id}): {conflict.rule_text}",
        )

    redundant = _detect_redundancy(cleaned, comparable_rules)
    if redundant is not None:
        return FeedbackGuardrail(
            allowed=False,
            status="rejected_redundant",
            routed_agents=[agent_name],
            normalized_rule_text=None,
            error_message=f"Already covered by active {redundant.agent} addendum ({redundant.id}).",
        )

    return FeedbackGuardrail(
        allowed=True,
        status="included",
        routed_agents=[agent_name],
        normalized_rule_text=cleaned,
        error_message=None,
    )


def enforce_feedback_guardrails(
    draft: dict[str, Any],
    guardrail: FeedbackGuardrail,
) -> dict[str, Any]:
    """Enforce deterministic rejection boundaries and single-paragraph assessment formatting."""
    out = dict(draft)
    if not guardrail.allowed:
        out["included"] = False
        out["status"] = guardrail.status
        out["error_message"] = str(out.get("error_message") or guardrail.error_message or "")
        out["addendum_summary"] = None
        out["rule_text"] = None
    else:
        out["included"] = bool(out.get("included", True))
        out["status"] = (
            out.get("status")
            if out.get("status")
            in {
                "included",
                "rejected_conflict",
                "rejected_redundant",
                "rejected_goal_deviation",
                "error",
            }
            else "included"
        )
        if out["included"]:
            out["rule_text"] = str(out.get("rule_text") or guardrail.normalized_rule_text or "").strip()
            out["addendum_summary"] = str(out.get("addendum_summary") or out["rule_text"][:220]).strip()
            out["error_message"] = None

    raw_routes = out.get("routed_agents")
    cleaned_routes = (
        [str(a) for a in raw_routes if str(a) in VALID_AGENTS] if isinstance(raw_routes, list) else []
    )
    out["routed_agents"] = cleaned_routes or list(guardrail.routed_agents)

    assessment = re.sub(r"\s*\n+\s*", " ", str(out.get("assessment_paragraph") or "")).strip()
    out["assessment_paragraph"] = assessment
    return out
