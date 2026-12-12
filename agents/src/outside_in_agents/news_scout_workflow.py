"""News Scout workflow (`NewsScoutAgent -> EvalAgent`, up to 4 bounded review passes).

Lifecycle:
1. Acquire a distributed single-flight `"news_scout"` lease (skipping cleanly if held).
2. Read owner goals (`goals[]` facets) and active trusted domains (`status == "trusted"` and
   `in_web_iq`), select at most `max_items` (default 1) due facet in fair oldest-swept-first
   round-robin order respecting the 24h per-facet cooldown, and short-circuit cleanly with
   zero WebSearch/LLM/Eval calls when idle.
3. Run the MAF `NewsScoutAgent -> EvalAgent` cyclic loop (up to 4 cycles) executing Foundry
   Responses API `web_search` across trusted `allowed_domains` (chunked at <= 100) with
   deterministic `url_citation` + trusted-domain code guardrails.
4. On pass (or final cycle):
   - Atomically upsert verified `EvidenceRecord`s into the Evidence Ledger (deduplicated by
     normalized URL + claim hash),
   - Run 1 unrestricted Open Companion `web_search` routing non-trusted cited domains to the
     Trusted Source Scout candidate queue (NEVER to the Evidence Ledger),
   - Persist `FacetSweepRecord` with `web_search_requests` and token telemetry,
   - Record per-facet 24h cooldown, eval trends, and the durable `WorkflowRun` audit record.
"""

from __future__ import annotations

import logging
import uuid
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from typing import Any

from agent_framework import Workflow, WorkflowBuilder

from outside_in_agents.eval import (
    DEFAULT_MAX_ATTEMPTS,
    EvalAgent,
    EvalOutcomeRef,
    WorkflowStart,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.crawl_support import DueFacet, select_due_facets
from outside_in_agents.helpers.eval_trends import record_eval_run_and_check_trends
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.models import (
    EvaluationResult,
    EvidenceRecord,
    FacetCooldownRecord,
    FacetSweepRecord,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.helpers.observability import set_span_attributes, start_workflow_span
from outside_in_agents.helpers.storage import StorageRepository, facet_key_for
from outside_in_agents.helpers.storage_tools import build_news_scout_storage_tools
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.helpers.web_iq_tools import build_news_scout_web_tools
from outside_in_agents.helpers.web_search_client import CompanionSearchResult, WebSearchClient
from outside_in_agents.news_scout_agent import NEWS_SCOUT_INSTRUCTIONS, NewsScoutAgent

logger = logging.getLogger(__name__)
DecisionClient = SystemOneDecisionClient

EVAL_INSTRUCTIONS = (
    "Evaluate the News Scout daily Web IQ facet sweep draft stored on disk. Verify that: "
    "(1) the structured evidence format is complete (`facet`, `sweep_run_id`, `summary`, and `evidence` "
    "list where each record includes `id`, `claim`, `quote`, `url`, `title`, `domain`, "
    "`reported_published_at`, and `development_hint`); "
    "(2) every claim is backed by a verified `url_citation` pointing to a trusted domain and a short "
    "verbatim quote extracted from that source (or accurately reports an empty `evidence` list when no "
    "new trusted developments appeared in the time window); "
    "(3) the captured evidence and summary clearly align with the target owner goal facet and industry "
    "focus; "
    "(4) all user-facing prose is written in the owner's configured language; and "
    "(5) core Web IQ provenance constraints and every active `news_scout` Storage addendum are followed."
)


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    return value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _format_iso_utc(dt: datetime) -> str:
    return _as_utc(dt).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def build_news_scout_workflow(
    *,
    web_search_client: WebSearchClient,
    decision_client: SystemOneDecisionClient,
    storage: StorageRepository,
    settings: Settings,
    llm: FoundryLLMClient | None = None,
    max_attempts: int | None = None,
) -> tuple[Workflow, NewsScoutAgent, EvalAgent]:
    """Build the MAF graph: `NewsScoutAgent -> EvalAgent` with conditional retry up to 4 cycles."""
    limit = max_attempts if max_attempts is not None else settings.max_eval_attempts
    storage_tools = build_news_scout_storage_tools(storage)
    web_tools = build_news_scout_web_tools(web_search_client, settings)
    agent = NewsScoutAgent(
        web_search_client=web_search_client,
        storage_tools=storage_tools,
        web_tools=web_tools,
        llm=llm,
    )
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
            description="News Scout Web IQ facet sweep agent gated by Microsoft Decision 1.1 EvalAgent.",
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
    facets: list[str] | None = None,
    max_items: int = 1,
    force: bool = False,
    foundry_iq: FoundryIQClient | None = None,
    llm: FoundryLLMClient | None = None,
    decision_client: DecisionClient | None = None,
    web_search_client: WebSearchClient | None = None,
    crawler: Any | None = None,
    now: datetime | None = None,
) -> WorkflowRun:
    """Sweep due owner goal facet(s) via Foundry Web IQ (`web_search`) with single-flight leasing."""
    _ = foundry_iq, crawler  # Accepted for signature compatibility; Web IQ runs via WebSearchClient.
    started_at = utc_now_iso()
    run_id = f"run-news-{uuid.uuid4().hex[:10]}"
    current_dt = _as_utc(now)
    effective_max_items = max(1, int(max_items))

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
                "evidence_added": 0,
                "captured_count": 0,
            },
        )
        await storage.save_workflow_heartbeat(skipped_run)
        return skipped_run

    owns_ws = False
    owns_llm = False
    owns_decision = False
    ws_client: WebSearchClient | None = web_search_client
    llm_client: FoundryLLMClient | None = llm
    decision: SystemOneDecisionClient | None = decision_client

    span_stack = ExitStack()
    span_exc: tuple[Any, Any, Any] = (None, None, None)
    try:
        # STAGE 1: Load goals (facets), cooldowns, and active trusted Web IQ `allowed_domains`.
        goals = await storage.get_goals()
        all_sites = await storage.list_sites()
        site_id_filter = {sid.strip() for sid in (site_ids or []) if sid and sid.strip()}

        if site_id_filter:
            trusted_sites = [
                s for s in all_sites if s.status == "trusted" and s.in_web_iq and s.id in site_id_filter
            ]
        else:
            trusted_sites = [s for s in all_sites if s.status == "trusted" and s.in_web_iq and not s.paused]

        trusted_domains = [s.domain for s in trusted_sites]
        all_trusted_domains = [s.domain for s in all_sites if s.status == "trusted"]
        domain_to_site_id = {s.domain: s.id for s in trusted_sites}
        excluded_domains = [s.domain for s in all_sites if s.status == "excluded"]

        cooldowns = await storage.get_facet_cooldowns()
        requested_facets = [f.strip() for f in (facets or []) if f and f.strip()] or None
        due_facets = select_due_facets(
            goals,
            cooldowns,
            cooldown_hours=settings.facet_sweep_cooldown_hours,
            now=current_dt,
            force=bool(force or requested_facets),
            target_facets=requested_facets,
        )
        # Allow explicit ad-hoc facet text overrides even if not verbatim in `goals.goals`.
        if requested_facets and not due_facets:
            due_facets = [
                DueFacet(
                    facet=facet_text,
                    facet_key=facet_key_for(facet_text),
                    cooldown=cooldowns.get(facet_key_for(facet_text)),
                )
                for facet_text in requested_facets
            ]
        selected_facets = due_facets[:effective_max_items]

        # Clean non-error idle short-circuit BEFORE constructing/calling WebSearch, LLM, or Eval!
        if not trusted_domains or not selected_facets:
            idle_reason = "no_trusted_domains" if not trusted_domains else "no_due_facets"
            idle_summary = (
                "No active trusted Web IQ domains configured (idle)"
                if not trusted_domains
                else "No goal facets due for daily sweep (idle)"
            )
            idle_run = WorkflowRun(
                id=run_id,
                workflow="news_scout",
                status="succeeded",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary=idle_summary,
                artifacts_created=0,
                details={
                    "idle": True,
                    "nothing_to_do": True,
                    "reason": idle_reason,
                    "trusted_domains_count": len(trusted_domains),
                    "facets_total": len(goals.goals),
                    "evidence_added": 0,
                    "captured_count": 0,
                    "web_search_requests": 0,
                },
            )
            await storage.save_workflow_heartbeat(idle_run)
            return idle_run

        workflow_span = span_stack.enter_context(
            start_workflow_span(
                "news_scout",
                **{
                    "outside_in.run_id": run_id,
                    "outside_in.facets_selected": len(selected_facets),
                    "outside_in.trusted_domains_count": len(trusted_domains),
                },
            )
        )

        if ws_client is None:
            ws_client = WebSearchClient(settings)
            owns_ws = True
        if llm_client is None:
            llm_client = FoundryLLMClient(settings)
            owns_llm = True
        if decision is None:
            decision = SystemOneDecisionClient(settings)
            owns_decision = True

        window_start = current_dt - timedelta(
            hours=settings.facet_sweep_cooldown_hours + settings.facet_sweep_overlap_hours
        )
        window_start_iso = _format_iso_utc(window_start)
        now_iso = _format_iso_utc(current_dt)
        owner_context = f"{goals.owner_name} — {goals.industry_focus}"

        # STAGE 2: Execute MAF cyclic workflow (`NewsScoutAgent -> EvalAgent`, up to 4 cycles) per due facet.
        all_evaluations: list[EvaluationResult] = []
        combined_trace: list[dict[str, Any]] = []
        sweep_records: list[FacetSweepRecord] = []
        total_evidence_added = 0
        total_deduped = 0
        total_dropped_uncited = 0
        total_dropped_untrusted = 0
        total_consulted_sources = 0
        total_ws_requests = 0
        total_companion_ws_requests = 0
        total_domain_chunks = 0
        all_companion_domains: list[str] = []
        companion_search_errors: list[str] = []
        total_revisions = 0
        any_failed = False
        last_outcome: EvalOutcomeRef | None = None
        last_input_path = ""
        last_summary = ""

        for due_facet in selected_facets:
            sweep_started_dt = current_dt
            sweep_run_id = f"sweep-{uuid.uuid4().hex[:10]}"
            input_path = await storage.write_artifact(
                f"contexts/news_scout/{run_id}/{sweep_run_id}.json",
                {
                    "run_id": run_id,
                    "sweep_run_id": sweep_run_id,
                    "facet": due_facet.facet,
                    "facet_key": due_facet.facet_key,
                    "owner_context": owner_context,
                    "language": goals.language,
                    "window_start": window_start_iso,
                    "now": now_iso,
                    "trusted_domains": trusted_domains,
                    "domain_to_site_id": domain_to_site_id,
                    "excluded_domains": excluded_domains,
                },
            )
            last_input_path = input_path

            workflow, _agent, eval_agent = build_news_scout_workflow(
                web_search_client=ws_client,
                decision_client=decision,
                storage=storage,
                settings=settings,
                llm=llm_client,
            )
            run_result = await workflow.run(
                WorkflowStart(run_id=run_id, workflow_name="news_scout", input_path=input_path)
            )
            outputs = run_result.get_outputs()
            if not outputs or not isinstance(outputs[-1], EvalOutcomeRef):
                raise RuntimeError("News Scout MAF workflow terminated without yielding an EvalOutcomeRef.")
            outcome: EvalOutcomeRef = outputs[-1]
            last_outcome = outcome

            batch_evals = eval_agent.evaluations or outcome.evaluations or [outcome.evaluation]
            all_evaluations.extend(batch_evals)
            total_revisions += outcome.evaluation.revisions
            if not outcome.passed:
                any_failed = True
            for entry in outcome.trace:
                combined_trace.append({"sweep_run_id": sweep_run_id, "facet": due_facet.facet, **entry})

            approved_draft: dict[str, Any] = await storage.read_artifact(outcome.draft_path) or {}
            last_summary = str(approved_draft.get("summary") or "").strip()

            # STAGE 3 (On pass or final cycle):
            # 1. Atomically upsert verified EvidenceRecords into Evidence Ledger (deduped).
            raw_evidence = approved_draft.get("evidence") or []
            evidence_models = [
                EvidenceRecord.model_validate(item) for item in raw_evidence if isinstance(item, dict)
            ]
            inserted_evidence, deduped_count = await storage.upsert_evidence_records(evidence_models)

            # 2. Run 1 Open Companion `web_search` (NEVER written to Evidence Ledger!).
            # Non-fatal so newly upserted EvidenceRecords are never orphaned if companion search
            # or candidate enqueueing fails; sweep record & facet cooldown always persist.
            hints = [
                str(h).strip() for h in (approved_draft.get("development_hints") or []) if str(h).strip()
            ]
            companion_hints = hints or [due_facet.facet]
            companion_result = CompanionSearchResult()
            enqueued_domains: list[str] = []
            try:
                companion_result = await ws_client.run_open_companion_search(
                    facet=due_facet.facet,
                    development_hints=companion_hints,
                    owner_context=owner_context,
                    trusted_domains=all_trusted_domains,
                    excluded_domains=excluded_domains,
                    window_start=window_start,
                    sweep_run_id=sweep_run_id,
                    now=current_dt,
                )
                enqueued_candidates = await storage.enqueue_companion_candidates(companion_result.candidates)
                enqueued_domains = [c.domain for c in enqueued_candidates]
            except Exception as exc:
                err_msg = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "Open companion search failed for sweep %s (facet=%r); continuing with empty "
                    "companion result so sweep record and cooldown persist: %s",
                    sweep_run_id,
                    due_facet.facet,
                    err_msg,
                )
                companion_search_errors.append(err_msg)
                companion_result = CompanionSearchResult()
                enqueued_domains = []

            # 3. Persist FacetSweepRecord with full request & token telemetry (`clustered=False`).
            sweep_ws_requests = int(approved_draft.get("web_search_requests") or 0)
            sweep_input_tokens = int(approved_draft.get("input_tokens") or 0) + companion_result.input_tokens
            sweep_output_tokens = (
                int(approved_draft.get("output_tokens") or 0) + companion_result.output_tokens
            )
            sweep_reasoning_tokens = (
                int(approved_draft.get("reasoning_tokens") or 0) + companion_result.reasoning_tokens
            )
            dropped_uncited = int(approved_draft.get("dropped_uncited_count") or 0)
            dropped_untrusted = int(approved_draft.get("dropped_untrusted_count") or 0)
            consulted_count = int(approved_draft.get("consulted_sources_count") or 0)
            domain_chunks = int(approved_draft.get("domain_chunks") or 0)
            allowed_domains_used = list(approved_draft.get("allowed_domains") or trusted_domains)

            sweep_record = FacetSweepRecord(
                id=sweep_run_id,
                facet=due_facet.facet,
                facet_key=due_facet.facet_key,
                started_at=sweep_started_dt,
                completed_at=current_dt,
                window_start=window_start,
                allowed_domains=allowed_domains_used,
                domain_chunks=domain_chunks,
                web_search_requests=sweep_ws_requests,
                companion_web_search_requests=companion_result.web_search_requests,
                input_tokens=sweep_input_tokens,
                output_tokens=sweep_output_tokens,
                reasoning_tokens=sweep_reasoning_tokens,
                evidence_ids=[ev.id for ev in inserted_evidence],
                dropped_uncited_count=dropped_uncited,
                dropped_untrusted_count=dropped_untrusted,
                deduped_count=deduped_count,
                consulted_sources_count=consulted_count,
                companion_candidate_domains=enqueued_domains,
                clustered=False,
            )
            await storage.save_sweep_run(sweep_record)
            sweep_records.append(sweep_record)

            # 4. Record 24h facet cooldown.
            await storage.record_facet_sweep_cooldown(
                FacetCooldownRecord(
                    facet=due_facet.facet,
                    facet_key=due_facet.facet_key,
                    last_swept_at=current_dt,
                    last_sweep_run_id=sweep_run_id,
                    last_evidence_count=len(inserted_evidence),
                    last_web_search_requests=sweep_ws_requests + companion_result.web_search_requests,
                )
            )

            total_evidence_added += len(inserted_evidence)
            total_deduped += deduped_count
            total_dropped_uncited += dropped_uncited
            total_dropped_untrusted += dropped_untrusted
            total_consulted_sources += consulted_count
            total_ws_requests += sweep_ws_requests
            total_companion_ws_requests += companion_result.web_search_requests
            total_domain_chunks += domain_chunks
            all_companion_domains.extend(enqueued_domains)

        # STAGE 4: Record evaluation outcome and check recurring eval trends.
        eval_trend_summary: dict[str, Any] | None = None
        if all_evaluations:
            eval_trend_summary = await record_eval_run_and_check_trends(
                storage,
                llm_client,
                settings,
                workflow_name="news_scout",
                agent_name="news_scout",
                run_id=run_id,
                evaluations=all_evaluations,
                base_instructions=NEWS_SCOUT_INSTRUCTIONS,
            )

        # STAGE 5: Save durable WorkflowRun audit record.
        primary_sweep = sweep_records[0]
        final_status = "needs_review" if any_failed else "succeeded"
        run_summary = last_summary or (
            f"News Scout swept {len(sweep_records)} goal facet(s): added {total_evidence_added} "
            f"evidence claim(s) ({total_deduped} deduped, {total_dropped_uncited} uncited dropped, "
            f"{total_dropped_untrusted} untrusted dropped) and queued {len(all_companion_domains)} "
            "companion candidate domain(s)."
        )
        run = WorkflowRun(
            id=run_id,
            workflow="news_scout",
            status=final_status,
            started_at=started_at,
            completed_at=utc_now_iso(),
            revisions=total_revisions,
            evaluation=last_outcome.evaluation if last_outcome is not None else None,
            summary=run_summary,
            artifacts_created=total_evidence_added,
            details={
                "idle": False,
                "nothing_to_do": False,
                "facet": primary_sweep.facet,
                "facet_key": primary_sweep.facet_key,
                "facets_swept": [rec.facet for rec in sweep_records],
                "sweep_run_id": primary_sweep.id,
                "sweep_run_ids": [rec.id for rec in sweep_records],
                "evidence_added": total_evidence_added,
                "captured_count": total_evidence_added,
                "deduped_count": total_deduped,
                "dropped_uncited": total_dropped_uncited,
                "dropped_untrusted": total_dropped_untrusted,
                "consulted_sources_count": total_consulted_sources,
                "domain_chunks": total_domain_chunks,
                "web_search_requests": total_ws_requests,
                "companion_web_search_requests": total_companion_ws_requests,
                "companion_candidates_enqueued": len(all_companion_domains),
                "companion_candidate_domains": all_companion_domains,
                "companion_search_error": (
                    "; ".join(companion_search_errors) if companion_search_errors else None
                ),
                "trusted_domains_count": len(trusted_domains),
                "input_path": last_input_path,
                "draft_path": last_outcome.draft_path if last_outcome is not None else "",
                "eval_path": last_outcome.eval_path if last_outcome is not None else "",
                "trace": combined_trace,
                "eval_trend": eval_trend_summary,
            },
        )
        await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
        set_span_attributes(
            workflow_span,
            {
                "outside_in.run_id": run.id,
                "outside_in.status": run.status,
                "outside_in.artifacts_created": run.artifacts_created,
                "outside_in.idle": False,
                "outside_in.revisions": run.revisions,
                "outside_in.eval.passed": (run.evaluation.passed if run.evaluation is not None else None),
                "outside_in.facet": primary_sweep.facet,
                "outside_in.web_search.num_requests": (total_ws_requests + total_companion_ws_requests),
                "outside_in.evidence_added": total_evidence_added,
                "outside_in.companion_candidates_enqueued": len(all_companion_domains),
            },
        )
        return run
    except BaseException as exc:
        span_exc = (type(exc), exc, exc.__traceback__)
        raise
    finally:
        span_stack.__exit__(*span_exc)
        try:
            if owns_ws and ws_client is not None:
                await ws_client.close()
            if owns_llm and llm_client is not None:
                await llm_client.close()
            if owns_decision and decision is not None:
                await decision.close()
        finally:
            await storage.release_workflow_lease("news_scout", run_id, now=now)
