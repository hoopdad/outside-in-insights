"""Microsoft Foundry Hosted Agent dual-protocol Server entrypoint.

Serves both:
- `POST /invocations` (`invocations` 2.0.0 via `InvocationAgentServerHost`) for
  backward-compatible synchronous dispatch from `outside-in-api` (`HostedAgentClient`).
- `POST /responses` (`responses` 2.0.0 via `ResponsesAgentServerHost`) for Microsoft
  Foundry Routines (`invoke_agent_responses_api`) in non-blocking background mode.

Installed via the `outside-in-agents[hosted]` optional extra and dispatches to the
workflow configured by `OUTSIDE_IN_WORKFLOW`.
"""

from __future__ import annotations

import inspect
import json
import os
from typing import Any

from outside_in_agents.action_agent_workflow import run_action_agent
from outside_in_agents.feedback_provider import run_feedback_provider
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.foundry_tts import FoundryTTSClient
from outside_in_agents.helpers.models import FeedbackRequest
from outside_in_agents.helpers.observability import (
    configure_airgapped_azure_monitor_env,
    configure_foundry_tracing,
    resolve_appinsights_connection_string,
)
from outside_in_agents.helpers.storage import create_storage_repository
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient
from outside_in_agents.helpers.web_search_client import WebSearchClient
from outside_in_agents.news_scout_workflow import run_news_scout
from outside_in_agents.podcast_producer import run_podcast_producer
from outside_in_agents.research_author import run_research_author
from outside_in_agents.trusted_site_scout_workflow import run_trusted_site_scout

VALID_WORKFLOWS: tuple[str, ...] = (
    "news_scout",
    "trusted_site_scout",
    "research_author",
    "feedback_provider",
    "podcast_producer",
    "action_agent",
)


def _parse_optional_max_items(body: dict[str, Any]) -> int | None:
    """Validate and return an optional positive integer `max_items` payload override."""
    raw = body.get("max_items")
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise ValueError(f"max_items must be an integer >= 1 (got {raw!r}).")
    try:
        parsed = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"max_items must be an integer >= 1 (got {raw!r}).") from exc
    if parsed < 1:
        raise ValueError(f"max_items must be an integer >= 1 (got {parsed}).")
    return parsed


def _supports_kwarg(fn: Any, param_name: str) -> bool:
    """Return True if callable `fn` accepts keyword argument `param_name`."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    return param_name in sig.parameters or any(
        param.kind == inspect.Parameter.VAR_KEYWORD for param in sig.parameters.values()
    )


def _parse_optional_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return False


async def dispatch_invocation(
    workflow_name: str,
    payload: dict[str, Any] | None = None,
    *,
    settings: Settings | None = None,
    llm: FoundryLLMClient | None = None,
    decision_client: SystemOneDecisionClient | None = None,
    tts_client: FoundryTTSClient | None = None,
    web_search_client: WebSearchClient | None = None,
) -> dict[str, Any]:
    """Execute one Outside-in Insights MAF workflow from an invocation JSON payload."""
    if workflow_name not in VALID_WORKFLOWS:
        raise ValueError(f"Unsupported workflow {workflow_name!r}; expected one of {VALID_WORKFLOWS}")

    cfg = settings or Settings.from_env()
    body = payload or {}
    max_items = _parse_optional_max_items(body)
    force = _parse_optional_bool(body.get("force"))
    storage = create_storage_repository(cfg)
    try:
        await storage.ensure_seeded()

        if workflow_name == "news_scout":
            raw_site_ids = body.get("site_ids")
            site_ids = [str(s) for s in raw_site_ids] if isinstance(raw_site_ids, list) else None
            raw_facets = body.get("facets")
            facets = (
                [str(f).strip() for f in raw_facets if str(f).strip()]
                if isinstance(raw_facets, list)
                else None
            )
            news_kwargs: dict[str, Any] = {
                "site_ids": site_ids,
                "llm": llm,
                "decision_client": decision_client,
            }
            if max_items is not None and _supports_kwarg(run_news_scout, "max_items"):
                news_kwargs["max_items"] = max_items
            if facets is not None and _supports_kwarg(run_news_scout, "facets"):
                news_kwargs["facets"] = facets
            if force and _supports_kwarg(run_news_scout, "force"):
                news_kwargs["force"] = True
            if web_search_client is not None and _supports_kwarg(run_news_scout, "web_search_client"):
                news_kwargs["web_search_client"] = web_search_client
            run = await run_news_scout(cfg, storage, **news_kwargs)
            return {"workflow": workflow_name, "run": run.model_dump(mode="json")}

        if workflow_name == "trusted_site_scout":
            scout_kwargs: dict[str, Any] = {
                "llm": llm,
                "decision_client": decision_client,
            }
            if max_items is not None and _supports_kwarg(run_trusted_site_scout, "max_items"):
                scout_kwargs["max_items"] = max_items
            if force and _supports_kwarg(run_trusted_site_scout, "force"):
                scout_kwargs["force"] = True
            if web_search_client is not None and _supports_kwarg(run_trusted_site_scout, "web_search_client"):
                scout_kwargs["web_search_client"] = web_search_client
            run = await run_trusted_site_scout(cfg, storage, **scout_kwargs)
            return {"workflow": workflow_name, "run": run.model_dump(mode="json")}

        if workflow_name == "research_author":
            research_kwargs: dict[str, Any] = {
                "llm": llm,
                "decision_client": decision_client,
            }
            if max_items is not None:
                research_kwargs["max_items"] = max_items
            run = await run_research_author(cfg, storage, **research_kwargs)
            return {"workflow": workflow_name, "run": run.model_dump(mode="json")}

        if workflow_name == "podcast_producer":
            pod_kwargs: dict[str, Any] = {
                "llm": llm,
                "decision_client": decision_client,
                "tts_client": tts_client,
            }
            if force and _supports_kwarg(run_podcast_producer, "force"):
                pod_kwargs["force"] = True
            run = await run_podcast_producer(cfg, storage, **pod_kwargs)
            return {"workflow": workflow_name, "run": run.model_dump(mode="json")}

        if workflow_name == "action_agent":
            raw_persona_id = body.get("persona_id")
            persona_id = (
                str(raw_persona_id).strip()
                if isinstance(raw_persona_id, str) and raw_persona_id.strip()
                else None
            )
            raw_source_type = body.get("source_type")
            source_type = (
                str(raw_source_type).strip()
                if isinstance(raw_source_type, str) and raw_source_type.strip()
                else None
            )
            raw_source_id = body.get("source_id")
            source_id = (
                str(raw_source_id).strip()
                if isinstance(raw_source_id, str) and raw_source_id.strip()
                else None
            )
            run = await run_action_agent(
                cfg,
                storage,
                persona_id=persona_id,
                source_type=source_type,
                source_id=source_id,
                force=force,
                max_items=max_items,
                llm=llm,
                decision_client=decision_client,
            )
            return {"workflow": workflow_name, "run": run.model_dump(mode="json")}

        fb_payload = body.get("feedback") if isinstance(body.get("feedback"), dict) else body
        feedback_req = FeedbackRequest.model_validate(fb_payload)
        record, run = await run_feedback_provider(
            cfg, storage, feedback_req, llm=llm, decision_client=decision_client
        )
        return {
            "workflow": workflow_name,
            "feedback": record.model_dump(mode="json"),
            "run": run.model_dump(mode="json"),
        }
    finally:
        await storage.close()


def parse_responses_input_payload(workflow_name: str, raw_text: str) -> dict[str, Any]:
    """Parse Foundry Responses API text input into a workflow invocation payload dict."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return {}
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        if workflow_name == "feedback_provider":
            return {"message": cleaned}
        return {"input": cleaned}
    if isinstance(parsed, dict):
        return parsed
    if workflow_name == "feedback_provider":
        return {"message": cleaned}
    return {"input": parsed}


def create_hosted_app(
    workflow_name: str | None = None,
    *,
    enable_observability: bool = True,
    response_store: Any | None = None,
) -> Any:
    """Create the Foundry Hosted Agent dual-protocol ASGI application."""
    selected = (workflow_name or os.environ.get("OUTSIDE_IN_WORKFLOW", "")).strip()
    if selected not in VALID_WORKFLOWS:
        raise ValueError(f"OUTSIDE_IN_WORKFLOW must be set to one of {VALID_WORKFLOWS}, got {selected!r}")

    try:
        from azure.ai.agentserver.invocations import InvocationAgentServerHost
        from azure.ai.agentserver.responses import (
            ResponsesAgentServerHost,
            ResponsesServerOptions,
            TextResponse,
        )
        from starlette.requests import Request
        from starlette.responses import JSONResponse
    except ImportError as exc:
        raise RuntimeError(
            "Foundry Hosted Agent server dependencies are not installed. "
            "Install `outside-in-agents[hosted]` (azure-ai-agentserver-core==2.3.0, "
            "azure-ai-agentserver-invocations==1.3.0, azure-ai-agentserver-responses==2.4.0)."
        ) from exc

    class DualProtocolHostedAgentHost(InvocationAgentServerHost, ResponsesAgentServerHost):
        pass

    openapi_spec = {
        "openapi": "3.1.0",
        "info": {
            "title": f"Outside-in Insights Hosted Workflow — {selected}",
            "version": "0.1.0",
        },
        "paths": {
            "/invocations": {
                "post": {
                    "summary": f"Invoke the {selected} Microsoft Agent Framework workflow.",
                    "responses": {"200": {"description": "Workflow execution outcome"}},
                }
            }
        },
    }

    otel_disabled = os.environ.get("OTEL_SDK_DISABLED", "").strip().lower() in {"true", "1"}
    # Keep default_fetch_history_count=-1 (0 raises ValueError) and resilient_background=False
    # so Foundry Hosted Agents use FoundryStorageProvider without preview task-runtime prerequisites.
    host_kwargs: dict[str, Any] = {
        "openapi_spec": openapi_spec,
        "options": ResponsesServerOptions(),
    }
    if response_store is not None:
        host_kwargs["store"] = response_store
    if not enable_observability or otel_disabled:
        host_kwargs["configure_observability"] = None
    else:
        cfg = Settings.from_env()
        if not cfg.enable_tracing:
            host_kwargs["configure_observability"] = None
        else:
            configure_airgapped_azure_monitor_env(cfg)
            if not os.environ.get("OTEL_SERVICE_NAME", "").strip():
                cfg.otel_service_name = f"outside-in-{selected.replace('_', '-')}"

            def _configure_hosted_observability(
                *,
                connection_string: str | None = None,
                log_level: str | None = None,
                enable_sensitive_data: bool = False,
                instrumentation_options: dict[str, dict[str, Any]] | None = None,
                **extra_kwargs: Any,
            ) -> None:
                configure_airgapped_azure_monitor_env(cfg)
                capture_content = bool(cfg.enable_tracing_content or enable_sensitive_data)
                os.environ["OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"] = (
                    "true" if capture_content else "false"
                )
                conn_str = (connection_string or "").strip() or None
                if not conn_str:
                    try:
                        conn_str, _source = resolve_appinsights_connection_string(cfg)
                    except Exception:  # noqa: BLE001 — fall back to host-injected env
                        conn_str = None
                try:
                    from azure.ai.agentserver.core._tracing import (
                        configure_observability as sdk_configure_observability,
                    )

                    obs_kwargs: dict[str, Any] = {
                        "connection_string": conn_str,
                        "log_level": log_level,
                        "enable_sensitive_data": capture_content,
                    }
                    if instrumentation_options is not None and _supports_kwarg(
                        sdk_configure_observability, "instrumentation_options"
                    ):
                        obs_kwargs["instrumentation_options"] = instrumentation_options
                    for key, value in extra_kwargs.items():
                        if _supports_kwarg(sdk_configure_observability, key):
                            obs_kwargs[key] = value

                    # Preserve AgentServerHost's native _FoundryEnrichmentSpanProcessor
                    # (microsoft.foundry.project.id, gen_ai.agent.name/id/version) as the single
                    # OTel provider owner so traces populate Foundry Build -> Agents -> Traces.
                    sdk_configure_observability(**obs_kwargs)
                    from agent_framework.observability import (
                        enable_instrumentation,
                        enable_sensitive_telemetry,
                    )

                    enable_instrumentation(force=True)
                    if capture_content:
                        enable_sensitive_telemetry(force=True)
                except Exception:  # noqa: BLE001 — fall back to standalone exporter setup
                    configure_foundry_tracing(cfg)

            host_kwargs["configure_observability"] = _configure_hosted_observability
    app = DualProtocolHostedAgentHost(**host_kwargs)

    @app.invoke_handler
    async def handle_invocation(request: Request) -> JSONResponse:
        raw_body = await request.body()
        payload: dict[str, Any] = {}
        if raw_body:
            try:
                parsed = json.loads(raw_body.decode("utf-8"))
                payload = parsed if isinstance(parsed, dict) else {"input": parsed}
            except json.JSONDecodeError as exc:
                return JSONResponse(
                    {"error": f"Invalid JSON invocation body: {exc}"},
                    status_code=400,
                )
        try:
            result = await dispatch_invocation(selected, payload)
            return JSONResponse(result, status_code=200)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        except Exception as exc:
            return JSONResponse({"error": str(exc), "workflow": selected}, status_code=500)

    @app.response_handler
    async def handle_response(
        request: Any,
        context: Any,
        cancellation_signal: Any,
    ) -> Any:
        del cancellation_signal

        # Defer workflow execution inside TextResponse's async text callable so
        # response.created is emitted immediately (<100ms), satisfying Foundry
        # Routines' 30s background acceptance timeout for long-running workflows.
        async def _run_deferred() -> str:
            raw_text = (await context.get_input_text() or "").strip()
            payload = parse_responses_input_payload(selected, raw_text)
            request_cfg = Settings.from_env()
            result = await dispatch_invocation(selected, payload, settings=request_cfg)
            return json.dumps(result, ensure_ascii=False)

        return TextResponse(context, request, text=_run_deferred)

    return app


def serve_hosted_workflow(
    workflow_name: str | None = None,
    *,
    host: str = "0.0.0.0",
    port: int | None = None,
) -> None:
    """Start the Foundry Hosted Agent server for the requested workflow."""
    selected = (workflow_name or os.environ.get("OUTSIDE_IN_WORKFLOW", "")).strip()
    app = create_hosted_app(selected)
    resolved_port = port if port is not None else int(os.environ.get("PORT", "8088"))
    app.run(host=host, port=resolved_port)


if __name__ == "__main__":
    serve_hosted_workflow()
