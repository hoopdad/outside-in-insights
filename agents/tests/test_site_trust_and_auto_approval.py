"""Tests for Trusted Site Scout auto-approval rules (.gov, Fortune 500 SSL<->.gov filing, trusted parent)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from test_doubles import make_decision_client, make_systemone_choice_response, make_test_llm

from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.models import CrawlItem, SiteRecord
from outside_in_agents.helpers.site_trust import (
    TLSCertificateInfo,
    evaluate_site_auto_approval,
    is_verified_gov_domain,
    verify_fortune500_ssl_against_gov_filing,
)
from outside_in_agents.helpers.storage import LocalFileStorageRepository
from outside_in_agents.helpers.web_crawler import (
    FetchedPage,
    WebCrawler,
    assess_candidate_quality,
)
from outside_in_agents.helpers.web_iq_tools import build_trusted_site_scout_web_tools
from outside_in_agents.trusted_site_scout_workflow import run_trusted_site_scout


class _SpyWebIQSyncClient(FoundryIQClient):
    """Records sync_web_iq_domains calls to verify immediate Web IQ synchronization."""

    def __init__(self, settings: Settings, storage: LocalFileStorageRepository) -> None:
        super().__init__(settings, storage=storage)
        self.sync_calls: list[tuple[list[str], list[str]]] = []

    async def sync_web_iq_domains(
        self,
        allowed_domains: list[str],
        blocked_domains: list[str] | None = None,
    ) -> dict:
        self.sync_calls.append((list(allowed_domains), list(blocked_domains or [])))
        return await super().sync_web_iq_domains(allowed_domains, blocked_domains)


class _MockCrawler(WebCrawler):
    def __init__(self, pages: dict[str, FetchedPage]) -> None:
        super().__init__(resolve_dns=False)
        self._pages = pages

    async def fetch_page(self, url: str) -> FetchedPage:
        if url not in self._pages:
            raise KeyError(f"Unexpected URL {url}")
        return self._pages[url]


@pytest.mark.parametrize(
    "valid_gov",
    [
        "sec.gov",
        "www.fema.gov",
        "ready.gov",
        "treasury.gov",
        "nist.gov",
        "noaa.gov",
        "https://www.fema.gov/press-releases",
        "https://home.treasury.gov/policy-issues/financial-markets-financial-institutions-and-fiscal-service/federal-insurance-office",
    ],
)
def test_is_verified_gov_domain_accepts_authentic_gov_hosts(valid_gov: str) -> None:
    assert is_verified_gov_domain(valid_gov) is True


@pytest.mark.parametrize(
    "spoof_or_invalid",
    [
        "mygov.com",
        "sec.gov.attacker.com",
        "gov.example.org",
        "sec.gov.co.uk",
        "gov",
        "",
        "127.0.0.1",
        "https://169.254.169.254/sec.gov",
        "xn--fema-spoof.gov",
        "https://user:pass@sec.gov/edgar",
        "ftp://www.fema.gov/data",
        "https://fema.gov.evil.net/",
    ],
)
def test_is_verified_gov_domain_rejects_spoofs_and_invalid_hosts(spoof_or_invalid: str) -> None:
    assert is_verified_gov_domain(spoof_or_invalid) is False


@pytest.mark.asyncio
async def test_fortune500_ssl_cert_matches_gov_filing_and_rejects_mismatches() -> None:
    valid_cert = TLSCertificateInfo(
        hostname="newsroom.travelers.com",
        organization="The Travelers Companies, Inc.",
        common_name="newsroom.travelers.com",
        san_dns_names=("newsroom.travelers.com", "*.travelers.com"),
        issuer_org="DigiCert Inc",
        verified=True,
    )
    sec_filing = [
        {
            "url": "https://www.sec.gov/edgar/browse/?CIK=0000086312",
            "title": "THE TRAVELERS COMPANIES, INC. — Form 10-K Annual Report",
            "snippet": "SEC EDGAR corporate filing for The Travelers Companies, Inc.",
        }
    ]

    # 1. Legitimate match passes
    ok = await verify_fortune500_ssl_against_gov_filing(
        "https://newsroom.travelers.com/press-releases",
        cert_info=valid_cert,
        filing_evidence=sec_filing,
    )
    assert ok.eligible is True
    assert ok.rule == "fortune500_ssl_gov_filing"
    assert ok.ssl_cert_org == "The Travelers Companies, Inc."
    assert ok.gov_filing_reference == "https://www.sec.gov/edgar/browse/?CIK=0000086312"

    # 2. Mismatched TLS certificate organization is rejected
    wrong_org_cert = TLSCertificateInfo(
        hostname="newsroom.travelers.com",
        organization="Acme Impostor Holdings LLC",
        common_name="newsroom.travelers.com",
        san_dns_names=("newsroom.travelers.com",),
        verified=True,
    )
    bad_org = await verify_fortune500_ssl_against_gov_filing(
        "https://newsroom.travelers.com/press-releases",
        cert_info=wrong_org_cert,
        filing_evidence=sec_filing,
    )
    assert bad_org.eligible is False
    assert bad_org.rule is None

    # 3. DV certificate without Subject Organization is rejected
    dv_cert = TLSCertificateInfo(
        hostname="newsroom.travelers.com",
        organization=None,
        common_name="newsroom.travelers.com",
        san_dns_names=("newsroom.travelers.com",),
        verified=True,
    )
    bad_dv = await verify_fortune500_ssl_against_gov_filing(
        "https://newsroom.travelers.com/press-releases",
        cert_info=dv_cert,
        filing_evidence=sec_filing,
    )
    assert bad_dv.eligible is False

    # 4. Spoofed non-.gov filing URL is rejected
    spoof_filing = [
        {
            "url": "https://sec.gov.attacker.com/edgar/travelers",
            "title": "The Travelers Companies, Inc.",
            "snippet": "Fake filing on attacker domain",
        }
    ]
    bad_filing = await verify_fortune500_ssl_against_gov_filing(
        "https://newsroom.travelers.com/press-releases",
        cert_info=valid_cert,
        filing_evidence=spoof_filing,
    )
    assert bad_filing.eligible is False

    # 5. Non-Fortune-500 domain is rejected
    non_f500 = await verify_fortune500_ssl_against_gov_filing(
        "https://small-blog.example.org/post",
        cert_info=valid_cert,
        filing_evidence=sec_filing,
    )
    assert non_f500.eligible is False


@pytest.mark.asyncio
async def test_evaluate_site_auto_approval_blocks_ssrf_even_when_parent_trusts_links() -> None:
    parent = SiteRecord(
        id="site-swissre",
        name="Swiss Re Institute",
        domain="www.swissre.com",
        url="https://www.swissre.com/",
        status="trusted",
        in_web_iq=True,
        trust_linked_sites=True,
    )
    ssrf_res = await evaluate_site_auto_approval("http://169.254.169.254/latest", parent_site=parent)
    assert ssrf_res.eligible is False


@pytest.mark.asyncio
async def test_trusted_site_scout_auto_approves_gov_fortune500_and_trusted_parent_links_and_syncs_web_iq(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    # Enable `trust_linked_sites=True` on Swiss Re Institute only.
    swissre = await seeded_storage.get_site("site-swissre")
    assert swissre is not None
    await seeded_storage.save_site(swissre.model_copy(update={"trust_linked_sites": True}))

    gov_url = "https://www.ready.gov/wildfires"
    f500_url = "https://newsroom.travelers.com/catastrophe-report"
    parent_linked_url = "https://ibhs-linked.example.org/hail-standard"
    parent_slop_url = "https://slop-linked.example.net/spam"
    regular_url = "https://actuarial-journal.example.org/paper"

    # Crawl from III (trust_linked_sites=False) linking .gov, Fortune 500, and regular candidate.
    await seeded_storage.save_crawl_item(
        CrawlItem(
            id="crawl-iii-auto-test",
            site_id="site-iii",
            site_name="Insurance Information Institute",
            url="https://www.iii.org/news-and-events/auto-trust-test",
            title="Industry Resilience Roundup",
            published_at="2026-12-10T09:00:00Z",
            crawled_at="2026-12-10T09:05:00Z",
            summary="Roundup citing federal, Fortune 500, and actuarial sources.",
            full_text="Catastrophe underwriting resilience and regulatory disclosures.",
            outbound_links=[gov_url, f500_url, regular_url],
            processed_by_researcher=True,
        )
    )
    # Crawl from Swiss Re (trust_linked_sites=True) linking a clean site and an AI-slop farm.
    await seeded_storage.save_crawl_item(
        CrawlItem(
            id="crawl-swissre-parent-trust",
            site_id="site-swissre",
            site_name="Swiss Re Institute",
            url="https://www.swissre.com/institute/research/parent-trust-links",
            title="Hail Mitigation Standards",
            published_at="2026-12-10T10:00:00Z",
            crawled_at="2026-12-10T10:05:00Z",
            summary="Testing standards from partner laboratories.",
            full_text="Hail impact testing reduces residential roof claims.",
            outbound_links=[parent_linked_url, parent_slop_url],
            processed_by_researcher=True,
        )
    )

    clean_insurance_text = (
        "Empirical 2026 insurance underwriting and actuarial catastrophe studies measure how Class A "
        "impact-resistant roofing, wildfire perimeter buffers, and updated reinsurance retentions "
        "cut property claims severity by 32% and improve policyholder combined ratios."
    )
    crawler = _MockCrawler(
        {
            gov_url: FetchedPage(
                url=gov_url,
                final_url=gov_url,
                status_code=200,
                title="Ready.gov Wildfire Preparedness",
                summary="Official federal wildfire preparedness and home mitigation guidance.",
                text=clean_insurance_text,
            ),
            f500_url: FetchedPage(
                url=f500_url,
                final_url=f500_url,
                status_code=200,
                title="Travelers Catastrophe & Risk Newsroom",
                summary="Travelers research on severe convective storm and wildfire underwriting trends.",
                text=clean_insurance_text,
            ),
            parent_linked_url: FetchedPage(
                url=parent_linked_url,
                final_url=parent_linked_url,
                status_code=200,
                title="IBHS Hail Standard Lab",
                summary="Independent building-science hail impact testing for homeowners insurers.",
                text=clean_insurance_text,
            ),
            parent_slop_url: FetchedPage(
                url=parent_slop_url,
                final_url=parent_slop_url,
                status_code=200,
                title="Synergy Insurance Tips",
                summary="AI slop farm.",
                text=(
                    "In today's fast-paced world, we delve into the realm of insurance to unlock the full potential of "
                    "modern risk. It is a game-changer for businesses everywhere to harness the power of synergy and "
                    "revolutionize the landscape. In conclusion, it is clear that this is a testament to the transformative."
                ),
            ),
            regular_url: FetchedPage(
                url=regular_url,
                final_url=regular_url,
                status_code=200,
                title="Independent Actuarial Journal",
                summary="Peer-reviewed actuarial loss reserving research.",
                text=clean_insurance_text,
            ),
        }
    )

    spy_fiq = _SpyWebIQSyncClient(test_settings, seeded_storage)
    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_trusted_site_scout(
        test_settings,
        seeded_storage,
        max_candidates=10,
        foundry_iq=spy_fiq,
        llm=llm,
        decision_client=decision,
        crawler=crawler,
        cert_overrides={
            "newsroom.travelers.com": TLSCertificateInfo(
                hostname="newsroom.travelers.com",
                organization="The Travelers Companies, Inc.",
                common_name="newsroom.travelers.com",
                san_dns_names=("newsroom.travelers.com", "*.travelers.com"),
                verified=True,
            )
        },
        filing_evidence_overrides={
            "newsroom.travelers.com": [
                {
                    "url": "https://www.sec.gov/edgar/browse/?CIK=0000086312",
                    "title": "The Travelers Companies, Inc. Form 10-K",
                    "snippet": "Official SEC EDGAR filing for The Travelers Companies, Inc.",
                }
            ]
        },
    )

    assert run.status == "succeeded"
    assert run.details["auto_approved_count"] == 3
    assert run.details["suggestions_saved"] == 1
    assert run.details["web_iq_mode"] == "foundry_responses_web_search"
    assert run.details["allowed_domains_updated"] is True
    assert run.details["web_iq_synced"] is True
    # Retired Azure AI Search Web KS sync is NO LONGER called; trusted sites with in_web_iq=True
    # automatically feed News Scout's Web IQ `filters.allowed_domains`!
    assert len(spy_fiq.sync_calls) == 0

    trusted_by_domain = {s.domain: s for s in await seeded_storage.list_sites(status="trusted")}
    suggested_by_domain = {s.domain: s for s in await seeded_storage.list_sites(status="suggested")}

    # 1. .gov auto-approved & included in Web IQ allowed_domains
    assert "www.ready.gov" in trusted_by_domain
    assert trusted_by_domain["www.ready.gov"].auto_approved is True
    assert trusted_by_domain["www.ready.gov"].auto_approval_rule == "gov_domain"
    assert trusted_by_domain["www.ready.gov"].in_web_iq is True
    assert trusted_by_domain["www.ready.gov"].trust_depth == 0

    # 2. Fortune 500 SSL <-> .gov filing auto-approved & included in Web IQ allowed_domains
    assert "newsroom.travelers.com" in trusted_by_domain
    assert trusted_by_domain["newsroom.travelers.com"].auto_approved is True
    assert trusted_by_domain["newsroom.travelers.com"].auto_approval_rule == "fortune500_ssl_gov_filing"
    assert trusted_by_domain["newsroom.travelers.com"].in_web_iq is True
    assert trusted_by_domain["newsroom.travelers.com"].ssl_cert_org == "The Travelers Companies, Inc."
    assert trusted_by_domain["newsroom.travelers.com"].gov_filing_reference == (
        "https://www.sec.gov/edgar/browse/?CIK=0000086312"
    )

    # 3. Parent trust_linked_sites=True auto-approved & included in Web IQ allowed_domains with trust_depth=1
    assert "ibhs-linked.example.org" in trusted_by_domain
    parent_child = trusted_by_domain["ibhs-linked.example.org"]
    assert parent_child.auto_approved is True
    assert parent_child.auto_approval_rule == "linked_from_trusted_parent"
    assert parent_child.in_web_iq is True
    assert parent_child.trusted_via_parent_site_id == "site-swissre"
    assert parent_child.trusted_via_parent_name == "Swiss Re Institute"
    assert parent_child.trust_depth == 1

    # 4. Regular non-auto-approved site stays suggested for owner review
    assert "actuarial-journal.example.org" in suggested_by_domain
    assert suggested_by_domain["actuarial-journal.example.org"].auto_approved is False
    assert suggested_by_domain["actuarial-journal.example.org"].in_web_iq is False

    # 5. AI-slop site STILL rejected even though parent has trust_linked_sites=True!
    assert "slop-linked.example.net" not in trusted_by_domain
    assert "slop-linked.example.net" not in suggested_by_domain


@pytest.mark.asyncio
async def test_trust_propagation_blocks_depth_two_and_sets_depth_one(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    depth_zero_parent = SiteRecord(
        id="site-depth-0",
        name="Root Trusted Institute",
        domain="root-trusted.example.org",
        url="https://root-trusted.example.org/",
        status="trusted",
        in_web_iq=True,
        trust_linked_sites=True,
        trust_depth=0,
    )
    depth_one_parent = SiteRecord(
        id="site-depth-1",
        name="Child Auto-Approved Lab",
        domain="child-lab.example.org",
        url="https://child-lab.example.org/",
        status="trusted",
        in_web_iq=True,
        trust_linked_sites=True,
        trust_depth=1,
        auto_approved=True,
        auto_approval_rule="linked_from_trusted_parent",
        trusted_via_parent_site_id="site-depth-0",
        trusted_via_parent_name="Root Trusted Institute",
    )

    # Unit checks: depth-0 promotes to depth-1; depth-1 is blocked from promoting depth-2.
    ok_child = await evaluate_site_auto_approval(
        "https://first-hop.example.org/study",
        parent_site=depth_zero_parent,
        settings=test_settings,
        existing_sites=[depth_zero_parent],
    )
    assert ok_child.eligible is True
    assert ok_child.rule == "linked_from_trusted_parent"
    assert ok_child.trust_depth == 1

    blocked_grandchild = await evaluate_site_auto_approval(
        "https://second-hop.example.org/study",
        parent_site=depth_one_parent,
        settings=test_settings,
        existing_sites=[depth_zero_parent, depth_one_parent],
    )
    assert blocked_grandchild.eligible is False
    assert blocked_grandchild.rule is None
    assert "depth" in blocked_grandchild.reason.lower()

    # End-to-end check: depth-1 parent's outbound link is downgraded to owner-review `suggested`.
    await seeded_storage.save_site(depth_zero_parent)
    await seeded_storage.save_site(depth_one_parent)
    grandchild_url = "https://grandchild-research.example.org/actuarial-report"
    await seeded_storage.save_crawl_item(
        CrawlItem(
            id="crawl-depth1-001",
            site_id=depth_one_parent.id,
            site_name=depth_one_parent.name,
            url="https://child-lab.example.org/digest",
            title="Child Lab Digest",
            published_at="2026-12-10T10:00:00Z",
            crawled_at="2026-12-10T10:05:00Z",
            summary="Outbound links from depth-1 child site.",
            full_text="Catastrophe underwriting mitigation analysis.",
            outbound_links=[grandchild_url],
            processed_by_researcher=True,
        )
    )
    crawler = _MockCrawler(
        {
            grandchild_url: FetchedPage(
                url=grandchild_url,
                final_url=grandchild_url,
                status_code=200,
                title="Grandchild Actuarial Research",
                summary="Independent catastrophe underwriting and combined ratio study.",
                text=(
                    "Empirical 2026 insurance underwriting and actuarial catastrophe research analyzes how "
                    "Class A impact-resistant roofing, wildfire perimeter buffers, and updated reinsurance "
                    "attachment layers cut residential property claims severity by 32% and improve "
                    "homeowners policyholder combined ratios across catastrophe-exposed state markets."
                ),
            )
        }
    )
    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_trusted_site_scout(
        test_settings,
        seeded_storage,
        max_candidates=5,
        llm=llm,
        decision_client=decision,
        crawler=crawler,
    )
    assert run.status == "succeeded"
    assert run.details["auto_approved_count"] == 0
    assert run.details["suggestions_saved"] == 1

    suggested = {s.domain: s for s in await seeded_storage.list_sites(status="suggested")}
    assert "grandchild-research.example.org" in suggested
    assert suggested["grandchild-research.example.org"].auto_approved is False
    assert suggested["grandchild-research.example.org"].in_web_iq is False
    assert suggested["grandchild-research.example.org"].trust_depth == 0


@pytest.mark.asyncio
async def test_trust_propagation_enforces_max_linked_sites_per_parent_cap(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    test_settings.max_linked_sites_per_parent = 2
    parent = SiteRecord(
        id="site-cap-parent",
        name="Capped Parent Authority",
        domain="capped-parent.example.org",
        url="https://capped-parent.example.org/",
        status="trusted",
        in_web_iq=True,
        trust_linked_sites=True,
        trust_depth=0,
    )
    existing_children = [
        SiteRecord(
            id=f"site-existing-child-{idx}",
            name=f"Existing Child {idx}",
            domain=f"existing-child-{idx}.example.org",
            url=f"https://existing-child-{idx}.example.org/",
            status="trusted",
            in_web_iq=True,
            trust_depth=1,
            auto_approved=True,
            auto_approval_rule="linked_from_trusted_parent",
            trusted_via_parent_site_id=parent.id,
            trusted_via_parent_name=parent.name,
        )
        for idx in (1, 2)
    ]

    # Unit check: at cap (2/2), additional candidate is downgraded rather than auto-approved.
    at_cap = await evaluate_site_auto_approval(
        "https://over-cap.example.org/report",
        parent_site=parent,
        settings=test_settings,
        existing_sites=[parent, *existing_children],
    )
    assert at_cap.eligible is False
    assert at_cap.rule is None
    assert "max_linked_sites_per_parent=2" in at_cap.reason

    # Below cap (1/2) is allowed.
    below_cap = await evaluate_site_auto_approval(
        "https://under-cap.example.org/report",
        parent_site=parent,
        settings=test_settings,
        existing_sites=[parent, existing_children[0]],
    )
    assert below_cap.eligible is True
    assert below_cap.rule == "linked_from_trusted_parent"
    assert below_cap.trust_depth == 1

    # End-to-end check: parent links 3 clean candidates in one batch with cap=2 -> 2 trusted, 1 suggested!
    await seeded_storage.save_site(parent)
    urls = [
        "https://linked-one.example.org/study",
        "https://linked-two.example.org/study",
        "https://linked-three.example.org/study",
    ]
    await seeded_storage.save_crawl_item(
        CrawlItem(
            id="crawl-cap-001",
            site_id=parent.id,
            site_name=parent.name,
            url="https://capped-parent.example.org/roundup",
            title="Parent Outbound Roundup",
            published_at="2026-12-10T11:00:00Z",
            crawled_at="2026-12-10T11:05:00Z",
            summary="Three outbound research partners.",
            full_text="Property insurance catastrophe underwriting research.",
            outbound_links=urls,
            processed_by_researcher=True,
        )
    )
    clean_text = (
        "Empirical 2026 insurance underwriting and actuarial catastrophe research measures how Class A "
        "impact-resistant roofing, wildfire perimeter buffers, and updated reinsurance retention "
        "adjustments cut residential property claims severity by 32% and improve policyholder combined ratios."
    )
    crawler = _MockCrawler(
        {
            u: FetchedPage(
                url=u,
                final_url=u,
                status_code=200,
                title=f"Partner Lab {idx}",
                summary="Property underwriting and catastrophe research.",
                text=clean_text,
            )
            for idx, u in enumerate(urls, start=1)
        }
    )
    llm, _ = make_test_llm(test_settings)
    decision = make_decision_client(test_settings, always_pass=True)

    run = await run_trusted_site_scout(
        test_settings,
        seeded_storage,
        max_candidates=10,
        llm=llm,
        decision_client=decision,
        crawler=crawler,
    )
    assert run.status == "succeeded"
    assert run.details["auto_approved_count"] == 2
    assert run.details["suggestions_saved"] == 1

    trusted = {s.domain: s for s in await seeded_storage.list_sites(status="trusted")}
    suggested = {s.domain: s for s in await seeded_storage.list_sites(status="suggested")}
    assert "linked-one.example.org" in trusted and trusted["linked-one.example.org"].trust_depth == 1
    assert "linked-two.example.org" in trusted and trusted["linked-two.example.org"].trust_depth == 1
    assert "linked-three.example.org" in suggested
    assert suggested["linked-three.example.org"].auto_approved is False
    assert suggested["linked-three.example.org"].trust_depth == 0


@pytest.mark.asyncio
async def test_trusted_site_scout_consumes_companion_candidates_via_web_search_client(
    test_settings: Settings,
    work_dir: Path,
) -> None:
    import json
    from datetime import UTC, datetime

    from test_doubles import make_responses_web_search_payload, make_test_web_search_client

    from outside_in_agents.helpers.models import CompanionCandidateRecord

    repo = LocalFileStorageRepository(work_dir, settings=test_settings)
    try:
        await repo.ensure_seeded()
        test_settings.allow_direct_internet = False
        now = datetime(2026, 12, 11, 16, 0, tzinfo=UTC)

        await repo.enqueue_companion_candidates(
            [
                CompanionCandidateRecord(
                    domain="www.nist.gov",
                    url="https://www.nist.gov/itl/ai-risk-management-framework",
                    title="NIST AI Risk Management Framework",
                    facet="Stay informed on major regulatory shifts and AI governance standards.",
                    sweep_run_id="sweep-comp-001",
                    discovered_at=now,
                )
            ]
        )

        inspect_payload = make_responses_web_search_payload(
            output_text=(
                "- NIST publishes AI Risk Management Framework standards (https://www.nist.gov/itl/ai-risk-management-framework).\n"
                "```json\n"
                + json.dumps(
                    {
                        "title": "NIST AI Risk Management Framework",
                        "summary": "Official federal AI governance and actuarial model risk guidelines for insurance underwriters.",
                        "sample_excerpt": (
                            "NIST's AI Risk Management Framework guides insurance underwriting, claims modeling, "
                            "catastrophe analytics, and regulatory AI governance audits across regulated carriers."
                        ),
                        "editorial_assessment": "Authoritative federal primary standards body.",
                    }
                )
                + "\n```"
            ),
            url_citations=[
                {
                    "url": "https://www.nist.gov/itl/ai-risk-management-framework",
                    "title": "NIST AI Risk Management Framework",
                }
            ],
            num_requests=1,
        )
        ws_client, fake_resp = make_test_web_search_client(test_settings, responses=[inspect_payload])
        llm, _ = make_test_llm(test_settings)
        decision = make_decision_client(test_settings, always_pass=True)

        run = await run_trusted_site_scout(
            test_settings,
            repo,
            max_items=1,
            web_search_client=ws_client,
            llm=llm,
            decision_client=decision,
            now=now,
        )
        assert run.status == "succeeded"
        assert run.artifacts_created == 1
        assert run.details["auto_approved_count"] == 1
        assert run.details["companion_candidates_inspected"] == 1
        assert "www.nist.gov" in run.details["companion_candidates_consumed"]
        assert fake_resp.allowed_domains_calls == [["nist.gov"]]

        # Approved .gov companion site is persisted as trusted + in_web_iq=True (allowed_domains).
        trusted = {s.domain: s for s in await repo.list_sites(status="trusted")}
        assert "www.nist.gov" in trusted
        assert trusted["www.nist.gov"].in_web_iq is True
        assert trusted["www.nist.gov"].auto_approved is True
        assert trusted["www.nist.gov"].auto_approval_rule == "gov_domain"

        # Companion candidate is now marked consumed!
        assert await repo.list_companion_candidates(unconsumed_only=True) == []
        all_comp = await repo.list_companion_candidates(unconsumed_only=False)
        assert len(all_comp) == 1 and all_comp[0].consumed_at is not None

        # CandidateInspectionRecord preserves source_kind="companion_search" and discovered_from_facet.
        inspections = await repo.get_candidate_inspections()
        assert "www.nist.gov" in inspections
        assert inspections["www.nist.gov"].source_kind == "companion_search"
        assert inspections["www.nist.gov"].discovered_from_facet == (
            "Stay informed on major regulatory shifts and AI governance standards."
        )
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_trusted_site_scout_uses_decision_client_to_reject_cliche_free_slop_candidate(
    test_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    import json

    slop_affiliate_url = "https://best-quotes-2026.example.net/homeowners-guide"
    legit_url = "https://catastrophe-lab.example.org/2026-wind-report"

    # Cliché-free affiliate lead-gen page packed with insurance keywords so deterministic heuristics pass it.
    cliche_free_slop_text = (
        "Compare 2026 homeowners insurance quotes and save up to 29% ($450/year) on your policyholder "
        "premium today. Our quick underwriting and actuarial explainer covers catastrophe reinsurance, "
        "wildfire claims, hail deductibles, NAIC solvency scores, and flood liability basics for "
        "shoppers. Click our partner carrier links below to bundle cyber and telematics coverage now."
    )
    authoritative_text = (
        "Empirical 2026 insurance underwriting and actuarial catastrophe research from the Catastrophe "
        "Lab quantifies how Class A impact-resistant roofing, wildfire perimeter buffers, and updated "
        "reinsurance attachment layers reduce residential property claims severity by 32%."
    )

    goals = await seeded_storage.get_goals()
    det = assess_candidate_quality(cliche_free_slop_text, [], goals=goals)
    assert det.ai_slop_risk == "low"
    assert det.goal_relevance_score >= 70

    crawler = _MockCrawler(
        {
            slop_affiliate_url: FetchedPage(
                url=slop_affiliate_url,
                final_url=slop_affiliate_url,
                status_code=200,
                title="Best 2026 Homeowners Insurance Quotes — Save $450",
                summary="Affiliate shopping guide for homeowners policies.",
                text=cliche_free_slop_text,
            ),
            legit_url: FetchedPage(
                url=legit_url,
                final_url=legit_url,
                status_code=200,
                title="Catastrophe Lab 2026 Wind & Wildfire Report",
                summary="Empirical engineering and actuarial loss severity study.",
                text=authoritative_text,
            ),
        }
    )

    recorded_requests: list[dict[str, Any]] = []

    def _decision_handler(body: dict[str, Any], _req: httpx.Request) -> httpx.Response:
        questions = body["questions"]
        state = json.loads(body["state"])
        if {"goal_relevant", "ai_slop_risk", "plagiarism_risk"}.issubset(questions):
            title = str((state.get("candidate_page") or {}).get("title") or "")
            if "Best 2026 Homeowners Insurance Quotes" in title:
                return httpx.Response(
                    200,
                    json=make_systemone_choice_response(
                        {
                            "goal_relevant": ("no", 0.09),
                            "ai_slop_risk": ("high", {"low": 0.02, "medium": 0.06, "high": 0.92}),
                            "plagiarism_risk": ("low", {"low": 0.94, "medium": 0.04, "high": 0.02}),
                        }
                    ),
                )
            return httpx.Response(
                200,
                json=make_systemone_choice_response(
                    {
                        "goal_relevant": ("yes", 0.93),
                        "ai_slop_risk": ("low", {"low": 0.92, "medium": 0.06, "high": 0.02}),
                        "plagiarism_risk": ("low", {"low": 0.95, "medium": 0.03, "high": 0.02}),
                    }
                ),
            )
        return httpx.Response(
            200,
            json=make_systemone_choice_response({q_id: ("yes", 0.96) for q_id in questions}),
        )

    decision = make_decision_client(
        test_settings,
        handler=_decision_handler,
        recorded_requests=recorded_requests,
    )

    # 1. Direct `inspect_candidate_site` tool check with Decision-1.1 wired in.
    web_tools = build_trusted_site_scout_web_tools(
        None,
        crawler,
        seeded_storage,
        test_settings,
        decision_client=decision,
    )
    inspect_tool = next(t for t in web_tools.extras if t.name == "inspect_candidate_site")
    direct_report = json.loads(await inspect_tool(url=slop_affiliate_url))
    assert direct_report["ok"] is True
    assert direct_report["ai_slop_risk"] == "high"
    assert direct_report["goal_relevance_score"] <= 35
    assert "Decision-1.1" in direct_report["rationale"]

    # 2. End-to-end `run_trusted_site_scout` rejects the Decision-1.1-flagged candidate and saves only legit_url.
    await seeded_storage.save_crawl_item(
        CrawlItem(
            id="crawl-decision-vetting-001",
            site_id="site-iii",
            site_name="Insurance Information Institute",
            url="https://www.iii.org/news/decision-vetting-test",
            title="Industry Links Digest",
            published_at="2026-12-10T12:00:00Z",
            crawled_at="2026-12-10T12:05:00Z",
            summary="Outbound links for Decision-1.1 vetting verification.",
            full_text="Catastrophe mitigation and homeowners underwriting references.",
            outbound_links=[slop_affiliate_url, legit_url],
            processed_by_researcher=True,
        )
    )
    llm, _ = make_test_llm(test_settings)
    run = await run_trusted_site_scout(
        test_settings,
        seeded_storage,
        max_candidates=5,
        llm=llm,
        decision_client=decision,
        crawler=crawler,
    )

    assert run.status == "succeeded"
    assert run.details["suggestions_saved"] == 1
    suggested_domains = {s.domain for s in await seeded_storage.list_sites(status="suggested")}
    assert "catastrophe-lab.example.org" in suggested_domains
    assert "best-quotes-2026.example.net" not in suggested_domains

    rejected_by_domain = {r["domain"]: r for r in run.details["rejected_candidates"]}
    assert "best-quotes-2026.example.net" in rejected_by_domain
    assert rejected_by_domain["best-quotes-2026.example.net"]["ai_slop_risk"] == "high"
    assert "Decision-1.1" in rejected_by_domain["best-quotes-2026.example.net"]["reason"]

    quality_calls = [
        req for req in recorded_requests if "ai_slop_risk" in (req["body"].get("questions") or {})
    ]
    assert len(quality_calls) >= 3  # 1 direct inspect_candidate_site + 2 workflow candidates
