"""Tests for Foundry IQ / Web IQ payloads, SSRF URL guardrails, default seeding, zero-stub layout, and job_runner."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.job_runner import main as job_runner_main
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.helpers.web_crawler import UnsafeUrlError, validate_public_url


@pytest.mark.asyncio
async def test_web_iq_payload_serialization_and_local_sync(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    client = FoundryIQClient(test_settings, storage=seeded_storage)
    try:
        payload = client.build_web_iq_payload(
            allowed_domains=[
                "https://www.iii.org/news",
                "content.naic.org",
                "WWW.III.ORG",
                "blocked-farm.example.com",
            ],
            blocked_domains=["https://blocked-farm.example.com/spam"],
        )
        assert payload["name"] == "outside-in-web-iq"
        assert payload["kind"] == "web"
        domains = payload["webParameters"]["domains"]
        allowed_addrs = [d["address"] for d in domains["allowedDomains"]]
        blocked_addrs = [d["address"] for d in domains["blockedDomains"]]

        assert allowed_addrs == ["content.naic.org", "www.iii.org"]
        assert blocked_addrs == ["blocked-farm.example.com"]
        assert all(d["includeSubpages"] is True for d in domains["allowedDomains"])

        sync_result = await client.sync_web_iq_domains(
            allowed_domains=["www.iii.org", "content.naic.org"],
            blocked_domains=["blocked-farm.example.com"],
        )
        assert sync_result["mode"] == "local_registry"
        assert sync_result["synced"] is True

        health = await client.health_check()
        assert health["status"] == "ready"
        assert health["research_kb"] == "outside-in-research-kb"
    finally:
        await client.close()


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "http://127.0.0.1/admin",
        "http://localhost:8080/health",
        "http://169.254.169.254/metadata/instance",
        "http://10.0.0.5/internal",
        "http://192.168.1.10/router",
        "http://172.16.5.4/private",
        "http://[::1]/loopback",
        "https://service.internal/api",
        "https://user:pass@www.iii.org/secret",
        "file:///etc/passwd",
        "ftp://www.iii.org/pub",
        "https://intranet/dashboard",
    ],
)
def test_ssrf_guard_blocks_private_and_invalid_urls(unsafe_url: str) -> None:
    with pytest.raises(UnsafeUrlError):
        validate_public_url(unsafe_url, resolve_dns=False)


def test_ssrf_guard_allows_clean_public_https_urls() -> None:
    assert (
        validate_public_url("https://www.iii.org/news-and-events", resolve_dns=False)
        == "https://www.iii.org/news-and-events"
    )
    assert (
        validate_public_url("https://content.naic.org/newsroom", resolve_dns=False)
        == "https://content.naic.org/newsroom"
    )


@pytest.mark.asyncio
async def test_ensure_seeded_default_has_zero_demo_content_and_healthy_trusted_sites(
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir)
    try:
        assert await repo.ensure_seeded() is True
        assert await repo.ensure_seeded() is False

        goals = await repo.get_goals()
        assert goals.industry_focus == "Insurance Industry"
        assert len(goals.goals) >= 1
        assert goals.language == "en"

        expected_domains = {
            "www.iii.org",
            "content.naic.org",
            "www.swissre.com",
            "www.munichre.com",
            "www.insurancejournal.com",
            "www.carriermanagement.com",
            "www.artemis.bm",
            "www.fema.gov",
            "www.sec.gov",
            "www.reuters.com",
        }
        all_sites = await repo.list_sites()
        assert {s.domain for s in all_sites} == expected_domains
        for site in all_sites:
            assert site.status == "trusted"
            assert site.in_web_iq is True
            assert site.paused is False
            assert site.health_status == "healthy"
            assert site.auto_approved is True
            if site.domain.endswith(".gov"):
                assert site.auto_approval_rule == "gov_domain"
            else:
                assert site.auto_approval_rule == "curated_trusted"
            assert site.consecutive_error_days == 0
            assert site.last_error is None

        assert await repo.list_articles() == []
        assert await repo.list_sites(status="suggested") == []
        assert await repo.list_sites(status="excluded") == []
        assert await repo.list_unreachable_alerts() == []
        assert await repo.list_crawl_items() == []
        assert await repo.list_feedback() == []
        assert await repo.list_workflow_runs() == []
        all_addendums = await repo.get_all_addendums()
        assert all(len(rules) == 0 for rules in all_addendums.values())
    finally:
        await repo.close()


def test_package_layout_and_zero_stub_runtime_code() -> None:
    pkg_root = Path(__file__).resolve().parents[1] / "src" / "outside_in_agents"
    top_py = sorted(p.name for p in pkg_root.glob("*.py"))
    assert top_py == [
        "__init__.py",
        "eval.py",
        "feedback_provider.py",
        "feedback_provider_agent.py",
        "news_scout_agent.py",
        "news_scout_workflow.py",
        "podcast_producer.py",
        "podcast_producer_agent.py",
        "research_author.py",
        "research_author_agent.py",
        "trusted_site_scout_agent.py",
        "trusted_site_scout_workflow.py",
    ]
    assert not (pkg_root / "workflows").exists()
    assert (pkg_root / "helpers" / "job_runner.py").is_file()

    for py_file in pkg_root.rglob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        assert 'agent_mode == "stub"' not in text
        assert "include_demo_content" not in text
        assert "_STUB_CANDIDATE_PROFILES" not in text


def test_job_runner_cli_success_failures_and_secret_redaction() -> None:
    captured_requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(
            {
                "method": request.method,
                "url": str(request.url),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        if request.url.path == "/api/workflows/news_scout/run":
            return httpx.Response(
                200,
                json={
                    "id": "run-news-123",
                    "workflow": "news_scout",
                    "status": "succeeded",
                    "artifacts_created": 5,
                    "revisions": 0,
                    "summary": "Captured 5 fresh insurance updates.",
                    "evaluation": {"passed": True},
                },
            )
        if request.url.path == "/api/workflows/podcast_producer/run":
            return httpx.Response(
                200,
                json={
                    "id": "run-podcast-789",
                    "workflow": "podcast_producer",
                    "status": "succeeded",
                    "artifacts_created": 1,
                    "revisions": 0,
                    "summary": "Produced weekly podcast episode.",
                    "evaluation": {"passed": True},
                },
            )
        if request.url.path == "/api/workflows/research_author/run":
            return httpx.Response(
                503,
                text="upstream failure Bearer super-secret-jwt-token-999 api_key=leak-me-not",
            )
        if request.url.path == "/api/workflows/trusted_site_scout/run":
            return httpx.Response(
                200,
                json={
                    "id": "run-scout-456",
                    "workflow": "trusted_site_scout",
                    "status": "failed",
                    "artifacts_created": 0,
                    "revisions": 1,
                    "summary": "Workflow failed unexpectedly.",
                },
            )
        raise httpx.ReadTimeout("timed out waiting for API")

    transport = httpx.MockTransport(handler)

    out_buf, err_buf = io.StringIO(), io.StringIO()
    rc = job_runner_main(
        ["--workflow", "news_scout"],
        environ={
            "OUTSIDE_IN_API_BASE_URL": "http://outside-in-api",
            "OUTSIDE_IN_JOB_TIMEOUT_S": "540",
        },
        transport=transport,
        stdout=out_buf,
        stderr=err_buf,
    )
    assert rc == 0
    assert err_buf.getvalue() == ""
    log_lines = [json.loads(line) for line in out_buf.getvalue().strip().splitlines()]
    assert log_lines[0]["event"] == "workflow_trigger_started"
    assert log_lines[0]["timeout_seconds"] == 540.0
    assert log_lines[-1]["event"] == "workflow_completed"
    assert log_lines[-1]["run_id"] == "run-news-123"
    assert log_lines[-1]["artifacts_created"] == 5
    assert captured_requests[0]["url"] == "http://outside-in-api/api/workflows/news_scout/run"

    out_buf, err_buf = io.StringIO(), io.StringIO()
    rc = job_runner_main(
        ["--workflow", "research_author"],
        environ={"OUTSIDE_IN_API_BASE_URL": "http://outside-in-api"},
        transport=transport,
        stdout=out_buf,
        stderr=err_buf,
    )
    assert rc == 1
    err_text = err_buf.getvalue()
    assert "super-secret-jwt-token-999" not in err_text
    assert "leak-me-not" not in err_text
    err_event = json.loads(err_text.strip().splitlines()[-1])
    assert err_event["event"] == "workflow_http_error"
    assert err_event["status_code"] == 503

    out_buf, err_buf = io.StringIO(), io.StringIO()
    rc = job_runner_main(
        ["--workflow", "trusted_site_scout"],
        environ={"OUTSIDE_IN_API_BASE_URL": "http://outside-in-api"},
        transport=transport,
        stdout=out_buf,
        stderr=err_buf,
    )
    assert rc == 1
    assert json.loads(err_buf.getvalue().strip().splitlines()[-1])["event"] == "workflow_failed"

    out_buf, err_buf = io.StringIO(), io.StringIO()
    rc = job_runner_main(
        ["--workflow", "feedback_provider"],
        environ={"OUTSIDE_IN_API_BASE_URL": "http://outside-in-api"},
        transport=transport,
        stdout=out_buf,
        stderr=err_buf,
    )
    assert rc == 1
    assert json.loads(err_buf.getvalue().strip().splitlines()[-1])["event"] == "workflow_request_failed"

    assert (
        job_runner_main(
            ["--workflow", "news_scout"],
            environ={},
            transport=transport,
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 2
    )
    assert (
        job_runner_main(
            ["--workflow", "bogus_workflow"],
            environ={"OUTSIDE_IN_API_BASE_URL": "http://outside-in-api"},
            transport=transport,
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 2
    )
    assert (
        job_runner_main(
            ["--workflow", "news_scout", "--timeout", "900"],
            environ={"OUTSIDE_IN_API_BASE_URL": "http://outside-in-api"},
            transport=transport,
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 2
    )
    assert (
        job_runner_main(
            ["--workflow", "podcast_producer"],
            environ={
                "OUTSIDE_IN_API_BASE_URL": "http://outside-in-api",
                "OUTSIDE_IN_JOB_TIMEOUT_S": "840",
            },
            transport=transport,
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 0
    )
    assert (
        job_runner_main(
            ["--workflow", "podcast_producer", "--timeout", "901"],
            environ={"OUTSIDE_IN_API_BASE_URL": "http://outside-in-api"},
            transport=transport,
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        == 2
    )
