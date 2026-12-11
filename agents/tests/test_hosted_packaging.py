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


def test_create_hosted_app_wires_invocations_server() -> None:
    from outside_in_agents.helpers.hosted_entrypoint import create_hosted_app

    app = create_hosted_app("research_author", enable_observability=False)
    assert app is not None
    spec = app.get_openapi_spec()
    assert "/invocations" in spec["paths"]
