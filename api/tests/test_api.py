"""Comprehensive API tests for outside-in-api."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from app import APP_VERSION, SERVICE_NAME
from app.deps import AppContainer
from app.hosted_client import HostedAgentClient, HostedAgentError
from app.main import create_app
from fastapi.testclient import TestClient
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.storage import LocalFileStorageRepository

_AGENTS_TESTS = Path(__file__).resolve().parents[2] / "agents" / "tests"
if str(_AGENTS_TESTS) not in sys.path:
    sys.path.insert(0, str(_AGENTS_TESTS))

from test_doubles import (
    make_decision_client,
    make_test_llm,
    seed_test_corpus,
)


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    """Provide an isolated FastAPI TestClient using DI test doubles (zero stub runtime mode)."""
    data_dir = tmp_path / "data"
    settings = Settings(
        storage_mode="local",
        local_data_dir=str(data_dir),
        workflow_backend="local",
        auth_mode="local-cli",
        foundry_openai_endpoint="https://example-foundry.openai.azure.com",
        foundry_services_endpoint="https://example-foundry.services.ai.azure.com",
        allow_direct_internet=False,
    )
    storage = LocalFileStorageRepository(data_dir)
    asyncio.run(seed_test_corpus(storage))
    llm, _chat = make_test_llm(settings)
    decision = make_decision_client(settings, always_pass=True)
    container = AppContainer(
        settings=settings,
        storage=storage,
        llm=llm,
        decision_client=decision,
    )
    app = create_app(settings=settings, container=container)
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# System endpoints & security headers
# ---------------------------------------------------------------------------


def test_health_version_and_status(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    assert health.headers["x-content-type-options"] == "nosniff"

    version = client.get("/version")
    assert version.status_code == 200
    assert version.json() == {"service": SERVICE_NAME, "version": APP_VERSION}

    status_res = client.get("/api/status")
    assert status_res.status_code == 200
    assert status_res.headers["cache-control"] == "no-store"
    assert status_res.headers["x-content-type-options"] == "nosniff"
    body = status_res.json()
    assert body["status"] == "ok"
    assert body["service"] == SERVICE_NAME
    assert body["agent_mode"] == "real"
    assert body["storage_mode"] == "local"
    assert body["workflow_backend"] == "local"
    assert "gpt_deployment" in body["models"]
    assert "decision_deployment" in body["models"]
    assert "foundry_iq_health" in body
    assert body["counts"]["articles"] >= 1
    assert body["counts"]["trusted_sites"] >= 1


# ---------------------------------------------------------------------------
# Articles feed, pagination, ordering, search, top story, alerts
# ---------------------------------------------------------------------------


def test_articles_list_pagination_order_search_and_detail(client: TestClient) -> None:
    res = client.get("/api/articles", params={"page": 1, "page_size": 2})
    assert res.status_code == 200
    data = res.json()

    assert data["page"] == 1
    assert data["page_size"] == 2
    assert data["total_items"] >= 2
    assert data["total_pages"] >= 1
    assert data["has_prev"] is False
    assert len(data["items"]) <= 2
    assert data["top_story"] is not None
    assert isinstance(data["unreachable_alerts"], list)

    # Verify reverse chronological ordering across full list
    all_res = client.get("/api/articles", params={"page": 1, "page_size": 50})
    all_items = all_res.json()["items"]
    published_dates = [item["published_at"] for item in all_items]
    assert published_dates == sorted(published_dates, reverse=True)

    # Pagination page 2 when there are > 2 items
    if data["total_items"] > 2:
        assert data["has_next"] is True
        page2 = client.get("/api/articles", params={"page": 2, "page_size": 2})
        assert page2.status_code == 200
        p2_data = page2.json()
        assert p2_data["has_prev"] is True
        assert p2_data["items"][0]["id"] != data["items"][0]["id"]

    # Search by title token (case-insensitive)
    first_article = all_items[0]
    token = next(
        (w for w in first_article["title"].split() if len(w) >= 5),
        first_article["title"][:6],
    )
    search_res = client.get("/api/articles", params={"search": token.upper()})
    assert search_res.status_code == 200
    search_ids = [item["id"] for item in search_res.json()["items"]]
    assert first_article["id"] in search_ids

    # Search miss returns empty list cleanly
    miss_res = client.get(
        "/api/articles", params={"search": "zzzz-nonexistent-query-9999"}
    )
    assert miss_res.status_code == 200
    assert miss_res.json()["items"] == []
    assert miss_res.json()["total_items"] == 0
    assert miss_res.json()["total_pages"] == 0
    assert miss_res.json()["top_story"] is None

    # Article detail and 404
    detail = client.get(f"/api/articles/{first_article['id']}")
    assert detail.status_code == 200
    assert detail.json()["id"] == first_article["id"]
    assert detail.json()["two_pages"]

    missing = client.get("/api/articles/does-not-exist")
    assert missing.status_code == 404


# ---------------------------------------------------------------------------
# Single-turn Feedback submissions & validation
# ---------------------------------------------------------------------------


def test_feedback_article_site_adhoc_and_validation(client: TestClient) -> None:
    articles = client.get("/api/articles").json()["items"]
    sites = client.get("/api/sites").json()["trusted"]

    # 1. Article feedback
    fb_article = client.post(
        "/api/feedback",
        json={
            "message": "Include clearer underwriting loss-ratio metrics in executive summaries.",
            "target_type": "article",
            "target_id": articles[0]["id"],
            "target_label": articles[0]["title"],
        },
    )
    assert fb_article.status_code == 200
    fb_art_body = fb_article.json()
    assert fb_art_body["target_type"] == "article"
    assert fb_art_body["assessment_paragraph"]
    assert isinstance(fb_art_body["routed_agents"], list)

    # 2. Site feedback
    fb_site = client.post(
        "/api/feedback",
        json={
            "message": "Prefer regulatory bulletins and actuarial studies over vendor press releases.",
            "target_type": "site",
            "target_id": sites[0]["id"],
            "target_label": sites[0]["name"],
        },
    )
    assert fb_site.status_code == 200
    assert fb_site.json()["target_type"] == "site"

    # 3. Ad-hoc feedback
    fb_adhoc = client.post(
        "/api/feedback",
        json={
            "message": "Track catastrophe reinsurance renewals closely ahead of mid-year treaty season.",
            "target_type": "adhoc",
        },
    )
    assert fb_adhoc.status_code == 200
    assert fb_adhoc.json()["target_type"] == "adhoc"

    # History contains submitted records
    history = client.get("/api/feedback", params={"limit": 20})
    assert history.status_code == 200
    hist_body = history.json()
    assert hist_body["total"] >= 3

    # Invalid / empty / oversized feedback rejected with 422
    assert client.post("/api/feedback", json={"message": ""}).status_code == 422
    assert (
        client.post("/api/feedback", json={"message": "   \t\n  "}).status_code == 422
    )
    assert client.post("/api/feedback", json={"message": "x" * 2001}).status_code == 422


# ---------------------------------------------------------------------------
# Sites management, SSRF protection, include/exclude & Web IQ sync
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1/admin",
        "http://localhost/internal",
        "https://10.0.0.1/secret",
        "http://172.16.0.1/metadata",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/loopback",
        "http://2130706433/",
        "file:///etc/passwd",
        "ftp://example.org/data",
        "https://user:pass@example.org/news",
        "https://service.internal/feed",
        "https://acct.privatelink.blob.core.windows.net/container",
        "https://example.org:8443/custom-port",
    ],
)
def test_add_site_blocks_ssrf_and_invalid_urls(
    client: TestClient, bad_url: str
) -> None:
    res = client.post(
        "/api/sites",
        json={
            "name": "Bad Source",
            "url": bad_url,
            "description": "Should be rejected",
        },
    )
    assert res.status_code == 422


def test_sites_list_add_and_decisions(client: TestClient) -> None:
    initial = client.get("/api/sites")
    assert initial.status_code == 200
    data = initial.json()
    assert "trusted" in data
    assert "suggested" in data
    assert "excluded" in data
    assert "unreachable_alerts" in data
    assert "web_iq_sync_status" in data

    # Add a valid public HTTPS site
    add_res = client.post(
        "/api/sites",
        json={
            "name": "Example Actuarial Review",
            "url": "https://actuarial-review.example.org/insights",
            "description": "Peer-reviewed actuarial trend research",
        },
    )
    assert add_res.status_code == 201
    added = add_res.json()
    assert added["site"]["status"] == "trusted"
    assert added["site"]["in_web_iq"] is True
    assert added["site"]["domain"] == "actuarial-review.example.org"
    assert added["web_iq_synced"] is True
    assert "actuarial-review.example.org" in added["web_iq_detail"].get(
        "allowed_domains", []
    )

    # Duplicate trusted domain returns 409 Conflict
    dup_res = client.post(
        "/api/sites",
        json={
            "name": "Duplicate",
            "url": "https://www.actuarial-review.example.org/other",
        },
    )
    assert dup_res.status_code == 409

    # Exclude the added site via /decision
    site_id = added["site"]["id"]
    excl_res = client.post(
        f"/api/sites/{site_id}/decision",
        json={"action": "exclude", "reason": "Too narrow for current focus"},
    )
    assert excl_res.status_code == 200
    excl_body = excl_res.json()
    assert excl_body["site"]["status"] == "excluded"
    assert excl_body["site"]["in_web_iq"] is False
    assert excl_body["web_iq_synced"] is True

    # Re-include the site via /decision
    incl_res = client.post(
        f"/api/sites/{site_id}/decision",
        json={"action": "include", "reason": "Re-enabling after update"},
    )
    assert incl_res.status_code == 200
    incl_body = incl_res.json()
    assert incl_body["site"]["status"] == "trusted"
    assert incl_body["site"]["in_web_iq"] is True
    assert incl_body["site"]["paused"] is False

    # Missing site returns 404
    assert (
        client.post(
            "/api/sites/nonexistent-site/decision", json={"action": "include"}
        ).status_code
        == 404
    )


# ---------------------------------------------------------------------------
# Unreachable site notifications actions
# ---------------------------------------------------------------------------


def test_unreachable_notification_actions(client: TestClient) -> None:
    sites_data = client.get("/api/sites").json()
    alerts = sites_data["unreachable_alerts"]
    assert len(alerts) >= 1, (
        "Seeded data should include at least one unreachable site alert"
    )
    target_site_id = alerts[0]["site_id"]

    # 1. keep_paused keeps paused=True and acknowledges alert
    keep_res = client.post(
        f"/api/notifications/{target_site_id}/action",
        json={"action": "keep_paused"},
    )
    assert keep_res.status_code == 200
    keep_body = keep_res.json()
    assert keep_body["acknowledged"] is True
    assert keep_body["site"]["paused"] is True
    assert any(a["site_id"] == target_site_id for a in keep_body["unreachable_alerts"])

    # 2. retry_now resets consecutive_error_days and paused=False, clearing alert
    retry_res = client.post(
        f"/api/notifications/{target_site_id}/action",
        json={"action": "retry_now"},
    )
    assert retry_res.status_code == 200
    retry_body = retry_res.json()
    assert retry_body["site"]["consecutive_error_days"] == 0
    assert retry_body["site"]["paused"] is False
    assert retry_body["site"]["last_error"] is None
    assert all(a["site_id"] != target_site_id for a in retry_body["unreachable_alerts"])

    # 3. exclude moves site to excluded, removes from Web IQ, and keeps alert cleared
    excl_res = client.post(
        f"/api/notifications/{target_site_id}/action",
        json={"action": "exclude"},
    )
    assert excl_res.status_code == 200
    excl_body = excl_res.json()
    assert excl_body["site"]["status"] == "excluded"
    assert excl_body["site"]["in_web_iq"] is False
    assert excl_body["web_iq_synced"] is True
    assert all(a["site_id"] != target_site_id for a in excl_body["unreachable_alerts"])

    # Unknown site returns 404
    assert (
        client.post(
            "/api/notifications/missing-site/action", json={"action": "retry_now"}
        ).status_code
        == 404
    )


# ---------------------------------------------------------------------------
# Goals & Addendums
# ---------------------------------------------------------------------------


def test_goals_and_addendums(client: TestClient) -> None:
    initial = client.get("/api/goals")
    assert initial.status_code == 200
    g = initial.json()
    assert len(g["goals"]) >= 1
    assert g["language"]

    # Valid PUT update
    put_res = client.put(
        "/api/goals",
        json={
            "owner_name": "Jordan Lee",
            "industry_focus": "Global Insurance & Reinsurance",
            "goals": [
                "Track parametric catastrophe insurance triggers",
                "Monitor European Solvency II regulatory updates",
            ],
            "language": "en-us",
        },
    )
    assert put_res.status_code == 200
    updated = put_res.json()
    assert updated["owner_name"] == "Jordan Lee"
    assert updated["language"] == "en-US"
    assert len(updated["goals"]) == 2

    # Invalid updates rejected with 422
    assert (
        client.put("/api/goals", json={"goals": [], "language": "en"}).status_code
        == 422
    )
    assert (
        client.put("/api/goals", json={"goals": ["   "], "language": "en"}).status_code
        == 422
    )
    assert (
        client.put(
            "/api/goals", json={"goals": ["Valid goal"], "language": "english123!"}
        ).status_code
        == 422
    )

    # Addendums map always includes all 4 canonical agents
    add_res = client.get("/api/addendums")
    assert add_res.status_code == 200
    agents_map = add_res.json()["agents"]
    for name in (
        "news_scout",
        "trusted_site_scout",
        "research_author",
        "feedback_provider",
    ):
        assert name in agents_map
        assert isinstance(agents_map[name], list)


# ---------------------------------------------------------------------------
# Workflows execution & run history
# ---------------------------------------------------------------------------


def test_workflows_run_and_history(client: TestClient) -> None:
    for wf in ("news_scout", "trusted_site_scout", "research_author"):
        res = client.post(f"/api/workflows/{wf}/run", json={})
        assert res.status_code == 200
        body = res.json()
        assert body["workflow"] == wf
        assert body["status"] in {"succeeded", "needs_review"}
        assert body["evaluation"] is not None

    # feedback_provider requires message
    assert (
        client.post("/api/workflows/feedback_provider/run", json={}).status_code == 422
    )

    fb_run = client.post(
        "/api/workflows/feedback_provider/run",
        json={"message": "Highlight cyber insurance claims severity trends."},
    )
    assert fb_run.status_code == 200
    assert fb_run.json()["workflow"] == "feedback_provider"

    # Unknown workflow returns 404
    assert (
        client.post("/api/workflows/unknown_workflow/run", json={}).status_code == 404
    )

    # Workflow run history includes Decision-1.1 evaluator audit trails
    runs_res = client.get("/api/workflows/runs", params={"limit": 30})
    assert runs_res.status_code == 200
    runs_body = runs_res.json()
    assert runs_body["total"] >= 4
    workflows_seen = {r["workflow"] for r in runs_body["items"]}
    assert {
        "news_scout",
        "trusted_site_scout",
        "research_author",
        "feedback_provider",
    }.issubset(workflows_seen)


# ---------------------------------------------------------------------------
# HostedAgentClient unit tests (Foundry Hosted Agents Invocations protocol)
# ---------------------------------------------------------------------------


def test_hosted_agent_client_invocations_and_error_handling() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        if request.url.path.endswith("/fail-agent/endpoint/protocols/invocations"):
            return httpx.Response(503, json={"error": "unavailable"})
        if request.url.path.endswith("/ndjson-agent/endpoint/protocols/invocations"):
            ndjson = (
                '{"event":"progress","data":{"step":"evaluating"}}\n'
                '{"event":"completed","data":{"status":"succeeded","summary":"done"}}\n'
            )
            return httpx.Response(
                200, text=ndjson, headers={"content-type": "application/x-ndjson"}
            )
        return httpx.Response(200, json={"status": "succeeded", "summary": "ok"})

    settings = Settings(
        workflow_backend="hosted",
        foundry_project_endpoint="https://example-foundry.services.ai.azure.com/api/projects/example-project",
    )

    async def fake_token(_scope: str) -> str:
        return "synthetic-test-token-never-leaked"

    async def _exercise() -> None:
        hosted = HostedAgentClient(
            settings,
            transport=httpx.MockTransport(handler),
            token_provider=fake_token,
        )
        try:
            res = await hosted.invoke(
                "outside-in-news-scout", {"workflow": "news_scout"}
            )
            assert res["status"] == "succeeded"
            assert (
                captured["url"]
                == "https://example-foundry.services.ai.azure.com/api/projects/example-project"
                "/agents/outside-in-news-scout/endpoint/protocols/invocations?api-version=v1"
            )
            assert captured["auth"] == "Bearer synthetic-test-token-never-leaked"

            ndjson_res = await hosted.invoke(
                "ndjson-agent", {"workflow": "research_author"}
            )
            assert ndjson_res["summary"] == "done"

            with pytest.raises(HostedAgentError) as exc_info:
                await hosted.invoke("fail-agent", {"workflow": "news_scout"})
            assert exc_info.value.status_code == 503
            assert "synthetic-test-token-never-leaked" not in str(exc_info.value)
        finally:
            await hosted.close()

    asyncio.run(_exercise())


def test_real_mode_is_default_and_fails_fast_without_foundry_llm_config(
    tmp_path: Path,
) -> None:
    default_settings = Settings.from_env({"OUTSIDE_IN_LOCAL_DATA_DIR": str(tmp_path)})

    with pytest.raises(ValueError, match="OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT"):
        default_settings.validate_live_llm_config()

    app = create_app(settings=default_settings)
    with (
        pytest.raises(ValueError, match="requires a configured Microsoft Foundry LLM"),
        TestClient(app),
    ):
        pass


def test_real_mode_startup_seeds_zero_demo_articles_and_healthy_web_iq_sites(
    tmp_path: Path,
) -> None:
    live_settings = Settings(
        storage_mode="local",
        local_data_dir=str(tmp_path / "live-store"),
        workflow_backend="local",
        auth_mode="local-cli",
        foundry_openai_endpoint="https://example-foundry.openai.azure.com",
        foundry_services_endpoint="https://example-foundry.services.ai.azure.com",
        allow_direct_internet=False,
    )
    app = create_app(settings=live_settings)
    with TestClient(app) as live_client:
        articles_res = live_client.get("/api/articles")
        assert articles_res.status_code == 200
        articles_body = articles_res.json()
        assert articles_body["items"] == []
        assert articles_body["top_story"] is None
        assert articles_body["total_items"] == 0
        assert articles_body["unreachable_alerts"] == []

        sites_res = live_client.get("/api/sites")
        assert sites_res.status_code == 200
        sites_body = sites_res.json()
        expected_domains = {
            "www.iii.org",
            "content.naic.org",
            "www.swissre.com",
            "www.munichre.com",
            "www.insurancejournal.com",
            "www.carriermanagement.com",
            "www.artemis.bm",
        }
        assert {s["domain"] for s in sites_body["trusted"]} == expected_domains
        assert all(
            s["in_web_iq"] is True
            and s["paused"] is False
            and s["consecutive_error_days"] == 0
            for s in sites_body["trusted"]
        )
        assert sites_body["suggested"] == []
        assert sites_body["excluded"] == []
        assert sites_body["unreachable_alerts"] == []

        status_res = live_client.get("/api/status")
        assert status_res.status_code == 200
        counts = status_res.json()["counts"]
        assert counts["articles"] == 0
        assert counts["trusted_sites"] == 7
        assert counts["suggested_sites"] == 0
        assert counts["excluded_sites"] == 0
        assert counts["unreachable_alerts"] == 0
        assert counts["feedback_items"] == 0
        assert counts["workflow_runs"] == 0


def test_articles_api_returns_rich_source_ref_attribution_fields(
    client: TestClient,
) -> None:
    run_res = client.post("/api/workflows/research_author/run", json={})
    assert run_res.status_code == 200
    article_id = run_res.json()["details"]["article_id"]
    assert article_id

    detail_res = client.get(f"/api/articles/{article_id}")
    assert detail_res.status_code == 200
    article = detail_res.json()
    assert len(article["source_urls"]) >= 1
    first_source = article["source_urls"][0]
    assert first_source["title"]
    assert first_source["url"].startswith("https://")
    assert first_source["site_name"]
    assert first_source["published_at"]
    assert first_source["crawled_at"]
    assert first_source["excerpt"]
    assert len(first_source["excerpt"]) <= 240
