"""Tests for Foundry Hosted Agent packaging (`hosted/build_hosted_packages.py`) and invocation dispatch."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from test_doubles import make_decision_client, make_test_llm, make_test_tts_client, seed_test_corpus

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.hosted_entrypoint import dispatch_invocation
from outside_in_agents.helpers.storage import LocalFileStorageRepository


def _load_packager():
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "hosted" / "build_hosted_packages.py"
    spec = importlib.util.spec_from_file_location("build_hosted_packages", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, repo_root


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
    }
    for wf in manifests:
        assert (dist_dir / wf / "main.py").is_file()
        assert (dist_dir / wf / "requirements.txt").is_file()
        assert (dist_dir / wf / "manifest.json").is_file()
        assert (dist_dir / wf / "outside_in_agents" / "eval.py").is_file()
        assert (dist_dir / wf / "outside_in_agents" / "helpers" / "hosted_entrypoint.py").is_file()
        assert (dist_dir / wf / "outside_in_agents" / "helpers" / "job_runner.py").is_file()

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


def test_create_hosted_app_wires_invocations_server(monkeypatch: pytest.MonkeyPatch) -> None:
    from outside_in_agents.helpers.hosted_entrypoint import create_hosted_app

    app = create_hosted_app("research_author", enable_observability=False)
    assert app is not None
    spec = app.get_openapi_spec()
    assert "/invocations" in spec["paths"]

    # Respects OUTSIDE_IN_ENABLE_TRACING=false without invoking SDK observability.
    monkeypatch.setenv("OUTSIDE_IN_ENABLE_TRACING", "false")
    disabled_app = create_hosted_app("research_author", enable_observability=True)
    assert disabled_app is not None

    # When OUTSIDE_IN_ENABLE_TRACING=true, InvocationAgentServerHost passes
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
    enabled_app = create_hosted_app("research_author", enable_observability=True)
    assert enabled_app is not None
    assert len(called) == 1
    assert called[0]["enable_sensitive_data"] is True
    assert "InstrumentationKey=00000000" in str(called[0]["connection_string"])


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
