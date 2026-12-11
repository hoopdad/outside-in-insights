"""Pydantic v2 domain and API contract models for Outside-in Insights."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, computed_field

AgentName = Literal[
    "news_scout",
    "trusted_site_scout",
    "research_author",
    "feedback_provider",
    "podcast_producer",
]
SiteStatus = Literal["trusted", "suggested", "excluded"]
HealthStatus = Literal["healthy", "degraded", "paused"]
AutoApprovalRule = Literal[
    "gov_domain",
    "fortune500_ssl_gov_filing",
    "curated_trusted",
    "linked_from_trusted_parent",
]
VoiceRegion = Literal["US", "UK", "AUS"]
RiskLevel = Literal["low", "medium", "high"]
FeedbackTargetType = Literal["article", "site", "adhoc"]
FeedbackStatus = Literal[
    "included",
    "rejected_conflict",
    "rejected_redundant",
    "rejected_goal_deviation",
    "error",
]
WorkflowStatus = Literal["succeeded", "failed", "needs_review"]


def utc_now_iso() -> str:
    """Return the current UTC timestamp formatted as RFC 3339."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class EvaluationCheck(BaseModel):
    """Single yes/no quality check evaluated by Microsoft Decision 1.1."""

    passed: bool
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = ""
    probabilities: dict[str, float] = Field(default_factory=dict)


class EvaluationResult(BaseModel):
    """Aggregated Evaluator receipt across all four quality criteria."""

    passed: bool
    revisions: int = Field(default=0, ge=0)
    model: str = "Microsoft-Decision-1.1"
    checks: dict[str, EvaluationCheck] = Field(default_factory=dict)
    revision_feedback: str = ""
    request_id: str | None = None


class GoalConfig(BaseModel):
    """Owner goals shared across every agent in Outside-in Insights."""

    owner_name: str
    industry_focus: str
    goals: list[str]
    language: str = "en"
    updated_at: str = Field(default_factory=utc_now_iso)


class AddendumRule(BaseModel):
    """Live-feedback instruction addendum stored in Azure Storage per agent."""

    id: str
    agent: str
    rule_text: str
    source_feedback_id: str
    created_at: str = Field(default_factory=utc_now_iso)
    active: bool = True


class SiteRecord(BaseModel):
    """Tracked public website (trusted, suggested by Scout, or excluded)."""

    id: str
    name: str
    domain: str
    url: str
    status: SiteStatus
    in_web_iq: bool = False
    description: str = ""
    last_visited_at: str | None = None
    pages_visited_count: int = Field(default=0, ge=0)
    visited_urls: list[str] = Field(default_factory=list)
    consecutive_error_days: int = Field(default=0, ge=0)
    first_failed_at: str | None = None
    last_attempted_at: str | None = None
    last_error: str | None = None
    paused: bool = False
    goal_relevance_score: int = Field(default=0, ge=0, le=100)
    ai_slop_risk: RiskLevel = "low"
    plagiarism_risk: RiskLevel = "low"
    discovered_from: str | None = None
    discovered_from_site_id: str | None = None
    health_status: HealthStatus = "healthy"
    trust_linked_sites: bool = False
    auto_approved: bool = False
    auto_approval_rule: AutoApprovalRule | None = None
    auto_approval_reason: str | None = None
    ssl_cert_org: str | None = None
    gov_filing_reference: str | None = None
    trusted_via_parent_site_id: str | None = None
    trusted_via_parent_name: str | None = None
    notes: str = ""


class UnreachableAlert(BaseModel):
    """Owner notification surfaced when a trusted site fails for 3+ consecutive days."""

    site_id: str
    site_name: str
    url: str
    consecutive_error_days: int = Field(ge=1)
    last_error: str | None = None
    paused: bool = True
    first_failed_at: str | None = None
    last_attempted_at: str | None = None


class CrawlItem(BaseModel):
    """New article or report captured by News Scout and saved to Azure Storage."""

    id: str
    site_id: str
    site_name: str
    url: str
    title: str
    published_at: str
    crawled_at: str = Field(default_factory=utc_now_iso)
    summary: str
    full_text: str
    outbound_links: list[str] = Field(default_factory=list)
    processed_by_researcher: bool = False


class SourceRef(BaseModel):
    """Attribution link back to a source publication."""

    title: str
    url: str
    site_name: str | None = None
    published_at: str | None = None
    crawled_at: str | None = None
    excerpt: str | None = None


class RelatedArticleRef(BaseModel):
    """Cross-article connection discovered via Foundry IQ."""

    id: str
    title: str
    connection: str


class ResearchArticle(BaseModel):
    """Research synthesis authored strictly offline from Azure Storage + Foundry IQ."""

    id: str
    title: str
    published_at: str
    two_sentences: str
    two_paragraphs: str
    two_pages: str
    breadth_of_impact_score: int = Field(ge=0, le=100)
    novelty_score: int = Field(ge=0, le=100)
    importance_score: float = Field(ge=0.0, le=100.0)
    is_top_story_of_day: bool = False
    is_new_highlight: bool = False
    topics: list[str] = Field(default_factory=list)
    source_site_ids: list[str] = Field(default_factory=list)
    source_urls: list[SourceRef] = Field(default_factory=list)
    related_articles: list[RelatedArticleRef] = Field(default_factory=list)
    evaluation: EvaluationResult


class FeedbackRequest(BaseModel):
    """Single-turn owner feedback submitted from Today's News or Trusted Sites."""

    message: str = Field(min_length=1, max_length=4000)
    target_type: FeedbackTargetType = "adhoc"
    target_id: str | None = None
    target_label: str | None = None


class FeedbackRecord(BaseModel):
    """Persisted outcome of Feedback Provider routing, conflict audit, and addendum update."""

    id: str
    message: str
    target_type: FeedbackTargetType = "adhoc"
    target_id: str | None = None
    target_label: str | None = None
    included: bool
    status: FeedbackStatus
    routed_agents: list[str] = Field(default_factory=list)
    assessment_paragraph: str
    addendum_summary: str | None = None
    error_message: str | None = None
    evaluation: EvaluationResult | None = None
    created_at: str = Field(default_factory=utc_now_iso)


class WorkflowRun(BaseModel):
    """Audit record for a primary-agent <-> Decision-1.1 evaluator workflow execution."""

    id: str
    workflow: str
    status: WorkflowStatus
    started_at: str
    completed_at: str
    revisions: int = Field(default=0, ge=0)
    evaluation: EvaluationResult | None = None
    summary: str
    artifacts_created: int = Field(default=0, ge=0)
    details: dict[str, Any] = Field(default_factory=dict)


class TopStoryRef(BaseModel):
    """Lightweight Top Story reference flowing into the Weekly Podcast Stock."""

    article_id: str
    title: str
    published_at: str
    recorded_at: str = Field(default_factory=utc_now_iso)
    topics: list[str] = Field(default_factory=list)
    importance_score: float = Field(default=0.0, ge=0.0, le=100.0)


class TopStoryStock(BaseModel):
    """Systems Dynamics Stock & Flow state bounded at the 7 most recent distinct Top Stories."""

    max_size: int = Field(default=7, ge=1, le=30)
    entries: list[TopStoryRef] = Field(default_factory=list)
    inflow_queue: list[TopStoryRef] = Field(default_factory=list)
    inflow_total: int = Field(default=0, ge=0)
    drained_total: int = Field(default=0, ge=0)
    updated_at: str = Field(default_factory=utc_now_iso)

    @computed_field
    @property
    def count(self) -> int:
        return len(self.entries)


class LastUserProfile(BaseModel):
    """Minimal authenticated listener name captured from ACA Entra ID headers (zero tokens/claims)."""

    display_name: str
    first_name: str
    updated_at: str = Field(default_factory=utc_now_iso)


class VoiceProfile(BaseModel):
    """Microsoft Foundry Speech neural voice configuration for US -> UK -> AUS rotation."""

    voice_name: str
    voice_id: str
    voice_region: VoiceRegion
    voice_locale: str
    voice_family: str
    style: str = ""


class VoiceRotationState(BaseModel):
    """Durable rotation pointer and recent greeting history for Weekly Podcast hosts."""

    next_index: int = Field(default=0, ge=0)
    recent_greetings: list[str] = Field(default_factory=list)
    updated_at: str = Field(default_factory=utc_now_iso)


class PodcastStorySegment(BaseModel):
    """One grounded story segment drained from the Top-Story Stock and synthesized into MP3."""

    article_id: str
    title: str
    published_at: str
    topics: list[str] = Field(default_factory=list)
    importance_score: float = Field(default=0.0, ge=0.0, le=100.0)
    script_text: str
    segment_blob_path: str | None = None
    duration_seconds: float = Field(default=0.0, ge=0.0)


class PodcastEpisode(BaseModel):
    """Published weekly podcast episode metadata backed by a single streamable MP3 blob."""

    id: str
    title: str
    published_at: str = Field(default_factory=utc_now_iso)
    week_label: str = ""
    listener_name: str = "friend"
    voice_name: str
    voice_id: str
    voice_region: VoiceRegion
    voice_locale: str
    voice_family: str
    greeting_text: str
    closing_text: str
    script_markdown: str = ""
    summary: str
    story_count: int = Field(default=0, ge=0)
    stories: list[PodcastStorySegment] = Field(default_factory=list)
    audio_blob_path: str
    audio_url: str
    audio_content_type: str = "audio/mpeg"
    audio_size_bytes: int = Field(default=0, ge=0)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    language: str = "en"
    evaluation: EvaluationResult | None = None
