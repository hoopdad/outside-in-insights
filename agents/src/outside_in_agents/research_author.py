"""Research Author workflow (`ResearchAuthorAgent -> EvalAgent`, STRICTLY OFFLINE).

Lifecycle:
1. Read unprocessed `CrawlItem`s from durable storage and group them into topic batches on disk.
2. Run the MAF `ResearchAuthorAgent -> EvalAgent` loop (up to 4 passes) using ONLY Storage tools and
   the offline Foundry IQ related-article search tool — NEVER Web IQ or the public internet.
3. On Decision-1.1 approval, score breadth & novelty via Decision 1.1, attach strictly grounded
   `SourceRef`s from disk, save `ResearchArticle`s, mark crawls processed, and update Top Story.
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
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.foundry_iq_tools import build_research_foundry_iq_tools
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.models import (
    CrawlItem,
    RelatedArticleRef,
    ResearchArticle,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.helpers.podcast_stock import record_top_story_inflow
from outside_in_agents.helpers.research_support import (
    build_source_refs,
    extract_topics,
    group_crawl_items_for_articles,
    recompute_daily_top_story_and_highlights,
)
from outside_in_agents.helpers.storage import StorageRepository
from outside_in_agents.helpers.storage_tools import build_research_author_storage_tools
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.research_author_agent import ResearchAuthorAgent

EVAL_INSTRUCTIONS = (
    "Evaluate the strictly offline Research Author draft stored on disk. Verify that: "
    "(1) when authoring an article, `title`, `two_sentences` (exactly 2 crisp sentences), "
    "`two_paragraphs` (exactly 2 paragraphs separated by a blank line with inline `[Source Name]` citations), "
    "`two_pages` (detailed multi-section markdown with `##` headings, inline `[Source Name]` citations, and "
    "connections to Foundry IQ prior research), `topics`, and `related_articles` are complete and properly formatted "
    "(or, when zero unprocessed items exist, `no_new_items=true` with a clear status `summary`); "
    "(2) the content directly advances the owner's industry focus and stated goals; "
    "(3) all prose is written in the owner's configured language; and "
    "(4) `used_internet` is strictly false, no external URLs are fabricated, and all active `research_author` "
    "Storage addendums are obeyed."
)


def build_research_author_workflow(
    *,
    llm: FoundryLLMClient,
    decision_client: SystemOneDecisionClient,
    storage: StorageRepository,
    foundry_iq: FoundryIQClient,
    settings: Settings,
    max_attempts: int | None = None,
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
    )
    workflow = (
        WorkflowBuilder(
            start_executor=agent,
            max_iterations=max(limit, DEFAULT_MAX_ATTEMPTS) * 4,
            name="research_author_workflow",
            description="Offline Research Author agent gated by Microsoft Decision 1.1 EvalAgent.",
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


async def run_research_author(
    settings: Settings,
    storage: StorageRepository,
    *,
    foundry_iq: FoundryIQClient | None = None,
    llm: FoundryLLMClient | None = None,
    decision_client: SystemOneDecisionClient | None = None,
    max_articles_per_run: int = 4,
    max_items_per_article: int = 4,
) -> WorkflowRun:
    """Author ResearchArticle(s) strictly offline from Storage crawls + Foundry IQ via MAF workflow."""
    started_at = utc_now_iso()
    run_id = f"run-research-{uuid.uuid4().hex[:10]}"

    owns_fiq = foundry_iq is None
    owns_llm = llm is None
    owns_decision = decision_client is None
    fiq = foundry_iq or FoundryIQClient(settings, storage=storage)
    llm_client = llm or FoundryLLMClient(settings)
    decision = decision_client or SystemOneDecisionClient(settings)

    try:
        # STAGE 1: Load owner goals and unprocessed Storage crawl items, grouping into coherent batches.
        goals = await storage.get_goals()
        unprocessed = await storage.list_crawl_items(unprocessed_only=True)

        if not unprocessed:
            input_path = await storage.write_artifact(
                f"contexts/research_author/{run_id}/empty.json",
                {"run_id": run_id, "no_new_items": True, "crawl_refs": []},
            )
            workflow, _agent, _evaluator = build_research_author_workflow(
                llm=llm_client,
                decision_client=decision,
                storage=storage,
                foundry_iq=fiq,
                settings=settings,
            )
            res = await workflow.run(
                WorkflowStart(run_id=run_id, workflow_name="research_author", input_path=input_path)
            )
            outcome: EvalOutcomeRef = res.get_outputs()[-1]
            empty_draft = await storage.read_artifact(outcome.draft_path) or {}
            run = WorkflowRun(
                id=run_id,
                workflow="research_author",
                status=outcome.status,
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=outcome.evaluation.revisions,
                evaluation=outcome.evaluation,
                summary=str(
                    empty_draft.get("summary")
                    or "No unprocessed crawl items waiting in Azure Storage; existing research articles are up to date."
                ),
                artifacts_created=0,
                details={
                    "unprocessed_items": 0,
                    "batches_planned": 0,
                    "article_ids": [],
                    "offline_only": True,
                    "draft_path": outcome.draft_path,
                    "eval_path": outcome.eval_path,
                    "trace": outcome.trace,
                },
            )
            await storage.save_workflow_run(run)
            return run

        batches: list[list[CrawlItem]] = group_crawl_items_for_articles(
            unprocessed,
            max_articles_per_run=max_articles_per_run,
            max_items_per_article=max_items_per_article,
        )

        # STAGE 2: For each batch, stage lightweight crawl references on disk and run MAF agent -> eval.
        created_articles: list[ResearchArticle] = []
        created_article_summaries: list[dict[str, Any]] = []
        processed_crawl_ids: list[str] = []
        combined_trace: list[dict[str, Any]] = []
        total_revisions = 0
        total_foundry_iq_related = 0
        last_evaluation = None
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

            workflow, _agent, _evaluator = build_research_author_workflow(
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

            total_revisions += outcome.evaluation.revisions
            last_evaluation = outcome.evaluation
            for entry in outcome.trace:
                combined_trace.append({"batch": batch_index, **entry})

            # STAGE 3: Read finalized draft from disk, score with Decision 1.1, and publish on PASS.
            draft_out: dict[str, Any] = await storage.read_artifact(outcome.draft_path) or {}
            breadth, novelty, importance = await decision.score_importance(
                title=str(draft_out.get("title") or batch[0].title),
                two_sentences=str(draft_out.get("two_sentences") or ""),
                two_paragraphs=str(draft_out.get("two_paragraphs") or ""),
                industry_focus=goals.industry_focus,
                goals=goals.goals,
            )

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
                    # Strictly grounded from persisted CrawlItems — never LLM-fabricated.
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
                        "foundry_iq_related_count": len(related_models),
                        "revisions": outcome.evaluation.revisions,
                        "draft_path": outcome.draft_path,
                        "eval_path": outcome.eval_path,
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
                        "foundry_iq_related_count": len(related_models),
                        "revisions": outcome.evaluation.revisions,
                        "draft_path": outcome.draft_path,
                        "eval_path": outcome.eval_path,
                        "passed": False,
                        "revision_feedback": outcome.evaluation.revision_feedback,
                    }
                )

        # STAGE 4: Recompute daily Top Story / highlights, flow Top Story into Podcast Stock, and save receipt.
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
        if owns_decision:
            await decision.close()
