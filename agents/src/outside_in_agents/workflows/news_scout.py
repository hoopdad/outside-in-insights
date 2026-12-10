"""News Scout workflow.

Polls active trusted sites configured in Web IQ for new content since the last
visit, saves new CrawlItems with metadata to Azure Storage, updates per-site
visit tracking, and logs/retries connectivity failures. After 3 successive days
of being unable to reach a trusted site, automatically pauses further attempts
and raises an UnreachableAlert on the Outside-in Insights page until the owner
decides to retry or exclude it.
"""

from __future__ import annotations

import hashlib
import html
import re
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from outside_in_agents.config import Settings
from outside_in_agents.decision_evaluator import DecisionEvaluator
from outside_in_agents.foundry_iq import FoundryIQClient
from outside_in_agents.foundry_llm import FoundryLLMClient
from outside_in_agents.models import (
    CrawlItem,
    GoalConfig,
    SiteRecord,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.storage import StorageRepository
from outside_in_agents.web_crawler import UnsafeUrlError, WebCrawler, validate_public_url
from outside_in_agents.workflows.runner import run_evaluated_workflow

_INLINE_URL_RE = re.compile(r"https?://[^\s<>\"'\]\)]+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_OPAQUE_TITLE_RE = re.compile(r"^(?:ref-\d+|[0-9a-f]{12,})$", re.IGNORECASE)


def _normalize_domain(value: str) -> str:
    raw = (value or "").strip().lower()
    if "://" in raw:
        raw = urlparse(raw).hostname or raw
    return raw.split("/")[0].split(":")[0].strip(".")


def _clean_whitespace(text: str) -> str:
    stripped = _HTML_TAG_RE.sub(" ", html.unescape(text or ""))
    return re.sub(r"\s+", " ", stripped).strip()


def _clean_title(raw_title: Any, *, url: str, fallback_site_name: str) -> str:
    cleaned = _clean_whitespace(str(raw_title or ""))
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


def _clean_summary(raw_text: Any, *, fallback: str, max_len: int = 500) -> str:
    cleaned = _clean_whitespace(str(raw_text or ""))
    if not cleaned:
        return fallback
    if len(cleaned) <= max_len:
        return cleaned
    trimmed = cleaned[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{trimmed}..." if trimmed else cleaned[:max_len]


def _normalize_published_at(raw_ts: Any, *, fallback: str) -> str:
    text = str(raw_ts or "").strip()
    if not text:
        return fallback
    candidate = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except ValueError:
        return fallback


def _extract_outbound_links(
    text: str,
    *,
    source_domain: str,
    extra_links: list[str] | None = None,
) -> list[str]:
    source_bare = _normalize_domain(source_domain).removeprefix("www.")
    raw_candidates: list[str] = list(extra_links or [])
    raw_candidates.extend(_INLINE_URL_RE.findall(text or ""))

    outbound: list[str] = []
    seen_urls: set[str] = set()
    for raw in raw_candidates:
        cleaned = raw.rstrip(".,;:!?)")
        try:
            safe_url = validate_public_url(cleaned, resolve_dns=False)
        except UnsafeUrlError:
            continue
        link_bare = _normalize_domain(safe_url).removeprefix("www.")
        if not link_bare or link_bare == source_bare:
            continue
        if safe_url not in seen_urls:
            seen_urls.add(safe_url)
            outbound.append(safe_url)
        if len(outbound) >= 15:
            break
    return outbound


def _clean_external_site_name(raw_name: Any, *, domain: str, fallback: str) -> str:
    cleaned = _clean_whitespace(str(raw_name or ""))
    if cleaned and not cleaned.startswith(("http://", "https://")):
        return cleaned[:140]
    bare = _normalize_domain(domain).removeprefix("www.")
    return bare or fallback


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _item_id_for(site_id: str, url: str) -> str:
    digest = hashlib.sha256(f"{site_id}:{url}".encode()).hexdigest()[:12]
    return f"crawl-{site_id}-{digest}"


def _build_stub_discovery(site: SiteRecord, goals: GoalConfig, now_iso: str) -> CrawlItem | None:
    """Generate a deterministic crawl item fixture for isolated unit tests."""
    stub_catalog: dict[str, dict[str, Any]] = {
        "www.iii.org": {
            "slug": "commercial-property-deductible-shifts-2026",
            "title": "Commercial Property Wind & Hail Deductible Restructuring Accelerates Across Cat-Exposed States",
            "summary": (
                "Insurance Information Institute data shows commercial property carriers shifting to percentage wind/hail deductibles "
                "and roof-condition warranties to stabilize underwriting volatility."
            ),
            "full_text": (
                "An Insurance Information Institute briefing details how U.S. commercial property underwriters are revising wind and hail "
                "deductible structures across Midwest and Sunbelt corridors. Percentage deductibles of 2% to 5% paired with verified roof-age "
                "documentation have reduced attritional convective-storm loss severity by roughly 180 basis points across participating portfolios."
            ),
            "outbound_links": ["https://www.ibhs.org/hail/", "https://www.artemis.bm/news/"],
        },
        "content.naic.org": {
            "slug": "naic-climate-resilience-disclosure-update",
            "title": "NAIC Climate & Resiliency Task Force Updates Catastrophe Modeling Filing Guidance",
            "summary": (
                "State regulators publish harmonized documentation expectations for forward-looking wildfire and flood catastrophe models "
                "submitted alongside homeowners rate filings."
            ),
            "full_text": (
                "The NAIC Climate and Resiliency Task Force released updated supervisory guidance clarifying how insurers should validate "
                "forward-looking catastrophe models and quantify parcel-level mitigation credits in rate filings. Examiners emphasized "
                "transparent actuarial assumptions and repeatable sensitivity disclosures."
            ),
            "outbound_links": ["https://www.actuary.org/publications"],
        },
        "www.swissre.com": {
            "slug": "sigma-reinsurance-midyear-capital-note",
            "title": "Mid-Year Property Reinsurance Capacity Stabilizes at Upper Layers While Aggregate Covers Stay Selective",
            "summary": (
                "Swiss Re Institute analysis notes ample investor capital for upper-layer catastrophe programs alongside firm underwriting "
                "discipline on frequency-exposed aggregate treaties."
            ),
            "full_text": (
                "Swiss Re Institute's mid-year market commentary observes that dedicated reinsurance equity and catastrophe bond capital "
                "have expanded sufficiently to absorb upper-layer peak peril demand, while lower working layers continue to price for elevated "
                "secondary-peril frequency and loss-cost inflation."
            ),
            "outbound_links": ["https://www.artemis.bm/news/"],
        },
        "www.munichre.com": {
            "slug": "cyber-supply-chain-event-wording-brief",
            "title": "Cyber Reinsurers Align on Standardized Systemic Cloud-Outage Waiting Periods",
            "summary": (
                "Munich Re underwriting specialists outline emerging market consensus around 12-to-24-hour waiting periods and "
                "correlated cloud-outage aggregation sublimits."
            ),
            "full_text": (
                "Munich Re cyber specialists report broader carrier alignment on defining widespread non-malicious cloud and software-supply-chain "
                "outages. Standardized event definitions enable cleaner retrocession placement and reduce rating-agency PML uncertainty."
            ),
            "outbound_links": ["https://www.insurancethoughtleadership.com/cyber"],
        },
    }

    entry = stub_catalog.get(site.domain.lower())
    if entry is None:
        return None

    candidate_url = f"{site.url.rstrip('/')}/{entry['slug']}"
    if candidate_url in set(site.visited_urls):
        return None

    return CrawlItem(
        id=_item_id_for(site.id, candidate_url),
        site_id=site.id,
        site_name=site.name,
        url=candidate_url,
        title=entry["title"],
        published_at=now_iso,
        crawled_at=now_iso,
        summary=entry["summary"],
        full_text=entry["full_text"],
        outbound_links=list(entry["outbound_links"]),
        processed_by_researcher=False,
    )


def _record_site_failure(
    site: SiteRecord,
    *,
    error_message: str,
    now: datetime,
    pause_threshold_days: int,
) -> SiteRecord:
    """Update consecutive-error-day counters and auto-pause at >= threshold days."""
    now_iso = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    first_dt = _parse_iso(site.first_failed_at)
    last_attempt_dt = _parse_iso(site.last_attempted_at)

    if first_dt is None:
        first_failed_at = now_iso
        consecutive_days = 1
    else:
        first_failed_at = site.first_failed_at or now_iso
        elapsed_calendar_days = max(1, (now.date() - first_dt.date()).days + 1)
        if last_attempt_dt is not None and now.date() > last_attempt_dt.date():
            consecutive_days = max(site.consecutive_error_days + 1, elapsed_calendar_days)
        else:
            # Same-day repeated failure preserves elapsed day span (at least 1).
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
            "last_error": error_message[:500],
            "paused": should_pause,
            "notes": notes,
        }
    )


def _record_site_success(
    site: SiteRecord,
    *,
    new_urls: list[str],
    now_iso: str,
) -> SiteRecord:
    visited = list(dict.fromkeys([*site.visited_urls, *new_urls]))
    return site.model_copy(
        update={
            "last_visited_at": now_iso,
            "last_attempted_at": now_iso,
            "visited_urls": visited[-200:],
            "pages_visited_count": site.pages_visited_count + max(len(new_urls), 1),
            "consecutive_error_days": 0,
            "first_failed_at": None,
            "last_error": None,
            "paused": False,
        }
    )


async def run_news_scout_workflow(
    settings: Settings,
    storage: StorageRepository,
    *,
    site_ids: list[str] | None = None,
    foundry_iq: FoundryIQClient | None = None,
    llm: FoundryLLMClient | None = None,
    evaluator: DecisionEvaluator | None = None,
    crawler: WebCrawler | None = None,
    now: datetime | None = None,
) -> WorkflowRun:
    """Execute the News Scout workflow gated by Microsoft Decision 1.1."""
    started_at = utc_now_iso()
    run_id = f"run-news-{uuid.uuid4().hex[:10]}"
    current_dt = now or datetime.now(UTC)
    now_iso = current_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")

    owns_fiq = foundry_iq is None
    owns_llm = llm is None
    owns_eval = evaluator is None
    fiq = foundry_iq or FoundryIQClient(settings, storage=storage)
    llm_client = llm or FoundryLLMClient(settings)
    eval_client = evaluator or DecisionEvaluator(settings)
    web_crawler = crawler or (WebCrawler() if settings.allow_direct_internet else None)

    try:
        goals = await storage.get_goals()
        addendums = await storage.get_addendums("news_scout")
        all_trusted = await storage.list_sites(status="trusted")

        explicit_targets = set(site_ids) if site_ids else None
        target_sites: list[SiteRecord] = []
        skipped_paused: list[str] = []
        for site in all_trusted:
            if explicit_targets is not None:
                if site.id in explicit_targets:
                    target_sites.append(site)
            elif site.paused:
                skipped_paused.append(site.id)
            else:
                target_sites.append(site)

        captured_items: list[CrawlItem] = []
        updated_sites: list[SiteRecord] = []
        errors: list[dict[str, Any]] = []
        newly_paused: list[str] = []

        trusted_by_domain: dict[str, SiteRecord] = {}
        for trusted_site in all_trusted:
            norm_dom = _normalize_domain(trusted_site.domain)
            if norm_dom:
                trusted_by_domain[norm_dom] = trusted_site
                trusted_by_domain[norm_dom.removeprefix("www.")] = trusted_site

        seen_run_urls: set[str] = set()
        extra_visited_by_site_id: dict[str, list[str]] = {}

        for site in target_sites:
            site_new_items: list[CrawlItem] = []
            visited_set = set(site.visited_urls)

            # 1. Try Web IQ retrieval in live Azure mode.
            if fiq.is_live_azure:
                web_hits = await fiq.retrieve_from_web_iq(
                    query=f"latest {goals.industry_focus} news and research from {site.name}",
                    allowed_domains=[site.domain],
                    top=3,
                )
                for hit in web_hits:
                    raw_url = str(hit.get("url") or "").strip().split("#", 1)[0]
                    if not raw_url:
                        continue
                    try:
                        hit_url = validate_public_url(raw_url, resolve_dns=False)
                    except UnsafeUrlError:
                        continue
                    if hit_url in visited_set or hit_url in seen_run_urls:
                        continue

                    hit_domain = _normalize_domain(hit_url)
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
                            hit.get("site_name"),
                            domain=hit_domain,
                            fallback=site.name,
                        )
                        source_domain = hit_domain or site.domain

                    title = _clean_title(
                        hit.get("title"),
                        url=hit_url,
                        fallback_site_name=item_site_name,
                    )
                    raw_body = hit.get("content") or hit.get("snippet") or ""
                    full_text = (
                        _clean_whitespace(str(raw_body))[:4000] or f"Update captured from {item_site_name}."
                    )
                    summary = _clean_summary(
                        hit.get("snippet") or full_text,
                        fallback=f"Update captured from {item_site_name}.",
                        max_len=500,
                    )
                    raw_extra_links = hit.get("outbound_links")
                    extra_links = (
                        [str(link) for link in raw_extra_links if isinstance(link, str)]
                        if isinstance(raw_extra_links, list)
                        else []
                    )
                    if matched_site is None and hit_domain and hit_domain != _normalize_domain(site.domain):
                        extra_links.append(hit_url)
                    outbound_links = _extract_outbound_links(
                        full_text,
                        source_domain=source_domain,
                        extra_links=extra_links,
                    )
                    published_at = _normalize_published_at(
                        hit.get("published_at"),
                        fallback=now_iso,
                    )

                    item = CrawlItem(
                        id=_item_id_for(item_site_id, hit_url),
                        site_id=item_site_id,
                        site_name=item_site_name,
                        url=hit_url,
                        title=title,
                        published_at=published_at,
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

            # 2. Try direct safe HTTP crawl when allowed (and either real mode or custom crawler injected).
            should_crawl_http = (
                web_crawler is not None
                and settings.allow_direct_internet
                and (crawler is not None or settings.agent_mode == "real")
            )
            crawl_failed_exc: Exception | None = None
            if should_crawl_http and web_crawler is not None:
                try:
                    page = await web_crawler.fetch_page(site.url)
                    candidate_url = page.final_url or site.url
                    # Save a fresh crawl item when either URL is new or fresh headline differs.
                    item_id = _item_id_for(site.id, f"{candidate_url}#{page.title}")
                    existing_item = await storage.get_crawl_item(site.id, item_id)
                    if existing_item is None and (page.title or page.text):
                        item = CrawlItem(
                            id=item_id,
                            site_id=site.id,
                            site_name=site.name,
                            url=candidate_url,
                            title=_clean_title(page.title, url=candidate_url, fallback_site_name=site.name),
                            published_at=_normalize_published_at(page.published_at, fallback=now_iso),
                            crawled_at=now_iso,
                            summary=_clean_summary(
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

            # 3. Deterministic unit-test fixture discovery when running isolated pytest mocks.
            if (
                settings.agent_mode == "stub"
                and crawler is None
                and not fiq.is_live_azure
                and not site_new_items
            ):
                stub_item = _build_stub_discovery(site, goals, now_iso)
                if stub_item is not None:
                    site_new_items.append(stub_item)
                    visited_set.add(stub_item.url)
                    seen_run_urls.add(stub_item.url)

            if crawl_failed_exc is not None and not site_new_items:
                failed_site = _record_site_failure(
                    site,
                    error_message=str(crawl_failed_exc),
                    now=current_dt,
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
                succeeded_site = _record_site_success(site, new_urls=new_urls, now_iso=now_iso)
                updated_sites.append(succeeded_site)
                captured_items.extend(site_new_items)

        # Persist updated site visit/error state immediately so failure/pause tracking is durable.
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

        async def _produce_report(attempt: int, revision_feedback: str) -> dict[str, Any]:
            summary_text = (
                f"News Scout polled {len(target_sites)} trusted {goals.industry_focus} site(s), "
                f"captured {len(captured_items)} new item(s), skipped {len(skipped_paused)} paused site(s), "
                f"and logged {len(errors)} connectivity error(s)."
            )
            if revision_feedback:
                summary_text += f" Addressed review feedback: {revision_feedback[:180]}"

            payload: dict[str, Any] = {
                "summary": summary_text,
                "captured_items": [
                    {
                        "id": item.id,
                        "site_id": item.site_id,
                        "site_name": item.site_name,
                        "url": item.url,
                        "title": item.title,
                        "summary": item.summary,
                    }
                    for item in captured_items
                ],
                "errors": errors,
                "newly_paused_site_ids": newly_paused,
                "attempt": attempt,
            }

            if llm_client.is_real and captured_items:
                prompt = (
                    f"Owner industry focus: {goals.industry_focus}\n"
                    f"Goals: {goals.goals}\n"
                    f"Language: {goals.language}\n"
                    f"Active addendums: {[r.rule_text for r in addendums if r.active]}\n"
                    f"Revision feedback: {revision_feedback or 'None'}\n"
                    f"Refine the crawl summary and item summaries (keeping exact URLs and IDs) for: {payload}"
                )
                try:
                    refined = await llm_client.generate_json(
                        agent_name="news_scout",
                        instructions=(
                            "You are the News Scout agent for Outside-in Insights. Summarize newly crawled "
                            "content from trusted sites cleanly in the owner's language."
                        ),
                        prompt=prompt,
                        fallback_payload=payload,
                    )
                    if isinstance(refined.get("summary"), str) and isinstance(
                        refined.get("captured_items"), list
                    ):
                        return refined
                except Exception:
                    return payload
            return payload

        outcome = await run_evaluated_workflow(
            workflow_name="news_scout_workflow",
            agent_name="news_scout",
            producer=_produce_report,
            evaluator=eval_client,
            goals=goals,
            addendums=addendums,
            max_revisions=settings.max_revisions,
        )

        saved_count = 0
        if outcome.evaluation.passed:
            refined_by_id: dict[str, dict[str, Any]] = {}
            raw_refined_items = outcome.output.get("captured_items")
            if isinstance(raw_refined_items, list):
                for entry in raw_refined_items:
                    if isinstance(entry, dict) and entry.get("id"):
                        refined_by_id[str(entry["id"])] = entry

            for item in captured_items:
                refined = refined_by_id.get(item.id)
                to_save = item
                if refined is not None:
                    refined_summary = _clean_summary(
                        refined.get("summary"),
                        fallback="",
                        max_len=500,
                    )
                    if len(refined_summary) >= 20:
                        to_save = to_save.model_copy(update={"summary": refined_summary})
                await storage.save_crawl_item(to_save)
                saved_count += 1

        alerts = await storage.list_unreachable_alerts(threshold_days=settings.unreachable_pause_days)
        completed_at = utc_now_iso()
        run = WorkflowRun(
            id=run_id,
            workflow="news_scout",
            status=outcome.status,
            started_at=started_at,
            completed_at=completed_at,
            revisions=outcome.revisions,
            evaluation=outcome.evaluation,
            summary=str(
                outcome.output.get("summary") or f"News Scout completed ({saved_count} new items saved)."
            ),
            artifacts_created=saved_count,
            details={
                "sites_checked": len(target_sites),
                "skipped_paused": skipped_paused,
                "new_items": saved_count,
                "errors": errors,
                "newly_paused_site_ids": newly_paused,
                "active_unreachable_alerts": len(alerts),
                "trace": outcome.trace,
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
