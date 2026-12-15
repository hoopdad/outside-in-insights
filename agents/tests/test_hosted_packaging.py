"""Tests for Foundry Hosted Agent packaging, dual-protocol server, and Routines provisioner."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from test_doubles import make_decision_client, make_test_llm, make_test_tts_client, seed_test_corpus

from outside_in_agents.helpers import hosted_entrypoint
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.hosted_entrypoint import (
    create_hosted_app,
    dispatch_invocation,
    parse_responses_input_payload,
)
from outside_in_agents.helpers.storage import LocalFileStorageRepository


def _load_packager():
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "hosted" / "build_hosted_packages.py"
    spec = importlib.util.spec_from_file_location("build_hosted_packages", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, repo_root


def _load_routines_module():
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "scripts" / "Provision-FoundryRoutines.py"
    spec = importlib.util.spec_from_file_location("provision_foundry_routines", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_hosted_packager_builds_verifies_and_detects_tampering(work_dir: Path) -> None:
    packager, repo_root = _load_packager()
    dist_dir = work_dir / "hosted-dist"

    assert packager.check_packages(repo_root, dist_dir=dist_dir, require_dist=False) == []

    manifests = packager.build_all_packages(repo_root, dist_dir=dist_dir)
    assert set(manifests.keys()) == {
        "news_scout",
        "trusted_site_scout",
        "research_author",
        "feedback_provider",
        "podcast_producer",
        "action_agent",
    }
    for wf, manifest in manifests.items():
        assert (dist_dir / wf / "main.py").is_file()
        req_text = (dist_dir / wf / "requirements.txt").read_text(encoding="utf-8")
        assert "azure-ai-agentserver-core==2.3.0" in req_text
        assert "azure-ai-agentserver-invocations==1.3.0" in req_text
        assert "azure-ai-agentserver-responses==2.4.0" in req_text
        assert "azure-monitor-opentelemetry>=1.8.12" in req_text
        assert manifest["protocols"] == [
            {"protocol": "responses", "version": "2.0.0"},
            {"protocol": "invocations", "version": "2.0.0"},
        ]
        assert (dist_dir / wf / "manifest.json").is_file()
        assert (dist_dir / wf / "outside_in_agents" / "eval.py").is_file()
        assert (dist_dir / wf / "outside_in_agents" / "helpers" / "hosted_entrypoint.py").is_file()

    assert packager.check_packages(repo_root, dist_dir=dist_dir, require_dist=True) == []

    (dist_dir / "research_author" / "main.py").write_text("# tampered\n", encoding="utf-8")
    errors = packager.check_packages(repo_root, dist_dir=dist_dir, require_dist=True)
    assert any("SHA256 mismatch" in err and "research_author" in err for err in errors)


@pytest.mark.asyncio
async def test_hosted_dispatch_invocation_runs_workflows(test_settings: Settings) -> None:
    repo = LocalFileStorageRepository(test_settings.local_data_dir)
    await seed_test_corpus(repo)
    await repo.close()

    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)

    res_research = await dispatch_invocation(
        "research_author", {}, settings=test_settings, llm=llm, decision_client=decision
    )
    assert res_research["workflow"] == "research_author"
    assert res_research["run"]["status"] == "succeeded"
    assert res_research["run"]["artifacts_created"] == 1

    res_fb = await dispatch_invocation(
        "feedback_provider",
        {
            "message": "Highlight parametric trigger basis-risk tradeoffs in catastrophe research.",
            "target_type": "article",
        },
        settings=test_settings,
        llm=llm,
        decision_client=decision,
    )
    assert res_fb["workflow"] == "feedback_provider"
    assert res_fb["feedback"]["included"] is True
    assert res_fb["run"]["status"] == "succeeded"

    tts = make_test_tts_client(test_settings)
    res_pod = await dispatch_invocation(
        "podcast_producer",
        {},
        settings=test_settings,
        llm=llm,
        decision_client=decision,
        tts_client=tts,
    )
    assert res_pod["workflow"] == "podcast_producer"
    assert res_pod["run"]["status"] == "succeeded"
    assert res_pod["run"]["artifacts_created"] == 1
    assert res_pod["run"]["details"]["episode_id"] is not None

    def _hosted_action_draft(_sys: str, bundle: dict[str, Any], _attempt: int) -> dict[str, Any]:
        ctx = bundle["context"]
        ev_id = ctx["valid_evidence_ids"][0]
        return {
            "relevant": True,
            "no_action_rationale": "",
            "used_internet": False,
            "actions": [
                {
                    "action_type": "teams_message",
                    "title": "Teams Update on AI Underwriting Governance Audit Readiness",
                    "rationale": "Prepared draft Teams post awaiting Elena's approval.",
                    "evidence_ids": [ev_id],
                    "payload": {
                        "channel_id": "ch-commercial-sales-desk",
                        "headline": "NAIC AI Governance Update — Renewal Documentation Check",
                        "body_markdown": (
                            "Sharing verified NAIC AI governance bulletin guidance so underwriting "
                            "and commercial account teams stay aligned ahead of Q3 renewals."
                        ),
                        "mentions": ["Owen Grant"],
                    },
                }
            ],
        }

    action_llm, _ = make_test_llm(test_settings, custom_draft_builder=_hosted_action_draft)
    res_action = await dispatch_invocation(
        "action_agent",
        {"persona_id": "commercial_ae", "max_items": 1},
        settings=test_settings,
        llm=action_llm,
        decision_client=decision,
    )
    assert res_action["workflow"] == "action_agent"
    assert res_action["run"]["status"] == "succeeded"
    assert res_action["run"]["artifacts_created"] == 1


def test_create_hosted_app_wires_invocations_server(monkeypatch: pytest.MonkeyPatch) -> None:
    from azure.ai.agentserver.responses import InMemoryResponseProvider

    app = create_hosted_app(
        "research_author",
        enable_observability=False,
        response_store=InMemoryResponseProvider(),
    )
    assert app is not None
    spec = app.get_openapi_spec()
    assert "/invocations" in spec["paths"]
    route_paths = {getattr(route, "path", "") for route in app.routes}
    assert "/invocations" in route_paths
    assert "/responses" in route_paths
    assert "/responses/{response_id}" in route_paths

    # Respects OUTSIDE_IN_ENABLE_TRACING=false without invoking SDK observability.
    monkeypatch.setenv("OUTSIDE_IN_ENABLE_TRACING", "false")
    disabled_app = create_hosted_app(
        "research_author",
        enable_observability=True,
        response_store=InMemoryResponseProvider(),
    )
    assert disabled_app is not None

    # When OUTSIDE_IN_ENABLE_TRACING=true, AgentServerHost passes
    # connection_string, log_level, and enable_sensitive_data kwargs to our callback.
    called: list[dict[str, object]] = []

    def _fake_sdk_obs(
        *,
        connection_string: str | None = None,
        log_level: str | None = None,
        enable_sensitive_data: bool = False,
    ) -> None:
        called.append(
            {
                "connection_string": connection_string,
                "log_level": log_level,
                "enable_sensitive_data": enable_sensitive_data,
            }
        )

    monkeypatch.setenv("OUTSIDE_IN_ENABLE_TRACING", "true")
    monkeypatch.setenv("OUTSIDE_IN_ENABLE_TRACING_CONTENT", "true")
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    monkeypatch.setenv(
        "APPLICATIONINSIGHTS_CONNECTION_STRING",
        "InstrumentationKey=00000000-0000-0000-0000-000000000000;IngestionEndpoint=https://example.invalid/",
    )
    monkeypatch.setattr(
        "azure.ai.agentserver.core._tracing.configure_observability",
        _fake_sdk_obs,
    )
    enabled_app = create_hosted_app(
        "research_author",
        enable_observability=True,
        response_store=InMemoryResponseProvider(),
    )
    assert enabled_app is not None
    assert len(called) == 1
    assert called[0]["enable_sensitive_data"] is True
    assert "InstrumentationKey=00000000" in str(called[0]["connection_string"])


def test_create_hosted_app_disables_airgapped_azure_monitor_before_sdk_observability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from azure.ai.agentserver.responses import InMemoryResponseProvider

    from outside_in_agents.helpers.observability import (
        configure_airgapped_azure_monitor_env as real_configure_airgapped,
    )

    call_order: list[str] = []
    observed_env_at_sdk: list[tuple[str | None, str | None]] = []

    def _spy_airgapped(cfg: Settings) -> None:
        call_order.append("airgapped_env")
        real_configure_airgapped(cfg)

    def _fake_sdk_obs(
        *,
        connection_string: str | None = None,
        log_level: str | None = None,
        enable_sensitive_data: bool = False,
    ) -> None:
        del connection_string, log_level, enable_sensitive_data
        call_order.append("sdk_configure_observability")
        observed_env_at_sdk.append(
            (
                os.environ.get("APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL"),
                os.environ.get("APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED"),
            )
        )

    monkeypatch.setattr(hosted_entrypoint, "configure_airgapped_azure_monitor_env", _spy_airgapped)
    monkeypatch.setattr("azure.ai.agentserver.core._tracing.configure_observability", _fake_sdk_obs)
    monkeypatch.setenv("OUTSIDE_IN_ENABLE_TRACING", "true")
    monkeypatch.setenv("OUTSIDE_IN_ALLOW_DIRECT_INTERNET", "false")
    monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
    for var in ("APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL", "APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED"):
        monkeypatch.setenv(var, "")
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv(
        "APPLICATIONINSIGHTS_CONNECTION_STRING",
        "InstrumentationKey=00000000-0000-0000-0000-000000000000;IngestionEndpoint=https://example.invalid/",
    )

    app = create_hosted_app(
        "news_scout",
        enable_observability=True,
        response_store=InMemoryResponseProvider(),
    )
    assert app is not None
    assert call_order == ["airgapped_env", "airgapped_env", "sdk_configure_observability"]
    assert observed_env_at_sdk == [("true", "true")]

    # When OUTSIDE_IN_ALLOW_DIRECT_INTERNET=true, neither env var is force-set.
    call_order.clear()
    observed_env_at_sdk.clear()
    monkeypatch.setenv("OUTSIDE_IN_ALLOW_DIRECT_INTERNET", "true")
    monkeypatch.delenv("APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL", raising=False)
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED", raising=False)

    app_direct = create_hosted_app(
        "news_scout",
        enable_observability=True,
        response_store=InMemoryResponseProvider(),
    )
    assert app_direct is not None
    assert call_order == ["airgapped_env", "airgapped_env", "sdk_configure_observability"]
    assert observed_env_at_sdk == [(None, None)]


@pytest.mark.asyncio
async def test_hosted_dispatch_invocation_supports_news_scout_facets_and_force(
    test_settings: Settings,
) -> None:
    import json

    from test_doubles import make_responses_web_search_payload, make_test_web_search_client

    payload = make_responses_web_search_payload(
        output_text=(
            "- NAIC updated guidance (https://content.naic.org/newsroom/update).\n"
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
        num_requests=1,
    )
    ws_client, fake_resp = make_test_web_search_client(test_settings, responses=[payload])
    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)

    res = await dispatch_invocation(
        "news_scout",
        {
            "facets": [
                "Track catastrophe loss trends, secondary perils, reinsurance treaty renewals, and parametric risk transfer innovations."
            ],
            "force": True,
            "max_items": 1,
        },
        settings=test_settings,
        llm=llm,
        decision_client=decision,
        web_search_client=ws_client,
    )
    assert res["workflow"] == "news_scout"
    assert res["run"]["status"] == "succeeded"
    assert res["run"]["artifacts_created"] == 1
    assert res["run"]["details"]["facet"].startswith("Track catastrophe loss trends")
    assert len(fake_resp.calls) == 2  # 1 facet sweep + 1 open companion search


def test_parse_responses_input_payload_handles_json_empty_and_plain_text() -> None:
    assert parse_responses_input_payload("news_scout", "") == {}
    assert parse_responses_input_payload("news_scout", "   ") == {}
    assert parse_responses_input_payload("news_scout", '{"max_items": 1}') == {"max_items": 1}
    assert parse_responses_input_payload("podcast_producer", "{}") == {}
    assert parse_responses_input_payload("news_scout", "run now") == {"input": "run now"}
    assert parse_responses_input_payload("news_scout", "[1, 2]") == {"input": [1, 2]}
    assert parse_responses_input_payload("feedback_provider", "Focus on reinsurers.") == {
        "message": "Focus on reinsurers."
    }
    assert parse_responses_input_payload("feedback_provider", '"Quoted note"') == {"message": '"Quoted note"'}


@pytest.mark.asyncio
async def test_dual_protocol_responses_background_is_non_blocking_and_invocations_compatible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from azure.ai.agentserver.responses import InMemoryResponseProvider

    release_workflow = asyncio.Event()
    observed_calls: list[tuple[str, dict[str, Any]]] = []

    async def _slow_dispatch(
        workflow_name: str,
        payload: dict[str, Any] | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        observed_calls.append((workflow_name, dict(payload or {})))
        if (payload or {}).get("wait_for_gate"):
            await release_workflow.wait()
        return {
            "workflow": workflow_name,
            "run": {"status": "succeeded", "payload": payload or {}},
        }

    monkeypatch.setattr(hosted_entrypoint, "dispatch_invocation", _slow_dispatch)

    app = create_hosted_app(
        "news_scout",
        enable_observability=False,
        response_store=InMemoryResponseProvider(),
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        # 1. Backward-compatible POST /invocations
        inv_resp = await client.post("/invocations", json={"max_items": 1})
        assert inv_resp.status_code == 200
        assert inv_resp.json()["workflow"] == "news_scout"
        assert inv_resp.json()["run"]["payload"] == {"max_items": 1}

        # 2. Non-blocking POST /responses in background=True, store=True mode
        started = time.monotonic()
        bg_resp = await client.post(
            "/responses",
            json={
                "input": json.dumps({"max_items": 1, "wait_for_gate": True}),
                "background": True,
                "store": True,
            },
        )
        elapsed = time.monotonic() - started
        assert bg_resp.status_code == 200
        assert elapsed < 1.0
        bg_body = bg_resp.json()
        assert bg_body["status"] == "in_progress"
        response_id = bg_body["id"]

        # Unblock workflow and poll GET /responses/{id} to completion
        release_workflow.set()
        final_body: dict[str, Any] = {}
        for _ in range(40):
            poll_resp = await client.get(f"/responses/{response_id}")
            assert poll_resp.status_code == 200
            final_body = poll_resp.json()
            if final_body.get("status") == "completed":
                break
            await asyncio.sleep(0.025)

        assert final_body.get("status") == "completed"
        output_text = final_body["output"][0]["content"][0]["text"]
        parsed_result = json.loads(output_text)
        assert parsed_result["workflow"] == "news_scout"
        assert parsed_result["run"]["status"] == "succeeded"
        assert parsed_result["run"]["payload"] == {"max_items": 1, "wait_for_gate": True}

        # 3. Empty string input on POST /responses parses to {}
        empty_resp = await client.post("/responses", json={"input": ""})
        assert empty_resp.status_code == 200
        empty_body = empty_resp.json()
        assert empty_body["status"] == "completed"
        empty_parsed = json.loads(empty_body["output"][0]["content"][0]["text"])
        assert empty_parsed["run"]["payload"] == {}


@pytest.mark.asyncio
async def test_foundry_routines_client_apply_verify_dispatch_and_cron_validation() -> None:
    routines_mod = _load_routines_module()

    # Cron validation rejects < 5 minute intervals and invalid syntax
    for bad_cron in (
        "* * * * *",
        "*/1 * * * *",
        "*/2 * * * *",
        "*/3 * * * *",
        "*/4 * * * *",
        "0,3 * * * *",
        "58,1 * * * *",
        "0 8 * *",
    ):
        with pytest.raises(ValueError):
            routines_mod.validate_cron_expression(bad_cron)

    routines_mod.validate_cron_expression("*/5 * * * *")
    routines_mod.validate_cron_expression("0 8 * * 0")

    stored: dict[str, dict[str, Any]] = {}
    recorded_requests: list[tuple[str, str, dict[str, Any] | None]] = []
    runs_poll_count = 0

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal runs_poll_count
        assert request.headers.get("Authorization") == "Bearer test-foundry-token"
        assert request.url.params.get("api-version") == "v1"
        body = json.loads(request.content.decode("utf-8")) if request.content else None
        recorded_requests.append((request.method, request.url.path, body))

        prefix = "/api/projects/outside-in-insights/routines/"
        if request.method == "PUT" and request.url.path.startswith(prefix):
            name = request.url.path[len(prefix) :]
            assert isinstance(body, dict)
            record = {"name": name, **body, "created_at": 1700000000, "updated_at": 1700000001}
            stored[name] = record
            return httpx.Response(200, json=record)

        if request.method == "GET" and request.url.path.endswith("/runs"):
            runs_poll_count += 1
            phase = "running" if runs_poll_count == 1 else "completed"
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "run-001",
                            "dispatch_id": "disp-001",
                            "phase": phase,
                            "status": "FINISHED" if phase == "completed" else "RUNNING",
                            "response_id": "caresp_001",
                        }
                    ]
                },
            )

        if request.method == "GET" and request.url.path.startswith(prefix):
            name = request.url.path[len(prefix) :]
            if name not in stored:
                return httpx.Response(404, json={"error": {"code": "not_found", "message": "missing"}})
            return httpx.Response(200, json=stored[name])

        if request.method == "POST" and request.url.path.endswith(":dispatch_async"):
            return httpx.Response(
                200,
                json={
                    "dispatch_id": "disp-001",
                    "action_correlation_id": "caresp_001",
                    "task_id": "task-001",
                },
            )

        return httpx.Response(404, json={"error": {"code": "unexpected", "message": request.url.path}})

    async def _fake_token() -> str:
        return "test-foundry-token"

    endpoint = "https://example.services.ai.azure.com/api/projects/outside-in-insights"
    async with routines_mod.FoundryRoutinesClient(
        endpoint,
        transport=httpx.MockTransport(_handler),
        token_provider=_fake_token,
    ) as client:
        # 1. Apply all 5 default routines
        applied = await client.apply_routines(routines_mod.DEFAULT_ROUTINES, enabled=True)
        assert applied["ok"] is True
        assert len(applied["names"]) == 5
        assert set(stored.keys()) == {
            "outside-in-news-scout-routine",
            "outside-in-research-author-routine",
            "outside-in-trusted-site-scout-routine",
            "outside-in-podcast-producer-routine",
            "outside-in-action-agent-routine",
        }
        assert stored["outside-in-action-agent-routine"]["action"] == {
            "type": "invoke_agent_responses_api",
            "agent_name": "outside-in-action-agent",
            "input": '{"max_items": 1}',
        }
        assert stored["outside-in-action-agent-routine"]["triggers"]["schedule"] == {
            "type": "schedule",
            "cron_expression": "*/5 * * * *",
            "time_zone": "UTC",
        }
        assert stored["outside-in-news-scout-routine"]["action"] == {
            "type": "invoke_agent_responses_api",
            "agent_name": "outside-in-news-scout",
            "input": '{"max_items": 1}',
        }
        assert stored["outside-in-podcast-producer-routine"]["triggers"]["schedule"] == {
            "type": "schedule",
            "cron_expression": "0 8 * * 0",
            "time_zone": "UTC",
        }

        # 2. Verify passes with zero drift
        verified = await client.verify_routines(routines_mod.DEFAULT_ROUTINES, expected_enabled=True)
        assert verified["ok"] is True
        assert verified["verified"] is True
        assert verified["drifts"] == []
        assert verified["crons"]["outside-in-news-scout-routine"] == "*/5 * * * *"
        assert verified["action_types"]["outside-in-research-author-routine"] == "invoke_agent_responses_api"

        # 3. Verify detects drift when cron or enabled state changes
        stored["outside-in-research-author-routine"]["triggers"]["schedule"]["cron_expression"] = (
            "*/15 * * * *"
        )
        stored["outside-in-trusted-site-scout-routine"]["enabled"] = False
        drifted = await client.verify_routines(routines_mod.DEFAULT_ROUTINES, expected_enabled=True)
        assert drifted["ok"] is False
        assert drifted["verified"] is False
        assert any("outside-in-research-author-routine" in d and "cron" in d for d in drifted["drifts"])
        assert any("outside-in-trusted-site-scout-routine" in d and "enabled" in d for d in drifted["drifts"])

        # 4. Dispatch async with optional input override and wait for terminal phase
        disp = await client.dispatch_routine(
            "outside-in-news-scout-routine",
            input_override='{"max_items": 1, "force": true}',
        )
        assert disp["dispatch_id"] == "disp-001"
        dispatch_reqs = [r for r in recorded_requests if r[0] == "POST" and r[1].endswith(":dispatch_async")]
        assert len(dispatch_reqs) == 1
        assert dispatch_reqs[0][2] == {
            "payload": {
                "type": "invoke_agent_responses_api",
                "input": '{"max_items": 1, "force": true}',
            }
        }
        run = await client.wait_for_dispatch(
            "outside-in-news-scout-routine",
            "disp-001",
            wait_seconds=5.0,
            poll_interval=0.01,
        )
        assert run is not None
        assert run["phase"] == "completed"
