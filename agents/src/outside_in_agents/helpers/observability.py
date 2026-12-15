"""Microsoft Foundry Tracing (OpenTelemetry -> Azure Monitor / Application Insights).

Configures Microsoft Agent Framework OpenTelemetry providers and provides lightweight
OpenTelemetry GenAI semantic-convention span helpers for workflows, Foundry Responses API
`web_search` sweeps, and Microsoft Decision 1.1 SystemOne calls.

Security invariants:
- NEVER logs, exposes in `TracingStatus`, or records in span attributes any
  `APPLICATIONINSIGHTS_CONNECTION_STRING` or `InstrumentationKey`.
- Tracing misconfiguration or transient App Insights discovery errors ALWAYS degrade
  gracefully (`status="degraded"`) without crashing startup or workflow execution.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from typing import Any, Literal
from urllib.parse import quote

import httpx
from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode
from pydantic import BaseModel

from outside_in_agents.helpers.auth import AI_FOUNDRY_SCOPE, sandbox_ssl_context
from outside_in_agents.helpers.config import Settings

logger = logging.getLogger(__name__)

_TRACER_NAME = "outside_in_agents"
_FOUNDRY_CONNECTIONS_API_VERSION = "2025-11-15-preview"
_MAX_ATTR_STR_LEN = 4000

TracingState = Literal["disabled", "active", "degraded"]
TracingSource = Literal["none", "env", "foundry_project_connection", "custom_exporters"]


class TracingStatus(BaseModel):
    """Sanitized status for Microsoft Foundry Tracing (never holds secrets)."""

    enabled: bool = False
    configured: bool = False
    status: TracingState = "disabled"
    service_name: str = "outside-in-api"
    source: TracingSource = "none"
    capture_content: bool = False
    detail: str = ""


_STATE_LOCK = threading.Lock()
_TRACING_STATUS: TracingStatus | None = None
_CONFIGURED: bool = False


def _is_otel_sdk_disabled() -> bool:
    return os.environ.get("OTEL_SDK_DISABLED", "").strip().lower() in {"true", "1"}


def configure_airgapped_azure_monitor_env(settings: Settings) -> None:
    """Disable Azure Monitor exporter internal Statsbeat and OneSettings in air-gapped subnets.

    When `settings.allow_direct_internet` is False (deny-internet-outbound private subnets using
    AMPLS), `azure-monitor-opentelemetry-exporter` otherwise attempts external DNS lookups to
    Microsoft's EU Statsbeat endpoint (`westeurope-5.in.applicationinsights.azure.com`) and the
    OneSettings control plane (`settings.sdk.monitor.azure.com`). Uses `os.environ.setdefault`
    so explicit operator overrides are always respected.
    """
    if not settings.allow_direct_internet:
        os.environ.setdefault("APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL", "true")
        os.environ.setdefault("APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED", "true")


def _acquire_sync_foundry_token(settings: Settings) -> str:
    """Acquire a synchronous Entra ID bearer token for the Microsoft Foundry project scope."""
    from azure.identity import DefaultAzureCredential, ManagedIdentityCredential

    if settings.auth_mode == "managed-identity":
        cred: Any = (
            ManagedIdentityCredential(client_id=settings.azure_client_id)
            if settings.azure_client_id
            else ManagedIdentityCredential()
        )
    else:
        cred = DefaultAzureCredential(managed_identity_client_id=settings.azure_client_id)
    try:
        return str(cred.get_token(AI_FOUNDRY_SCOPE).token)
    finally:
        if hasattr(cred, "close"):
            cred.close()


def _extract_appinsights_conn_str(payload: dict[str, Any]) -> str:
    creds = payload.get("credentials")
    if isinstance(creds, dict):
        key = str(creds.get("key") or "").strip()
        if key:
            return key
    props = payload.get("properties")
    if isinstance(props, dict):
        prop_creds = props.get("credentials")
        if isinstance(prop_creds, dict):
            key = str(prop_creds.get("key") or "").strip()
            if key:
                return key
    return ""


def _is_appinsights_connection(item: dict[str, Any]) -> bool:
    props = item.get("properties") if isinstance(item.get("properties"), dict) else {}
    raw_type = item.get("type") or item.get("category") or props.get("type") or props.get("category")
    if raw_type is None:
        return True
    return str(raw_type).strip().lower() == "appinsights"


def _pick_default_connection(items: list[Any]) -> dict[str, Any] | None:
    dict_items = [item for item in items if isinstance(item, dict) and _is_appinsights_connection(item)]
    if not dict_items:
        return None
    for item in dict_items:
        if item.get("isDefault") is True:
            return item
        props = item.get("properties")
        if isinstance(props, dict) and props.get("isDefault") is True:
            return item
    return dict_items[0]


def resolve_appinsights_connection_string(
    settings: Settings,
    *,
    http_client: httpx.Client | None = None,
    token: str | None = None,
) -> tuple[str | None, TracingSource]:
    """Resolve Application Insights connection string from env or Foundry project connections."""
    explicit = (settings.applicationinsights_connection_string or "").strip()
    if explicit:
        return explicit, "env"

    project_endpoint = (settings.foundry_project_endpoint or "").strip().rstrip("/")
    if not project_endpoint:
        return None, "none"

    bearer = token if token is not None else _acquire_sync_foundry_token(settings)
    headers = {
        "Authorization": f"Bearer {bearer}",
        "Accept": "application/json",
    }

    owns_client = http_client is None
    client = (
        http_client
        if http_client is not None
        else httpx.Client(
            timeout=15.0,
            trust_env=False,
            verify=sandbox_ssl_context(),
        )
    )
    try:
        list_url = (
            f"{project_endpoint}/connections"
            f"?api-version={_FOUNDRY_CONNECTIONS_API_VERSION}&connectionType=AppInsights"
        )
        list_resp = client.get(list_url, headers=headers)
        list_resp.raise_for_status()
        list_payload = list_resp.json()
        raw_items = list_payload.get("value") if isinstance(list_payload, dict) else None
        if not isinstance(raw_items, list) or not raw_items:
            return None, "none"

        selected = _pick_default_connection(raw_items)
        if selected is None:
            return None, "none"

        conn_name = str(selected.get("name") or "").strip()
        if not conn_name:
            return None, "none"

        encoded_name = quote(conn_name, safe="")
        cred_url = (
            f"{project_endpoint}/connections/{encoded_name}/getConnectionWithCredentials"
            f"?api-version={_FOUNDRY_CONNECTIONS_API_VERSION}"
        )
        cred_resp = client.post(cred_url, headers=headers)
        cred_resp.raise_for_status()
        cred_payload = cred_resp.json()
        if not isinstance(cred_payload, dict):
            return None, "none"

        conn_str = _extract_appinsights_conn_str(cred_payload)
        if conn_str and "InstrumentationKey=" in conn_str:
            return conn_str, "foundry_project_connection"
        return None, "none"
    finally:
        if owns_client:
            client.close()


def _flush_and_shutdown_providers() -> None:
    """Safely flush and shut down active OpenTelemetry trace/metric/log providers."""
    providers: list[Any] = []
    with suppress(Exception):
        providers.append(trace.get_tracer_provider())
    with suppress(Exception):
        from opentelemetry import metrics

        providers.append(metrics.get_meter_provider())
    with suppress(Exception):
        from opentelemetry import _logs

        providers.append(_logs.get_logger_provider())

    for provider in providers:
        if provider is None:
            continue
        flush_fn = getattr(provider, "force_flush", None)
        if callable(flush_fn):
            try:
                flush_fn(timeout_millis=5000)
            except TypeError:
                with suppress(Exception):
                    flush_fn()
            except Exception:  # noqa: BLE001
                pass
        shutdown_fn = getattr(provider, "shutdown", None)
        if callable(shutdown_fn):
            with suppress(Exception):
                shutdown_fn()


def _reset_otel_globals() -> None:
    """Reset OpenTelemetry global provider locks and MAF observability setup flags."""
    with suppress(Exception):
        trace._TRACER_PROVIDER = None  # type: ignore[attr-defined]
        trace._TRACER_PROVIDER_SET_ONCE._done = False  # type: ignore[attr-defined]

    with suppress(Exception):
        from opentelemetry.metrics import _internal as metrics_internal

        metrics_internal._METER_PROVIDER = None  # type: ignore[attr-defined]
        metrics_internal._METER_PROVIDER_SET_ONCE._done = False  # type: ignore[attr-defined]

    with suppress(Exception):
        from opentelemetry._logs import _internal as logs_internal

        logs_internal._LOGGER_PROVIDER = None  # type: ignore[attr-defined]
        logs_internal._LOGGER_PROVIDER_SET_ONCE._done = False  # type: ignore[attr-defined]

    with suppress(Exception):
        from agent_framework import observability as maf_obs

        maf_obs.OBSERVABILITY_SETTINGS._executed_setup = False  # type: ignore[attr-defined]
        maf_obs.OBSERVABILITY_SETTINGS.enable_instrumentation = False
        maf_obs.OBSERVABILITY_SETTINGS.enable_sensitive_data = False
        with suppress(Exception):
            from opentelemetry.sdk._logs import LoggingHandler

            for handler in list(maf_obs.logger.handlers):
                if isinstance(handler, LoggingHandler):
                    maf_obs.logger.removeHandler(handler)


def configure_foundry_tracing(
    settings: Settings,
    *,
    force: bool = False,
    exporters: list[Any] | None = None,
) -> TracingStatus:
    """Configure Microsoft Agent Framework + OpenTelemetry tracing for Microsoft Foundry."""
    global _TRACING_STATUS, _CONFIGURED

    with _STATE_LOCK:
        if _CONFIGURED and _TRACING_STATUS is not None and not force:
            return _TRACING_STATUS

        service_name = (settings.otel_service_name or "outside-in-api").strip() or "outside-in-api"
        if not settings.enable_tracing or _is_otel_sdk_disabled():
            status = TracingStatus(
                enabled=False,
                configured=False,
                status="disabled",
                service_name=service_name,
                source="none",
                capture_content=False,
                detail="Foundry tracing disabled.",
            )
            _TRACING_STATUS = status
            _CONFIGURED = True
            return status

        os.environ["OTEL_SERVICE_NAME"] = service_name
        os.environ["OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"] = (
            "true" if settings.enable_tracing_content else "false"
        )
        configure_airgapped_azure_monitor_env(settings)

        try:
            selected_exporters: list[Any]
            source: TracingSource
            if exporters is not None:
                selected_exporters = list(exporters)
                source = "custom_exporters"
            else:
                conn_str, resolved_source = resolve_appinsights_connection_string(settings)
                if not conn_str:
                    logger.warning(
                        "Foundry tracing enabled, but no Application Insights connection string "
                        "was configured or discovered on the Foundry project."
                    )
                    status = TracingStatus(
                        enabled=True,
                        configured=False,
                        status="degraded",
                        service_name=service_name,
                        source="none",
                        capture_content=settings.enable_tracing_content,
                        detail="No Application Insights connection string configured or found on Foundry project.",
                    )
                    _TRACING_STATUS = status
                    _CONFIGURED = True
                    return status

                from azure.monitor.opentelemetry.exporter import (
                    AzureMonitorLogExporter,
                    AzureMonitorMetricExporter,
                    AzureMonitorTraceExporter,
                )

                selected_exporters = [
                    AzureMonitorTraceExporter(
                        connection_string=conn_str,
                        disable_offline_storage=True,
                    ),
                    AzureMonitorLogExporter(
                        connection_string=conn_str,
                        disable_offline_storage=True,
                    ),
                    AzureMonitorMetricExporter(
                        connection_string=conn_str,
                        disable_offline_storage=True,
                    ),
                ]
                source = resolved_source

            if force:
                _flush_and_shutdown_providers()
                _reset_otel_globals()

            from agent_framework.observability import (
                configure_otel_providers,
                create_metric_views,
            )

            configure_otel_providers(
                enable_sensitive_data=settings.enable_tracing_content,
                exporters=selected_exporters,
                views=create_metric_views(),
            )

            status = TracingStatus(
                enabled=True,
                configured=True,
                status="active",
                service_name=service_name,
                source=source,
                capture_content=settings.enable_tracing_content,
                detail=f"Foundry tracing active via {source}.",
            )
            _TRACING_STATUS = status
            _CONFIGURED = True
            return status
        except Exception as exc:  # noqa: BLE001 — never crash app/workflow startup on tracing errors
            err_type = type(exc).__name__
            logger.warning(
                "Foundry tracing initialization degraded (%s); continuing without tracing export.",
                err_type,
            )
            status = TracingStatus(
                enabled=True,
                configured=False,
                status="degraded",
                service_name=service_name,
                source="none",
                capture_content=settings.enable_tracing_content,
                detail=f"Foundry tracing initialization failed ({err_type}).",
            )
            _TRACING_STATUS = status
            _CONFIGURED = True
            return status


def get_tracing_status() -> TracingStatus:
    """Return the current sanitized Foundry tracing status (never leaks secrets)."""
    with _STATE_LOCK:
        if _TRACING_STATUS is None:
            return TracingStatus()
        return _TRACING_STATUS.model_copy()


def shutdown_foundry_tracing() -> None:
    """Flush and shut down active OpenTelemetry providers and clear cached tracing state."""
    global _TRACING_STATUS, _CONFIGURED

    with _STATE_LOCK:
        _flush_and_shutdown_providers()
        _reset_otel_globals()
        _TRACING_STATUS = None
        _CONFIGURED = False


def reset_tracing_state_for_tests() -> None:
    """Reset module state, OpenTelemetry global providers, and MAF observability flags for tests."""
    shutdown_foundry_tracing()


def _sanitize_attr_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        if "InstrumentationKey=" in value:
            return "[REDACTED]"
        if len(value) > _MAX_ATTR_STR_LEN:
            return value[: _MAX_ATTR_STR_LEN - 3] + "..."
        return value
    if isinstance(value, (list, tuple)):
        items = [_sanitize_attr_value(v) for v in value if v is not None]
        if not items:
            return None
        if all(isinstance(v, str) for v in items):
            return items
        if all(isinstance(v, bool) for v in items):
            return items
        if all(isinstance(v, int) and not isinstance(v, bool) for v in items):
            return items
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in items):
            return [float(v) for v in items]
        return [str(v)[:_MAX_ATTR_STR_LEN] for v in items]
    text = str(value)
    if "InstrumentationKey=" in text:
        return "[REDACTED]"
    return text[:_MAX_ATTR_STR_LEN]


def set_span_attributes(
    span: Any,
    attributes: Mapping[str, Any] | None = None,
    /,
    **kw_attributes: Any,
) -> None:
    """Safely record non-None sanitized attributes on a recording OpenTelemetry span."""
    if span is None or not hasattr(span, "set_attribute"):
        return
    if hasattr(span, "is_recording") and not span.is_recording():
        return

    merged: dict[str, Any] = {}
    if attributes:
        merged.update(attributes)
    if kw_attributes:
        merged.update(kw_attributes)

    for key, raw_value in merged.items():
        if raw_value is None:
            continue
        cleaned = _sanitize_attr_value(raw_value)
        if cleaned is None:
            continue
        try:
            span.set_attribute(str(key), cleaned)
        except Exception:  # noqa: BLE001
            continue


def _record_sanitized_span_error(span: Any, exc: Exception) -> None:
    err_msg = str(exc)
    contains_secret = "InstrumentationKey=" in err_msg
    if contains_secret:
        if hasattr(span, "add_event"):
            span.add_event(
                "exception",
                {
                    "exception.type": type(exc).__name__,
                    "exception.message": "[REDACTED]",
                },
            )
        if hasattr(span, "set_status"):
            span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
    else:
        if hasattr(span, "record_exception"):
            span.record_exception(exc)
        if hasattr(span, "set_status"):
            span.set_status(Status(StatusCode.ERROR, err_msg[:500]))


def _resolve_foundry_project_id() -> str | None:
    """Resolve the Foundry project ARM resource ID from env when available."""
    for key in ("FOUNDRY_PROJECT_ID", "AZURE_AI_PROJECT_ID"):
        val = os.environ.get(key, "").strip()
        if val:
            return val
    acct_id = os.environ.get("OUTSIDE_IN_FOUNDRY_RESOURCE_ID", "").strip().rstrip("/")
    proj_ep = os.environ.get("OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT", "").strip().rstrip("/")
    if acct_id and "/api/projects/" in proj_ep:
        proj_name = proj_ep.rsplit("/api/projects/", 1)[-1].strip("/")
        if proj_name:
            return f"{acct_id}/projects/{proj_name}"
    return None


@contextmanager
def start_workflow_span(workflow_name: str, **attributes: Any) -> Iterator[Any]:
    """Start an OpenTelemetry GenAI `invoke_agent` span recognized by Microsoft Foundry Tracing."""
    tracer = trace.get_tracer(_TRACER_NAME)
    agent_name = f"outside-in-{workflow_name.replace('_', '-')}"
    span_name = f"invoke_agent {agent_name}"
    base_attrs: dict[str, Any] = {
        "gen_ai.operation.name": "invoke_agent",
        "gen_ai.agent.name": agent_name,
        "gen_ai.system": "az.ai.foundry",
        "outside_in.workflow": workflow_name,
    }
    project_id = _resolve_foundry_project_id()
    if project_id:
        base_attrs["microsoft.foundry.project.id"] = project_id
    with tracer.start_as_current_span(
        span_name,
        kind=SpanKind.INTERNAL,
        record_exception=False,
        set_status_on_exception=False,
    ) as span:
        set_span_attributes(span, base_attrs, **attributes)
        try:
            yield span
        except Exception as exc:
            _record_sanitized_span_error(span, exc)
            raise


@contextmanager
def start_genai_span(
    span_name: str,
    *,
    operation_name: str = "chat",
    system: str = "az.ai.openai",
    model: str = "",
    **attributes: Any,
) -> Iterator[Any]:
    """Start an OpenTelemetry GenAI CLIENT span for direct Foundry model/tool calls."""
    tracer = trace.get_tracer(_TRACER_NAME)
    base_attrs: dict[str, Any] = {
        "gen_ai.operation.name": operation_name,
        "gen_ai.system": system,
    }
    if model:
        base_attrs["gen_ai.request.model"] = model
    with tracer.start_as_current_span(
        span_name,
        kind=SpanKind.CLIENT,
        record_exception=False,
        set_status_on_exception=False,
    ) as span:
        set_span_attributes(span, base_attrs, **attributes)
        try:
            yield span
        except Exception as exc:
            _record_sanitized_span_error(span, exc)
            raise
