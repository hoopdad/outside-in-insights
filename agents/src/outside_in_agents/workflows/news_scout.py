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
import uuid
from datetime import UTC, datetime
from typing import Any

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
from outside_in_agents.web_crawler import WebCrawler
from outside_in_agents.workflows.runner import run_evaluated_workflow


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
    """Generate a deterministic, realistic new crawl item for offline stub mode."""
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
                    hit_url = str(hit.get("url") or "").strip()
                    if not hit_url or hit_url in visited_set:
                        continue
                    item = CrawlItem(
                        id=_item_id_for(site.id, hit_url),
                        site_id=site.id,
                        site_name=site.name,
                        url=hit_url,
                        title=str(hit.get("title") or site.name),
                        published_at=now_iso,
                        crawled_at=now_iso,
                        summary=str(hit.get("snippet") or "")[:500] or f"Update captured from {site.name}.",
                        full_text=str(hit.get("snippet") or "") or f"Update captured from {site.name}.",
                        outbound_links=[],
                        processed_by_researcher=False,
                    )
                    site_new_items.append(item)
                    visited_set.add(hit_url)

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
                            title=page.title or f"Update from {site.name}",
                            published_at=page.published_at or now_iso,
                            crawled_at=now_iso,
                            summary=page.summary or page.text[:400],
                            full_text=page.text or page.summary,
                            outbound_links=page.outbound_links,
                            processed_by_researcher=False,
                        )
                        site_new_items.append(item)
                        visited_set.add(candidate_url)
                except Exception as exc:
                    crawl_failed_exc = exc

            # 3. Deterministic offline stub discovery when in stub mode with no custom crawler.
            if settings.agent_mode == "stub" and crawler is None and not site_new_items:
                stub_item = _build_stub_discovery(site, goals, now_iso)
                if stub_item is not None:
                    site_new_items.append(stub_item)
                    visited_set.add(stub_item.url)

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
                new_urls = [item.url for item in site_new_items] or [site.url]
                succeeded_site = _record_site_success(site, new_urls=new_urls, now_iso=now_iso)
                updated_sites.append(succeeded_site)
                captured_items.extend(site_new_items)

        # Persist updated site visit/error state immediately so failure/pause tracking is durable.
        for updated_site in updated_sites:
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
            for item in captured_items:
                await storage.save_crawl_item(item)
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
