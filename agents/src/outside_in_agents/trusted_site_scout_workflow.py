"""Trusted Site Scout workflow (`TrustedSiteScoutAgent -> EvalAgent`, up to 4 bounded passes).

Lifecycle:
1. Inspect unknown outbound public domains from crawled storage using Web IQ / vetting tools.
2. Stage the vetted candidate dossier on disk and run the MAF `TrustedSiteScoutAgent -> EvalAgent` loop.
3. On Decision-1.1 approval, persist approved candidate `SiteRecord`s (`status="suggested"`) and run receipt.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent_framework import Workflow, WorkflowBuilder

from outside_in_agents.eval import (
    DEFAULT_MAX_ATTEMPTS,
    EvalAgent,
    EvalOutcomeRef,
    WorkflowStart,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.crawl_support import collect_and_inspect_candidates
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.models import SiteRecord, WorkflowRun, utc_now_iso
from outside_in_agents.helpers.site_trust import TLSCertificateInfo
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.storage_tools import build_trusted_site_scout_storage_tools
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.helpers.web_crawler import WebCrawler
from outside_in_agents.helpers.web_iq_tools import build_trusted_site_scout_web_tools
from outside_in_agents.trusted_site_scout_agent import TrustedSiteScoutAgent

EVAL_INSTRUCTIONS = (
    "Evaluate the Trusted Site Scout suggestion manifest stored on disk. Verify that: "
    "(1) `suggestions` is a list of candidate site objects each containing `domain`, `url`, `name`, "
    "`description`, `goal_relevance_score`, `ai_slop_risk`, and `plagiarism_risk`; "
    "(2) every suggested site is relevant to the owner's industry focus and stated goals; "
    "(3) all text is written in the owner's configured language; and "
    "(4) zero suggested sites have `high` AI-slop risk or `high` plagiarism risk, and all active "
    "`trusted_site_scout` Storage addendums are honored."
)


def build_trusted_site_scout_workflow(
    *,
    llm: FoundryLLMClient,
    decision_client: SystemOneDecisionClient,
    storage: StorageRepository,
    foundry_iq: FoundryIQClient,
    settings: Settings,
    crawler: WebCrawler | None = None,
    max_attempts: int | None = None,
) -> tuple[Workflow, TrustedSiteScoutAgent, EvalAgent]:
    """Build the MAF graph: `TrustedSiteScoutAgent -> EvalAgent` with conditional retry up to 4 cycles."""
    limit = max_attempts if max_attempts is not None else settings.max_eval_attempts
    storage_tools = build_trusted_site_scout_storage_tools(storage)
    web_tools = build_trusted_site_scout_web_tools(foundry_iq, crawler, storage, settings)
    agent = TrustedSiteScoutAgent(llm=llm, storage_tools=storage_tools, web_tools=web_tools)
    evaluator = EvalAgent(
        eval_instructions=EVAL_INSTRUCTIONS,
        decision_client=decision_client,
        storage=storage,
        max_attempts=limit,
        executor_id="trusted_site_scout_eval",
    )
    workflow = (
        WorkflowBuilder(
            start_executor=agent,
            max_iterations=max(limit, DEFAULT_MAX_ATTEMPTS) * 4,
            name="trusted_site_scout_workflow",
            description="Trusted Site Scout agent gated by Microsoft Decision 1.1 EvalAgent.",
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


async def run_trusted_site_scout(
    settings: Settings,
    storage: StorageRepository,
    *,
    foundry_iq: FoundryIQClient | None = None,
    llm: FoundryLLMClient | None = None,
    decision_client: SystemOneDecisionClient | None = None,
    crawler: WebCrawler | None = None,
    cert_overrides: dict[str, TLSCertificateInfo] | None = None,
    filing_evidence_overrides: dict[str, list[dict[str, Any]]] | None = None,
) -> WorkflowRun:
    """Discover and vet new public candidate websites via MAF `TrustedSiteScoutAgent -> EvalAgent`."""
    started_at = utc_now_iso()
    run_id = f"run-scout-{uuid.uuid4().hex[:10]}"

    owns_fiq = foundry_iq is None
    owns_llm = llm is None
    owns_decision = decision_client is None
    fiq = foundry_iq or FoundryIQClient(settings, storage=storage)
    llm_client = llm or FoundryLLMClient(settings)
    decision = decision_client or SystemOneDecisionClient(settings)
    web_crawler = crawler or (WebCrawler() if settings.allow_direct_internet else None)

    try:
        # STAGE 1: Inspect candidate outbound domains via Web IQ / vetting + auto-approval checks.
        workflow, agent, _evaluator = build_trusted_site_scout_workflow(
            llm=llm_client,
            decision_client=decision,
            storage=storage,
            foundry_iq=fiq,
            settings=settings,
            crawler=web_crawler,
        )
        inspected, rejected, total_candidates = await collect_and_inspect_candidates(
            storage=storage,
            web_tools=agent.web_tools,
            settings=settings,
            cert_overrides=cert_overrides,
            filing_evidence_overrides=filing_evidence_overrides,
        )
        input_path = await storage.write_artifact(
            f"contexts/trusted_site_scout/{run_id}/input.json",
            {
                "run_id": run_id,
                "candidates_evaluated": total_candidates,
                "inspected_candidates": inspected,
                "rejected_candidates": rejected,
            },
        )

        # STAGE 2: Execute the MAF workflow (`TrustedSiteScoutAgent -> EvalAgent`, bounded at 4 cycles).
        run_result = await workflow.run(
            WorkflowStart(run_id=run_id, workflow_name="trusted_site_scout", input_path=input_path)
        )
        outputs = run_result.get_outputs()
        if not outputs or not isinstance(outputs[-1], EvalOutcomeRef):
            raise RuntimeError(
                "Trusted Site Scout MAF workflow terminated without yielding an EvalOutcomeRef."
            )
        outcome: EvalOutcomeRef = outputs[-1]

        # STAGE 3: Read approved sites from durable storage, persist, and immediately sync Web IQ
        # whenever any site qualified for automatic trusted promotion.
        approved_draft: dict[str, Any] = await storage.read_artifact(outcome.draft_path) or {}
        saved_count = 0
        auto_approved_sites: list[SiteRecord] = []
        suggested_sites: list[SiteRecord] = []
        web_iq_synced = False
        web_iq_sync_detail: dict[str, Any] | None = None

        if outcome.passed:
            for raw_site in approved_draft.get("suggestions") or []:
                site_obj = SiteRecord.model_validate(raw_site)
                await storage.save_site(site_obj)
                saved_count += 1
                if site_obj.status == "trusted" and site_obj.auto_approved:
                    auto_approved_sites.append(site_obj)
                else:
                    suggested_sites.append(site_obj)

            if auto_approved_sites:
                all_sites = await storage.list_sites()
                allowed_domains = sorted({s.domain.lower() for s in all_sites if s.status == "trusted"})
                blocked_domains = sorted({s.domain.lower() for s in all_sites if s.status == "excluded"})
                web_iq_sync_detail = await fiq.sync_web_iq_domains(allowed_domains, blocked_domains)
                web_iq_synced = bool(
                    web_iq_sync_detail.get("synced", True) if isinstance(web_iq_sync_detail, dict) else True
                )

        # STAGE 4: Persist durable WorkflowRun audit receipt.
        run = WorkflowRun(
            id=run_id,
            workflow="trusted_site_scout",
            status=outcome.status,
            started_at=started_at,
            completed_at=utc_now_iso(),
            revisions=outcome.evaluation.revisions,
            evaluation=outcome.evaluation,
            summary=str(
                approved_draft.get("summary")
                or (
                    f"Trusted Source Scout auto-approved {len(auto_approved_sites)} site(s) and "
                    f"suggested {len(suggested_sites)} new site(s)."
                )
            ),
            artifacts_created=saved_count,
            details={
                "candidates_evaluated": total_candidates,
                "suggestions_saved": len(suggested_sites),
                "auto_approved_count": len(auto_approved_sites),
                "auto_approved_domains": [s.domain for s in auto_approved_sites],
                "auto_approved_rules": {s.domain: s.auto_approval_rule for s in auto_approved_sites},
                "web_iq_synced": web_iq_synced,
                "web_iq_sync_detail": web_iq_sync_detail,
                "rejected_candidates": rejected,
                "input_path": input_path,
                "draft_path": outcome.draft_path,
                "eval_path": outcome.eval_path,
                "trace": outcome.trace,
            },
        )
        await storage.save_workflow_run(run)
        return run
    finally:
        if owns_fiq:
            await fiq.close()
        if owns_llm:
            await llm_client.close()
        if owns_decision:
            await decision.close()
