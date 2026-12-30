"""Trusted Site Scout workflow (`TrustedSiteScoutAgent -> EvalAgent`, up to 4 bounded passes).

Lifecycle:
1. Acquire a single-flight `"trusted_site_scout"` workflow lease (skipping cleanly if active).
2. Merge unconsumed open-companion search candidates (`storage.list_companion_candidates`) with
   outbound-link candidates from trusted sites, enforcing 24h candidate cooldowns and a single-item
   cap (`max_items=1` by default).
3. Vet candidates via Foundry Web IQ (`WebSearchClient.inspect_candidate_domain`) or safe crawler,
   preserving `.gov` strict suffix verification, Fortune 500 TLS <-> `.gov` filing verification,
   and bounded parent-link auto-approval (`depth <= 1`, per-parent cap `<= 10`).
4. Run the MAF `TrustedSiteScoutAgent -> EvalAgent` cyclic loop (up to 4 passes).
5. On Decision-1.1 approval, persist `SiteRecord`s (`status="trusted", in_web_iq=True` for
   auto-approved sites — directly included in News Scout's `allowed_domains` — or
   `status="suggested"` for owner review), mark companion candidates consumed, and record eval
   trends and the durable `WorkflowRun` receipt.
"""

from __future__ import annotations

import json
import uuid
from contextlib import ExitStack
from dataclasses import dataclass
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
from outside_in_agents.helpers.crawl_support import normalize_domain, site_id_for_domain
from outside_in_agents.helpers.eval_trends import record_eval_run_and_check_trends
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.models import (
    CandidateInspectionRecord,
    SiteRecord,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.helpers.observability import set_span_attributes, start_workflow_span
from outside_in_agents.helpers.site_trust import TLSCertificateInfo, evaluate_site_auto_approval
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.storage_tools import build_trusted_site_scout_storage_tools
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.helpers.web_crawler import UnsafeUrlError, WebCrawler, validate_public_url
from outside_in_agents.helpers.web_iq_tools import WebIQToolSet, build_trusted_site_scout_web_tools
from outside_in_agents.helpers.web_search_client import WebSearchClient
from outside_in_agents.trusted_site_scout_agent import (
    TRUSTED_SITE_SCOUT_INSTRUCTIONS,
    TrustedSiteScoutAgent,
)

DecisionClient = SystemOneDecisionClient

EVAL_INSTRUCTIONS = (
    "Evaluate the Trusted Site Scout suggestion manifest stored on disk. Verify that: "
    "(1) `suggestions` is a list of candidate site objects each containing `domain`, `url`, `name`, "
    "`description`, `goal_relevance_score`, `ai_slop_risk`, and `plagiarism_risk`; "
    "(2) every suggested site is relevant to the owner's industry focus and stated goals; "
    "(3) all text is written in the owner's configured language; and "
    "(4) zero suggested sites have `high` AI-slop risk or `high` plagiarism risk, and all active "
    "`trusted_site_scout` Storage addendums are honored."
)


def _as_utc(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        dt = value
    return dt.astimezone(UTC) if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


@dataclass(slots=True)
class _CandidateEntry:
    domain: str
    url: str
    parent_site_id: str | None
    discovered_from: str
    discovered_at: datetime
    order_idx: int
    prev_inspection: CandidateInspectionRecord | None
    source_kind: str
    discovered_from_facet: str | None
    companion_domain: str | None = None


async def _select_candidate_entries(
    *,
    storage: StorageRepository,
    settings: Settings,
    max_candidates: int = 1,
    force: bool = False,
    now: datetime,
) -> tuple[list[_CandidateEntry], list[SiteRecord], dict[str, SiteRecord], list[str]]:
    """Select up to `max_candidates` eligible companion/outbound candidates (storage-only)."""
    current_dt = _as_utc(now) or datetime.now(UTC)
    effective_max = max(1, int(max_candidates))

    existing_sites = await storage.list_sites()
    sites_by_id = {s.id: s for s in existing_sites}
    known_domains = {normalize_domain(s.domain) for s in existing_sites}
    known_domains |= {normalize_domain(s.domain).removeprefix("www.") for s in existing_sites}

    inspections = await storage.get_candidate_inspections()
    candidates_by_domain: dict[str, _CandidateEntry] = {}
    consumed_during_screening: list[str] = []

    # Source 1: Unconsumed open-companion search candidates from News Scout.
    companion_candidates = await storage.list_companion_candidates(unconsumed_only=True)
    for comp_idx, comp in enumerate(companion_candidates):
        try:
            safe_url = validate_public_url(comp.url, resolve_dns=False)
        except UnsafeUrlError:
            await storage.mark_companion_candidate_consumed(comp.domain, consumed_at=current_dt)
            consumed_during_screening.append(comp.domain)
            continue
        domain = normalize_domain(safe_url)
        bare = domain.removeprefix("www.")
        if not domain or domain in known_domains or bare in known_domains:
            await storage.mark_companion_candidate_consumed(comp.domain, consumed_at=current_dt)
            consumed_during_screening.append(comp.domain)
            continue
        prev_inspection = inspections.get(domain) or inspections.get(bare) or inspections.get(f"www.{bare}")
        if not force and prev_inspection is not None:
            cooldown_until = _as_utc(prev_inspection.cooldown_until)
            if cooldown_until is not None and cooldown_until > current_dt:
                continue
        if domain not in candidates_by_domain:
            facet_clean = (comp.facet or "").strip() or None
            discovered_label = (
                f"Open companion search ({facet_clean[:80]})" if facet_clean else "Open companion search"
            )
            candidates_by_domain[domain] = _CandidateEntry(
                domain=domain,
                url=safe_url,
                parent_site_id=None,
                discovered_from=discovered_label,
                discovered_at=_as_utc(comp.discovered_at) or current_dt,
                order_idx=comp_idx,
                prev_inspection=prev_inspection,
                source_kind="companion_search",
                discovered_from_facet=facet_clean,
                companion_domain=comp.domain,
            )

    # Source 2: Outbound-link candidates discovered on crawled pages from trusted sites.
    crawl_items = await storage.list_crawl_items()
    oldest_first_crawls = sorted(
        crawl_items,
        key=lambda item: (
            _as_utc(item.crawled_at) or datetime.min.replace(tzinfo=UTC),
            item.id,
        ),
    )
    for item in oldest_first_crawls:
        crawl_ts = _as_utc(item.crawled_at) or datetime.min.replace(tzinfo=UTC)
        for link_idx, link in enumerate(item.outbound_links):
            try:
                safe_url = validate_public_url(link, resolve_dns=False)
            except UnsafeUrlError:
                continue
            domain = normalize_domain(safe_url)
            bare = domain.removeprefix("www.")
            if not domain or domain in known_domains or bare in known_domains:
                continue
            prev_inspection = (
                inspections.get(domain) or inspections.get(bare) or inspections.get(f"www.{bare}")
            )
            if not force and prev_inspection is not None:
                cooldown_until = _as_utc(prev_inspection.cooldown_until)
                if cooldown_until is not None and cooldown_until > current_dt:
                    continue
            if domain not in candidates_by_domain:
                candidates_by_domain[domain] = _CandidateEntry(
                    domain=domain,
                    url=safe_url,
                    parent_site_id=item.site_id,
                    discovered_from=item.site_name,
                    discovered_at=crawl_ts,
                    order_idx=link_idx,
                    prev_inspection=prev_inspection,
                    source_kind="outbound_link",
                    discovered_from_facet=None,
                )

    ordered_candidates = sorted(
        candidates_by_domain.values(),
        key=lambda entry: (
            0 if entry.prev_inspection is None else 1,
            (
                _as_utc(entry.prev_inspection.last_inspected_at) or datetime.min.replace(tzinfo=UTC)
                if entry.prev_inspection is not None
                else datetime.min.replace(tzinfo=UTC)
            ),
            entry.discovered_at,
            entry.order_idx,
            entry.domain,
        ),
    )
    return ordered_candidates[:effective_max], existing_sites, sites_by_id, consumed_during_screening


async def _inspect_selected_candidates(
    *,
    selected_candidates: list[_CandidateEntry],
    existing_sites: list[SiteRecord],
    sites_by_id: dict[str, SiteRecord],
    consumed_during_screening: list[str],
    storage: StorageRepository,
    web_tools: WebIQToolSet,
    settings: Settings,
    cert_overrides: dict[str, TLSCertificateInfo] | None = None,
    filing_evidence_overrides: dict[str, list[dict[str, Any]]] | None = None,
    now: datetime,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int, list[str]]:
    """Inspect selected candidates via Web IQ / crawler and evaluate deterministic trust rules."""
    current_dt = _as_utc(now) or datetime.now(UTC)
    cooldown_delta = timedelta(hours=max(0, int(settings.site_scout_candidate_cooldown_hours)))
    effective_existing_sites = list(existing_sites)
    if not selected_candidates:
        return [], [], 0, 0, consumed_during_screening

    inspect_tool = next(
        (t for t in web_tools.extras if getattr(t, "name", "") == "inspect_candidate_site"),
        web_tools.extras[0],
    )
    inspected_candidates: list[dict[str, Any]] = []
    rejected_candidates: list[dict[str, Any]] = []
    companion_inspected = 0

    for entry in selected_candidates:
        domain = entry.domain
        candidate_url = entry.url
        parent_site = sites_by_id.get(entry.parent_site_id) if entry.parent_site_id else None
        parent_trusts_links = bool(
            parent_site is not None and parent_site.status == "trusted" and parent_site.trust_linked_sites
        )
        if entry.source_kind == "companion_search":
            companion_inspected += 1

        raw = await inspect_tool(url=candidate_url)
        report = json.loads(raw) if isinstance(raw, str) else raw
        if not report.get("ok"):
            rejected_candidates.append(
                {
                    "domain": domain,
                    "url": candidate_url,
                    "source_kind": entry.source_kind,
                    "discovered_from_facet": entry.discovered_from_facet,
                    "reason": str(report.get("error") or "Candidate inspection failed."),
                }
            )
            await storage.record_candidate_inspection(
                CandidateInspectionRecord(
                    domain=domain,
                    url=candidate_url,
                    last_inspected_at=current_dt,
                    outcome="unreachable",
                    cooldown_until=current_dt + cooldown_delta,
                    source_kind=entry.source_kind,
                    discovered_from_facet=entry.discovered_from_facet,
                ),
                now=current_dt,
            )
            if entry.companion_domain:
                await storage.mark_companion_candidate_consumed(
                    entry.companion_domain, consumed_at=current_dt
                )
                consumed_during_screening.append(entry.companion_domain)
            continue

        ai_slop_risk = report["ai_slop_risk"]
        plagiarism_risk = report["plagiarism_risk"]
        goal_score = int(report["goal_relevance_score"])
        if ai_slop_risk == "high" or plagiarism_risk == "high":
            rejected_candidates.append(
                {
                    "domain": domain,
                    "url": candidate_url,
                    "source_kind": entry.source_kind,
                    "discovered_from_facet": entry.discovered_from_facet,
                    "goal_relevance_score": goal_score,
                    "ai_slop_risk": ai_slop_risk,
                    "plagiarism_risk": plagiarism_risk,
                    "reason": (
                        f"Rejected candidate (relevance={goal_score}, ai_slop={ai_slop_risk}, "
                        f"plagiarism={plagiarism_risk}): {report.get('rationale', '')}"
                    ),
                }
            )
            await storage.record_candidate_inspection(
                CandidateInspectionRecord(
                    domain=domain,
                    url=candidate_url,
                    last_inspected_at=current_dt,
                    outcome="rejected_ai_slop" if ai_slop_risk == "high" else "rejected_plagiarism",
                    cooldown_until=current_dt + cooldown_delta,
                    source_kind=entry.source_kind,
                    discovered_from_facet=entry.discovered_from_facet,
                ),
                now=current_dt,
            )
            if entry.companion_domain:
                await storage.mark_companion_candidate_consumed(
                    entry.companion_domain, consumed_at=current_dt
                )
                consumed_during_screening.append(entry.companion_domain)
            continue

        cert_override = (cert_overrides or {}).get(domain) or (cert_overrides or {}).get(
            domain.removeprefix("www.")
        )
        filing_override = (filing_evidence_overrides or {}).get(domain) or (
            filing_evidence_overrides or {}
        ).get(domain.removeprefix("www."))
        trust_check = await evaluate_site_auto_approval(
            candidate_url,
            parent_site=parent_site,
            settings=settings,
            web_tools=web_tools,
            cert_info=cert_override,
            filing_evidence=filing_override,
            existing_sites=effective_existing_sites,
        )

        if not trust_check.eligible and goal_score < 55:
            rejected_candidates.append(
                {
                    "domain": domain,
                    "url": candidate_url,
                    "source_kind": entry.source_kind,
                    "discovered_from_facet": entry.discovered_from_facet,
                    "goal_relevance_score": goal_score,
                    "ai_slop_risk": ai_slop_risk,
                    "plagiarism_risk": plagiarism_risk,
                    "reason": (
                        f"Rejected candidate (relevance={goal_score}, ai_slop={ai_slop_risk}, "
                        f"plagiarism={plagiarism_risk}): {report.get('rationale', '')}"
                    ),
                }
            )
            await storage.record_candidate_inspection(
                CandidateInspectionRecord(
                    domain=domain,
                    url=candidate_url,
                    last_inspected_at=current_dt,
                    outcome="rejected_low_relevance",
                    cooldown_until=current_dt + cooldown_delta,
                    source_kind=entry.source_kind,
                    discovered_from_facet=entry.discovered_from_facet,
                ),
                now=current_dt,
            )
            if entry.companion_domain:
                await storage.mark_companion_candidate_consumed(
                    entry.companion_domain, consumed_at=current_dt
                )
                consumed_during_screening.append(entry.companion_domain)
            continue

        candidate_id = site_id_for_domain(domain)
        effective_score = max(goal_score, 80) if trust_check.eligible else goal_score
        effective_trust_depth = trust_check.trust_depth if trust_check.eligible else 0
        if trust_check.eligible and trust_check.rule == "linked_from_trusted_parent":
            effective_existing_sites.append(
                SiteRecord(
                    id=candidate_id,
                    name=str(report.get("title") or domain)[:140],
                    domain=domain,
                    url=candidate_url,
                    status="trusted",
                    in_web_iq=True,
                    trust_depth=effective_trust_depth,
                    auto_approved=True,
                    auto_approval_rule=trust_check.rule,
                    trusted_via_parent_site_id=trust_check.trusted_via_parent_site_id,
                    trusted_via_parent_name=trust_check.trusted_via_parent_name,
                )
            )

        await storage.record_candidate_inspection(
            CandidateInspectionRecord(
                domain=domain,
                url=candidate_url,
                last_inspected_at=current_dt,
                outcome="auto_approved" if trust_check.eligible else "suggested",
                cooldown_until=current_dt + cooldown_delta,
                source_kind=entry.source_kind,
                discovered_from_facet=entry.discovered_from_facet,
            ),
            now=current_dt,
        )

        note_prefix = (
            trust_check.reason
            if (trust_check.eligible or "downgraded" in (trust_check.reason or "").lower())
            else ""
        )
        notes = f"{note_prefix} {report.get('rationale', '')}".strip()[:500]

        inspected_candidates.append(
            {
                "id": candidate_id,
                "domain": domain,
                "url": candidate_url,
                "name": str(report.get("title") or domain)[:140],
                "description": str(report.get("summary") or report.get("rationale") or "")[:400],
                "excerpt": str(report.get("excerpt") or "")[:2000],
                "goal_relevance_score": effective_score,
                "ai_slop_risk": ai_slop_risk,
                "plagiarism_risk": plagiarism_risk,
                "discovered_from": entry.discovered_from,
                "discovered_from_site_id": entry.parent_site_id,
                "source_kind": entry.source_kind,
                "discovered_from_facet": entry.discovered_from_facet,
                "companion_domain": entry.companion_domain,
                "parent_site_id": entry.parent_site_id,
                "parent_site_name": parent_site.name if parent_site is not None else entry.discovered_from,
                "parent_trusts_links": parent_trusts_links,
                "trust_depth": effective_trust_depth,
                "auto_approved": trust_check.eligible,
                "auto_approval_rule": trust_check.rule,
                "auto_approval_reason": trust_check.reason if trust_check.eligible else None,
                "ssl_cert_org": trust_check.ssl_cert_org,
                "gov_filing_reference": trust_check.gov_filing_reference,
                "trusted_via_parent_site_id": trust_check.trusted_via_parent_site_id,
                "trusted_via_parent_name": trust_check.trusted_via_parent_name,
                "notes": notes,
            }
        )

    return (
        inspected_candidates,
        rejected_candidates,
        len(selected_candidates),
        companion_inspected,
        consumed_during_screening,
    )


def build_trusted_site_scout_workflow(
    *,
    llm: FoundryLLMClient,
    decision_client: SystemOneDecisionClient,
    storage: StorageRepository,
    settings: Settings,
    web_search_client: WebSearchClient | None = None,
    crawler: WebCrawler | None = None,
    max_attempts: int | None = None,
) -> tuple[Workflow, TrustedSiteScoutAgent, EvalAgent]:
    """Build the MAF graph: `TrustedSiteScoutAgent -> EvalAgent` with conditional retry up to 4 cycles."""
    limit = max_attempts if max_attempts is not None else settings.max_eval_attempts
    storage_tools = build_trusted_site_scout_storage_tools(storage)
    web_tools = build_trusted_site_scout_web_tools(
        web_search_client,
        crawler,
        storage,
        settings,
        decision_client=decision_client,
    )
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
    max_items: int = 1,
    force: bool = False,
    foundry_iq: FoundryIQClient | None = None,
    llm: FoundryLLMClient | None = None,
    decision_client: DecisionClient | None = None,
    web_search_client: WebSearchClient | None = None,
    crawler: Any | None = None,
    now: datetime | None = None,
    max_candidates: int | None = None,
    cert_overrides: dict[str, TLSCertificateInfo] | None = None,
    filing_evidence_overrides: dict[str, list[dict[str, Any]]] | None = None,
) -> WorkflowRun:
    """Discover and vet candidate public websites (single-flight, max 1 candidate/run by default)."""
    _ = foundry_iq  # Legacy parameter kept for signature compatibility; Web IQ runs via WebSearchClient.
    started_at = utc_now_iso()
    run_id = f"run-scout-{uuid.uuid4().hex[:10]}"
    current_dt = _as_utc(now) or datetime.now(UTC)
    effective_max_candidates = max(1, int(max_candidates if max_candidates is not None else max_items))

    lease_acquired = await storage.acquire_workflow_lease(
        "trusted_site_scout",
        run_id,
        settings.workflow_lease_ttl_seconds,
        now=now,
    )
    if not lease_acquired:
        skipped_run = WorkflowRun(
            id=run_id,
            workflow="trusted_site_scout",
            status="succeeded",
            started_at=started_at,
            completed_at=utc_now_iso(),
            revisions=0,
            evaluation=None,
            summary="Skipped: another trusted_site_scout run is active",
            artifacts_created=0,
            details={
                "skipped": True,
                "reason": "lease_held",
                "idle": True,
                "nothing_to_do": True,
                "candidates_inspected": 0,
                "candidates_evaluated": 0,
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
    web_crawler: WebCrawler | None = crawler

    if web_crawler is None and ws_client is None:
        if settings.foundry_openai_endpoint:
            ws_client = WebSearchClient(settings)
            owns_ws = True
        elif settings.allow_direct_internet:
            web_crawler = WebCrawler()

    span_stack = ExitStack()
    span_exc: tuple[Any, Any, Any] = (None, None, None)
    try:
        # STAGE 1a: Select eligible companion-search + outbound-link candidates (storage-only).
        (
            selected_candidates,
            existing_sites,
            sites_by_id,
            consumed_companions,
        ) = await _select_candidate_entries(
            storage=storage,
            settings=settings,
            max_candidates=effective_max_candidates,
            force=force,
            now=current_dt,
        )

        # Clean non-error idle short-circuit before starting workflow span or invoking WebSearch/LLM/Eval.
        if not selected_candidates:
            idle_run = WorkflowRun(
                id=run_id,
                workflow="trusted_site_scout",
                status="succeeded",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary="No candidate sites to evaluate (idle)",
                artifacts_created=0,
                details={
                    "idle": True,
                    "nothing_to_do": True,
                    "candidates_inspected": 0,
                    "candidates_evaluated": 0,
                    "companion_candidates_inspected": 0,
                    "companion_candidates_consumed": consumed_companions,
                    "suggestions_saved": 0,
                    "auto_approved_count": 0,
                    "auto_approved_domains": [],
                    "auto_approved_rules": {},
                    "web_iq_mode": "foundry_responses_web_search",
                    "allowed_domains_updated": False,
                    "web_iq_synced": False,
                    "rejected_candidates": [],
                },
            )
            await storage.save_workflow_heartbeat(idle_run)
            return idle_run

        workflow_span = span_stack.enter_context(
            start_workflow_span(
                "trusted_site_scout",
                **{
                    "outside_in.run_id": run_id,
                    "outside_in.candidates_selected": len(selected_candidates),
                },
            )
        )

        # STAGE 1b: Vet selected candidates via Web IQ / crawler, Decision-1.1 quality assessment,
        # and deterministic trust rules.
        if decision is None and settings.foundry_services_endpoint:
            decision = SystemOneDecisionClient(settings)
            owns_decision = True
        web_tools = build_trusted_site_scout_web_tools(
            ws_client,
            web_crawler,
            storage,
            settings,
            decision_client=decision,
        )
        (
            inspected,
            rejected,
            total_candidates,
            companion_inspected,
            consumed_companions,
        ) = await _inspect_selected_candidates(
            selected_candidates=selected_candidates,
            existing_sites=existing_sites,
            sites_by_id=sites_by_id,
            consumed_during_screening=consumed_companions,
            storage=storage,
            web_tools=web_tools,
            settings=settings,
            cert_overrides=cert_overrides,
            filing_evidence_overrides=filing_evidence_overrides,
            now=current_dt,
        )

        # Also skip MAF/LLM/Eval when all inspected candidates failed quality vetting.
        if not inspected:
            rejected_only_run = WorkflowRun(
                id=run_id,
                workflow="trusted_site_scout",
                status="succeeded",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary=(
                    f"Trusted Source Scout inspected {total_candidates} candidate domain(s) and "
                    f"rejected {len(rejected)} during quality screening."
                ),
                artifacts_created=0,
                details={
                    "idle": False,
                    "nothing_to_do": True,
                    "candidates_inspected": total_candidates,
                    "candidates_evaluated": total_candidates,
                    "companion_candidates_inspected": companion_inspected,
                    "companion_candidates_consumed": consumed_companions,
                    "suggestions_saved": 0,
                    "auto_approved_count": 0,
                    "auto_approved_domains": [],
                    "auto_approved_rules": {},
                    "web_iq_mode": "foundry_responses_web_search",
                    "allowed_domains_updated": False,
                    "web_iq_synced": False,
                    "rejected_candidates": rejected,
                },
            )
            await storage.save_workflow_heartbeat(rejected_only_run)
            set_span_attributes(
                workflow_span,
                {
                    "outside_in.run_id": rejected_only_run.id,
                    "outside_in.status": rejected_only_run.status,
                    "outside_in.artifacts_created": 0,
                    "outside_in.idle": False,
                    "outside_in.candidates_inspected": total_candidates,
                    "outside_in.candidates_rejected": len(rejected),
                },
            )
            return rejected_only_run

        if llm_client is None:
            llm_client = FoundryLLMClient(settings)
            owns_llm = True
        if decision is None:
            decision = SystemOneDecisionClient(settings)
            owns_decision = True

        workflow, _agent, eval_agent = build_trusted_site_scout_workflow(
            llm=llm_client,
            decision_client=decision,
            storage=storage,
            settings=settings,
            web_search_client=ws_client,
            crawler=web_crawler,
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

        # STAGE 3: Read approved sites from durable storage, persist to trusted `allowed_domains` or
        # suggested review queue, and mark companion candidates consumed (no retired Web KS sync).
        approved_draft: dict[str, Any] = await storage.read_artifact(outcome.draft_path) or {}
        inspected_by_domain = {item["domain"]: item for item in inspected}
        saved_count = 0
        auto_approved_sites: list[SiteRecord] = []
        suggested_sites: list[SiteRecord] = []

        if outcome.passed:
            for raw_site in approved_draft.get("suggestions") or []:
                site_obj = SiteRecord.model_validate(raw_site)
                if site_obj.status == "trusted":
                    site_obj = site_obj.model_copy(update={"in_web_iq": True})
                await storage.save_site(site_obj)
                saved_count += 1
                if site_obj.status == "trusted" and site_obj.auto_approved:
                    auto_approved_sites.append(site_obj)
                else:
                    suggested_sites.append(site_obj)

                matched_cand = inspected_by_domain.get(normalize_domain(site_obj.domain))
                if matched_cand and matched_cand.get("companion_domain"):
                    comp_dom = str(matched_cand["companion_domain"])
                    await storage.mark_companion_candidate_consumed(comp_dom, consumed_at=current_dt)
                    if comp_dom not in consumed_companions:
                        consumed_companions.append(comp_dom)

        # STAGE 4: Record evaluation outcome and check recurring eval trends.
        eval_trend_summary: dict[str, Any] | None = None
        if eval_agent.evaluations:
            eval_trend_summary = await record_eval_run_and_check_trends(
                storage,
                llm_client,
                settings,
                workflow_name="trusted_site_scout",
                agent_name="trusted_site_scout",
                run_id=run_id,
                evaluations=eval_agent.evaluations,
                base_instructions=TRUSTED_SITE_SCOUT_INSTRUCTIONS,
            )

        # STAGE 5: Persist durable WorkflowRun audit receipt.
        allowed_domains_updated = bool(auto_approved_sites)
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
                    f"Trusted Source Scout auto-approved {len(auto_approved_sites)} site(s) into Web IQ "
                    f"allowed_domains and suggested {len(suggested_sites)} new site(s)."
                )
            ),
            artifacts_created=saved_count,
            details={
                "idle": False,
                "nothing_to_do": False,
                "candidates_inspected": total_candidates,
                "candidates_evaluated": total_candidates,
                "companion_candidates_inspected": companion_inspected,
                "companion_candidates_consumed": consumed_companions,
                "suggestions_saved": len(suggested_sites),
                "auto_approved_count": len(auto_approved_sites),
                "auto_approved_domains": [s.domain for s in auto_approved_sites],
                "auto_approved_rules": {s.domain: s.auto_approval_rule for s in auto_approved_sites},
                "web_iq_mode": "foundry_responses_web_search",
                "allowed_domains_updated": allowed_domains_updated,
                "web_iq_synced": allowed_domains_updated,
                "rejected_candidates": rejected,
                "input_path": input_path,
                "draft_path": outcome.draft_path,
                "eval_path": outcome.eval_path,
                "trace": outcome.trace,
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
                "outside_in.candidates_inspected": total_candidates,
                "outside_in.auto_approved_count": len(auto_approved_sites),
                "outside_in.suggestions_saved": len(suggested_sites),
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
            await storage.release_workflow_lease("trusted_site_scout", run_id, now=now)
