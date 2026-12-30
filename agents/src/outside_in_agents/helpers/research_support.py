"""Strictly offline domain helpers for Research Author (ZERO internet or online retrieval imports)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from outside_in_agents.helpers.models import (
    CrawlItem,
    Development,
    EvidenceRecord,
    EvidenceSummaryRef,
    ResearchArticle,
    SourceRef,
)
from outside_in_agents.helpers.storage import StorageRepository

_GENERIC_TOPICS: frozenset[str] = frozenset({"Insurance Industry"})


def _parse_utc(value: datetime | str | None) -> datetime | None:
    """Parse an ISO-8601 string or datetime into a timezone-aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _fifo_sort_key(item: CrawlItem) -> tuple[datetime, str]:
    """Strict FIFO oldest-first ordering key: `crawled_at` ascending, then `id` ascending."""
    return (_parse_utc(item.crawled_at) or datetime.min.replace(tzinfo=UTC), item.id)


def is_crawl_item_eligible(item: CrawlItem, *, now: datetime | None = None) -> bool:
    """Return True when an unprocessed item is neither quarantined nor in retry backoff."""
    if item.processed_by_researcher or item.quarantined:
        return False
    current_dt = _parse_utc(now) or datetime.now(UTC)
    retry_at = _parse_utc(item.next_retry_at)
    return retry_at is None or retry_at <= current_dt


def is_development_eligible(development: Development, *, now: datetime | None = None) -> bool:
    """Return True when a development is eligible for offline drafting (FIFO/retry-ready)."""
    if development.status not in {"pending_draft", "failed"}:
        return False
    current_dt = _parse_utc(now) or datetime.now(UTC)
    retry_after = _parse_utc(development.next_retry_after)
    return retry_after is None or retry_after <= current_dt


def select_next_development(
    developments: Sequence[Development],
    *,
    now: datetime | None = None,
) -> Development | None:
    """Select the single oldest eligible development (FIFO by ``first_seen_at``, then ``id``).

    Skips drafted, quarantined, and retry-backoff developments so poison items
    never starve downstream drafting.
    """
    current_dt = _parse_utc(now) or datetime.now(UTC)
    eligible = [dev for dev in developments if is_development_eligible(dev, now=current_dt)]
    if not eligible:
        return None
    eligible.sort(key=lambda d: (_parse_utc(d.first_seen_at) or datetime.min.replace(tzinfo=UTC), d.id))
    return eligible[0]


def compute_development_retry_backoff(
    attempt_count: int,
    *,
    base_minutes: int = 15,
    now: datetime | None = None,
    max_minutes: int | None = None,
) -> datetime:
    """Compute exponential retry backoff timestamp for a failed development draft."""
    current_dt = _parse_utc(now) or datetime.now(UTC)
    attempts = max(1, int(attempt_count))
    minutes = max(0, int(base_minutes)) * (2 ** (attempts - 1))
    if max_minutes is not None:
        minutes = min(minutes, max(0, int(max_minutes)))
    return current_dt + timedelta(minutes=minutes)


def build_evidence_summary_refs(
    evidence_records: Sequence[EvidenceRecord],
) -> list[EvidenceSummaryRef]:
    """Convert persisted EvidenceRecords into compact EvidenceSummaryRef snapshots."""
    refs: list[EvidenceSummaryRef] = []
    seen_ids: set[str] = set()
    for ev in evidence_records:
        if ev.id in seen_ids:
            continue
        seen_ids.add(ev.id)
        refs.append(
            EvidenceSummaryRef(
                id=ev.id,
                claim=ev.claim,
                quote=ev.quote,
                quote_source_label=ev.quote_source_label or "quoted by agent from source",
                url=ev.url,
                title=ev.title,
                domain=ev.domain,
                reported_published_at=ev.reported_published_at or "unknown",
                facet=ev.facet,
            )
        )
    return refs


def build_source_refs_from_evidence(
    evidence_records: Sequence[EvidenceRecord],
) -> list[SourceRef]:
    """Build deduplicated legacy-compatible SourceRef entries from EvidenceRecords."""
    refs: list[SourceRef] = []
    seen_urls: set[str] = set()
    for ev in evidence_records:
        url = (ev.url or "").strip()
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        first_seen_iso = (
            (_parse_utc(ev.first_seen_at) or datetime.now(UTC))
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        pub_at = (
            ev.reported_published_at
            if ev.reported_published_at and ev.reported_published_at.lower() != "unknown"
            else None
        )
        refs.append(
            SourceRef(
                title=ev.title.strip() or ev.domain,
                url=url,
                site_name=ev.domain or None,
                published_at=pub_at,
                crawled_at=first_seen_iso,
                excerpt=(ev.quote or ev.claim)[:240] or None,
            )
        )
    return refs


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


def select_unprocessed_crawl_batches(
    items: list[CrawlItem],
    *,
    max_articles_per_run: int = 1,
    max_items_per_article: int = 1,
    now: datetime | None = None,
) -> list[list[CrawlItem]]:
    """Select eligible unprocessed CrawlItems strictly FIFO oldest-first into bounded article batches.

    Excludes processed items, quarantined items, and items currently in retry backoff
    (`next_retry_at > now`), then orders eligible items by `crawled_at` ascending and `id`
    ascending so older backlog items are never starved under continuous 1-minute inflow.
    """
    current_dt = _parse_utc(now) or datetime.now(UTC)
    eligible = [item for item in items if is_crawl_item_eligible(item, now=current_dt)]
    if not eligible:
        return []

    ordered = sorted(eligible, key=_fifo_sort_key)
    max_articles = max(1, max_articles_per_run)
    max_per_article = max(1, max_items_per_article)

    if max_per_article == 1:
        return [[item] for item in ordered[:max_articles]]

    if len(ordered) == 1:
        return [list(ordered)]

    buckets: dict[str, list[tuple[CrawlItem, set[str]]]] = {}
    for item in ordered:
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
            # Balanced split preserving strict FIFO oldest-first ordering within each topic bucket.
            chunk_count = (len(entries) + max_per_article - 1) // max_per_article
            base_size, remainder = divmod(len(entries), chunk_count)
            offset = 0
            for idx in range(chunk_count):
                size = base_size + (1 if idx < remainder else 0)
                chunk = entries[offset : offset + size]
                offset += size
                batch_items = [e[0] for e in chunk]
                raw_batches.append(
                    (batch_items, set().union(*(e[1] for e in chunk)), {e[0].site_id for e in chunk})
                )

    raw_batches.sort(key=lambda b: min(_fifo_sort_key(c) for c in b[0]))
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
                selected[best_idx].sort(key=_fifo_sort_key)
                selected_topics[best_idx] |= item_topics
                selected_sites[best_idx].add(item.site_id)

    return selected


def group_crawl_items_for_articles(
    items: list[CrawlItem],
    *,
    max_articles_per_run: int = 1,
    max_items_per_article: int = 1,
    now: datetime | None = None,
) -> list[list[CrawlItem]]:
    """Backward-compatible alias for `select_unprocessed_crawl_batches`."""
    return select_unprocessed_crawl_batches(
        items,
        max_articles_per_run=max_articles_per_run,
        max_items_per_article=max_items_per_article,
        now=now,
    )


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


async def recompute_top_story_of_day(
    storage: StorageRepository,
    now: datetime | None = None,
    *,
    new_article_ids: Sequence[str] | None = None,
) -> ResearchArticle | None:
    """Ensure Top Story of the Day is always the highest-ranked development/article of the day."""
    all_articles = await storage.list_articles()
    if not all_articles:
        return None

    new_id_set = set(new_article_ids) if new_article_ids else None
    drafted_devs = await storage.list_developments(status="drafted")
    dev_by_article_id = {d.article_id: d for d in drafted_devs if d.article_id}

    latest_day_overall = max(a.published_at[:10] for a in all_articles)
    if new_id_set:
        newly_authored = [a for a in all_articles if a.id in new_id_set]
        target_day = (
            max(a.published_at[:10] for a in newly_authored) if newly_authored else latest_day_overall
        )
    elif now is not None:
        now_day = (_parse_utc(now) or datetime.now(UTC)).strftime("%Y-%m-%d")
        target_day = (
            now_day if any(a.published_at[:10] == now_day for a in all_articles) else latest_day_overall
        )
    else:
        target_day = latest_day_overall

    same_day = [a for a in all_articles if a.published_at[:10] == target_day]
    if not same_day:
        return None

    def _rank_key(article: ResearchArticle) -> tuple[float, float, float, str, str]:
        dev = dev_by_article_id.get(article.id)
        importance = (
            float(dev.importance_score)
            if dev is not None and dev.importance_score > 0
            else float(article.importance_score)
        )
        breadth = (
            float(dev.breadth_score)
            if dev is not None and dev.breadth_score > 0
            else float(article.breadth_of_impact_score)
        )
        novelty = (
            float(dev.novelty_score)
            if dev is not None and dev.novelty_score > 0
            else float(article.novelty_score)
        )
        return (importance, breadth, novelty, article.published_at, article.id)

    top_article = max(same_day, key=_rank_key)
    final_top = top_article
    for article in all_articles:
        desired_highlight = article.id in new_id_set if new_id_set is not None else article.is_new_highlight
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
