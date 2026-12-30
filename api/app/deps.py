"""Application dependency container, workflow dispatcher, and shared helpers."""

from __future__ import annotations

import inspect
import logging
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import Depends, Request
from outside_in_agents.action_agent_workflow import run_action_agent
from outside_in_agents.feedback_provider import run_feedback_provider
from outside_in_agents.helpers.citation_validator import normalize_domain_name
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.foundry_tts import FoundryTTSClient
from outside_in_agents.helpers.models import (
    FeedbackRecord,
    FeedbackRequest,
    SiteRecord,
    UnreachableAlert,
    WorkflowRun,
)
from outside_in_agents.helpers.storage import (
    StorageRepository,
    create_storage_repository,
)
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.helpers.web_search_client import WebSearchClient
from outside_in_agents.news_scout_workflow import run_news_scout
from outside_in_agents.podcast_producer import run_podcast_producer
from outside_in_agents.research_author import run_research_author
from outside_in_agents.trusted_site_scout_workflow import run_trusted_site_scout

from .hosted_client import HostedAgentClient, HostedAgentError

logger = logging.getLogger(__name__)

CANONICAL_WORKFLOWS: tuple[str, ...] = (
    "news_scout",
    "trusted_site_scout",
    "research_author",
    "feedback_provider",
    "podcast_producer",
    "action_agent",
)


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format with trailing Z."""
    return utc_now().isoformat().replace("+00:00", "Z")


def compute_unreachable_alerts(
    sites: list[SiteRecord],
    pause_days: int = 3,
) -> list[UnreachableAlert]:
    """Return unacknowledged unreachable alerts for non-excluded sites."""
    threshold = max(1, int(pause_days))
    alerts: list[UnreachableAlert] = []
    for site in sites:
        if site.status == "excluded" or site.alert_acknowledged:
            continue
        if site.consecutive_error_days >= threshold or site.paused:
            alerts.append(
                UnreachableAlert(
                    site_id=site.id,
                    site_name=site.name,
                    url=site.url,
                    consecutive_error_days=max(1, site.consecutive_error_days),
                    last_error=site.last_error,
                    paused=site.paused or site.consecutive_error_days >= threshold,
                    first_failed_at=site.first_failed_at,
                    last_attempted_at=site.last_attempted_at,
                )
            )
    alerts.sort(key=lambda item: (-item.consecutive_error_days, item.site_name.lower()))
    return alerts


def compute_domain_lists(sites: list[SiteRecord]) -> tuple[list[str], list[str]]:
    """Compute sorted deduplicated normalized (allowed_domains, excluded_domains) from site records."""
    excluded = sorted(
        {
            norm
            for s in sites
            if s.status == "excluded"
            and (norm := normalize_domain_name(s.domain or s.url))
        }
    )
    excluded_set = set(excluded)
    allowed = sorted(
        {
            norm
            for s in sites
            if s.status == "trusted"
            and s.in_web_iq
            and (norm := normalize_domain_name(s.domain or s.url))
            and norm not in excluded_set
        }
    )
    return allowed, excluded


def build_allowed_domains_status(
    trusted_domains: list[str],
    excluded_domains: list[str],
    *,
    last_synced_at: str | None = None,
    message: str = "Trusted sites updated for Foundry web_search allowed_domains.",
) -> dict[str, Any]:
    """Build the clean allowed_domains status payload for Foundry Responses API web_search."""
    return {
        "mode": "allowed_domains",
        "synced": True,
        "active_domains_count": len(trusted_domains),
        "active_domains": list(trusted_domains),
        "allowed_domains": list(trusted_domains),
        "excluded_domains_count": len(excluded_domains),
        "blocked_domains": list(excluded_domains),
        "last_synced_at": last_synced_at,
        "message": message,
        "detail": message,
    }


class WorkflowDispatcher:
    """Dispatches workflows to Foundry Hosted Agents or in-process MAF execution."""

    def __init__(
        self,
        settings: Settings,
        storage: StorageRepository,
        foundry_iq: FoundryIQClient,
        hosted_client: HostedAgentClient,
        *,
        web_search_client: WebSearchClient | None = None,
        llm: FoundryLLMClient | None = None,
        decision_client: SystemOneDecisionClient | None = None,
        tts_client: FoundryTTSClient | None = None,
    ) -> None:
        self._settings = settings
        self._storage = storage
        self._foundry_iq = foundry_iq
        self._hosted_client = hosted_client
        self._web_search_client = web_search_client
        self._llm = llm
        self._decision_client = decision_client
        self._tts_client = tts_client

    def _resolve_hosted_agent_name(self, workflow_name: str) -> str:
        helper = getattr(self._settings, "hosted_agent_name", None)
        if callable(helper):
            return str(helper(workflow_name))
        mapping = {
            "news_scout": self._settings.hosted_news_scout,
            "trusted_site_scout": self._settings.hosted_trusted_site_scout,
            "research_author": self._settings.hosted_research_author,
            "feedback_provider": self._settings.hosted_feedback_provider,
            "podcast_producer": self._settings.hosted_podcast_producer_name,
            "action_agent": self._settings.hosted_action_agent,
        }
        return mapping[workflow_name]

    @staticmethod
    def _normalize_workflow_run(
        workflow_name: str, data: dict[str, Any], started_at: str
    ) -> WorkflowRun:
        candidate = (
            data.get("workflow_run")
            if isinstance(data.get("workflow_run"), dict)
            else data.get("run")
            if isinstance(data.get("run"), dict)
            else data
        )
        if isinstance(candidate, dict) and {
            "id",
            "workflow",
            "status",
            "summary",
        }.issubset(candidate.keys()):
            return WorkflowRun.model_validate(candidate)
        completed_at = utc_now_iso()
        extra_details = (
            dict(candidate["details"])
            if isinstance(candidate.get("details"), dict)
            else {}
        )
        extra_details.setdefault("backend", "hosted")
        extra_details.setdefault("response_keys", sorted(data.keys()))
        return WorkflowRun(
            id=str(candidate.get("id") or f"run-{uuid.uuid4().hex[:12]}"),
            workflow=workflow_name,
            status="succeeded",
            started_at=str(candidate.get("started_at") or started_at),
            completed_at=str(candidate.get("completed_at") or completed_at),
            revisions=int(candidate.get("revisions") or 0),
            evaluation=candidate.get("evaluation"),
            summary=str(
                candidate.get("summary")
                or f"Hosted workflow '{workflow_name}' completed."
            ),
            artifacts_created=int(candidate.get("artifacts_created") or 0),
            details=extra_details,
        )

    @staticmethod
    def _apply_max_items_kwarg(
        fn: Any,
        kwargs: dict[str, Any],
        max_items: int | None,
    ) -> dict[str, Any]:
        if max_items is None:
            return kwargs
        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError):
            return kwargs
        for candidate in ("max_items", "max_candidates", "max_articles_per_run"):
            if candidate in params:
                kwargs[candidate] = max_items
                break
        return kwargs

    @staticmethod
    def _apply_optional_kwarg(
        fn: Any,
        kwargs: dict[str, Any],
        name: str,
        value: Any,
    ) -> dict[str, Any]:
        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError):
            return kwargs
        has_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
        if name in params or has_var_kw:
            kwargs[name] = value
        return kwargs

    async def run_workflow(
        self,
        workflow_name: str,
        *,
        site_ids: list[str] | None = None,
        facets: list[str] | None = None,
        force: bool = False,
        feedback_request: FeedbackRequest | None = None,
        max_items: int | None = None,
        persona_id: str | None = None,
        source_type: str | None = None,
        source_id: str | None = None,
    ) -> WorkflowRun:
        if workflow_name not in CANONICAL_WORKFLOWS:
            raise ValueError(f"Unknown workflow: {workflow_name}")

        if workflow_name == "feedback_provider":
            if feedback_request is None:
                raise ValueError(
                    "feedback_provider workflow requires a FeedbackRequest"
                )
            _record, run = await self.run_feedback_provider(feedback_request)
            return run

        if self._settings.workflow_backend == "hosted":
            return await self._run_hosted_workflow(
                workflow_name,
                site_ids=site_ids,
                facets=facets,
                force=force,
                max_items=max_items,
                persona_id=persona_id,
                source_type=source_type,
                source_id=source_id,
            )

        if workflow_name == "news_scout":
            kwargs: dict[str, Any] = {
                "site_ids": site_ids,
                "foundry_iq": self._foundry_iq,
                "llm": self._llm,
                "decision_client": self._decision_client,
            }
            self._apply_max_items_kwarg(run_news_scout, kwargs, max_items)
            self._apply_optional_kwarg(
                run_news_scout, kwargs, "web_search_client", self._web_search_client
            )
            self._apply_optional_kwarg(run_news_scout, kwargs, "facets", facets)
            self._apply_optional_kwarg(run_news_scout, kwargs, "force", force)
            return await run_news_scout(self._settings, self._storage, **kwargs)
        if workflow_name == "trusted_site_scout":
            kwargs = {
                "foundry_iq": self._foundry_iq,
                "llm": self._llm,
                "decision_client": self._decision_client,
            }
            self._apply_max_items_kwarg(run_trusted_site_scout, kwargs, max_items)
            self._apply_optional_kwarg(
                run_trusted_site_scout,
                kwargs,
                "web_search_client",
                self._web_search_client,
            )
            self._apply_optional_kwarg(run_trusted_site_scout, kwargs, "force", force)
            return await run_trusted_site_scout(self._settings, self._storage, **kwargs)
        if workflow_name == "podcast_producer":
            kwargs = {
                "llm": self._llm,
                "decision_client": self._decision_client,
                "tts_client": self._tts_client,
            }
            self._apply_max_items_kwarg(run_podcast_producer, kwargs, max_items)
            self._apply_optional_kwarg(run_podcast_producer, kwargs, "force", force)
            return await run_podcast_producer(self._settings, self._storage, **kwargs)
        if workflow_name == "action_agent":
            # Action Agent is strictly offline: never pass web_search_client.
            return await run_action_agent(
                self._settings,
                self._storage,
                persona_id=persona_id,
                source_type=source_type,
                source_id=source_id,
                force=force,
                max_items=max_items,
                llm=self._llm,
                decision_client=self._decision_client,
            )
        # Research Author is strictly offline: never pass web_search_client.
        kwargs = {
            "foundry_iq": self._foundry_iq,
            "llm": self._llm,
            "decision_client": self._decision_client,
        }
        self._apply_max_items_kwarg(run_research_author, kwargs, max_items)
        return await run_research_author(self._settings, self._storage, **kwargs)

    async def _run_hosted_workflow(
        self,
        workflow_name: str,
        *,
        site_ids: list[str] | None = None,
        facets: list[str] | None = None,
        force: bool = False,
        max_items: int | None = None,
        persona_id: str | None = None,
        source_type: str | None = None,
        source_id: str | None = None,
    ) -> WorkflowRun:
        started_at = utc_now_iso()
        agent_name = self._resolve_hosted_agent_name(workflow_name)
        payload: dict[str, Any] = {"workflow": workflow_name}
        if site_ids:
            payload["site_ids"] = site_ids
        if facets:
            payload["facets"] = facets
        if force:
            payload["force"] = True
        if max_items is not None:
            payload["max_items"] = max_items
        if persona_id:
            payload["persona_id"] = persona_id
        if source_type:
            payload["source_type"] = source_type
        if source_id:
            payload["source_id"] = source_id
        try:
            response = await self._hosted_client.invoke(agent_name, payload)
            run = self._normalize_workflow_run(workflow_name, response, started_at)
        except HostedAgentError as exc:
            logger.warning("Hosted workflow '%s' failed: %s", workflow_name, exc.code)
            run = WorkflowRun(
                id=f"run-{uuid.uuid4().hex[:12]}",
                workflow=workflow_name,
                status="failed",
                started_at=started_at,
                completed_at=utc_now_iso(),
                revisions=0,
                evaluation=None,
                summary=str(exc),
                artifacts_created=0,
                details={
                    "backend": "hosted",
                    "error_code": exc.code,
                    "status_code": exc.status_code,
                },
            )
            await self._storage.save_workflow_run(run)
            return run

        details = run.details or {}
        is_noop = bool(
            details.get("idle")
            or details.get("skipped")
            or details.get("nothing_to_do")
        )
        if not is_noop:
            already_persisted = False
            get_run = getattr(self._storage, "get_workflow_run", None)
            if callable(get_run):
                already_persisted = (await get_run(run.id)) is not None
            else:
                safe_run_id = "".join(
                    ch if ch.isalnum() or ch in ("-", "_", ".") else "_"
                    for ch in run.id.strip()
                )
                if safe_run_id and safe_run_id not in {".", ".."}:
                    try:
                        already_persisted = (
                            await self._storage.read_artifact(
                                f"workflows/{safe_run_id}.json"
                            )
                            is not None
                        )
                    except ValueError:
                        already_persisted = False
            if not already_persisted:
                await self._storage.save_workflow_run(run)
        return run

    async def run_feedback_provider(
        self,
        feedback_request: FeedbackRequest,
    ) -> tuple[FeedbackRecord, WorkflowRun]:
        if self._settings.workflow_backend == "hosted":
            return await self._run_hosted_feedback(feedback_request)

        return await run_feedback_provider(
            self._settings,
            self._storage,
            feedback_request,
            llm=self._llm,
            decision_client=self._decision_client,
        )

    async def _run_hosted_feedback(
        self,
        feedback_request: FeedbackRequest,
    ) -> tuple[FeedbackRecord, WorkflowRun]:
        started_at = utc_now_iso()
        agent_name = self._resolve_hosted_agent_name("feedback_provider")
        payload = {
            "workflow": "feedback_provider",
            "feedback": feedback_request.model_dump(mode="json"),
        }
        try:
            response = await self._hosted_client.invoke(agent_name, payload)
        except HostedAgentError as exc:
            now = utc_now_iso()
            record = FeedbackRecord(
                id=f"fb-{uuid.uuid4().hex[:12]}",
                message=feedback_request.message,
                target_type=feedback_request.target_type,
                target_id=feedback_request.target_id,
                target_label=feedback_request.target_label,
                included=False,
                status="error",
                routed_agents=[],
                assessment_paragraph=(
                    "The Feedback Provider hosted agent could not be reached right now, so no "
                    "addendum rules were modified. Your existing agent instructions remain unchanged."
                ),
                addendum_summary=None,
                error_message=str(exc),
                evaluation=None,
                created_at=now,
            )
            run = WorkflowRun(
                id=f"run-{uuid.uuid4().hex[:12]}",
                workflow="feedback_provider",
                status="failed",
                started_at=started_at,
                completed_at=now,
                revisions=0,
                evaluation=None,
                summary=str(exc),
                artifacts_created=0,
                details={
                    "backend": "hosted",
                    "error_code": exc.code,
                    "status_code": exc.status_code,
                },
            )
            await self._storage.save_feedback(record)
            await self._storage.save_workflow_run(run)
            return record, run

        fb_payload = (
            response.get("feedback_record") or response.get("feedback") or response
        )
        if isinstance(fb_payload, dict) and {
            "id",
            "included",
            "status",
            "assessment_paragraph",
        }.issubset(fb_payload.keys()):
            record = FeedbackRecord.model_validate(fb_payload)
        else:
            record = FeedbackRecord(
                id=f"fb-{uuid.uuid4().hex[:12]}",
                message=feedback_request.message,
                target_type=feedback_request.target_type,
                target_id=feedback_request.target_id,
                target_label=feedback_request.target_label,
                included=bool(response.get("included", True)),
                status="included" if response.get("included", True) else "error",
                routed_agents=list(response.get("routed_agents") or []),
                assessment_paragraph=str(
                    response.get("assessment_paragraph")
                    or "Feedback was processed by the hosted Feedback Provider workflow."
                ),
                addendum_summary=response.get("addendum_summary"),
                error_message=response.get("error_message"),
                evaluation=response.get("evaluation"),
                created_at=utc_now_iso(),
            )
        run = self._normalize_workflow_run("feedback_provider", response, started_at)
        return record, run


class AppContainer:
    """Lifecycle-managed application container stored on ``app.state.container``."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        storage: StorageRepository | None = None,
        foundry_iq: FoundryIQClient | None = None,
        web_search_client: WebSearchClient | None = None,
        hosted_client: HostedAgentClient | None = None,
        llm: FoundryLLMClient | None = None,
        decision_client: SystemOneDecisionClient | None = None,
        tts_client: FoundryTTSClient | None = None,
    ) -> None:
        if settings is None:
            try:
                from pathlib import Path

                from dotenv import load_dotenv

                for candidate in (
                    Path.cwd() / ".env",
                    Path(__file__).resolve().parents[2] / ".env",
                ):
                    if candidate.is_file():
                        load_dotenv(candidate, override=False)
                        break
            except Exception as exc:  # noqa: BLE001 — optional dotenv convenience
                logger.debug("Skipping .env preload: %s", exc)
        self.settings = settings or Settings.from_env()
        self.storage = storage or create_storage_repository(self.settings)
        self.foundry_iq = foundry_iq or FoundryIQClient(self.settings, self.storage)
        self.web_search_client = web_search_client or WebSearchClient(self.settings)
        self.hosted_client = hosted_client or HostedAgentClient(self.settings)
        self._owns_llm = llm is None
        self._owns_decision = decision_client is None
        self._owns_tts = tts_client is None
        self.llm = llm
        self.decision_client = decision_client
        self.tts_client = tts_client
        self._last_captured_user: tuple[str, str] | None = None
        self.dispatcher = WorkflowDispatcher(
            self.settings,
            self.storage,
            self.foundry_iq,
            self.hosted_client,
            web_search_client=self.web_search_client,
            llm=self.llm,
            decision_client=self.decision_client,
            tts_client=self.tts_client,
        )
        initial_sync = build_allowed_domains_status(
            [],
            [],
            last_synced_at=None,
            message="Ready to apply active trusted domains for Foundry web_search allowed_domains.",
        )
        self.last_allowed_domains_sync: dict[str, Any] = dict(initial_sync)
        self.last_web_iq_sync: dict[str, Any] = dict(initial_sync)

    async def startup(self) -> None:
        self.settings.validate_live_llm_config()
        await self.storage.ensure_seeded()
        sites = await self.storage.list_sites()
        trusted_domains, excluded_domains = compute_domain_lists(sites)
        status = build_allowed_domains_status(
            trusted_domains,
            excluded_domains,
            last_synced_at=utc_now_iso(),
            message="Trusted sites loaded for Foundry web_search allowed_domains.",
        )
        self.last_allowed_domains_sync = dict(status)
        self.last_web_iq_sync = dict(status)

    async def shutdown(self) -> None:
        await self.hosted_client.close()
        close_web_search = getattr(self.web_search_client, "close", None)
        if callable(close_web_search):
            await close_web_search()
        if not self._owns_llm and self.llm is not None:
            await self.llm.close()
        if not self._owns_decision and self.decision_client is not None:
            await self.decision_client.close()
        if not self._owns_tts and self.tts_client is not None:
            await self.tts_client.close()
        close_iq = getattr(self.foundry_iq, "close", None)
        if callable(close_iq):
            await close_iq()
        close_storage = getattr(self.storage, "close", None)
        if callable(close_storage):
            await close_storage()

    async def run_workflow(
        self,
        workflow_name: str,
        *,
        site_ids: list[str] | None = None,
        facets: list[str] | None = None,
        force: bool = False,
        feedback_request: FeedbackRequest | None = None,
        max_items: int | None = None,
        persona_id: str | None = None,
        source_type: str | None = None,
        source_id: str | None = None,
    ) -> WorkflowRun:
        """Dispatch a workflow run through the configured local or hosted backend."""
        return await self.dispatcher.run_workflow(
            workflow_name,
            site_ids=site_ids,
            facets=facets,
            force=force,
            feedback_request=feedback_request,
            max_items=max_items,
            persona_id=persona_id,
            source_type=source_type,
            source_id=source_id,
        )

    async def sync_web_iq_for_sites(
        self, sites: list[SiteRecord]
    ) -> tuple[bool, dict[str, Any]]:
        """Recompute active Foundry web_search allowed_domains from trusted sites (no network call)."""
        trusted_domains, excluded_domains = compute_domain_lists(sites)
        status = build_allowed_domains_status(
            trusted_domains,
            excluded_domains,
            last_synced_at=utc_now_iso(),
            message="Trusted sites updated for Foundry web_search allowed_domains.",
        )
        self.last_allowed_domains_sync = dict(status)
        self.last_web_iq_sync = dict(status)
        return True, dict(status)

    async def check_foundry_iq_health(self) -> dict[str, Any]:
        """Report offline Foundry IQ Research Author KB / Blob KS health only."""
        configured = bool((self.settings.search_endpoint or "").strip())
        health_fn = getattr(self.foundry_iq, "health_check", None)
        if callable(health_fn):
            try:
                res = await health_fn()
                if isinstance(res, dict):
                    status_val = str(res.get("status") or "ready")
                    research_kb = str(
                        res.get("research_kb") or self.settings.foundry_iq_research_kb
                    )
                    blob_ks = str(
                        res.get("blob_ks") or self.settings.foundry_iq_blob_ks
                    )
                    mode = str(
                        res.get("mode")
                        or ("azure_foundry_iq" if configured else "local_registry")
                    )
                    healthy = status_val in {"healthy", "ready", "ok", "configured"}
                    cleaned: dict[str, Any] = {
                        "status": status_val,
                        "healthy": healthy,
                        "mode": mode,
                        "configured": bool(res.get("configured", configured)),
                        "research_kb": research_kb,
                        "blob_ks": blob_ks,
                        "scope": "offline_research_author",
                        "detail": str(
                            res.get("detail")
                            or (
                                f"Offline Research Author KB '{research_kb}' "
                                f"(blob source '{blob_ks}') status: {status_val}."
                            )
                        ),
                    }
                    if "http_status" in res:
                        cleaned["http_status"] = res["http_status"]
                    if "error" in res:
                        cleaned["error"] = res["error"]
                    return cleaned
            except Exception as exc:  # noqa: BLE001 — degrade gracefully in /api/status
                logger.warning(
                    "Foundry IQ health_check failed (%s)", type(exc).__name__
                )
                return {
                    "status": "degraded",
                    "healthy": False,
                    "mode": "azure_foundry_iq" if configured else "local_registry",
                    "configured": configured,
                    "research_kb": self.settings.foundry_iq_research_kb,
                    "blob_ks": self.settings.foundry_iq_blob_ks,
                    "scope": "offline_research_author",
                    "detail": "Offline Research Author Foundry IQ health check failed.",
                }
        return {
            "status": "configured" if configured else "ready",
            "healthy": True,
            "mode": "azure_foundry_iq" if configured else "local_registry",
            "configured": configured,
            "research_kb": self.settings.foundry_iq_research_kb,
            "blob_ks": self.settings.foundry_iq_blob_ks,
            "scope": "offline_research_author",
            "detail": (
                f"Configured for offline Research Author KB '{self.settings.foundry_iq_research_kb}' "
                f"and blob knowledge source '{self.settings.foundry_iq_blob_ks}'."
                if configured
                else (
                    "OUTSIDE_IN_SEARCH_ENDPOINT is unset; offline Research Author uses "
                    "local storage corpus retrieval."
                )
            ),
        }


def create_container(
    settings: Settings | None = None,
    *,
    storage: StorageRepository | None = None,
    foundry_iq: FoundryIQClient | None = None,
    web_search_client: WebSearchClient | None = None,
    hosted_client: HostedAgentClient | None = None,
    llm: FoundryLLMClient | None = None,
    decision_client: SystemOneDecisionClient | None = None,
    tts_client: FoundryTTSClient | None = None,
) -> AppContainer:
    """Create a configured AppContainer (with optional DI overrides for tests)."""
    return AppContainer(
        settings=settings,
        storage=storage,
        foundry_iq=foundry_iq,
        web_search_client=web_search_client,
        hosted_client=hosted_client,
        llm=llm,
        decision_client=decision_client,
        tts_client=tts_client,
    )


def get_container(request: Request) -> AppContainer:
    """FastAPI dependency returning the initialized AppContainer."""
    return request.app.state.container


ContainerDep = Annotated[AppContainer, Depends(get_container)]
