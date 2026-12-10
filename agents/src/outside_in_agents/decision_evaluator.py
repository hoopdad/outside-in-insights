"""Evaluator agent powered by Microsoft Decision 1.1.

Evaluates every primary agent's output against the four core yes/no questions:
1. format_match: Did the output match the instructions in format?
2. goal_alignment: Is the content clearly connected to the owner's goals?
3. language_match: Is the content in the language defined by the owner?
4. instruction_compliance: Did the agent follow both core and feedback-driven instructions?

In `real` mode, calls POST {foundry_services_endpoint}/providers/microsoft/v1/systemone
using Entra ID bearer tokens (`https://cognitiveservices.azure.com/.default`).
In `stub` mode, applies deterministic, rule-accurate checks so failing outputs
genuinely trigger the revision loop and compliant outputs pass cleanly.
"""

from __future__ import annotations

import json
import re
from typing import Any

from outside_in_agents.auth import (
    COGNITIVE_SERVICES_SCOPE,
    create_http_client,
    get_bearer_token,
    get_entra_credential,
)
from outside_in_agents.config import Settings
from outside_in_agents.models import (
    AddendumRule,
    EvaluationCheck,
    EvaluationResult,
    GoalConfig,
)

EVALUATION_QUESTIONS: dict[str, dict[str, Any]] = {
    "format_match": {
        "type": "choice",
        "instructions": "Did the agent's candidate output match all required structural and format instructions?",
        "criteria": {
            "yes": "All required fields, sections, and structural constraints (such as 2 sentences, 2 paragraphs, and 2 pages for Research Author, or a single-paragraph assessment for Feedback Provider) are present and properly formatted.",
            "no": "Required sections, schema fields, or format constraints are missing, malformed, or substantially too short.",
        },
    },
    "goal_alignment": {
        "type": "choice",
        "instructions": "Is the candidate output clearly connected to the owner's stated industry focus and goals?",
        "criteria": {
            "yes": "The output directly addresses or advances the owner's stated goals and industry domain.",
            "no": "The output is off-topic, generic, or disconnected from the owner's stated goals.",
        },
    },
    "language_match": {
        "type": "choice",
        "instructions": "Is the candidate output written in the language defined by the owner?",
        "criteria": {
            "yes": "All user-facing prose is written naturally in the owner's configured language.",
            "no": "The output is written in a different language or mixes unintended languages.",
        },
    },
    "instruction_compliance": {
        "type": "choice",
        "instructions": "Did the agent follow both its core instructions and every active feedback-driven Storage addendum?",
        "criteria": {
            "yes": "Core workflow rules (e.g., offline-only research, anti-slop filtering, conflict checks) and all active owner addendums are respected.",
            "no": "The output violates a core workflow constraint or ignores an active feedback addendum.",
        },
    },
}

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
        "which",
        "while",
        "within",
        "across",
        "affecting",
        "stay",
        "informed",
        "latest",
        "major",
        "using",
    }
)

_NON_ENGLISH_MARKERS: dict[str, tuple[str, ...]] = {
    "es": (" el ", " la ", " los ", " las ", " seguros ", " riesgo ", " suscripción ", " reclamos "),
    "fr": (" le ", " la ", " les ", " assurance ", " sinistres ", " réglementation ", " tarification "),
    "de": (" der ", " die ", " das ", " versicherung ", " schaden ", " regulierung ", " rückversicherung "),
}


def _extract_tokens(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-zA-Z]{4,}", text.lower()) if tok not in _STOP_WORDS}


def _count_sentences(text: str) -> int:
    cleaned = re.sub(r"\s+", " ", text.strip())
    if not cleaned:
        return 0
    # Split on sentence-ending punctuation followed by space or end-of-string.
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", cleaned) if p.strip()]
    return len(parts)


def _count_paragraphs(text: str) -> int:
    return len([p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()])


def _parse_decision_answer(raw_answer: Any) -> EvaluationCheck:
    """Parse a single Decision-1.1 / SystemOne answer payload into an EvaluationCheck."""
    if isinstance(raw_answer, dict):
        choice_raw = (
            raw_answer.get("choice")
            or raw_answer.get("answer")
            or raw_answer.get("value")
            or raw_answer.get("prediction")
            or ""
        )
        choice = str(choice_raw).strip().lower()
        passed = choice in {"yes", "true", "pass", "passed", "1"}

        probs = raw_answer.get("probabilities") or raw_answer.get("scores") or {}
        confidence = raw_answer.get("confidence")
        if confidence is None and isinstance(probs, dict):
            target_key = "yes" if passed else "no"
            confidence = probs.get(target_key, probs.get(target_key.upper(), 0.85))
        try:
            conf_val = float(confidence if confidence is not None else 0.85)
        except (TypeError, ValueError):
            conf_val = 0.85
        conf_val = max(0.0, min(1.0, conf_val))
        rationale = str(raw_answer.get("rationale") or raw_answer.get("explanation") or "").strip()
        return EvaluationCheck(passed=passed, confidence=round(conf_val, 4), rationale=rationale)

    choice_str = str(raw_answer).strip().lower()
    passed = choice_str in {"yes", "true", "pass", "passed", "1"}
    return EvaluationCheck(passed=passed, confidence=0.85, rationale="")


class DecisionEvaluator:
    """Evaluator calling Microsoft Decision 1.1 (`systemone`) or deterministic stub rules."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._credential: Any | None = None
        self._http_client: Any | None = None

    @property
    def is_real(self) -> bool:
        return self._settings.agent_mode == "real"

    def _ensure_clients(self) -> tuple[Any, Any]:
        if self._credential is None:
            self._credential = get_entra_credential(self._settings)
        if self._http_client is None:
            self._http_client = create_http_client(timeout=60.0)
        return self._credential, self._http_client

    def build_systemone_payload(
        self,
        *,
        agent_name: str,
        goals: GoalConfig,
        addendums: list[AddendumRule],
        candidate_output: dict[str, Any],
        questions: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Build the exact Microsoft Decision 1.1 SystemOne wire payload."""
        state_obj = {
            "agent_name": agent_name,
            "owner_name": goals.owner_name,
            "industry_focus": goals.industry_focus,
            "goals": goals.goals,
            "language": goals.language,
            "active_addendums": [r.rule_text for r in addendums if r.active],
            "candidate_output": candidate_output,
        }
        return {
            "model": self._settings.decision_deployment,
            "state": json.dumps(state_obj, ensure_ascii=False),
            "questions": questions or EVALUATION_QUESTIONS,
        }

    async def _post_systemone(self, payload: dict[str, Any]) -> dict[str, Any]:
        endpoint = self._settings.foundry_services_endpoint
        if not endpoint:
            raise ValueError("OUTSIDE_IN_FOUNDRY_SERVICES_ENDPOINT is required for Decision-1.1 in real mode")
        credential, http_client = self._ensure_clients()
        token = await get_bearer_token(
            self._settings,
            COGNITIVE_SERVICES_SCOPE,
            credential=credential,
        )
        url = f"{endpoint.rstrip('/')}/providers/microsoft/v1/systemone"
        resp = await http_client.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()

    async def evaluate(
        self,
        *,
        agent_name: str,
        goals: GoalConfig,
        addendums: list[AddendumRule],
        candidate_output: dict[str, Any],
        revisions: int = 0,
    ) -> EvaluationResult:
        """Evaluate a primary agent's candidate output across all four criteria."""
        if not self.is_real:
            return self._evaluate_stub(
                agent_name=agent_name,
                goals=goals,
                addendums=addendums,
                candidate_output=candidate_output,
                revisions=revisions,
            )

        return await self._evaluate_real(
            agent_name=agent_name,
            goals=goals,
            addendums=addendums,
            candidate_output=candidate_output,
            revisions=revisions,
        )

    async def _evaluate_real(
        self,
        *,
        agent_name: str,
        goals: GoalConfig,
        addendums: list[AddendumRule],
        candidate_output: dict[str, Any],
        revisions: int,
    ) -> EvaluationResult:
        payload = self.build_systemone_payload(
            agent_name=agent_name,
            goals=goals,
            addendums=addendums,
            candidate_output=candidate_output,
        )
        checks: dict[str, EvaluationCheck] = {}

        try:
            data = await self._post_systemone(payload)
            answers_map = self._extract_answers_map(data)
            for key in EVALUATION_QUESTIONS:
                if key in answers_map:
                    checks[key] = _parse_decision_answer(answers_map[key])
        except Exception:
            checks = {}

        # Fallback: query any missing questions individually if the deployment expects 1 question/call.
        for key, question_spec in EVALUATION_QUESTIONS.items():
            if key in checks:
                continue
            single_payload = self.build_systemone_payload(
                agent_name=agent_name,
                goals=goals,
                addendums=addendums,
                candidate_output=candidate_output,
                questions={key: question_spec},
            )
            single_data = await self._post_systemone(single_payload)
            single_map = self._extract_answers_map(single_data)
            if key in single_map:
                checks[key] = _parse_decision_answer(single_map[key])
            elif single_map:
                first_val = next(iter(single_map.values()))
                checks[key] = _parse_decision_answer(first_val)
            else:
                checks[key] = _parse_decision_answer(single_data)

        passed = all(c.passed for c in checks.values()) and len(checks) == len(EVALUATION_QUESTIONS)
        failed_reasons = [
            f"{k}: {v.rationale or 'Decision model returned No.'}" for k, v in checks.items() if not v.passed
        ]
        return EvaluationResult(
            passed=passed,
            revisions=revisions,
            model=self._settings.decision_model_name,
            checks=checks,
            revision_feedback="; ".join(failed_reasons),
        )

    @staticmethod
    def _extract_answers_map(data: dict[str, Any]) -> dict[str, Any]:
        for container_key in ("answers", "results", "decisions", "outputs"):
            val = data.get(container_key)
            if isinstance(val, dict):
                return val
        if any(k in data for k in EVALUATION_QUESTIONS):
            return {k: data[k] for k in EVALUATION_QUESTIONS if k in data}
        return {}

    def _evaluate_stub(
        self,
        *,
        agent_name: str,
        goals: GoalConfig,
        addendums: list[AddendumRule],
        candidate_output: dict[str, Any],
        revisions: int,
    ) -> EvaluationResult:
        """Deterministic rule-accurate evaluator for offline tests and stub mode."""
        checks: dict[str, EvaluationCheck] = {}
        serialized_text = self._flatten_candidate_text(candidate_output)

        # 1. format_match
        fmt_ok, fmt_reason = self._check_format(agent_name, candidate_output)
        checks["format_match"] = EvaluationCheck(
            passed=fmt_ok,
            confidence=0.96 if fmt_ok else 0.92,
            rationale=fmt_reason,
        )

        # 2. goal_alignment
        goal_ok, goal_reason = self._check_goal_alignment(
            agent_name, goals, candidate_output, serialized_text
        )
        checks["goal_alignment"] = EvaluationCheck(
            passed=goal_ok,
            confidence=0.95 if goal_ok else 0.91,
            rationale=goal_reason,
        )

        # 3. language_match
        lang_ok, lang_reason = self._check_language(goals.language, serialized_text)
        checks["language_match"] = EvaluationCheck(
            passed=lang_ok,
            confidence=0.98 if lang_ok else 0.93,
            rationale=lang_reason,
        )

        # 4. instruction_compliance
        instr_ok, instr_reason = self._check_instructions(
            agent_name, addendums, candidate_output, serialized_text
        )
        checks["instruction_compliance"] = EvaluationCheck(
            passed=instr_ok,
            confidence=0.94 if instr_ok else 0.91,
            rationale=instr_reason,
        )

        passed = all(c.passed for c in checks.values())
        failed_feedback = [
            f"[{name}] {check.rationale}" for name, check in checks.items() if not check.passed
        ]
        return EvaluationResult(
            passed=passed,
            revisions=revisions,
            model=self._settings.decision_model_name,
            checks=checks,
            revision_feedback=" ".join(failed_feedback),
        )

    @staticmethod
    def _flatten_candidate_text(candidate_output: dict[str, Any]) -> str:
        parts: list[str] = []

        def _walk(obj: Any) -> None:
            if isinstance(obj, str):
                parts.append(obj)
            elif isinstance(obj, dict):
                for k, v in obj.items():
                    if k in {"id", "url", "source_site_ids", "crawled_at", "published_at", "created_at"}:
                        continue
                    _walk(v)
            elif isinstance(obj, list):
                for item in obj:
                    _walk(item)

        _walk(candidate_output)
        return "\n".join(parts)

    @staticmethod
    def _check_format(agent_name: str, out: dict[str, Any]) -> tuple[bool, str]:
        if agent_name == "research_author":
            title = str(out.get("title", "")).strip()
            two_s = str(out.get("two_sentences", "")).strip()
            two_p = str(out.get("two_paragraphs", "")).strip()
            two_pg = str(out.get("two_pages", "")).strip()
            s_count = _count_sentences(two_s)
            p_count = _count_paragraphs(two_p)
            pg_words = len(two_pg.split())
            issues: list[str] = []
            if not title:
                issues.append("missing title")
            if not (1 <= s_count <= 3) or len(two_s.split()) < 10:
                issues.append(f"two_sentences must contain 2 concise sentences (found {s_count})")
            if p_count != 2:
                issues.append(f"two_paragraphs must contain exactly 2 paragraphs (found {p_count})")
            if pg_words < 280 or "##" not in two_pg:
                issues.append(
                    f"two_pages must provide detailed multi-section analysis (>=280 words with headings; found {pg_words} words)"
                )
            if issues:
                return False, "Research Author format mismatch: " + "; ".join(issues) + "."
            return (
                True,
                "Research article satisfies 2-sentence, 2-paragraph, and 2-page multi-section format.",
            )

        if agent_name == "feedback_provider":
            assessment = str(out.get("assessment_paragraph", "")).strip()
            status = str(out.get("status", "")).strip()
            valid_statuses = {
                "included",
                "rejected_conflict",
                "rejected_redundant",
                "rejected_goal_deviation",
                "error",
            }
            if status not in valid_statuses:
                return False, f"Invalid feedback status {status!r}."
            if not assessment or len(assessment.split()) < 15:
                return False, "assessment_paragraph must be a complete 1-paragraph assessment (>=15 words)."
            if _count_paragraphs(assessment) > 1:
                return False, "assessment_paragraph must be formatted as a single paragraph."
            return True, "Feedback response includes valid status, routing, and 1-paragraph assessment."

        if agent_name == "trusted_site_scout":
            suggestions = out.get("suggestions")
            if not isinstance(suggestions, list):
                return False, "Trusted Site Scout output must include a `suggestions` list."
            for item in suggestions:
                if not isinstance(item, dict) or not item.get("domain") or not item.get("url"):
                    return False, "Each suggested site must include domain, url, and risk scores."
                if item.get("ai_slop_risk") not in {"low", "medium", "high"}:
                    return False, "Each suggested site must classify ai_slop_risk."
                if item.get("plagiarism_risk") not in {"low", "medium", "high"}:
                    return False, "Each suggested site must classify plagiarism_risk."
            return True, "Trusted Site Scout candidate evaluation structure matches required schema."

        if agent_name == "news_scout":
            items = out.get("captured_items")
            if not isinstance(items, list):
                return False, "News Scout output must include `captured_items` list."
            for item in items:
                if (
                    not isinstance(item, dict)
                    or not item.get("title")
                    or not item.get("url")
                    or not item.get("summary")
                ):
                    return False, "Every captured crawl item must include title, url, and summary."
            return True, "News Scout crawl capture metadata matches expected schema."

        return True, "Output structure matches workflow requirements."

    @staticmethod
    def _check_goal_alignment(
        agent_name: str,
        goals: GoalConfig,
        out: dict[str, Any],
        serialized_text: str,
    ) -> tuple[bool, str]:
        if agent_name == "feedback_provider" and out.get("status") in {
            "rejected_goal_deviation",
            "rejected_conflict",
            "rejected_redundant",
        }:
            # Feedback provider is aligned when it enforces core goals (either accepting aligned
            # guidance or explicitly rejecting goal deviation/conflict/redundancy).
            return (
                True,
                "Feedback provider protected owner core goals by rejecting conflicting/off-goal guidance.",
            )

        if (
            agent_name in {"news_scout", "trusted_site_scout"}
            and not out.get("captured_items")
            and not out.get("suggestions")
            and out.get("summary")
        ):
            # Empty runs (e.g., all sites already up to date or paused) remain goal-aligned if summary references goals/sites.
            return (
                True,
                "No new items captured; workflow summary remains aligned with owner monitoring goals.",
            )

        goal_tokens = _extract_tokens(f"{goals.industry_focus} {' '.join(goals.goals)}")
        # Add canonical insurance domain anchors derived from industry_focus when applicable.
        if "insur" in goals.industry_focus.lower():
            goal_tokens |= {
                "insurance",
                "insurer",
                "insurers",
                "underwriting",
                "claims",
                "reinsurance",
                "actuarial",
                "policyholder",
                "catastrophe",
                "premium",
                "carrier",
                "carriers",
                "naic",
                "risk",
                "loss",
                "wildfire",
                "cyber",
                "parametric",
                "regulation",
                "regulatory",
            }
        output_tokens = _extract_tokens(serialized_text)
        overlap = goal_tokens & output_tokens
        if not overlap:
            return (
                False,
                f"Candidate output lacks clear connection to owner's focus ({goals.industry_focus}) and stated goals.",
            )
        return True, f"Output clearly aligns with owner goals ({', '.join(sorted(overlap)[:5])})."

    @staticmethod
    def _check_language(expected_language: str, serialized_text: str) -> tuple[bool, str]:
        lang = (expected_language or "en").strip().lower()[:2]
        padded = f" {serialized_text.lower()} "
        if lang == "en":
            for other_lang, markers in _NON_ENGLISH_MARKERS.items():
                hits = sum(1 for m in markers if m in padded)
                if hits >= 3:
                    return (
                        False,
                        f"Expected owner language 'en', but detected substantial '{other_lang}' prose.",
                    )
            return True, "Output is written in the owner's configured language (en)."

        # If owner configured a non-English language (e.g. es/fr/de), check for language markers or explicit tag.
        markers = _NON_ENGLISH_MARKERS.get(lang, ())
        if markers and sum(1 for m in markers if m in padded) == 0:
            return (
                False,
                f"Expected owner language '{lang}', but text appears to remain in English.",
            )
        return True, f"Output matches owner language ({lang})."

    @staticmethod
    def _check_instructions(
        agent_name: str,
        addendums: list[AddendumRule],
        out: dict[str, Any],
        serialized_text: str,
    ) -> tuple[bool, str]:
        lowered = serialized_text.lower()

        if agent_name == "trusted_site_scout":
            for item in out.get("suggestions", []):
                if item.get("ai_slop_risk") == "high" or item.get("plagiarism_risk") == "high":
                    return (
                        False,
                        f"Suggested site {item.get('domain')} has high AI-slop or plagiarism risk and violates core filtering instructions.",
                    )

        if agent_name == "research_author":
            if out.get("used_internet") is True:
                return False, "Research Author must operate strictly offline without internet access."
            if out.get("require_related_links") and not out.get("related_articles"):
                return (
                    False,
                    "Research Author must draw connections to existing Foundry IQ articles when related articles exist.",
                )

        # Check explicit keyword directives from active feedback addendums (e.g., "always include X",
        # "must mention X", or quantitative/combined-ratio guidance when flagged).
        active_rules = [r for r in addendums if r.active]
        for rule in active_rules:
            must_match = re.search(
                r"(?:always include|must include|must mention|require section)\s+['\"]([^'\"]+)['\"]",
                rule.rule_text,
                flags=re.IGNORECASE,
            )
            if must_match:
                required_phrase = must_match.group(1).strip().lower()
                if required_phrase and required_phrase not in lowered:
                    return (
                        False,
                        f"Active addendum rule requires including '{must_match.group(1).strip()}' in output.",
                    )

        return True, "Output complies with core agent rules and all active feedback addendums."

    async def score_importance(
        self,
        *,
        title: str,
        two_sentences: str,
        two_paragraphs: str,
        goals: GoalConfig,
    ) -> tuple[int, int, float]:
        """Score breadth of impact (0-100), novelty (0-100), and weighted importance."""
        text = f"{title}\n{two_sentences}\n{two_paragraphs}".lower()

        if self.is_real and self._settings.foundry_services_endpoint:
            try:
                scoring_questions = {
                    "high_breadth": {
                        "type": "choice",
                        "instructions": "Does this insurance development impact a broad cross-section of carriers, regulators, or lines of business?",
                        "criteria": {
                            "yes": "Industry-wide or multi-line impact across pricing, regulation, capital, or operations.",
                            "no": "Narrow single-company or localized event with limited broader impact.",
                        },
                    },
                    "high_novelty": {
                        "type": "choice",
                        "instructions": "Does this item introduce a genuinely new regulatory shift, technical breakthrough, or emerging risk signal?",
                        "criteria": {
                            "yes": "Substantially new development, data point, or methodology.",
                            "no": "Routine incremental recap of already well-known trends.",
                        },
                    },
                }
                payload = self.build_systemone_payload(
                    agent_name="research_author_scorer",
                    goals=goals,
                    addendums=[],
                    candidate_output={"title": title, "summary": two_sentences},
                    questions=scoring_questions,
                )
                data = await self._post_systemone(payload)
                answers = self._extract_answers_map(data)
                breadth_check = _parse_decision_answer(
                    answers.get("high_breadth", {"choice": "yes", "confidence": 0.85})
                )
                novelty_check = _parse_decision_answer(
                    answers.get("high_novelty", {"choice": "yes", "confidence": 0.80})
                )
                breadth = int(
                    round(
                        (55 + 43 * breadth_check.confidence)
                        if breadth_check.passed
                        else (25 + 35 * (1 - breadth_check.confidence))
                    )
                )
                novelty = int(
                    round(
                        (55 + 43 * novelty_check.confidence)
                        if novelty_check.passed
                        else (25 + 35 * (1 - novelty_check.confidence))
                    )
                )
                breadth = max(1, min(100, breadth))
                novelty = max(1, min(100, novelty))
                return breadth, novelty, round(0.6 * breadth + 0.4 * novelty, 1)
            except Exception:
                # Fall through to deterministic bounded heuristic if scoring endpoint unavailable.
                pass

        breadth_terms = (
            "industry",
            "naic",
            "regulator",
            "state",
            "market",
            "reinsurance",
            "catastrophe",
            "capital",
            "combined ratio",
            "billion",
            "wildfire",
            "systemic",
            "nationwide",
            "underwriting",
        )
        novelty_terms = (
            "new",
            "first",
            "emerging",
            "breakthrough",
            "agentic",
            "parametric",
            "ai",
            "model",
            "mitigation",
            "parcel-level",
            "shift",
            "record",
            "guidance",
        )
        breadth_hits = sum(1 for term in breadth_terms if term in text)
        novelty_hits = sum(1 for term in novelty_terms if term in text)
        breadth = min(98, 66 + breadth_hits * 4)
        novelty = min(97, 64 + novelty_hits * 4)
        importance = round(0.6 * breadth + 0.4 * novelty, 1)
        return breadth, novelty, importance

    async def close(self) -> None:
        if self._http_client is not None:
            await self._http_client.aclose()
        if self._credential is not None and hasattr(self._credential, "close"):
            await self._credential.close()
        self._http_client = None
        self._credential = None
