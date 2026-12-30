"""Research Author workflow (`ResearchAuthorAgent -> EvalAgent`, STRICTLY OFFLINE).

Operates strictly offline against durable Storage and the Foundry IQ Research KB
(`outside-in-research-kb` / `outside-in-blob-ks`) ONLY — ZERO internet access.

Two decoupled passes per run:
- **Pass 1 — Clustering Pass** (when unclustered facet sweeps exist): picks the oldest
  unclustered sweep, groups its `EvidenceRecord`s into existing ~48h `Development`s across
  facets or new `Development`s (with deterministic fallback ensuring zero evidence is dropped),
  links prior coverage via Foundry IQ (`story_parent_id`, without reducing novelty), marks the
  sweep clustered, and returns.
- **Pass 2 — Drafting Pass** (when no unclustered sweeps remain): picks the oldest FIFO eligible
  `Development`, runs the MAF `ResearchAuthorAgent -> EvalAgent` loop (up to 4 cycles) with a
  **deterministic code citation validator** (`validate_article_citations`) running BEFORE
  Microsoft Decision 1.1 evaluation (failures feed back and count toward the 4-cycle cap).
  On pass, scores breadth & novelty, publishes `ResearchArticle` with claim-level `claims` +
  `evidence_refs`, updates the development, recomputes Top Story of the Day, and records eval
  trends. On failure after 4 cycles, applies exponential backoff or quarantines after
  `research_max_item_failures` (default 3) with a `development_quarantined` notification.
  Falls back cleanly to legacy unprocessed `CrawlItem`s when no developments are pending.
"""

from __future__ import annotations

import uuid
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from typing import Any

from agent_framework import Workflow, WorkflowBuilder

from outside_in_agents.eval import (
    DEFAULT_MAX_ATTEMPTS,
    DraftArtifactRef,
    EvalAgent,
    EvalOutcomeRef,
    PreEvalValidator,
    WorkflowStart,
)
from outside_in_agents.helpers.citation_validator import validate_article_citations
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.eval_trends import record_eval_run_and_check_trends
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.foundry_iq_tools import build_research_foundry_iq_tools
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.models import (
    ClaimCitation,
    CrawlItem,
    Development,
    EvaluationCheck,
    EvaluationResult,
    EvidenceRecord,
    FacetSweepRecord,
    RelatedArticleRef,
    ResearchArticle,
    UserNotification,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.helpers.observability import set_span_attributes, start_workflow_span
from outside_in_agents.helpers.podcast_stock import record_top_story_inflow
from outside_in_agents.helpers.research_support import (
    build_evidence_summary_refs,
    build_source_refs,
    build_source_refs_from_evidence,
    compute_development_retry_backoff,
    extract_topics,
    is_crawl_item_eligible,
    is_development_eligible,
    recompute_daily_top_story_and_highlights,
    recompute_top_story_of_day,
    select_next_development,
    select_unprocessed_crawl_batches,
)
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.storage_tools import build_research_author_storage_tools
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.research_author_agent import (
    RESEARCH_AUTHOR_INSTRUCTIONS,
    ResearchAuthorAgent,
    ResearchAuthorClusterAgent,
)

DecisionClient = SystemOneDecisionClient

EVAL_INSTRUCTIONS = (
    "Evaluate the strictly offline Research Author draft stored on disk. Verify that: "
    "(1) all three reading depths are complete and well-formatted: `title`, `two_sentences` (exactly 2 "
    "crisp sentences), `two_paragraphs` (exactly 2 paragraphs separated by a blank line synthesizing the "
    "development's sources), and `two_pages` (detailed multi-section markdown with `##` headings and "
    "connections to Foundry IQ prior research), plus `claims` mapping every factual sentence across all "
    "three depths to verified `evidence_ids` when drafting from a Development; "
    "(2) every factual sentence is grounded in the stored evidence with authentic multi-source synthesis; "
    "(3) the content directly advances the owner's industry focus and stated goals; "
    "(4) all prose is written in the owner's configured language; and "
    "(5) `used_internet` is strictly false, no external URLs are fabricated, and every active "
    "`research_author` Storage addendum is obeyed."
)


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    return value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)


def build_research_author_workflow(
    *,
    llm: FoundryLLMClient,
    decision_client: SystemOneDecisionClient,
    storage: StorageRepository,
    foundry_iq: FoundryIQClient,
    settings: Settings,
    max_attempts: int | None = None,
    pre_eval_validator: PreEvalValidator | None = None,
) -> tuple[Workflow, ResearchAuthorAgent, EvalAgent]:
    """Build the offline MAF graph: `ResearchAuthorAgent -> EvalAgent` with conditional retry <= 4 cycles."""
    limit = max_attempts if max_attempts is not None else settings.max_eval_attempts
    storage_tools = build_research_author_storage_tools(storage)
    foundry_iq_tools = build_research_foundry_iq_tools(foundry_iq)
    agent = ResearchAuthorAgent(llm=llm, storage_tools=storage_tools, foundry_iq_tools=foundry_iq_tools)
    evaluator = EvalAgent(
        eval_instructions=EVAL_INSTRUCTIONS,
        decision_client=decision_client,
        storage=storage,
        max_attempts=limit,
        executor_id="research_author_eval",
        pre_eval_validator=pre_eval_validator,
    )
    workflow = (
        WorkflowBuilder(
            start_executor=agent,
            max_iterations=max(limit, DEFAULT_MAX_ATTEMPTS) * 4,
            name="research_author_workflow",
            description="Offline Research Author agent gated by deterministic citation validator + Decision 1.1.",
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


def _norm_hint(value: str) -> str:
    return " ".join((value or "").lower().split())


def _build_cluster_fiq_query(
    cluster: dict[str, Any],
    cluster_evs: list[EvidenceRecord],
) -> str:
    """Build a cluster-scoped Foundry IQ lookup query from one cluster's title and claims."""
    parts: list[str] = []
    title = str(cluster.get("title") or "").strip()
    if title:
        parts.append(title[:180])
    for ev in cluster_evs[:3]:
        claim = (ev.claim or "").strip()
        if claim:
            parts.append(claim[:160])
    if not parts:
        summary_hint = str(cluster.get("summary_hint") or "").strip()
        if summary_hint:
            parts.append(summary_hint[:240])
    return " ".join(dict.fromkeys(parts))[:450]


def _resolve_story_parent(
    cluster: dict[str, Any],
    *,
    articles_by_id: dict[str, ResearchArticle],
    devs_by_id: dict[str, Development],
    fallback_fiq_hits: list[dict[str, Any]],
    self_development_id: str | None = None,
    self_article_id: str | None = None,
    min_fallback_score: float = 0.4,
) -> tuple[str | None, str | None, str | None]:
    """Resolve optional story-parent linkage strictly against persisted Storage objects."""

    def _is_self(candidate_dev_id: str | None, candidate_art_id: str | None) -> bool:
        return bool(
            (self_development_id and candidate_dev_id == self_development_id)
            or (self_article_id and candidate_art_id == self_article_id)
        )

    raw_art_id = str(cluster.get("story_parent_article_id") or "").strip()
    raw_dev_id = str(cluster.get("story_parent_id") or "").strip()

    if raw_art_id and raw_art_id in articles_by_id:
        art = articles_by_id[raw_art_id]
        parent_id = art.development_id or art.id
        if not _is_self(parent_id, art.id):
            return parent_id, art.title, art.id

    if raw_dev_id:
        if raw_dev_id in devs_by_id:
            parent_dev = devs_by_id[raw_dev_id]
            if not _is_self(parent_dev.id, parent_dev.article_id):
                return parent_dev.id, parent_dev.title, parent_dev.article_id
        if raw_dev_id in articles_by_id:
            art = articles_by_id[raw_dev_id]
            parent_id = art.development_id or art.id
            if not _is_self(parent_id, art.id):
                return parent_id, art.title, art.id

    # If the cluster left story_parent unset, check high-confidence cluster-scoped Foundry IQ hits.
    for hit in fallback_fiq_hits:
        hit_id = str(hit.get("id") or "").strip()
        hit_score = float(hit.get("score") or 0.0)
        if not hit_id or hit_id not in articles_by_id or hit_score < min_fallback_score:
            continue
        art = articles_by_id[hit_id]
        parent_id = art.development_id or art.id
        if _is_self(parent_id, art.id):
            continue
        return parent_id, art.title, art.id

    return None, None, None


async def _run_clustering_pass(
    *,
    settings: Settings,
    storage: StorageRepository,
    sweep: FacetSweepRecord,
    sweep_evidence: list[EvidenceRecord],
    llm_client: FoundryLLMClient,
    fiq: FoundryIQClient,
    run_id: str,
    started_at: str,
    current_dt: datetime,
) -> WorkflowRun:
    """Pass 1: Offline cluster one sweep's EvidenceRecords into new or ~48h merged Developments."""
    merge_since = current_dt - timedelta(hours=settings.development_merge_window_hours)
    recent_all = await storage.list_developments(since=merge_since)
    mergeable_devs = [d for d in recent_all if d.status != "quarantined"]
    devs_by_id = {d.id: d for d in await storage.list_developments()}
    mergeable_by_id = {d.id: d for d in mergeable_devs}
    articles_by_id = {a.id: a for a in await storage.list_articles()}

    ev_by_id = {ev.id: ev for ev in sweep_evidence}
    query_hint = " ".join(
        dict.fromkeys((ev.development_hint or ev.title or ev.claim)[:120] for ev in sweep_evidence)
    )[:600]

    input_path = await storage.write_artifact(
        f"contexts/research_author/{run_id}/cluster-{sweep.id}.json",
        {
            "run_id": run_id,
            "mode": "cluster",
            "sweep_id": sweep.id,
            "facet": sweep.facet,
            "query_hint": query_hint,
            "evidence_records": [
                {
                    "id": ev.id,
                    "facet": ev.facet,
                    "claim": ev.claim,
                    "quote": ev.quote,
                    "url": ev.url,
                    "title": ev.title,
                    "domain": ev.domain,
                    "reported_published_at": ev.reported_published_at,
                    "development_hint": ev.development_hint,
                }
                for ev in sweep_evidence
            ],
            "existing_developments": [
                {
                    "id": d.id,
                    "title": d.title,
                    "summary_hint": d.summary_hint,
                    "facets": list(d.facets),
                    "evidence_ids": list(d.evidence_ids),
                    "status": d.status,
                    "story_parent_id": d.story_parent_id,
                    "first_seen_at": d.first_seen_at.isoformat(),
                    "last_updated_at": d.last_updated_at.isoformat(),
                }
                for d in mergeable_devs
            ],
        },
    )

    storage_tools = build_research_author_storage_tools(storage)
    foundry_iq_tools = build_research_foundry_iq_tools(fiq)
    cluster_agent = ResearchAuthorClusterAgent(
        llm=llm_client,
        storage_tools=storage_tools,
        foundry_iq_tools=foundry_iq_tools,
    )
    cluster_draft, draft_path, _sweep_fiq_hits = await cluster_agent.cluster_sweep(
        run_id=run_id,
        sweep_id=sweep.id,
        input_path=input_path,
        query_hint="",
    )

    raw_clusters = cluster_draft.get("clusters") if isinstance(cluster_draft.get("clusters"), list) else []
    normalized_clusters: list[dict[str, Any]] = []
    assigned_ev_ids: set[str] = set()

    for raw in raw_clusters:
        if not isinstance(raw, dict):
            continue
        valid_ids: list[str] = []
        for raw_id in raw.get("evidence_ids") or []:
            ev_id = str(raw_id or "").strip()
            if ev_id in ev_by_id and ev_id not in valid_ids:
                valid_ids.append(ev_id)
                assigned_ev_ids.add(ev_id)
        if not valid_ids:
            continue
        existing_id = str(raw.get("existing_development_id") or "").strip()
        if existing_id not in mergeable_by_id:
            existing_id = ""
        normalized_clusters.append(
            {
                "existing_development_id": existing_id or None,
                "title": str(raw.get("title") or "").strip(),
                "summary_hint": str(raw.get("summary_hint") or "").strip(),
                "evidence_ids": valid_ids,
                "story_parent_id": raw.get("story_parent_id"),
                "story_parent_title": raw.get("story_parent_title"),
                "story_parent_article_id": raw.get("story_parent_article_id"),
            }
        )

    # Deterministic fallback: guarantee ZERO evidence records from the sweep are silently dropped!
    unassigned = [ev for ev in sweep_evidence if ev.id not in assigned_ev_ids]
    if unassigned:
        fallback_groups: dict[str, list[EvidenceRecord]] = {}
        for ev in unassigned:
            hint_norm = _norm_hint(ev.development_hint) or _norm_hint(ev.title) or ev.id
            matched_existing: str | None = None
            for dev in mergeable_devs:
                if hint_norm and (
                    hint_norm == _norm_hint(dev.title)
                    or (len(hint_norm) >= 6 and hint_norm in _norm_hint(dev.title))
                    or (len(_norm_hint(dev.title)) >= 6 and _norm_hint(dev.title) in hint_norm)
                ):
                    matched_existing = dev.id
                    break
            if matched_existing is not None:
                target_cluster = next(
                    (c for c in normalized_clusters if c["existing_development_id"] == matched_existing),
                    None,
                )
                if target_cluster is not None:
                    target_cluster["evidence_ids"].append(ev.id)
                else:
                    normalized_clusters.append(
                        {
                            "existing_development_id": matched_existing,
                            "title": mergeable_by_id[matched_existing].title,
                            "summary_hint": mergeable_by_id[matched_existing].summary_hint,
                            "evidence_ids": [ev.id],
                            "story_parent_id": None,
                            "story_parent_title": None,
                            "story_parent_article_id": None,
                        }
                    )
            else:
                fallback_groups.setdefault(hint_norm, []).append(ev)

        for _group_key, group_evs in fallback_groups.items():
            lead_ev = group_evs[0]
            normalized_clusters.append(
                {
                    "existing_development_id": None,
                    "title": (lead_ev.development_hint or lead_ev.title or lead_ev.claim)[:160],
                    "summary_hint": lead_ev.claim[:320],
                    "evidence_ids": [ev.id for ev in group_evs],
                    "story_parent_id": None,
                    "story_parent_title": None,
                    "story_parent_article_id": None,
                }
            )

    created_dev_ids: list[str] = []
    updated_dev_ids: list[str] = []
    story_parent_links: dict[str, str] = {}

    for cluster in normalized_clusters:
        ev_ids = list(dict.fromkeys(cluster["evidence_ids"]))
        cluster_evs = [ev_by_id[eid] for eid in ev_ids if eid in ev_by_id]
        new_facets = list(dict.fromkeys(ev.facet for ev in cluster_evs if ev.facet))
        existing_id = cluster.get("existing_development_id")
        existing_dev = mergeable_by_id.get(existing_id) if existing_id else None
        self_dev_id = existing_dev.id if existing_dev is not None else None
        self_art_id = existing_dev.article_id if existing_dev is not None else None

        # 1. Resolve explicit story_parent set by the cluster agent (never self-linking).
        parent_id, parent_title, parent_art_id = _resolve_story_parent(
            cluster,
            articles_by_id=articles_by_id,
            devs_by_id=devs_by_id,
            fallback_fiq_hits=[],
            self_development_id=self_dev_id,
            self_article_id=self_art_id,
        )

        # 2. If still unset (and not already linked on an existing development), run a
        # cluster-scoped Foundry IQ lookup using THIS cluster's title + claims ONLY so
        # unrelated clusters in the same sweep never inherit one sweep-wide fallback hit.
        needs_cluster_fallback = (
            parent_id is None
            and (existing_dev is None or not existing_dev.story_parent_id)
            and bool(articles_by_id)
        )
        if needs_cluster_fallback:
            cluster_query = _build_cluster_fiq_query(cluster, cluster_evs)
            if cluster_query:
                exclude_ids = {
                    art.id
                    for art in articles_by_id.values()
                    if (self_art_id and art.id == self_art_id)
                    or (self_dev_id and art.development_id == self_dev_id)
                }
                cluster_fiq_hits = await fiq.retrieve_from_foundry_iq(
                    query=cluster_query,
                    top=4,
                    exclude_article_ids=exclude_ids,
                )
                parent_id, parent_title, parent_art_id = _resolve_story_parent(
                    cluster,
                    articles_by_id=articles_by_id,
                    devs_by_id=devs_by_id,
                    fallback_fiq_hits=cluster_fiq_hits,
                    self_development_id=self_dev_id,
                    self_article_id=self_art_id,
                )

        if existing_dev is not None:
            existing = existing_dev
            merged_facets = list(dict.fromkeys([*existing.facets, *new_facets]))
            merged_ev_ids = list(dict.fromkeys([*existing.evidence_ids, *ev_ids]))
            resolved_parent_id = existing.story_parent_id or parent_id
            resolved_parent_title = existing.story_parent_title or parent_title
            resolved_parent_art_id = existing.story_parent_article_id or parent_art_id
            # Avoid self-linking a development to itself or its own published article.
            if resolved_parent_id == existing.id or (
                existing.article_id and resolved_parent_art_id == existing.article_id
            ):
                resolved_parent_id = None
                resolved_parent_title = None
                resolved_parent_art_id = None
            updated = existing.model_copy(
                update={
                    "facets": merged_facets,
                    "title": cluster["title"] or existing.title,
                    "summary_hint": cluster["summary_hint"] or existing.summary_hint,
                    "evidence_ids": merged_ev_ids,
                    "status": "pending_draft",
                    "story_parent_id": resolved_parent_id,
                    "story_parent_title": resolved_parent_title,
                    "story_parent_article_id": resolved_parent_art_id,
                    "last_updated_at": current_dt,
                    "next_retry_after": None,
                }
            )
            await storage.save_development(updated)
            mergeable_by_id[updated.id] = updated
            devs_by_id[updated.id] = updated
            if updated.id not in updated_dev_ids:
                updated_dev_ids.append(updated.id)
            if updated.story_parent_id:
                story_parent_links[updated.id] = updated.story_parent_id
        else:
            dev_id = f"dev-{uuid.uuid4().hex[:10]}"
            lead_ev = cluster_evs[0]
            new_dev = Development(
                id=dev_id,
                facets=new_facets or [sweep.facet],
                title=(cluster["title"] or lead_ev.development_hint or lead_ev.title or lead_ev.claim)[:180],
                summary_hint=(cluster["summary_hint"] or lead_ev.claim)[:400],
                evidence_ids=ev_ids,
                status="pending_draft",
                story_parent_id=parent_id,
                story_parent_title=parent_title,
                story_parent_article_id=parent_art_id,
                first_seen_at=current_dt,
                last_updated_at=current_dt,
            )
            await storage.save_development(new_dev)
            mergeable_by_id[new_dev.id] = new_dev
            devs_by_id[new_dev.id] = new_dev
            created_dev_ids.append(new_dev.id)
            if new_dev.story_parent_id:
                story_parent_links[new_dev.id] = new_dev.story_parent_id

    await storage.mark_sweep_clustered(sweep.id, clustered_at=current_dt)
    all_touched = [*created_dev_ids, *updated_dev_ids]

    run = WorkflowRun(
        id=run_id,
        workflow="research_author",
        status="succeeded",
        started_at=started_at,
        completed_at=utc_now_iso(),
        revisions=0,
        evaluation=None,
        summary=(
            f"Clustered {len(sweep_evidence)} evidence claim(s) from sweep '{sweep.id}' offline into "
            f"{len(created_dev_ids)} new and {len(updated_dev_ids)} updated development(s)."
        ),
        artifacts_created=len(all_touched),
        details={
            "pass": "clustering",
            "sweep_id": sweep.id,
            "facet": sweep.facet,
            "evidence_clustered": len(sweep_evidence),
            "developments_created": created_dev_ids,
            "developments_updated": updated_dev_ids,
            "development_ids": all_touched,
            "story_parent_links": story_parent_links,
            "input_path": input_path,
            "draft_path": draft_path,
            "offline_only": True,
        },
    )
    await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
    return run


async def _run_development_drafting_pass(
    *,
    settings: Settings,
    storage: StorageRepository,
    developments_to_draft: list[Development],
    llm_client: FoundryLLMClient,
    decision: SystemOneDecisionClient,
    fiq: FoundryIQClient,
    run_id: str,
    started_at: str,
    current_dt: datetime,
) -> WorkflowRun:
    """Pass 2: Draft pending Development(s) strictly offline with deterministic citation validation."""
    goals = await storage.get_goals()
    all_sites = await storage.list_sites()
    sites_by_id = {s.id: s for s in all_sites}
    base_trusted_domains = [s.domain for s in all_sites if s.status == "trusted" and s.in_web_iq]

    created_articles: list[ResearchArticle] = []
    created_summaries: list[dict[str, Any]] = []
    drafted_dev_ids: list[str] = []
    deferred_dev_ids: list[str] = []
    quarantined_dev_ids: list[str] = []
    quarantine_notification_ids: list[str] = []
    combined_trace: list[dict[str, Any]] = []
    all_evaluations: list[EvaluationResult] = []
    total_revisions = 0
    total_foundry_iq_related = 0
    last_evaluation: EvaluationResult | None = None
    any_failed = False

    for dev in developments_to_draft:
        ev_map = await storage.get_evidence_by_ids(dev.evidence_ids)
        dev_evidence = [ev_map[eid] for eid in dev.evidence_ids if eid in ev_map]

        trusted_domains = list(base_trusted_domains)
        seen_trusted = set(trusted_domains)
        for ev in dev_evidence:
            if ev.site_id and ev.site_id in sites_by_id:
                site_obj = sites_by_id[ev.site_id]
                if site_obj.status == "trusted" and site_obj.domain not in seen_trusted:
                    seen_trusted.add(site_obj.domain)
                    trusted_domains.append(site_obj.domain)

        query_hint = f"{dev.title} {dev.summary_hint} " + " ".join(ev.claim[:100] for ev in dev_evidence[:5])
        input_path = await storage.write_artifact(
            f"contexts/research_author/{run_id}/dev-{dev.id}.json",
            {
                "run_id": run_id,
                "mode": "development",
                "no_new_items": False,
                "development_id": dev.id,
                "title": dev.title,
                "summary_hint": dev.summary_hint,
                "facets": list(dev.facets),
                "evidence_ids": list(dev.evidence_ids),
                "story_parent_id": dev.story_parent_id,
                "story_parent_title": dev.story_parent_title,
                "story_parent_article_id": dev.story_parent_article_id,
                "query_hint": query_hint[:600],
            },
        )

        def _make_pre_eval_validator(
            evidence_lookup: dict[str, EvidenceRecord],
            allowed_domains: list[str],
        ) -> PreEvalValidator:
            def _validate(candidate: dict[str, Any], draft_ref: DraftArtifactRef) -> EvaluationResult | None:
                if candidate.get("no_new_items"):
                    return None
                raw_claims = candidate.get("claims")
                raw_refs = candidate.get("evidence_refs")
                res = validate_article_citations(
                    two_sentences=str(candidate.get("two_sentences") or ""),
                    two_paragraphs=str(candidate.get("two_paragraphs") or ""),
                    two_pages=str(candidate.get("two_pages") or ""),
                    claims=raw_claims if isinstance(raw_claims, list) else [],
                    evidence_by_id=evidence_lookup,
                    trusted_domains=allowed_domains,
                    evidence_refs=raw_refs if isinstance(raw_refs, list) else None,
                )
                if res.passed:
                    return None
                critique = "Citation validation failed: " + "; ".join(res.issues[:10])
                return EvaluationResult(
                    passed=False,
                    revisions=draft_ref.attempt - 1,
                    model="deterministic-citation-validator",
                    checks={
                        "citation_provenance": EvaluationCheck(
                            passed=False,
                            confidence=1.0,
                            rationale=critique,
                            probabilities={"yes": 0.0, "no": 1.0},
                        )
                    },
                    revision_feedback=critique,
                )

            return _validate

        workflow, _agent, eval_agent = build_research_author_workflow(
            llm=llm_client,
            decision_client=decision,
            storage=storage,
            foundry_iq=fiq,
            settings=settings,
            pre_eval_validator=_make_pre_eval_validator(ev_map, trusted_domains),
        )
        run_result = await workflow.run(
            WorkflowStart(run_id=run_id, workflow_name="research_author", input_path=input_path)
        )
        outputs = run_result.get_outputs()
        if not outputs or not isinstance(outputs[-1], EvalOutcomeRef):
            raise RuntimeError("Research Author MAF workflow terminated without yielding an EvalOutcomeRef.")
        outcome: EvalOutcomeRef = outputs[-1]

        dev_evaluations = eval_agent.evaluations or outcome.evaluations or [outcome.evaluation]
        all_evaluations.extend(dev_evaluations)
        total_revisions += outcome.evaluation.revisions
        last_evaluation = outcome.evaluation
        for entry in outcome.trace:
            combined_trace.append({"development_id": dev.id, **entry})

        draft_out: dict[str, Any] = await storage.read_artifact(outcome.draft_path) or {}
        raw_related = draft_out.get("related_articles") or []
        related_models = [
            RelatedArticleRef(
                id=str(ref.get("id", "")),
                title=str(ref.get("title", "")),
                connection=str(ref.get("connection", "Related research from Foundry IQ.")),
            )
            for ref in raw_related
            if isinstance(ref, dict)
            and ref.get("id")
            and ref.get("title")
            and str(ref.get("id", "")) != dev.article_id
        ]
        if (
            dev.story_parent_article_id
            and dev.story_parent_article_id != dev.article_id
            and dev.story_parent_title
            and all(r.id != dev.story_parent_article_id for r in related_models)
        ):
            related_models.insert(
                0,
                RelatedArticleRef(
                    id=dev.story_parent_article_id,
                    title=dev.story_parent_title,
                    connection="Prior development updated by this story.",
                ),
            )
        total_foundry_iq_related += len(related_models)

        if outcome.passed:
            # Score development: novelty = industry-first, breadth = industry-wide,
            # importance = 0.6 * breadth + 0.4 * novelty (story parent link does NOT lower novelty).
            breadth, novelty, importance = await decision.score_importance(
                title=str(draft_out.get("title") or dev.title),
                two_sentences=str(draft_out.get("two_sentences") or ""),
                two_paragraphs=str(draft_out.get("two_paragraphs") or ""),
                industry_focus=goals.industry_focus,
                goals=goals.goals,
            )

            validated_claims = [
                ClaimCitation.model_validate(c)
                for c in (draft_out.get("claims") or [])
                if isinstance(c, dict)
            ]
            referenced_ids: list[str] = []
            seen_ref_ids: set[str] = set()
            for claim in validated_claims:
                for eid in claim.evidence_ids:
                    if eid in ev_map and eid not in seen_ref_ids:
                        seen_ref_ids.add(eid)
                        referenced_ids.append(eid)
            referenced_evidence = [ev_map[eid] for eid in referenced_ids]
            evidence_refs = build_evidence_summary_refs(referenced_evidence)
            grounded_source_refs = build_source_refs_from_evidence(dev_evidence)
            source_site_ids = sorted({ev.site_id for ev in dev_evidence if ev.site_id})

            article_id = (dev.article_id or "").strip() or f"art-{uuid.uuid4().hex[:10]}"
            combined_text = "\n".join(f"{ev.title} {ev.claim} {ev.quote}" for ev in dev_evidence)
            article = ResearchArticle(
                id=article_id,
                title=str(draft_out.get("title") or dev.title),
                published_at=current_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
                two_sentences=str(draft_out["two_sentences"]),
                two_paragraphs=str(draft_out["two_paragraphs"]),
                two_pages=str(draft_out["two_pages"]),
                breadth_of_impact_score=breadth,
                novelty_score=novelty,
                importance_score=importance,
                is_top_story_of_day=False,
                is_new_highlight=True,
                topics=[
                    str(t) for t in (draft_out.get("topics") or extract_topics(dev.title, combined_text))
                ],
                source_site_ids=source_site_ids,
                source_urls=grounded_source_refs,
                related_articles=related_models,
                evaluation=outcome.evaluation,
                development_id=dev.id,
                claims=validated_claims,
                evidence_refs=evidence_refs,
                story_parent_id=dev.story_parent_id,
                story_parent_title=dev.story_parent_title,
                story_parent_article_id=dev.story_parent_article_id,
            )
            await storage.save_article(article)
            created_articles.append(article)

            updated_dev = dev.model_copy(
                update={
                    "status": "drafted",
                    "article_id": article.id,
                    "importance_score": importance,
                    "breadth_score": float(breadth),
                    "novelty_score": float(novelty),
                    "last_updated_at": current_dt,
                    "last_error": None,
                    "next_retry_after": None,
                }
            )
            await storage.save_development(updated_dev)
            drafted_dev_ids.append(dev.id)

            created_summaries.append(
                {
                    "development_id": dev.id,
                    "article_id": article_id,
                    "title": article.title,
                    "breadth_of_impact_score": breadth,
                    "novelty_score": novelty,
                    "importance_score": importance,
                    "claims_count": len(validated_claims),
                    "evidence_refs_count": len(evidence_refs),
                    "source_count": len(grounded_source_refs),
                    "story_parent_id": dev.story_parent_id,
                    "foundry_iq_related_count": len(related_models),
                    "revisions": outcome.evaluation.revisions,
                    "draft_path": outcome.draft_path,
                    "eval_path": outcome.eval_path,
                    "passed": True,
                }
            )
        else:
            any_failed = True
            critique = (outcome.critique or outcome.evaluation.revision_feedback or "").strip()[:500] or (
                "Failed citation validation or Decision-1.1 evaluation after maximum revision attempts."
            )
            attempts = dev.attempt_count + 1
            if attempts >= settings.research_max_item_failures:
                quarantine_reason = f"Failed drafting/evaluation {attempts} times: {critique}"
                quarantined_dev = dev.model_copy(
                    update={
                        "status": "quarantined",
                        "attempt_count": attempts,
                        "last_error": critique,
                        "next_retry_after": None,
                        "quarantined_at": current_dt,
                        "quarantine_reason": quarantine_reason,
                        "last_updated_at": current_dt,
                    }
                )
                await storage.save_development(quarantined_dev)
                quarantined_dev_ids.append(dev.id)

                notification = UserNotification(
                    id=f"notif-dev-quarantine-{uuid.uuid4().hex[:10]}",
                    kind="development_quarantined",
                    severity="warning",
                    agent_name="research_author",
                    title=f"Quarantined development after {attempts} failed evaluations",
                    message=(
                        f"Research Author quarantined development '{dev.title}' after {attempts} failed "
                        f"drafting runs so it does not block the queue. Reason: {quarantine_reason}"
                    ),
                    development_id=dev.id,
                    details={
                        "development_id": dev.id,
                        "title": dev.title,
                        "attempts": attempts,
                        "reason": quarantine_reason,
                        "quarantine_reason": quarantine_reason,
                    },
                    created_at=current_dt,
                )
                await storage.save_notification(
                    notification,
                    max_retained=settings.max_notifications_retained,
                )
                quarantine_notification_ids.append(notification.id)
            else:
                retry_after = compute_development_retry_backoff(
                    attempts,
                    base_minutes=settings.research_retry_backoff_minutes,
                    now=current_dt,
                )
                failed_dev = dev.model_copy(
                    update={
                        "status": "failed",
                        "attempt_count": attempts,
                        "last_error": critique,
                        "next_retry_after": retry_after,
                        "last_updated_at": current_dt,
                    }
                )
                await storage.save_development(failed_dev)
                deferred_dev_ids.append(dev.id)

            created_summaries.append(
                {
                    "development_id": dev.id,
                    "article_id": None,
                    "title": str(draft_out.get("title") or dev.title),
                    "breadth_of_impact_score": 0,
                    "novelty_score": 0,
                    "importance_score": 0.0,
                    "revisions": outcome.evaluation.revisions,
                    "draft_path": outcome.draft_path,
                    "eval_path": outcome.eval_path,
                    "passed": False,
                    "revision_feedback": outcome.evaluation.revision_feedback,
                }
            )

    eval_trend_result: dict[str, Any] | None = None
    if all_evaluations:
        eval_trend_result = await record_eval_run_and_check_trends(
            storage,
            llm_client,
            settings,
            workflow_name="research_author",
            agent_name="research_author",
            run_id=run_id,
            evaluations=all_evaluations,
            base_instructions=RESEARCH_AUTHOR_INSTRUCTIONS,
        )

    top_story_article: ResearchArticle | None = None
    if created_articles:
        top_story_article = await recompute_top_story_of_day(
            storage,
            now=current_dt,
            new_article_ids=[a.id for a in created_articles],
        )

    artifacts_created = len(created_articles)
    primary_article = (
        max(
            created_articles,
            key=lambda a: (
                a.importance_score,
                a.breadth_of_impact_score,
                a.novelty_score,
                a.published_at,
            ),
        )
        if created_articles
        else None
    )
    primary_is_top = (
        primary_article is not None
        and top_story_article is not None
        and primary_article.id == top_story_article.id
    )
    workflow_status = "succeeded" if (artifacts_created > 0 and not any_failed) else "needs_review"

    if artifacts_created >= 1 and primary_article is not None:
        summary = (
            f"Authored '{primary_article.title}' strictly offline from development "
            f"'{primary_article.development_id}' with {len(primary_article.claims)} verified claim(s) "
            f"and {len(primary_article.evidence_refs)} evidence reference(s) "
            f"(importance={primary_article.importance_score}, top_story={primary_is_top})."
        )
    else:
        feedback_note = last_evaluation.revision_feedback if last_evaluation else "Validation/eval failed."
        summary = (
            f"Research Author draft required review after {total_revisions} revision(s): {feedback_note}"
        )

    run = WorkflowRun(
        id=run_id,
        workflow="research_author",
        status=workflow_status,
        started_at=started_at,
        completed_at=utc_now_iso(),
        revisions=total_revisions,
        evaluation=primary_article.evaluation if primary_article else last_evaluation,
        summary=summary,
        artifacts_created=artifacts_created,
        details={
            "pass": "drafting",
            "development_id": drafted_dev_ids[0] if drafted_dev_ids else developments_to_draft[0].id,
            "drafted_development_ids": drafted_dev_ids,
            "deferred_development_ids": deferred_dev_ids,
            "quarantined_development_ids": quarantined_dev_ids,
            "quarantine_notification_ids": quarantine_notification_ids,
            "article_id": primary_article.id if primary_article else None,
            "article_ids": [a.id for a in created_articles],
            "articles_created": artifacts_created,
            "top_story_article_id": top_story_article.id if top_story_article else None,
            "breadth_of_impact_score": primary_article.breadth_of_impact_score if primary_article else 0,
            "novelty_score": primary_article.novelty_score if primary_article else 0,
            "importance_score": primary_article.importance_score if primary_article else 0.0,
            "is_top_story_of_day": primary_is_top,
            "foundry_iq_related_count": total_foundry_iq_related,
            "articles": created_summaries,
            "eval_trends": eval_trend_result,
            "offline_only": True,
            "trace": combined_trace,
        },
    )
    await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
    return run


async def run_research_author(
    settings: Settings,
    storage: StorageRepository,
    *,
    max_items: int = 1,
    llm: FoundryLLMClient | None = None,
    decision_client: DecisionClient | None = None,
    foundry_iq: FoundryIQClient | None = None,
    now: datetime | None = None,
    max_articles_per_run: int | None = None,
    max_items_per_article: int | None = None,
) -> WorkflowRun:
    """Cluster swept evidence or draft Development(s) strictly offline via Storage + Foundry IQ."""
    started_at = utc_now_iso()
    run_id = f"run-research-{uuid.uuid4().hex[:10]}"
    current_dt = _as_utc(now)

    effective_max_items = max(1, int(max_articles_per_run if max_articles_per_run is not None else max_items))
    effective_max_items_per_article = max(
        1, int(max_items_per_article if max_items_per_article is not None else 1)
    )

    owns_fiq = foundry_iq is None
    owns_llm = llm is None
    owns_decision = decision_client is None
    fiq: FoundryIQClient | None = foundry_iq
    llm_client: FoundryLLMClient | None = llm
    decision: SystemOneDecisionClient | None = decision_client
    lease_acquired = False
    span_stack = ExitStack()
    span_exc: tuple[Any, Any, Any] = (None, None, None)

    try:
        # STAGE 0: Single-flight workflow lease prevents overlapping 1-minute Research Author runs.
        lease_acquired = await storage.acquire_workflow_lease(
            "research_author",
            run_id,
            settings.workflow_lease_ttl_seconds,
            now=now,
        )
        if not lease_acquired:
            run = WorkflowRun(
                id=run_id,
                workflow="research_author",
                status="succeeded",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary="Skipped: another research_author run is active",
                artifacts_created=0,
                details={
                    "skipped": True,
                    "reason": "lease_held",
                    "idle": True,
                    "offline_only": True,
                },
            )
            await storage.save_workflow_heartbeat(run)
            return run

        # PASS 1: Check for unclustered News Scout facet sweeps (oldest first, 1 sweep per run).
        unclustered_sweeps = await storage.list_sweep_runs(unclustered_only=True)
        unclustered_sweeps.sort(key=lambda s: (_as_utc(s.completed_at), _as_utc(s.started_at), s.id))
        target_sweep: FacetSweepRecord | None = None
        target_sweep_evidence: list[EvidenceRecord] = []
        while unclustered_sweeps:
            candidate_sweep = unclustered_sweeps.pop(0)
            ev_map = await storage.get_evidence_by_ids(candidate_sweep.evidence_ids)
            resolved_ev = [ev_map[eid] for eid in candidate_sweep.evidence_ids if eid in ev_map]
            if not resolved_ev:
                await storage.mark_sweep_clustered(candidate_sweep.id, clustered_at=current_dt)
                continue
            target_sweep = candidate_sweep
            target_sweep_evidence = resolved_ev
            break

        if target_sweep is not None:
            if fiq is None:
                fiq = FoundryIQClient(settings, storage=storage)
            if llm_client is None:
                llm_client = FoundryLLMClient(settings)
            workflow_span = span_stack.enter_context(
                start_workflow_span(
                    "research_author",
                    **{
                        "outside_in.run_id": run_id,
                        "outside_in.pass": "clustering",
                        "outside_in.sweep_id": target_sweep.id,
                        "outside_in.facet": target_sweep.facet,
                    },
                )
            )
            cluster_run = await _run_clustering_pass(
                settings=settings,
                storage=storage,
                sweep=target_sweep,
                sweep_evidence=target_sweep_evidence,
                llm_client=llm_client,
                fiq=fiq,
                run_id=run_id,
                started_at=started_at,
                current_dt=current_dt,
            )
            set_span_attributes(
                workflow_span,
                {
                    "outside_in.run_id": cluster_run.id,
                    "outside_in.status": cluster_run.status,
                    "outside_in.pass": "clustering",
                    "outside_in.artifacts_created": cluster_run.artifacts_created,
                    "outside_in.idle": False,
                    "outside_in.evidence_clustered": len(target_sweep_evidence),
                },
            )
            return cluster_run

        # PASS 2: Select oldest FIFO eligible Development(s) (default 1 per run).
        all_devs = await storage.list_developments()
        selected_devs: list[Development] = []
        remaining_devs = list(all_devs)
        for _ in range(effective_max_items):
            picked = select_next_development(remaining_devs, now=current_dt)
            if picked is None:
                break
            selected_devs.append(picked)
            remaining_devs = [d for d in remaining_devs if d.id != picked.id]

        if selected_devs:
            if fiq is None:
                fiq = FoundryIQClient(settings, storage=storage)
            if llm_client is None:
                llm_client = FoundryLLMClient(settings)
            if decision is None:
                decision = SystemOneDecisionClient(settings)
            workflow_span = span_stack.enter_context(
                start_workflow_span(
                    "research_author",
                    **{
                        "outside_in.run_id": run_id,
                        "outside_in.pass": "drafting",
                        "outside_in.developments_selected": len(selected_devs),
                    },
                )
            )
            draft_run = await _run_development_drafting_pass(
                settings=settings,
                storage=storage,
                developments_to_draft=selected_devs,
                llm_client=llm_client,
                decision=decision,
                fiq=fiq,
                run_id=run_id,
                started_at=started_at,
                current_dt=current_dt,
            )
            set_span_attributes(
                workflow_span,
                {
                    "outside_in.run_id": draft_run.id,
                    "outside_in.status": draft_run.status,
                    "outside_in.pass": "drafting",
                    "outside_in.artifacts_created": draft_run.artifacts_created,
                    "outside_in.idle": False,
                    "outside_in.revisions": draft_run.revisions,
                    "outside_in.eval.passed": (
                        draft_run.evaluation.passed if draft_run.evaluation is not None else None
                    ),
                },
            )
            return draft_run

        # BACKWARD-COMPATIBILITY FALLBACK: Legacy unprocessed CrawlItems (FIFO oldest-first).
        unprocessed = await storage.list_crawl_items(unprocessed_only=True)
        batches: list[list[CrawlItem]] = select_unprocessed_crawl_batches(
            unprocessed,
            max_articles_per_run=effective_max_items,
            max_items_per_article=effective_max_items_per_article,
            now=current_dt,
        )

        # Clean non-error idle short-circuit BEFORE constructing or invoking MAF/LLM/Eval.
        if not batches:
            quarantined_crawls = sum(1 for item in unprocessed if item.quarantined)
            backoff_crawls = sum(
                1
                for item in unprocessed
                if not item.quarantined and not is_crawl_item_eligible(item, now=current_dt)
            )
            quarantined_devs = sum(1 for d in all_devs if d.status == "quarantined")
            backoff_devs = sum(
                1
                for d in all_devs
                if d.status in {"pending_draft", "failed"} and not is_development_eligible(d, now=current_dt)
            )
            run = WorkflowRun(
                id=run_id,
                workflow="research_author",
                status="succeeded",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary="No unprocessed crawl items to research (idle)",
                artifacts_created=0,
                details={
                    "idle": True,
                    "nothing_to_do": True,
                    "articles_created": 0,
                    "unprocessed_items": len(unprocessed),
                    "quarantined_items": quarantined_crawls,
                    "backoff_items": backoff_crawls,
                    "quarantined_developments": quarantined_devs,
                    "backoff_developments": backoff_devs,
                    "batches_planned": 0,
                    "article_ids": [],
                    "offline_only": True,
                },
            )
            await storage.save_workflow_heartbeat(run)
            return run

        workflow_span = span_stack.enter_context(
            start_workflow_span(
                "research_author",
                **{
                    "outside_in.run_id": run_id,
                    "outside_in.pass": "legacy_drafting",
                    "outside_in.batches_planned": len(batches),
                },
            )
        )

        goals = await storage.get_goals()
        if fiq is None:
            fiq = FoundryIQClient(settings, storage=storage)
        if llm_client is None:
            llm_client = FoundryLLMClient(settings)
        if decision is None:
            decision = SystemOneDecisionClient(settings)

        # Legacy CrawlItem drafting path.
        created_articles: list[ResearchArticle] = []
        created_article_summaries: list[dict[str, Any]] = []
        processed_crawl_ids: list[str] = []
        deferred_crawl_ids: list[str] = []
        quarantined_crawl_ids: list[str] = []
        quarantine_notification_ids: list[str] = []
        combined_trace: list[dict[str, Any]] = []
        all_evaluations: list[EvaluationResult] = []
        total_revisions = 0
        total_foundry_iq_related = 0
        last_evaluation: EvaluationResult | None = None
        any_failed = False

        for batch_index, batch in enumerate(batches, start=1):
            source_names = sorted({c.site_name for c in batch})
            grounded_source_refs = build_source_refs(batch)
            query_hint = " ".join(f"{c.title} {c.summary}" for c in batch)[:600]

            input_path = await storage.write_artifact(
                f"contexts/research_author/{run_id}/batch-{batch_index}.json",
                {
                    "run_id": run_id,
                    "batch_index": batch_index,
                    "no_new_items": False,
                    "query_hint": query_hint,
                    "source_names": source_names,
                    "crawl_refs": [{"site_id": c.site_id, "item_id": c.id} for c in batch],
                },
            )

            workflow, _agent, eval_agent = build_research_author_workflow(
                llm=llm_client,
                decision_client=decision,
                storage=storage,
                foundry_iq=fiq,
                settings=settings,
            )
            run_result = await workflow.run(
                WorkflowStart(run_id=run_id, workflow_name="research_author", input_path=input_path)
            )
            outputs = run_result.get_outputs()
            if not outputs or not isinstance(outputs[-1], EvalOutcomeRef):
                raise RuntimeError(
                    "Research Author MAF workflow terminated without yielding an EvalOutcomeRef."
                )
            outcome = outputs[-1]

            batch_evaluations = eval_agent.evaluations or outcome.evaluations or [outcome.evaluation]
            all_evaluations.extend(batch_evaluations)
            total_revisions += outcome.evaluation.revisions
            last_evaluation = outcome.evaluation
            for entry in outcome.trace:
                combined_trace.append({"batch": batch_index, **entry})

            draft_out: dict[str, Any] = await storage.read_artifact(outcome.draft_path) or {}
            raw_related = draft_out.get("related_articles") or []
            related_models = [
                RelatedArticleRef(
                    id=str(ref.get("id", "")),
                    title=str(ref.get("title", "")),
                    connection=str(ref.get("connection", "Related research from Foundry IQ.")),
                )
                for ref in raw_related
                if isinstance(ref, dict) and ref.get("id") and ref.get("title")
            ]
            total_foundry_iq_related += len(related_models)

            if outcome.passed:
                breadth, novelty, importance = await decision.score_importance(
                    title=str(draft_out.get("title") or batch[0].title),
                    two_sentences=str(draft_out.get("two_sentences") or ""),
                    two_paragraphs=str(draft_out.get("two_paragraphs") or ""),
                    industry_focus=goals.industry_focus,
                    goals=goals.goals,
                )
                article_id = f"art-{uuid.uuid4().hex[:10]}"
                combined_text = "\n".join(f"{c.title} {c.summary} {c.full_text}" for c in batch)
                article = ResearchArticle(
                    id=article_id,
                    title=str(draft_out.get("title") or batch[0].title),
                    published_at=utc_now_iso(),
                    two_sentences=str(draft_out["two_sentences"]),
                    two_paragraphs=str(draft_out["two_paragraphs"]),
                    two_pages=str(draft_out["two_pages"]),
                    breadth_of_impact_score=breadth,
                    novelty_score=novelty,
                    importance_score=importance,
                    is_top_story_of_day=False,
                    is_new_highlight=True,
                    topics=[
                        str(t)
                        for t in (draft_out.get("topics") or extract_topics(batch[0].title, combined_text))
                    ],
                    source_site_ids=sorted({c.site_id for c in batch}),
                    source_urls=grounded_source_refs,
                    related_articles=related_models,
                    evaluation=outcome.evaluation,
                )
                await storage.save_article(article)
                created_articles.append(article)

                for item in batch:
                    await storage.save_crawled_item(
                        item.model_copy(
                            update={
                                "processed_by_researcher": True,
                                "next_retry_at": None,
                                "last_error": None,
                            }
                        ),
                        max_retained=settings.max_crawled_items_retained,
                    )
                    processed_crawl_ids.append(item.id)

                created_article_summaries.append(
                    {
                        "article_id": article_id,
                        "title": article.title,
                        "breadth_of_impact_score": breadth,
                        "novelty_score": novelty,
                        "importance_score": importance,
                        "source_count": len(grounded_source_refs),
                        "source_crawl_ids": [c.id for c in batch],
                        "foundry_iq_related_count": len(related_models),
                        "revisions": outcome.evaluation.revisions,
                        "draft_path": outcome.draft_path,
                        "eval_path": outcome.eval_path,
                        "passed": True,
                    }
                )
            else:
                any_failed = True
                eval_critique_summary = (
                    outcome.critique or outcome.evaluation.revision_feedback or ""
                ).strip()[:500] or "Failed Decision-1.1 evaluation after maximum revision attempts."
                for item in batch:
                    attempts = item.processing_attempts + 1
                    if attempts >= settings.research_max_item_failures:
                        quarantine_reason = f"Failed evaluation {attempts} times: {eval_critique_summary}"
                        updated_item = item.model_copy(
                            update={
                                "processing_attempts": attempts,
                                "last_error": eval_critique_summary,
                                "quarantined": True,
                                "quarantine_reason": quarantine_reason,
                                "next_retry_at": None,
                            }
                        )
                        await storage.save_crawled_item(
                            updated_item,
                            max_retained=settings.max_crawled_items_retained,
                        )
                        quarantined_crawl_ids.append(item.id)

                        notification = UserNotification(
                            id=f"notif-quarantine-{uuid.uuid4().hex[:10]}",
                            kind="quarantine_alert",
                            severity="warning",
                            agent_name="research_author",
                            title=f"Quarantined crawl item after {attempts} failed evaluations",
                            message=(
                                f"Research Author quarantined '{item.title}' ({item.site_name}) after "
                                f"{attempts} failed evaluation runs so it does not block the queue. "
                                f"Reason: {quarantine_reason}"
                            ),
                            details={
                                "crawl_item_id": item.id,
                                "site_id": item.site_id,
                                "site_name": item.site_name,
                                "title": item.title,
                                "attempts": attempts,
                                "reason": quarantine_reason,
                                "quarantine_reason": quarantine_reason,
                            },
                            created_at=current_dt,
                        )
                        await storage.save_notification(
                            notification,
                            max_retained=settings.max_notifications_retained,
                        )
                        quarantine_notification_ids.append(notification.id)
                    else:
                        backoff_minutes = settings.research_retry_backoff_minutes * (2 ** (attempts - 1))
                        next_retry_at = current_dt + timedelta(minutes=backoff_minutes)
                        updated_item = item.model_copy(
                            update={
                                "processing_attempts": attempts,
                                "last_error": eval_critique_summary,
                                "next_retry_at": next_retry_at,
                            }
                        )
                        await storage.save_crawled_item(
                            updated_item,
                            max_retained=settings.max_crawled_items_retained,
                        )
                        deferred_crawl_ids.append(item.id)

                created_article_summaries.append(
                    {
                        "article_id": None,
                        "title": str(draft_out.get("title") or batch[0].title),
                        "breadth_of_impact_score": 0,
                        "novelty_score": 0,
                        "importance_score": 0.0,
                        "source_count": len(grounded_source_refs),
                        "source_crawl_ids": [c.id for c in batch],
                        "foundry_iq_related_count": len(related_models),
                        "revisions": outcome.evaluation.revisions,
                        "draft_path": outcome.draft_path,
                        "eval_path": outcome.eval_path,
                        "passed": False,
                        "revision_feedback": outcome.evaluation.revision_feedback,
                    }
                )

        eval_trend_result: dict[str, Any] | None = None
        if all_evaluations:
            eval_trend_result = await record_eval_run_and_check_trends(
                storage,
                llm_client,
                settings,
                workflow_name="research_author",
                agent_name="research_author",
                run_id=run_id,
                evaluations=all_evaluations,
                base_instructions=RESEARCH_AUTHOR_INSTRUCTIONS,
            )

        top_story_article: ResearchArticle | None = None
        top_story_stock_count: int | None = None
        if created_articles:
            top_story_article = await recompute_daily_top_story_and_highlights(
                storage,
                new_article_ids=[a.id for a in created_articles],
            )
            updated_stock = await record_top_story_inflow(storage, top_story_article)
            top_story_stock_count = len(updated_stock.entries)

        remaining_unprocessed = await storage.list_crawl_items(unprocessed_only=True)
        remaining_eligible = [
            item for item in remaining_unprocessed if is_crawl_item_eligible(item, now=current_dt)
        ]
        artifacts_created = len(created_articles)
        primary_article = (
            max(
                created_articles,
                key=lambda a: (
                    a.importance_score,
                    a.breadth_of_impact_score,
                    a.novelty_score,
                    a.published_at,
                ),
            )
            if created_articles
            else None
        )
        primary_is_top = (
            primary_article is not None
            and top_story_article is not None
            and primary_article.id == top_story_article.id
        )
        first_summary = created_article_summaries[0] if created_article_summaries else {}
        workflow_status = "succeeded" if (artifacts_created > 0 and not any_failed) else "needs_review"

        if artifacts_created == 1 and primary_article is not None:
            summary = (
                f"Authored '{primary_article.title}' strictly offline from {len(processed_crawl_ids)} Storage crawl item(s) "
                f"and {total_foundry_iq_related} Foundry IQ connection(s) "
                f"(importance={primary_article.importance_score}, top_story={primary_is_top})."
            )
        elif artifacts_created > 1 and primary_article is not None:
            summary = (
                f"Authored {artifacts_created} distinct research briefs strictly offline from "
                f"{len(processed_crawl_ids)} Storage crawl item(s) and {total_foundry_iq_related} Foundry IQ connection(s); "
                f"top brief '{primary_article.title}' (importance={primary_article.importance_score})."
            )
        else:
            feedback_note = last_evaluation.revision_feedback if last_evaluation else "Evaluation failed."
            summary = (
                f"Research Author draft required review after {total_revisions} revision(s): {feedback_note}"
            )

        run = WorkflowRun(
            id=run_id,
            workflow="research_author",
            status=workflow_status,
            started_at=started_at,
            completed_at=utc_now_iso(),
            revisions=total_revisions,
            evaluation=primary_article.evaluation if primary_article else last_evaluation,
            summary=summary,
            artifacts_created=artifacts_created,
            details={
                "article_id": primary_article.id if primary_article else None,
                "article_ids": [a.id for a in created_articles],
                "articles_created": artifacts_created,
                "top_story_article_id": top_story_article.id if top_story_article else None,
                "top_story_stock_count": top_story_stock_count,
                "breadth_of_impact_score": (
                    primary_article.breadth_of_impact_score
                    if primary_article
                    else first_summary.get("breadth_of_impact_score", 0)
                ),
                "novelty_score": (
                    primary_article.novelty_score
                    if primary_article
                    else first_summary.get("novelty_score", 0)
                ),
                "importance_score": (
                    primary_article.importance_score
                    if primary_article
                    else first_summary.get("importance_score", 0.0)
                ),
                "is_top_story_of_day": primary_is_top,
                "source_crawl_ids": processed_crawl_ids,
                "deferred_crawl_ids": deferred_crawl_ids,
                "quarantined_crawl_ids": quarantined_crawl_ids,
                "quarantine_notification_ids": quarantine_notification_ids,
                "batches_planned": len(batches),
                "remaining_unprocessed_items": len(remaining_unprocessed),
                "remaining_eligible_items": len(remaining_eligible),
                "foundry_iq_related_count": total_foundry_iq_related,
                "articles": created_article_summaries,
                "eval_trends": eval_trend_result,
                "offline_only": True,
                "trace": combined_trace,
            },
        )
        await storage.save_workflow_run(run, max_retained=settings.max_workflow_runs_retained)
        set_span_attributes(
            workflow_span,
            {
                "outside_in.run_id": run.id,
                "outside_in.status": run.status,
                "outside_in.pass": "legacy_drafting",
                "outside_in.artifacts_created": run.artifacts_created,
                "outside_in.idle": False,
                "outside_in.revisions": run.revisions,
                "outside_in.eval.passed": (run.evaluation.passed if run.evaluation is not None else None),
            },
        )
        return run
    except BaseException as exc:
        span_exc = (type(exc), exc, exc.__traceback__)
        raise
    finally:
        span_stack.__exit__(*span_exc)
        if lease_acquired:
            await storage.release_workflow_lease("research_author", run_id, now=now)
        if owns_fiq and fiq is not None:
            await fiq.close()
        if owns_llm and llm_client is not None:
            await llm_client.close()
        if owns_decision and decision is not None:
            await decision.close()
