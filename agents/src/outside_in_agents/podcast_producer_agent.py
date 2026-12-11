"""Explicit MAF Weekly Podcast Producer Agent owning Storage tools (strictly offline scripting)."""

from __future__ import annotations

import json
import re
from typing import Any

from agent_framework import Executor, WorkflowContext, handler

from outside_in_agents.eval import DraftArtifactRef, EvalOutcomeRef, WorkflowStart
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.storage_tools import StorageToolSet

PODCAST_PRODUCER_INSTRUCTIONS = (
    "You are the Weekly Podcast Producer Agent for Outside-in Insights. You script warm, clear, "
    "broadcast-ready weekly podcast episodes strictly from grounded `ResearchArticle` briefs, "
    "`Development` clusters, and `EvidenceRecord`s stored in durable Storage (ZERO internet access). "
    "Use your storage tools (`read_goals`, `read_agent_addendums`, `read_storage_artifact`, "
    "`read_top_story_stock`, `read_research_article`, `list_recent_developments`, "
    "`read_evidence_records`, `read_last_listener_profile`, `read_voice_rotation_state`, "
    "`write_storage_artifact`). Always greet the listener by their first name (or 'friend' when no "
    "user has logged in yet), introduce the selected voice host by first name, vary the opening "
    "greeting noticeably from `recent_greetings`, summarize each weekly top-ranked story faithfully in "
    "conversational spoken prose without markdown syntax, and close with a warm 'see you next week' "
    "farewell in the owner's configured language. "
    "Every item in `story_segments` MUST include `{article_id, title, transition_in, script_text}`. "
    "When an episode has more than one story, EVERY transition between stories (`idx > 0`) MUST "
    "clearly and unmistakably signal that the previous story has concluded and a new story is "
    "beginning (for example, 'That wraps up our look at [previous topic]. Now, turning to our next "
    "story...' or 'Moving on from [previous topic], our next big story takes us to...'). "
    "For Story 1 (index 0) in a multi-story episode, provide a clean opening handoff into the first "
    "story (for example, 'Let's dive into our first story of the week.'). "
    "For a single-story episode (`len(story_segments) == 1`), use a natural single-story opener "
    "(for example, 'Let's dive into this week's top story.') and NEVER include a fake 'next story' "
    "transition. "
    "When `has_evidence` is true, you MUST also author a closing `trends_to_watch` segment "
    "(`{title, transition_in, spoken_script, claims}`) synthesizing cross-development trends strictly "
    "from the week's `EvidenceRecord`s, where EVERY factual sentence in `spoken_script` has a "
    "`ClaimCitation` (`{sentence, evidence_ids, section: 'trends_to_watch'}`) backed by >= 1 valid "
    "evidence ID from those developments."
)

# Backwards-compatible alias matching sibling `*_agent.py` modules.
AGENT_INSTRUCTIONS = PODCAST_PRODUCER_INSTRUCTIONS

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

_OPENING_STORY_CUE_RE = re.compile(
    r"\b(?:"
    r"let's\s+(?:dive|jump)\s+into|"
    r"let's\s+(?:kick\s+off|start\s+with|begin\s+with)|"
    r"first\s+up|our\s+first\s+story|"
    r"(?:to\s+)?(?:kick|start)\s+things\s+off|"
    r"leading\s+off|starting\s+(?:off\s+)?with|"
    r"we(?:'ll|\s+will)?\s+(?:start|begin)\s+with|"
    r"this\s+week's\s+top\s+story|our\s+(?:top|lead|only)\s+story|"
    r"here(?:'s|\s+is)\s+our\s+(?:first|top)\s+story"
    r")\b",
    re.IGNORECASE,
)

_FAKE_MULTI_STORY_CUE_RE = re.compile(
    r"\b(?:"
    r"next\s+(?:big\s+|major\s+)?story|"
    r"that\s+wraps\s+up|wrapping\s+up\s+our\s+look|"
    r"moving\s+on\s+from|shifting\s+gears|switching\s+gears|"
    r"turning\s+now\s+to\s+our\s+next|second\s+story|another\s+story"
    r")\b",
    re.IGNORECASE,
)

_STORY_CLOSE_OR_SHIFT_RE = re.compile(
    r"\b(?:"
    r"that\s+wraps\s+up|wraps\s+up|wrapping\s+up|"
    r"that\s+concludes|concludes\s+our\s+look|closing\s+out|"
    r"that(?:'s|\s+is)\s+it\s+for|so\s+much\s+for|"
    r"with\s+that\s+(?:behind\s+us|covered|in\s+mind|wrapped\s+up)|"
    r"now\s+that\s+we(?:'ve|\s+have)\s+(?:covered|looked\s+at|explored|wrapped)|"
    r"moving\s+on(?:\s+from)?|move\s+on\s+from|"
    r"shifting\s+gears|shift\s+gears|switching\s+gears|switch\s+gears|changing\s+gears|"
    r"pivoting\s+(?:from|now|to)|pivot\s+(?:from|now|to)|"
    r"leaving\s+.+?\s+behind|stepping\s+away\s+from|"
    r"from\s+there,?\s+(?:let's|we|our\s+next|turning)|"
    r"after\s+(?:looking\s+at|covering|examining)\s+.+?,"
    r")\b",
    re.IGNORECASE,
)

_STORY_NEXT_START_RE = re.compile(
    r"\b(?:"
    r"(?:our\s+|the\s+)?next\s+(?:big\s+|major\s+|key\s+|top\s+)?(?:story|headline|topic|highlight|briefing|development|stop|item)|"
    r"next\s+up|"
    r"(?:our\s+|the\s+)?(?:second|third|fourth|fifth|sixth|seventh|final|last)\s+(?:big\s+|major\s+)?story|"
    r"turning\s+(?:now\s+)?(?:to|our\s+attention\s+to)|"
    r"now,?\s+turning\s+to|"
    r"takes\s+us\s+to|brings\s+us\s+to|"
    r"let's\s+(?:turn|move|shift|pivot|head|dive|jump|look)\s+(?:now\s+)?(?:to|into|at)|"
    r"we\s+(?:turn|move|shift|head|pivot)\s+(?:now\s+)?to|"
    r"on\s+to\s+(?:our|the)|onto\s+(?:our|the)|"
    r"from\s+.+?\s+to\s+(?:our|the|\w+)"
    r")\b",
    re.IGNORECASE,
)


def split_story_transition_and_body(transition_in: str, script_text: str) -> tuple[str, str]:
    """Return `(transition_part, body_part)` without duplicating `transition_in` if `script_text` starts with it."""
    transition = (transition_in or "").strip()
    body = (script_text or "").strip()
    if not transition:
        return "", body
    if not body:
        return transition, ""

    tokens = transition.split()
    pattern = r"^\s*" + r"\s+".join(re.escape(tok) for tok in tokens)
    match = re.match(pattern, body, flags=re.IGNORECASE)
    if match:
        end = match.end()
        at_boundary = end == len(body) or not transition[-1].isalnum() or not body[end].isalnum()
        if at_boundary:
            remainder = body[end:].lstrip(" \t\r\n:—–-")
            return transition, remainder
    return transition, body


def compose_story_spoken_text(transition_in: str, script_text: str) -> str:
    """Combine `transition_in` and `script_text` into spoken narration without duplication."""
    transition, body = split_story_transition_and_body(transition_in, script_text)
    if transition and body:
        return f"{transition} {body}"
    return transition or body


def _has_opening_story_cue(text: str) -> bool:
    opening = (text or "").strip()[:180]
    return bool(opening and _OPENING_STORY_CUE_RE.search(opening))


def _has_clear_inter_story_transition(text: str) -> bool:
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if len(cleaned) < 20:
        return False
    return bool(_STORY_CLOSE_OR_SHIFT_RE.search(cleaned) and _STORY_NEXT_START_RE.search(cleaned))


def _synthesize_story_transition(prev_title: str, curr_title: str) -> str:
    prev_clean = prev_title.strip().rstrip(".") or "our previous story"
    curr_clean = curr_title.strip().rstrip(".") or "our next story"
    return f"That wraps up our look at {prev_clean}. Turning now to our next story: {curr_clean}."


def build_podcast_prompt(
    input_path: str,
    draft_path: str,
    attempt: int,
    prior_review: EvalOutcomeRef | None,
) -> str:
    """Build the tool-driven Podcast Producer prompt referencing durable storage paths only."""
    revision_block = (
        f"This is revision attempt {attempt}. First read your previous draft at `{prior_review.draft_path}` "
        f"and the critique at `{prior_review.eval_path}`: {prior_review.critique}\n"
        "Fix every citation, transition, language, or formatting issue identified above.\n"
        if prior_review is not None
        else "This is initial attempt 1.\n"
    )
    return (
        f"{revision_block}"
        f"1. Call `read_goals`, `read_agent_addendums(agent_name='podcast_producer')`, and "
        f"`read_storage_artifact(path='{input_path}')` to inspect the weekly re-ranked Top-Story Stock "
        "references, listener name, selected voice host, recent greetings to avoid repeating, and "
        "`evidence_ids`.\n"
        "2. If `no_stories` is true, write JSON `{no_stories: true, summary: ..., used_internet: false}`.\n"
        "3. Otherwise, call `read_research_article(article_id=...)` for EVERY `article_id` in `story_refs`, "
        "and when `has_evidence` is true call `read_evidence_records(evidence_ids_json=...)` to ground the "
        "closing Trends to Watch segment.\n"
        "4. Draft a natural spoken weekly podcast script as JSON with keys:\n"
        "   - `no_stories`: false\n"
        "   - `title`: concise weekly episode title\n"
        "   - `summary`: 1-2 sentence episode overview\n"
        "   - `greeting_text`: warm opening greeting addressing `listener_name` (or 'friend') by name, "
        "introducing `voice_name` by name, and clearly varied from every entry in `recent_greetings`\n"
        "   - `story_segments`: ordered list matching `story_refs` with "
        "`{article_id, title, transition_in, script_text}` where:\n"
        "     * Write `transition_in` strictly in the owner's configured language (`goals.language` / "
        "`language` from input context) — NEVER mix English transitions into a non-English episode.\n"
        "     * For Story 1 (index 0) when multiple stories exist, `transition_in` is a clean opening "
        "handoff into the first story in the owner's language (e.g., in English: \"Let's dive into "
        'our first story of the week.").\n'
        "     * For a single-story episode (`len(story_refs) == 1`), `transition_in` is a natural "
        "single-story opener in the owner's language (e.g., in English: \"Let's dive into this "
        "week's top story.\") — NEVER include a fake 'next story' transition.\n"
        "     * For EVERY subsequent story (`index > 0`) when multiple stories exist, `transition_in` "
        "MUST unmistakably signal in the owner's configured language that the previous story has "
        'concluded and a new story is beginning (e.g., in English: "That wraps up our look at '
        '[previous topic]. Now, turning to our next story..." or "Moving on from [previous topic], '
        'our next big story takes us to...").\n'
        "     * `script_text` is warm, natural spoken prose faithfully summarizing that grounded "
        "ResearchArticle without duplicating `transition_in` or using markdown syntax.\n"
        "   - `trends_to_watch` (REQUIRED whenever `has_evidence` is true): object with "
        "`{title, transition_in, spoken_script, claims}` where:\n"
        "     * `title`: 'Trends to Watch' (or localized equivalent in the owner's language)\n"
        "     * `transition_in`: clear spoken handoff from the final story into Trends to Watch\n"
        "     * `spoken_script`: 2-4 crisp spoken sentences synthesizing cross-story trends strictly "
        "from this week's `EvidenceRecord`s (without markdown syntax or duplicating `transition_in`)\n"
        "     * `claims`: list of `{sentence, evidence_ids, section: 'trends_to_watch'}` mapping EVERY "
        "factual sentence in `spoken_script` to >= 1 valid `evidence_id` from the selected developments.\n"
        "   - `closing_text`: warm, friendly sign-off ending with a 'see you next week' farewell in the "
        "owner's configured language\n"
        "   - `used_internet`: false\n"
        f"5. Save the JSON draft via `write_storage_artifact(path='{draft_path}', payload_json=...)` "
        "and return the same JSON object."
    )


def enforce_podcast_script_guardrails(
    draft: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    """Keep podcast script grounded in exact stocked article IDs, transitions, listener name, and host name."""
    out = dict(draft)
    out["used_internet"] = False

    if context.get("no_stories"):
        out["no_stories"] = True
        out["summary"] = str(
            out.get("summary") or "No Top Stories are currently stocked or published for a weekly podcast."
        ).strip()
        out["story_segments"] = []
        out["trends_to_watch"] = None
        return out

    out["no_stories"] = False
    language = str(context.get("language") or "en").strip().lower()
    is_english = not language or language.startswith("en")
    listener_name = str(context.get("listener_name") or "friend").strip() or "friend"
    voice_info = context.get("voice") if isinstance(context.get("voice"), dict) else {}
    voice_name = str(voice_info.get("voice_name") or "Andrew").strip() or "Andrew"
    story_refs = list(context.get("story_refs") or [])

    greeting = str(out.get("greeting_text") or "").strip()
    if is_english:
        if not greeting:
            greeting = (
                f"Hi {listener_name}, this is {voice_name}, bringing you the best stories of the week "
                "from Outside-in Insights."
            )
        else:
            if listener_name.lower() not in greeting.lower():
                greeting = f"Hi {listener_name}, {greeting}"
            if voice_name.lower() not in greeting.lower():
                greeting = f"{greeting} I'm {voice_name}, your host for this week's briefing."
    out["greeting_text"] = greeting

    closing = str(out.get("closing_text") or "").strip()
    if not closing and is_english:
        closing = (
            f"Thanks for listening, {listener_name}. That wraps up this week's top insights — "
            "stay curious, and see you next week!"
        )
    out["closing_text"] = closing

    raw_segments = out.get("story_segments") if isinstance(out.get("story_segments"), list) else []
    by_article_id: dict[str, dict[str, Any]] = {}
    for seg in raw_segments:
        if isinstance(seg, dict) and seg.get("article_id"):
            by_article_id[str(seg["article_id"])] = seg

    total_stories = len(story_refs)
    grounded_segments: list[dict[str, Any]] = []
    for idx, ref in enumerate(story_refs):
        art_id = str(ref["article_id"])
        seg = by_article_id.get(art_id) or {}
        curr_title = str(ref.get("title") or seg.get("title") or art_id).strip()
        script_text = str(seg.get("script_text") or "").strip()
        if not script_text:
            script_text = (
                f"Here is one of this week's standout developments: {curr_title}."
                if is_english
                else curr_title
            )

        transition_in = str(seg.get("transition_in") or "").strip()

        if idx == 0:
            if total_stories == 1 and transition_in and _FAKE_MULTI_STORY_CUE_RE.search(transition_in):
                transition_in = ""
            if is_english:
                if not transition_in and not _has_opening_story_cue(script_text):
                    transition_in = (
                        "Let's dive into this week's top story."
                        if total_stories == 1
                        else "Let's dive into our first story."
                    )
                elif transition_in:
                    dedup_trans, remainder = split_story_transition_and_body(transition_in, script_text)
                    if remainder:
                        transition_in, script_text = dedup_trans, remainder
            elif transition_in:
                dedup_trans, remainder = split_story_transition_and_body(transition_in, script_text)
                if remainder:
                    transition_in, script_text = dedup_trans, remainder
        else:
            if is_english:
                prev_title = grounded_segments[idx - 1]["title"]
                if _has_clear_inter_story_transition(transition_in):
                    dedup_trans, remainder = split_story_transition_and_body(transition_in, script_text)
                    if remainder:
                        transition_in, script_text = dedup_trans, remainder
                else:
                    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(script_text) if s.strip()]
                    extracted_transition = ""
                    if sentences and _has_clear_inter_story_transition(sentences[0]):
                        extracted_transition = sentences[0]
                    elif len(sentences) >= 2 and _has_clear_inter_story_transition(
                        f"{sentences[0]} {sentences[1]}"
                    ):
                        extracted_transition = f"{sentences[0]} {sentences[1]}"

                    if extracted_transition:
                        dedup_trans, remainder = split_story_transition_and_body(
                            extracted_transition, script_text
                        )
                        transition_in = dedup_trans
                        if remainder:
                            script_text = remainder
                    else:
                        transition_in = _synthesize_story_transition(prev_title, curr_title)
            elif transition_in:
                dedup_trans, remainder = split_story_transition_and_body(transition_in, script_text)
                if remainder:
                    transition_in, script_text = dedup_trans, remainder

        grounded_segments.append(
            {
                "article_id": art_id,
                "title": curr_title,
                "transition_in": transition_in,
                "script_text": script_text,
            }
        )
    out["story_segments"] = grounded_segments

    # Normalize optional closing Trends to Watch segment (never fabricating citations).
    raw_trends = out.get("trends_to_watch")
    if isinstance(raw_trends, dict):
        trends_title = str(raw_trends.get("title") or "Trends to Watch").strip() or "Trends to Watch"
        trends_script = str(raw_trends.get("spoken_script") or "").strip()
        trends_transition = str(raw_trends.get("transition_in") or "").strip()
        if trends_transition and trends_script:
            dedup_t, rem_t = split_story_transition_and_body(trends_transition, trends_script)
            if rem_t:
                trends_transition, trends_script = dedup_t, rem_t
        if is_english and trends_script and not trends_transition:
            trends_transition = "Before we wrap up, let's look ahead with this week's Trends to Watch."
        normalized_trends: dict[str, Any] = {
            "title": trends_title,
            "transition_in": trends_transition,
            "spoken_script": trends_script,
            "claims": raw_trends.get("claims") if isinstance(raw_trends.get("claims"), list) else [],
        }
        if isinstance(raw_trends.get("evidence_refs"), list):
            normalized_trends["evidence_refs"] = raw_trends["evidence_refs"]
        out["trends_to_watch"] = normalized_trends
    elif not context.get("has_evidence"):
        out["trends_to_watch"] = None

    if not str(out.get("title") or "").strip():
        out["title"] = f"Outside-in Insights Weekly — {context.get('week_label') or 'Top Stories'}"
    if not str(out.get("summary") or "").strip():
        out["summary"] = (
            f"Weekly audio briefing hosted by {voice_name} covering {len(grounded_segments)} "
            f"top story highlight(s) for {listener_name}."
        )
    return out


class PodcastProducerAgent(Executor):
    """Explicit offline MAF Podcast Producer Agent owning Storage tools and disk-backed handoffs."""

    def __init__(
        self,
        *,
        llm: FoundryLLMClient,
        storage_tools: StorageToolSet,
    ) -> None:
        super().__init__(id="podcast_producer_agent")
        self._llm = llm
        self.storage_tools = storage_tools
        self.tools = storage_tools.as_list()
        self.agent = llm.create_agent(
            name="podcast_producer",
            description="Scripts weekly spoken podcasts and Trends to Watch via Storage tools.",
            instructions=PODCAST_PRODUCER_INSTRUCTIONS,
            tools=self.tools,
        )

    @handler
    async def draft(self, start: WorkflowStart, ctx: WorkflowContext[DraftArtifactRef]) -> None:
        await self._run_turn(start.run_id, start.workflow_name, start.input_path, 1, None, ctx)

    @handler
    async def revise(self, review: EvalOutcomeRef, ctx: WorkflowContext[DraftArtifactRef]) -> None:
        await self._run_turn(
            review.run_id, review.workflow_name, review.input_path, review.attempt + 1, review, ctx
        )

    async def _run_turn(
        self,
        run_id: str,
        workflow_name: str,
        input_path: str,
        attempt: int,
        prior_review: EvalOutcomeRef | None,
        ctx: WorkflowContext[DraftArtifactRef],
    ) -> None:
        raw_ctx = await self.storage_tools.read_storage_artifact(path=input_path)
        context = json.loads(raw_ctx) if isinstance(raw_ctx, str) else (raw_ctx or {})
        draft_path = f"drafts/{workflow_name}/{run_id}/attempt-{attempt}.json"
        prompt = build_podcast_prompt(input_path, draft_path, attempt, prior_review)
        await self._llm.run_agent_to_artifact(
            self.agent,
            prompt,
            storage_tools=self.storage_tools,
            draft_path=draft_path,
            postprocess=lambda d: enforce_podcast_script_guardrails(d, context),
        )
        await ctx.send_message(
            DraftArtifactRef(
                run_id=run_id,
                workflow_name=workflow_name,
                agent_name="podcast_producer",
                attempt=attempt,
                draft_path=draft_path,
                input_path=input_path,
            )
        )
