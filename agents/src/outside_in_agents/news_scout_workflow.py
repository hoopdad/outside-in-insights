"""News Scout workflow (`NewsScoutAgent -> EvalAgent`, up to 4 bounded review passes).

Lifecycle:
1. Poll active trusted sites via Web IQ / safe-crawler tools and persist visit/error state.
2. Stage the polled context in durable storage and run the MAF `NewsScoutAgent -> EvalAgent` loop.
3. On Decision-1.1 approval, save approved `CrawlItem`s and the `WorkflowRun` receipt to storage.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from agent_framework import Workflow, WorkflowBuilder

from outside_in_agents.eval import (
    DEFAULT_MAX_ATTEMPTS,
    EvalAgent,
    EvalOutcomeRef,
    WorkflowStart,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.crawl_support import clean_summary, poll_trusted_sites
from outside_in_agents.helpers.eval_trends import record_eval_run_and_check_trends
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.models import CrawlItem, WorkflowRun, utc_now_iso
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.storage_tools import build_news_scout_storage_tools
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.helpers.web_crawler import WebCrawler
from outside_in_agents.helpers.web_iq_tools import build_news_scout_web_tools
from outside_in_agents.news_scout_agent import NEWS_SCOUT_INSTRUCTIONS, NewsScoutAgent

EVAL_INSTRUCTIONS = (
    "Evaluate the News Scout capture manifest stored on disk. Verify that: "
    "(1) `summary` is a clear monitoring summary and `captured_items` is a list of objects each containing "
    "`id`, `site_id`, `site_name`, `url`, `title`, and `summary`; "
    "(2) every captured item preserves exact grounded URLs and relates to the owner's industry focus and goals "
    "(or accurately reports zero new items when sites are up to date or paused); "
    "(3) all prose is in the owner's configured language; and "
    "(4) active `news_scout` Storage addendums and connectivity-pause rules are followed."
)


def build_news_scout_workflow(
    *,
    llm: FoundryLLMClient,
    decision_client: SystemOneDecisionClient,
    storage: StorageRepository,
    foundry_iq: FoundryIQClient,
    settings: Settings,
    crawler: WebCrawler | None = None,
    max_attempts: int | None = None,
) -> tuple[Workflow, NewsScoutAgent, EvalAgent]:
    """Build the MAF graph: `NewsScoutAgent -> EvalAgent` with conditional retry up to 4 cycles."""
    limit = max_attempts if max_attempts is not None else settings.max_eval_attempts
    storage_tools = build_news_scout_storage_tools(storage)
    web_tools = build_news_scout_web_tools(foundry_iq, crawler, settings)
    agent = NewsScoutAgent(llm=llm, storage_tools=storage_tools, web_tools=web_tools)
    evaluator = EvalAgent(
        eval_instructions=EVAL_INSTRUCTIONS,
        decision_client=decision_client,
        storage=storage,
        max_attempts=limit,
        executor_id="news_scout_eval",
    )
    workflow = (
        WorkflowBuilder(
            start_executor=agent,
            max_iterations=max(limit, DEFAULT_MAX_ATTEMPTS) * 4,
            name="news_scout_workflow",
            description="News Scout agent gated by Microsoft Decision 1.1 EvalAgent.",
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


async def run_news_scout(
    settings: Settings,
    storage: StorageRepository,
    *,
    site_ids: list[str] | None = None,
    max_items: int = 1,
    force: bool = False,
    foundry_iq: FoundryIQClient | None = None,
    llm: FoundryLLMClient | None = None,
    decision_client: SystemOneDecisionClient | None = None,
    crawler: WebCrawler | None = None,
    now: datetime | None = None,
) -> WorkflowRun:
    """Poll eligible trusted sites (single-flight, max 1 item/run by default) and run MAF evaluation."""
    started_at = utc_now_iso()
    run_id = f"run-news-{uuid.uuid4().hex[:10]}"
    current_dt = now or datetime.now(UTC)

    lease_acquired = await storage.acquire_workflow_lease(
        "news_scout",
        run_id,
        settings.workflow_lease_ttl_seconds,
        now=now,
    )
    if not lease_acquired:
        skipped_run = WorkflowRun(
            id=run_id,
            workflow="news_scout",
            status="succeeded",
            started_at=started_at,
            completed_at=utc_now_iso(),
            revisions=0,
            evaluation=None,
            summary="Skipped: another news_scout run is active",
            artifacts_created=0,
            details={
                "skipped": True,
                "reason": "lease_held",
                "idle": True,
                "nothing_to_do": True,
                "captured_count": 0,
            },
        )
        await storage.save_workflow_heartbeat(skipped_run)
        return skipped_run

    owns_fiq = foundry_iq is None
    owns_llm = False
    owns_decision = False
    fiq = foundry_iq or FoundryIQClient(settings, storage=storage)
    llm_client: FoundryLLMClient | None = llm
    decision: SystemOneDecisionClient | None = decision_client
    web_crawler = crawler or (WebCrawler() if settings.allow_direct_internet else None)

    try:
        # STAGE 1: Poll eligible trusted sites fairly (cooldown + round-robin) and persist site health state.
        goals = await storage.get_goals()
        web_tools = build_news_scout_web_tools(fiq, web_crawler, settings)
        poll_result = await poll_trusted_sites(
            settings=settings,
            storage=storage,
            goals=goals,
            web_tools=web_tools,
            foundry_iq=fiq,
            crawler=web_crawler,
            site_ids=site_ids,
            now=current_dt,
            max_items=max_items,
            force=force,
        )

        # Clean non-error idle short-circuit before invoking MAF/LLM/Eval when 0 new items were captured.
        if not poll_result.captured_items:
            alerts = await storage.list_unreachable_alerts(threshold_days=settings.unreachable_pause_days)
            idle_run = WorkflowRun(
                id=run_id,
                workflow="news_scout",
                status="succeeded",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary="No new items to process (idle)",
                artifacts_created=0,
                details={
                    "idle": True,
                    "nothing_to_do": True,
                    "reason": ("no_eligible_sites" if poll_result.target_site_count == 0 else "no_new_items"),
                    "captured_count": 0,
                    "new_items": 0,
                    "sites_checked": poll_result.target_site_count,
                    "polled_site_ids": poll_result.polled_site_ids,
                    "skipped_paused": poll_result.skipped_paused,
                    "skipped_cooldown": poll_result.skipped_cooldown,
                    "errors": poll_result.errors,
                    "newly_paused_site_ids": poll_result.newly_paused,
                    "active_unreachable_alerts": len(alerts),
                },
            )
            await storage.save_workflow_heartbeat(idle_run)
            return idle_run

        if llm_client is None:
            llm_client = FoundryLLMClient(settings)
            owns_llm = True
        if decision is None:
            decision = SystemOneDecisionClient(settings)
            owns_decision = True

        workflow, _agent, eval_agent = build_news_scout_workflow(
            llm=llm_client,
            decision_client=decision,
            storage=storage,
            foundry_iq=fiq,
            settings=settings,
            crawler=web_crawler,
        )
        input_path = await storage.write_artifact(
            f"contexts/news_scout/{run_id}/input.json",
            {
                "run_id": run_id,
                "sites_checked": poll_result.target_site_count,
                "polled_site_ids": poll_result.polled_site_ids,
                "skipped_paused": poll_result.skipped_paused,
                "skipped_cooldown": poll_result.skipped_cooldown,
                "errors": poll_result.errors,
                "newly_paused_site_ids": poll_result.newly_paused,
                "captured_items": [
                    {
                        "id": item.id,
                        "site_id": item.site_id,
                        "site_name": item.site_name,
                        "url": item.url,
                        "title": item.title,
                        "summary": item.summary,
                    }
                    for item in poll_result.captured_items
                ],
            },
        )

        # STAGE 2: Execute the MAF workflow (`NewsScoutAgent -> EvalAgent`, bounded at 4 cycles).
        run_result = await workflow.run(
            WorkflowStart(run_id=run_id, workflow_name="news_scout", input_path=input_path)
        )
        outputs = run_result.get_outputs()
        if not outputs or not isinstance(outputs[-1], EvalOutcomeRef):
            raise RuntimeError("News Scout MAF workflow terminated without yielding an EvalOutcomeRef.")
        outcome: EvalOutcomeRef = outputs[-1]

        # STAGE 3: Read the approved draft from durable storage and persist CrawlItems on PASS.
        approved_draft = await storage.read_artifact(outcome.draft_path) or {}
        saved_count = 0
        if outcome.passed:
            refined_by_id: dict[str, dict[str, Any]] = {
                str(entry["id"]): entry
                for entry in (approved_draft.get("captured_items") or [])
                if isinstance(entry, dict) and entry.get("id")
            }
            for item in poll_result.captured_items:
                to_save: CrawlItem = item
                refined = refined_by_id.get(item.id)
                if refined is not None:
                    refined_summary = clean_summary(refined.get("summary"), fallback="", max_len=500)
                    if len(refined_summary) >= 20:
                        to_save = to_save.model_copy(update={"summary": refined_summary})
                await storage.save_crawl_item(to_save)
                saved_count += 1

        # STAGE 4: Record evaluation outcome and check recurring eval trends.
        eval_trend_summary: dict[str, Any] | None = None
        if eval_agent.evaluations:
            eval_trend_summary = await record_eval_run_and_check_trends(
                storage,
                llm_client,
                settings,
                workflow_name="news_scout",
                agent_name="news_scout",
                run_id=run_id,
                evaluations=eval_agent.evaluations,
                base_instructions=NEWS_SCOUT_INSTRUCTIONS,
            )

        # STAGE 5: Save durable WorkflowRun audit record.
        alerts = await storage.list_unreachable_alerts(threshold_days=settings.unreachable_pause_days)
        run = WorkflowRun(
            id=run_id,
            workflow="news_scout",
            status=outcome.status,
            started_at=started_at,
            completed_at=utc_now_iso(),
            revisions=outcome.evaluation.revisions,
            evaluation=outcome.evaluation,
            summary=str(
                approved_draft.get("summary") or f"News Scout completed ({saved_count} new items saved)."
            ),
            artifacts_created=saved_count,
            details={
                "idle": False,
                "nothing_to_do": False,
                "captured_count": saved_count,
                "sites_checked": poll_result.target_site_count,
                "polled_site_ids": poll_result.polled_site_ids,
                "skipped_paused": poll_result.skipped_paused,
                "skipped_cooldown": poll_result.skipped_cooldown,
                "new_items": saved_count,
                "errors": poll_result.errors,
                "newly_paused_site_ids": poll_result.newly_paused,
                "active_unreachable_alerts": len(alerts),
                "input_path": input_path,
                "draft_path": outcome.draft_path,
                "eval_path": outcome.eval_path,
                "trace": outcome.trace,
                "eval_trend": eval_trend_summary,
            },
        )
        await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
        return run
    finally:
        try:
            if owns_fiq:
                await fiq.close()
            if owns_llm and llm_client is not None:
                await llm_client.close()
            if owns_decision and decision is not None:
                await decision.close()
        finally:
            await storage.release_workflow_lease("news_scout", run_id, now=now)
