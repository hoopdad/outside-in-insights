"""Systems Dynamics Stock & Flow manager for the Weekly Podcast Top-Story Stock.

Pattern:
- **Inflow (`record_top_story_inflow`):** Called automatically whenever Research Author
  promotes a daily Top Story. Appends a lightweight `TopStoryRef` to the durable
  `inflow_queue`, increments `inflow_total`, and updates `entries` (bounded at
  `max_size = 7` most recent distinct stories, deduplicated by `article_id`).
- **Backfill (`ensure_stock_populated_from_articles`):** If the stock is empty when
  Podcast Producer starts before 7 separate daily runs have accumulated, flows up to
  7 existing `ResearchArticle`s into the stock (prioritizing `is_top_story_of_day`,
  then highest `importance_score`, then `published_at` descending; ordered FIFO
  oldest-to-newest so the weekly broadcast builds narrative momentum).
- **Outflow (`drain_next_top_story`):** Drains ONE `TopStoryRef` at a time (FIFO)
  and immediately persists the updated stock to durable disk/Blob storage after each
  story's audio segment is produced so production is durable and resumable.
"""

from __future__ import annotations

from outside_in_agents.helpers.models import (
    ResearchArticle,
    TopStoryRef,
    TopStoryStock,
    utc_now_iso,
)
from outside_in_agents.helpers.storage import StorageRepository

DEFAULT_MAX_STOCK_SIZE = 7
MAX_INFLOW_QUEUE_HISTORY = 50


def top_story_ref_from_article(
    article: ResearchArticle,
    *,
    recorded_at: str | None = None,
) -> TopStoryRef:
    """Create a lightweight TopStoryRef from a persisted ResearchArticle."""
    return TopStoryRef(
        article_id=article.id,
        title=article.title,
        published_at=article.published_at,
        recorded_at=recorded_at or utc_now_iso(),
        topics=list(article.topics),
        importance_score=float(article.importance_score),
    )


async def record_top_story_inflow(
    storage: StorageRepository,
    article_or_ref: ResearchArticle | TopStoryRef,
    *,
    max_size: int = DEFAULT_MAX_STOCK_SIZE,
) -> TopStoryStock:
    """Record a daily Top Story inflow into the durable bounded Top-Story Stock."""
    ref = (
        top_story_ref_from_article(article_or_ref)
        if isinstance(article_or_ref, ResearchArticle)
        else article_or_ref
    )
    cap = max(1, int(max_size))
    stock = await storage.get_top_story_stock()

    # Append to historical inflow queue (bounded to last 50 records for tidy storage).
    updated_queue = [*stock.inflow_queue, ref][-MAX_INFLOW_QUEUE_HISTORY:]

    # Deduplicate by article_id, keeping the newest occurrence and capping Stock at `cap`.
    deduped_entries = [entry for entry in stock.entries if entry.article_id != ref.article_id]
    deduped_entries.append(ref)
    if len(deduped_entries) > cap:
        deduped_entries = deduped_entries[-cap:]

    updated = TopStoryStock(
        max_size=cap,
        entries=deduped_entries,
        inflow_queue=updated_queue,
        inflow_total=stock.inflow_total + 1,
        drained_total=stock.drained_total,
        updated_at=utc_now_iso(),
    )
    return await storage.save_top_story_stock(updated)


async def ensure_stock_populated_from_articles(
    storage: StorageRepository,
    *,
    max_size: int = DEFAULT_MAX_STOCK_SIZE,
) -> TopStoryStock:
    """Populate an empty Top-Story Stock from existing stored ResearchArticles.

    Does nothing when the stock already holds one or more entries. When empty,
    selects up to `max_size` (default 7) distinct articles prioritizing
    `is_top_story_of_day`, then highest `importance_score`, then `published_at`
    descending, and flows them into the stock oldest-to-newest so FIFO drain
    builds narrative momentum toward the newest Top Story.
    """
    stock = await storage.get_top_story_stock()
    if stock.entries:
        return stock

    articles = await storage.list_articles()
    if not articles:
        return stock

    cap = max(1, int(max_size))
    prioritized = sorted(
        articles,
        key=lambda a: (
            1 if a.is_top_story_of_day else 0,
            float(a.importance_score),
            a.published_at,
            a.id,
        ),
        reverse=True,
    )[:cap]

    # Order oldest-to-newest so FIFO outflow narrates the week building up to the latest story.
    chronological = sorted(prioritized, key=lambda a: (a.published_at, a.id))
    current = stock
    for article in chronological:
        current = await record_top_story_inflow(storage, article, max_size=cap)
    return current


async def drain_next_top_story(
    storage: StorageRepository,
    *,
    expected_article_id: str | None = None,
) -> tuple[TopStoryRef | None, TopStoryStock]:
    """Drain ONE TopStoryRef from the Stock (FIFO) and persist immediately.

    If `expected_article_id` is supplied and present in the Stock, drains that
    specific entry; otherwise pops index 0 (oldest story in the weekly window).
    """
    stock = await storage.get_top_story_stock()
    if not stock.entries:
        return None, stock

    remaining = list(stock.entries)
    drain_index = 0
    if expected_article_id:
        for idx, entry in enumerate(remaining):
            if entry.article_id == expected_article_id:
                drain_index = idx
                break

    drained = remaining.pop(drain_index)
    updated = TopStoryStock(
        max_size=stock.max_size,
        entries=remaining,
        inflow_queue=list(stock.inflow_queue),
        inflow_total=stock.inflow_total,
        drained_total=stock.drained_total + 1,
        updated_at=utc_now_iso(),
    )
    saved = await storage.save_top_story_stock(updated)
    return drained, saved
