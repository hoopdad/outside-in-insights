"""Comprehensive API tests for outside-in-api."""

from __future__ import annotations

import asyncio
import base64
import json
import sys
from datetime import UTC, datetime, timedelta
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
from outside_in_agents.helpers.models import (
    AddendumRule,
    CrawlItem,
    SiteRecord,
    UserNotification,
    WorkflowRun,
)
from outside_in_agents.helpers.storage import LocalFileStorageRepository

_AGENTS_TESTS = Path(__file__).resolve().parents[2] / "agents" / "tests"
if str(_AGENTS_TESTS) not in sys.path:
    sys.path.insert(0, str(_AGENTS_TESTS))

from test_doubles import (
    make_decision_client,
    make_test_llm,
    make_test_tts_client,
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
    tts = make_test_tts_client(settings)
    container = AppContainer(
        settings=settings,
        storage=storage,
        llm=llm,
        decision_client=decision,
        tts_client=tts,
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
    assert body["schedules"]["news_scout"]["cron"] == "* * * * *"
    assert body["schedules"]["trusted_site_scout"]["cron"] == "* * * * *"
    assert body["schedules"]["research_author"]["cron"] == "* * * * *"
    assert body["schedules"]["podcast_producer"]["cron"] == "0 8 * * 0"
    assert "system_health" in body
    assert isinstance(body["system_health"]["eval_trends"], list)
    assert body["unacknowledged_notifications"] == 0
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

    # 1. keep_paused keeps paused=True, marks alert_acknowledged=True, and removes site from active alerts
    keep_res = client.post(
        f"/api/notifications/{target_site_id}/action",
        json={"action": "keep_paused"},
    )
    assert keep_res.status_code == 200
    keep_body = keep_res.json()
    assert keep_body["acknowledged"] is True
    assert keep_body["site"]["paused"] is True
    assert keep_body["site"]["alert_acknowledged"] is True
    assert keep_body["site"]["alert_acknowledged_at"] is not None
    assert all(a["site_id"] != target_site_id for a in keep_body["unreachable_alerts"])
    # Subsequent GET /api/sites and /api/articles also exclude the acknowledged paused site
    assert all(
        a["site_id"] != target_site_id
        for a in client.get("/api/sites").json()["unreachable_alerts"]
    )
    assert all(
        a["site_id"] != target_site_id
        for a in client.get("/api/articles").json()["unreachable_alerts"]
    )

    # 2. retry_now resets consecutive_error_days, paused=False, and alert_acknowledged=False
    retry_res = client.post(
        f"/api/notifications/{target_site_id}/action",
        json={"action": "retry_now"},
    )
    assert retry_res.status_code == 200
    retry_body = retry_res.json()
    assert retry_body["site"]["consecutive_error_days"] == 0
    assert retry_body["site"]["paused"] is False
    assert retry_body["site"]["alert_acknowledged"] is False
    assert retry_body["site"]["alert_acknowledged_at"] is None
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
    evaluated_workflows: set[str] = set()
    idle_workflows: set[str] = set()
    for wf in ("news_scout", "trusted_site_scout", "research_author"):
        res = client.post(f"/api/workflows/{wf}/run", json={})
        assert res.status_code == 200
        body = res.json()
        assert body["workflow"] == wf
        assert body["status"] in {"succeeded", "needs_review"}
        if body["details"].get("idle") or body["details"].get("nothing_to_do"):
            assert body["artifacts_created"] == 0
            idle_workflows.add(wf)
        else:
            assert body["evaluation"] is not None
            evaluated_workflows.add(wf)

    assert "research_author" in evaluated_workflows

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
    assert fb_run.json()["evaluation"] is not None

    # Unknown workflow returns 404
    assert (
        client.post("/api/workflows/unknown_workflow/run", json={}).status_code == 404
    )

    # Workflow run history retains Decision-1.1 evaluated runs without idle-tick flooding
    runs_res = client.get("/api/workflows/runs", params={"limit": 30})
    assert runs_res.status_code == 200
    runs_body = runs_res.json()
    expected_workflows = evaluated_workflows | {"feedback_provider"}
    assert runs_body["total"] >= len(expected_workflows)
    workflows_seen = {r["workflow"] for r in runs_body["items"]}
    assert expected_workflows.issubset(workflows_seen)
    for wf in idle_workflows:
        assert wf not in workflows_seen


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
                "outside-in-news-scout", {"workflow": "news_scout"}, max_items=1
            )
            assert res["status"] == "succeeded"
            assert captured["body"] == {"workflow": "news_scout", "max_items": 1}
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
            "www.fema.gov",
            "www.sec.gov",
            "www.reuters.com",
        }
        assert {s["domain"] for s in sites_body["trusted"]} == expected_domains
        assert all(
            s["in_web_iq"] is True
            and s["paused"] is False
            and s["consecutive_error_days"] == 0
            and s["auto_approved"] is True
            and s["health_status"] == "healthy"
            for s in sites_body["trusted"]
        )
        assert sites_body["suggested"] == []
        assert sites_body["excluded"] == []
        assert sites_body["unreachable_alerts"] == []

        status_res = live_client.get("/api/status")
        assert status_res.status_code == 200
        status_body = status_res.json()
        counts = status_body["counts"]
        assert counts["articles"] == 0
        assert counts["trusted_sites"] == 10
        assert counts["suggested_sites"] == 0
        assert counts["excluded_sites"] == 0
        assert counts["unreachable_alerts"] == 0
        assert counts["feedback_items"] == 0
        assert counts["workflow_runs"] == 0
        assert counts["podcasts"] == 0
        assert counts["top_story_stock"] == 0
        assert (
            status_body["integrations"]["hosted_agents"]["podcast_producer"]
            == "outside-in-podcast-producer"
        )
        assert status_body["schedules"]["news_scout"]["cron"] == "* * * * *"
        assert status_body["schedules"]["trusted_site_scout"]["cron"] == "* * * * *"
        assert status_body["schedules"]["research_author"]["cron"] == "* * * * *"
        assert status_body["schedules"]["podcast_producer"]["cron"] == "0 8 * * 0"
        assert status_body["system_health"]["active_trusted_sites"] == 10
        assert status_body["unacknowledged_notifications"] == 0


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


# ---------------------------------------------------------------------------
# Weekly Podcasts API, Entra ID Listener Capture & HTTP 206 Range Streaming
# ---------------------------------------------------------------------------


def test_entra_listener_capture_and_podcasts_range_streaming(
    client: TestClient,
) -> None:
    # 1. Before any Entra ID headers, listener defaults to "friend" and next voice is Andrew (US).
    initial = client.get("/api/podcasts")
    assert initial.status_code == 200
    body = initial.json()
    assert body["episodes"] == []
    assert body["last_listener_name"] == "friend"
    assert body["retention_limit"] == 4
    assert body["next_voice"]["voice_name"] == "Andrew"
    assert body["next_voice"]["voice_region"] == "US"

    # Machine / empty principal headers must be ignored and keep "friend".
    client.get(
        "/api/podcasts",
        headers={"X-MS-CLIENT-PRINCIPAL-NAME": "svc-automation-bot@example.com"},
    )
    assert client.get("/api/podcasts").json()["last_listener_name"] == "friend"

    # 2. Authenticated ACA Entra ID principal header captures clean first name "Mike".
    principal_obj = {
        "auth_typ": "aad",
        "claims": [
            {"typ": "given_name", "val": "Mike"},
            {"typ": "name", "val": "Mike Olivieri"},
            {"typ": "preferred_username", "val": "mike.olivieri@example.com"},
        ],
    }
    encoded_principal = base64.b64encode(
        json.dumps(principal_obj).encode("utf-8")
    ).decode("ascii")
    authed_res = client.get(
        "/api/podcasts",
        headers={"X-MS-CLIENT-PRINCIPAL": encoded_principal},
    )
    assert authed_res.status_code == 200
    assert authed_res.json()["last_listener_name"] == "Mike"

    # Verify stored state/last_user.json contains ONLY display_name/first_name/updated_at (zero raw claims).
    container: AppContainer = client.app.state.container
    raw_user = asyncio.run(container.storage.read_artifact("state/last_user.json"))
    assert raw_user is not None
    assert set(raw_user.keys()) == {"display_name", "first_name", "updated_at"}
    assert raw_user["first_name"] == "Mike"
    assert raw_user["display_name"] == "Mike Olivieri"

    # 3. Trigger weekly podcast_producer workflow via /api/workflows/podcast_producer/run.
    run_res = client.post("/api/workflows/podcast_producer/run", json={})
    assert run_res.status_code == 200
    run_body = run_res.json()
    assert run_body["workflow"] == "podcast_producer"
    assert run_body["status"] == "succeeded"
    episode_id = run_body["details"]["episode_id"]
    assert episode_id

    # 4. GET /api/podcasts lists the new episode, empty drained stock, and next UK voice (Sonia).
    after = client.get("/api/podcasts").json()
    assert len(after["episodes"]) == 1
    ep = after["episodes"][0]
    assert ep["id"] == episode_id
    assert ep["listener_name"] == "Mike"
    assert ep["voice_name"] == "Andrew"
    assert ep["audio_url"] == f"/api/podcasts/{episode_id}/audio"
    assert "### Opening" in ep["script_markdown"]
    assert "### Closing" in ep["script_markdown"]
    assert after["next_voice"]["voice_name"] == "Sonia"
    assert after["next_voice"]["voice_region"] == "UK"
    assert after["stock"]["entries"] == []
    assert after["stock"]["count"] == 0
    assert after["stock"]["drained_total"] >= 2

    # 5. Full audio download (200 OK)
    full_audio = client.get(f"/api/podcasts/{episode_id}/audio")
    assert full_audio.status_code == 200
    assert full_audio.headers["content-type"] == "audio/mpeg"
    assert full_audio.headers["accept-ranges"] == "bytes"
    assert full_audio.headers["cache-control"] == "private, max-age=300"
    mp3_bytes = full_audio.content
    total_len = len(mp3_bytes)
    assert total_len == int(full_audio.headers["content-length"])
    assert total_len == ep["audio_size_bytes"]

    # 6. HTTP Range 206 Partial Content streaming (closed range, open-ended range, suffix range)
    r1 = client.get(
        f"/api/podcasts/{episode_id}/audio",
        headers={"Range": "bytes=0-479"},
    )
    assert r1.status_code == 206
    assert r1.headers["content-type"] == "audio/mpeg"
    assert r1.headers["accept-ranges"] == "bytes"
    assert r1.headers["content-range"] == f"bytes 0-479/{total_len}"
    assert int(r1.headers["content-length"]) == 480
    assert r1.content == mp3_bytes[0:480]

    r2 = client.get(
        f"/api/podcasts/{episode_id}/audio",
        headers={"Range": "bytes=480-"},
    )
    assert r2.status_code == 206
    assert r2.headers["content-range"] == f"bytes 480-{total_len - 1}/{total_len}"
    assert r2.content == mp3_bytes[480:]

    r3 = client.get(
        f"/api/podcasts/{episode_id}/audio",
        headers={"Range": "bytes=-200"},
    )
    assert r3.status_code == 206
    assert r3.content == mp3_bytes[-200:]

    # 7. Unsatisfiable Range returns 416; missing episode returns 404.
    r_bad = client.get(
        f"/api/podcasts/{episode_id}/audio",
        headers={"Range": f"bytes={total_len + 100}-"},
    )
    assert r_bad.status_code == 416
    assert r_bad.headers["content-range"] == f"bytes */{total_len}"
    assert client.get("/api/podcasts/ep-missing/audio").status_code == 404


# ---------------------------------------------------------------------------
# PATCH /api/sites/{site_id}/trust-links toggle & immediate Web IQ sync
# ---------------------------------------------------------------------------


def test_patch_site_trust_links_promotes_suggested_and_outbound_links_and_syncs_web_iq(
    client: TestClient,
) -> None:
    container: AppContainer = client.app.state.container

    # Seed one suggested child discovered from site-iii and one excluded site (must stay excluded).
    asyncio.run(
        container.storage.save_site(
            SiteRecord(
                id="site-child-suggested",
                name="Child Actuarial Lab",
                domain="child-actuarial.example.org",
                url="https://child-actuarial.example.org/research",
                status="suggested",
                in_web_iq=False,
                goal_relevance_score=84,
                ai_slop_risk="low",
                plagiarism_risk="low",
                discovered_from="Insurance Information Institute",
                discovered_from_site_id="site-iii",
            )
        )
    )
    asyncio.run(
        container.storage.save_site(
            SiteRecord(
                id="site-child-excluded",
                name="Excluded Partner",
                domain="excluded-partner.example.net",
                url="https://excluded-partner.example.net/",
                status="excluded",
                in_web_iq=False,
                discovered_from="Insurance Information Institute",
                discovered_from_site_id="site-iii",
            )
        )
    )
    asyncio.run(
        container.storage.save_crawl_item(
            CrawlItem(
                id="crawl-iii-links-toggle",
                site_id="site-iii",
                site_name="Insurance Information Institute",
                url="https://www.iii.org/news-and-events/linked-partners",
                title="Partner Resources",
                published_at="2026-12-10T09:00:00Z",
                crawled_at="2026-12-10T09:05:00Z",
                summary="Partner resources.",
                full_text="Partner resources.",
                outbound_links=[
                    "https://www.ibhs.org/hail/",
                    "https://excluded-partner.example.net/promo",
                    "http://127.0.0.1/private",
                ],
                processed_by_researcher=True,
            )
        )
    )

    # Turn ON trust_linked_sites for site-iii -> promotes suggested child + valid HTTPS outbound link!
    res_on = client.patch(
        "/api/sites/site-iii/trust-links",
        json={"trust_linked_sites": True},
    )
    assert res_on.status_code == 200
    body = res_on.json()
    assert body["site"]["id"] == "site-iii"
    assert body["site"]["trust_linked_sites"] is True
    assert body["web_iq_synced"] is True
    assert body["message"]

    promoted_domains = {c["domain"] for c in body["auto_trusted_children"]}
    assert "child-actuarial.example.org" in promoted_domains
    assert "ibhs.org" in promoted_domains
    assert "excluded-partner.example.net" not in promoted_domains
    for child in body["auto_trusted_children"]:
        assert child["status"] == "trusted"
        assert child["in_web_iq"] is True
        assert child["auto_approved"] is True
        assert child["auto_approval_rule"] == "linked_from_trusted_parent"
        assert child["trusted_via_parent_site_id"] == "site-iii"
        assert child["trusted_via_parent_name"] == "Insurance Information Institute"
        assert child["trust_depth"] == 1
        assert child["trust_linked_sites"] is False

    # Turn OFF trust_linked_sites persists cleanly
    res_off = client.patch(
        "/api/sites/site-iii/trust-links",
        json={"trust_linked_sites": False},
    )
    assert res_off.status_code == 200
    assert res_off.json()["site"]["trust_linked_sites"] is False
    assert res_off.json()["auto_trusted_children"] == []

    # Missing site returns 404
    assert (
        client.patch(
            "/api/sites/site-nonexistent/trust-links",
            json={"trust_linked_sites": True},
        ).status_code
        == 404
    )


# ---------------------------------------------------------------------------
# Systems Thinking endpoints: Notifications, Revert, Requeue, Trust Bounds & max_items
# ---------------------------------------------------------------------------


def test_notifications_list_acknowledge_and_revert_deactivates_addendum(
    client: TestClient,
) -> None:
    container: AppContainer = client.app.state.container

    trend_rule = AddendumRule(
        id="addendum-trend-pod-001",
        agent="podcast_producer",
        rule_text="Include an explicit spoken segue sentence before each story.",
        source_feedback_id="trend-pod-001",
        source="eval_trend",
        source_trend_id="trend-pod-001",
        rationale="Story transitions were missing in 11 of the last 20 podcast runs.",
        trigger_theme="story_transitions",
        trigger_count=11,
        trigger_window=20,
        active=True,
    )
    instruction_notif = UserNotification(
        id="notif-instr-001",
        kind="instruction_updated",
        severity="info",
        agent_name="podcast_producer",
        title="Podcast Producer instructions refined for 'story transitions'",
        message="Auto-refined live podcast instructions after 11/20 eval runs flagged transitions.",
        details={
            "theme": "story_transitions",
            "count": 11,
            "window_size": 20,
            "rule_text": trend_rule.rule_text,
            "rationale": trend_rule.rationale,
        },
        addendum_id=trend_rule.id,
    )
    quarantine_notif = UserNotification(
        id="notif-quar-001",
        kind="quarantine_alert",
        severity="warning",
        agent_name="research_author",
        title="Crawl item quarantined after repeated failures",
        message="Item crawl-bad-1 exceeded maximum retry attempts.",
        details={"item_id": "crawl-bad-1", "quarantine_reason": "Eval failed 3 times"},
    )
    asyncio.run(container.storage.append_addendum("podcast_producer", trend_rule))
    asyncio.run(container.storage.save_notification(instruction_notif))
    asyncio.run(container.storage.save_notification(quarantine_notif))

    # 1. GET /api/notifications returns unacknowledged notifications and eval_trends
    list_res = client.get("/api/notifications")
    assert list_res.status_code == 200
    list_body = list_res.json()
    assert list_body["unacknowledged_count"] == 2
    assert {n["id"] for n in list_body["notifications"]} == {
        "notif-instr-001",
        "notif-quar-001",
    }
    assert isinstance(list_body["eval_trends"], list)
    assert len(list_body["eval_trends"]) >= 5

    # /api/status also reflects unacknowledged_notifications == 2
    status_body = client.get("/api/status").json()
    assert status_body["unacknowledged_notifications"] == 2
    assert status_body["system_health"]["unacknowledged_notifications"] == 2

    # 2. Reverting a non-instruction_updated notification returns 400 and does NOT mutate it
    bad_revert = client.post("/api/notifications/notif-quar-001/revert")
    assert bad_revert.status_code == 400
    assert client.post("/api/notifications/notif-missing/revert").status_code == 404
    assert (
        client.post("/api/notifications/notif-missing/acknowledge").status_code == 404
    )

    # 3. Acknowledge quarantine notification
    ack_res = client.post("/api/notifications/notif-quar-001/acknowledge")
    assert ack_res.status_code == 200
    assert ack_res.json()["acknowledged"] is True
    assert ack_res.json()["acknowledged_at"] is not None

    after_ack = client.get("/api/notifications").json()
    assert after_ack["unacknowledged_count"] == 1
    assert [n["id"] for n in after_ack["notifications"]] == ["notif-instr-001"]

    # include_acknowledged=true returns both while keeping accurate unacknowledged_count
    all_res = client.get(
        "/api/notifications", params={"include_acknowledged": True}
    ).json()
    assert len(all_res["notifications"]) == 2
    assert all_res["unacknowledged_count"] == 1

    # 4. Revert instruction_updated notification -> deactivates the linked addendum!
    revert_res = client.post("/api/notifications/notif-instr-001/revert")
    assert revert_res.status_code == 200
    revert_body = revert_res.json()
    assert revert_body["notification"]["reverted"] is True
    assert revert_body["notification"]["acknowledged"] is True
    assert revert_body["reverted_rule"] is not None
    assert revert_body["reverted_rule"]["id"] == trend_rule.id
    assert revert_body["reverted_rule"]["active"] is False
    assert revert_body["reverted_rule"]["retired_reason"] == "reverted_by_owner"

    # Confirm persisted addendum is inactive in storage and excluded by active_only=true
    stored_rules = asyncio.run(container.storage.get_addendums("podcast_producer"))
    matched = next(r for r in stored_rules if r.id == trend_rule.id)
    assert matched.active is False
    active_addendums = client.get(
        "/api/addendums", params={"active_only": True}
    ).json()["agents"]["podcast_producer"]
    assert all(r["id"] != trend_rule.id for r in active_addendums)


def test_requeue_quarantined_crawl_item(client: TestClient) -> None:
    container: AppContainer = client.app.state.container
    quarantined_item = CrawlItem(
        id="crawl-quarantined-1",
        site_id="site-iii",
        site_name="Insurance Information Institute",
        url="https://www.iii.org/article/quarantined-test",
        title="Quarantined Underwriting Report",
        published_at="2026-12-10T09:00:00Z",
        crawled_at="2026-12-10T09:05:00Z",
        summary="Test item quarantined after repeated failures.",
        full_text="Full text content.",
        processed_by_researcher=False,
        processing_attempts=3,
        next_retry_at=datetime.now(UTC) + timedelta(minutes=30),
        last_error="Evaluator rejected 3 times",
        quarantined=True,
        quarantine_reason="Exceeded max research failures",
    )
    asyncio.run(container.storage.save_crawl_item(quarantined_item))

    # /api/status system_health reports quarantined_crawl_items >= 1
    before_health = client.get("/api/status").json()["system_health"]
    assert before_health["quarantined_crawl_items"] >= 1

    # Requeue clears quarantine state and retry counters
    requeue_res = client.post("/api/crawls/crawl-quarantined-1/requeue")
    assert requeue_res.status_code == 200
    item_body = requeue_res.json()
    assert item_body["id"] == "crawl-quarantined-1"
    assert item_body["quarantined"] is False
    assert item_body["quarantine_reason"] is None
    assert item_body["processing_attempts"] == 0
    assert item_body["next_retry_at"] is None
    assert item_body["last_error"] is None

    # Verify persisted in storage
    reloaded = asyncio.run(
        container.storage.get_crawl_item("site-iii", "crawl-quarantined-1")
    )
    assert reloaded is not None
    assert reloaded.quarantined is False
    assert reloaded.processing_attempts == 0

    # Missing crawl item returns 404
    assert client.post("/api/crawls/does-not-exist/requeue").status_code == 404


def test_trust_links_enforces_depth_bound_and_per_parent_cap(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "bounded-trust"
    settings = Settings(
        storage_mode="local",
        local_data_dir=str(data_dir),
        workflow_backend="local",
        auth_mode="local-cli",
        foundry_openai_endpoint="https://example-foundry.openai.azure.com",
        foundry_services_endpoint="https://example-foundry.services.ai.azure.com",
        allow_direct_internet=False,
        max_linked_sites_per_parent=2,
        max_trust_propagation_depth=1,
    )
    storage = LocalFileStorageRepository(data_dir, settings=settings)
    asyncio.run(seed_test_corpus(storage))
    llm, _chat = make_test_llm(settings)
    decision = make_decision_client(settings, always_pass=True)
    tts = make_test_tts_client(settings)
    container = AppContainer(
        settings=settings,
        storage=storage,
        llm=llm,
        decision_client=decision,
        tts_client=tts,
    )

    # Seed one already-promoted child (depth=1) and 3 new outbound HTTPS domains on site-iii.
    asyncio.run(
        storage.save_site(
            SiteRecord(
                id="site-depth1-child",
                name="Depth One Child",
                domain="depth1-child.example.org",
                url="https://depth1-child.example.org/",
                status="trusted",
                in_web_iq=True,
                trust_depth=1,
                auto_approved=True,
                auto_approval_rule="linked_from_trusted_parent",
                trusted_via_parent_site_id="site-iii",
                trusted_via_parent_name="Insurance Information Institute",
            )
        )
    )
    asyncio.run(
        storage.save_crawl_item(
            CrawlItem(
                id="crawl-cap-test",
                site_id="site-iii",
                site_name="Insurance Information Institute",
                url="https://www.iii.org/cap-test",
                title="Outbound Links Cap Test",
                published_at="2026-12-10T10:00:00Z",
                crawled_at="2026-12-10T10:05:00Z",
                summary="Multiple outbound links.",
                full_text="Multiple outbound links.",
                outbound_links=[
                    "https://cap-domain-one.example.org/news",
                    "https://cap-domain-two.example.org/news",
                    "https://cap-domain-three.example.org/news",
                ],
                processed_by_researcher=True,
            )
        )
    )

    app = create_app(settings=settings, container=container)
    with TestClient(app) as bounded_client:
        # 1. Enabling trust_linked_sites on depth-1 child is rejected with HTTP 400
        depth_err = bounded_client.patch(
            "/api/sites/site-depth1-child/trust-links",
            json={"trust_linked_sites": True},
        )
        assert depth_err.status_code == 400
        assert "depth 1" in depth_err.json()["detail"]

        # 2. Enabling on depth-0 parent with cap=2 (1 existing child) promotes only 1 new child and caps remaining
        cap_res = bounded_client.patch(
            "/api/sites/site-iii/trust-links",
            json={"trust_linked_sites": True},
        )
        assert cap_res.status_code == 200
        cap_body = cap_res.json()
        assert len(cap_body["auto_trusted_children"]) == 1
        assert cap_body["auto_trusted_children"][0]["trust_depth"] == 1
        assert cap_body["capped_count"] >= 2
        assert cap_body["max_linked_sites_per_parent"] == 2
        assert f"skipped {cap_body['capped_count']}" in cap_body["message"]

        # Total trusted children linked via site-iii must never exceed the configured cap of 2
        all_trusted = bounded_client.get("/api/sites").json()["trusted"]
        linked_via_iii = [
            s for s in all_trusted if s.get("trusted_via_parent_site_id") == "site-iii"
        ]
        assert len(linked_via_iii) == 2


def test_workflow_run_accepts_optional_max_items(client: TestClient) -> None:
    res = client.post(
        "/api/workflows/research_author/run",
        json={"max_items": 1},
    )
    assert res.status_code == 200
    assert res.json()["workflow"] == "research_author"

    # Invalid max_items (< 1) fails validation
    bad = client.post(
        "/api/workflows/research_author/run",
        json={"max_items": 0},
    )
    assert bad.status_code == 422


def test_hosted_workflow_skips_duplicate_and_idle_save_workflow_run(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "hosted-dedup"
    settings = Settings(
        storage_mode="local",
        local_data_dir=str(data_dir),
        workflow_backend="hosted",
        auth_mode="local-cli",
        foundry_openai_endpoint="https://example-foundry.openai.azure.com",
        foundry_services_endpoint="https://example-foundry.services.ai.azure.com",
        foundry_project_endpoint="https://example-foundry.services.ai.azure.com/api/projects/example-project",
        allow_direct_internet=False,
    )

    class _CountingStorage(LocalFileStorageRepository):
        def __init__(self, root: Path, *, settings: Settings) -> None:
            super().__init__(root, settings=settings)
            self.saved_run_ids: list[str] = []

        async def save_workflow_run(
            self,
            run: WorkflowRun,
            *,
            max_retained: int | None = None,
        ) -> WorkflowRun:
            self.saved_run_ids.append(run.id)
            return await super().save_workflow_run(run, max_retained=max_retained)

    storage = _CountingStorage(data_dir, settings=settings)
    asyncio.run(storage.ensure_seeded())

    # Pre-persist one run simulating a hosted agent that already saved its own run record.
    pre_persisted = WorkflowRun(
        id="run-hosted-already-saved",
        workflow="news_scout",
        status="succeeded",
        started_at="2026-12-10T10:00:00Z",
        completed_at="2026-12-10T10:00:05Z",
        revisions=0,
        evaluation=None,
        summary="Already persisted by hosted agent.",
        artifacts_created=1,
        details={"backend": "hosted"},
    )
    asyncio.run(storage.save_workflow_run(pre_persisted))
    storage.saved_run_ids.clear()

    responses = iter(
        [
            # 1. Idle no-op -> must NOT save
            {
                "id": "run-hosted-idle",
                "workflow": "news_scout",
                "status": "succeeded",
                "started_at": "2026-12-10T10:01:00Z",
                "completed_at": "2026-12-10T10:01:01Z",
                "revisions": 0,
                "evaluation": None,
                "summary": "All sites in cooldown.",
                "artifacts_created": 0,
                "details": {"idle": True},
            },
            # 2. Lease-skipped no-op -> must NOT save
            {
                "id": "run-hosted-skipped",
                "workflow": "news_scout",
                "status": "succeeded",
                "started_at": "2026-12-10T10:02:00Z",
                "completed_at": "2026-12-10T10:02:01Z",
                "revisions": 0,
                "evaluation": None,
                "summary": "Lease held.",
                "artifacts_created": 0,
                "details": {"skipped": True, "skip_reason": "lease_held"},
            },
            # 3. nothing_to_do no-op -> must NOT save
            {
                "id": "run-hosted-nothing",
                "workflow": "research_author",
                "status": "succeeded",
                "started_at": "2026-12-10T10:03:00Z",
                "completed_at": "2026-12-10T10:03:01Z",
                "revisions": 0,
                "evaluation": None,
                "summary": "Nothing to do.",
                "artifacts_created": 0,
                "details": {"nothing_to_do": True},
            },
            # 4. Already persisted by hosted agent -> must NOT re-save
            pre_persisted.model_dump(mode="json"),
            # 5. Fresh non-noop run not yet persisted -> MUST save once
            {
                "id": "run-hosted-fresh-new",
                "workflow": "news_scout",
                "status": "succeeded",
                "started_at": "2026-12-10T10:04:00Z",
                "completed_at": "2026-12-10T10:04:05Z",
                "revisions": 0,
                "evaluation": None,
                "summary": "Created 1 crawl item.",
                "artifacts_created": 1,
                "details": {"backend": "hosted"},
            },
        ]
    )

    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=next(responses))

    async def _fake_token(_scope: str) -> str:
        return "synthetic-test-token"

    hosted_client = HostedAgentClient(
        settings,
        transport=httpx.MockTransport(_handler),
        token_provider=_fake_token,
    )
    container = AppContainer(
        settings=settings,
        storage=storage,
        hosted_client=hosted_client,
    )
    app = create_app(settings=settings, container=container)
    with TestClient(app) as hosted_api:
        assert (
            hosted_api.post("/api/workflows/news_scout/run", json={}).status_code == 200
        )
        assert (
            hosted_api.post("/api/workflows/news_scout/run", json={}).status_code == 200
        )
        assert (
            hosted_api.post("/api/workflows/research_author/run", json={}).status_code
            == 200
        )
        assert (
            hosted_api.post("/api/workflows/news_scout/run", json={}).status_code == 200
        )
        assert (
            hosted_api.post("/api/workflows/news_scout/run", json={}).status_code == 200
        )

    assert storage.saved_run_ids == ["run-hosted-fresh-new"]
