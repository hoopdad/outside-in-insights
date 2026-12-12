"""Microsoft Decision 1.1 SystemOne HTTP wire client.

Matches the proven Microsoft Foundry Decision-1 / Decision-1.1 wire contract
verified in ``../think-fast/think-fast-agents``:
- Endpoint: ``POST {foundry_services_endpoint}/providers/microsoft/v1/systemone``
  (NO ``api-version`` query parameter, NO preview headers, ``follow_redirects=False``,
  ``trust_env=False``, strict sandbox TLS)
- Auth: Server-side Entra ID bearer token with scope
  ``https://cognitiveservices.azure.com/.default`` (never API keys)
- Request JSON: ``{"model": "<deployment>", "state": "<bounded string <= 32768 chars>", "questions": {...}}``
- Response JSON: ``{"model": "microsoft-decision-1"|"microsoft-decision-1.1", ["model_version": ...], "answers": {...}, ["usage": {...}]}``
  where each ``choice`` answer returns calibrated ``choice``, ``confidence``, and
  normalized ``probabilities`` summing to 1.0 (Decision models are non-generative
  classifiers: ``decision=true, chatCompletion=false``).
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from outside_in_agents.helpers.auth import (
    COGNITIVE_SERVICES_SCOPE,
    create_http_client,
    get_bearer_token,
    get_entra_credential,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.observability import set_span_attributes, start_genai_span

SYSTEMONE_PATH = "/providers/microsoft/v1/systemone"
MAX_STATE_CHARS = 32_768
MAX_RESPONSE_BYTES = 1_048_576
DECISION_FAMILY_MODELS: tuple[str, ...] = ("microsoft-decision-1", "microsoft-decision-1.1")

TokenProvider = Callable[[str], Awaitable[str]]


class DecisionProviderError(RuntimeError):
    """Raised when Microsoft Decision 1.1 returns an HTTP, refusal, or schema error."""


class DecisionBackpressure(DecisionProviderError):
    """Raised on HTTP 429 with parsed Retry-After backoff seconds."""

    def __init__(self, retry_after: float) -> None:
        self.retry_after = max(0.0, retry_after)
        super().__init__(
            f"Microsoft Decision 1.1 rate-limited (HTTP 429); Retry-After {self.retry_after:.3f}s"
        )


@dataclass(frozen=True, slots=True)
class ChoiceAnswer:
    """Validated choice answer from Microsoft Decision 1.1 SystemOne."""

    choice: str
    confidence: float
    probabilities: dict[str, float]


@dataclass(frozen=True, slots=True)
class DecisionUsage:
    """Reported token usage counts (missing fields stay None, never invented as 0)."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class SystemOneResponse:
    """Validated response envelope from Microsoft Decision 1.1 SystemOne."""

    model: str
    model_version: str | None
    answers: dict[str, ChoiceAnswer]
    usage: DecisionUsage
    request_id: str | None
    latency_ms: int
    raw_questions: tuple[str, ...] = field(default_factory=tuple)


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def strict_parse_json(raw_bytes: bytes) -> Any:
    """Decode UTF-8 JSON rejecting duplicate keys and non-finite NaN/Infinity constants."""

    def _reject_constant(token: str) -> Any:
        raise ValueError(f"Non-finite JSON constant: {token}")

    return json.loads(
        raw_bytes.decode("utf-8"),
        object_pairs_hook=_unique_json_object,
        parse_constant=_reject_constant,
    )


def retry_after_seconds(header_value: str | None) -> float:
    """Parse HTTP Retry-After header (delta-seconds or HTTP-date), defaulting to 60s."""
    if not header_value:
        return 60.0
    try:
        seconds = float(header_value)
        if math.isfinite(seconds) and seconds >= 0:
            return seconds
    except (TypeError, ValueError):
        pass
    try:
        dt = parsedate_to_datetime(header_value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return max(0.0, (dt - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return 60.0


def _validated_unit_float(value: Any) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or not (0.0 <= float(value) <= 1.0):
        raise DecisionProviderError("Decision response contains invalid probability or confidence.")
    return float(value)


def _validated_token_count(value: Any) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise DecisionProviderError("Decision response contains invalid token usage count.")
    return value


def _parse_usage(raw_usage: Any) -> DecisionUsage:
    if raw_usage is None:
        return DecisionUsage()
    if not isinstance(raw_usage, dict) or set(raw_usage) - {"input_tokens", "output_tokens", "cached_tokens"}:
        raise DecisionProviderError("Decision response contains unexpected usage fields.")
    usage = DecisionUsage(
        input_tokens=_validated_token_count(raw_usage.get("input_tokens")),
        output_tokens=_validated_token_count(raw_usage.get("output_tokens")),
        cached_tokens=_validated_token_count(raw_usage.get("cached_tokens")),
    )
    if usage.cached_tokens is not None and (
        usage.input_tokens is None or usage.cached_tokens > usage.input_tokens
    ):
        raise DecisionProviderError("Decision response cached_tokens exceeds input_tokens.")
    return usage


def _sanitize_request_id(headers: httpx.Headers) -> str | None:
    req_id = headers.get("x-request-id") or headers.get("apim-request-id")
    if not req_id:
        return None
    if len(req_id) > 200 or not req_id.isascii() or any(ord(ch) < 32 for ch in req_id):
        return None
    return req_id


def bound_state_json(state_obj: dict[str, Any], *, max_chars: int = MAX_STATE_CHARS) -> str:
    """Serialize state JSON within Decision 1.1's 32,768-char bound without dropping goals/rubric."""
    serialized = json.dumps(state_obj, ensure_ascii=False)
    if len(serialized) <= max_chars:
        return serialized

    trimmed = dict(state_obj)
    candidate = trimmed.get("candidate_output")
    if candidate is not None:
        # Preserve goals, rubric, and addendums while bounding large draft bodies cleanly.
        overhead = len(json.dumps({**trimmed, "candidate_output": ""}, ensure_ascii=False))
        budget = max(512, max_chars - overhead - 64)
        cand_json = json.dumps(candidate, ensure_ascii=False)
        if len(cand_json) > budget:
            trimmed["candidate_output"] = {
                "_truncated": True,
                "excerpt": cand_json[:budget],
            }
            serialized = json.dumps(trimmed, ensure_ascii=False)

    if len(serialized) > max_chars:
        return serialized[:max_chars]
    return serialized


def parse_systemone_response(
    body: Any,
    *,
    expected_questions: dict[str, dict[str, Any]],
    allowed_models: tuple[str, ...] = DECISION_FAMILY_MODELS,
    request_id: str | None = None,
    latency_ms: int = 0,
) -> SystemOneResponse:
    """Strictly validate and parse a Microsoft Decision 1.1 SystemOne response."""
    if not isinstance(body, dict):
        raise DecisionProviderError("Malformed Decision response: expected JSON object.")
    if "refusal" in body or "error" in body:
        raise DecisionProviderError("Decision provider refused or errored on request.")

    allowed_top = {"model", "model_version", "answers", "usage"}
    if set(body) - allowed_top:
        raise DecisionProviderError("Decision response contains unsupported top-level fields.")

    model = body.get("model")
    if not isinstance(model, str) or not model.strip():
        raise DecisionProviderError("Decision response missing valid model name.")
    allowed_lower = {m.strip().lower() for m in allowed_models if m and m.strip()}
    if model.strip().lower() not in allowed_lower:
        raise DecisionProviderError(f"Unexpected Decision response model {model!r}.")

    model_version = body.get("model_version")
    if model_version is not None and (not isinstance(model_version, str) or not model_version.strip()):
        raise DecisionProviderError("Decision response contains invalid model_version.")

    usage = _parse_usage(body.get("usage"))

    raw_answers = body.get("answers")
    if not isinstance(raw_answers, dict) or set(raw_answers) != set(expected_questions):
        raise DecisionProviderError("Decision response answers do not match requested question IDs.")

    parsed_answers: dict[str, ChoiceAnswer] = {}
    for q_id, q_spec in expected_questions.items():
        ans = raw_answers[q_id]
        if not isinstance(ans, dict) or "refusal" in ans:
            raise DecisionProviderError(f"Decision answer {q_id!r} malformed or refused.")
        if set(ans) != {"type", "choice", "confidence", "probabilities"}:
            raise DecisionProviderError(f"Decision answer {q_id!r} missing required choice fields.")
        if ans["type"] != "choice":
            raise DecisionProviderError(f"Decision answer {q_id!r} expected type='choice'.")

        expected_options = set((q_spec.get("criteria") or {}).keys())
        choice = ans["choice"]
        if not isinstance(choice, str) or choice not in expected_options:
            raise DecisionProviderError(f"Decision answer {q_id!r} returned invalid choice {choice!r}.")

        raw_probs = ans["probabilities"]
        if not isinstance(raw_probs, dict) or set(raw_probs) != expected_options:
            raise DecisionProviderError(f"Decision answer {q_id!r} probabilities do not match criteria keys.")
        probs = {opt: _validated_unit_float(raw_probs[opt]) for opt in expected_options}
        if not math.isclose(sum(probs.values()), 1.0, rel_tol=0.0, abs_tol=1e-6):
            raise DecisionProviderError(f"Decision answer {q_id!r} probabilities do not sum to 1.0.")
        if not math.isclose(probs[choice], max(probs.values()), rel_tol=0.0, abs_tol=1e-9):
            raise DecisionProviderError(
                f"Decision answer {q_id!r} choice does not match maximum probability."
            )

        confidence = _validated_unit_float(ans["confidence"])
        parsed_answers[q_id] = ChoiceAnswer(
            choice=choice,
            confidence=round(confidence, 4),
            probabilities={opt: round(val, 6) for opt, val in probs.items()},
        )

    return SystemOneResponse(
        model=model,
        model_version=model_version,
        answers=parsed_answers,
        usage=usage,
        request_id=request_id,
        latency_ms=latency_ms,
        raw_questions=tuple(expected_questions.keys()),
    )


class SystemOneDecisionClient:
    """Async Entra-authenticated client for Microsoft Decision 1.1 SystemOne."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        token_provider: TokenProvider | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._token_provider = token_provider
        self._credential: Any | None = None
        self._http_client: httpx.AsyncClient | None = None

    @property
    def model_name(self) -> str:
        return self._settings.decision_model_name

    @property
    def endpoint_url(self) -> str:
        base = self._settings.foundry_services_endpoint.rstrip("/")
        if not base:
            raise ValueError(
                "OUTSIDE_IN_FOUNDRY_SERVICES_ENDPOINT is required for Microsoft Decision 1.1 SystemOne."
            )
        return f"{base}{SYSTEMONE_PATH}"

    def build_request_payload(
        self,
        *,
        state: dict[str, Any] | str,
        questions: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        """Build the exact Microsoft Decision 1.1 SystemOne JSON request payload."""
        state_str = state if isinstance(state, str) else bound_state_json(state)
        if not state_str or len(state_str) > MAX_STATE_CHARS:
            raise DecisionProviderError(f"Decision state must be between 1 and {MAX_STATE_CHARS} characters.")
        return {
            "model": self._settings.decision_deployment,
            "state": state_str,
            "questions": questions,
        }

    async def _acquire_token(self) -> str:
        if self._token_provider is not None:
            return await self._token_provider(COGNITIVE_SERVICES_SCOPE)
        if self._credential is None:
            self._credential = get_entra_credential(self._settings)
        return await get_bearer_token(
            self._settings,
            COGNITIVE_SERVICES_SCOPE,
            credential=self._credential,
        )

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None:
            self._http_client = create_http_client(
                timeout=60.0,
                follow_redirects=False,
                transport=self._transport,
            )
        return self._http_client

    async def _send_systemone_request(
        self,
        *,
        state: dict[str, Any] | str,
        questions: dict[str, dict[str, Any]],
    ) -> SystemOneResponse:
        """Execute the low-level SystemOne HTTP POST and validate the response envelope."""
        payload = self.build_request_payload(state=state, questions=questions)
        token = await self._acquire_token()
        client = self._get_http_client()
        started = time.perf_counter()

        try:
            async with client.stream(
                "POST",
                self.endpoint_url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json=payload,
            ) as response:
                if response.status_code == 429:
                    raise DecisionBackpressure(retry_after_seconds(response.headers.get("Retry-After")))
                if response.status_code != 200:
                    raise DecisionProviderError(
                        f"Microsoft Decision 1.1 returned HTTP {response.status_code}."
                    )

                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content.extend(chunk)
                    if len(content) > MAX_RESPONSE_BYTES:
                        raise DecisionProviderError("Microsoft Decision 1.1 response exceeded 1 MiB limit.")

                request_id = _sanitize_request_id(response.headers)
        except DecisionProviderError:
            raise
        except httpx.TimeoutException:
            raise DecisionProviderError("Microsoft Decision 1.1 request timed out.") from None
        except httpx.HTTPError:
            raise DecisionProviderError("Microsoft Decision 1.1 transport failure.") from None

        try:
            decoded = strict_parse_json(bytes(content))
        except (ValueError, UnicodeError):
            raise DecisionProviderError("Microsoft Decision 1.1 returned malformed JSON.") from None

        allowed = (
            *DECISION_FAMILY_MODELS,
            self._settings.decision_model_name,
            self._settings.decision_deployment,
        )
        return parse_systemone_response(
            decoded,
            expected_questions=questions,
            allowed_models=allowed,
            request_id=request_id,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    @staticmethod
    def _record_decision_span_attributes(span: Any, result: SystemOneResponse) -> None:
        set_span_attributes(
            span,
            {
                "gen_ai.response.model": result.model,
                "gen_ai.usage.input_tokens": result.usage.input_tokens,
                "gen_ai.usage.output_tokens": result.usage.output_tokens,
                "outside_in.decision.request_id": result.request_id,
                "outside_in.decision.latency_ms": result.latency_ms,
                "outside_in.decision.choices": json.dumps(
                    {q_id: ans.choice for q_id, ans in result.answers.items()},
                    sort_keys=True,
                ),
            },
        )

    async def ask_choices(
        self,
        *,
        state: dict[str, Any] | str,
        questions: dict[str, dict[str, Any]],
    ) -> SystemOneResponse:
        """Send a SystemOne choice evaluation request and validate the calibrated response."""
        model_name = self._settings.decision_model_name
        with start_genai_span(
            f"chat {model_name}",
            operation_name="chat",
            system="az.ai.foundry",
            model=model_name,
            outside_in_decision_op="ask_choices",
            **{
                "outside_in.decision.questions_count": len(questions),
                "outside_in.decision.questions": ",".join(sorted(questions.keys())),
            },
        ) as span:
            result = await self._send_systemone_request(state=state, questions=questions)
            self._record_decision_span_attributes(span, result)
            return result

    async def score_importance(
        self,
        *,
        title: str,
        two_sentences: str,
        two_paragraphs: str,
        industry_focus: str,
        goals: list[str],
    ) -> tuple[int, int, float]:
        """Score breadth of impact (1-100), novelty (1-100), and weighted importance via Decision 1.1."""
        scoring_questions = {
            "high_breadth": {
                "type": "choice",
                "instructions": (
                    f"Does this {industry_focus} development impact a broad cross-section of carriers, "
                    "regulators, capital markets, or lines of business?"
                ),
                "criteria": {
                    "yes": "Industry-wide or multi-line impact across pricing, regulation, capital, or operations.",
                    "no": "Narrow single-company or localized event with limited broader impact.",
                },
            },
            "high_novelty": {
                "type": "choice",
                "instructions": (
                    "Does this item introduce a genuinely new regulatory shift, technical breakthrough, "
                    "or emerging risk signal?"
                ),
                "criteria": {
                    "yes": "Substantially new development, data point, or methodology.",
                    "no": "Routine incremental recap of already well-known trends.",
                },
            },
        }
        model_name = self._settings.decision_model_name
        with start_genai_span(
            f"chat {model_name}",
            operation_name="chat",
            system="az.ai.foundry",
            model=model_name,
            outside_in_decision_op="score_importance",
            **{
                "outside_in.decision.questions_count": len(scoring_questions),
                "outside_in.decision.questions": ",".join(sorted(scoring_questions.keys())),
            },
        ) as span:
            response = await self._send_systemone_request(
                state={
                    "industry_focus": industry_focus,
                    "goals": goals,
                    "candidate_output": {
                        "title": title,
                        "two_sentences": two_sentences,
                        "two_paragraphs": two_paragraphs,
                    },
                },
                questions=scoring_questions,
            )
            breadth_prob = response.answers["high_breadth"].probabilities["yes"]
            novelty_prob = response.answers["high_novelty"].probabilities["yes"]
            breadth = max(1, min(100, int(round(breadth_prob * 100))))
            novelty = max(1, min(100, int(round(novelty_prob * 100))))
            importance = round(0.6 * breadth + 0.4 * novelty, 1)
            self._record_decision_span_attributes(span, response)
            set_span_attributes(
                span,
                {
                    "outside_in.decision.breadth": breadth,
                    "outside_in.decision.novelty": novelty,
                    "outside_in.decision.importance": importance,
                },
            )
            return breadth, novelty, importance

    async def close(self) -> None:
        if self._http_client is not None:
            await self._http_client.aclose()
        if self._credential is not None and hasattr(self._credential, "close"):
            await self._credential.close()
        self._http_client = None
        self._credential = None
