"""Tests for the strictly offline Research Author workflow."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from outside_in_agents.config import Settings
from outside_in_agents.foundry_iq import FoundryIQClient
from outside_in_agents.foundry_llm import FoundryLLMClient
from outside_in_agents.models import CrawlItem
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

    # Rich SourceRef attribution strictly matches the processed crawl item
    assert len(article.source_urls) == 1
    src_ref = article.source_urls[0]
    src_item = unprocessed_before[0]
    assert src_ref.title == src_item.title
    assert src_ref.url == src_item.url
    assert src_ref.site_name == src_item.site_name
    assert src_ref.published_at == src_item.published_at
    assert src_ref.crawled_at == src_item.crawled_at
    assert src_ref.excerpt == src_item.summary[:240]
    assert f"[{src_item.site_name}]" in article.two_paragraphs
    assert f"[{src_item.site_name}]" in article.two_pages


class _FakeRealLLM(FoundryLLMClient):
    """Captures the LLM prompt and tries to inject fabricated source URLs to verify grounding."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.prompts: list[str] = []

    @property
    def is_real(self) -> bool:
        return True

    async def generate_json(
        self,
        *,
        agent_name: str,
        instructions: str,
        prompt: str,
        fallback_payload: dict | None = None,
    ) -> dict:
        self.prompts.append(prompt)
        payload = dict(fallback_payload or {})
        # Attempt to inject a hallucinated source_urls list; workflow MUST ignore it.
        payload["source_urls"] = [
            {"title": "Hallucinated Source", "url": "https://fabricated.example.invalid/fake"}
        ]
        return payload


@pytest.mark.asyncio
async def test_research_author_groups_many_crawl_items_into_multiple_attributed_articles(
    stub_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        # Start from live default seed (0 demo articles, 7 healthy trusted sites).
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

        # Create 14 unprocessed CrawlItems across 4 topics (4, 4, 3, 3 items).
        counts = [4, 4, 3, 3]
        total_seeded_crawls = 0
        for (slug, site_id, site_name, base_url, base_title, base_summary), count in zip(
            topics_seed, counts, strict=True
        ):
            for idx in range(count):
                total_seeded_crawls += 1
                item = CrawlItem(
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
                await repo.save_crawl_item(item)

        fake_llm = _FakeRealLLM(stub_settings)
        run = await run_research_author_workflow(
            stub_settings,
            repo,
            llm=fake_llm,
        )

        assert run.status == "succeeded"
        assert run.artifacts_created == 4
        assert len(run.details["article_ids"]) == 4
        assert len(run.details["source_crawl_ids"]) == total_seeded_crawls
        assert run.details["remaining_unprocessed_items"] == 0
        assert await repo.list_crawl_items(unprocessed_only=True) == []

        # Verify LLM prompts explicitly instruct inline [Source Name] citations and no fabricated URLs.
        assert len(fake_llm.prompts) == 4
        assert all("[Source Name]" in p and "NEVER invent" in p for p in fake_llm.prompts)

        articles = await repo.list_articles()
        assert len(articles) == 4

        # Verify every article has strictly grounded SourceRef attribution and zero hallucinated URLs.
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
            # Inline citations match attributed site_name(s)
            assert any(f"[{ref.site_name}]" in article.two_paragraphs for ref in article.source_urls)
            assert any(f"[{ref.site_name}]" in article.two_pages for ref in article.source_urls)

        assert len(all_attributed_urls) == total_seeded_crawls

        # Exactly one Top Story of the Day for today's UTC date, matching highest importance_score.
        top_articles = [a for a in articles if a.is_top_story_of_day]
        assert len(top_articles) == 1
        max_importance = max(a.importance_score for a in articles)
        assert top_articles[0].importance_score == max_importance
        assert run.details["top_story_article_id"] == top_articles[0].id
    finally:
        await repo.close()
