"""Initial Owner Goals and trusted Web IQ site configuration for Outside-in Insights.

Only Owner Goals and the 7 healthy initial Web IQ trusted sites are seeded when
a fresh store starts. Zero demo articles, zero fake crawl items, zero fake
unreachable alerts, and zero fake workflow runs are ever seeded.
"""

from __future__ import annotations

from outside_in_agents.helpers.models import GoalConfig, SiteRecord, utc_now_iso


def build_seed_goals() -> GoalConfig:
    """Return the initial Owner Goals shared across all agents."""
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
    """Return the 7 healthy initial Web IQ trusted sites."""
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
            goal_relevance_score=91,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
        SiteRecord(
            id="site-cm",
            name="Carrier Management",
            domain="www.carriermanagement.com",
            url="https://www.carriermanagement.com/",
            status="trusted",
            in_web_iq=True,
            description="Executive P&C carrier strategy, underwriting modernization, and actuarial technology coverage.",
            consecutive_error_days=0,
            paused=False,
            goal_relevance_score=92,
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
            description="Specialized reporting on catastrophe bonds, insurance-linked securities, and parametric risk transfer.",
            consecutive_error_days=0,
            paused=False,
            goal_relevance_score=94,
            ai_slop_risk="low",
            plagiarism_risk="low",
            discovered_from="Initial Web IQ seed",
        ),
    ]
