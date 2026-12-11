"""Strictly offline domain helpers for Research Author (ZERO internet / crawler / Web IQ imports)."""

from __future__ import annotations

from outside_in_agents.helpers.models import CrawlItem, ResearchArticle, SourceRef
from outside_in_agents.helpers.storage import StorageRepository

_GENERIC_TOPICS: frozenset[str] = frozenset({"Insurance Industry"})


def extract_topics(title: str, text: str) -> list[str]:
    """Derive 2-4 concise insurance domain topic tags from offline text."""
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


def build_source_refs(items: list[CrawlItem]) -> list[SourceRef]:
    """Build strictly grounded SourceRef entries from persisted CrawlItems (never LLM-fabricated)."""
    refs: list[SourceRef] = []
    seen_urls: set[str] = set()
    for item in items:
        url = (item.url or "").strip()
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        excerpt_raw = (item.summary or item.full_text or "").strip()
        refs.append(
            SourceRef(
                title=item.title.strip() or item.site_name,
                url=url,
                site_name=item.site_name.strip() or None,
                published_at=(item.published_at or "").strip() or None,
                crawled_at=(item.crawled_at or "").strip() or None,
                excerpt=excerpt_raw[:240] if excerpt_raw else None,
            )
        )
    return refs


def _primary_group_key(item: CrawlItem) -> tuple[str, list[str]]:
    topics = extract_topics(item.title, f"{item.summary}\n{item.full_text}")
    specific = [t for t in topics if t not in _GENERIC_TOPICS]
    if specific:
        return f"topic:{specific[0].lower()}", specific
    return f"site:{item.site_id}", topics


def group_crawl_items_for_articles(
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
            raw_batches.append(
                (batch_items, set().union(*(e[1] for e in entries)), {e[0].site_id for e in entries})
            )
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
                raw_batches.append(
                    (batch_items, set().union(*(e[1] for e in chunk)), {e[0].site_id for e in chunk})
                )

    raw_batches.sort(key=lambda b: (len(b[0]), max(c.crawled_at for c in b[0])), reverse=True)
    if len(raw_batches) <= max_articles:
        return [b[0] for b in raw_batches]

    selected = [list(b[0]) for b in raw_batches[:max_articles]]
    selected_topics = [set(b[1]) for b in raw_batches[:max_articles]]
    selected_sites = [set(b[2]) for b in raw_batches[:max_articles]]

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


async def recompute_daily_top_story_and_highlights(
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
