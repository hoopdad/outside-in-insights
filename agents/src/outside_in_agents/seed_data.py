"""Initial configuration and optional demo/test fixture data for Outside-in Insights.

In live/default mode (`StorageRepository.ensure_seeded(include_demo_content=False)`),
only Owner Goals and the initial active trusted Web IQ sites are seeded—zero demo
articles, zero fake alerts, zero fake crawl items, and zero fake workflow history.
Full demo fixtures are seeded ONLY when `include_demo_content=True` (isolated
unit/API test suites).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from outside_in_agents.models import (
    AddendumRule,
    CrawlItem,
    EvaluationCheck,
    EvaluationResult,
    FeedbackRecord,
    GoalConfig,
    RelatedArticleRef,
    ResearchArticle,
    SiteRecord,
    SourceRef,
    WorkflowRun,
    utc_now_iso,
)


def _iso_days_ago(days: int, *, hour: int = 13, minute: int = 15) -> str:
    dt = (datetime.now(UTC) - timedelta(days=days)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return dt.isoformat().replace("+00:00", "Z")


def _passed_eval(
    *,
    revisions: int = 0,
    format_conf: float = 0.97,
    goal_conf: float = 0.95,
    lang_conf: float = 0.99,
    instr_conf: float = 0.94,
) -> EvaluationResult:
    return EvaluationResult(
        passed=True,
        revisions=revisions,
        model="Microsoft-Decision-1.1",
        checks={
            "format_match": EvaluationCheck(
                passed=True,
                confidence=format_conf,
                rationale="Output conforms to required structured format and section depth.",
            ),
            "goal_alignment": EvaluationCheck(
                passed=True,
                confidence=goal_conf,
                rationale="Directly advances owner goals for insurance industry trends, regulation, and risk.",
            ),
            "language_match": EvaluationCheck(
                passed=True,
                confidence=lang_conf,
                rationale="Authored cleanly in the owner's configured language (en).",
            ),
            "instruction_compliance": EvaluationCheck(
                passed=True,
                confidence=instr_conf,
                rationale="Complies with core system instructions and active Storage feedback addendums.",
            ),
        },
        revision_feedback="",
    )


def build_seed_goals() -> GoalConfig:
    return GoalConfig(
        owner_name="Insurance Strategy & Underwriting Lead",
        industry_focus="Insurance Industry",
        goals=[
            "Stay informed on major regulatory shifts, NAIC model bulletins, and AI governance standards affecting underwriting, pricing, and claims.",
            "Track catastrophe loss trends, secondary perils, reinsurance treaty renewals, and parametric risk transfer innovations.",
            "Surface credible actuarial, underwriting, and generative AI discoveries with measurable combined-ratio or reserve impact.",
            "Discover authoritative, original insurance research publications while filtering out AI-generated content farms and plagiarized syndication.",
        ],
        language="en",
        updated_at=utc_now_iso(),
    )


def build_initial_trusted_sites() -> list[SiteRecord]:
    """Return the healthy initial active Web IQ trusted sites for live deployments."""
    return [
        SiteRecord(
            id="site-iii",
            name="Insurance Information Institute",
            domain="www.iii.org",
            url="https://www.iii.org/news-and-events",
            status="trusted",
            in_web_iq=True,
            description="Industry-wide property/casualty research, catastrophe loss statistics, and consumer risk briefings.",
            consecutive_error_days=0,
            paused=False,
            goal_relevance_score=96,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-naic",
            name="NAIC Newsroom",
            domain="content.naic.org",
            url="https://content.naic.org/newsroom",
            status="trusted",
            in_web_iq=True,
            description="Official U.S. state insurance regulatory releases, AI model bulletins, and RBC capital updates.",
            consecutive_error_days=0,
            paused=False,
            goal_relevance_score=98,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-swissre",
            name="Swiss Re Institute",
            domain="www.swissre.com",
            url="https://www.swissre.com/institute/research.html",
            status="trusted",
            in_web_iq=True,
            description="Sigma research reports on global insured catastrophe losses, macro underwriting cycles, and emerging risks.",
            consecutive_error_days=0,
            paused=False,
            goal_relevance_score=97,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-munichre",
            name="Munich Re Topics & Insights",
            domain="www.munichre.com",
            url="https://www.munichre.com/en/insights.html",
            status="trusted",
            in_web_iq=True,
            description="Natural catastrophe analysis, cyber accumulation modeling, and energy transition underwriting insights.",
            consecutive_error_days=0,
            paused=False,
            goal_relevance_score=95,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-ij",
            name="Insurance Journal",
            domain="www.insurancejournal.com",
            url="https://www.insurancejournal.com/news/national/",
            status="trusted",
            in_web_iq=True,
            description="Daily U.S. property and casualty carrier news, rate filing coverage, and litigation trends.",
            consecutive_error_days=0,
            paused=False,
            goal_relevance_score=92,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-cm",
            name="Carrier Management",
            domain="www.carriermanagement.com",
            url="https://www.carriermanagement.com/news/",
            status="trusted",
            in_web_iq=True,
            description="Executive-level P&C carrier strategy, underwriting modernization, and AI deployment case studies.",
            consecutive_error_days=0,
            paused=False,
            goal_relevance_score=93,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-artemis",
            name="Artemis — Catastrophe Bonds & ILS",
            domain="www.artemis.bm",
            url="https://www.artemis.bm/news/",
            status="trusted",
            in_web_iq=True,
            description="Specialized primary reporting on catastrophe bonds, insurance-linked securities (ILS), and parametric risk transfer deals.",
            consecutive_error_days=0,
            paused=False,
            goal_relevance_score=91,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
    ]


def build_seed_sites() -> list[SiteRecord]:
    return [
        SiteRecord(
            id="site-iii",
            name="Insurance Information Institute",
            domain="www.iii.org",
            url="https://www.iii.org/news-and-events",
            status="trusted",
            in_web_iq=True,
            description="Industry-wide property/casualty research, catastrophe loss statistics, and consumer risk briefings.",
            last_visited_at=_iso_days_ago(0, hour=11, minute=30),
            pages_visited_count=28,
            visited_urls=[
                "https://www.iii.org/news-and-events",
                "https://www.iii.org/fact-statistic/facts-statistics-catastrophes-us",
                "https://www.iii.org/article/spotlight-on-severe-convective-storms",
            ],
            consecutive_error_days=0,
            last_attempted_at=_iso_days_ago(0, hour=11, minute=30),
            paused=False,
            goal_relevance_score=96,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-naic",
            name="NAIC Newsroom",
            domain="content.naic.org",
            url="https://content.naic.org/newsroom",
            status="trusted",
            in_web_iq=True,
            description="Official U.S. state insurance regulatory releases, AI model bulletins, and RBC capital updates.",
            last_visited_at=_iso_days_ago(0, hour=11, minute=32),
            pages_visited_count=34,
            visited_urls=[
                "https://content.naic.org/newsroom",
                "https://content.naic.org/cipr-topics/artificial-intelligence",
                "https://content.naic.org/industry/capital-adequacy",
            ],
            consecutive_error_days=0,
            last_attempted_at=_iso_days_ago(0, hour=11, minute=32),
            paused=False,
            goal_relevance_score=98,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-swissre",
            name="Swiss Re Institute",
            domain="www.swissre.com",
            url="https://www.swissre.com/institute/research.html",
            status="trusted",
            in_web_iq=True,
            description="Sigma research reports on global insured catastrophe losses, macro underwriting cycles, and emerging risks.",
            last_visited_at=_iso_days_ago(0, hour=11, minute=35),
            pages_visited_count=22,
            visited_urls=[
                "https://www.swissre.com/institute/research.html",
                "https://www.swissre.com/institute/research/sigma-research.html",
            ],
            consecutive_error_days=0,
            last_attempted_at=_iso_days_ago(0, hour=11, minute=35),
            paused=False,
            goal_relevance_score=97,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-munichre",
            name="Munich Re Topics & Insights",
            domain="www.munichre.com",
            url="https://www.munichre.com/en/insights.html",
            status="trusted",
            in_web_iq=True,
            description="Natural catastrophe analysis, cyber accumulation modeling, and energy transition underwriting insights.",
            last_visited_at=_iso_days_ago(0, hour=11, minute=38),
            pages_visited_count=19,
            visited_urls=[
                "https://www.munichre.com/en/insights.html",
                "https://www.munichre.com/en/risks/cyber.html",
            ],
            consecutive_error_days=0,
            last_attempted_at=_iso_days_ago(0, hour=11, minute=38),
            paused=False,
            goal_relevance_score=95,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-ij",
            name="Insurance Journal",
            domain="www.insurancejournal.com",
            url="https://www.insurancejournal.com/news/national/",
            status="trusted",
            in_web_iq=True,
            description="Daily U.S. property and casualty carrier news, rate filing coverage, and litigation trends.",
            last_visited_at=_iso_days_ago(0, hour=11, minute=40),
            pages_visited_count=41,
            visited_urls=[
                "https://www.insurancejournal.com/news/national/",
                "https://www.insurancejournal.com/news/international/",
            ],
            consecutive_error_days=0,
            last_attempted_at=_iso_days_ago(0, hour=11, minute=40),
            paused=False,
            goal_relevance_score=92,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-cm",
            name="Carrier Management",
            domain="www.carriermanagement.com",
            url="https://www.carriermanagement.com/news/",
            status="trusted",
            in_web_iq=True,
            description="Executive-level P&C carrier strategy, underwriting modernization, and AI deployment case studies.",
            last_visited_at=_iso_days_ago(0, hour=11, minute=42),
            pages_visited_count=26,
            visited_urls=[
                "https://www.carriermanagement.com/news/",
                "https://www.carriermanagement.com/features/",
            ],
            consecutive_error_days=0,
            last_attempted_at=_iso_days_ago(0, hour=11, minute=42),
            paused=False,
            goal_relevance_score=93,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-casact",
            name="Casualty Actuarial Society Research",
            domain="www.casact.org",
            url="https://www.casact.org/publications-research",
            status="trusted",
            in_web_iq=True,
            description="Peer-reviewed actuarial working papers on reserving, ratemaking, and machine learning explainability.",
            last_visited_at=_iso_days_ago(4, hour=11, minute=10),
            pages_visited_count=14,
            visited_urls=[
                "https://www.casact.org/publications-research",
            ],
            consecutive_error_days=3,
            first_failed_at=_iso_days_ago(2, hour=11, minute=15),
            last_attempted_at=_iso_days_ago(0, hour=11, minute=45),
            last_error="HTTP 503 Service Temporarily Unavailable (origin gateway timeout across 3 consecutive daily crawl cycles)",
            paused=True,
            goal_relevance_score=95,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
            notes="Automatically paused after 3 consecutive days of connectivity errors; awaiting owner retry or exclusion decision.",
        ),
        # Suggested candidate sites discovered by Trusted Source Scout
        SiteRecord(
            id="site-artemis",
            name="Artemis — Catastrophe Bonds & ILS",
            domain="www.artemis.bm",
            url="https://www.artemis.bm/news/",
            status="suggested",
            in_web_iq=False,
            description="Specialized primary reporting on catastrophe bonds, insurance-linked securities (ILS), and parametric risk transfer deals.",
            goal_relevance_score=91,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Swiss Re Institute",
            notes="Strong primary deal-level catastrophe bond pricing and attachment-point coverage; low synthetic content risk.",
        ),
        SiteRecord(
            id="site-actuary",
            name="American Academy of Actuaries",
            domain="www.actuary.org",
            url="https://www.actuary.org/publications",
            status="suggested",
            in_web_iq=False,
            description="Issue briefs, practice notes, and public policy letters on actuarial standards, climate risk, and AI governance.",
            goal_relevance_score=94,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="NAIC Newsroom",
            notes="Original committee-authored actuarial practice notes frequently cited in state regulatory consultations.",
        ),
        SiteRecord(
            id="site-tdi",
            name="The Digital Insurer",
            domain="www.the-digital-insurer.com",
            url="https://www.the-digital-insurer.com/blog/",
            status="suggested",
            in_web_iq=False,
            description="Practitioner analyses of digital underwriting platforms, straight-through claims automation, and global insurtech execution.",
            goal_relevance_score=86,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Carrier Management",
            notes="Original practitioner case studies with named carrier architecture details and measurable operational benchmarks.",
        ),
    ]


def build_seed_addendums() -> dict[str, list[AddendumRule]]:
    return {
        "research_author": [
            AddendumRule(
                id="addendum-ra-001",
                agent="research_author",
                rule_text="Always quantify combined-ratio, loss-cost, or capital implications in the 2-paragraph and 2-page sections when source data includes financial figures.",
                source_feedback_id="fb-seed-001",
                created_at=_iso_days_ago(3, hour=15, minute=20),
                active=True,
            )
        ],
        "trusted_site_scout": [
            AddendumRule(
                id="addendum-tss-001",
                agent="trusted_site_scout",
                rule_text="Prioritize primary actuarial, regulatory, and reinsurance research publishers over generic commercial marketing blogs.",
                source_feedback_id="fb-seed-001",
                created_at=_iso_days_ago(3, hour=15, minute=20),
                active=True,
            )
        ],
        "news_scout": [],
        "feedback_provider": [],
    }


def build_seed_articles() -> list[ResearchArticle]:
    return [
        ResearchArticle(
            id="art-naic-ai-governance-2026",
            title="State Regulators Tighten AI Model Governance & Unfair Discrimination Audits Across Underwriting",
            published_at=_iso_days_ago(0, hour=12, minute=30),
            two_sentences=(
                "More than two dozen state insurance departments have transitioned NAIC AI governance bulletins into active market-conduct examination checklists targeting underwriting and claims models. "
                "Carriers now face concrete documentation deadlines covering third-party vendor data lineage, disparate-impact testing, and human-in-the-loop override controls."
            ),
            two_paragraphs=(
                "State insurance regulators are moving rapidly from high-level principles to enforceable supervisory scrutiny of artificial intelligence and external consumer data and information sources (ECDIS). "
                "Recent updates from the NAIC Innovation, Cybersecurity, and Technology Committee show examiners requesting written AI governance programs, model inventories, drift-monitoring thresholds, and vendor audit rights during routine market conduct reviews rather than waiting for consumer complaints. "
                "Personal auto, homeowners, and accelerated life underwriting models sit at the center of initial review waves.\n\n"
                "For carriers and managing general agents, the operational impact extends beyond compliance teams into actuarial modeling, IT procurement, and third-party data contracts. "
                "Insurers relying on opaque third-party credit, telematics, or aerial-imagery scores face heightened filing delays and potential remediation costs unless vendors supply explainability artifacts and bias-testing documentation. "
                "Early adopters integrating automated model cards and decision-audit receipts into their underwriting pipelines are reporting faster rate-filing turnaround and stronger defensibility in multi-state examinations."
            ),
            two_pages=(
                "## Executive Context\n\n"
                "Across U.S. property, casualty, and life insurance markets, artificial intelligence oversight has crossed an inflection point. "
                "What began as advisory NAIC model bulletin guidance has hardened into standardized examination protocols used by state examiners across major premium states. "
                "Insurers can no longer treat AI governance as a static policy binder; regulators expect repeatable evidence demonstrating that every production pricing, underwriting, fraud-scoring, and claims-triage model operates within documented fairness, accuracy, and accountability guardrails.\n\n"
                "## Technical & Market Mechanics\n\n"
                "Examination requests consistently cluster around four operational pillars. First, enterprise model inventories must catalog not only internally built gradient-boosted and generative models, but also embedded third-party vendor scores used in quoting, aerial roof-condition grading, or medical-record summarization. "
                "Second, testing protocols must evaluate proxy discrimination and stability across demographic and geographic segments before deployment and on a recurring post-deployment cadence. "
                "Third, carriers must establish clear human-oversight escalation thresholds for adverse underwriting actions and claim denials, preserving reproducible decision traces for regulator inspection. "
                "Fourth, vendor risk-management agreements must include contractual notice of material model updates, data-source substitutions, and audit cooperation clauses.\n\n"
                "Financial and combined-ratio implications are already visible in state filing queues. Carriers with fragmented model documentation have experienced multi-month rate-filing deferrals in competitive personal lines states, delaying earned-rate realization by 150 to 250 basis points during periods of elevated loss-cost inflation. "
                "Conversely, carriers investing in reusable governance tooling—such as automated lineage capture, versioned feature registries, and continuous evaluation harnesses—are compressing compliance review cycles while cutting manual actuarial rework.\n\n"
                "## Connections to Prior Research\n\n"
                "This regulatory shift intersects directly with **Agentic Claims Triage & Multimodal FNOL Automation**, where carriers deploying LLM-assisted coverage verification must prove that generative summaries never silently override policy exclusions without adjuster sign-off. "
                "It also compounds capital and pricing pressures highlighted in **Severe Convective Storms Redefine Secondary-Peril Catastrophe Modeling**, because roof-imagery computer vision models used to re-underwrite hail-exposed books are now explicitly scrutinized for consistent scoring criteria across zip codes.\n\n"
                "## Portfolio & Operational Implications\n\n"
                "Underwriting and technology leaders should prioritize three actions over the next two quarters: (1) complete a unified registry linking every external vendor score to affected rate filings and policy workflows; "
                "(2) pair generative AI assistants with independent decision-model validation gates that log pass/fail compliance checks per output; and "
                "(3) renegotiate vendor SLAs so model changes trigger pre-production validation sandboxes rather than unannounced live scoring shifts.\n\n"
                "## Watchlist & Next Signals\n\n"
                "Watch upcoming NAIC working-group exposure drafts on quantitative disparate-impact testing methodologies for homeowners insurance, multistate examination coordination compacts, and standardized vendor attestation templates expected over the next two quarters."
            ),
            breadth_of_impact_score=95,
            novelty_score=89,
            importance_score=92.6,
            is_top_story_of_day=True,
            is_new_highlight=True,
            topics=["AI Governance", "NAIC Regulation", "Underwriting", "Market Conduct"],
            source_site_ids=["site-naic", "site-cm"],
            source_urls=[
                SourceRef(
                    title="NAIC Newsroom — Artificial Intelligence Supervisory Guidance",
                    url="https://content.naic.org/newsroom",
                ),
                SourceRef(
                    title="Carrier Management — Underwriting AI Audit Readiness",
                    url="https://www.carriermanagement.com/news/",
                ),
            ],
            related_articles=[
                RelatedArticleRef(
                    id="art-claims-agentic-fnol-2026",
                    title="Agentic Claims Triage & Multimodal FNOL Automation Cut Cycle Times Without Inflating Leakage",
                    connection="Claims triage LLMs and multimodal FNOL pipelines fall directly under the same NAIC human-oversight and audit-trail expectations.",
                ),
                RelatedArticleRef(
                    id="art-scs-secondary-perils-2026",
                    title="Severe Convective Storms Redefine Secondary-Peril Catastrophe Modeling & Property Retentions",
                    connection="Aerial roof-imagery models used to price convective storm exposure are an active focus of state underwriting fairness reviews.",
                ),
            ],
            evaluation=_passed_eval(
                revisions=0, format_conf=0.98, goal_conf=0.97, lang_conf=0.99, instr_conf=0.96
            ),
        ),
        ResearchArticle(
            id="art-scs-secondary-perils-2026",
            title="Severe Convective Storms Redefine Secondary-Peril Catastrophe Modeling & Property Retentions",
            published_at=_iso_days_ago(0, hour=9, minute=45),
            two_sentences=(
                "Insured losses from U.S. severe convective storms have remained structurally elevated above $50 billion annually, overtaking traditional hurricane volatility as the primary earnings drag for regional property carriers. "
                "Reinsurers are holding firm on higher per-occurrence attachment points, forcing primary insurers to combine roof-schedule adjustments with higher-resolution geospatial pricing."
            ),
            two_paragraphs=(
                "Swiss Re Institute and Insurance Information Institute loss trackers confirm that severe convective storms—hail, straight-line winds, and localized tornadoes—now generate the majority of high-frequency catastrophe erosion across Midwest, Plains, and Southeast homeowners portfolios. "
                "Unlike peak coastal hurricanes, these secondary perils strike densely expanding suburban footprints multiple times per year, exhausting aggregate reinsurance layers early in the season and producing persistent 4 to 7 point combined-ratio headwinds for regional mutuals.\n\n"
                "In response, primary carriers are overhauling both underwriting granularity and policy structure. "
                "High-resolution aerial imagery, roof-age depreciation schedules, and percentage wind/hail deductibles are becoming baseline requirements for maintaining adequate risk-adjusted return on capital, while reinsurers price aggregate covers defensively or shift clients toward structured parametric sidecars."
            ),
            two_pages=(
                "## Executive Context\n\n"
                "Historically classified as 'secondary perils' in global catastrophe budgets, severe convective storms (SCS) now represent the single largest recurring driver of insured property loss frequency in North America. "
                "Rapid residential expansion into hail-prone suburban corridors, higher replacement-cost construction materials, and multi-day convective outbreak clusters have lifted baseline annual SCS losses into a new regime.\n\n"
                "## Technical & Market Mechanics\n\n"
                "Traditional catastrophe models built around coarse zip-code aggregates struggle to separate neighboring properties with starkly different roof geometries, shingle resilience, and tree-canopy exposure. "
                "Meanwhile, reinsurance treaty structures reset during recent renewal cycles have pushed primary retention levels significantly higher—leaving primary carriers to absorb virtually all $50M to $250M regional hail events directly on their income statements. "
                "Actuarial teams estimate that unmitigated roof-replacement claim inflation adds 350 to 500 basis points to homeowners loss ratios in high-frequency hail states.\n\n"
                "Leading carriers are responding on three fronts: deploying parcel-level roof-condition analytics at quote and renewal, introducing actual-cash-value roof payment schedules after 10 to 15 years of roof age, and offering fortified-roof premium credits that demonstrably lower hail loss severity.\n\n"
                "## Connections to Prior Research\n\n"
                "These elevated primary retentions directly accelerate interest in **Parametric Micro-Triggers & Catastrophe Bond Capacity**, as regional carriers seek rapid liquidity for severe wind and hail footprints without waiting for complex indemnity loss adjustment. "
                "At the same time, automated aerial underwriting workflows must satisfy governance mandates examined in **State Regulators Tighten AI Model Governance & Unfair Discrimination Audits**.\n\n"
                "## Portfolio & Operational Implications\n\n"
                "Property portfolio leaders should stress-test aggregate cat budgets assuming two consecutive above-median SCS quarters, review deductible parity across legacy policy cohorts, and validate that computer-vision roof scores incorporate verified appeals workflows for policyholders.\n\n"
                "## Watchlist & Next Signals\n\n"
                "Monitor mid-year reinsurance aggregate capacity pricing, state department approvals of fortified-roof mitigation credits, and updated vendor convective-storm peril model releases."
            ),
            breadth_of_impact_score=91,
            novelty_score=80,
            importance_score=86.6,
            is_top_story_of_day=False,
            is_new_highlight=False,
            topics=["Catastrophe Risk", "Severe Convective Storms", "Property", "Reinsurance"],
            source_site_ids=["site-swissre", "site-iii"],
            source_urls=[
                SourceRef(
                    title="Swiss Re Institute — Sigma Natural Catastrophe Research",
                    url="https://www.swissre.com/institute/research.html",
                ),
                SourceRef(
                    title="Insurance Information Institute — U.S. Catastrophe Loss Facts",
                    url="https://www.iii.org/news-and-events",
                ),
            ],
            related_articles=[
                RelatedArticleRef(
                    id="art-parametric-cat-bonds-2026",
                    title="Parametric Micro-Triggers & Record Catastrophe Bond Issuance Reshape Reinsurance Capital",
                    connection="Higher indemnity retention points on severe convective storms are pushing cedents to test parametric covers and ILS capacity.",
                ),
                RelatedArticleRef(
                    id="art-naic-ai-governance-2026",
                    title="State Regulators Tighten AI Model Governance & Unfair Discrimination Audits Across Underwriting",
                    connection="Parcel-level aerial roof-scoring models used for hail underwriting require full NAIC governance documentation.",
                ),
            ],
            evaluation=_passed_eval(
                revisions=0, format_conf=0.96, goal_conf=0.96, lang_conf=0.99, instr_conf=0.95
            ),
        ),
        ResearchArticle(
            id="art-claims-agentic-fnol-2026",
            title="Agentic Claims Triage & Multimodal FNOL Automation Cut Cycle Times Without Inflating Leakage",
            published_at=_iso_days_ago(1, hour=14, minute=10),
            two_sentences=(
                "Leading P&C carriers moving from single-prompt LLM copilots to multi-agent FNOL triage workflows are cutting low-complexity claim cycle times by 30% to 45% while preserving strict coverage verification. "
                "The strongest performers pair document-vision extraction with independent rule/decision evaluators to prevent silent coverage leakage or improper denials."
            ),
            two_paragraphs=(
                "First Notice of Loss (FNOL) and initial desk-adjuster triage have emerged as the highest-ROI proving ground for agentic AI in insurance operations. "
                "Rather than deploying unconstrained chatbots, carriers profiled by Carrier Management are orchestrating specialized agents that parse photos, repair estimates, police reports, and policy endorsements into structured claim packets before routing exceptions to licensed adjusters. "
                "Early production deployments report 1.2 to 2.0 points of loss-adjustment-expense (LAE) reduction on high-volume personal auto and small commercial property claims.\n\n"
                "Crucially, the difference between durable savings and costly leakage lies in verification architecture. "
                "Programs that wrap generative extraction agents with deterministic policy-form checks and decision-model quality gates catch subrogation indicators, coverage exclusions, and reserve-drift anomalies before payment authorization, avoiding the indemnity creep seen in early unstructured automation pilots."
            ),
            two_pages=(
                "## Executive Context\n\n"
                "Claims departments handle millions of unstructured artifacts—estimates, invoices, medical narratives, photographs, and recorded statements—under intense customer satisfaction and expense-ratio pressure. "
                "Multi-agent orchestration allows carriers to decompose FNOL intake, coverage mapping, reserve estimation, and subrogation detection into specialized, auditable steps rather than monolithic prompts.\n\n"
                "## Technical & Market Mechanics\n\n"
                "Production blueprints typically separate three roles: an ingestion agent extracting structured damage facts from multimodal evidence, a coverage-research agent cross-checking policy forms and endorsements stored in indexed enterprise knowledge bases, and an independent evaluator verifying citation accuracy, language clarity, and compliance before presenting a recommendation to a human adjuster. "
                "Carriers maintaining strict separation between external customer-facing communications and internal coverage reasoning report substantially fewer hallucinated endorsement citations and faster adjuster adoption.\n\n"
                "Financial benchmarks across mid-to-large P&C carriers point to 35% faster straight-through routing for straightforward glass, tow, and minor collision claims, paired with 15% faster identification of third-party subrogation recovery opportunities—directly improving net combined ratios by 120 to 200 basis points on targeted lines.\n\n"
                "## Connections to Prior Research\n\n"
                "This verification-first design directly anticipates market-conduct expectations outlined in **State Regulators Tighten AI Model Governance & Unfair Discrimination Audits**, because every automated recommendation carries an immutable evaluation receipt and human override log. "
                "It also intersects with **Social Inflation & Third-Party Litigation Funding**, where early severity-flagging agents help route high-litigation-propensity bodily injury claims to senior adjusters within 24 hours of FNOL.\n\n"
                "## Portfolio & Operational Implications\n\n"
                "Claims executives should instrument agentic pilots around three metrics simultaneously: cycle time, indemnity leakage versus control cohorts, and subrogation capture rate. "
                "Never measure speed in isolation; pair every generative drafting agent with an automated compliance evaluator.\n\n"
                "## Watchlist & Next Signals\n\n"
                "Track carrier disclosures on LAE savings during upcoming earnings calls, state unfair-claims-settlement guidance on AI summaries, and multimodal photo-estimate accuracy benchmarks."
            ),
            breadth_of_impact_score=88,
            novelty_score=91,
            importance_score=89.2,
            is_top_story_of_day=False,
            is_new_highlight=False,
            topics=["Agentic AI", "Claims Automation", "FNOL", "LAE"],
            source_site_ids=["site-cm", "site-ij"],
            source_urls=[
                SourceRef(
                    title="Carrier Management — Claims Modernization & AI Workflows",
                    url="https://www.carriermanagement.com/news/",
                ),
                SourceRef(
                    title="Insurance Journal — National P&C Claims Technology",
                    url="https://www.insurancejournal.com/news/national/",
                ),
            ],
            related_articles=[
                RelatedArticleRef(
                    id="art-naic-ai-governance-2026",
                    title="State Regulators Tighten AI Model Governance & Unfair Discrimination Audits Across Underwriting",
                    connection="Evaluator-gated claims workflows provide the auditability state regulators now require for AI-assisted claims decisions.",
                ),
                RelatedArticleRef(
                    id="art-social-inflation-litigation-2026",
                    title="Social Inflation & Third-Party Litigation Funding Drive Double-Digit Commercial Auto & Excess Casualty Rate Need",
                    connection="Early agentic severity triage at FNOL helps identify litigation-prone casualty claims before defense costs escalate.",
                ),
            ],
            evaluation=_passed_eval(
                revisions=1, format_conf=0.95, goal_conf=0.96, lang_conf=0.99, instr_conf=0.94
            ),
        ),
        ResearchArticle(
            id="art-cyber-cloud-accumulation-2026",
            title="Cloud Outage Aggregation & Supply-Chain Ransomware Push Cyber Insurers Toward Systemic Sublimits",
            published_at=_iso_days_ago(2, hour=15, minute=20),
            two_sentences=(
                "Cyber underwriters and reinsurers are tightening systemic aggregation wording after recurring global software-update and cloud-dependency disruptions exposed correlated business-interruption tail risk. "
                "Policies increasingly differentiate localized ransomware events from widespread multi-tenant outages through explicit waiting periods, coinsurance tiers, and catastrophic cyber event definitions."
            ),
            two_paragraphs=(
                "Munich Re insights and commercial market brokers highlight a decisive maturation in cyber underwriting discipline. "
                "While standalone cyber pricing softened on well-defended middle-market accounts with verified endpoint detection and MFA controls, reinsurers remain intensely focused on single-point-of-failure aggregation across hyperscale cloud providers, identity platforms, and widely deployed enterprise security agents.\n\n"
                "To keep capital charges manageable under rating-agency stress tests, carriers are standardizing systemic cyber definitions, sharpening contingent business interruption waiting periods (commonly 12 to 24 hours), and capping correlated vendor-outage aggregates. "
                "At the same time, continuous external attack-surface telemetry is shifting cyber underwriting from annual static questionnaires to ongoing risk monitoring."
            ),
            two_pages=(
                "## Executive Context\n\n"
                "Global cyber premium continues to grow faster than most commercial lines, yet systemic aggregation remains the defining constraint on industry capacity. "
                "A single flawed software update or widespread cloud-control-plane outage can trigger contingent business interruption claims across thousands of insureds simultaneously, challenging conventional single-risk reinsurance treaties.\n\n"
                "## Technical & Market Mechanics\n\n"
                "Underwriters are combining two structural responses: sharper policy architecture and higher-fidelity technographic mapping. "
                "On the policy side, carriers are clarifying non-malicious system-failure triggers, tightening waiting periods, and introducing tiered systemic sublimits so routine attritional ransomware remains broadly covered while extreme correlated outages are explicitly priced and ceded to specialty retrocession or cyber catastrophe bonds. "
                "On the data side, mapping insured dependencies across DNS, ERP, identity, and cloud vendors enables realistic probabilistic accumulation curves—reducing modeled 1-in-200-year tail uncertainty by 15% to 25%.\n\n"
                "## Connections to Prior Research\n\n"
                "Cyber accumulation capital transfers closely parallel trends in **Parametric Micro-Triggers & Record Catastrophe Bond Issuance**, where institutional ILS investors are gradually expanding from property cat bonds into structured cyber catastrophe bonds with clear event triggers.\n\n"
                "## Portfolio & Operational Implications\n\n"
                "Commercial cyber leaders should audit silent-cyber exposure in package property/casualty policies, require verified immutable-backup and MFA attestations at renewal, and align systemic outage sublimits with reinsurance event definitions to eliminate coverage gaps.\n\n"
                "## Watchlist & Next Signals\n\n"
                "Watch cyber catastrophe bond spread compression, standardized industry wording for widespread software-failure events, and rating-agency updates to cyber probable-maximum-loss (PML) capital charges."
            ),
            breadth_of_impact_score=87,
            novelty_score=84,
            importance_score=85.8,
            is_top_story_of_day=False,
            is_new_highlight=False,
            topics=["Cyber Insurance", "Systemic Risk", "Accumulation Modeling", "Reinsurance"],
            source_site_ids=["site-munichre", "site-ij"],
            source_urls=[
                SourceRef(
                    title="Munich Re — Cyber Risk & Systemic Accumulation Insights",
                    url="https://www.munichre.com/en/insights.html",
                ),
                SourceRef(
                    title="Insurance Journal — Cyber Policy Wording & Capacity",
                    url="https://www.insurancejournal.com/news/national/",
                ),
            ],
            related_articles=[
                RelatedArticleRef(
                    id="art-parametric-cat-bonds-2026",
                    title="Parametric Micro-Triggers & Record Catastrophe Bond Issuance Reshape Reinsurance Capital",
                    connection="Cyber catastrophe bonds are emerging as an adjacent capital channel alongside property ILS.",
                ),
            ],
            evaluation=_passed_eval(
                revisions=0, format_conf=0.96, goal_conf=0.95, lang_conf=0.99, instr_conf=0.94
            ),
        ),
        ResearchArticle(
            id="art-parametric-cat-bonds-2026",
            title="Parametric Micro-Triggers & Record Catastrophe Bond Issuance Reshape Reinsurance Capital",
            published_at=_iso_days_ago(3, hour=11, minute=0),
            two_sentences=(
                "Alternative reinsurance capital has climbed to new highs as pension funds and specialist ILS managers absorb record catastrophe bond issuance alongside expanding parametric insurance structures. "
                "Faster post-event payouts powered by satellite, weather-radar, and IoT sensors are helping bridge coverage gaps for heat, flood, and wind perils where traditional indemnity adjustment is slow."
            ),
            two_paragraphs=(
                "Reinsurance market analyses from Swiss Re Institute and industry trackers point to sustained momentum in insurance-linked securities (ILS) and parametric risk transfer. "
                "Strong investor appetite for peak-peril catastrophe bonds has stabilized upper-layer property catastrophe spreads even as traditional reinsurers maintain firm discipline on lower working layers.\n\n"
                "Simultaneously, corporate risk managers, utilities, and public-sector entities are adopting parametric micro-triggers tied to verified physical indices—such as peak wind gust grids, river-gauge crests, or extreme-heat duration—to fund immediate business-interruption and emergency-response expenses within days rather than months. "
                "Reducing basis risk through denser sensor meshes and high-resolution geospatial verification has been the critical unlock for mainstream underwriting adoption."
            ),
            two_pages=(
                "## Executive Context\n\n"
                "With global insured catastrophe losses persistently exceeding $100 billion per year, traditional balance-sheet reinsurance capital alone cannot absorb rising exposure values without periodic capacity dislocations. "
                "Catastrophe bonds and parametric insurance solutions have evolved from niche supplements into core components of modern enterprise capital stacks.\n\n"
                "## Technical & Market Mechanics\n\n"
                "Two converging innovations are expanding the addressable market. First, collateralized catastrophe bonds give cedents multi-year protection with locked-in spreads and zero counterparty credit risk, insulating capital plans from single-season renewal shocks. "
                "Second, parametric structures using granular gridded weather datasets, synthetic-aperture radar flood footprints, and certified third-party calculation agents slash loss-adjustment expenses by 60% or more while delivering liquidity in 5 to 15 business days.\n\n"
                "Basis risk—the potential mismatch between an index trigger and actual economic loss—remains the primary underwriting hurdle. "
                "Product teams are mitigating basis risk by pairing multi-station blended triggers with hybrid parametric-plus-indemnity wraps that provide rapid initial liquidity while preserving full indemnity recovery for complex physical damage.\n\n"
                "## Connections to Prior Research\n\n"
                "Higher primary retentions examined in **Severe Convective Storms Redefine Secondary-Peril Catastrophe Modeling** are creating new demand for structured parametric sidecars. "
                "Meanwhile, specialty energy projects covered in **Battery Storage & Grid-Scale Renewable Underwriting** are pairing parametric irradiance and wind-drought covers with physical-damage policies.\n\n"
                "## Portfolio & Operational Implications\n\n"
                "Capital and product leaders should evaluate multi-year cat bond layers for upper-tail earnings protection and test hybrid parametric endorsements for commercial clients facing acute weather-driven business interruption.\n\n"
                "## Watchlist & Next Signals\n\n"
                "Track upcoming quarterly ILS issuance pipelines, spread movements on named-storm versus wildfire tranches, and regulatory clarity on parametric surplus-lines filings."
            ),
            breadth_of_impact_score=84,
            novelty_score=88,
            importance_score=85.6,
            is_top_story_of_day=False,
            is_new_highlight=False,
            topics=["Parametric Insurance", "Catastrophe Bonds", "ILS", "Capital Management"],
            source_site_ids=["site-swissre", "site-munichre"],
            source_urls=[
                SourceRef(
                    title="Swiss Re Institute — Insurance-Linked Securities & Parametric Trends",
                    url="https://www.swissre.com/institute/research.html",
                ),
                SourceRef(
                    title="Munich Re — Parametric Risk Transfer Solutions",
                    url="https://www.munichre.com/en/insights.html",
                ),
            ],
            related_articles=[
                RelatedArticleRef(
                    id="art-scs-secondary-perils-2026",
                    title="Severe Convective Storms Redefine Secondary-Peril Catastrophe Modeling & Property Retentions",
                    connection="Parametric sidecars help primary carriers manage elevated retention exposure below traditional indemnity cat treaties.",
                ),
                RelatedArticleRef(
                    id="art-energy-transition-bess-2026",
                    title="Battery Storage & Grid-Scale Renewable Underwriting Confront Thermal-Runaway & Hail Severity",
                    connection="Renewable developers increasingly bundle parametric weather-output protection alongside construction and operational covers.",
                ),
            ],
            evaluation=_passed_eval(
                revisions=0, format_conf=0.97, goal_conf=0.95, lang_conf=0.99, instr_conf=0.95
            ),
        ),
        ResearchArticle(
            id="art-social-inflation-litigation-2026",
            title="Social Inflation & Third-Party Litigation Funding Drive Double-Digit Commercial Auto & Excess Casualty Rate Need",
            published_at=_iso_days_ago(4, hour=13, minute=40),
            two_sentences=(
                "Escalating nuclear verdicts and expanding third-party litigation funding continue to push U.S. commercial auto and umbrella/excess liability loss trends well ahead of general CPI inflation. "
                "Carriers are responding with stricter attachment-point discipline, reserve strengthening on prior accident years, and earlier litigation-propensity triage."
            ),
            two_paragraphs=(
                "Industry loss-reserve analyses from Insurance Information Institute and Insurance Journal underscore that social inflation remains the most stubborn profitability drag across U.S. casualty lines. "
                "Attorney representation rates, reptile-theory courtroom tactics, and institutional third-party litigation financing have accelerated severity trends by 8% to 12% annually in commercial auto and excess liability—producing adverse prior-year reserve development even for historically conservative carriers.\n\n"
                "To restore underwriting margins, insurers are cutting limit profiles on lead umbrella layers, tightening fleet-safety telematics requirements for commercial auto accounts, and deploying early-intervention claims analytics to settle meritorious severe bodily injury claims before plaintiff counsel escalates litigation costs."
            ),
            two_pages=(
                "## Executive Context\n\n"
                "While general macroeconomic inflation has moderated from post-pandemic peaks, legal-system abuse and social inflation show no comparable normalization in U.S. liability lines. "
                "Commercial auto has logged more than a decade of combined ratios hovering near or above 100%, and excess casualty layers have experienced sharp limit compression as nuclear verdicts above $10 million multiply.\n\n"
                "## Technical & Market Mechanics\n\n"
                "Actuarial reserving triangles highlight two compounding effects: longer claim settlement tails and steeper severity jumps once litigation is filed. "
                "Third-party litigation funders allow plaintiff firms to finance protracted discovery and medical-billing inflation across multi-year dockets, weakening traditional settlement leverage. "
                "Carriers maintaining legacy 2016–2019 development factors risk under-reserving incurred-but-not-reported (IBNR) liabilities by 4% to 8% on heavy-fleet and habitational liability books.\n\n"
                "Forward-leaning casualty insurers are combining rate discipline (+10% to +15% renewal rate increases in distressed venues) with operational defenses: mandatory dashcam/telematics programs for commercial fleets, venue-adjusted pricing tiers, and automated early-litigation alerts embedded at claim intake.\n\n"
                "## Connections to Prior Research\n\n"
                "Early-intervention litigation flags tie directly into **Agentic Claims Triage & Multimodal FNOL Automation**, where structured intake agents spot attorney-involvement cues and severe injury mechanisms on day one. "
                "State tort-reform and litigation-funding disclosure proposals also parallel the broader state-by-state regulatory fragmentation seen in **State Regulators Tighten AI Model Governance**.\n\n"
                "## Portfolio & Operational Implications\n\n"
                "Casualty actuaries and chief underwriting officers should separate economic inflation from legal-system inflation in trend selections, scrutinize umbrella attachment points in high-verdict jurisdictions, and monitor reserve adequacy across accident years 2021–2025.\n\n"
                "## Watchlist & Next Signals\n\n"
                "Follow state legislative bills requiring disclosure of third-party litigation funding agreements, statutory reserve-strengthening disclosures in upcoming quarterly filings, and commercial auto telematics loss-ratio lift studies."
            ),
            breadth_of_impact_score=90,
            novelty_score=74,
            importance_score=83.6,
            is_top_story_of_day=False,
            is_new_highlight=False,
            topics=["Social Inflation", "Commercial Auto", "Excess Casualty", "Reserving"],
            source_site_ids=["site-iii", "site-ij"],
            source_urls=[
                SourceRef(
                    title="Insurance Information Institute — Legal System Abuse & Social Inflation",
                    url="https://www.iii.org/news-and-events",
                ),
                SourceRef(
                    title="Insurance Journal — Commercial Auto & Excess Casualty Trends",
                    url="https://www.insurancejournal.com/news/national/",
                ),
            ],
            related_articles=[
                RelatedArticleRef(
                    id="art-claims-agentic-fnol-2026",
                    title="Agentic Claims Triage & Multimodal FNOL Automation Cut Cycle Times Without Inflating Leakage",
                    connection="Automated FNOL severity flagging helps route high-litigation casualty claims to specialized adjusters immediately.",
                ),
            ],
            evaluation=_passed_eval(
                revisions=0, format_conf=0.96, goal_conf=0.95, lang_conf=0.99, instr_conf=0.95
            ),
        ),
        ResearchArticle(
            id="art-energy-transition-bess-2026",
            title="Battery Storage & Grid-Scale Renewable Underwriting Confront Thermal-Runaway & Hail Severity",
            published_at=_iso_days_ago(5, hour=10, minute=15),
            two_sentences=(
                "Rapid deployment of utility-scale solar and battery energy storage systems (BESS) is generating major new specialty premium, but underwriters face steep loss-severity challenges from hail damage and thermal-runaway fires. "
                "Insurers are differentiating risk through strict fire-suppression spacing standards, hail-stow tracker requirements, and bespoke engineering warranties."
            ),
            two_paragraphs=(
                "Munich Re and specialty energy carriers report surging demand for construction and operational property coverage across grid-scale renewable generation, battery storage parks, and clean-hydrogen infrastructure. "
                "Yet early loss experience demonstrates that solar arrays concentrated in hail-prone states and high-density lithium-ion battery enclosures can suffer multi-million-dollar total losses when site engineering lags behind deployment speed.\n\n"
                "Specialty underwriters are responding not by retreating from energy-transition lines, but by codifying technical underwriting gates: requiring UL 9540A thermal-runaway testing, minimum enclosure separation distances, automated hail-stow software on single-axis solar trackers, and sublimits for non-certified panel glass."
            ),
            two_pages=(
                "## Executive Context\n\n"
                "Energy-transition infrastructure represents one of the largest structural growth engines for commercial property and engineering insurance over the next decade. "
                "Trillions in grid modernization, solar farms, offshore wind, and battery storage investments require specialized coverage spanning construction all-risks, delay-in-start-up (DSU), and operational property/business interruption.\n\n"
                "## Technical & Market Mechanics\n\n"
                "Loss engineering studies reveal two dominant failure modes. For utility-scale solar, large-diameter hailstorms in Texas and the Great Plains have produced single-site losses exceeding $50 million where thinner glass modules lacked automated steep-angle hail-stow protocols. "
                "For battery energy storage systems (BESS), thermal-runaway propagation across tightly packed containers creates prolonged fire-suppression events, environmental cleanup liabilities, and extended supply-chain replacement delays that inflate DSU payouts.\n\n"
                "Insurers embedding specialized risk engineers directly into pre-bind reviews are capturing 15% to 25% better technical loss ratios than generalist capacity providers by pricing module certification, enclosure spacing, and automated weather-stow telemetry explicitly.\n\n"
                "## Connections to Prior Research\n\n"
                "Solar hail exposure directly reinforces convective-storm loss patterns documented in **Severe Convective Storms Redefine Secondary-Peril Catastrophe Modeling**, while clean-energy developers increasingly adopt index covers explored in **Parametric Micro-Triggers & Record Catastrophe Bond Issuance**.\n\n"
                "## Portfolio & Operational Implications\n\n"
                "Energy and inland-marine underwriting teams should enforce engineering checklists at quote stage, cap aggregate solar accumulation per hail corridor, and coordinate sublimits with project-finance lenders early in the deal cycle.\n\n"
                "## Watchlist & Next Signals\n\n"
                "Watch updated NFPA 855 battery-storage fire codes, lender acceptance of hail-specific deductibles on utility solar, and emerging solid-state battery risk profiles."
            ),
            breadth_of_impact_score=80,
            novelty_score=86,
            importance_score=82.4,
            is_top_story_of_day=False,
            is_new_highlight=False,
            topics=["Energy Transition", "BESS", "Specialty Underwriting", "Engineering Risk"],
            source_site_ids=["site-munichre", "site-cm"],
            source_urls=[
                SourceRef(
                    title="Munich Re — Energy Transition & Renewable Underwriting",
                    url="https://www.munichre.com/en/insights.html",
                ),
                SourceRef(
                    title="Carrier Management — Specialty Property & Clean Energy Risk",
                    url="https://www.carriermanagement.com/news/",
                ),
            ],
            related_articles=[
                RelatedArticleRef(
                    id="art-scs-secondary-perils-2026",
                    title="Severe Convective Storms Redefine Secondary-Peril Catastrophe Modeling & Property Retentions",
                    connection="Utility-scale solar installations in hail corridors share the exact severe-convective-storm severity pressures hitting residential property.",
                ),
                RelatedArticleRef(
                    id="art-parametric-cat-bonds-2026",
                    title="Parametric Micro-Triggers & Record Catastrophe Bond Issuance Reshape Reinsurance Capital",
                    connection="Parametric weather and output covers complement physical-damage underwriting for renewable infrastructure.",
                ),
            ],
            evaluation=_passed_eval(
                revisions=0, format_conf=0.95, goal_conf=0.94, lang_conf=0.99, instr_conf=0.94
            ),
        ),
        ResearchArticle(
            id="art-telematics-adas-auto-2026",
            title="Connected-Vehicle Telematics & ADAS Repair Calibration Reshape Personal Auto Pricing Economics",
            published_at=_iso_days_ago(6, hour=16, minute=0),
            two_sentences=(
                "Advanced driver-assistance systems (ADAS) are measurably reducing collision frequency on newer vehicles, but sensor-laden bumpers and mandatory post-repair calibration are driving double-digit severity increases. "
                "Personal auto carriers combining OEM telematics streams with repair-network calibration standards are outperforming peers on both retention and loss ratio."
            ),
            two_paragraphs=(
                "Personal auto insurers have largely restored baseline rate adequacy after consecutive years of repair inflation, yet vehicle technology is fundamentally altering the frequency-versus-severity equation. "
                "While automatic emergency braking and lane-keep assist trim minor rear-end frequency by 12% to 20%, replacing windshields, radar modules, and lidar brackets—followed by OEM-mandated static and dynamic recalibration—turns formerly minor fender-benders into $4,000+ physical damage claims.\n\n"
                "Carriers leveraging consented driving-behavior telematics and direct-repair-program (DRP) calibration partnerships are gaining a structural pricing edge. "
                "However, privacy consent design and state filing rules around telematics surcharges require rigorous transparency to maintain policyholder trust and regulatory approval."
            ),
            two_pages=(
                "## Executive Context\n\n"
                "The modern vehicle fleet is transitioning rapidly into software-defined, sensor-dense mobility platforms. "
                "For personal auto actuaries, historical vehicle symbol tables built around metal-and-paint repair costs no longer accurately forecast physical-damage severity across trims with varying ADAS sensor suites.\n\n"
                "## Technical & Market Mechanics\n\n"
                "Two operational shifts define top-quartile auto performance. First, granular VIN-level build-sheet decoding allows underwriters to price ADAS collision-avoidance benefits alongside exact sensor-replacement and calibration cost curves—reducing physical-damage mispricing by 200 to 300 basis points across model years 2022–2026. "
                "Second, direct-repair shops equipped with in-house ADAS calibration rigs cut rental-car length-of-rental (LOR) by 3 to 5 days per claim compared with shops subletting calibration to dealerships.\n\n"
                "On the behavioral side, mobile and connected-car telematics remain the strongest individual-level risk differentiator, though recent regulatory scrutiny over third-party OEM data brokers reinforces that explicit, opt-in policyholder consent is mandatory.\n\n"
                "## Connections to Prior Research\n\n"
                "Connected-vehicle data provenance and consumer consent practices directly intersect with **State Regulators Tighten AI Model Governance & Unfair Discrimination Audits**, which places strict obligations on third-party external consumer data sources (ECDIS). "
                "Faster calibration triage also amplifies cycle-time gains examined in **Agentic Claims Triage & Multimodal FNOL Automation**.\n\n"
                "## Portfolio & Operational Implications\n\n"
                "Auto pricing and claims teams should update VIN-symbol models for trim-level sensor packages, audit OEM telematics consent trails, and expand DRP calibration capacity in core metro markets.\n\n"
                "## Watchlist & Next Signals\n\n"
                "Monitor state regulatory actions on connected-vehicle data brokers, EV battery total-loss thresholds, and collision-shop ADAS calibration cost indices."
            ),
            breadth_of_impact_score=82,
            novelty_score=78,
            importance_score=80.4,
            is_top_story_of_day=False,
            is_new_highlight=False,
            topics=["Personal Auto", "Telematics", "ADAS", "Claims Severity"],
            source_site_ids=["site-iii", "site-ij"],
            source_urls=[
                SourceRef(
                    title="Insurance Information Institute — Auto Repair & ADAS Trends",
                    url="https://www.iii.org/news-and-events",
                ),
                SourceRef(
                    title="Insurance Journal — Connected-Car Telematics & Auto Pricing",
                    url="https://www.insurancejournal.com/news/national/",
                ),
            ],
            related_articles=[
                RelatedArticleRef(
                    id="art-naic-ai-governance-2026",
                    title="State Regulators Tighten AI Model Governance & Unfair Discrimination Audits Across Underwriting",
                    connection="OEM telematics data brokers are scrutinized under state ECDIS and AI governance rules.",
                ),
                RelatedArticleRef(
                    id="art-claims-agentic-fnol-2026",
                    title="Agentic Claims Triage & Multimodal FNOL Automation Cut Cycle Times Without Inflating Leakage",
                    connection="Automated FNOL damage triage helps route ADAS-equipped vehicles to calibration-capable repair shops immediately.",
                ),
            ],
            evaluation=_passed_eval(
                revisions=0, format_conf=0.96, goal_conf=0.94, lang_conf=0.99, instr_conf=0.94
            ),
        ),
    ]


def build_seed_crawl_items() -> list[CrawlItem]:
    return [
        CrawlItem(
            id="crawl-naic-processed-001",
            site_id="site-naic",
            site_name="NAIC Newsroom",
            url="https://content.naic.org/newsroom/ai-examination-checklist-update",
            title="NAIC Committee Expands AI Governance Examination Playbook for Personal & Commercial Lines",
            published_at=_iso_days_ago(0, hour=10, minute=0),
            crawled_at=_iso_days_ago(0, hour=11, minute=32),
            summary="State examiners align on model-inventory, third-party ECDIS audit rights, and human-oversight controls across underwriting and claims.",
            full_text=(
                "State insurance regulators confirmed expanded market-conduct checklists implementing the NAIC AI Model Bulletin. "
                "Carriers must maintain live model inventories including third-party vendor scores, conduct recurring disparate-impact reviews, "
                "and preserve auditable human override logs for adverse underwriting and claims outcomes."
            ),
            outbound_links=["https://www.actuary.org/publications"],
            processed_by_researcher=True,
        ),
        CrawlItem(
            id="crawl-swissre-unprocessed-001",
            site_id="site-swissre",
            site_name="Swiss Re Institute",
            url="https://www.swissre.com/institute/research/wildfire-wui-underwriting-brief.html",
            title="Wildland-Urban Interface Expansion & Parcel-Level Fuel Mitigation Reshape Wildfire Reinsurance Pricing",
            published_at=_iso_days_ago(0, hour=13, minute=5),
            crawled_at=_iso_days_ago(0, hour=13, minute=10),
            summary=(
                "New actuarial data shows parcel-level defensible space, ember-resistant vents, and community fuel breaks "
                "can cut residential wildfire total-loss probabilities by 40% to 55%, creating a path back to sustainable private capacity."
            ),
            full_text=(
                "Swiss Re Institute's latest wildfire risk study examines how rapid housing growth across the wildland-urban interface (WUI) "
                "has driven insured wildfire losses upward even during moderate drought cycles. Crucially, multi-year loss-engineering telemetry "
                "from western U.S. states demonstrates that verified parcel-level hardening—Class A roofing, ember-resistant attic vents, "
                "five-foot non-combustible perimeter zones, and coordinated neighborhood brush clearance—reduces structure ignition probability "
                "by 40% to 55%. Regulators in several western states are simultaneously updating catastrophe-modeling filing rules so insurers "
                "can incorporate forward-looking wildfire peril models alongside mandatory mitigation discounts, potentially improving homeowners "
                "combined ratios by 250 to 400 basis points while restoring voluntary private-market capacity."
            ),
            outbound_links=[
                "https://www.artemis.bm/news/",
                "https://ibhs.org/wildfire/",
            ],
            processed_by_researcher=False,
        ),
    ]


def build_seed_feedback() -> list[FeedbackRecord]:
    return [
        FeedbackRecord(
            id="fb-seed-001",
            message="Please include quantitative combined-ratio, loss-cost, or capital impacts whenever source publications provide financial data, and favor primary actuarial/regulatory sources over vendor marketing blogs.",
            target_type="adhoc",
            target_id=None,
            target_label="Portfolio-wide guidance",
            included=True,
            status="included",
            routed_agents=["research_author", "trusted_site_scout"],
            assessment_paragraph=(
                "Your feedback has been incorporated into active Storage addendums for both the Research Author and the Trusted Source Scout. "
                "Going forward, newly authored research briefs will explicitly surface combined-ratio, loss-cost, and capital figures in their 2-paragraph and 2-page analyses whenever supported by underlying crawl data, while the Trusted Source Scout will weight primary actuarial, regulatory, and reinsurance publishers ahead of promotional vendor blogs."
            ),
            addendum_summary="Quantify financial/combined-ratio impacts in research briefs; prioritize primary actuarial/regulatory sources.",
            evaluation=_passed_eval(
                revisions=0, format_conf=0.97, goal_conf=0.96, lang_conf=0.99, instr_conf=0.96
            ),
            created_at=_iso_days_ago(3, hour=15, minute=20),
        )
    ]


def build_seed_workflow_runs() -> list[WorkflowRun]:
    return [
        WorkflowRun(
            id="run-seed-news-001",
            workflow="news_scout",
            status="succeeded",
            started_at=_iso_days_ago(0, hour=11, minute=30),
            completed_at=_iso_days_ago(0, hour=11, minute=46),
            revisions=0,
            evaluation=_passed_eval(revisions=0),
            summary="Checked 7 trusted sites via Web IQ; captured 1 new wildfire mitigation report from Swiss Re Institute and paused Casualty Actuarial Society after 3 consecutive unreachable days.",
            artifacts_created=1,
            details={"sites_checked": 7, "new_items": 1, "paused_alerts": 1},
        ),
        WorkflowRun(
            id="run-seed-research-001",
            workflow="research_author",
            status="succeeded",
            started_at=_iso_days_ago(0, hour=12, minute=20),
            completed_at=_iso_days_ago(0, hour=12, minute=30),
            revisions=0,
            evaluation=_passed_eval(revisions=0),
            summary="Authored 'State Regulators Tighten AI Model Governance & Unfair Discrimination Audits' offline from Azure Storage + Foundry IQ and selected it as Top Story of the Day (score 92.6).",
            artifacts_created=1,
            details={"top_story_id": "art-naic-ai-governance-2026", "importance_score": 92.6},
        ),
    ]
