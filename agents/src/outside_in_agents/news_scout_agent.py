"""Explicit MAF News Scout Agent owning Storage and Foundry Web IQ (`web_search`) tools."""

from __future__ import annotations

import json
from typing import Any

from agent_framework import Executor, WorkflowContext, handler

from outside_in_agents.eval import DraftArtifactRef, EvalOutcomeRef, WorkflowStart
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.storage_tools import StorageToolSet
from outside_in_agents.helpers.web_iq_tools import WebIQToolSet
from outside_in_agents.helpers.web_search_client import WebSearchClient

AGENT_INSTRUCTIONS = (
    "You are the News Scout Agent for Outside-in Insights. "
    "Use your storage tools (`read_goals`, `read_agent_addendums`, `read_storage_artifact`, "
    "`list_trusted_sites`, `list_facet_cooldowns`, `list_recent_evidence`, `write_storage_artifact`) "
    "and Microsoft Foundry Web IQ tools (`sweep_facet_web_search`, `search_web_iq`, "
    "`run_open_companion_web_search`) to execute daily per-facet sweeps across all active trusted "
    "domains (`filters.allowed_domains`, chunked at <= 100 domains). Every retained evidence record "
    "must be backed by a real `url_citation` annotation pointing to a trusted domain plus a verbatim "
    "model-extracted quote. Never write open companion search results into the Evidence Ledger. "
    "Save the structured JSON sweep draft to the requested draft storage path."
)

NEWS_SCOUT_INSTRUCTIONS = AGENT_INSTRUCTIONS


def build_news_scout_prompt(
    input_path: str,
    draft_path: str,
    attempt: int,
    prior_review: EvalOutcomeRef | None,
) -> str:
    """Build the tool-driven News Scout prompt referencing durable storage paths only."""
    revision_block = (
        f"This is revision attempt {attempt}. Review your previous draft at `{prior_review.draft_path}` "
        f"and the Decision-1.1 critique at `{prior_review.eval_path}`: {prior_review.critique}\n"
        if prior_review is not None
        else "This is initial attempt 1.\n"
    )
    return (
        f"{revision_block}"
        f"1. Call `read_goals`, `read_agent_addendums(agent_name='news_scout')`, and "
        f"`read_storage_artifact(path='{input_path}')` to load the target goal facet, time window, "
        "and active trusted `allowed_domains`.\n"
        "2. Execute `sweep_facet_web_search` across the trusted domains so deterministic code "
        "guardrails keep ONLY claims whose URLs appear in `url_citation` annotations AND belong to "
        "a trusted domain.\n"
        f"3. Save the structured JSON draft (`facet`, `sweep_run_id`, `summary`, `evidence`, "
        f"`development_hints`, `web_search_requests`, `dropped_uncited_count`, "
        f"`dropped_untrusted_count`) via `write_storage_artifact(path='{draft_path}', payload_json=...)`."
    )


class NewsScoutAgent(Executor):
    """Explicit MAF News Scout Agent owning Storage + Web IQ (`web_search`) tools."""

    def __init__(
        self,
        *,
        web_search_client: WebSearchClient,
        storage_tools: StorageToolSet,
        web_tools: WebIQToolSet,
        llm: FoundryLLMClient | None = None,
    ) -> None:
        super().__init__(id="news_scout_agent")
        self.web_search_client = web_search_client
        self._llm = llm
        self.storage_tools = storage_tools
        self.web_tools = web_tools
        self.tools = [*storage_tools.as_list(), *web_tools.as_list()]
        self.telemetry_by_sweep: dict[str, dict[str, int]] = {}
        self.agent = (
            llm.create_agent(
                name="news_scout",
                description="Sweeps owner goal facets across trusted allowed_domains via Foundry web_search.",
                instructions=AGENT_INSTRUCTIONS,
                tools=self.tools,
            )
            if llm is not None
            else None
        )

    def _get_sweep_tool(self) -> Any:
        for extra in self.web_tools.extras:
            if getattr(extra, "name", "") == "sweep_facet_web_search":
                return extra
        raise RuntimeError("NewsScoutAgent web_tools is missing 'sweep_facet_web_search'.")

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

        raw_goals = await self.storage_tools.read_goals()
        goals_data = json.loads(raw_goals) if isinstance(raw_goals, str) else (raw_goals or {})

        raw_addendums = await self.storage_tools.read_agent_addendums(agent_name="news_scout")
        addendum_items = (
            json.loads(raw_addendums) if isinstance(raw_addendums, str) else (raw_addendums or [])
        )
        active_addendum_texts = [
            str(item.get("rule_text") or "").strip()
            for item in addendum_items
            if isinstance(item, dict)
            and item.get("active", True)
            and str(item.get("rule_text") or "").strip()
        ]

        facet = str(context.get("facet") or "").strip()
        facet_key = str(context.get("facet_key") or "").strip()
        sweep_run_id = str(context.get("sweep_run_id") or f"sweep-{run_id}")
        owner_context = str(
            context.get("owner_context")
            or f"{goals_data.get('owner_name', 'Owner')} — {goals_data.get('industry_focus', 'Industry')}"
        )
        language = str(context.get("language") or goals_data.get("language") or "en")
        trusted_domains = list(context.get("trusted_domains") or [])
        domain_to_site_id = dict(context.get("domain_to_site_id") or {})
        window_start_iso = str(context.get("window_start") or "")
        now_iso = str(context.get("now") or "")
        revision_feedback = prior_review.critique if prior_review is not None else ""

        sweep_tool = self._get_sweep_tool()
        raw_sweep = await sweep_tool(
            facet=facet,
            owner_context=owner_context,
            language=language,
            trusted_domains_json=json.dumps(trusted_domains, ensure_ascii=False),
            domain_to_site_id_json=json.dumps(domain_to_site_id, ensure_ascii=False),
            window_start_iso=window_start_iso,
            sweep_run_id=sweep_run_id,
            addendums_json=json.dumps(active_addendum_texts, ensure_ascii=False),
            revision_feedback=revision_feedback,
            now_iso=now_iso,
        )
        sweep_data = json.loads(raw_sweep) if isinstance(raw_sweep, str) else (raw_sweep or {})

        totals = self.telemetry_by_sweep.setdefault(
            sweep_run_id,
            {
                "web_search_requests": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
            },
        )
        totals["web_search_requests"] += int(sweep_data.get("web_search_requests") or 0)
        totals["input_tokens"] += int(sweep_data.get("input_tokens") or 0)
        totals["output_tokens"] += int(sweep_data.get("output_tokens") or 0)
        totals["reasoning_tokens"] += int(sweep_data.get("reasoning_tokens") or 0)

        evidence_list = list(sweep_data.get("evidence") or [])
        hints_list = list(sweep_data.get("development_hints") or [])
        consulted = list(sweep_data.get("consulted_sources") or [])
        dropped_uncited = int(sweep_data.get("dropped_uncited_count") or 0)
        dropped_untrusted = int(sweep_data.get("dropped_untrusted_count") or 0)
        domain_chunks = int(sweep_data.get("domain_chunks") or 0)

        if evidence_list:
            summary = (
                f"News Scout swept goal facet '{facet[:90]}' across {len(trusted_domains)} trusted domain(s) "
                f"in {domain_chunks} chunk(s), capturing {len(evidence_list)} verified claim(s) "
                f"(dropped {dropped_uncited} uncited, {dropped_untrusted} untrusted)."
            )
        else:
            summary = (
                f"News Scout swept goal facet '{facet[:90]}' across {len(trusted_domains)} trusted domain(s) "
                f"in {domain_chunks} chunk(s) and found no new trusted developments since {window_start_iso}."
            )

        draft_payload: dict[str, Any] = {
            "facet": facet,
            "facet_key": facet_key,
            "sweep_run_id": sweep_run_id,
            "window_start": window_start_iso,
            "language": language,
            "summary": summary,
            "evidence": evidence_list,
            "development_hints": hints_list,
            "allowed_domains": list(sweep_data.get("allowed_domains") or trusted_domains),
            "domain_chunks": domain_chunks,
            "web_search_requests": totals["web_search_requests"],
            "input_tokens": totals["input_tokens"],
            "output_tokens": totals["output_tokens"],
            "reasoning_tokens": totals["reasoning_tokens"],
            "dropped_uncited_count": dropped_uncited,
            "dropped_untrusted_count": dropped_untrusted,
            "consulted_sources_count": len(consulted),
            "search_queries": list(sweep_data.get("search_queries") or []),
            "attempt": attempt,
        }

        draft_path = f"drafts/{workflow_name}/{run_id}/{sweep_run_id}-attempt-{attempt}.json"
        await self.storage_tools.write_storage_artifact(
            path=draft_path,
            payload_json=json.dumps(draft_payload, ensure_ascii=False),
        )
        await ctx.send_message(
            DraftArtifactRef(
                run_id=run_id,
                workflow_name=workflow_name,
                agent_name="news_scout",
                attempt=attempt,
                draft_path=draft_path,
                input_path=input_path,
            )
        )
