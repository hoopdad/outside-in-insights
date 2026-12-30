"""Unit tests for Microsoft Foundry Tracing (`helpers/observability.py`) and GenAI spans."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
from test_doubles import (
    make_decision_client,
    make_responses_web_search_payload,
    make_test_llm,
    make_test_web_search_client,
)

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import FacetCooldownRecord
from outside_in_agents.helpers.observability import (
    configure_airgapped_azure_monitor_env,
    configure_foundry_tracing,
    get_tracing_status,
    reset_tracing_state_for_tests,
    resolve_appinsights_connection_string,
    set_span_attributes,
    shutdown_foundry_tracing,
    start_workflow_span,
)
from outside_in_agents.helpers.storage import LocalFileStorageRepository, facet_key_for
from outside_in_agents.news_scout_workflow import run_news_scout
from outside_in_agents.research_author import run_research_author

_SYNTHETIC_CONN_STR = "InstrumentationKey=synthetic-test-ikey;IngestionEndpoint=https://example.in.applicationinsights.azure.com/"


@pytest.fixture(autouse=True)
def _clean_tracing_state() -> Any:
    reset_tracing_state_for_tests()
    yield
    reset_tracing_state_for_tests()


def _flush_spans() -> None:
    provider = trace.get_tracer_provider()
    flush = getattr(provider, "force_flush", None)
    if callable(flush):
        flush(timeout_millis=5000)


# ---------------------------------------------------------------------------
# Settings.from_env() tracing defaults and overrides
# ---------------------------------------------------------------------------


def test_settings_from_env_tracing_defaults_and_precedence() -> None:
    # 1. Local env without Foundry project endpoint -> tracing stays OFF by default.
    local_cfg = Settings.from_env({})
    assert local_cfg.enable_tracing is False
    assert local_cfg.enable_tracing_content is True
    assert local_cfg.otel_service_name == "outside-in-api"
    assert local_cfg.applicationinsights_connection_string == ""

    # 2. Foundry project endpoint present -> tracing automatically ON by default.
    foundry_cfg = Settings.from_env(
        {
            "OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT": (
                "https://example-foundry.services.ai.azure.com/api/projects/example-project"
            ),
            "OTEL_SERVICE_NAME": "outside-in-custom",
            "APPLICATIONINSIGHTS_CONNECTION_STRING": _SYNTHETIC_CONN_STR,
        }
    )
    assert foundry_cfg.enable_tracing is True
    assert foundry_cfg.enable_tracing_content is True
    assert foundry_cfg.otel_service_name == "outside-in-custom"
    assert foundry_cfg.applicationinsights_connection_string == _SYNTHETIC_CONN_STR
    # Connection string is hidden from repr()
    assert "InstrumentationKey" not in repr(foundry_cfg)

    # 3. Explicit OUTSIDE_IN_ENABLE_TRACING=false overrides Foundry default.
    opt_out = Settings.from_env(
        {
            "OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT": (
                "https://example-foundry.services.ai.azure.com/api/projects/example-project"
            ),
            "OUTSIDE_IN_ENABLE_TRACING": "false",
        }
    )
    assert opt_out.enable_tracing is False

    # 4. OTEL_SDK_DISABLED=true overrides everything (including OUTSIDE_IN_ENABLE_TRACING=true).
    sdk_disabled = Settings.from_env(
        {
            "OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT": (
                "https://example-foundry.services.ai.azure.com/api/projects/example-project"
            ),
            "OUTSIDE_IN_ENABLE_TRACING": "true",
            "OTEL_SDK_DISABLED": "true",
        }
    )
    assert sdk_disabled.enable_tracing is False

    # 5. ENABLE_INSTRUMENTATION=true enables tracing locally when OUTSIDE_IN_ENABLE_TRACING unset.
    instr_enabled = Settings.from_env({"ENABLE_INSTRUMENTATION": "true"})
    assert instr_enabled.enable_tracing is True

    # 6. Content capture fallback chain: OUTSIDE_IN_ENABLE_TRACING_CONTENT -> ENABLE_SENSITIVE_DATA -> OTEL_*
    assert Settings.from_env({"OUTSIDE_IN_ENABLE_TRACING_CONTENT": "false"}).enable_tracing_content is False
    assert Settings.from_env({"ENABLE_SENSITIVE_DATA": "0"}).enable_tracing_content is False
    assert (
        Settings.from_env(
            {"OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "false"}
        ).enable_tracing_content
        is False
    )


# ---------------------------------------------------------------------------
# App Insights connection string resolution (env + Foundry project auto-discovery)
# ---------------------------------------------------------------------------


def test_resolve_appinsights_connection_string_env_and_foundry_discovery() -> None:
    # 1. Explicit env connection string wins without HTTP calls.
    cfg_env = Settings(
        enable_tracing=True,
        applicationinsights_connection_string=_SYNTHETIC_CONN_STR,
        foundry_project_endpoint="https://example-foundry.services.ai.azure.com/api/projects/demo",
    )
    conn, source = resolve_appinsights_connection_string(cfg_env)
    assert conn == _SYNTHETIC_CONN_STR
    assert source == "env"

    # 2. Foundry project auto-discovery picks isDefault=True connection & extracts credentials.key.
    seen_requests: list[tuple[str, str, str | None]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((request.method, str(request.url), request.headers.get("authorization")))
        if request.method == "GET" and request.url.path.endswith("/connections"):
            assert request.url.params.get("api-version") == "2025-11-15-preview"
            assert request.url.params.get("connectionType") == "AppInsights"
            return httpx.Response(
                200,
                json={
                    "value": [
                        {"name": "default-openai", "type": "AzureOpenAI", "isDefault": True},
                        {"name": "secondary-ai", "type": "AppInsights", "isDefault": False},
                        {"name": "primary/ai", "type": "AppInsights", "isDefault": True},
                    ]
                },
            )
        if request.method == "POST" and request.url.raw_path.decode().split("?")[0].endswith(
            "/connections/primary%2Fai/getConnectionWithCredentials"
        ):
            assert request.url.params.get("api-version") == "2025-11-15-preview"
            return httpx.Response(
                200,
                json={"name": "primary/ai", "credentials": {"key": _SYNTHETIC_CONN_STR}},
            )
        return httpx.Response(404, json={"error": "not found"})

    cfg_foundry = Settings(
        enable_tracing=True,
        foundry_project_endpoint="https://example-foundry.services.ai.azure.com/api/projects/demo",
    )
    with httpx.Client(transport=httpx.MockTransport(_handler)) as mock_http:
        conn2, source2 = resolve_appinsights_connection_string(
            cfg_foundry,
            http_client=mock_http,
            token="synthetic-bearer-token",
        )
    assert conn2 == _SYNTHETIC_CONN_STR
    assert source2 == "foundry_project_connection"
    assert len(seen_requests) == 2
    assert seen_requests[0][2] == "Bearer synthetic-bearer-token"

    # 3. Fallback to properties.credentials.key when top-level credentials is absent.
    def _nested_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"value": [{"name": "nested-ai"}]})
        return httpx.Response(
            200,
            json={"properties": {"credentials": {"key": _SYNTHETIC_CONN_STR}}},
        )

    with httpx.Client(transport=httpx.MockTransport(_nested_handler)) as mock_http:
        conn3, source3 = resolve_appinsights_connection_string(
            cfg_foundry,
            http_client=mock_http,
            token="synthetic-bearer-token",
        )
    assert conn3 == _SYNTHETIC_CONN_STR
    assert source3 == "foundry_project_connection"

    # 4. Empty endpoint + empty env -> (None, "none").
    conn4, source4 = resolve_appinsights_connection_string(Settings(enable_tracing=True))
    assert conn4 is None
    assert source4 == "none"


# ---------------------------------------------------------------------------
# Graceful degradation & zero secret leakage in TracingStatus
# ---------------------------------------------------------------------------


def test_configure_foundry_tracing_degrades_gracefully_and_never_leaks_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Disabled when enable_tracing=False.
    disabled_status = configure_foundry_tracing(Settings(enable_tracing=False), force=True)
    assert disabled_status.enabled is False
    assert disabled_status.configured is False
    assert disabled_status.status == "disabled"
    assert disabled_status.source == "none"

    # 2. Missing connection string -> degraded, no crash.
    missing_status = configure_foundry_tracing(
        Settings(enable_tracing=True, otel_service_name="outside-in-test"),
        force=True,
    )
    assert missing_status.enabled is True
    assert missing_status.configured is False
    assert missing_status.status == "degraded"
    assert missing_status.source == "none"
    assert missing_status.service_name == "outside-in-test"

    # 3. Exception containing a secret during resolution -> degraded, NO secret in status JSON.
    def _boom(_settings: Settings) -> tuple[str | None, str]:
        raise RuntimeError(f"discovery failed for {_SYNTHETIC_CONN_STR}")

    monkeypatch.setattr(
        "outside_in_agents.helpers.observability.resolve_appinsights_connection_string",
        _boom,
    )
    err_status = configure_foundry_tracing(
        Settings(enable_tracing=True, foundry_project_endpoint="https://example.invalid/proj"),
        force=True,
    )
    assert err_status.status == "degraded"
    assert err_status.configured is False
    serialized = json.dumps(err_status.model_dump(mode="json"))
    assert "InstrumentationKey" not in serialized
    assert "synthetic-test-ikey" not in serialized
    assert get_tracing_status().status == "degraded"


# ---------------------------------------------------------------------------
# Real InMemorySpanExporter GenAI span tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_workflow_web_search_and_decision_emit_genai_spans(
    test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    exporter = InMemorySpanExporter()
    tracing_cfg = Settings(
        storage_mode="local",
        local_data_dir=test_settings.local_data_dir,
        foundry_openai_endpoint=test_settings.foundry_openai_endpoint,
        foundry_services_endpoint=test_settings.foundry_services_endpoint,
        enable_tracing=True,
        enable_tracing_content=True,
        otel_service_name="outside-in-test-suite",
    )
    status = configure_foundry_tracing(tracing_cfg, force=True, exporters=[exporter])
    assert status.status == "active"
    assert status.configured is True
    assert status.source == "custom_exporters"
    assert "InstrumentationKey" not in json.dumps(status.model_dump(mode="json"))

    payload = make_responses_web_search_payload(
        output_text=(
            "- NAIC updated guidance.\n"
            "```json\n"
            + json.dumps(
                {
                    "evidence": [
                        {
                            "claim": "NAIC updated model governance guidance.",
                            "quote": "Updated governance expectations take effect this quarter.",
                            "url": "https://content.naic.org/newsroom/update",
                            "title": "NAIC Update",
                            "reported_published_at": "2026-12-10",
                            "development_hint": "NAIC governance update",
                        }
                    ]
                }
            )
            + "\n```"
        ),
        url_citations=[{"url": "https://content.naic.org/newsroom/update", "title": "NAIC Update"}],
        consulted_sources=["https://content.naic.org/newsroom/update"],
        num_requests=3,
        input_tokens=420,
        output_tokens=150,
    )
    ws_client, _fake = make_test_web_search_client(tracing_cfg, responses=[payload])
    decision = make_decision_client(tracing_cfg, always_pass=True)

    with start_workflow_span("news_scout", **{"outside_in.run_id": "run-test-1"}) as wf_span:
        sweep = await ws_client.sweep_facet(
            facet="AI underwriting governance",
            owner_context="Insurance Executive",
            language="en",
            trusted_domains=["content.naic.org"],
            domain_to_site_id={"content.naic.org": "site-naic"},
            window_start=datetime.now(UTC) - timedelta(hours=26),
            sweep_run_id="sweep-test-1",
        )
        assert len(sweep.evidence) == 1

        breadth, novelty, importance = await decision.score_importance(
            title="NAIC Governance Update",
            two_sentences="Sentence one. Sentence two.",
            two_paragraphs="Para one.\n\nPara two.",
            industry_focus="Insurance",
            goals=["AI underwriting governance"],
        )
        assert importance > 0

        await decision.ask_choices(
            state={"candidate_output": {"title": "NAIC Governance Update"}},
            questions={
                "format_match": {
                    "type": "choice",
                    "instructions": "Format ok?",
                    "criteria": {"yes": "yes", "no": "no"},
                }
            },
        )
        set_span_attributes(
            wf_span,
            {
                "outside_in.status": "succeeded",
                "outside_in.artifacts_created": 1,
                "outside_in.secret_guard": _SYNTHETIC_CONN_STR,
            },
        )

    await decision.close()
    _flush_spans()
    spans = exporter.get_finished_spans()
    spans_by_name = {s.name: s for s in spans}

    # 1. Workflow invoke_agent span
    assert "invoke_agent outside-in-news-scout" in spans_by_name
    wf_finished = spans_by_name["invoke_agent outside-in-news-scout"]
    wf_attrs = dict(wf_finished.attributes or {})
    assert wf_attrs["gen_ai.operation.name"] == "invoke_agent"
    assert wf_attrs["gen_ai.agent.name"] == "outside-in-news-scout"
    assert wf_attrs["gen_ai.system"] == "az.ai.foundry"
    assert wf_attrs["outside_in.workflow"] == "news_scout"
    assert wf_attrs["outside_in.run_id"] == "run-test-1"
    assert wf_attrs["outside_in.status"] == "succeeded"
    # Secret redaction guard prevents InstrumentationKey in attributes
    assert wf_attrs["outside_in.secret_guard"] == "[REDACTED]"

    # 2. WebSearchClient GenAI span
    ws_spans = [s for s in spans if s.name == f"chat {tracing_cfg.gpt_deployment}"]
    assert len(ws_spans) == 1
    ws_attrs = dict(ws_spans[0].attributes or {})
    assert ws_attrs["gen_ai.operation.name"] == "chat"
    assert ws_attrs["gen_ai.system"] == "az.ai.openai"
    assert ws_attrs["gen_ai.request.model"] == tracing_cfg.gpt_deployment
    assert ws_attrs["gen_ai.usage.input_tokens"] == 420
    assert ws_attrs["gen_ai.usage.output_tokens"] == 150
    assert ws_attrs["outside_in.web_search.num_requests"] == 3
    assert ws_attrs["outside_in.web_search.allowed_domains_count"] == 1
    assert ws_attrs["outside_in.web_search.consulted_sources_count"] == 1
    assert ws_attrs["outside_in.web_search.citations_count"] == 1
    assert ws_attrs["outside_in.facet"] == "AI underwriting governance"
    # Parented under the workflow span
    assert ws_spans[0].parent is not None
    assert ws_spans[0].parent.span_id == wf_finished.context.span_id

    # 3. SystemOneDecisionClient GenAI spans (score_importance + ask_choices)
    dec_spans = [s for s in spans if s.name == f"chat {tracing_cfg.decision_model_name}"]
    assert len(dec_spans) == 2
    ops = {dict(s.attributes or {}).get("outside_in_decision_op") for s in dec_spans}
    assert ops == {"score_importance", "ask_choices"}
    for dec_span in dec_spans:
        dec_attrs = dict(dec_span.attributes or {})
        assert dec_attrs["gen_ai.operation.name"] == "chat"
        assert dec_attrs["gen_ai.system"] == "az.ai.foundry"
        assert dec_attrs["gen_ai.request.model"] == tracing_cfg.decision_model_name
        assert dec_attrs["gen_ai.usage.input_tokens"] == 128
        assert dec_attrs["gen_ai.usage.output_tokens"] == 4
        assert dec_span.parent is not None
        assert dec_span.parent.span_id == wf_finished.context.span_id

    # 4. Exception propagation marks span ERROR without leaking InstrumentationKey or duplicating events
    exporter.clear()
    with pytest.raises(RuntimeError, match="InstrumentationKey="), start_workflow_span("research_author"):
        raise RuntimeError(f"failed with {_SYNTHETIC_CONN_STR}")
    _flush_spans()
    err_spans = exporter.get_finished_spans()
    assert len(err_spans) == 1
    assert err_spans[0].status.status_code == StatusCode.ERROR
    assert "InstrumentationKey" not in (err_spans[0].status.description or "")
    assert "synthetic-test-ikey" not in (err_spans[0].status.description or "")
    assert len(err_spans[0].events) == 1
    event_attrs = dict(err_spans[0].events[0].attributes or {})
    assert event_attrs.get("exception.type") == "RuntimeError"
    assert event_attrs.get("exception.message") == "[REDACTED]"

    # 5. OTEL_SERVICE_NAME overrides empty/stale environment values cleanly
    monkeypatch.setenv("OTEL_SERVICE_NAME", "")
    exporter2 = InMemorySpanExporter()
    reconfig_cfg = Settings(
        storage_mode="local",
        local_data_dir=test_settings.local_data_dir,
        enable_tracing=True,
        enable_tracing_content=False,
        otel_service_name="outside-in-override",
    )
    reconfig_status = configure_foundry_tracing(reconfig_cfg, force=True, exporters=[exporter2])
    assert reconfig_status.service_name == "outside-in-override"
    assert trace.get_tracer_provider().resource.attributes.get("service.name") == "outside-in-override"

    shutdown_foundry_tracing()
    assert get_tracing_status().status == "disabled"


# ---------------------------------------------------------------------------
# Idle workflow ticks MUST NOT emit noisy workflow spans
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_idle_news_scout_and_research_author_ticks_emit_zero_workflow_spans(
    work_dir: Path,
) -> None:
    exporter = InMemorySpanExporter()
    settings = Settings(
        storage_mode="local",
        local_data_dir=str(work_dir),
        foundry_openai_endpoint="https://example-foundry.openai.azure.com",
        foundry_services_endpoint="https://example-foundry.services.ai.azure.com",
        enable_tracing=True,
        enable_tracing_content=False,
    )
    configure_foundry_tracing(settings, force=True, exporters=[exporter])

    storage = LocalFileStorageRepository(work_dir, settings=settings)
    await storage.ensure_seeded()
    now_dt = datetime.now(UTC)

    # Mark every goal facet as recently swept so news_scout is idle.
    goals = await storage.get_goals()
    for facet in goals.goals:
        await storage.record_facet_sweep_cooldown(
            FacetCooldownRecord(
                facet=facet,
                facet_key=facet_key_for(facet),
                last_swept_at=now_dt,
                last_sweep_run_id="sweep-recent",
                last_evidence_count=0,
                last_web_search_requests=1,
            )
        )

    llm, _ = make_test_llm(settings)
    decision = make_decision_client(settings, always_pass=True)
    ws_client, _ = make_test_web_search_client(settings)

    idle_news = await run_news_scout(
        settings,
        storage,
        llm=llm,
        decision_client=decision,
        web_search_client=ws_client,
        now=now_dt,
    )
    assert idle_news.details.get("idle") is True

    idle_research = await run_research_author(
        settings,
        storage,
        llm=llm,
        decision_client=decision,
        now=now_dt,
    )
    assert idle_research.details.get("idle") is True

    _flush_spans()
    workflow_spans = [
        s for s in exporter.get_finished_spans() if s.name.startswith("invoke_agent outside-in-")
    ]
    assert workflow_spans == []

    # Verify non-idle news_scout run DOES emit an invoke_agent workflow span.
    active_news = await run_news_scout(
        settings,
        storage,
        facets=[goals.goals[0]],
        force=True,
        llm=llm,
        decision_client=decision,
        web_search_client=ws_client,
        now=now_dt,
    )
    assert active_news.details.get("idle") is False

    _flush_spans()
    active_workflow_spans = [
        s for s in exporter.get_finished_spans() if s.name == "invoke_agent outside-in-news-scout"
    ]
    assert len(active_workflow_spans) == 1
    assert dict(active_workflow_spans[0].attributes or {}).get("outside_in.run_id") == active_news.id

    await decision.close()
    await storage.close()


# ---------------------------------------------------------------------------
# Air-gapped AMPLS Azure Monitor exporter hygiene (Statsbeat & OneSettings)
# ---------------------------------------------------------------------------


def test_configure_airgapped_azure_monitor_env_disables_statsbeat_and_controlplane(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from azure.monitor.opentelemetry.exporter._configuration import _state as config_state
    from azure.monitor.opentelemetry.exporter.statsbeat import _state as statsbeat_state

    # Prime monkeypatch so teardown removes env vars created by os.environ.setdefault.
    for var in ("APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL", "APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED"):
        monkeypatch.setenv(var, "")
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(config_state, "_configuration_manager", None)

    # 1. When allow_direct_internet=True, env vars are left untouched.
    configure_airgapped_azure_monitor_env(Settings(allow_direct_internet=True))
    assert "APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL" not in os.environ
    assert "APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED" not in os.environ
    assert statsbeat_state.is_statsbeat_enabled() is True

    # 2. When allow_direct_internet=False, both internal endpoints are disabled.
    configure_airgapped_azure_monitor_env(Settings(allow_direct_internet=False))
    assert os.environ["APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL"] == "true"
    assert os.environ["APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED"] == "true"
    assert statsbeat_state.is_statsbeat_enabled() is False
    assert config_state.get_configuration_manager() is None

    # 3. Explicit operator overrides are respected via setdefault.
    monkeypatch.setenv("APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL", "false")
    monkeypatch.setenv("APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED", "false")
    configure_airgapped_azure_monitor_env(Settings(allow_direct_internet=False))
    assert os.environ["APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL"] == "false"
    assert os.environ["APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED"] == "false"
    assert statsbeat_state.is_statsbeat_enabled() is True


def test_configure_foundry_tracing_applies_airgapped_env_before_exporters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import azure.monitor.opentelemetry.exporter as azmon_exporter
    from azure.monitor.opentelemetry.exporter._configuration import _state as config_state
    from azure.monitor.opentelemetry.exporter.statsbeat import _state as statsbeat_state

    # Prime monkeypatch so teardown removes env vars created by os.environ.setdefault.
    for var in ("APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL", "APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED"):
        monkeypatch.setenv(var, "")
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(config_state, "_configuration_manager", None)

    # Disabled tracing does not mutate exporter env vars.
    disabled = configure_foundry_tracing(
        Settings(enable_tracing=False, allow_direct_internet=False),
        force=True,
    )
    assert disabled.status == "disabled"
    assert "APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL" not in os.environ
    assert "APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED" not in os.environ

    observed: list[dict[str, Any]] = []

    def _make_fake_exporter(kind: str) -> Any:
        def _factory(**kwargs: Any) -> object:
            observed.append(
                {
                    "kind": kind,
                    "disable_offline_storage": kwargs.get("disable_offline_storage"),
                    "statsbeat_env": os.environ.get("APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL"),
                    "controlplane_env": os.environ.get("APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED"),
                    "statsbeat_enabled": statsbeat_state.is_statsbeat_enabled(),
                    "config_manager": config_state.get_configuration_manager(),
                }
            )
            return object()

        return _factory

    monkeypatch.setattr(azmon_exporter, "AzureMonitorTraceExporter", _make_fake_exporter("trace"))
    monkeypatch.setattr(azmon_exporter, "AzureMonitorLogExporter", _make_fake_exporter("log"))
    monkeypatch.setattr(azmon_exporter, "AzureMonitorMetricExporter", _make_fake_exporter("metric"))
    monkeypatch.setattr(
        "agent_framework.observability.configure_otel_providers",
        lambda **_kwargs: None,
    )

    status = configure_foundry_tracing(
        Settings(
            enable_tracing=True,
            allow_direct_internet=False,
            applicationinsights_connection_string=_SYNTHETIC_CONN_STR,
            otel_service_name="outside-in-airgapped-test",
        ),
        force=True,
    )
    assert status.status == "active"
    assert status.configured is True
    assert status.source == "env"
    assert [entry["kind"] for entry in observed] == ["trace", "log", "metric"]
    for entry in observed:
        assert entry["disable_offline_storage"] is True
        assert entry["statsbeat_env"] == "true"
        assert entry["controlplane_env"] == "true"
        assert entry["statsbeat_enabled"] is False
        assert entry["config_manager"] is None


def test_hosted_azure_yaml_template_disables_statsbeat_and_controlplane_on_all_six_agents() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    template_path = repo_root / "hosted" / "azure.yaml.template"
    lines = template_path.read_text(encoding="utf-8").splitlines()

    service_envs: dict[str, dict[str, str]] = {}
    in_services = False
    current_service: str | None = None
    in_env = False
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            in_services = stripped == "services:"
            current_service = None
            in_env = False
            continue
        if not in_services:
            continue
        if indent == 2 and stripped.endswith(":"):
            current_service = stripped[:-1]
            service_envs[current_service] = {}
            in_env = False
        elif indent == 4 and current_service is not None:
            in_env = stripped == "env:"
        elif indent == 6 and current_service is not None and in_env and ":" in stripped:
            key, val = stripped.split(":", 1)
            service_envs[current_service][key.strip()] = val.strip()

    expected_agents = (
        "outside-in-news-scout",
        "outside-in-trusted-site-scout",
        "outside-in-research-author",
        "outside-in-feedback-provider",
        "outside-in-podcast-producer",
        "outside-in-action-agent",
    )
    for agent_name in expected_agents:
        assert agent_name in service_envs, f"Missing Hosted Agent {agent_name} in azure.yaml.template"
        env_block = service_envs[agent_name]
        assert env_block.get("APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL") == (
            "${APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL:-true}"
        ), f"{agent_name} missing APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL default"
        assert env_block.get("APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED") == (
            "${APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED:-true}"
        ), f"{agent_name} missing APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED default"
