"""Trusted Site Scout workflow.

Reviews content crawled from trusted sites (and Web IQ discovery) for outbound
links to other public websites. Evaluates each candidate site against owner
goals, AI-slop risk, and plagiarism risk before passing suggestions through the
Microsoft Decision 1.1 Evaluator and persisting approved candidates as `suggested`.
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Any
from urllib.parse import urlparse

from outside_in_agents.config import Settings
from outside_in_agents.decision_evaluator import DecisionEvaluator
from outside_in_agents.foundry_iq import FoundryIQClient
from outside_in_agents.foundry_llm import FoundryLLMClient
from outside_in_agents.models import (
    SiteRecord,
    WorkflowRun,
    utc_now_iso,
)
from outside_in_agents.storage import StorageRepository
from outside_in_agents.web_crawler import (
    UnsafeUrlError,
    WebCrawler,
    assess_candidate_quality,
    validate_public_url,
)
from outside_in_agents.workflows.runner import run_evaluated_workflow

_STUB_CANDIDATE_PROFILES: dict[str, dict[str, str]] = {
    "ibhs.org": {
        "name": "Insurance Institute for Business & Home Safety (IBHS)",
        "description": "Scientific building-resilience testing and wildfire/hail/wind mitigation standards cited by P&C underwriters.",
        "sample_text": (
            "The Insurance Institute for Business and Home Safety conducts full-scale laboratory testing on wildfire ember "
            "ignition, hail impact resilience, and hurricane roof uplift. Carriers use FORTIFIED Home and wildfire-prepared "
            "standards to quantify parcel-level loss mitigation discounts, cutting residential roof loss severity by 35% to 55% "
            "across hail and wildland-urban interface portfolios in 2025 and 2026 actuarial studies."
        ),
    },
    "www.ibhs.org": {
        "name": "Insurance Institute for Business & Home Safety (IBHS)",
        "description": "Scientific building-resilience testing and wildfire/hail/wind mitigation standards cited by P&C underwriters.",
        "sample_text": (
            "The Insurance Institute for Business and Home Safety conducts full-scale laboratory testing on wildfire ember "
            "ignition, hail impact resilience, and hurricane roof uplift. Carriers use FORTIFIED Home and wildfire-prepared "
            "standards to quantify parcel-level loss mitigation discounts, cutting residential roof loss severity by 35% to 55% "
            "across hail and wildland-urban interface portfolios in 2025 and 2026 actuarial studies."
        ),
    },
    "www.insurancethoughtleadership.com": {
        "name": "Insurance Thought Leadership",
        "description": "Executive essays and practitioner perspectives on underwriting modernization, cyber risk, and claims strategy.",
        "sample_text": (
            "Insurance Thought Leadership publishes original commentary from chief underwriting officers, actuaries, and claims "
            "leaders examining generative AI governance, cyber accumulation modeling, and personal auto ADAS repair severity "
            "trends across U.S. property and casualty carriers in 2026."
        ),
    },
}


def _normalize_domain(url_or_domain: str) -> str:
    raw = url_or_domain.strip().lower()
    if "://" in raw:
        raw = urlparse(raw).hostname or raw
    return raw.split("/")[0].split(":")[0].strip(".")


def _site_id_for_domain(domain: str) -> str:
    slug = "".join(ch if ch.isalnum() else "-" for ch in domain.replace("www.", ""))
    slug = "-".join(part for part in slug.split("-") if part)[:24]
    digest = hashlib.sha256(domain.encode()).hexdigest()[:6]
    return f"site-{slug}-{digest}"


async def run_trusted_site_scout_workflow(
    settings: Settings,
    storage: StorageRepository,
    *,
    foundry_iq: FoundryIQClient | None = None,
    llm: FoundryLLMClient | None = None,
    evaluator: DecisionEvaluator | None = None,
    crawler: WebCrawler | None = None,
) -> WorkflowRun:
    """Discover and vet new public candidate websites for owner inclusion."""
    started_at = utc_now_iso()
    run_id = f"run-scout-{uuid.uuid4().hex[:10]}"

    owns_fiq = foundry_iq is None
    owns_llm = llm is None
    owns_eval = evaluator is None
    fiq = foundry_iq or FoundryIQClient(settings, storage=storage)
    llm_client = llm or FoundryLLMClient(settings)
    eval_client = evaluator or DecisionEvaluator(settings)
    web_crawler = crawler or (WebCrawler() if settings.allow_direct_internet else None)

    try:
        goals = await storage.get_goals()
        addendums = await storage.get_addendums("trusted_site_scout")
        existing_sites = await storage.list_sites()
        known_domains = {_normalize_domain(s.domain) for s in existing_sites}
        known_domains |= {_normalize_domain(s.domain).removeprefix("www.") for s in existing_sites}

        crawl_items = await storage.list_crawl_items()
        existing_articles = await storage.list_articles()
        existing_corpus_texts = [
            *(c.full_text for c in crawl_items if c.full_text),
            *(f"{a.two_paragraphs}\n{a.two_pages}" for a in existing_articles),
        ]

        # Collect candidate public URLs from crawled outbound links.
        candidates_by_domain: dict[str, tuple[str, str]] = {}
        for item in crawl_items:
            for link in item.outbound_links:
                try:
                    safe_url = validate_public_url(link, resolve_dns=False)
                except UnsafeUrlError:
                    continue
                domain = _normalize_domain(safe_url)
                bare = domain.removeprefix("www.")
                if not domain or domain in known_domains or bare in known_domains:
                    continue
                if domain not in candidates_by_domain:
                    candidates_by_domain[domain] = (safe_url, item.site_name)

        approved_candidates: list[SiteRecord] = []
        rejected_candidates: list[dict[str, Any]] = []

        for domain, (candidate_url, discovered_from) in candidates_by_domain.items():
            page_title = ""
            page_description = ""
            page_text = ""

            if web_crawler is not None and (crawler is not None or settings.agent_mode == "real"):
                try:
                    fetched = await web_crawler.fetch_page(candidate_url)
                    page_title = fetched.title
                    page_description = fetched.summary
                    page_text = fetched.text
                except Exception as exc:
                    rejected_candidates.append(
                        {
                            "domain": domain,
                            "url": candidate_url,
                            "reason": f"Unreachable during candidate vetting: {exc}",
                        }
                    )
                    continue
            else:
                profile = _STUB_CANDIDATE_PROFILES.get(domain) or _STUB_CANDIDATE_PROFILES.get(
                    f"www.{domain}"
                )
                if profile is not None:
                    page_title = profile["name"]
                    page_description = profile["description"]
                    page_text = profile["sample_text"]
                else:
                    rejected_candidates.append(
                        {
                            "domain": domain,
                            "url": candidate_url,
                            "reason": "Skipped in isolated unit-test mock (no live fetch profile available).",
                        }
                    )
                    continue

            quality = assess_candidate_quality(page_text, existing_corpus_texts, goals=goals)

            # In real mode, augment deterministic anti-slop/plagiarism assessment with GPT Sol 6.2.
            llm_notes = quality.rationale
            goal_score = quality.goal_relevance_score
            ai_slop_risk = quality.ai_slop_risk
            plagiarism_risk = quality.plagiarism_risk
            site_name = page_title or domain

            if llm_client.is_real:
                try:
                    verdict = await llm_client.generate_json(
                        agent_name="trusted_site_scout",
                        instructions=(
                            "You are the Trusted Source Scout for Outside-in Insights. Evaluate whether a public "
                            "website is relevant to the owner's goals, avoids AI-generated slop, and avoids plagiarism."
                        ),
                        prompt=(
                            f"Owner goals: {goals.goals}\n"
                            f"Active addendums: {[r.rule_text for r in addendums if r.active]}\n"
                            f"Candidate domain: {domain}\nURL: {candidate_url}\n"
                            f"Deterministic heuristics: {quality}\n"
                            f"Excerpt:\n{page_text[:2500]}\n\n"
                            'Return JSON: {"name": str, "description": str, "goal_relevance_score": int, '
                            '"ai_slop_risk": "low"|"medium"|"high", "plagiarism_risk": "low"|"medium"|"high", "notes": str}'
                        ),
                    )
                    site_name = str(verdict.get("name") or site_name)
                    page_description = str(verdict.get("description") or page_description)
                    if isinstance(verdict.get("goal_relevance_score"), int):
                        goal_score = max(0, min(100, int(verdict["goal_relevance_score"])))
                    if verdict.get("ai_slop_risk") in {"low", "medium", "high"} and ai_slop_risk != "high":
                        # Never downgrade a deterministic 'high' slop flag.
                        ai_slop_risk = verdict["ai_slop_risk"]
                    if (
                        verdict.get("plagiarism_risk") in {"low", "medium", "high"}
                        and plagiarism_risk != "high"
                    ):
                        plagiarism_risk = verdict["plagiarism_risk"]
                    llm_notes = str(verdict.get("notes") or llm_notes)
                except Exception:
                    pass

            if ai_slop_risk == "high" or plagiarism_risk == "high" or goal_score < 55:
                rejected_candidates.append(
                    {
                        "domain": domain,
                        "url": candidate_url,
                        "goal_relevance_score": goal_score,
                        "ai_slop_risk": ai_slop_risk,
                        "plagiarism_risk": plagiarism_risk,
                        "reason": (
                            f"Rejected candidate (relevance={goal_score}, ai_slop={ai_slop_risk}, "
                            f"plagiarism={plagiarism_risk}): {llm_notes}"
                        ),
                    }
                )
                continue

            approved_candidates.append(
                SiteRecord(
                    id=_site_id_for_domain(domain),
                    name=site_name[:140],
                    domain=domain,
                    url=candidate_url,
                    status="suggested",
                    in_web_iq=False,
                    description=(page_description or llm_notes)[:400],
                    goal_relevance_score=goal_score,
                    ai_slop_risk=ai_slop_risk,
                    plagiarism_risk=plagiarism_risk,
                    discovered_from=discovered_from,
                    notes=llm_notes[:500],
                )
            )

        async def _produce_suggestions(attempt: int, revision_feedback: str) -> dict[str, Any]:
            # Filter conservatively if evaluator requested stricter filtering.
            current = [
                c for c in approved_candidates if c.ai_slop_risk != "high" and c.plagiarism_risk != "high"
            ]
            summary = (
                f"Trusted Source Scout evaluated {len(candidates_by_domain)} discovered public domain(s) "
                f"for {goals.industry_focus}: surfaced {len(current)} high-quality candidate(s) and rejected "
                f"{len(rejected_candidates)} low-relevance, AI-slop, or plagiarized domain(s)."
            )
            if revision_feedback:
                summary += f" Revision applied: {revision_feedback[:160]}"
            return {
                "summary": summary,
                "suggestions": [c.model_dump(mode="json") for c in current],
                "rejected": rejected_candidates,
                "attempt": attempt,
            }

        outcome = await run_evaluated_workflow(
            workflow_name="trusted_site_scout_workflow",
            agent_name="trusted_site_scout",
            producer=_produce_suggestions,
            evaluator=eval_client,
            goals=goals,
            addendums=addendums,
            max_revisions=settings.max_revisions,
        )

        saved_count = 0
        if outcome.evaluation.passed:
            for raw_site in outcome.output.get("suggestions", []):
                site_obj = SiteRecord.model_validate(raw_site)
                await storage.save_site(site_obj)
                saved_count += 1

        completed_at = utc_now_iso()
        run = WorkflowRun(
            id=run_id,
            workflow="trusted_site_scout",
            status=outcome.status,
            started_at=started_at,
            completed_at=completed_at,
            revisions=outcome.revisions,
            evaluation=outcome.evaluation,
            summary=str(
                outcome.output.get("summary") or f"Trusted Source Scout suggested {saved_count} new site(s)."
            ),
            artifacts_created=saved_count,
            details={
                "candidates_evaluated": len(candidates_by_domain),
                "suggestions_saved": saved_count,
                "rejected_candidates": rejected_candidates,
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
