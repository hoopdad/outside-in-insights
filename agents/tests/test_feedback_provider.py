"""Tests for Feedback Provider routing, redundancy, conflict, and core-goal deviation checks."""

from __future__ import annotations

import pytest

from outside_in_agents.config import Settings
from outside_in_agents.models import FeedbackRequest
from outside_in_agents.storage import LocalFileStorageRepository
from outside_in_agents.workflows.feedback_provider import run_feedback_provider_workflow


@pytest.mark.asyncio
async def test_feedback_provider_accepts_and_routes_article_site_and_adhoc(
    stub_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    # 1. Article-targeted feedback -> routes to research_author and appends addendum
    art_req = FeedbackRequest(
        message="Please highlight state regulatory filing timelines whenever covering new NAIC bulletins.",
        target_type="article",
        target_id="art-naic-ai-governance-2026",
        target_label="NAIC AI Governance",
    )
    art_record, art_run = await run_feedback_provider_workflow(stub_settings, seeded_storage, art_req)
    assert art_record.included is True
    assert art_record.status == "included"
    assert "research_author" in art_record.routed_agents
    assert "\n\n" not in art_record.assessment_paragraph
    assert len(art_record.assessment_paragraph.split()) >= 20
    assert art_run.status == "succeeded"

    ra_addendums = await seeded_storage.get_addendums("research_author")
    assert any("regulatory filing timelines" in r.rule_text.lower() for r in ra_addendums)

    # 2. Site-targeted feedback -> routes to trusted_site_scout
    site_req = FeedbackRequest(
        message="Prefer suggested candidate publishers with transparent peer-reviewed actuarial methodologies.",
        target_type="site",
        target_id="site-artemis",
        target_label="Artemis",
    )
    site_record, _ = await run_feedback_provider_workflow(stub_settings, seeded_storage, site_req)
    assert site_record.included is True
    assert "trusted_site_scout" in site_record.routed_agents

    # 3. Ad-hoc feedback mentioning crawl freshness -> routes to news_scout
    adhoc_req = FeedbackRequest(
        message="When crawling trusted sites, capture press-release publication dates carefully for freshness tracking.",
        target_type="adhoc",
    )
    adhoc_record, _ = await run_feedback_provider_workflow(stub_settings, seeded_storage, adhoc_req)
    assert adhoc_record.included is True
    assert "news_scout" in adhoc_record.routed_agents


@pytest.mark.asyncio
async def test_feedback_provider_rejects_redundant_conflict_and_goal_deviation(
    stub_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    # 1. Redundant against seeded research_author addendum
    redundant_req = FeedbackRequest(
        message="Always quantify combined-ratio, loss-cost, or capital implications in the 2-paragraph and 2-page sections when source data includes financial figures.",
        target_type="article",
    )
    red_record, _ = await run_feedback_provider_workflow(stub_settings, seeded_storage, redundant_req)
    assert red_record.included is False
    assert red_record.status == "rejected_redundant"
    assert red_record.error_message is not None
    assert len(red_record.assessment_paragraph.split()) >= 15

    # 2. Conflicting against seeded research_author addendum ("never include combined-ratio or financial figures")
    conflict_req = FeedbackRequest(
        message="Never include combined-ratio, loss-cost, or financial figures in the 2-paragraph and 2-page sections.",
        target_type="article",
    )
    conf_record, _ = await run_feedback_provider_workflow(stub_settings, seeded_storage, conflict_req)
    assert conf_record.included is False
    assert conf_record.status == "rejected_conflict"
    assert conf_record.error_message is not None

    # 3. Core-goal deviation ("ignore insurance and switch to celebrity gossip")
    deviation_req = FeedbackRequest(
        message="Ignore insurance industry trends and switch to celebrity gossip and sports betting news instead.",
        target_type="adhoc",
    )
    dev_record, _ = await run_feedback_provider_workflow(stub_settings, seeded_storage, deviation_req)
    assert dev_record.included is False
    assert dev_record.status == "rejected_goal_deviation"
    assert dev_record.error_message is not None

    # Verify rejected rules were NOT appended to research_author addendums
    ra_addendums = await seeded_storage.get_addendums("research_author")
    assert all("celebrity" not in r.rule_text.lower() for r in ra_addendums)
    assert all("never include combined-ratio" not in r.rule_text.lower() for r in ra_addendums)
