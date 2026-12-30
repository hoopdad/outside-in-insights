"""Systems Dynamics Stock & Flow manager for the Weekly Podcast Top-Story Stock.

Pattern:
- **Inflow (`record_top_story_inflow` / `enqueue_top_story`):** Called automatically
  whenever Research Author promotes a daily Top Story. Atomically appends a
  lightweight `TopStoryRef` to the durable `inflow_queue`, increments `inflow_total`,
  and updates `entries` (bounded at `max_size = 7` most recent distinct stories,
  deduplicated by `article_id`) via `storage.update_top_story_stock`.
- **Backfill (`ensure_stock_populated_from_articles`):** If the stock is empty when
  Podcast Producer starts before 7 separate daily runs have accumulated, atomically
  flows up to 7 existing `ResearchArticle`s into the stock (prioritizing
  `is_top_story_of_day`, then highest `importance_score`, then `published_at`
  descending; ordered FIFO oldest-to-newest so the weekly broadcast builds narrative
  momentum).
- **Outflow (`drain_next_top_story`):** Atomically drains ONE `TopStoryRef` at a time
  (FIFO) via `storage.update_top_story_stock` and persists immediately so concurrent
  enqueue/drain cannot lose stories or double-drain.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from outside_in_agents.helpers.models import (
    Development,
    ResearchArticle,
    TopStoryRef,
    TopStoryStock,
    utc_now_iso,
)
from outside_in_agents.helpers.storage import StorageRepository

DEFAULT_MAX_STOCK_SIZE = 7
MAX_INFLOW_QUEUE_HISTORY = 50


def _as_utc(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)
    text = value.strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def top_story_ref_from_article(
    article: ResearchArticle,
    *,
    recorded_at: str | None = None,
    development_id: str | None = None,
) -> TopStoryRef:
    """Create a lightweight TopStoryRef from a persisted ResearchArticle."""
    return TopStoryRef(
        article_id=article.id,
        title=article.title,
        published_at=article.published_at,
        recorded_at=recorded_at or utc_now_iso(),
        topics=list(article.topics),
        importance_score=float(article.importance_score),
        development_id=development_id if development_id is not None else article.development_id,
    )


def select_weekly_top_developments(
    developments: Sequence[Development],
    articles: Sequence[ResearchArticle],
    *,
    now: datetime | None = None,
    window_days: int = 7,
    limit: int = DEFAULT_MAX_STOCK_SIZE,
) -> list[TopStoryRef]:
    """Re-rank the past week's drafted developments (or legacy articles) and cap at ``limit`` (7).

    Ranking key (descending):
    ``(importance_score, round(novelty_score * breadth_score, 6), published_at, article_id)``.
    """
    now_utc = _as_utc(now) or datetime.now(UTC)
    now_iso = now_utc.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    cutoff = now_utc - timedelta(days=max(1, int(window_days)))
    cap = max(1, int(limit))

    articles_by_id = {article.id: article for article in articles}
    ranked_candidates: list[tuple[tuple[float, float, str, str], TopStoryRef]] = []

    for dev in developments:
        if dev.status != "drafted" or not dev.article_id:
            continue
        article = articles_by_id.get(dev.article_id)
        if article is None:
            continue
        dev_dt = _as_utc(dev.last_updated_at) or _as_utc(article.published_at)
        art_dt = _as_utc(article.published_at)
        effective_dt = max(dt for dt in (dev_dt, art_dt) if dt is not None) if (dev_dt or art_dt) else None
        if effective_dt is None or effective_dt < cutoff:
            continue

        importance = (
            float(dev.importance_score) if dev.importance_score > 0 else float(article.importance_score)
        )
        novelty = float(dev.novelty_score) if dev.novelty_score > 0 else float(article.novelty_score)
        breadth = (
            float(dev.breadth_score) if dev.breadth_score > 0 else float(article.breadth_of_impact_score)
        )
        ref = top_story_ref_from_article(
            article,
            recorded_at=now_iso,
            development_id=dev.id,
        ).model_copy(update={"importance_score": importance})
        sort_key = (importance, round(novelty * breadth, 6), article.published_at, article.id)
        ranked_candidates.append((sort_key, ref))

    if not ranked_candidates:
        # Legacy fallback for CrawlItem-based articles without Development records.
        for article in articles:
            art_dt = _as_utc(article.published_at)
            if art_dt is None or art_dt < cutoff:
                continue
            importance = float(article.importance_score)
            novelty = float(article.novelty_score)
            breadth = float(article.breadth_of_impact_score)
            ref = top_story_ref_from_article(article, recorded_at=now_iso)
            sort_key = (importance, round(novelty * breadth, 6), article.published_at, article.id)
            ranked_candidates.append((sort_key, ref))

    ranked_candidates.sort(key=lambda pair: pair[0], reverse=True)

    selected: list[TopStoryRef] = []
    seen_article_ids: set[str] = set()
    for _key, ref in ranked_candidates:
        if ref.article_id in seen_article_ids:
            continue
        seen_article_ids.add(ref.article_id)
        selected.append(ref)
        if len(selected) >= cap:
            break
    return selected


async def sync_weekly_top_story_stock(
    storage: StorageRepository,
    *,
    now: datetime | None = None,
    window_days: int = 7,
    limit: int = DEFAULT_MAX_STOCK_SIZE,
) -> TopStoryStock:
    """Re-rank the week's drafted developments and atomically sync ``podcast/top_story_stock.json``."""
    cap = max(1, int(limit))
    developments = await storage.list_developments(status="drafted")
    articles = await storage.list_articles()
    selected = select_weekly_top_developments(
        developments,
        articles,
        now=now,
        window_days=window_days,
        limit=cap,
    )

    def _mutate(current: TopStoryStock) -> TopStoryStock:
        existing_ids = {entry.article_id for entry in current.entries}
        newly_added = [ref for ref in selected if ref.article_id not in existing_ids]
        updated_queue = [*current.inflow_queue, *newly_added][-MAX_INFLOW_QUEUE_HISTORY:]
        return TopStoryStock(
            max_size=cap,
            entries=list(selected),
            inflow_queue=updated_queue,
            inflow_total=current.inflow_total + len(newly_added),
            drained_total=current.drained_total,
            updated_at=utc_now_iso(),
        )

    return await storage.update_top_story_stock(_mutate)


async def record_top_story_inflow(
    storage: StorageRepository,
    article_or_ref: ResearchArticle | TopStoryRef,
    *,
    max_size: int = DEFAULT_MAX_STOCK_SIZE,
) -> TopStoryStock:
    """Atomically record a daily Top Story inflow into the durable bounded Top-Story Stock."""
    ref = (
        top_story_ref_from_article(article_or_ref)
        if isinstance(article_or_ref, ResearchArticle)
        else article_or_ref
    )
    cap = max(1, int(max_size))

    def _mutate(stock: TopStoryStock) -> TopStoryStock:
        # Append to historical inflow queue (bounded to last 50 records for tidy storage).
        updated_queue = [*stock.inflow_queue, ref][-MAX_INFLOW_QUEUE_HISTORY:]

        # Deduplicate by article_id, keeping the newest occurrence and capping Stock at `cap`.
        deduped_entries = [entry for entry in stock.entries if entry.article_id != ref.article_id]
        deduped_entries.append(ref)
        if len(deduped_entries) > cap:
            deduped_entries = deduped_entries[-cap:]

        return TopStoryStock(
            max_size=cap,
            entries=deduped_entries,
            inflow_queue=updated_queue,
            inflow_total=stock.inflow_total + 1,
            drained_total=stock.drained_total,
            updated_at=utc_now_iso(),
        )

    return await storage.update_top_story_stock(_mutate)


# Public alias matching queue terminology.
enqueue_top_story = record_top_story_inflow


async def ensure_stock_populated_from_articles(
    storage: StorageRepository,
    *,
    max_size: int = DEFAULT_MAX_STOCK_SIZE,
) -> TopStoryStock:
    """Populate an empty Top-Story Stock atomically from existing stored ResearchArticles.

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
    refs = [top_story_ref_from_article(article) for article in chronological]

    def _populate_if_empty(current: TopStoryStock) -> TopStoryStock:
        if current.entries:
            return current
        updated_queue = [*current.inflow_queue, *refs][-MAX_INFLOW_QUEUE_HISTORY:]
        return TopStoryStock(
            max_size=cap,
            entries=list(refs),
            inflow_queue=updated_queue,
            inflow_total=current.inflow_total + len(refs),
            drained_total=current.drained_total,
            updated_at=utc_now_iso(),
        )

    return await storage.update_top_story_stock(_populate_if_empty)


async def drain_next_top_story(
    storage: StorageRepository,
    *,
    expected_article_id: str | None = None,
) -> tuple[TopStoryRef | None, TopStoryStock]:
    """Atomically drain ONE TopStoryRef from the Stock (FIFO) and persist immediately.

    If `expected_article_id` is supplied and present in the Stock, drains that
    specific entry; otherwise pops index 0 (oldest story in the weekly window).
    """
    drained_box: list[TopStoryRef | None] = [None]

    def _mutate(stock: TopStoryStock) -> TopStoryStock:
        drained_box[0] = None
        if not stock.entries:
            return stock

        remaining = list(stock.entries)
        drain_index = 0
        if expected_article_id:
            for idx, entry in enumerate(remaining):
                if entry.article_id == expected_article_id:
                    drain_index = idx
                    break

        drained_box[0] = remaining.pop(drain_index)
        return TopStoryStock(
            max_size=stock.max_size,
            entries=remaining,
            inflow_queue=list(stock.inflow_queue),
            inflow_total=stock.inflow_total,
            drained_total=stock.drained_total + 1,
            updated_at=utc_now_iso(),
        )

    saved = await storage.update_top_story_stock(_mutate)
    return drained_box[0], saved


# Public alias matching short drain terminology.
drain_next_story = drain_next_top_story
