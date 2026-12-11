"""Explicit MAF Weekly Podcast Producer Agent owning Storage tools (strictly offline scripting)."""

from __future__ import annotations

import json
from typing import Any

from agent_framework import Executor, WorkflowContext, handler

from outside_in_agents.eval import DraftArtifactRef, EvalOutcomeRef, WorkflowStart
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.storage_tools import StorageToolSet

AGENT_INSTRUCTIONS = (
    "You are the Weekly Podcast Producer Agent for Outside-in Insights. You script warm, clear, "
    "broadcast-ready weekly podcast episodes strictly from grounded `ResearchArticle` briefs stored "
    "in durable Storage (ZERO internet access). Use your storage tools (`read_goals`, "
    "`read_agent_addendums`, `read_storage_artifact`, `read_top_story_stock`, "
    "`read_research_article`, `read_last_listener_profile`, `read_voice_rotation_state`, "
    "`write_storage_artifact`). Always greet the listener by their first name (or 'friend' when no "
    "user has logged in yet), introduce the selected voice host by first name, vary the opening "
    "greeting noticeably from `recent_greetings`, summarize each stocked Top Story faithfully in "
    "conversational spoken prose without markdown syntax, and close with a warm 'see you next week' "
    "farewell in the owner's configured language."
)


def build_podcast_prompt(
    input_path: str,
    draft_path: str,
    attempt: int,
    prior_review: EvalOutcomeRef | None,
) -> str:
    """Build the tool-driven Podcast Producer prompt referencing durable storage paths only."""
    revision_block = (
        f"This is revision attempt {attempt}. First read your previous draft at `{prior_review.draft_path}` "
        f"and the Decision-1.1 critique at `{prior_review.eval_path}`: {prior_review.critique}\n"
        if prior_review is not None
        else "This is initial attempt 1.\n"
    )
    return (
        f"{revision_block}"
        f"1. Call `read_goals`, `read_agent_addendums(agent_name='podcast_producer')`, and "
        f"`read_storage_artifact(path='{input_path}')` to inspect the staged Top-Story Stock references, "
        "listener name, selected voice host, and recent greetings to avoid repeating.\n"
        "2. If `no_stories` is true, write JSON `{no_stories: true, summary: ..., used_internet: false}`.\n"
        "3. Otherwise, call `read_research_article(article_id=...)` for EVERY `article_id` in `story_refs`.\n"
        "4. Draft a natural spoken weekly podcast script as JSON with keys:\n"
        "   - `no_stories`: false\n"
        "   - `title`: concise weekly episode title\n"
        "   - `summary`: 1-2 sentence episode overview\n"
        "   - `greeting_text`: warm opening greeting addressing `listener_name` (or 'friend') by name, "
        "introducing `voice_name` by name, and clearly varied from every entry in `recent_greetings`\n"
        "   - `story_segments`: ordered list matching `story_refs` with `{article_id, title, script_text}` "
        "where `script_text` is warm, natural spoken prose faithfully summarizing that grounded ResearchArticle\n"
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
    """Keep podcast script grounded in exact stocked article IDs, listener name, and host name."""
    out = dict(draft)
    out["used_internet"] = False

    if context.get("no_stories"):
        out["no_stories"] = True
        out["summary"] = str(
            out.get("summary") or "No Top Stories are currently stocked or published for a weekly podcast."
        ).strip()
        out["story_segments"] = []
        return out

    out["no_stories"] = False
    listener_name = str(context.get("listener_name") or "friend").strip() or "friend"
    voice_info = context.get("voice") if isinstance(context.get("voice"), dict) else {}
    voice_name = str(voice_info.get("voice_name") or "Andrew").strip() or "Andrew"
    story_refs = list(context.get("story_refs") or [])

    greeting = str(out.get("greeting_text") or "").strip()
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
    if not closing:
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

    grounded_segments: list[dict[str, Any]] = []
    for ref in story_refs:
        art_id = str(ref["article_id"])
        seg = by_article_id.get(art_id) or {}
        script_text = str(seg.get("script_text") or "").strip()
        if not script_text:
            script_text = f"Next up is {ref['title']}, one of this week's standout developments."
        grounded_segments.append(
            {
                "article_id": art_id,
                "title": str(ref.get("title") or seg.get("title") or art_id),
                "script_text": script_text,
            }
        )
    out["story_segments"] = grounded_segments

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
            description="Scripts weekly spoken podcasts from stocked Top Stories via Storage tools.",
            instructions=AGENT_INSTRUCTIONS,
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
