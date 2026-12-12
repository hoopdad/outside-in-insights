"""Tests for Foundry IQ / Web IQ payloads, SSRF URL guardrails, default seeding, zero-stub layout, and job_runner."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from test_doubles import make_decision_client, make_systemone_choice_response

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.job_runner import main as job_runner_main
from outside_in_agents.helpers.models import GoalConfig
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.helpers.web_crawler import (
    CANDIDATE_QUALITY_QUESTIONS,
    UnsafeUrlError,
    assess_candidate_quality,
    assess_candidate_quality_with_decision,
    validate_public_url,
)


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


@pytest.mark.asyncio
async def test_assess_candidate_quality_with_decision_accepts_authoritative_and_rejects_cliche_free_slop(
    test_settings: Settings,
) -> None:
    goals = GoalConfig(
        owner_name="Mike",
        industry_focus="Insurance Industry",
        goals=[
            "Track NAIC regulatory bulletins and actuarial underwriting shifts",
            "Monitor catastrophe reinsurance pricing and property claims severity",
        ],
        language="en",
    )
    authoritative_text = (
        "The National Association of Insurance Commissioners published its 2026 Property & Casualty "
        "Market Conduct Report documenting how 28 state insurance departments audited third-party "
        "wildfire catastrophe models and homeowners underwriting rate filings. Participating carriers "
        "disclosed loss-ratio validation exhibits showing a 14% reduction in severe convective storm "
        "claims severity where roof-age schedules and reinsurance attachment points were aligned."
    )
    # Cliché-free affiliate/SEO filler packed with domain terms & numbers so deterministic rules pass it.
    cliche_free_slop = (
        "Compare the best 2026 homeowners insurance quotes and save up to 28% ($420/year) on your "
        "policyholder premium today. Our quick underwriting and actuarial checklist explains what "
        "reinsurance, catastrophe deductibles, wildfire claims, hail liability, and NAIC solvency "
        "ratings mean for busy shoppers. Click our partner carrier links below to bundle cyber, "
        "flood, and telematics coverage in minutes and lock in lower rates before renewal."
    )

    # Confirm deterministic fallback misses cliché-free affiliate SEO slop (high score, low slop risk).
    det_slop = assess_candidate_quality(cliche_free_slop, [], goals=goals)
    assert det_slop.ai_slop_risk == "low"
    assert det_slop.goal_relevance_score >= 70

    recorded: list[dict[str, Any]] = []

    def _handler(body: dict[str, Any], _req: httpx.Request) -> httpx.Response:
        state = json.loads(body["state"])
        title = state["candidate_page"]["title"]
        if "NAIC" in title:
            return httpx.Response(
                200,
                json=make_systemone_choice_response(
                    {
                        "goal_relevant": ("yes", 0.94),
                        "ai_slop_risk": ("low", {"low": 0.93, "medium": 0.05, "high": 0.02}),
                        "plagiarism_risk": ("low", {"low": 0.96, "medium": 0.03, "high": 0.01}),
                    }
                ),
            )
        return httpx.Response(
            200,
            json=make_systemone_choice_response(
                {
                    "goal_relevant": ("no", 0.11),
                    "ai_slop_risk": ("high", {"low": 0.02, "medium": 0.07, "high": 0.91}),
                    "plagiarism_risk": ("low", {"low": 0.92, "medium": 0.06, "high": 0.02}),
                }
            ),
        )

    client = make_decision_client(test_settings, handler=_handler, recorded_requests=recorded)
    try:
        good = await assess_candidate_quality_with_decision(
            authoritative_text,
            [],
            decision_client=client,
            goals=goals,
            title="NAIC 2026 Property & Casualty Market Conduct Report",
            summary="Official 28-state market conduct report on catastrophe underwriting models.",
            published_at="2026-12-10T09:00:00Z",
        )
        assert good.goal_relevance_score == 94
        assert good.ai_slop_risk == "low"
        assert good.plagiarism_risk == "low"
        assert good.slop_signals == []
        assert "Decision-1.1" in good.rationale
        assert "p_relevant=0.94" in good.rationale

        bad = await assess_candidate_quality_with_decision(
            cliche_free_slop,
            [],
            decision_client=client,
            goals=goals,
            title="Best 2026 Homeowners Insurance Quotes — Save $420 Today",
            summary="Affiliate comparison guide for shoppers.",
        )
        assert bad.ai_slop_risk == "high"
        assert bad.plagiarism_risk == "low"
        assert bad.goal_relevance_score <= 35
        assert any("Decision-1.1" in sig and "high" in sig for sig in bad.slop_signals)
        assert "Decision-1.1" in bad.rationale

        assert len(recorded) == 2
        assert set(recorded[0]["body"]["questions"].keys()) == set(CANDIDATE_QUALITY_QUESTIONS.keys())
        req_state = json.loads(recorded[0]["body"]["state"])
        assert req_state["industry_focus"] == "Insurance Industry"
        assert req_state["language"] == "en"
        assert req_state["candidate_page"]["published_at"] == "2026-12-10T09:00:00Z"
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_assess_candidate_quality_with_decision_paraphrase_and_verbatim_floor(
    test_settings: Settings,
) -> None:
    corpus_doc = (
        "State insurance regulators across twenty jurisdictions expanded NAIC artificial intelligence "
        "governance examinations requiring property carriers to validate third-party underwriting "
        "algorithms, document actuarial fairness testing, and preserve audit trails for catastrophe "
        "pricing models submitted during commercial rate filings."
    )
    # Close paraphrase sharing domain vocabulary (high 4+-char Jaccard) but zero 5-word exact shingles.
    paraphrased_rewrite = (
        "Twenty regional insurance departments broadened artificial intelligence oversight audits "
        "obligating property insurers to verify external underwriting systems, record fairness "
        "validation studies, and retain documentation supporting catastrophe ratemaking models "
        "filed alongside commercial rate submissions across state jurisdictions."
    )

    recorded: list[dict[str, Any]] = []

    def _handler(body: dict[str, Any], _req: httpx.Request) -> httpx.Response:
        state = json.loads(body["state"])
        overlap = float(state["deterministic_overlap_ratio"])
        has_excerpts = bool(state.get("existing_corpus_excerpts"))
        if overlap == 0.0 and has_excerpts:
            # Paraphrase caught by Decision-1.1 despite 0% verbatim 5-gram overlap.
            return httpx.Response(
                200,
                json=make_systemone_choice_response(
                    {
                        "goal_relevant": ("yes", 0.78),
                        "ai_slop_risk": ("low", {"low": 0.86, "medium": 0.10, "high": 0.04}),
                        "plagiarism_risk": ("high", {"low": 0.03, "medium": 0.09, "high": 0.88}),
                    }
                ),
            )
        # Either verbatim copy (testing deterministic safety floor when Decision-1.1 returns "low")
        # or short clean page with no corpus excerpts (testing <20-word score cap <= 25).
        return httpx.Response(
            200,
            json=make_systemone_choice_response(
                {
                    "goal_relevant": ("yes", 0.91),
                    "ai_slop_risk": ("low", {"low": 0.92, "medium": 0.05, "high": 0.03}),
                    "plagiarism_risk": ("low", {"low": 0.90, "medium": 0.07, "high": 0.03}),
                }
            ),
        )

    client = make_decision_client(test_settings, handler=_handler, recorded_requests=recorded)
    try:
        # 1. Paraphrase: 0% 5-gram overlap, but Decision-1.1 flags plagiarism_risk="high".
        para = await assess_candidate_quality_with_decision(
            paraphrased_rewrite,
            [corpus_doc],
            decision_client=client,
            title="Broadened AI Oversight for Insurers",
        )
        assert para.max_overlap_ratio == 0.0
        assert para.plagiarism_risk == "high"
        assert para.goal_relevance_score <= 30
        para_state = json.loads(recorded[0]["body"]["state"])
        assert len(para_state["existing_corpus_excerpts"]) == 1
        assert "NAIC artificial intelligence" in para_state["existing_corpus_excerpts"][0]

        # 2. Verbatim safety floor (>= 0.45): forces plagiarism_risk="high" and score <= 30 even
        # though Decision-1.1 returned plagiarism_risk="low".
        verbatim = await assess_candidate_quality_with_decision(
            corpus_doc,
            [corpus_doc],
            decision_client=client,
            title="Copied Regulatory Bulletin",
        )
        assert verbatim.max_overlap_ratio >= 0.45
        assert verbatim.plagiarism_risk == "high"
        assert verbatim.goal_relevance_score <= 30
        assert any("floor" in sig.lower() for sig in verbatim.slop_signals)

        # 3. Effectively empty text (< 10 words) short-circuits without wasting a Decision-1.1 call.
        calls_before = len(recorded)
        tiny = await assess_candidate_quality_with_decision(
            "Insurance news update.",
            [corpus_doc],
            decision_client=client,
        )
        assert len(recorded) == calls_before
        assert tiny.ai_slop_risk == "high"
        assert tiny.goal_relevance_score == 0

        # 4. Short text (10..19 words) still calls Decision-1.1 and caps goal_relevance_score <= 25.
        short_text = (
            "State insurance regulators released updated underwriting guidance covering catastrophe "
            "reinsurance models and property claims validation benchmarks."
        )
        short_res = await assess_candidate_quality_with_decision(
            short_text,
            [],
            decision_client=client,
        )
        assert len(recorded) == calls_before + 1
        assert short_res.goal_relevance_score <= 25
    finally:
        await client.close()
