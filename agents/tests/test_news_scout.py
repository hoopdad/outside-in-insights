"""Tests for News Scout Web IQ (`web_search`) daily facet sweeps, guardrails, deduplication,
24h facet cooldowns, open companion candidate routing, chunking > 100 domains, leases, and eval trends.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_doubles import (
    make_decision_client,
    make_responses_web_search_payload,
    make_test_llm,
    make_test_web_search_client,
)

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.crawl_support import record_site_failure, record_site_success
from outside_in_agents.helpers.models import GoalConfig, SiteRecord
from outside_in_agents.helpers.storage import LocalFileStorageRepository, facet_key_for
from outside_in_agents.helpers.web_search_client import (
    chunk_domains,
    filter_and_build_evidence,
    parse_responses_payload,
)
from outside_in_agents.news_scout_workflow import run_news_scout


def _hybrid_json_output(evidence_items: list[dict[str, Any]]) -> str:
    bullets = "\n".join(f"- {item.get('claim', '')} ({item.get('url', '')})" for item in evidence_items)
    return f"{bullets or '- No new developments.'}\n```json\n{json.dumps({'evidence': evidence_items}, ensure_ascii=False)}\n```"


def test_responses_api_annotation_parsing_and_domain_chunking_over_100() -> None:
    # 1. Domain chunking enforces hard <= 100 API limit, normalizes www., deduplicates.
    raw_domains = [f"www.carrier-{idx:03d}.example.org" for idx in range(205)]
    raw_domains.append("carrier-000.example.org")  # duplicate after www. strip
    chunks = chunk_domains(raw_domains, max_chunk_size=100)
    assert len(chunks) == 3
    assert len(chunks[0]) == 100
    assert len(chunks[1]) == 100
    assert len(chunks[2]) == 5
    assert chunks[0][0] == "carrier-000.example.org"

    # 2. Responses payload parsing extracts url_citation, action.sources, queries, num_requests, tokens.
    payload = make_responses_web_search_payload(
        output_text=_hybrid_json_output(
            [
                {
                    "claim": "NAIC adopted updated AI governance bulletin guidance.",
                    "quote": "State regulators adopted updated AI model governance expectations.",
                    "url": "https://content.naic.org/newsroom/ai-bulletin-2026",
                    "title": "NAIC AI Governance Update",
                    "reported_published_at": "2026-12-10",
                    "development_hint": "NAIC AI governance bulletin",
                }
            ]
        ),
        url_citations=[
            {
                "url": "https://content.naic.org/newsroom/ai-bulletin-2026",
                "title": "NAIC AI Governance Update",
            }
        ],
        consulted_sources=[
            "https://content.naic.org/newsroom/ai-bulletin-2026",
            "https://www.iii.org/news-and-events/overview",
        ],
        search_queries=["NAIC AI governance bulletin 2026", "state insurance AI model audit"],
        num_requests=4,
        input_tokens=1420,
        output_tokens=510,
        reasoning_tokens=290,
    )
    parsed = parse_responses_payload(payload)
    assert parsed.web_search_requests == 4
    assert parsed.input_tokens == 1420
    assert parsed.output_tokens == 510
    assert parsed.reasoning_tokens == 290
    assert len(parsed.url_citations) == 1
    assert parsed.url_citations[0]["url"] == "https://content.naic.org/newsroom/ai-bulletin-2026"
    assert len(parsed.consulted_sources) == 2
    assert parsed.search_queries == ["NAIC AI governance bulletin 2026", "state insurance AI model audit"]


def test_deterministic_trusted_domain_and_url_citation_guardrails() -> None:
    trusted = ["www.naic.org", "iii.org", "www.swissre.com"]
    citations = [
        {"url": "https://content.naic.org/newsroom/ai-update?utm_source=openai", "title": "NAIC Update"},
        {"url": "https://www.iii.org/news/hail-2026", "title": "III Hail"},
        {"url": "https://not-naic.org/spoof", "title": "Spoof 1"},
        {"url": "https://naic.org.evil.com/spoof", "title": "Spoof 2"},
        {"url": "https://random-blog.example.net/rumor", "title": "Untrusted Blog"},
    ]
    candidates = [
        # Valid subdomain of naic.org (with utm_source fallback matching url_citation) -> KEPT
        {
            "claim": "NAIC expanded AI governance audits to 24 states.",
            "quote": "Twenty-four states now enforce AI governance bulletins.",
            "url": "https://content.naic.org/newsroom/ai-update",
            "title": "NAIC Update",
            "reported_published_at": "2026-12-10",
            "development_hint": "NAIC AI governance",
        },
        # Valid www. matching apex iii.org -> KEPT
        {
            "claim": "Severe convective storm hail losses exceeded $40B.",
            "quote": "U.S. hail insured losses exceeded $40B in 2026.",
            "url": "https://www.iii.org/news/hail-2026",
            "title": "III Hail",
            "reported_published_at": "2026-12-10",
            "development_hint": "Convective storm hail losses",
        },
        # Uncited URL even on trusted domain -> DROPPED as uncited
        {
            "claim": "Hallucinated Swiss Re report not in url_citation.",
            "quote": "Fabricated quote.",
            "url": "https://www.swissre.com/fabricated-page",
            "title": "Fabricated",
        },
        # Lookalike domain -> DROPPED as untrusted
        {
            "claim": "Lookalike not-naic.org claim.",
            "quote": "Lookalike quote.",
            "url": "https://not-naic.org/spoof",
            "title": "Spoof 1",
        },
        # Suffix-spoof domain -> DROPPED as untrusted
        {
            "claim": "Suffix spoof naic.org.evil.com claim.",
            "quote": "Suffix spoof quote.",
            "url": "https://naic.org.evil.com/spoof",
            "title": "Spoof 2",
        },
        # Plain untrusted domain -> DROPPED as untrusted
        {
            "claim": "Untrusted blog rumor.",
            "quote": "Untrusted rumor quote.",
            "url": "https://random-blog.example.net/rumor",
            "title": "Untrusted Blog",
        },
    ]

    filtered = filter_and_build_evidence(
        candidates=candidates,
        url_citations=citations,
        trusted_domains=trusted,
        facet="Regulatory shifts",
        sweep_run_id="sweep-guard-1",
        domain_to_site_id={"www.naic.org": "site-naic", "iii.org": "site-iii"},
        now=datetime(2026, 12, 11, 10, 0, tzinfo=UTC),
    )
    assert len(filtered.evidence) == 2
    assert {ev.domain for ev in filtered.evidence} == {"content.naic.org", "www.iii.org"}
    assert filtered.dropped_uncited_count == 1
    assert filtered.dropped_untrusted_count == 3
    assert all(ev.quote_source_label == "quoted by agent from source" for ev in filtered.evidence)


@pytest.mark.asyncio
async def test_news_scout_facet_sweep_guardrails_dedupe_companion_routing_and_chunking(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    try:
        await repo.ensure_seeded()
        # Add an excluded site to verify companion search filters out both trusted and excluded domains.
        await repo.save_site(
            SiteRecord(
                id="site-blocked",
                name="Blocked Content Mill",
                domain="blocked-mill.example.net",
                url="https://blocked-mill.example.net/",
                status="excluded",
                in_web_iq=False,
            )
        )
        # Configure > 100 trusted domains (105 total) to verify automatic allowed_domains chunking!
        existing_trusted = await repo.list_sites(status="trusted")
        extra_sites = [
            SiteRecord(
                id=f"site-extra-{idx:03d}",
                name=f"Trusted Insurer {idx}",
                domain=f"carrier-{idx:03d}.example.org",
                url=f"https://carrier-{idx:03d}.example.org/",
                status="trusted",
                in_web_iq=True,
            )
            for idx in range(96)
        ]
        await repo.save_sites([*existing_trusted, *extra_sites, (await repo.get_site("site-blocked"))])

        def _handler(kwargs: dict[str, Any], call_idx: int) -> dict[str, Any]:
            tools = kwargs.get("tools") or []
            ws = tools[0]
            filters = ws.get("filters")
            if filters and "allowed_domains" in filters:
                # Facet sweep chunks: chunk 0 returns 2 valid + 1 uncited + 1 untrusted; chunk 1 returns empty.
                if call_idx == 0:
                    return make_responses_web_search_payload(
                        output_text=_hybrid_json_output(
                            [
                                {
                                    "claim": "NAIC expanded AI governance audit requirements to 25 states.",
                                    "quote": "Twenty-five state departments adopted the NAIC AI model bulletin.",
                                    "url": "https://content.naic.org/newsroom/ai-bulletin-expansion-2026",
                                    "title": "NAIC AI Bulletin Expansion",
                                    "reported_published_at": "2026-12-10",
                                    "development_hint": "NAIC AI governance expansion",
                                },
                                {
                                    "claim": "Swiss Re estimates secondary peril losses hit $142B.",
                                    "quote": "Global insured losses from severe convective storms reached $142B.",
                                    "url": "https://www.swissre.com/institute/sigma-2026.html",
                                    "title": "Sigma Catastrophe Report 2026",
                                    "reported_published_at": "2026-12-10",
                                    "development_hint": "Secondary peril insured losses",
                                },
                                {
                                    "claim": "Uncited claim must be dropped.",
                                    "quote": "Not in url_citation annotations.",
                                    "url": "https://www.iii.org/uncited-claim",
                                    "title": "Uncited",
                                },
                                {
                                    "claim": "Untrusted domain claim must be dropped.",
                                    "quote": "From non-trusted domain.",
                                    "url": "https://untrusted-news.example.net/rumor",
                                    "title": "Untrusted",
                                },
                            ]
                        ),
                        url_citations=[
                            {
                                "url": "https://content.naic.org/newsroom/ai-bulletin-expansion-2026",
                                "title": "NAIC AI Bulletin Expansion",
                            },
                            {
                                "url": "https://www.swissre.com/institute/sigma-2026.html",
                                "title": "Sigma Catastrophe Report 2026",
                            },
                            {
                                "url": "https://untrusted-news.example.net/rumor",
                                "title": "Untrusted",
                            },
                        ],
                        consulted_sources=[
                            "https://content.naic.org/newsroom/ai-bulletin-expansion-2026",
                            "https://www.swissre.com/institute/sigma-2026.html",
                            "https://www.iii.org/news-and-events",
                        ],
                        num_requests=3,
                        input_tokens=1100,
                        output_tokens=400,
                        reasoning_tokens=200,
                    )
                return make_responses_web_search_payload(
                    output_text=_hybrid_json_output([]),
                    url_citations=[],
                    consulted_sources=[],
                    num_requests=1,
                    input_tokens=400,
                    output_tokens=80,
                    reasoning_tokens=40,
                )

            # Unrestricted Open Companion search: cites trusted, excluded, and two genuinely new domains!
            return make_responses_web_search_payload(
                output_text="Companion discovery results.",
                url_citations=[
                    {"url": "https://www.swissre.com/already-trusted", "title": "Already Trusted"},
                    {"url": "https://blocked-mill.example.net/spam", "title": "Excluded Mill"},
                    {"url": "https://www.ibhs.org/wildfire-science/", "title": "IBHS Wildfire Science"},
                    {"url": "https://www.casact.org/research/ai-pricing", "title": "CAS Actuarial Research"},
                ],
                num_requests=2,
                input_tokens=500,
                output_tokens=150,
                reasoning_tokens=50,
            )

        ws_client, fake_resp = make_test_web_search_client(test_settings, handler=_handler)
        llm, _chat = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True)
        t0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)

        run1 = await run_news_scout(
            test_settings,
            repo,
            web_search_client=ws_client,
            llm=llm,
            decision_client=decision,
            now=t0,
        )
        assert run1.status == "succeeded"
        assert run1.artifacts_created == 2
        assert run1.details["evidence_added"] == 2
        assert run1.details["deduped_count"] == 0
        assert run1.details["dropped_uncited"] == 1
        assert run1.details["dropped_untrusted"] == 1
        assert run1.details["domain_chunks"] == 2
        assert run1.details["web_search_requests"] == 4  # 3 + 1 across chunks
        assert run1.details["companion_web_search_requests"] == 2
        assert run1.details["companion_candidates_enqueued"] == 2
        assert set(run1.details["companion_candidate_domains"]) == {"www.ibhs.org", "www.casact.org"}

        # Verify Responses API calls: 2 chunked allowed_domains calls (<=100 each) + 1 unrestricted companion call!
        assert len(fake_resp.calls) == 3
        assert len(fake_resp.allowed_domains_calls[0] or []) == 100
        assert len(fake_resp.allowed_domains_calls[1] or []) == 6
        assert fake_resp.allowed_domains_calls[2] is None  # open companion search has NO domain filter!
        assert fake_resp.calls[0]["reasoning"] == {"effort": "medium"}
        assert fake_resp.calls[0]["include"] == ["web_search_call.action.sources"]
        assert fake_resp.calls[2]["reasoning"] == {"effort": "low"}

        # CRITICAL GUARDRAIL: Evidence Ledger contains ONLY the 2 trusted cited claims — ZERO companion domains!
        ledger = await repo.list_evidence()
        assert len(ledger) == 2
        assert {ev.domain for ev in ledger} == {"content.naic.org", "www.swissre.com"}
        assert all("ibhs.org" not in ev.url and "casact.org" not in ev.url for ev in ledger)

        # Companion candidate queue contains ONLY ibhs.org and casact.org (never trusted/excluded)!
        queued = await repo.list_companion_candidates(unconsumed_only=True)
        assert {c.domain for c in queued} == {"www.ibhs.org", "www.casact.org"}

        # FacetSweepRecord persisted with unclustered=False and accurate telemetry!
        sweep = await repo.get_sweep_run(run1.details["sweep_run_id"])
        assert sweep is not None
        assert sweep.clustered is False
        assert sweep.web_search_requests == 4
        assert sweep.companion_web_search_requests == 2
        assert sweep.domain_chunks == 2
        assert sweep.dropped_uncited_count == 1
        assert sweep.dropped_untrusted_count == 1
        assert sweep.deduped_count == 0
        assert sweep.consulted_sources_count == 3
        assert len(sweep.evidence_ids) == 2

        # Run again on the SAME facet with force=True: one identical claim (deduped!) + one NEW claim on same URL (kept!).
        def _handler_dedupe(kwargs: dict[str, Any], _idx: int) -> dict[str, Any]:
            ws = (kwargs.get("tools") or [{}])[0]
            if ws.get("filters"):
                return make_responses_web_search_payload(
                    output_text=_hybrid_json_output(
                        [
                            {
                                "claim": "NAIC expanded AI governance audit requirements to 25 states.",
                                "quote": "Twenty-five state departments adopted the NAIC AI model bulletin.",
                                "url": "https://content.naic.org/newsroom/ai-bulletin-expansion-2026",
                                "title": "NAIC AI Bulletin Expansion",
                                "reported_published_at": "2026-12-10",
                                "development_hint": "NAIC AI governance expansion",
                            },
                            {
                                "claim": "NAIC bulletin mandates third-party vendor governance attestations.",
                                "quote": "Insurers must document third-party AI vendor testing annually.",
                                "url": "https://content.naic.org/newsroom/ai-bulletin-expansion-2026",
                                "title": "NAIC AI Bulletin Expansion",
                                "reported_published_at": "2026-12-10",
                                "development_hint": "NAIC AI governance expansion",
                            },
                        ]
                    ),
                    url_citations=[
                        {
                            "url": "https://content.naic.org/newsroom/ai-bulletin-expansion-2026",
                            "title": "NAIC AI Bulletin Expansion",
                        }
                    ],
                    num_requests=2,
                )
            return make_responses_web_search_payload(
                output_text="Companion.", url_citations=[], num_requests=1
            )

        ws_dedupe, _ = make_test_web_search_client(test_settings, handler=_handler_dedupe)
        run2 = await run_news_scout(
            test_settings,
            repo,
            facets=[sweep.facet],
            force=True,
            web_search_client=ws_dedupe,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(hours=1),
        )
        assert run2.status == "succeeded"
        assert run2.details["evidence_added"] == 1
        assert run2.details["deduped_count"] == 1
        assert len(await repo.list_evidence()) == 3
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_news_scout_24h_facet_cooldown_oldest_first_round_robin_and_clean_idle(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    try:
        await repo.ensure_seeded()
        await repo.save_goals(
            GoalConfig(
                owner_name="Underwriting Lead",
                industry_focus="Insurance Industry",
                goals=["Facet Alpha: NAIC AI governance", "Facet Beta: Catastrophe reinsurance"],
                language="en",
            )
        )
        test_settings.facet_sweep_cooldown_hours = 24

        def _simple_handler(kwargs: dict[str, Any], _idx: int) -> dict[str, Any]:
            ws = (kwargs.get("tools") or [{}])[0]
            if ws.get("filters"):
                return make_responses_web_search_payload(
                    output_text=_hybrid_json_output(
                        [
                            {
                                "claim": f"Verified claim for call {_idx}.",
                                "quote": "Verbatim quote from trusted domain.",
                                "url": f"https://www.iii.org/news/story-{_idx}",
                                "title": f"Story {_idx}",
                                "reported_published_at": "2026-12-11",
                                "development_hint": f"Topic {_idx}",
                            }
                        ]
                    ),
                    url_citations=[
                        {"url": f"https://www.iii.org/news/story-{_idx}", "title": f"Story {_idx}"}
                    ],
                    num_requests=1,
                )
            return make_responses_web_search_payload(
                output_text="Companion.", url_citations=[], num_requests=1
            )

        ws_client, fake_resp = make_test_web_search_client(test_settings, handler=_simple_handler)
        decision_reqs: list[dict[str, Any]] = []
        llm, _chat = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True, recorded_requests=decision_reqs)
        t0 = datetime(2026, 12, 11, 8, 0, tzinfo=UTC)

        # Tick 1: sweeps ONLY Facet Alpha (1 facet per run).
        r1 = await run_news_scout(
            test_settings, repo, web_search_client=ws_client, llm=llm, decision_client=decision, now=t0
        )
        assert r1.status == "succeeded"
        assert r1.details["facet"] == "Facet Alpha: NAIC AI governance"

        # Tick 2 (+1m): Facet Alpha is in 24h cooldown -> sweeps Facet Beta!
        r2 = await run_news_scout(
            test_settings,
            repo,
            web_search_client=ws_client,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(minutes=1),
        )
        assert r2.status == "succeeded"
        assert r2.details["facet"] == "Facet Beta: Catastrophe reinsurance"

        # Tick 3 (+2m): BOTH facets are inside 24h cooldown -> clean non-error idle, ZERO WebSearch/Eval calls!
        calls_before = len(fake_resp.calls)
        evals_before = len(decision_reqs)
        r3 = await run_news_scout(
            test_settings,
            repo,
            web_search_client=ws_client,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(minutes=2),
        )
        assert r3.status == "succeeded"
        assert r3.evaluation is None
        assert r3.artifacts_created == 0
        assert r3.details["idle"] is True
        assert r3.details["nothing_to_do"] is True
        assert r3.details["reason"] == "no_due_facets"
        assert len(fake_resp.calls) == calls_before
        assert len(decision_reqs) == evals_before

        # Tick 4 (force=True at +3m): bypasses cooldown and picks oldest-swept (Facet Alpha)!
        r4 = await run_news_scout(
            test_settings,
            repo,
            force=True,
            web_search_client=ws_client,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(minutes=3),
        )
        assert r4.status == "succeeded"
        assert r4.details["facet"] == "Facet Alpha: NAIC AI governance"

        # Tick 5 (+24h + 2m after t0): Facet Beta (swept at t0+1m) is now oldest-swept AND due!
        r5 = await run_news_scout(
            test_settings,
            repo,
            web_search_client=ws_client,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(hours=24, minutes=2),
        )
        assert r5.status == "succeeded"
        assert r5.details["facet"] == "Facet Beta: Catastrophe reinsurance"

        cooldowns = await repo.get_facet_cooldowns()
        assert facet_key_for("Facet Alpha: NAIC AI governance") in cooldowns
        assert facet_key_for("Facet Beta: Catastrophe reinsurance") in cooldowns
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_news_scout_single_flight_lease_and_eval_retry_and_trends(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    try:
        await repo.ensure_seeded()
        t0 = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)
        assert await repo.acquire_workflow_lease("news_scout", "run-other-active", 300, now=t0) is True

        ws_client, fake_resp = make_test_web_search_client(test_settings)
        decision_reqs: list[dict[str, Any]] = []
        llm, _chat = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, pass_on_attempt=2, recorded_requests=decision_reqs)

        # Held lease skips cleanly with zero WebSearch/Eval calls and does NOT record an eval trend.
        skipped = await run_news_scout(
            test_settings,
            repo,
            web_search_client=ws_client,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(seconds=30),
        )
        assert skipped.status == "succeeded"
        assert skipped.evaluation is None
        assert skipped.details["skipped"] is True
        assert skipped.details["reason"] == "lease_held"
        assert fake_resp.calls == []
        assert decision_reqs == []
        assert (await repo.get_eval_trend_state("news_scout")).total_runs_recorded == 0

        # Release competing lease -> run succeeds on attempt 2 (proving MAF retry loop passes critique),
        # releases its own lease in finally, and records 1 eval trend outcome!
        await repo.release_workflow_lease("news_scout", "run-other-active", now=t0 + timedelta(seconds=50))
        active_run = await run_news_scout(
            test_settings,
            repo,
            web_search_client=ws_client,
            llm=llm,
            decision_client=decision,
            now=t0 + timedelta(seconds=60),
        )
        assert active_run.status == "succeeded"
        assert active_run.revisions == 1
        assert active_run.details["eval_trend"]["recorded"] is True
        assert await repo.list_active_leases(now=t0 + timedelta(seconds=65)) == []
        # 2 sweep attempts + 1 companion search = 3 Responses API calls; attempt 2 saw critique!
        assert len(fake_resp.calls) == 3
        assert "Revision feedback" in fake_resp.calls[1]["input"]

        trend = await repo.get_eval_trend_state("news_scout")
        assert trend.total_runs_recorded == 1
        assert trend.recent_runs[0].passed is True
    finally:
        await repo.close()


def test_site_failure_pause_and_recovery_helpers() -> None:
    site = SiteRecord(
        id="site-flaky",
        name="Flaky Journal",
        domain="flaky.example.org",
        url="https://flaky.example.org/news",
        status="trusted",
        in_web_iq=True,
    )
    day1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    s1 = record_site_failure(site, error_message="HTTP 504", now=day1, pause_threshold_days=3)
    assert s1.consecutive_error_days == 1 and not s1.paused
    s2 = record_site_failure(
        s1, error_message="HTTP 504", now=day1 + timedelta(days=1), pause_threshold_days=3
    )
    assert s2.consecutive_error_days == 2 and not s2.paused
    s3 = record_site_failure(
        s2, error_message="HTTP 504", now=day1 + timedelta(days=2), pause_threshold_days=3
    )
    assert s3.consecutive_error_days == 3 and s3.paused and s3.health_status == "paused"
    recovered = record_site_success(
        s3,
        new_urls=["https://flaky.example.org/news/post-1"],
        now_iso="2026-12-04T10:00:00Z",
        now=day1 + timedelta(days=3),
    )
    assert (
        recovered.paused is False and recovered.consecutive_error_days == 0 and recovered.last_error is None
    )


def test_malformed_urls_non_http_schemes_and_utm_dedupe_key() -> None:
    from outside_in_agents.helpers.citation_validator import (
        canonicalize_host,
        compute_evidence_dedupe_key,
        is_domain_trusted,
        normalize_url_for_citation_match,
    )

    # Malformed URLs return "" cleanly without raising ValueError.
    for bad_url in (
        "https://content.naic.org:abc/news",
        "https://[invalid-ipv6/news",
        "javascript://content.naic.org/%0aalert(1)",
        "ftp://content.naic.org/bulletin",
    ):
        assert canonicalize_host(bad_url) == ""
        assert normalize_url_for_citation_match(bad_url) == ""
        assert is_domain_trusted(bad_url, ["naic.org"]) == (False, None)

    # filter_and_build_evidence cleanly drops malformed & non-HTTP(S) URLs while keeping valid ones.
    valid_url = "https://content.naic.org/newsroom/ai-bulletin-2026"
    citations = [
        {"url": valid_url, "title": "NAIC AI Bulletin"},
        {"url": "https://content.naic.org:abc/news", "title": "Bad Port"},
        {"url": "https://[invalid-ipv6/news", "title": "Bad IPv6"},
        {"url": "javascript://content.naic.org/%0aalert(1)", "title": "JS Scheme"},
    ]
    candidates = [
        {
            "claim": "NAIC published updated AI governance bulletin guidance.",
            "quote": "State regulators issued updated AI governance guidance.",
            "url": valid_url,
            "title": "NAIC AI Bulletin",
        },
        {
            "claim": "Malformed port candidate should be dropped cleanly.",
            "quote": "Malformed port quote.",
            "url": "https://content.naic.org:abc/news",
        },
        {
            "claim": "Invalid IPv6 candidate should be dropped cleanly.",
            "quote": "Invalid IPv6 quote.",
            "url": "https://[invalid-ipv6/news",
        },
        {
            "claim": "Non-HTTP scheme candidate must be dropped.",
            "quote": "JS scheme quote.",
            "url": "javascript://content.naic.org/%0aalert(1)",
        },
    ]
    filtered = filter_and_build_evidence(
        candidates=candidates,
        url_citations=citations,
        trusted_domains=["naic.org"],
        facet="Regulatory shifts",
        sweep_run_id="sweep-malformed-1",
        now=datetime(2026, 12, 11, 10, 0, tzinfo=UTC),
    )
    assert len(filtered.evidence) == 1
    assert filtered.evidence[0].url == valid_url
    assert filtered.dropped_invalid_count == 3

    # compute_evidence_dedupe_key strips utm_* parameters so provider-tagged URLs dedupe identically.
    claim = "NAIC expanded AI governance audits to 25 states."
    assert compute_evidence_dedupe_key(
        "https://content.naic.org/newsroom/ai-update?utm_source=openai", claim
    ) == compute_evidence_dedupe_key("https://content.naic.org/newsroom/ai-update", claim)
    assert compute_evidence_dedupe_key(
        "https://content.naic.org/newsroom/ai-update?id=42&utm_source=openai&utm_medium=web", claim
    ) == compute_evidence_dedupe_key("https://content.naic.org/newsroom/ai-update?id=42", claim)


@pytest.mark.asyncio
async def test_news_scout_companion_search_failure_persists_sweep_and_cooldown(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    try:
        await repo.ensure_seeded()

        def _failing_companion_handler(kwargs: dict[str, Any], _idx: int) -> dict[str, Any]:
            ws = (kwargs.get("tools") or [{}])[0]
            if ws.get("filters"):
                return make_responses_web_search_payload(
                    output_text=_hybrid_json_output(
                        [
                            {
                                "claim": "NAIC finalized AI vendor governance attestations.",
                                "quote": "Carriers must maintain annual AI vendor attestations.",
                                "url": "https://content.naic.org/newsroom/ai-vendor-attestations",
                                "title": "NAIC AI Vendor Attestations",
                                "reported_published_at": "2026-12-11",
                                "development_hint": "NAIC AI vendor attestations",
                            }
                        ]
                    ),
                    url_citations=[
                        {
                            "url": "https://content.naic.org/newsroom/ai-vendor-attestations",
                            "title": "NAIC AI Vendor Attestations",
                        }
                    ],
                    num_requests=2,
                )
            raise RuntimeError("transient companion search outage")

        ws_client, _ = make_test_web_search_client(test_settings, handler=_failing_companion_handler)
        llm, _ = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True)
        t0 = datetime(2026, 12, 11, 16, 0, tzinfo=UTC)

        run = await run_news_scout(
            test_settings,
            repo,
            web_search_client=ws_client,
            llm=llm,
            decision_client=decision,
            now=t0,
        )
        assert run.status == "succeeded"
        assert run.details["evidence_added"] == 1
        assert run.details["companion_candidates_enqueued"] == 0
        assert "transient companion search outage" in (run.details.get("companion_search_error") or "")

        # Evidence is NOT orphaned: FacetSweepRecord & facet cooldown MUST both be persisted!
        ledger = await repo.list_evidence()
        assert len(ledger) == 1
        sweep = await repo.get_sweep_run(run.details["sweep_run_id"])
        assert sweep is not None
        assert sweep.clustered is False
        assert sweep.evidence_ids == [ledger[0].id]
        assert sweep.companion_candidate_domains == []

        cooldowns = await repo.get_facet_cooldowns()
        assert sweep.facet_key in cooldowns
        assert cooldowns[sweep.facet_key].last_sweep_run_id == sweep.id
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_news_scout_companion_search_excludes_paused_and_unselected_trusted_domains(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    try:
        await repo.ensure_seeded()
        await repo.save_site(
            SiteRecord(
                id="site-paused-trusted",
                name="Paused Trusted Journal",
                domain="paused-trusted.example.org",
                url="https://paused-trusted.example.org/",
                status="trusted",
                in_web_iq=True,
                paused=True,
            )
        )
        existing_sites = await repo.list_sites(status="trusted")
        selected_site = next(s for s in existing_sites if not s.paused and s.in_web_iq)
        unselected_site = next(
            s for s in existing_sites if not s.paused and s.in_web_iq and s.id != selected_site.id
        )

        def _handler(kwargs: dict[str, Any], _idx: int) -> dict[str, Any]:
            ws = (kwargs.get("tools") or [{}])[0]
            if ws.get("filters"):
                return make_responses_web_search_payload(
                    output_text=_hybrid_json_output([]),
                    url_citations=[],
                    num_requests=1,
                )
            return make_responses_web_search_payload(
                output_text="Companion search results.",
                url_citations=[
                    {"url": "https://paused-trusted.example.org/brief", "title": "Paused Trusted"},
                    {"url": f"https://{unselected_site.domain}/news", "title": "Unselected Trusted"},
                    {"url": "https://www.ibhs.org/wildfire-science", "title": "IBHS Wildfire Science"},
                ],
                num_requests=1,
            )

        ws_client, fake_resp = make_test_web_search_client(test_settings, handler=_handler)
        llm, _ = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True)
        t0 = datetime(2026, 12, 11, 17, 0, tzinfo=UTC)

        run = await run_news_scout(
            test_settings,
            repo,
            site_ids=[selected_site.id],
            web_search_client=ws_client,
            llm=llm,
            decision_client=decision,
            now=t0,
        )
        assert run.status == "succeeded"
        # Active facet sweep uses ONLY the explicitly selected active trusted site.
        assert len(fake_resp.allowed_domains_calls[0] or []) == 1
        # Companion search excludes BOTH the paused trusted site and the unselected trusted site!
        queued = await repo.list_companion_candidates(unconsumed_only=True)
        assert {c.domain for c in queued} == {"www.ibhs.org"}
        assert run.details["companion_candidate_domains"] == ["www.ibhs.org"]
    finally:
        await repo.close()
