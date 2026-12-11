"""Tests for the strictly offline Research Author MAF workflow, Foundry IQ tool, and disk handoffs."""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

import pytest
from test_doubles import _build_default_draft, make_decision_client, make_test_llm

from outside_in_agents import research_author, research_author_agent
from outside_in_agents.helpers import foundry_iq_tools, research_support
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.models import CrawlItem
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.research_author import build_research_author_workflow, run_research_author


class _SpyFoundryIQ(FoundryIQClient):
    """Spy verifying Research Author ONLY calls offline Foundry IQ (never Web IQ)."""

    def __init__(self, settings: Settings, storage: LocalFileStorageRepository) -> None:
        super().__init__(settings, storage=storage)
        self.foundry_iq_calls: list[str] = []
        self.web_iq_calls: list[str] = []

    async def retrieve_from_foundry_iq(
        self,
        query: str,
        top: int = 5,
        exclude_article_ids: set[str] | None = None,
    ) -> list[dict]:
        self.foundry_iq_calls.append(query)
        return await super().retrieve_from_foundry_iq(query, top=top, exclude_article_ids=exclude_article_ids)

    async def retrieve_from_web_iq(
        self,
        query: str,
        allowed_domains: list[str] | None = None,
        top: int = 5,
    ) -> list[dict]:
        self.web_iq_calls.append(query)
        raise AssertionError("Research Author MUST NOT call Web IQ / internet retrieval!")


def test_research_author_has_zero_internet_imports_or_web_tools(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    sig = inspect.signature(run_research_author)
    assert "crawler" not in sig.parameters
    for mod in (research_author, research_author_agent, research_support, foundry_iq_tools):
        source_code = Path(mod.__file__).read_text(encoding="utf-8")
        assert "web_crawler" not in source_code
        assert "web_iq_tools" not in source_code
        assert "import httpx" not in source_code
        assert "retrieve_from_web_iq" not in source_code

    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings)
    fiq = FoundryIQClient(test_settings, storage=seeded_storage)
    _wf, agent, _evaluator = build_research_author_workflow(
        llm=llm,
        decision_client=decision,
        storage=seeded_storage,
        foundry_iq=fiq,
        settings=test_settings,
    )
    tool_names = {t.name for t in agent.tools}
    assert "search_foundry_iq_related_articles" in tool_names
    assert "read_crawled_item" in tool_names
    assert "write_storage_artifact" in tool_names
    assert "search_web_iq" not in tool_names
    assert "fetch_trusted_site_page" not in tool_names


@pytest.mark.asyncio
async def test_research_author_reads_disk_calls_foundry_iq_tool_and_publishes_top_story(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    spy_fiq = _SpyFoundryIQ(test_settings, seeded_storage)
    llm, chat = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)

    unprocessed_before = await seeded_storage.list_crawl_items(unprocessed_only=True)
    assert len(unprocessed_before) >= 1

    run = await run_research_author(
        test_settings,
        seeded_storage,
        foundry_iq=spy_fiq,
        llm=llm,
        decision_client=decision,
    )

    assert run.status == "succeeded"
    assert run.artifacts_created == 1
    assert run.details["offline_only"] is True
    assert len(spy_fiq.foundry_iq_calls) == 1
    assert len(spy_fiq.web_iq_calls) == 0

    tool_names = [name for name, _ in chat.tool_calls_made]
    assert "read_goals" in tool_names
    assert "read_storage_artifact" in tool_names
    assert "read_crawled_item" in tool_names
    assert "search_foundry_iq_related_articles" in tool_names
    assert "write_storage_artifact" in tool_names

    article_id = run.details["article_id"]
    assert article_id is not None
    article = await seeded_storage.get_article(article_id)
    assert article is not None

    assert len(article.two_sentences.split()) >= 15
    paragraphs = [p.strip() for p in article.two_paragraphs.split("\n\n") if p.strip()]
    assert len(paragraphs) == 2
    assert len(article.two_pages.split()) >= 280
    assert "## Connections to Prior Research" in article.two_pages

    assert len(article.related_articles) >= 1
    assert 1 <= article.breadth_of_impact_score <= 100
    assert 1 <= article.novelty_score <= 100
    expected_importance = round(0.6 * article.breadth_of_impact_score + 0.4 * article.novelty_score, 1)
    assert article.importance_score == expected_importance
    assert article.is_new_highlight is True
    assert article.evaluation.passed is True

    all_articles = await seeded_storage.list_articles()
    today_prefix = article.published_at[:10]
    today_articles = [a for a in all_articles if a.published_at[:10] == today_prefix]
    top_today = [a for a in today_articles if a.is_top_story_of_day]
    assert len(top_today) == 1
    assert top_today[0].importance_score == max(a.importance_score for a in today_articles)

    assert await seeded_storage.list_crawl_items(unprocessed_only=True) == []
    assert len(article.source_urls) == 1
    src_ref = article.source_urls[0]
    src_item = unprocessed_before[0]
    assert src_ref.title == src_item.title
    assert src_ref.url == src_item.url
    assert src_ref.site_name == src_item.site_name
    assert src_ref.published_at == src_item.published_at
    assert src_ref.crawled_at == src_item.crawled_at
    assert src_ref.excerpt == src_item.summary[:240]

    # Second run with 0 unprocessed items STILL runs EvalAgent (never bypassed!)
    run_empty = await run_research_author(
        test_settings,
        seeded_storage,
        foundry_iq=spy_fiq,
        llm=llm,
        decision_client=decision,
    )
    assert run_empty.status == "succeeded"
    assert run_empty.artifacts_created == 0
    assert run_empty.evaluation is not None and run_empty.evaluation.passed is True


@pytest.mark.asyncio
async def test_research_author_groups_many_crawl_items_and_ignores_fabricated_urls(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        await repo.ensure_seeded()
        assert await repo.list_articles() == []

        topics_seed = [
            (
                "wildfire",
                "site-swissre",
                "Swiss Re Institute",
                "https://www.swissre.com/institute/research/wildfire-mitigation",
                "Wildfire Ember Mitigation & WUI Parcel Underwriting Study",
                "Parcel-level wildfire ember protection cuts WUI homeowners losses by 45% across western carriers.",
            ),
            (
                "ai-gov",
                "site-naic",
                "NAIC Newsroom",
                "https://content.naic.org/newsroom/ai-governance-bulletin",
                "NAIC AI Governance Model Bulletin & Unfair Discrimination Audit Rules",
                "State regulators publish enforceable NAIC model governance checklists for third-party AI underwriting tools.",
            ),
            (
                "cyber",
                "site-munichre",
                "Munich Re Topics & Insights",
                "https://www.munichre.com/en/insights/cyber-outage-aggregation",
                "Systemic Cyber Cloud Outage Waiting Periods & Ransomware Aggregation",
                "Cyber reinsurers standardize systemic cloud-outage waiting periods and ransomware accumulation sublimits.",
            ),
            (
                "parametric",
                "site-artemis",
                "Artemis — Catastrophe Bonds & ILS",
                "https://www.artemis.bm/news/parametric-ils-trigger-index",
                "Parametric Trigger Index Innovations Expand Cat Bond ILS Capacity",
                "Institutional ILS investors deploy parametric hurricane and earthquake index triggers to speed post-event payouts.",
            ),
        ]

        counts = [4, 4, 3, 3]
        total_seeded_crawls = 0
        for (slug, site_id, site_name, base_url, base_title, base_summary), count in zip(
            topics_seed, counts, strict=True
        ):
            for idx in range(count):
                total_seeded_crawls += 1
                await repo.save_crawl_item(
                    CrawlItem(
                        id=f"crawl-{slug}-{idx}",
                        site_id=site_id,
                        site_name=site_name,
                        url=f"{base_url}-{idx}.html",
                        title=f"{base_title} (Part {idx + 1})",
                        published_at=f"2026-12-10T0{idx}:30:00Z",
                        crawled_at=f"2026-12-10T1{idx}:00:00Z",
                        summary=f"{base_summary} Technical exhibit {idx + 1} quantifies combined-ratio improvements.",
                        full_text=(
                            f"{base_summary} Detailed insurance underwriting analysis {idx + 1} covering actuarial "
                            "reserving, catastrophe retention layers, and state regulatory compliance."
                        ),
                        outbound_links=[],
                        processed_by_researcher=False,
                    )
                )

        def _draft_with_fabricated_url(
            system_text: str, data: dict[str, Any], attempt: int
        ) -> dict[str, Any]:
            draft = _build_default_draft(
                system_text,
                data["context"],
                data["crawl_docs"],
                data["fiq_hits"],
                data["goals"],
            )
            draft["source_urls"] = [
                {"title": "Hallucinated Source", "url": "https://fabricated.example.invalid/fake"}
            ]
            return draft

        llm, _chat = make_test_llm(test_settings, custom_draft_builder=_draft_with_fabricated_url)
        decision = make_decision_client(test_settings, always_pass=True)

        run = await run_research_author(
            test_settings,
            repo,
            llm=llm,
            decision_client=decision,
        )

        assert run.status == "succeeded"
        assert run.artifacts_created == 4
        assert len(run.details["article_ids"]) == 4
        assert len(run.details["source_crawl_ids"]) == total_seeded_crawls
        assert run.details["remaining_unprocessed_items"] == 0
        assert await repo.list_crawl_items(unprocessed_only=True) == []

        articles = await repo.list_articles()
        assert len(articles) == 4
        all_attributed_urls: set[str] = set()
        for article in articles:
            assert article.is_new_highlight is True
            assert 3 <= len(article.source_urls) <= 4
            for ref in article.source_urls:
                assert "fabricated.example.invalid" not in ref.url
                assert ref.site_name is not None
                assert ref.published_at is not None
                assert ref.crawled_at is not None
                assert ref.excerpt is not None and len(ref.excerpt) <= 240
                all_attributed_urls.add(ref.url)
            assert any(f"[{ref.site_name}]" in article.two_paragraphs for ref in article.source_urls)
            assert any(f"[{ref.site_name}]" in article.two_pages for ref in article.source_urls)

        assert len(all_attributed_urls) == total_seeded_crawls
        top_articles = [a for a in articles if a.is_top_story_of_day]
        assert len(top_articles) == 1
        assert run.details["top_story_article_id"] == top_articles[0].id
    finally:
        await repo.close()
