"""Tests for the strictly offline Research Author workflow."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from outside_in_agents.config import Settings
from outside_in_agents.foundry_iq import FoundryIQClient
from outside_in_agents.storage import LocalFileStorageRepository
from outside_in_agents.workflows import research_author
from outside_in_agents.workflows.research_author import run_research_author_workflow


class _SpyFoundryIQ(FoundryIQClient):
    """Spy verifying Research Author ONLY calls Foundry IQ (never Web IQ)."""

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


def test_research_author_has_no_internet_imports_or_crawler_parameter() -> None:
    sig = inspect.signature(run_research_author_workflow)
    assert "crawler" not in sig.parameters
    source_code = Path(research_author.__file__).read_text(encoding="utf-8")
    assert "web_crawler" not in source_code
    assert "import httpx" not in source_code
    assert "retrieve_from_web_iq" not in source_code


@pytest.mark.asyncio
async def test_research_author_generates_three_depths_foundry_iq_links_and_top_story(
    stub_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    spy_fiq = _SpyFoundryIQ(stub_settings, seeded_storage)

    unprocessed_before = await seeded_storage.list_crawl_items(unprocessed_only=True)
    assert len(unprocessed_before) >= 1

    run = await run_research_author_workflow(
        stub_settings,
        seeded_storage,
        foundry_iq=spy_fiq,
    )

    assert run.status == "succeeded"
    assert run.artifacts_created == 1
    assert run.details["offline_only"] is True
    assert len(spy_fiq.foundry_iq_calls) == 1
    assert len(spy_fiq.web_iq_calls) == 0

    article_id = run.details["article_id"]
    assert article_id is not None
    article = await seeded_storage.get_article(article_id)
    assert article is not None

    # Validate 2 sentences, 2 paragraphs, 2 pages structure
    assert len(article.two_sentences.split()) >= 15
    paragraphs = [p.strip() for p in article.two_paragraphs.split("\n\n") if p.strip()]
    assert len(paragraphs) == 2
    assert len(article.two_pages.split()) >= 300
    assert "## Connections to Prior Research" in article.two_pages

    # Validate Foundry IQ cross-article connections and scoring
    assert len(article.related_articles) >= 1
    assert 1 <= article.breadth_of_impact_score <= 100
    assert 1 <= article.novelty_score <= 100
    expected_importance = round(0.6 * article.breadth_of_impact_score + 0.4 * article.novelty_score, 1)
    assert article.importance_score == expected_importance
    assert article.is_new_highlight is True
    assert article.evaluation.passed is True

    # Ensure exactly one Top Story of the Day for today's UTC date and highest importance wins
    all_articles = await seeded_storage.list_articles()
    today_prefix = article.published_at[:10]
    today_articles = [a for a in all_articles if a.published_at[:10] == today_prefix]
    top_today = [a for a in today_articles if a.is_top_story_of_day]
    assert len(top_today) == 1
    max_score = max(a.importance_score for a in today_articles)
    assert top_today[0].importance_score == max_score

    # Source crawl item marked processed so next run is idempotent
    unprocessed_after = await seeded_storage.list_crawl_items(unprocessed_only=True)
    assert len(unprocessed_after) == 0
