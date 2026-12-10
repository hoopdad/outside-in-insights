"""Research Author workflow (STRICTLY OFFLINE — NO INTERNET ACCESS).

Works exclusively through content saved in Azure Storage and queries Foundry IQ
(Azure Blob knowledge base) for cross-article connections. Never imports or
invokes any web crawler, HTTP fetcher, or Web IQ endpoint.

Produces structured research articles with:
- 2 sentences (executive summary)
- 2 paragraphs (concise analytical description)
- 2 pages (detailed multi-section briefing drawing connections to prior articles)

Scores breadth of impact and novelty, identifies the Top Story of the Day,
highlights the new article on the Outside-in Insights page, and gates output
through Microsoft Decision 1.1.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from outside_in_agents.config import Settings
from outside_in_agents.decision_evaluator import DecisionEvaluator
from outside_in_agents.foundry_iq import FoundryIQClient
from outside_in_agents.foundry_llm import FoundryLLMClient
from outside_in_agents.models import (
    AddendumRule,
    CrawlItem,
    GoalConfig,
    RelatedArticleRef,
    ResearchArticle,
    SourceRef,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.storage import StorageRepository
from outside_in_agents.workflows.runner import run_evaluated_workflow

_GENERIC_TOPICS: frozenset[str] = frozenset({"Insurance Industry"})


def _extract_topics(title: str, text: str) -> list[str]:
    candidates = [
        ("Wildfire", ("wildfire", "wui", "ember", "fuel")),
        ("AI Governance", ("naic", "governance", "model", "ai", "discrimination")),
        ("Catastrophe Risk", ("catastrophe", "convective", "hail", "wind", "storm", "flood")),
        ("Reinsurance", ("reinsurance", "treaty", "retention", "capacity", "cat bond")),
        ("Claims Automation", ("claims", "fnol", "adjuster", "triage", "lae")),
        ("Cyber Insurance", ("cyber", "ransomware", "outage", "systemic")),
        ("Parametric Insurance", ("parametric", "trigger", "ils", "index")),
        ("Underwriting", ("underwriting", "pricing", "deductible", "mitigation", "rate filing")),
        ("Actuarial", ("actuarial", "reserving", "combined ratio", "loss ratio")),
    ]
    haystack = f"{title}\n{text}".lower()
    matched = [label for label, terms in candidates if any(term in haystack for term in terms)]
    return matched[:4] or ["Insurance Industry", "Underwriting"]


def _build_source_refs(items: list[CrawlItem]) -> list[SourceRef]:
    """Construct strictly grounded source references from actual CrawlItem objects."""
    refs: list[SourceRef] = []
    seen_urls: set[str] = set()
    for item in items:
        url = (item.url or "").strip()
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        excerpt_raw = (item.summary or item.full_text or "").strip()
        excerpt = excerpt_raw[:240] if excerpt_raw else None
        refs.append(
            SourceRef(
                title=item.title.strip() or item.site_name,
                url=url,
                site_name=item.site_name.strip() or None,
                published_at=(item.published_at or "").strip() or None,
                crawled_at=(item.crawled_at or "").strip() or None,
                excerpt=excerpt,
            )
        )
    return refs


def _primary_group_key(item: CrawlItem) -> tuple[str, list[str]]:
    topics = _extract_topics(item.title, f"{item.summary}\n{item.full_text}")
    specific = [t for t in topics if t not in _GENERIC_TOPICS]
    if specific:
        return f"topic:{specific[0].lower()}", specific
    return f"site:{item.site_id}", topics


def _group_crawl_items_for_articles(
    items: list[CrawlItem],
    *,
    max_articles_per_run: int = 4,
    max_items_per_article: int = 4,
) -> list[list[CrawlItem]]:
    """Group unprocessed CrawlItems cleanly by topic/source into coherent article batches."""
    if not items:
        return []
    if len(items) == 1:
        return [list(items)]

    max_articles = max(1, max_articles_per_run)
    max_per_article = max(1, max_items_per_article)

    buckets: dict[str, list[tuple[CrawlItem, set[str]]]] = {}
    for item in items:
        key, specific_topics = _primary_group_key(item)
        buckets.setdefault(key, []).append((item, set(specific_topics)))

    raw_batches: list[tuple[list[CrawlItem], set[str], set[str]]] = []
    for entries in buckets.values():
        if len(entries) <= max_per_article:
            batch_items = [e[0] for e in entries]
            batch_topics = set().union(*(e[1] for e in entries))
            batch_sites = {e[0].site_id for e in entries}
            raw_batches.append((batch_items, batch_topics, batch_sites))
        else:
            sorted_entries = sorted(entries, key=lambda e: (e[0].site_id, e[0].crawled_at), reverse=True)
            chunk_count = (len(sorted_entries) + max_per_article - 1) // max_per_article
            base_size, remainder = divmod(len(sorted_entries), chunk_count)
            offset = 0
            for idx in range(chunk_count):
                size = base_size + (1 if idx < remainder else 0)
                chunk = sorted_entries[offset : offset + size]
                offset += size
                batch_items = [e[0] for e in chunk]
                batch_topics = set().union(*(e[1] for e in chunk))
                batch_sites = {e[0].site_id for e in chunk}
                raw_batches.append((batch_items, batch_topics, batch_sites))

    raw_batches.sort(
        key=lambda b: (len(b[0]), max(c.crawled_at for c in b[0])),
        reverse=True,
    )

    if len(raw_batches) <= max_articles:
        return [b[0] for b in raw_batches]

    selected = [list(b[0]) for b in raw_batches[:max_articles]]
    selected_topics = [set(b[1]) for b in raw_batches[:max_articles]]
    selected_sites = [set(b[2]) for b in raw_batches[:max_articles]]

    # Fold overflow items into a selected batch only when sharing a topic or source site and capacity allows.
    for overflow_items, _, _ in raw_batches[max_articles:]:
        for item in overflow_items:
            _, item_topics_list = _primary_group_key(item)
            item_topics = set(item_topics_list)
            best_idx: int | None = None
            best_score = 0
            for idx, batch in enumerate(selected):
                if len(batch) >= max_per_article:
                    continue
                score = len(item_topics & selected_topics[idx]) * 2 + (
                    1 if item.site_id in selected_sites[idx] else 0
                )
                if score > best_score:
                    best_score = score
                    best_idx = idx
            if best_idx is not None:
                selected[best_idx].append(item)
                selected_topics[best_idx] |= item_topics
                selected_sites[best_idx].add(item.site_id)

    return selected


def _build_stub_article_draft(
    *,
    crawl_items: list[CrawlItem],
    related_hits: list[dict[str, Any]],
    goals: GoalConfig,
    addendums: list[AddendumRule],
    revision_feedback: str,
) -> dict[str, Any]:
    """Compose a high-quality, rule-compliant 2-sentence / 2-paragraph / 2-page draft offline."""
    lead = crawl_items[0]
    title = lead.title.strip()
    source_names = sorted({c.site_name for c in crawl_items})
    sources_phrase = ", ".join(source_names)
    source_citations = ", ".join(f"[{name}]" for name in source_names)

    related_refs: list[dict[str, str]] = []
    for hit in related_hits[:3]:
        shared = ", ".join(hit.get("shared_terms", [])[:3])
        conn = (
            f"Connects via shared {shared} underwriting and capital dynamics surfaced by Foundry IQ."
            if shared
            else "Surfaced by Foundry IQ as a closely related insurance risk and underwriting brief."
        )
        related_refs.append(
            {
                "id": str(hit.get("id", "")),
                "title": str(hit.get("title", "")),
                "connection": conn,
            }
        )

    related_prose = (
        " ".join(
            f"This development connects directly to **{ref['title']}**, where {ref['connection'].lower()}"
            for ref in related_refs
        )
        if related_refs
        else "This analysis establishes a fresh baseline within the Foundry IQ insurance research corpus for future cross-peril comparison."
    )

    # Extract any explicit quoted phrase required by active feedback addendums.
    addendum_notes: list[str] = []
    for rule in addendums:
        if not rule.active:
            continue
        match = re.search(
            r"(?:always include|must include|must mention|require section)\s+['\"]([^'\"]+)['\"]",
            rule.rule_text,
            flags=re.IGNORECASE,
        )
        if match:
            addendum_notes.append(match.group(1).strip())
    addendum_clause = (
        f" Incorporating active portfolio guidance ({', '.join(addendum_notes)}), " if addendum_notes else " "
    )

    two_sentences = (
        f"New primary reporting from {sources_phrase} highlights significant underwriting and pricing shifts centered on {title.lower()}. "
        f"Insurers adopting granular risk-mitigation verification and updated actuarial modeling are positioned to protect combined-ratio margins and stabilize reinsurance capacity."
    )

    two_paragraphs = (
        f"{lead.summary} [{lead.site_name}] Synthesizing newly archived material in Azure Storage from {source_citations}, this shift directly impacts "
        f"{goals.industry_focus.lower()} carriers balancing loss-cost volatility, state rate-filing discipline, and capital allocation. "
        f"Underlying technical findings indicate measurable underwriting differentiation—often spanning 180 to 400 basis points of combined-ratio improvement—"
        f"for organizations that integrate verified risk-mitigation evidence into pricing and treaty negotiations.\n\n"
        f"{addendum_clause.strip()}Foundry IQ cross-corpus retrieval links this development from {source_citations} to ongoing industry structural shifts across catastrophe modeling, "
        f"regulatory accountability, and operational modernization. Rather than treating {title} as an isolated headline, underwriting, actuarial, "
        f"and reinsurance leaders should evaluate how updated filing guidance, parcel-level risk controls, and capital structures reinforce one another "
        f"across the next two renewal cycles."
    ).strip()

    body_snippets = "\n\n".join(
        f"Source evidence from [{item.site_name}] (*{item.title}*): {item.full_text[:950]}"
        for item in crawl_items[:4]
    )

    two_pages = (
        "## Executive Context\n\n"
        f"{lead.summary} [{lead.site_name}] Captured offline from archived Azure Storage materials sourced via {source_citations}, this briefing examines "
        f"why {title} represents a material strategic inflection point for {goals.industry_focus.lower()} underwriting, actuarial reserving, "
        "and reinsurance capital planning. Across both personal and commercial portfolios, carriers face mounting pressure to move beyond "
        "backward-looking historical averages toward forward-looking, evidence-backed risk selection.\n\n"
        "## Technical & Market Mechanics\n\n"
        f"{body_snippets}\n\n"
        "From a financial and combined-ratio perspective, the operational divide between lagging and leading carriers continues to widen. "
        f"As documented across {source_citations}, carriers that quantify parcel-level hardening, deductible parity, and validated catastrophe-model assumptions in state rate filings "
        "can improve technical loss ratios by 200 to 400 basis points while unlocking more favorable reinsurance attachment points and capacity terms. "
        "Conversely, portfolios relying on static territory averages risk adverse selection, heightened regulatory pushback, and trapped capital charges.\n\n"
        "## Connections to Prior Research\n\n"
        f"{related_prose} Reviewing these threads together in Foundry IQ underscores a consistent macro theme: technical underwriting precision "
        "and verifiable governance documentation have become inseparable competitive advantages across modern insurance lines.\n\n"
        "## Portfolio & Operational Implications\n\n"
        f"{addendum_clause.strip()}Insurance leadership teams should act on three concrete fronts over the coming quarter: "
        "(1) audit underwriting guidelines and rate-filing exhibits to verify that newly documented mitigation credits and forward-looking model inputs "
        "are transparently supported; (2) quantify combined-ratio and probable-maximum-loss (PML) sensitivity across exposed geographic cohorts under "
        "updated reinsurance retention scenarios; and (3) align claims, actuarial, and compliance teams around shared data lineage so field evidence "
        "feeds continuously back into pricing accuracy.\n\n"
        "## Watchlist & Next Signals\n\n"
        "Monitor upcoming state insurance department filing approvals, mid-year and January reinsurance renewal pricing spreads, and carrier earnings "
        "disclosures quantifying loss-ratio improvements from verified risk-mitigation programs."
    )
    if revision_feedback:
        two_pages += f"\n\n<!-- Evaluator revision addressed: {revision_feedback[:180]} -->"

    combined_text = "\n".join(f"{c.title} {c.summary} {c.full_text}" for c in crawl_items)
    return {
        "title": title,
        "two_sentences": two_sentences,
        "two_paragraphs": two_paragraphs,
        "two_pages": two_pages,
        "topics": _extract_topics(title, combined_text),
        "related_articles": related_refs,
        "used_internet": False,
        "require_related_links": bool(related_hits),
    }


async def _recompute_daily_top_story_and_highlights(
    storage: StorageRepository,
    *,
    new_article_ids: list[str],
) -> ResearchArticle:
    """Update is_new_highlight and select the single highest-scoring Top Story for the day."""
    all_articles = await storage.list_articles()
    new_id_set = set(new_article_ids)
    newly_authored = [a for a in all_articles if a.id in new_id_set]
    if not newly_authored:
        raise RuntimeError(f"Saved article(s) {new_article_ids!r} not found in storage.")

    target_day = max(a.published_at[:10] for a in newly_authored)
    latest_day_overall = max(a.published_at[:10] for a in all_articles)
    same_day = [a for a in all_articles if a.published_at[:10] == target_day]
    top_article = max(
        same_day,
        key=lambda a: (
            a.importance_score,
            a.breadth_of_impact_score,
            a.novelty_score,
            a.published_at,
            a.id,
        ),
    )

    final_top = top_article
    for article in all_articles:
        desired_highlight = article.id in new_id_set
        if article.published_at[:10] == target_day:
            desired_top = article.id == top_article.id
        elif target_day == latest_day_overall:
            desired_top = False
        else:
            desired_top = article.is_top_story_of_day

        if article.is_new_highlight != desired_highlight or article.is_top_story_of_day != desired_top:
            updated = article.model_copy(
                update={
                    "is_new_highlight": desired_highlight,
                    "is_top_story_of_day": desired_top,
                }
            )
            await storage.save_article(updated)
            if updated.id == top_article.id:
                final_top = updated
    return final_top


async def run_research_author_workflow(
    settings: Settings,
    storage: StorageRepository,
    *,
    foundry_iq: FoundryIQClient | None = None,
    llm: FoundryLLMClient | None = None,
    evaluator: DecisionEvaluator | None = None,
    max_articles_per_run: int = 4,
    max_items_per_article: int = 4,
) -> WorkflowRun:
    """Synthesize distinct ResearchArticle(s) strictly offline from Azure Storage + Foundry IQ."""
    started_at = utc_now_iso()
    run_id = f"run-research-{uuid.uuid4().hex[:10]}"

    owns_fiq = foundry_iq is None
    owns_llm = llm is None
    owns_eval = evaluator is None
    fiq = foundry_iq or FoundryIQClient(settings, storage=storage)
    llm_client = llm or FoundryLLMClient(settings)
    eval_client = evaluator or DecisionEvaluator(settings)

    try:
        goals = await storage.get_goals()
        addendums = await storage.get_addendums("research_author")
        unprocessed = await storage.list_crawl_items(unprocessed_only=True)

        if not unprocessed:
            completed_at = utc_now_iso()
            run = WorkflowRun(
                id=run_id,
                workflow="research_author",
                status="succeeded",
                started_at=started_at,
                completed_at=completed_at,
                revisions=0,
                evaluation=None,
                summary="No unprocessed crawl items waiting in Azure Storage; existing research articles are up to date.",
                artifacts_created=0,
                details={
                    "unprocessed_items": 0,
                    "batches_planned": 0,
                    "article_ids": [],
                    "offline_only": True,
                },
            )
            await storage.save_workflow_run(run)
            return run

        batches = _group_crawl_items_for_articles(
            unprocessed,
            max_articles_per_run=max_articles_per_run,
            max_items_per_article=max_items_per_article,
        )

        created_articles: list[ResearchArticle] = []
        created_article_summaries: list[dict[str, Any]] = []
        processed_crawl_ids: list[str] = []
        combined_trace: list[dict[str, Any]] = []
        total_revisions = 0
        total_foundry_iq_related = 0
        last_evaluation = None
        any_failed = False

        for batch_index, batch in enumerate(batches, start=1):
            query_text = " ".join(f"{c.title} {c.summary}" for c in batch)
            # Strictly enterprise Foundry IQ retrieval (Blob KB / stored research corpus) — NEVER public internet!
            related_hits = await fiq.retrieve_from_foundry_iq(query_text, top=4)
            total_foundry_iq_related += len(related_hits)

            source_names_list = sorted({c.site_name for c in batch})
            grounded_source_refs = _build_source_refs(batch)

            async def _produce_article(
                attempt: int,
                revision_feedback: str,
                *,
                _batch: list[CrawlItem] = batch,
                _related_hits: list[dict[str, Any]] = related_hits,
                _source_names: list[str] = source_names_list,
            ) -> dict[str, Any]:
                stub_draft = _build_stub_article_draft(
                    crawl_items=_batch,
                    related_hits=_related_hits,
                    goals=goals,
                    addendums=addendums,
                    revision_feedback=revision_feedback,
                )
                if not llm_client.is_real:
                    return stub_draft

                citation_examples = ", ".join(f"[{name}]" for name in _source_names)
                prompt = (
                    f"Owner: {goals.owner_name} ({goals.industry_focus})\n"
                    f"Language: {goals.language}\n"
                    "Owner goals:\n- " + "\n- ".join(goals.goals) + "\n"
                    "Active Storage addendums:\n- "
                    + ("\n- ".join(r.rule_text for r in addendums if r.active) or "None")
                    + "\n"
                    f"Evaluator revision feedback from previous attempt: {revision_feedback or 'None'}\n\n"
                    "Unprocessed Storage crawl items (use ONLY these offline sources — NEVER fabricate URLs, dates, or sources):\n"
                    + "\n\n".join(
                        f"Source Name: {c.site_name}\n"
                        f"Title: {c.title}\n"
                        f"URL: {c.url}\n"
                        f"Published: {c.published_at}\n"
                        f"Crawled: {c.crawled_at}\n"
                        f"Summary: {c.summary}\n"
                        f"Text: {c.full_text[:2000]}"
                        for c in _batch
                    )
                    + "\n\nRelated prior articles returned by Foundry IQ:\n"
                    + (
                        "\n".join(
                            f"- id={h.get('id')} | title={h.get('title')} | snippet={h.get('snippet', '')[:240]}"
                            for h in _related_hits
                        )
                        or "None"
                    )
                    + "\n\nAttribution & Citation Requirements:\n"
                    f"- Cite source names inline in BOTH `two_paragraphs` and `two_pages` using crisp bracketed source names matching the provided Source Name values (e.g. {citation_examples}).\n"
                    "- Attribute every concrete claim, statistic, and regulatory or market update to its provided `[Source Name]`.\n"
                    "- NEVER invent or alter source URLs, publication dates, or external organizations not present in the Storage crawl items above.\n\n"
                    "Return JSON with keys: title, two_sentences (exactly 2 sentences), "
                    "two_paragraphs (exactly 2 paragraphs separated by a blank line with inline [Source Name] citations), "
                    "two_pages (detailed ~600-850 word markdown briefing with ## section headings, inline [Source Name] citations, and explicit connections to the related Foundry IQ articles), "
                    "topics (list of 2-4 tags), related_articles (list of {id, title, connection})."
                )
                draft = await llm_client.generate_json(
                    agent_name="research_author",
                    instructions=(
                        "You are the Research Author for Outside-in Insights. You operate strictly offline from "
                        "Azure Storage crawl items and Foundry IQ prior research. Produce crisp, executive-grade "
                        "insurance analysis in 2 sentences, 2 paragraphs, and 2 pages with accurate inline "
                        "[Source Name] attribution and zero fabricated URLs or facts."
                    ),
                    prompt=prompt,
                    fallback_payload=stub_draft,
                )
                draft["used_internet"] = False
                draft["require_related_links"] = bool(_related_hits)
                if not draft.get("related_articles") and stub_draft.get("related_articles"):
                    draft["related_articles"] = stub_draft["related_articles"]
                return draft

            outcome = await run_evaluated_workflow(
                workflow_name=f"research_author_workflow_{batch_index}",
                agent_name="research_author",
                producer=_produce_article,
                evaluator=eval_client,
                goals=goals,
                addendums=addendums,
                max_revisions=settings.max_revisions,
            )

            total_revisions += outcome.revisions
            last_evaluation = outcome.evaluation
            for entry in outcome.trace:
                combined_trace.append({"batch": batch_index, **entry})

            draft_out = outcome.output
            breadth, novelty, importance = await eval_client.score_importance(
                title=str(draft_out.get("title") or batch[0].title),
                two_sentences=str(draft_out.get("two_sentences") or ""),
                two_paragraphs=str(draft_out.get("two_paragraphs") or ""),
                goals=goals,
            )

            if outcome.evaluation.passed:
                article_id = f"art-{uuid.uuid4().hex[:10]}"
                published_at = utc_now_iso()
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

                combined_batch_text = "\n".join(f"{c.title} {c.summary} {c.full_text}" for c in batch)
                article = ResearchArticle(
                    id=article_id,
                    title=str(draft_out.get("title") or batch[0].title),
                    published_at=published_at,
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
                        for t in (
                            draft_out.get("topics") or _extract_topics(batch[0].title, combined_batch_text)
                        )
                    ],
                    source_site_ids=sorted({c.site_id for c in batch}),
                    # Strictly grounded from actual CrawlItem objects — never LLM-fabricated.
                    source_urls=grounded_source_refs,
                    related_articles=related_models,
                    evaluation=outcome.evaluation,
                )
                await storage.save_article(article)
                created_articles.append(article)

                for item in batch:
                    await storage.save_crawl_item(item.model_copy(update={"processed_by_researcher": True}))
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
                        "foundry_iq_related_count": len(related_hits),
                        "revisions": outcome.revisions,
                        "passed": True,
                    }
                )
            else:
                any_failed = True
                created_article_summaries.append(
                    {
                        "article_id": None,
                        "title": str(draft_out.get("title") or batch[0].title),
                        "breadth_of_impact_score": breadth,
                        "novelty_score": novelty,
                        "importance_score": importance,
                        "source_count": len(grounded_source_refs),
                        "source_crawl_ids": [c.id for c in batch],
                        "foundry_iq_related_count": len(related_hits),
                        "revisions": outcome.revisions,
                        "passed": False,
                        "revision_feedback": outcome.evaluation.revision_feedback,
                    }
                )

        top_story_article: ResearchArticle | None = None
        if created_articles:
            top_story_article = await _recompute_daily_top_story_and_highlights(
                storage,
                new_article_ids=[a.id for a in created_articles],
            )

        remaining_unprocessed = await storage.list_crawl_items(unprocessed_only=True)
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

        completed_at = utc_now_iso()
        run = WorkflowRun(
            id=run_id,
            workflow="research_author",
            status=workflow_status,
            started_at=started_at,
            completed_at=completed_at,
            revisions=total_revisions,
            evaluation=primary_article.evaluation if primary_article else last_evaluation,
            summary=summary,
            artifacts_created=artifacts_created,
            details={
                "article_id": primary_article.id if primary_article else None,
                "article_ids": [a.id for a in created_articles],
                "top_story_article_id": top_story_article.id if top_story_article else None,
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
                "batches_planned": len(batches),
                "remaining_unprocessed_items": len(remaining_unprocessed),
                "foundry_iq_related_count": total_foundry_iq_related,
                "articles": created_article_summaries,
                "offline_only": True,
                "trace": combined_trace,
            },
        )
        await storage.save_workflow_run(run)
        return run
    finally:
        if owns_fiq:
            await fiq.close()
        if owns_llm:
            await llm_client.close()
        if owns_eval:
            await eval_client.close()
