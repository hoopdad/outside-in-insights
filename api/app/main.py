"""FastAPI entrypoint for outside-in-api."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from outside_in_agents.helpers.config import Settings

from . import APP_VERSION, SERVICE_NAME
from .deps import AppContainer, ContainerDep, compute_unreachable_alerts
from .routers import articles, feedback, goals, sites, workflows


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
        try:
            yield
        finally:
            await app_container.shutdown()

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
    async def security_headers_middleware(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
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
        alerts = compute_unreachable_alerts(all_sites, s.unreachable_pause_days)
        iq_health = await dep.check_foundry_iq_health()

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
                "web_iq_knowledge_source": s.foundry_iq_web_ks,
                "research_knowledge_base": s.foundry_iq_research_kb,
                "hosted_agents": {
                    "news_scout": s.hosted_news_scout,
                    "trusted_site_scout": s.hosted_trusted_site_scout,
                    "research_author": s.hosted_research_author,
                    "feedback_provider": s.hosted_feedback_provider,
                },
            },
            "foundry_iq_health": iq_health,
            "counts": {
                "articles": len(all_articles),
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
            },
        }

    application.include_router(articles.router)
    application.include_router(feedback.router)
    application.include_router(sites.router)
    application.include_router(goals.router)
    application.include_router(workflows.router)

    return application


app = create_app()
