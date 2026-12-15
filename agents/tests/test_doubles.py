"""Isolated test doubles for Microsoft Foundry LLMs (MAF ChatClient) and Decision 1.1 SystemOne.

These doubles live strictly inside `tests/` — ZERO stub/mock code exists in `src/`.
`ToolDrivenFakeChatClient` implements MAF's real `FunctionInvocationLayer + BaseChatClient`
so every test exercises REAL `agent_framework.Agent`, REAL `@tool` `FunctionTool`
execution, REAL disk storage reads/writes, and REAL `WorkflowBuilder` conditional loops!
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from agent_framework import BaseChatClient, ChatResponse, Content, FunctionInvocationLayer, Message

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.foundry_tts import FoundryTTSClient, generate_silent_mp3_frames
from outside_in_agents.helpers.models import (
    AddendumRule,
    CrawlItem,
    EvaluationCheck,
    EvaluationResult,
    GoalConfig,
    ResearchArticle,
    SiteRecord,
    SourceRef,
)
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.helpers.web_crawler import assess_candidate_quality
from outside_in_agents.helpers.web_search_client import WebSearchClient

_PATH_RE = re.compile(r"read_storage_artifact\(path='([^']+)'\)")
_DRAFT_PATH_RE = re.compile(r"write_storage_artifact\(path='([^']+)'")


def make_responses_web_search_payload(
    *,
    output_text: str,
    url_citations: list[dict[str, str]] | None = None,
    consulted_sources: list[str] | None = None,
    search_queries: list[str] | None = None,
    num_requests: int = 2,
    input_tokens: int = 850,
    output_tokens: int = 320,
    reasoning_tokens: int = 180,
) -> dict[str, Any]:
    """Build a wire-accurate Foundry Responses API `web_search` payload with annotations & telemetry."""
    citations = list(url_citations or [])
    sources = list(consulted_sources or [c["url"] for c in citations if c.get("url")])
    queries = list(search_queries or ["insurance regulatory underwriting developments"])
    annotations = [
        {
            "type": "url_citation",
            "url": cit["url"],
            "title": cit.get("title", ""),
        }
        for cit in citations
        if cit.get("url")
    ]
    return {
        "id": "resp-fake-001",
        "model": "gpt-6.2-sol",
        "output": [
            {
                "type": "web_search_call",
                "status": "completed",
                "action": {
                    "type": "search",
                    "queries": queries,
                    "sources": [{"url": src} for src in sources],
                },
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {
                        "type": "output_text",
                        "text": output_text,
                        "annotations": annotations,
                    }
                ],
            },
        ],
        "output_text": output_text,
        "tool_usage": {
            "web_search": {
                "num_requests": num_requests,
            }
        },
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "output_tokens_details": {
                "reasoning_tokens": reasoning_tokens,
            },
        },
    }


class _FakeResponsesNamespace:
    def __init__(self, owner: FakeResponsesClient) -> None:
        self._owner = owner

    async def create(self, **kwargs: Any) -> dict[str, Any]:
        return await self._owner._handle_create(kwargs)


class FakeResponsesClient:
    """Reusable test double simulating Foundry Responses API `client.responses.create(...)`."""

    def __init__(
        self,
        *,
        handler: Callable[[dict[str, Any], int], dict[str, Any]] | None = None,
        responses: list[dict[str, Any]] | None = None,
    ) -> None:
        self._handler = handler
        self._responses = list(responses or [])
        self.calls: list[dict[str, Any]] = []
        self.responses = _FakeResponsesNamespace(self)

    @property
    def allowed_domains_calls(self) -> list[list[str] | None]:
        """Extract `filters.allowed_domains` (or None for unrestricted calls) for each call."""
        extracted: list[list[str] | None] = []
        for call in self.calls:
            tools = call.get("tools") or []
            ws_tool = next(
                (t for t in tools if isinstance(t, dict) and t.get("type") == "web_search"),
                None,
            )
            filters = ws_tool.get("filters") if isinstance(ws_tool, dict) else None
            if isinstance(filters, dict) and "allowed_domains" in filters:
                extracted.append(list(filters["allowed_domains"]))
            else:
                extracted.append(None)
        return extracted

    async def _handle_create(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        call_index = len(self.calls)
        self.calls.append(dict(kwargs))
        if self._handler is not None:
            return self._handler(kwargs, call_index)
        if self._responses:
            idx = min(call_index, len(self._responses) - 1)
            return self._responses[idx]
        return make_responses_web_search_payload(
            output_text='No new developments found.\n```json\n{"evidence": []}\n```',
            url_citations=[],
            consulted_sources=[],
            num_requests=1,
        )

    async def close(self) -> None:
        return None


def make_test_web_search_client(
    settings: Settings,
    *,
    handler: Callable[[dict[str, Any], int], dict[str, Any]] | None = None,
    responses: list[dict[str, Any]] | None = None,
) -> tuple[WebSearchClient, FakeResponsesClient]:
    """Build a real `WebSearchClient` backed by `FakeResponsesClient`."""
    fake = FakeResponsesClient(handler=handler, responses=responses)
    return WebSearchClient(settings, responses_client=fake), fake


def make_systemone_choice_response(
    answers: dict[str, tuple[str, float] | tuple[str, dict[str, float]]],
    *,
    model: str = "microsoft-decision-1.1",
    model_version: str | None = "1.1",
    input_tokens: int = 128,
    output_tokens: int = 4,
) -> dict[str, Any]:
    """Build a wire-accurate Microsoft Decision 1.1 SystemOne JSON response."""
    body: dict[str, Any] = {
        "model": model,
        "answers": {},
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        },
    }
    if model_version is not None:
        body["model_version"] = model_version
    for q_id, (choice, prob_spec) in answers.items():
        if isinstance(prob_spec, dict):
            raw = {opt: max(0.0, min(1.0, float(val))) for opt, val in prob_spec.items()}
            total = sum(raw.values())
            if total <= 0.0:
                raise ValueError(f"Probabilities for {q_id!r} must sum to a positive value.")
            probs = {opt: round(val / total, 6) for opt, val in raw.items()}
            other_sum = sum(val for opt, val in probs.items() if opt != choice)
            probs[choice] = round(1.0 - other_sum, 6)
            sorted_vals = sorted(probs.values(), reverse=True)
            confidence = round(
                (sorted_vals[0] - sorted_vals[1]) if len(sorted_vals) >= 2 else sorted_vals[0],
                6,
            )
        else:
            p_yes_clamped = max(0.0, min(1.0, float(prob_spec)))
            p_no = round(1.0 - p_yes_clamped, 6)
            p_yes_clean = round(1.0 - p_no, 6)
            confidence = round(abs(p_yes_clean - p_no), 6)
            probs = {"yes": p_yes_clean, "no": p_no}
        body["answers"][q_id] = {
            "type": "choice",
            "choice": choice,
            "confidence": max(0.0, min(1.0, confidence)),
            "probabilities": probs,
        }
    return body


def make_decision_client(
    settings: Settings,
    handler: Callable[[dict[str, Any], httpx.Request], httpx.Response] | None = None,
    *,
    always_pass: bool = True,
    pass_on_attempt: int | None = None,
    recorded_requests: list[dict[str, Any]] | None = None,
) -> SystemOneDecisionClient:
    """Create a real `SystemOneDecisionClient` wired to an `httpx.MockTransport`."""

    async def _fake_token(_scope: str) -> str:
        return "synthetic-test-entra-token"

    def _default_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if recorded_requests is not None:
            recorded_requests.append(
                {
                    "method": request.method,
                    "url": str(request.url),
                    "headers": dict(request.headers),
                    "body": body,
                }
            )
        if handler is not None:
            return handler(body, request)

        questions = body["questions"]
        if "high_breadth" in questions and "high_novelty" in questions:
            return httpx.Response(
                200,
                headers={"x-request-id": "req-score-001"},
                json=make_systemone_choice_response(
                    {"high_breadth": ("yes", 0.88), "high_novelty": ("yes", 0.82)}
                ),
            )

        state = json.loads(body["state"])
        if {"goal_relevant", "ai_slop_risk", "plagiarism_risk"}.issubset(questions):
            cand = state.get("candidate_page") or {}
            cand_text = str(cand.get("text") or "")
            excerpts = [str(e) for e in (state.get("existing_corpus_excerpts") or [])]
            overlap = float(state.get("deterministic_overlap_ratio") or 0.0)
            goal_cfg = (
                GoalConfig(
                    owner_name=str(state.get("owner_name") or "Owner"),
                    industry_focus=str(state.get("industry_focus") or "Insurance Industry"),
                    goals=[str(g) for g in (state.get("goals") or [])],
                    language=str(state.get("language") or "en"),
                )
                if state.get("industry_focus")
                else None
            )
            baseline = assess_candidate_quality(cand_text, excerpts, goals=goal_cfg)
            slop_choice = baseline.ai_slop_risk
            plag_choice = baseline.plagiarism_risk
            if overlap >= 0.45:
                plag_choice = "high"
            elif overlap >= 0.22 and plag_choice == "low":
                plag_choice = "medium"

            if slop_choice == "high" or plag_choice == "high":
                rel_choice = "no"
                p_rel = 0.14
            elif baseline.goal_relevance_score >= 55:
                rel_choice = "yes"
                p_rel = max(0.84, min(0.95, baseline.goal_relevance_score / 100.0))
            else:
                rel_choice = "no"
                p_rel = max(0.10, min(0.42, baseline.goal_relevance_score / 100.0))

            risk_probs: dict[str, dict[str, float]] = {
                "low": {"low": 0.90, "medium": 0.07, "high": 0.03},
                "medium": {"low": 0.14, "medium": 0.74, "high": 0.12},
                "high": {"low": 0.03, "medium": 0.08, "high": 0.89},
            }
            return httpx.Response(
                200,
                headers={"x-request-id": "req-candidate-quality-001"},
                json=make_systemone_choice_response(
                    {
                        "goal_relevant": (rel_choice, p_rel),
                        "ai_slop_risk": (slop_choice, risk_probs[slop_choice]),
                        "plagiarism_risk": (plag_choice, risk_probs[plag_choice]),
                    }
                ),
            )

        attempt = int(state.get("attempt", 1))
        should_pass = always_pass if pass_on_attempt is None else (attempt >= pass_on_attempt)
        choice = "yes" if should_pass else "no"
        p_yes = 0.96 if should_pass else 0.12
        return httpx.Response(
            200,
            headers={"x-request-id": f"req-eval-attempt-{attempt}"},
            json=make_systemone_choice_response({q_id: (choice, p_yes) for q_id in questions}),
        )

    return SystemOneDecisionClient(
        settings,
        transport=httpx.MockTransport(_default_handler),
        token_provider=_fake_token,
    )


class ToolDrivenFakeChatClient(FunctionInvocationLayer, BaseChatClient):
    """MAF chat client double that issues REAL `@tool` function calls before writing drafts."""

    def __init__(
        self,
        *,
        custom_draft_builder: Callable[[str, dict[str, Any], int], dict[str, Any]] | None = None,
    ) -> None:
        super().__init__()
        self._custom_draft_builder = custom_draft_builder
        self.tool_calls_made: list[tuple[str, dict[str, Any]]] = []
        self.prompts_seen: list[str] = []

    def _inner_get_response(self, *, messages: Any, stream: bool, options: Any, **kwargs: Any) -> Any:
        async def _respond() -> ChatResponse:
            user_prompt = ""
            system_text = str((options or {}).get("instructions") or "")
            for msg in messages:
                role = str(getattr(msg, "role", "")).lower()
                text = getattr(msg, "text", "") or ""
                if "system" in role:
                    system_text += "\n" + text
                elif "user" in role and not user_prompt:
                    user_prompt = text

            # Collect any tool outputs already returned in this agent turn.
            tool_results: dict[str, Any] = {}
            called_names: list[str] = []
            for msg in messages:
                for content in getattr(msg, "contents", []) or []:
                    c_type = getattr(content, "type", "")
                    if c_type == "function_call":
                        called_names.append(getattr(content, "name", ""))
                    elif c_type == "function_result":
                        call_id = getattr(content, "call_id", "")
                        raw_res = getattr(content, "result", "")
                        if isinstance(raw_res, list) and raw_res:
                            raw_res = getattr(raw_res[0], "text", str(raw_res[0]))
                        try:
                            tool_results[call_id] = (
                                json.loads(raw_res) if isinstance(raw_res, str) else raw_res
                            )
                        except Exception:
                            tool_results[call_id] = raw_res

            input_match = _PATH_RE.search(user_prompt)
            draft_match = _DRAFT_PATH_RE.search(user_prompt)
            input_path = input_match.group(1) if input_match else ""
            draft_path = draft_match.group(1) if draft_match else ""
            attempt_match = re.search(r"attempt (\d+)", user_prompt)
            attempt = int(attempt_match.group(1)) if attempt_match else 1

            # Direct reasoning turn for Eval Trend Instruction Refiner (no artifact handoff paths).
            if "Eval Trend Instruction Refiner" in system_text:
                self.prompts_seen.append(user_prompt)
                if self._custom_draft_builder is not None:
                    proposal = self._custom_draft_builder(
                        system_text,
                        {"prompt": user_prompt},
                        attempt,
                    )
                else:
                    theme_match = re.search(r"Recurring evaluation theme:\s*([^\n]+)", user_prompt)
                    agent_match = re.search(r"Target agent:\s*([^\n]+)", user_prompt)
                    theme = (theme_match.group(1).strip() if theme_match else "format_match").replace(
                        "_", " "
                    )
                    target_agent = (agent_match.group(1).strip() if agent_match else "agent").replace(
                        "_", " "
                    )
                    proposal = {
                        "rule_text": (
                            f"Before finalizing output, explicitly verify and satisfy {theme} requirements "
                            "using grounded storage evidence and clear structure."
                        ),
                        "rationale": (
                            f"Decision-1.1 repeatedly flagged {theme} across recent {target_agent} runs; "
                            "adding an explicit pre-submission rule resolves the recurring gap."
                        ),
                        "user_summary": (
                            f"Refined {target_agent} live instructions to address recurring '{theme}' "
                            "evaluation feedback."
                        ),
                        "replaces_addendum_id": None,
                    }
                return ChatResponse(
                    messages=[Message("assistant", [json.dumps(proposal, ensure_ascii=False)])]
                )

            # Step 1: Call storage read tools so agent genuinely reads from disk.
            if "read_storage_artifact" not in called_names and input_path:
                self.prompts_seen.append(user_prompt)
                calls = [
                    Content.from_function_call(call_id="c-goals", name="read_goals", arguments={}),
                    Content.from_function_call(
                        call_id="c-input", name="read_storage_artifact", arguments={"path": input_path}
                    ),
                ]
                for c in calls:
                    self.tool_calls_made.append((c.name, dict(c.arguments or {})))
                return ChatResponse(messages=[Message("assistant", calls)])

            context = tool_results.get("c-input") if isinstance(tool_results.get("c-input"), dict) else {}

            # Step 2 (Research Author Cluster / Development / Legacy Crawl): Read evidence/crawls & search Foundry IQ!
            is_cluster = "Research Author Clustering Agent" in system_text
            is_research = "Research Author Agent" in system_text
            if (
                (is_research or is_cluster)
                and not context.get("no_new_items")
                and "search_foundry_iq_related_articles" not in called_names
            ):
                calls = []
                if context.get("mode") == "development" and context.get("evidence_ids"):
                    calls.append(
                        Content.from_function_call(
                            call_id="c-evidence",
                            name="read_evidence_records",
                            arguments={
                                "evidence_ids_json": json.dumps(context["evidence_ids"], ensure_ascii=False)
                            },
                        )
                    )
                else:
                    for idx, ref in enumerate(context.get("crawl_refs") or []):
                        calls.append(
                            Content.from_function_call(
                                call_id=f"c-crawl-{idx}",
                                name="read_crawled_item",
                                arguments={"site_id": ref["site_id"], "item_id": ref["item_id"]},
                            )
                        )
                calls.append(
                    Content.from_function_call(
                        call_id="c-fiq",
                        name="search_foundry_iq_related_articles",
                        arguments={
                            "query": str(context.get("query_hint") or "insurance underwriting"),
                            "top": 4,
                        },
                    )
                )
                for c in calls:
                    self.tool_calls_made.append((c.name, dict(c.arguments or {})))
                return ChatResponse(messages=[Message("assistant", calls)])

            # Step 2b (Podcast Producer): Read every stocked ResearchArticle (and evidence when present) via tool!
            is_podcast = "Weekly Podcast Producer Agent" in system_text
            if is_podcast and not context.get("no_stories") and "read_research_article" not in called_names:
                calls = [
                    Content.from_function_call(
                        call_id=f"c-article-{idx}",
                        name="read_research_article",
                        arguments={"article_id": ref["article_id"]},
                    )
                    for idx, ref in enumerate(context.get("story_refs") or [])
                ]
                if context.get("has_evidence") and context.get("evidence_ids"):
                    calls.append(
                        Content.from_function_call(
                            call_id="c-evidence",
                            name="read_evidence_records",
                            arguments={
                                "evidence_ids_json": json.dumps(context["evidence_ids"], ensure_ascii=False)
                            },
                        )
                    )
                if calls:
                    for c in calls:
                        self.tool_calls_made.append((c.name, dict(c.arguments or {})))
                    return ChatResponse(messages=[Message("assistant", calls)])

            # Step 3: Build domain draft and write it to disk via `write_storage_artifact` tool!
            if "write_storage_artifact" not in called_names and draft_path:
                crawl_docs = [
                    val
                    for key, val in sorted(tool_results.items())
                    if key.startswith("c-crawl-") and isinstance(val, dict)
                ]
                article_docs = [
                    val
                    for key, val in sorted(tool_results.items())
                    if key.startswith("c-article-") and isinstance(val, dict)
                ]
                evidence_docs = (
                    tool_results.get("c-evidence") if isinstance(tool_results.get("c-evidence"), list) else []
                )
                fiq_hits = tool_results.get("c-fiq") if isinstance(tool_results.get("c-fiq"), list) else []
                goals = tool_results.get("c-goals") if isinstance(tool_results.get("c-goals"), dict) else {}

                if self._custom_draft_builder is not None:
                    draft_obj = self._custom_draft_builder(
                        system_text,
                        {
                            "context": context,
                            "crawl_docs": crawl_docs,
                            "article_docs": article_docs,
                            "evidence_docs": evidence_docs,
                            "fiq_hits": fiq_hits,
                            "goals": goals,
                            "prompt": user_prompt,
                        },
                        attempt,
                    )
                else:
                    draft_obj = _build_default_draft(
                        system_text,
                        context,
                        crawl_docs,
                        fiq_hits,
                        goals,
                        article_docs=article_docs,
                        evidence_docs=evidence_docs,
                    )

                call = Content.from_function_call(
                    call_id="c-write",
                    name="write_storage_artifact",
                    arguments={"path": draft_path, "payload_json": json.dumps(draft_obj, ensure_ascii=False)},
                )
                self.tool_calls_made.append((call.name, {"path": draft_path}))
                return ChatResponse(messages=[Message("assistant", [call])])

            return ChatResponse(messages=[Message("assistant", [json.dumps({"saved": draft_path})])])

        return _respond()


def _build_default_draft(
    system_text: str,
    context: dict[str, Any],
    crawl_docs: list[dict[str, Any]],
    fiq_hits: list[dict[str, Any]],
    goals: dict[str, Any],
    *,
    article_docs: list[dict[str, Any]] | None = None,
    evidence_docs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    industry = str(goals.get("industry_focus") or "Insurance Industry")

    if "Weekly Podcast Producer Agent" in system_text:
        if context.get("no_stories"):
            return {
                "no_stories": True,
                "summary": "No Top Stories are currently available in storage for this week's podcast.",
                "used_internet": False,
            }
        listener = str(context.get("listener_name") or "friend")
        voice = context.get("voice") if isinstance(context.get("voice"), dict) else {}
        voice_name = str(voice.get("voice_name") or "Andrew")
        recent = list(context.get("recent_greetings") or [])
        templates = [
            f"Hi {listener}, this is {voice_name}, bringing you the best {industry.lower()} stories of the week.",
            f"Welcome back {listener}! I'm {voice_name}, ready to walk you through this week's top {industry.lower()} briefings.",
            f"Good to have you here, {listener} — {voice_name} checking in with the standout {industry.lower()} developments from the past week.",
            f"Hello {listener}, {voice_name} here with your curated Outside-in Insights weekly audio roundup.",
            f"Hey {listener}, it's {voice_name} on the mic, unpacking the biggest {industry.lower()} moves of the week.",
            f"Warm greetings, {listener} — I'm {voice_name}, guiding you through this week's essential research highlights.",
        ]
        greeting = next(
            (t for t in templates if t not in recent),
            f"{templates[len(recent) % len(templates)]} Edition {len(recent) + 1}.",
        )
        docs_by_id = {
            str(d.get("id")): d for d in (article_docs or []) if isinstance(d, dict) and d.get("id")
        }
        segments = []
        for idx, ref in enumerate(context.get("story_refs") or [], start=1):
            art_id = str(ref["article_id"])
            doc = docs_by_id.get(art_id) or {}
            lead_summary = str(doc.get("two_sentences") or ref.get("title") or "")
            segments.append(
                {
                    "article_id": art_id,
                    "title": str(ref.get("title") or doc.get("title") or art_id),
                    "script_text": (
                        f"Story number {idx}: {ref['title']}. {lead_summary} "
                        f"For {industry.lower()} leaders, this underscores why underwriting discipline and clear risk signals matter right now."
                    ),
                }
            )
        week_label = str(context.get("week_label") or "Weekly Edition")
        podcast_draft: dict[str, Any] = {
            "no_stories": False,
            "title": f"Outside-in Insights Weekly — {week_label}",
            "summary": f"{voice_name} reviews {len(segments)} top {industry.lower()} stories for {listener}.",
            "greeting_text": greeting,
            "story_segments": segments,
            "closing_text": (
                f"Thanks for tuning in, {listener}. This has been {voice_name} with Outside-in Insights — "
                "have a great week ahead, and see you next week!"
            ),
            "used_internet": False,
        }
        if context.get("has_evidence") and evidence_docs:
            ev_list = [e for e in evidence_docs if isinstance(e, dict) and e.get("id")]
            if ev_list:
                sent_1 = (
                    f"Across this week's reporting, {ev_list[0].get('claim', 'insurers are tightening underwriting controls')}."
                ).replace("..", ".")
                ev_2 = ev_list[1] if len(ev_list) > 1 else ev_list[0]
                sent_2 = (
                    f"Watch closely as {ev_2.get('claim', 'regulatory and reinsurance standards continue shifting across renewals')}."
                ).replace("..", ".")
                podcast_draft["trends_to_watch"] = {
                    "title": "Trends to Watch",
                    "transition_in": "Before we wrap up, let's look ahead with this week's Trends to Watch.",
                    "spoken_script": f"{sent_1} {sent_2}",
                    "claims": [
                        {
                            "sentence": sent_1,
                            "evidence_ids": [str(ev_list[0]["id"])],
                            "section": "trends_to_watch",
                        },
                        {
                            "sentence": sent_2,
                            "evidence_ids": [str(ev_2["id"])],
                            "section": "trends_to_watch",
                        },
                    ],
                }
        return podcast_draft

    if "News Scout Agent" in system_text:
        items = list(context.get("captured_items") or [])
        return {
            "summary": (
                f"News Scout polled {context.get('sites_checked', 0)} trusted {industry} site(s), "
                f"captured {len(items)} new item(s), skipped {len(context.get('skipped_paused') or [])} paused site(s), "
                f"and logged {len(context.get('errors') or [])} connectivity error(s)."
            ),
            "captured_items": items,
            "errors": list(context.get("errors") or []),
            "newly_paused_site_ids": list(context.get("newly_paused_site_ids") or []),
        }

    if "Trusted Source Scout Agent" in system_text:
        inspected = list(context.get("inspected_candidates") or [])
        rejected = list(context.get("rejected_candidates") or [])
        return {
            "summary": (
                f"Trusted Source Scout evaluated {context.get('candidates_evaluated', 0)} candidate domain(s) "
                f"for {industry}, recommending {len(inspected)} authoritative source(s) and rejecting {len(rejected)}."
            ),
            "suggestions": inspected,
            "rejected": rejected,
        }

    if "Feedback Provider Agent" in system_text:
        guard = dict(context.get("guardrail") or {})
        allowed = bool(guard.get("allowed", False))
        status = str(guard.get("status") or ("included" if allowed else "error"))
        routed = list(guard.get("routed_agents") or ["research_author"])
        if allowed:
            assessment = (
                f"Your feedback has been accepted and stored as an active addendum for {', '.join(routed)} "
                f"without conflicting with existing instructions or core {industry} goals. Future runs will "
                "load this guidance from durable storage and verify compliance through Microsoft Decision 1.1."
            )
            return {
                "included": True,
                "status": "included",
                "routed_agents": routed,
                "assessment_paragraph": assessment,
                "addendum_summary": str(guard.get("normalized_rule_text") or "")[:220],
                "rule_text": guard.get("normalized_rule_text"),
                "error_message": None,
            }
        assessment = (
            f"This feedback was not added ({status}) because {guard.get('error_message') or 'it failed guardrail checks'}. "
            f"Protecting core {industry} goals and preventing conflicting or duplicate instructions keeps agent outputs consistent."
        )
        return {
            "included": False,
            "status": status,
            "routed_agents": routed,
            "assessment_paragraph": assessment,
            "addendum_summary": None,
            "rule_text": None,
            "error_message": guard.get("error_message"),
        }

    if "Research Author Clustering Agent" in system_text:
        ev_records = list(context.get("evidence_records") or [])
        existing_devs = list(context.get("existing_developments") or [])
        grouped: dict[str, dict[str, Any]] = {}
        top_parent = fiq_hits[0] if fiq_hits else None

        for ev in ev_records:
            hint = str(ev.get("development_hint") or ev.get("title") or "Insurance Development").strip()
            hint_lower = " ".join(hint.lower().split())
            matched_dev = next(
                (
                    d
                    for d in existing_devs
                    if hint_lower
                    and (
                        hint_lower == " ".join(str(d.get("title") or "").lower().split())
                        or hint_lower in " ".join(str(d.get("title") or "").lower().split())
                        or " ".join(str(d.get("title") or "").lower().split()) in hint_lower
                    )
                ),
                None,
            )
            key = f"existing:{matched_dev['id']}" if matched_dev else f"new:{hint_lower}"
            if key not in grouped:
                grouped[key] = {
                    "existing_development_id": matched_dev["id"] if matched_dev else None,
                    "title": matched_dev["title"] if matched_dev else hint,
                    "summary_hint": (
                        matched_dev.get("summary_hint") if matched_dev else str(ev.get("claim") or "")
                    ),
                    "evidence_ids": [],
                    "story_parent_id": None,
                    "story_parent_title": str(top_parent["title"]) if top_parent else None,
                    "story_parent_article_id": str(top_parent["id"]) if top_parent else None,
                }
            grouped[key]["evidence_ids"].append(str(ev["id"]))
        return {"clusters": list(grouped.values()), "used_internet": False}

    # Research Author — Development drafting mode with explicit claim-level citations.
    if context.get("mode") == "development":
        ev_list = [e for e in (evidence_docs or []) if isinstance(e, dict) and e.get("id")]
        ev_ids = [str(e["id"]) for e in ev_list] or list(context.get("evidence_ids") or [])
        dev_title = str(
            context.get("title") or (ev_list[0].get("title") if ev_list else "Insurance Development")
        )
        first_claim = str(
            ev_list[0].get("claim") if ev_list else "Insurers updated underwriting rules."
        ).rstrip(".")
        second_claim = str(ev_list[1].get("claim") if len(ev_list) > 1 else first_claim).rstrip(".")
        ev1 = ev_ids[0] if ev_ids else "ev-missing"
        ev2 = ev_ids[1] if len(ev_ids) > 1 else ev1

        s1 = f"{first_claim}."
        s2 = f"{second_claim}."
        p1_s1 = f"Reporting across trusted insurance sources confirms that {first_claim[0].lower() + first_claim[1:] if len(first_claim) > 1 else first_claim}."
        p1_s2 = f"Additional verified reporting shows that {second_claim[0].lower() + second_claim[1:] if len(second_claim) > 1 else second_claim}."
        p2_s1 = f"Across the {industry.lower()}, these findings carry direct underwriting and reserving implications."
        p2_s2 = "Foundry IQ offline retrieval connects this development to prior governance and catastrophe benchmarks."

        related_refs = [
            {
                "id": str(h.get("id")),
                "title": str(h.get("title")),
                "connection": "Connects via shared insurance underwriting and risk dynamics surfaced by Foundry IQ.",
            }
            for h in fiq_hits[:3]
            if h.get("id") and h.get("title")
        ]
        two_sentences = f"{s1} {s2}"
        two_paragraphs = f"{p1_s1} {p1_s2}\n\n{p2_s1} {p2_s2}"
        two_pages = f"## Executive Context\n\n{p1_s1} {p1_s2}\n\n## Portfolio Implications\n\n{p2_s1} {p2_s2}"
        claims = [
            {"sentence": s1, "evidence_ids": [ev1], "section": "two_sentences"},
            {"sentence": s2, "evidence_ids": [ev2], "section": "two_sentences"},
            {"sentence": p1_s1, "evidence_ids": [ev1], "section": "two_paragraphs"},
            {"sentence": p1_s2, "evidence_ids": [ev2], "section": "two_paragraphs"},
            {"sentence": p2_s1, "evidence_ids": ev_ids[:2] or [ev1], "section": "two_paragraphs"},
            {"sentence": p2_s2, "evidence_ids": ev_ids[:2] or [ev1], "section": "two_paragraphs"},
            {"sentence": p1_s1, "evidence_ids": [ev1], "section": "two_pages"},
            {"sentence": p1_s2, "evidence_ids": [ev2], "section": "two_pages"},
            {"sentence": p2_s1, "evidence_ids": ev_ids[:2] or [ev1], "section": "two_pages"},
            {"sentence": p2_s2, "evidence_ids": ev_ids[:2] or [ev1], "section": "two_pages"},
        ]
        return {
            "title": dev_title,
            "two_sentences": two_sentences,
            "two_paragraphs": two_paragraphs,
            "two_pages": two_pages,
            "claims": claims,
            "topics": ["Insurance Industry", "Underwriting", "AI Governance"],
            "related_articles": related_refs,
            "used_internet": False,
        }

    # Research Author (legacy CrawlItem path)
    if context.get("no_new_items"):
        return {
            "no_new_items": True,
            "summary": "No unprocessed crawl items waiting in durable storage; existing briefs are up to date.",
            "used_internet": False,
        }

    lead = (
        crawl_docs[0]
        if crawl_docs
        else {
            "title": "Insurance Underwriting Briefing",
            "site_name": "NAIC",
            "summary": "Insurance market update.",
            "full_text": "Underwriting analysis.",
        }
    )
    source_names = sorted({str(d.get("site_name") or "Trusted Source") for d in crawl_docs}) or [
        "Trusted Source"
    ]
    citations = ", ".join(f"[{name}]" for name in source_names)
    related_refs = [
        {
            "id": str(h.get("id")),
            "title": str(h.get("title")),
            "connection": "Connects via shared insurance underwriting and risk dynamics surfaced by Foundry IQ.",
        }
        for h in fiq_hits[:3]
        if h.get("id") and h.get("title")
    ]
    two_sentences = (
        f"New reporting from {', '.join(source_names)} examines {lead['title']} across the {industry.lower()}. "
        "Carriers integrating verified underwriting controls and updated actuarial modeling are improving combined-ratio resilience."
    )
    two_paragraphs = (
        f"{lead.get('summary', '')} [{lead['site_name']}] Drawing strictly from archived Storage items sourced from {citations}, "
        "insurers face mounting underwriting and capital allocation pressure across catastrophe-exposed and regulated portfolios.\n\n"
        f"Foundry IQ cross-corpus retrieval connects these updates from {citations} to prior research on actuarial reserving, "
        "regulatory accountability, and reinsurance pricing cycles across upcoming renewal windows."
    )
    body_text = " ".join(
        f"Evidence from [{d['site_name']}] highlights underwriting, combined ratio, and catastrophe reserving dynamics."
        for d in crawl_docs
    )
    two_pages = (
        "## Executive Context\n\n"
        f"{two_paragraphs}\n\n"
        "## Technical & Market Mechanics\n\n"
        + (f"{body_text} " * 28)
        + "\n\n## Connections to Prior Research\n\n"
        + (
            " ".join(f"Links directly to **{r['title']}** ({r['connection']})." for r in related_refs)
            or "Establishes a new offline research baseline inside the Foundry IQ corpus."
        )
        + "\n\n## Portfolio Implications\n\n"
        + (
            "Insurance underwriting and actuarial leaders should audit rate-filing exhibits, validate combined ratio "
            "sensitivity, and align claims and reinsurance retention assumptions across exposed property portfolios. "
            * 12
        )
    )
    return {
        "title": lead["title"],
        "two_sentences": two_sentences,
        "two_paragraphs": two_paragraphs,
        "two_pages": two_pages,
        "topics": ["Insurance Industry", "Underwriting", "Catastrophe Risk"],
        "related_articles": related_refs,
        "used_internet": False,
    }


def make_test_llm(
    settings: Settings,
    *,
    custom_draft_builder: Callable[[str, dict[str, Any], int], dict[str, Any]] | None = None,
) -> tuple[FoundryLLMClient, ToolDrivenFakeChatClient]:
    """Build a real `FoundryLLMClient` backed by `ToolDrivenFakeChatClient`."""
    chat_client = ToolDrivenFakeChatClient(custom_draft_builder=custom_draft_builder)
    return FoundryLLMClient(settings, chat_client=chat_client), chat_client


def make_test_tts_client(
    settings: Settings,
    *,
    recorded_requests: list[dict[str, Any]] | None = None,
    include_id3_tags: bool = True,
) -> FoundryTTSClient:
    """Create a real `FoundryTTSClient` wired to `httpx.MockTransport` returning spec-valid MP3 frames."""

    async def _fake_token(_scope: str) -> str:
        return "synthetic-test-speech-token"

    def _handler(request: httpx.Request) -> httpx.Response:
        ssml = request.content.decode("utf-8", errors="replace")
        if recorded_requests is not None:
            recorded_requests.append(
                {
                    "method": request.method,
                    "url": str(request.url),
                    "headers": dict(request.headers),
                    "ssml": ssml,
                }
            )
        # Produce valid 24kHz 160kbps mono MP3 frames proportional to text length,
        # optionally wrapped in ID3v2 header + ID3v1 trailer to test stripping.
        frames = generate_silent_mp3_frames(duration_ms=240)
        if include_id3_tags:
            id3v2_payload = b"TIT2\x00\x00\x00\x05\x00\x00\x03Test"
            size = len(id3v2_payload)
            syncsafe = bytes([(size >> 21) & 0x7F, (size >> 14) & 0x7F, (size >> 7) & 0x7F, size & 0x7F])
            id3v2 = b"ID3\x04\x00\x00" + syncsafe + id3v2_payload
            id3v1 = b"TAG" + (b"\x00" * 125)
            body = id3v2 + frames + id3v1
        else:
            body = frames
        return httpx.Response(200, content=body, headers={"content-type": "audio/mpeg"})

    return FoundryTTSClient(
        settings,
        transport=httpx.MockTransport(_handler),
        token_provider=_fake_token,
    )


async def seed_test_corpus(storage: LocalFileStorageRepository) -> None:
    """Seed isolated test-only sample article, crawl item, addendum, and unreachable site."""
    await storage.ensure_seeded()

    passed_eval = EvaluationResult(
        passed=True,
        revisions=0,
        model="microsoft-decision-1.1",
        checks={
            "format_match": EvaluationCheck(
                passed=True, confidence=0.96, probabilities={"yes": 0.98, "no": 0.02}
            ),
            "goal_alignment": EvaluationCheck(
                passed=True, confidence=0.95, probabilities={"yes": 0.97, "no": 0.03}
            ),
            "language_match": EvaluationCheck(
                passed=True, confidence=0.99, probabilities={"yes": 0.995, "no": 0.005}
            ),
            "instruction_compliance": EvaluationCheck(
                passed=True, confidence=0.94, probabilities={"yes": 0.97, "no": 0.03}
            ),
        },
    )

    # Seed two prior published articles inside the active 7-day weekly window for
    # Foundry IQ cross-article linking, API feed, and Weekly Podcast stock tests.
    now_utc = datetime.now(UTC).replace(microsecond=0)
    article_1_ts = (now_utc - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    article_1_pub = (now_utc - timedelta(days=1, hours=2)).isoformat().replace("+00:00", "Z")
    article_1_crawl = (now_utc - timedelta(days=1, hours=1, minutes=30)).isoformat().replace("+00:00", "Z")
    article_2_ts = (now_utc - timedelta(days=2)).isoformat().replace("+00:00", "Z")
    article_2_pub = (now_utc - timedelta(days=2, hours=4)).isoformat().replace("+00:00", "Z")
    article_2_crawl = (now_utc - timedelta(days=2, hours=3)).isoformat().replace("+00:00", "Z")

    await storage.save_article(
        ResearchArticle(
            id="art-naic-ai-governance-2026",
            title="NAIC AI Governance Model Bulletin Reshapes Underwriting Model Audits",
            published_at=article_1_ts,
            two_sentences=(
                "State insurance departments have expanded adoption of the NAIC AI governance model bulletin. "
                "Carriers must document third-party underwriting models and fairness testing for market conduct exams."
            ),
            two_paragraphs=(
                "Insurance regulators across more than twenty states now require formal governance frameworks for third-party "
                "predictive underwriting and claims models [NAIC Newsroom]. Carriers must document model lineage and bias mitigation.\n\n"
                "Actuarial teams pairing transparent documentation with combined-ratio tracking are earning smoother rate-filing approvals "
                "while lowering regulatory compliance friction across personal and commercial property lines."
            ),
            two_pages=(
                "## Executive Context\n\n"
                + (
                    "State regulators are enforcing NAIC AI governance standards across insurance underwriting models. "
                    * 25
                )
                + "\n\n## Portfolio Implications\n\n"
                + (
                    "Carriers must align actuarial validation, combined-ratio monitoring, and third-party vendor oversight. "
                    * 20
                )
            ),
            breadth_of_impact_score=91,
            novelty_score=86,
            importance_score=89.0,
            is_top_story_of_day=True,
            is_new_highlight=False,
            topics=["AI Governance", "Underwriting", "Actuarial"],
            source_site_ids=["site-naic"],
            source_urls=[
                SourceRef(
                    title="NAIC AI Governance Model Bulletin Update",
                    url="https://content.naic.org/newsroom/ai-bulletin-2026",
                    site_name="NAIC Newsroom",
                    published_at=article_1_pub,
                    crawled_at=article_1_crawl,
                    excerpt="State insurance regulators update AI governance expectations for underwriting models.",
                )
            ],
            related_articles=[],
            evaluation=passed_eval,
        )
    )
    await storage.save_article(
        ResearchArticle(
            id="art-catastrophe-reinsurance-2026",
            title="Secondary-Peril Catastrophe Losses Drive Higher Reinsurance Retentions",
            published_at=article_2_ts,
            two_sentences=(
                "Severe convective storms and wildfire losses pushed global insured catastrophe losses above $140B. "
                "Reinsurers maintained firm attachment points on lower aggregate layers heading into renewals."
            ),
            two_paragraphs=(
                "Swiss Re Institute estimates confirm secondary perils account for a rising share of global property losses [Swiss Re Institute]. "
                "Primary carriers are adjusting deductibles and roof-age underwriting schedules to protect combined ratios.\n\n"
                "Upper-layer catastrophe capacity remains liquid through catastrophe bonds and ILS structures, while working-layer "
                "aggregate covers stay selectively priced."
            ),
            two_pages=(
                "## Catastrophe Loss Trends\n\n"
                + (
                    "Severe convective storms and wildfire exposures continue pressuring residential underwriting margins. "
                    * 30
                )
            ),
            breadth_of_impact_score=88,
            novelty_score=78,
            importance_score=84.0,
            is_top_story_of_day=False,
            is_new_highlight=False,
            topics=["Catastrophe Risk", "Reinsurance", "Underwriting"],
            source_site_ids=["site-swissre"],
            source_urls=[
                SourceRef(
                    title="Sigma Global Catastrophe Outlook",
                    url="https://www.swissre.com/institute/research/sigma-cat-2026.html",
                    site_name="Swiss Re Institute",
                    published_at=article_2_pub,
                    crawled_at=article_2_crawl,
                    excerpt="Global insured catastrophe losses remain elevated due to secondary perils.",
                )
            ],
            related_articles=[],
            evaluation=passed_eval,
        )
    )

    # Seed one unprocessed crawl item for Research Author tests.
    await storage.save_crawl_item(
        CrawlItem(
            id="crawl-iii-deductibles-001",
            site_id="site-iii",
            site_name="Insurance Information Institute",
            url="https://www.iii.org/news-and-events/commercial-property-deductibles-2026",
            title="Commercial Property Wind & Hail Deductible Restructuring Accelerates",
            published_at="2026-12-10T09:00:00Z",
            crawled_at="2026-12-10T09:15:00Z",
            summary="Insurance Information Institute data shows commercial property carriers adopting percentage wind/hail deductibles and roof warranties to stabilize combined ratios.",
            full_text=(
                "An Insurance Information Institute briefing details how U.S. commercial property underwriters are revising "
                "wind and hail deductible structures across Midwest and Sunbelt corridors. Percentage deductibles paired with "
                "verified roof-age documentation reduced severe convective storm loss severity by 180 basis points."
            ),
            outbound_links=["https://www.ibhs.org/hail/"],
            processed_by_researcher=False,
        )
    )

    # Seed one active research_author addendum for conflict/redundancy testing.
    await storage.save_addendums(
        "research_author",
        [
            AddendumRule(
                id="add-res-001",
                agent="research_author",
                rule_text="Always quantify combined-ratio, loss-cost, or capital implications in the 2-paragraph and 2-page sections when source data includes financial figures.",
                source_feedback_id="fb-seed-001",
                created_at="2026-12-09T10:00:00Z",
                active=True,
            )
        ],
    )

    # Seed one paused unreachable trusted site for alert/notification testing.
    await storage.save_site(
        SiteRecord(
            id="site-paused-regional",
            name="Regional Actuarial Bulletin",
            domain="regional-actuary.example.org",
            url="https://regional-actuary.example.org/bulletins",
            status="trusted",
            in_web_iq=True,
            description="Regional insurance actuarial filing commentary.",
            consecutive_error_days=3,
            first_failed_at="2026-12-07T08:00:00Z",
            last_attempted_at="2026-12-09T08:00:00Z",
            last_error="HTTP 503 Service Unavailable",
            paused=True,
            goal_relevance_score=85,
            ai_slop_risk="low",
            plagiarism_risk="low",
        )
    )
