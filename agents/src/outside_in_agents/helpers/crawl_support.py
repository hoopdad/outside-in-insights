"""Shared crawling, metadata cleaning, 3-day error-pause, and candidate vetting helpers.

Used exclusively by `news_scout_workflow.py` and `trusted_site_scout_workflow.py`.
Never imported by `research_author.py`.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple
from urllib.parse import urlparse

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.models import (
    CandidateInspectionRecord,
    CrawlItem,
    FacetCooldownRecord,
    GoalConfig,
    SiteRecord,
)
from outside_in_agents.helpers.site_trust import TLSCertificateInfo, evaluate_site_auto_approval
from outside_in_agents.helpers.storage import StorageRepository, facet_key_for
from outside_in_agents.helpers.web_crawler import UnsafeUrlError, WebCrawler, validate_public_url
from outside_in_agents.helpers.web_iq_tools import WebIQToolSet

_INLINE_URL_RE = re.compile(r"https?://[^\s<>\"'\]\)]+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_OPAQUE_TITLE_RE = re.compile(r"^(?:ref-\d+|[0-9a-f]{12,})$", re.IGNORECASE)


def normalize_domain(value: str) -> str:
    raw = (value or "").strip().lower()
    if "://" in raw:
        raw = urlparse(raw).hostname or raw
    return raw.split("/")[0].split(":")[0].strip(".")


def clean_whitespace(text: str) -> str:
    stripped = _HTML_TAG_RE.sub(" ", html.unescape(text or ""))
    return re.sub(r"\s+", " ", stripped).strip()


def clean_title(raw_title: Any, *, url: str, fallback_site_name: str) -> str:
    cleaned = clean_whitespace(str(raw_title or ""))
    if not cleaned or _OPAQUE_TITLE_RE.match(cleaned) or cleaned.startswith(("http://", "https://")):
        parsed = urlparse(url)
        segments = [seg for seg in parsed.path.split("/") if seg]
        if segments:
            slug = re.sub(r"\.(html?|php|aspx?)$", "", segments[-1], flags=re.IGNORECASE)
            slug = re.sub(r"[-_]+", " ", slug).strip()
            if len(slug) >= 4 and not slug.isdigit():
                return slug.title()[:220]
        return f"Update from {fallback_site_name}"[:220]
    return cleaned[:220]


def clean_summary(raw_text: Any, *, fallback: str, max_len: int = 500) -> str:
    cleaned = clean_whitespace(str(raw_text or ""))
    if not cleaned:
        return fallback
    if len(cleaned) <= max_len:
        return cleaned
    trimmed = cleaned[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{trimmed}..." if trimmed else cleaned[:max_len]


def normalize_published_at(raw_ts: Any, *, fallback: str) -> str:
    text = str(raw_ts or "").strip()
    if not text:
        return fallback
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except ValueError:
        return fallback


def extract_outbound_links(
    text: str,
    *,
    source_domain: str,
    extra_links: list[str] | None = None,
) -> list[str]:
    source_bare = normalize_domain(source_domain).removeprefix("www.")
    raw_candidates = [*(extra_links or []), *_INLINE_URL_RE.findall(text or "")]
    outbound: list[str] = []
    seen: set[str] = set()
    for raw in raw_candidates:
        cleaned = raw.rstrip(".,;:!?)")
        try:
            safe_url = validate_public_url(cleaned, resolve_dns=False)
        except UnsafeUrlError:
            continue
        link_bare = normalize_domain(safe_url).removeprefix("www.")
        if not link_bare or link_bare == source_bare or safe_url in seen:
            continue
        seen.add(safe_url)
        outbound.append(safe_url)
        if len(outbound) >= 15:
            break
    return outbound


def _clean_external_site_name(raw_name: Any, *, domain: str, fallback: str) -> str:
    cleaned = clean_whitespace(str(raw_name or ""))
    if cleaned and not cleaned.startswith(("http://", "https://")):
        return cleaned[:140]
    return normalize_domain(domain).removeprefix("www.") or fallback


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _as_utc(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        parsed = _parse_iso(value.strip())
        if parsed is None:
            return None
        dt = parsed
    else:
        dt = value
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def item_id_for(site_id: str, url: str) -> str:
    digest = hashlib.sha256(f"{site_id}:{url}".encode()).hexdigest()[:12]
    return f"crawl-{site_id}-{digest}"


def site_id_for_domain(domain: str) -> str:
    slug = "".join(ch if ch.isalnum() else "-" for ch in domain.replace("www.", ""))
    slug = "-".join(part for part in slug.split("-") if part)[:24]
    digest = hashlib.sha256(domain.encode()).hexdigest()[:6]
    return f"site-{slug}-{digest}"


class DueFacet(NamedTuple):
    """One owner goal facet eligible for a News Scout daily sweep."""

    facet: str
    facet_key: str
    cooldown: FacetCooldownRecord | None


def select_due_facets(
    goals: GoalConfig | Sequence[str],
    cooldowns: dict[str, FacetCooldownRecord],
    *,
    cooldown_hours: int = 24,
    now: datetime | None = None,
    force: bool = False,
    target_facets: Sequence[str] | None = None,
) -> list[DueFacet]:
    """Select due owner goal facets in fair oldest-swept-first round-robin order.

    Never-swept facets are prioritized first (preserving ``goals[]`` order),
    followed by facets whose ``last_swept_at`` is older than ``cooldown_hours``
    (oldest first). When ``force=True``, cooldown filtering is bypassed while
    retaining oldest-swept-first ordering.
    """
    current_dt = _as_utc(now) or datetime.now(UTC)
    cooldown_delta = timedelta(hours=max(0, int(cooldown_hours)))

    raw_facets = goals.goals if isinstance(goals, GoalConfig) else goals
    ordered: list[tuple[int, str, str]] = []
    seen_keys: set[str] = set()
    for idx, raw_facet in enumerate(raw_facets):
        cleaned = str(raw_facet or "").strip()
        if not cleaned:
            continue
        fk = facet_key_for(cleaned)
        if fk in seen_keys:
            continue
        seen_keys.add(fk)
        ordered.append((idx, cleaned, fk))

    if target_facets:
        requested_keys = {facet_key_for(t) for t in target_facets if str(t or "").strip()}
        requested_raw = {str(t).strip() for t in target_facets if str(t or "").strip()}
        ordered = [
            item
            for item in ordered
            if item[2] in requested_keys or item[2] in requested_raw or item[1] in requested_raw
        ]

    due: list[tuple[int, datetime, int, DueFacet]] = []
    for idx, facet_text, fk in ordered:
        prior = cooldowns.get(fk)
        last_swept = _as_utc(prior.last_swept_at) if prior is not None else None
        if not force and last_swept is not None and (current_dt - last_swept) < cooldown_delta:
            continue
        due.append(
            (
                0 if last_swept is None else 1,
                last_swept or datetime.min.replace(tzinfo=UTC),
                idx,
                DueFacet(facet=facet_text, facet_key=fk, cooldown=prior),
            )
        )

    due.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
    return [entry[3] for entry in due]


def record_site_failure(
    site: SiteRecord,
    *,
    error_message: str,
    now: datetime,
    pause_threshold_days: int,
) -> SiteRecord:
    """Increment consecutive error days and auto-pause at >= threshold days."""
    now_utc = _as_utc(now) or datetime.now(UTC)
    now_iso = now_utc.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    first_dt = _parse_iso(site.first_failed_at)
    last_attempt_dt = _parse_iso(site.last_attempted_at)

    if first_dt is None:
        first_failed_at = now_iso
        consecutive_days = 1
    else:
        first_failed_at = site.first_failed_at or now_iso
        elapsed_calendar_days = max(1, (now_utc.date() - first_dt.date()).days + 1)
        if last_attempt_dt is not None and now_utc.date() > last_attempt_dt.date():
            consecutive_days = max(site.consecutive_error_days + 1, elapsed_calendar_days)
        else:
            consecutive_days = max(site.consecutive_error_days, elapsed_calendar_days, 1)

    should_pause = consecutive_days >= pause_threshold_days
    notes = site.notes
    if should_pause:
        notes = (
            f"Automatically paused after {consecutive_days} consecutive days of connectivity errors; "
            "owner action required on the Outside-in Insights page."
        )

    return site.model_copy(
        update={
            "consecutive_error_days": consecutive_days,
            "first_failed_at": first_failed_at,
            "last_attempted_at": now_iso,
            "last_polled_at": now_utc,
            "last_error": error_message[:500],
            "paused": should_pause,
            "health_status": "paused" if should_pause else "degraded",
            "notes": notes,
        }
    )


def record_site_success(
    site: SiteRecord,
    *,
    new_urls: list[str],
    now_iso: str,
    now: datetime | None = None,
) -> SiteRecord:
    now_utc = _as_utc(now) or _as_utc(now_iso) or datetime.now(UTC)
    visited = list(dict.fromkeys([*site.visited_urls, *new_urls]))
    return site.model_copy(
        update={
            "last_visited_at": now_iso,
            "last_attempted_at": now_iso,
            "last_polled_at": now_utc,
            "visited_urls": visited[-200:],
            "pages_visited_count": site.pages_visited_count + max(len(new_urls), 1),
            "consecutive_error_days": 0,
            "first_failed_at": None,
            "last_error": None,
            "paused": False,
            "alert_acknowledged": False,
            "alert_acknowledged_at": None,
            "health_status": "healthy",
        }
    )


@dataclass(slots=True)
class PollBatchResult:
    """Result of polling trusted sites via Web IQ and/or safe crawler."""

    target_site_count: int
    skipped_paused: list[str] = field(default_factory=list)
    skipped_cooldown: list[str] = field(default_factory=list)
    polled_site_ids: list[str] = field(default_factory=list)
    captured_items: list[CrawlItem] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    newly_paused: list[str] = field(default_factory=list)


async def poll_trusted_sites(
    *,
    settings: Settings,
    storage: StorageRepository,
    goals: GoalConfig,
    web_tools: WebIQToolSet,
    foundry_iq: FoundryIQClient,
    crawler: WebCrawler | None,
    site_ids: list[str] | None,
    now: datetime,
    max_items: int = 1,
    force: bool = False,
) -> PollBatchResult:
    """Poll eligible trusted sites fairly (round-robin + cooldown, bounded by `max_items`)."""
    now_utc = _as_utc(now) or datetime.now(UTC)
    now_iso = now_utc.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    effective_max_items = max(1, int(max_items))
    cooldown_delta = timedelta(minutes=max(0, int(settings.news_scout_site_cooldown_minutes)))

    all_trusted = await storage.list_sites(status="trusted")
    explicit_targets = list(dict.fromkeys(site_ids)) if site_ids else None

    eligible_sites: list[SiteRecord] = []
    skipped_paused: list[str] = []
    skipped_cooldown: list[str] = []
    if explicit_targets is not None:
        by_id = {site.id: site for site in all_trusted}
        for requested_id in explicit_targets:
            matched = by_id.get(requested_id)
            if matched is not None:
                eligible_sites.append(matched)
    else:
        for site in all_trusted:
            if site.paused:
                skipped_paused.append(site.id)
                continue
            if not force:
                last_polled = _as_utc(site.last_polled_at)
                if last_polled is not None and (now_utc - last_polled) < cooldown_delta:
                    skipped_cooldown.append(site.id)
                    continue
            eligible_sites.append(site)

        eligible_sites.sort(
            key=lambda s: (
                0 if s.last_polled_at is None else 1,
                _as_utc(s.last_polled_at) or datetime.min.replace(tzinfo=UTC),
                s.id,
            )
        )

    target_sites = eligible_sites[:effective_max_items]
    if not target_sites:
        return PollBatchResult(
            target_site_count=0,
            skipped_paused=skipped_paused,
            skipped_cooldown=skipped_cooldown,
            polled_site_ids=[],
            captured_items=[],
            errors=[],
            newly_paused=[],
        )

    trusted_by_domain: dict[str, SiteRecord] = {}
    for trusted_site in all_trusted:
        norm_dom = normalize_domain(trusted_site.domain)
        if norm_dom:
            trusted_by_domain[norm_dom] = trusted_site
            trusted_by_domain[norm_dom.removeprefix("www.")] = trusted_site

    captured_items: list[CrawlItem] = []
    updated_sites: list[SiteRecord] = []
    polled_site_ids: list[str] = []
    errors: list[dict[str, Any]] = []
    newly_paused: list[str] = []
    seen_run_urls: set[str] = set()
    extra_visited_by_site_id: dict[str, list[str]] = {}

    for site in target_sites:
        remaining_budget = effective_max_items - len(captured_items)
        if remaining_budget <= 0:
            break

        polled_site_ids.append(site.id)
        site_new_items: list[CrawlItem] = []
        visited_set = set(site.visited_urls)

        # 1. Query Microsoft Web IQ through the bound MAF tool when Azure AI Search is configured.
        if foundry_iq.is_live_azure and len(site_new_items) < remaining_budget:
            raw_hits = await web_tools.search_web_iq(
                query=f"latest {goals.industry_focus} news and research from {site.name}",
                domain=site.domain,
                top=max(3, remaining_budget),
            )
            web_hits = json.loads(raw_hits) if isinstance(raw_hits, str) else raw_hits
            for hit in web_hits:
                if len(site_new_items) >= remaining_budget:
                    break
                raw_url = str(hit.get("url") or "").strip().split("#", 1)[0]
                if not raw_url:
                    continue
                try:
                    hit_url = validate_public_url(raw_url, resolve_dns=False)
                except UnsafeUrlError:
                    continue
                if hit_url in visited_set or hit_url in seen_run_urls:
                    continue

                hit_domain = normalize_domain(hit_url)
                matched_site = trusted_by_domain.get(hit_domain) or trusted_by_domain.get(
                    hit_domain.removeprefix("www.")
                )
                if matched_site is not None:
                    if hit_url in set(matched_site.visited_urls):
                        continue
                    item_site_id = matched_site.id
                    item_site_name = matched_site.name
                    source_domain = matched_site.domain
                else:
                    item_site_id = site.id
                    item_site_name = _clean_external_site_name(
                        hit.get("site_name"), domain=hit_domain, fallback=site.name
                    )
                    source_domain = hit_domain or site.domain

                title = clean_title(hit.get("title"), url=hit_url, fallback_site_name=item_site_name)
                raw_body = hit.get("content") or hit.get("snippet") or ""
                full_text = (
                    clean_whitespace(str(raw_body))[:4000] or f"Update captured from {item_site_name}."
                )
                summary = clean_summary(
                    hit.get("snippet") or full_text,
                    fallback=f"Update captured from {item_site_name}.",
                    max_len=500,
                )
                raw_extra = hit.get("outbound_links")
                extra_links = (
                    [str(link) for link in raw_extra if isinstance(link, str)]
                    if isinstance(raw_extra, list)
                    else []
                )
                if matched_site is None and hit_domain and hit_domain != normalize_domain(site.domain):
                    extra_links.append(hit_url)
                outbound_links = extract_outbound_links(
                    full_text, source_domain=source_domain, extra_links=extra_links
                )
                item = CrawlItem(
                    id=item_id_for(item_site_id, hit_url),
                    site_id=item_site_id,
                    site_name=item_site_name,
                    url=hit_url,
                    title=title,
                    published_at=normalize_published_at(hit.get("published_at"), fallback=now_iso),
                    crawled_at=now_iso,
                    summary=summary,
                    full_text=full_text,
                    outbound_links=outbound_links,
                    processed_by_researcher=False,
                )
                site_new_items.append(item)
                visited_set.add(hit_url)
                seen_run_urls.add(hit_url)
                if matched_site is not None and matched_site.id != site.id:
                    extra_visited_by_site_id.setdefault(matched_site.id, []).append(hit_url)

        # 2. Try direct SSRF-guarded HTTP crawl when allow_direct_internet is enabled.
        crawl_failed_exc: Exception | None = None
        if settings.allow_direct_internet and crawler is not None and len(site_new_items) < remaining_budget:
            try:
                page = await crawler.fetch_page(site.url)
                candidate_url = page.final_url or site.url
                item_id = item_id_for(site.id, f"{candidate_url}#{page.title}")
                existing_item = await storage.get_crawl_item(site.id, item_id)
                if existing_item is None and (page.title or page.text):
                    item = CrawlItem(
                        id=item_id,
                        site_id=site.id,
                        site_name=site.name,
                        url=candidate_url,
                        title=clean_title(page.title, url=candidate_url, fallback_site_name=site.name),
                        published_at=normalize_published_at(page.published_at, fallback=now_iso),
                        crawled_at=now_iso,
                        summary=clean_summary(
                            page.summary or page.text[:400],
                            fallback=f"Update captured from {site.name}.",
                            max_len=500,
                        ),
                        full_text=page.text or page.summary,
                        outbound_links=page.outbound_links,
                        processed_by_researcher=False,
                    )
                    site_new_items.append(item)
                    visited_set.add(candidate_url)
                    seen_run_urls.add(candidate_url)
            except Exception as exc:
                crawl_failed_exc = exc

        if crawl_failed_exc is not None and not site_new_items:
            failed_site = record_site_failure(
                site,
                error_message=str(crawl_failed_exc),
                now=now_utc,
                pause_threshold_days=settings.unreachable_pause_days,
            )
            updated_sites.append(failed_site)
            errors.append(
                {
                    "site_id": site.id,
                    "site_name": site.name,
                    "error": str(crawl_failed_exc),
                    "consecutive_error_days": failed_site.consecutive_error_days,
                    "paused": failed_site.paused,
                }
            )
            if failed_site.paused:
                newly_paused.append(site.id)
        else:
            new_urls = [item.url for item in site_new_items if item.site_id == site.id] or [site.url]
            updated_sites.append(record_site_success(site, new_urls=new_urls, now_iso=now_iso, now=now_utc))
            captured_items.extend(site_new_items)

    # Persist updated site visit/error/cooldown state immediately so tracking is durable even on idle runs.
    updated_by_id = {s.id: s for s in updated_sites}
    for site_id_key, extra_urls in extra_visited_by_site_id.items():
        base_site = updated_by_id.get(site_id_key) or next(
            (s for s in all_trusted if s.id == site_id_key), None
        )
        if base_site is not None:
            merged_urls = list(dict.fromkeys([*base_site.visited_urls, *extra_urls]))[-200:]
            updated_by_id[site_id_key] = base_site.model_copy(update={"visited_urls": merged_urls})

    for updated_site in updated_by_id.values():
        await storage.save_site(updated_site)

    return PollBatchResult(
        target_site_count=len(polled_site_ids),
        skipped_paused=skipped_paused,
        skipped_cooldown=skipped_cooldown,
        polled_site_ids=polled_site_ids,
        captured_items=captured_items,
        errors=errors,
        newly_paused=newly_paused,
    )


async def collect_and_inspect_candidates(
    *,
    storage: StorageRepository,
    web_tools: WebIQToolSet,
    settings: Settings | None = None,
    cert_overrides: dict[str, TLSCertificateInfo] | None = None,
    filing_evidence_overrides: dict[str, list[dict[str, Any]]] | None = None,
    max_candidates: int = 1,
    force: bool = False,
    now: datetime | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Collect unknown outbound public domains respecting cooldown, vet up to `max_candidates`, and check auto-approval."""
    current_dt = _as_utc(now) or datetime.now(UTC)
    effective_max = max(1, int(max_candidates))
    cooldown_hours = settings.site_scout_candidate_cooldown_hours if settings is not None else 24
    cooldown_delta = timedelta(hours=max(0, int(cooldown_hours)))

    existing_sites = await storage.list_sites()
    effective_existing_sites = list(existing_sites)
    sites_by_id = {s.id: s for s in existing_sites}
    known_domains = {normalize_domain(s.domain) for s in existing_sites}
    known_domains |= {normalize_domain(s.domain).removeprefix("www.") for s in existing_sites}

    inspections = await storage.get_candidate_inspections()
    crawl_items = await storage.list_crawl_items()
    oldest_first_crawls = sorted(
        crawl_items,
        key=lambda item: (
            _as_utc(item.crawled_at) or datetime.min.replace(tzinfo=UTC),
            item.id,
        ),
    )

    candidates_by_domain: dict[
        str, tuple[str, str, str, datetime, int, CandidateInspectionRecord | None]
    ] = {}
    for item in oldest_first_crawls:
        crawl_ts = _as_utc(item.crawled_at) or datetime.min.replace(tzinfo=UTC)
        for link_idx, link in enumerate(item.outbound_links):
            try:
                safe_url = validate_public_url(link, resolve_dns=False)
            except UnsafeUrlError:
                continue
            domain = normalize_domain(safe_url)
            bare = domain.removeprefix("www.")
            if not domain or domain in known_domains or bare in known_domains:
                continue
            prev_inspection = (
                inspections.get(domain) or inspections.get(bare) or inspections.get(f"www.{bare}")
            )
            if not force and prev_inspection is not None:
                cooldown_until = _as_utc(prev_inspection.cooldown_until)
                if cooldown_until is not None and cooldown_until > current_dt:
                    continue
            if domain not in candidates_by_domain:
                candidates_by_domain[domain] = (
                    safe_url,
                    item.site_id,
                    item.site_name,
                    crawl_ts,
                    link_idx,
                    prev_inspection,
                )

    ordered_candidates = sorted(
        candidates_by_domain.items(),
        key=lambda kv: (
            0 if kv[1][5] is None else 1,
            (
                _as_utc(kv[1][5].last_inspected_at) or datetime.min.replace(tzinfo=UTC)
                if kv[1][5] is not None
                else datetime.min.replace(tzinfo=UTC)
            ),
            kv[1][3],
            kv[1][4],
            kv[0],
        ),
    )
    selected_candidates = ordered_candidates[:effective_max]
    if not selected_candidates:
        return [], [], 0

    inspect_tool = next(
        (t for t in web_tools.extras if getattr(t, "name", "") == "inspect_candidate_site"),
        web_tools.extras[0],
    )
    inspected_candidates: list[dict[str, Any]] = []
    rejected_candidates: list[dict[str, Any]] = []

    for domain, (
        candidate_url,
        parent_site_id,
        discovered_from,
        _crawl_ts,
        _link_idx,
        _prev,
    ) in selected_candidates:
        parent_site = sites_by_id.get(parent_site_id)
        parent_trusts_links = bool(
            parent_site is not None and parent_site.status == "trusted" and parent_site.trust_linked_sites
        )

        raw = await inspect_tool(url=candidate_url)
        report = json.loads(raw) if isinstance(raw, str) else raw
        if not report.get("ok"):
            rejected_candidates.append(
                {
                    "domain": domain,
                    "url": candidate_url,
                    "reason": str(report.get("error") or "Candidate inspection failed."),
                }
            )
            await storage.record_candidate_inspection(
                CandidateInspectionRecord(
                    domain=domain,
                    url=candidate_url,
                    last_inspected_at=current_dt,
                    outcome="unreachable",
                    cooldown_until=current_dt + cooldown_delta,
                ),
                now=current_dt,
            )
            continue

        ai_slop_risk = report["ai_slop_risk"]
        plagiarism_risk = report["plagiarism_risk"]
        goal_score = int(report["goal_relevance_score"])
        if ai_slop_risk == "high" or plagiarism_risk == "high":
            rejected_candidates.append(
                {
                    "domain": domain,
                    "url": candidate_url,
                    "goal_relevance_score": goal_score,
                    "ai_slop_risk": ai_slop_risk,
                    "plagiarism_risk": plagiarism_risk,
                    "reason": (
                        f"Rejected candidate (relevance={goal_score}, ai_slop={ai_slop_risk}, "
                        f"plagiarism={plagiarism_risk}): {report.get('rationale', '')}"
                    ),
                }
            )
            await storage.record_candidate_inspection(
                CandidateInspectionRecord(
                    domain=domain,
                    url=candidate_url,
                    last_inspected_at=current_dt,
                    outcome="rejected_ai_slop" if ai_slop_risk == "high" else "rejected_plagiarism",
                    cooldown_until=current_dt + cooldown_delta,
                ),
                now=current_dt,
            )
            continue

        cert_override = (cert_overrides or {}).get(domain) or (cert_overrides or {}).get(
            domain.removeprefix("www.")
        )
        filing_override = (filing_evidence_overrides or {}).get(domain) or (
            filing_evidence_overrides or {}
        ).get(domain.removeprefix("www."))
        trust_check = await evaluate_site_auto_approval(
            candidate_url,
            parent_site=parent_site,
            settings=settings,
            web_tools=web_tools,
            cert_info=cert_override,
            filing_evidence=filing_override,
            existing_sites=effective_existing_sites,
        )

        if not trust_check.eligible and goal_score < 55:
            rejected_candidates.append(
                {
                    "domain": domain,
                    "url": candidate_url,
                    "goal_relevance_score": goal_score,
                    "ai_slop_risk": ai_slop_risk,
                    "plagiarism_risk": plagiarism_risk,
                    "reason": (
                        f"Rejected candidate (relevance={goal_score}, ai_slop={ai_slop_risk}, "
                        f"plagiarism={plagiarism_risk}): {report.get('rationale', '')}"
                    ),
                }
            )
            await storage.record_candidate_inspection(
                CandidateInspectionRecord(
                    domain=domain,
                    url=candidate_url,
                    last_inspected_at=current_dt,
                    outcome="rejected_low_relevance",
                    cooldown_until=current_dt + cooldown_delta,
                ),
                now=current_dt,
            )
            continue

        candidate_id = site_id_for_domain(domain)
        effective_score = max(goal_score, 80) if trust_check.eligible else goal_score
        effective_trust_depth = trust_check.trust_depth if trust_check.eligible else 0
        if trust_check.eligible and trust_check.rule == "linked_from_trusted_parent":
            effective_existing_sites.append(
                SiteRecord(
                    id=candidate_id,
                    name=str(report.get("title") or domain)[:140],
                    domain=domain,
                    url=candidate_url,
                    status="trusted",
                    in_web_iq=True,
                    trust_depth=effective_trust_depth,
                    auto_approved=True,
                    auto_approval_rule=trust_check.rule,
                    trusted_via_parent_site_id=trust_check.trusted_via_parent_site_id,
                    trusted_via_parent_name=trust_check.trusted_via_parent_name,
                )
            )

        await storage.record_candidate_inspection(
            CandidateInspectionRecord(
                domain=domain,
                url=candidate_url,
                last_inspected_at=current_dt,
                outcome="auto_approved" if trust_check.eligible else "suggested",
                cooldown_until=current_dt + cooldown_delta,
            ),
            now=current_dt,
        )

        note_prefix = (
            trust_check.reason
            if (trust_check.eligible or "downgraded" in (trust_check.reason or "").lower())
            else ""
        )
        notes = f"{note_prefix} {report.get('rationale', '')}".strip()[:500]

        inspected_candidates.append(
            {
                "id": candidate_id,
                "domain": domain,
                "url": candidate_url,
                "name": str(report.get("title") or domain)[:140],
                "description": str(report.get("summary") or report.get("rationale") or "")[:400],
                "excerpt": str(report.get("excerpt") or "")[:2000],
                "goal_relevance_score": effective_score,
                "ai_slop_risk": ai_slop_risk,
                "plagiarism_risk": plagiarism_risk,
                "discovered_from": discovered_from,
                "discovered_from_site_id": parent_site_id,
                "parent_site_id": parent_site_id,
                "parent_site_name": parent_site.name if parent_site is not None else discovered_from,
                "parent_trusts_links": parent_trusts_links,
                "trust_depth": effective_trust_depth,
                "auto_approved": trust_check.eligible,
                "auto_approval_rule": trust_check.rule,
                "auto_approval_reason": trust_check.reason if trust_check.eligible else None,
                "ssl_cert_org": trust_check.ssl_cert_org,
                "gov_filing_reference": trust_check.gov_filing_reference,
                "trusted_via_parent_site_id": trust_check.trusted_via_parent_site_id,
                "trusted_via_parent_name": trust_check.trusted_via_parent_name,
                "notes": notes,
            }
        )

    return inspected_candidates, rejected_candidates, len(selected_candidates)


def enforce_site_guardrails(
    draft: dict[str, Any],
    *,
    inspected_candidates: list[dict[str, Any]],
    rejected_candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    """Ensure LLM suggestions stay strictly grounded in vetted candidates and honor auto-approval rules."""
    allowed_by_domain = {c["domain"]: c for c in inspected_candidates}
    raw_suggestions = draft.get("suggestions") if isinstance(draft.get("suggestions"), list) else []
    sanitized: list[dict[str, Any]] = []
    seen_domains: set[str] = set()

    for entry in raw_suggestions:
        if not isinstance(entry, dict):
            continue
        domain = normalize_domain(str(entry.get("domain") or entry.get("url") or ""))
        baseline = allowed_by_domain.get(domain)
        if baseline is None or domain in seen_domains:
            continue
        ai_slop = entry.get("ai_slop_risk")
        plag = entry.get("plagiarism_risk")
        ai_slop_final = ai_slop if ai_slop in {"low", "medium", "high"} else baseline["ai_slop_risk"]
        plag_final = plag if plag in {"low", "medium", "high"} else baseline["plagiarism_risk"]
        if baseline["ai_slop_risk"] == "high" or ai_slop_final == "high":
            continue
        if baseline["plagiarism_risk"] == "high" or plag_final == "high":
            continue

        is_auto_approved = bool(baseline.get("auto_approved"))
        score = entry.get("goal_relevance_score")
        score_final = (
            max(0, min(100, int(score))) if isinstance(score, int) else baseline["goal_relevance_score"]
        )
        if not is_auto_approved and score_final < 55:
            continue

        site = SiteRecord(
            id=baseline["id"],
            name=str(entry.get("name") or baseline["name"])[:140],
            domain=domain,
            url=baseline["url"],
            status="trusted" if is_auto_approved else "suggested",
            in_web_iq=is_auto_approved,
            health_status="healthy",
            description=str(entry.get("description") or baseline["description"])[:400],
            goal_relevance_score=score_final,
            ai_slop_risk=ai_slop_final,
            plagiarism_risk=plag_final,
            discovered_from=baseline["discovered_from"],
            discovered_from_site_id=baseline.get("discovered_from_site_id"),
            trust_depth=int(baseline.get("trust_depth", 0)) if is_auto_approved else 0,
            auto_approved=is_auto_approved,
            auto_approval_rule=baseline.get("auto_approval_rule") if is_auto_approved else None,
            auto_approval_reason=baseline.get("auto_approval_reason") if is_auto_approved else None,
            ssl_cert_org=baseline.get("ssl_cert_org"),
            gov_filing_reference=baseline.get("gov_filing_reference"),
            trusted_via_parent_site_id=baseline.get("trusted_via_parent_site_id"),
            trusted_via_parent_name=baseline.get("trusted_via_parent_name"),
            notes=str(entry.get("notes") or baseline["notes"])[:500],
        )
        sanitized.append(site.model_dump(mode="json"))
        seen_domains.add(domain)

    auto_count = sum(1 for item in sanitized if item.get("auto_approved"))
    suggested_count = len(sanitized) - auto_count
    summary = str(draft.get("summary") or "").strip()
    if not summary:
        summary = (
            f"Trusted Source Scout evaluated {len(inspected_candidates) + len(rejected_candidates)} "
            f"discovered public domain(s): auto-approved {auto_count}, surfaced {suggested_count} "
            f"for review, and rejected {len(rejected_candidates)} domain(s)."
        )
    return {
        "summary": summary,
        "suggestions": sanitized,
        "rejected": rejected_candidates,
    }
