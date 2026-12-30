"""FastAPI entrypoint for outside-in-api."""

from __future__ import annotations

import base64
import json
import logging
import re
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import LastUserProfile
from outside_in_agents.helpers.observability import (
    configure_foundry_tracing,
    get_tracing_status,
    shutdown_foundry_tracing,
)

from . import APP_VERSION, SERVICE_NAME
from .deps import (
    AppContainer,
    ContainerDep,
    compute_domain_lists,
    compute_unreachable_alerts,
    utc_now_iso,
)
from .routers import (
    actions,
    articles,
    feedback,
    goals,
    notifications,
    podcasts,
    sites,
    workflows,
)

logger = logging.getLogger(__name__)

_GUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)
_MACHINE_NAME_RE = re.compile(
    r"^(?:svc|app|sp|spn|bot|msi|managed|system|anonymous|unknown|service|admin|root|azure)[-_.]?",
    re.IGNORECASE,
)
_HUMAN_FIRST_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z'\-]{1,39}$")
_MAX_PRINCIPAL_HEADER_LEN = 32768


def _clean_first_name_candidate(raw: str) -> str | None:
    cleaned = re.sub(r"\s+", " ", (raw or "")).strip()
    if not cleaned or len(cleaned) < 2 or _GUID_RE.fullmatch(cleaned):
        return None
    if _MACHINE_NAME_RE.match(cleaned):
        return None

    # Handle email / UPN formats: e.g. "mike.olivieri@example.com" -> "Mike"
    if "@" in cleaned:
        local_part = cleaned.split("@", 1)[0].strip()
        if not local_part or _MACHINE_NAME_RE.match(local_part):
            return None
        parts = [p for p in re.split(r"[._\-+\s]+", local_part) if p]
        for token in parts:
            if _HUMAN_FIRST_NAME_RE.fullmatch(token):
                return token[0].upper() + token[1:].lower()
        return None

    # Handle "Last, First" format
    if "," in cleaned:
        after_comma = cleaned.split(",", 1)[1].strip()
        first_token = after_comma.split(" ", 1)[0].strip()
        if _HUMAN_FIRST_NAME_RE.fullmatch(first_token):
            return first_token[0].upper() + first_token[1:].lower()

    first_token = cleaned.split(" ", 1)[0].strip()
    if _HUMAN_FIRST_NAME_RE.fullmatch(first_token):
        return first_token[0].upper() + first_token[1:].lower()
    return None


def extract_listener_profile_from_headers(
    headers: Mapping[str, str],
) -> tuple[str, str] | None:
    """Extract clean (display_name, first_name) from the signed-in user's Entra headers.

    outside-in-web forwards the browser user in X-Outside-In-User-*. The X-MS-CLIENT-PRINCIPAL*
    headers are deliberately ignored: API auth sets them to the web app's managed identity.

    Never stores or logs raw tokens, base64 payloads, or full claim sets.
    Returns None when headers are absent, malformed, or belong to a machine identity.
    """
    principal_b64 = (headers.get("x-outside-in-user-principal") or "").strip()
    principal_name = (headers.get("x-outside-in-user-name") or "").strip()

    given_name = ""
    full_name = ""
    preferred_username = ""

    if principal_b64 and len(principal_b64) <= _MAX_PRINCIPAL_HEADER_LEN:
        try:
            padded = principal_b64 + "=" * (-len(principal_b64) % 4)
            decoded = base64.b64decode(padded, validate=False).decode("utf-8")
            parsed = json.loads(decoded)
            claims = parsed.get("claims") if isinstance(parsed, dict) else None
            if isinstance(claims, list):
                for entry in claims:
                    if not isinstance(entry, dict):
                        continue
                    typ = str(entry.get("typ") or "").strip().lower()
                    val = str(entry.get("val") or "").strip()
                    if not val:
                        continue
                    if not given_name and (
                        typ == "given_name" or typ.endswith("/givenname")
                    ):
                        given_name = val
                    elif not full_name and (typ == "name" or typ.endswith("/name")):
                        full_name = val
                    elif not preferred_username and (
                        typ in {"preferred_username", "upn", "email"}
                        or typ.endswith("/emailaddress")
                    ):
                        preferred_username = val
        except Exception as exc:  # noqa: BLE001 — ignore malformed auth headers cleanly
            logger.debug(
                "Ignoring malformed Entra principal header: %s", type(exc).__name__
            )

    first_name: str | None = None
    for candidate in (given_name, full_name, preferred_username, principal_name):
        if candidate:
            first_name = _clean_first_name_candidate(candidate)
            if first_name:
                break

    if not first_name:
        return None

    display_candidate = full_name or given_name or principal_name or preferred_username
    display_clean = re.sub(r"\s+", " ", (display_candidate or first_name)).strip()
    if "@" in display_clean or _GUID_RE.fullmatch(display_clean):
        display_clean = first_name
    return display_clean[:120], first_name


def create_app(
    settings: Settings | None = None,
    *,
    container: AppContainer | None = None,
) -> FastAPI:
    """Create and configure the Outside-in Insights FastAPI application."""
    app_container = container or AppContainer(settings=settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.container = app_container
        await app_container.startup()
        configure_foundry_tracing(app_container.settings)
        try:
            yield
        finally:
            await app_container.shutdown()
            shutdown_foundry_tracing()

    application = FastAPI(
        title="Outside-in Insights API",
        version=APP_VERSION,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    application.state.container = app_container

    @application.middleware("http")
    async def entra_listener_capture_middleware(
        request: Request, call_next: Any
    ) -> Response:
        try:
            extracted = extract_listener_profile_from_headers(request.headers)
            if extracted is not None:
                display_name, first_name = extracted
                active_container: AppContainer = request.app.state.container
                if active_container._last_captured_user != (display_name, first_name):
                    existing = await active_container.storage.get_last_user()
                    if (
                        existing is None
                        or existing.first_name != first_name
                        or existing.display_name != display_name
                    ):
                        await active_container.storage.save_last_user(
                            LastUserProfile(
                                display_name=display_name,
                                first_name=first_name,
                                updated_at=utc_now_iso(),
                            )
                        )
                    active_container._last_captured_user = (display_name, first_name)
        except Exception as exc:  # noqa: BLE001 — never block requests on listener name capture
            logger.debug("Skipping listener name capture: %s", type(exc).__name__)
        return await call_next(request)

    @application.middleware("http")
    async def security_headers_middleware(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @application.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/version", tags=["system"])
    async def version() -> dict[str, str]:
        return {"service": SERVICE_NAME, "version": APP_VERSION}

    @application.get("/api/status", tags=["system"])
    async def api_status(dep: ContainerDep) -> dict[str, Any]:
        s = dep.settings
        all_articles = await dep.storage.list_articles()
        all_sites = await dep.storage.list_sites()
        all_feedback = await dep.storage.list_feedback(limit=500)
        all_runs = await dep.storage.list_workflow_runs(limit=100)
        all_podcasts = await dep.storage.list_podcast_episodes(limit=20)
        top_story_stock = await dep.storage.get_top_story_stock()
        trusted_domains, _excluded_domains = compute_domain_lists(all_sites)
        alerts = compute_unreachable_alerts(all_sites, s.unreachable_pause_days)
        iq_health = await dep.check_foundry_iq_health()
        system_health = await dep.storage.get_system_health_metrics(s)
        total_developments = (
            system_health.developments_pending
            + system_health.developments_drafted
            + system_health.developments_quarantined
        )

        return {
            "status": "ok",
            "service": SERVICE_NAME,
            "version": APP_VERSION,
            "agent_mode": "real",
            "storage_mode": s.storage_mode,
            "workflow_backend": s.workflow_backend,
            "auth_mode": s.auth_mode,
            "models": {
                "gpt_deployment": s.gpt_deployment,
                "decision_deployment": s.decision_deployment,
                "decision_model_name": s.decision_model_name,
                "embedding_deployment": s.embedding_deployment,
            },
            "integrations": {
                "foundry_configured": bool(
                    (s.foundry_openai_endpoint or s.foundry_project_endpoint).strip()
                ),
                "storage_configured": bool((s.storage_account_url or "").strip()),
                "foundry_iq_configured": bool((s.search_endpoint or "").strip()),
                "research_knowledge_base": s.foundry_iq_research_kb,
                "research_blob_knowledge_source": s.foundry_iq_blob_ks,
                "web_search": {
                    "enabled": True,
                    "provider": "Foundry Responses API (Web IQ)",
                    "model": s.gpt_deployment,
                    "reasoning_effort": s.web_search_reasoning_effort,
                    "max_allowed_domains": s.web_search_max_allowed_domains,
                    "active_allowed_domains_count": len(trusted_domains),
                    "facet_sweep_cooldown_hours": s.facet_sweep_cooldown_hours,
                    "last_sweep_web_search_requests": (
                        system_health.last_sweep_web_search_requests
                    ),
                    "total_web_search_requests_7d": (
                        system_health.total_web_search_requests_7d
                    ),
                },
                "foundry_iq": iq_health,
                "foundry_tracing": get_tracing_status().model_dump(mode="json"),
                "hosted_agents": {
                    "news_scout": s.hosted_news_scout,
                    "trusted_site_scout": s.hosted_trusted_site_scout,
                    "research_author": s.hosted_research_author,
                    "feedback_provider": s.hosted_feedback_provider,
                    "podcast_producer": s.hosted_podcast_producer_name,
                    "action_agent": s.hosted_action_agent,
                },
            },
            "schedules": {
                "news_scout": {
                    "cron": "*/5 * * * *",
                    "timezone": "UTC",
                    "label": (
                        "Every 5 min via Foundry Routine outside-in-news-scout-routine "
                        "(max 1 due goal facet/run, 24h facet cooldown across "
                        "allowed_domains + open companion search)"
                    ),
                },
                "research_author": {
                    "cron": "*/5 * * * *",
                    "timezone": "UTC",
                    "label": (
                        "Every 5 min via Foundry Routine outside-in-research-author-routine "
                        "(offline clustering per sweep or drafting max 1 unit/run "
                        "via Storage + Foundry IQ Research KB)"
                    ),
                },
                "trusted_site_scout": {
                    "cron": "*/5 * * * *",
                    "timezone": "UTC",
                    "label": (
                        "Every 5 min via Foundry Routine outside-in-trusted-site-scout-routine "
                        "(max 1 companion/outbound candidate domain/run with "
                        "Decision-1.1 quality vetting, 24h cooldown)"
                    ),
                },
                "podcast_producer": {
                    "cron": "0 8 * * 0",
                    "timezone": "UTC",
                    "label": (
                        "Weekly Sun 08:00 UTC via Foundry Routine "
                        "outside-in-podcast-producer-routine "
                        "(re-rank week's developments to top 7 + citation-validated "
                        "Trends to Watch)"
                    ),
                },
                "action_agent": {
                    "cron": "*/5 * * * *",
                    "timezone": "UTC",
                    "label": (
                        "Every 5 min via Foundry Routine outside-in-action-agent-routine "
                        "(offline persona review & real M365 artifact drafting, "
                        "max 1 persona/source pair/run)"
                    ),
                },
                "feedback_provider": {
                    "cron": "event-driven",
                    "timezone": "UTC",
                    "label": "Event-driven (owner UI feedback submissions)",
                },
            },
            "foundry_iq_health": iq_health,
            "system_health": system_health.model_dump(mode="json"),
            "unacknowledged_notifications": system_health.unacknowledged_notifications,
            "counts": {
                "articles": len(all_articles),
                "developments": total_developments,
                "evidence": system_health.evidence_count,
                "trusted_sites": sum(
                    1 for item in all_sites if item.status == "trusted"
                ),
                "suggested_sites": sum(
                    1 for item in all_sites if item.status == "suggested"
                ),
                "excluded_sites": sum(
                    1 for item in all_sites if item.status == "excluded"
                ),
                "unreachable_alerts": len(alerts),
                "feedback_items": len(all_feedback),
                "workflow_runs": len(all_runs),
                "podcasts": len(all_podcasts),
                "top_story_stock": len(top_story_stock.entries),
                "actions_draft_ready": system_health.actions_draft_ready,
                "actions_approved": system_health.actions_approved,
                "action_reviews_quarantined": system_health.action_reviews_quarantined,
            },
        }

    application.include_router(actions.personas_router)
    application.include_router(actions.router)
    application.include_router(articles.router)
    application.include_router(articles.developments_router)
    application.include_router(feedback.router)
    application.include_router(sites.router)
    application.include_router(goals.router)
    application.include_router(podcasts.router)
    application.include_router(notifications.router)
    application.include_router(workflows.router)

    return application


app = create_app()
