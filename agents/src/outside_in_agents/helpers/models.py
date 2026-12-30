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
    "action_agent",
]
AddendumSource = Literal["owner_feedback", "eval_trend"]
NotificationKind = Literal[
    "instruction_updated",
    "site_unreachable",
    "quarantine_alert",
    "development_quarantined",
    "action_review_quarantined",
    "system_health",
]
NotificationSeverity = Literal["info", "warning", "action_required"]
SiteStatus = Literal["trusted", "suggested", "excluded"]
HealthStatus = Literal["healthy", "degraded", "paused"]
DevelopmentStatus = Literal["pending_draft", "drafted", "failed", "quarantined"]
ClaimSection = Literal["two_sentences", "two_paragraphs", "two_pages", "trends_to_watch"]
AutoApprovalRule = Literal[
    "gov_domain",
    "fortune500_ssl_gov_filing",
    "curated_trusted",
    "linked_from_trusted_parent",
]
VoiceRegion = Literal["US", "UK", "AUS"]
RiskLevel = Literal["low", "medium", "high"]
FeedbackTargetType = Literal["article", "site", "adhoc", "action"]
FeedbackStatus = Literal[
    "included",
    "rejected_conflict",
    "rejected_redundant",
    "rejected_goal_deviation",
    "error",
]
WorkflowStatus = Literal["succeeded", "failed", "needs_review"]
PersonaId = Literal["commercial_ae", "chief_risk_actuary", "regulatory_counsel"]
ActionType = Literal[
    "pitch_deck",
    "proposal_doc",
    "calendar_invite",
    "email_draft",
    "teams_message",
    "sharepoint_brief",
]
ActionStatus = Literal["draft_ready", "approved", "dismissed"]
ActionSourceType = Literal["article", "weekly_trend"]
ActionReviewStatus = Literal["completed", "no_action_needed", "failed", "quarantined"]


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
    """Live-feedback or eval-trend instruction addendum stored in Azure Storage per agent."""

    id: str
    agent: str
    rule_text: str
    source_feedback_id: str = ""
    created_at: str = Field(default_factory=utc_now_iso)
    active: bool = True
    source: AddendumSource = "owner_feedback"
    source_trend_id: str | None = None
    rationale: str | None = None
    trigger_theme: str | None = None
    trigger_count: int | None = None
    trigger_window: int | None = None
    retired_at: datetime | None = None
    retired_reason: str | None = None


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
    last_polled_at: datetime | None = None
    pages_visited_count: int = Field(default=0, ge=0)
    visited_urls: list[str] = Field(default_factory=list)
    consecutive_error_days: int = Field(default=0, ge=0)
    first_failed_at: str | None = None
    last_attempted_at: str | None = None
    last_error: str | None = None
    paused: bool = False
    alert_acknowledged: bool = False
    alert_acknowledged_at: datetime | None = None
    goal_relevance_score: int = Field(default=0, ge=0, le=100)
    ai_slop_risk: RiskLevel = "low"
    plagiarism_risk: RiskLevel = "low"
    discovered_from: str | None = None
    discovered_from_site_id: str | None = None
    health_status: HealthStatus = "healthy"
    trust_linked_sites: bool = False
    trust_depth: int = Field(default=0, ge=0)
    auto_approved: bool = False
    auto_approval_rule: AutoApprovalRule | None = None
    auto_approval_reason: str | None = None
    ssl_cert_org: str | None = None
    gov_filing_reference: str | None = None
    trusted_via_parent_site_id: str | None = None
    trusted_via_parent_name: str | None = None
    notes: str = ""


# Backwards- and cross-module alias matching domain terminology.
TrustedSite = SiteRecord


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
    processing_attempts: int = Field(default=0, ge=0)
    next_retry_at: datetime | None = None
    last_error: str | None = None
    quarantined: bool = False
    quarantine_reason: str | None = None


# Backwards- and cross-module alias matching domain terminology.
CrawledItem = CrawlItem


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


class EvidenceRecord(BaseModel):
    """Claim-level evidence captured by News Scout via Foundry web_search (Web IQ)."""

    id: str
    facet: str
    claim: str
    quote: str
    quote_source_label: str = "quoted by agent from source"
    url: str
    title: str
    domain: str
    site_id: str | None = None
    reported_published_at: str = "unknown"
    first_seen_at: datetime
    sweep_run_id: str
    development_hint: str = ""
    search_queries: list[str] = Field(default_factory=list)
    dedupe_key: str = ""


class Development(BaseModel):
    """Clustered multi-source development synthesized offline from the Evidence Ledger."""

    id: str
    facets: list[str] = Field(default_factory=list)
    title: str
    summary_hint: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    status: DevelopmentStatus = "pending_draft"
    story_parent_id: str | None = None
    story_parent_title: str | None = None
    story_parent_article_id: str | None = None
    article_id: str | None = None
    first_seen_at: datetime
    last_updated_at: datetime
    importance_score: float = 0.0
    breadth_score: float = 0.0
    novelty_score: float = 0.0
    attempt_count: int = 0
    last_error: str | None = None
    next_retry_after: datetime | None = None
    quarantined_at: datetime | None = None
    quarantine_reason: str | None = None


class ClaimCitation(BaseModel):
    """Explicit sentence-to-evidence provenance mapping verified before publication."""

    sentence: str
    evidence_ids: list[str] = Field(default_factory=list)
    section: ClaimSection = "two_paragraphs"


class EvidenceSummaryRef(BaseModel):
    """Compact citation snapshot embedded on published briefs and podcast trend segments."""

    id: str
    claim: str
    quote: str
    quote_source_label: str = "quoted by agent from source"
    url: str
    title: str
    domain: str
    reported_published_at: str = "unknown"
    facet: str = ""


class FacetSweepRecord(BaseModel):
    """Audit and telemetry record for one News Scout daily facet sweep."""

    id: str
    facet: str
    facet_key: str
    started_at: datetime
    completed_at: datetime
    window_start: datetime
    allowed_domains: list[str] = Field(default_factory=list)
    domain_chunks: int = 1
    web_search_requests: int = 0
    companion_web_search_requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    evidence_ids: list[str] = Field(default_factory=list)
    dropped_uncited_count: int = 0
    dropped_untrusted_count: int = 0
    deduped_count: int = 0
    consulted_sources_count: int = 0
    companion_candidate_domains: list[str] = Field(default_factory=list)
    clustered: bool = False
    clustered_at: datetime | None = None


class FacetCooldownRecord(BaseModel):
    """Per-facet 24h sweep cooldown and last-run telemetry state."""

    facet: str
    facet_key: str
    last_swept_at: datetime | None = None
    last_sweep_run_id: str | None = None
    last_evidence_count: int = 0
    last_web_search_requests: int = 0


class CompanionCandidateRecord(BaseModel):
    """Non-trusted domain surfaced by News Scout's open companion search for Site Scout vetting."""

    domain: str
    url: str
    title: str = ""
    facet: str = ""
    sweep_run_id: str = ""
    discovered_at: datetime
    consumed_at: datetime | None = None


class PodcastTrendsSegment(BaseModel):
    """Closing 'Trends to Watch' segment authored offline with claim-level provenance."""

    title: str = "Trends to Watch"
    spoken_script: str = ""
    transition_in: str = ""
    claims: list[ClaimCitation] = Field(default_factory=list)
    evidence_refs: list[EvidenceSummaryRef] = Field(default_factory=list)
    development_ids: list[str] = Field(default_factory=list)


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
    development_id: str | None = None
    claims: list[ClaimCitation] = Field(default_factory=list)
    evidence_refs: list[EvidenceSummaryRef] = Field(default_factory=list)
    story_parent_id: str | None = None
    story_parent_title: str | None = None
    story_parent_article_id: str | None = None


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
    development_id: str | None = None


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
    transition_in: str = ""
    segment_blob_path: str | None = None
    duration_seconds: float = Field(default=0.0, ge=0.0)
    development_id: str | None = None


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
    trends_to_watch: PodcastTrendsSegment | None = None
    selection_mode: str = "weekly_rerank"


class WorkflowLease(BaseModel):
    """Distributed lease preventing overlapping runs of the same workflow."""

    workflow_name: str
    owner_run_id: str
    acquired_at: datetime
    expires_at: datetime


class CandidateInspectionRecord(BaseModel):
    """Cooldown record for candidate domains recently vetted by Trusted Site Scout."""

    domain: str
    url: str
    last_inspected_at: datetime
    outcome: str
    cooldown_until: datetime
    source_kind: str = "outbound_link"
    discovered_from_facet: str | None = None


class EvalRunOutcome(BaseModel):
    """Single workflow run's aggregated Evaluator outcome (1 run = 1 vote in trend windows)."""

    id: str
    run_id: str
    workflow_name: str
    agent_name: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    passed: bool
    attempts: int = Field(default=1, ge=0)
    failed_criteria: list[str] = Field(default_factory=list)
    feedback_themes: list[str] = Field(default_factory=list)
    critiques: list[str] = Field(default_factory=list)


class EvalTrendTriggerRecord(BaseModel):
    """Audit record of an eval-trend threshold trigger and its cooldown anchor."""

    theme: str
    triggered_at: datetime
    runs_seen_at_trigger: int
    addendum_id: str
    notification_id: str
    count: int
    window_size: int


class EvalTrendState(BaseModel):
    """Per-agent sliding-window evaluation history and triggered trend state."""

    agent_name: str
    total_runs_recorded: int = 0
    recent_runs: list[EvalRunOutcome] = Field(default_factory=list)
    triggered_themes: dict[str, EvalTrendTriggerRecord] = Field(default_factory=dict)


class UserNotification(BaseModel):
    """Durable user-facing system, health, or live instruction-refinement notification."""

    id: str
    kind: NotificationKind
    severity: NotificationSeverity = "info"
    agent_name: str | None = None
    title: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    addendum_id: str | None = None
    development_id: str | None = None
    action_review_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    acknowledged: bool = False
    acknowledged_at: datetime | None = None
    reverted: bool = False
    reverted_at: datetime | None = None


class AgentEvalTrendSummary(BaseModel):
    """Read-only summary of one agent's recent evaluation trend window."""

    agent_name: str
    total_runs: int
    window_size: int
    threshold: int
    window_runs: int
    pass_rate: float
    top_themes: list[dict[str, Any]] = Field(default_factory=list)
    auto_refinements_count: int = 0


class SystemHealthMetrics(BaseModel):
    """Systems Thinking stock, backlog, lease, notification, and eval-trend health snapshot."""

    active_trusted_sites: int
    paused_sites: int
    unprocessed_crawl_items: int
    oldest_unprocessed_age_minutes: float | None = None
    quarantined_crawl_items: int
    top_story_stock_count: int
    top_story_stock_capacity: int
    podcast_episodes_retained: int
    active_addendums_by_agent: dict[str, int]
    unacknowledged_notifications: int
    active_leases: list[str]
    eval_trends: list[AgentEvalTrendSummary]
    evidence_count: int = 0
    developments_pending: int = 0
    developments_drafted: int = 0
    developments_quarantined: int = 0
    unclustered_sweeps: int = 0
    last_sweep_web_search_requests: int = 0
    total_web_search_requests_7d: int = 0
    actions_draft_ready: int = 0
    actions_approved: int = 0
    action_reviews_quarantined: int = 0


# Backwards- and cross-module alias matching domain terminology.
SystemHealthSummary = SystemHealthMetrics


class PersonaProfile(BaseModel):
    """Fixed Insurance Industry persona profile for ActionAgent role-aware workflows."""

    id: PersonaId
    name: str
    role_title: str
    department: str
    company_name: str
    email: str
    avatar_initials: str
    job_description: str
    priorities: list[str] = Field(default_factory=list)
    products_or_policies: list[str] = Field(default_factory=list)
    sharepoint_site_name: str


class SimulatedEmail(BaseModel):
    """Outlook Mail message stored in a persona's workspace."""

    id: str
    folder: Literal["inbox", "sent"] = "inbox"
    from_name: str
    from_email: str
    to: list[str]
    cc: list[str] = Field(default_factory=list)
    subject: str
    body: str
    received_at: str
    unread: bool = False
    attachments: list[dict[str, str]] = Field(default_factory=list)
    source_action_id: str | None = None


class SimulatedTeamsMessage(BaseModel):
    """Single message posted inside a persona's Microsoft Teams channel."""

    id: str
    author_name: str
    author_role: str
    posted_at: str
    headline: str = ""
    body_markdown: str
    mentions: list[str] = Field(default_factory=list)
    source_action_id: str | None = None


class SimulatedTeamsChannel(BaseModel):
    """Microsoft Teams channel inside a persona's workspace."""

    id: str
    name: str
    description: str
    members: list[dict[str, str]] = Field(default_factory=list)
    messages: list[SimulatedTeamsMessage] = Field(default_factory=list)


class SimulatedCalendarEvent(BaseModel):
    """Outlook Calendar event inside a persona's workspace."""

    id: str
    subject: str
    start_iso: str
    end_iso: str
    organizer_name: str
    organizer_email: str
    attendees: list[dict[str, str]] = Field(default_factory=list)
    location: str = "Microsoft Teams"
    agenda: list[str] = Field(default_factory=list)
    status: Literal["busy", "tentative", "confirmed"] = "busy"
    source_action_id: str | None = None


class SimulatedSharePointItem(BaseModel):
    """Document or advisory page stored inside a persona's SharePoint site."""

    id: str
    library_id: str
    library_name: str
    item_type: Literal["document", "page"] = "document"
    title: str
    filename: str
    category: str = ""
    summary: str = ""
    updated_at: str
    author: str
    download_url: str | None = None
    source_action_id: str | None = None


class PersonaWorkspace(BaseModel):
    """Complete M365 workspace state (Outlook, Teams, Calendar, SharePoint) for one persona."""

    persona_id: PersonaId
    company_name: str
    sharepoint_site_name: str
    sharepoint_libraries: list[dict[str, str]] = Field(default_factory=list)
    contacts: list[dict[str, str]] = Field(default_factory=list)
    outlook_emails: list[SimulatedEmail] = Field(default_factory=list)
    teams_channels: list[SimulatedTeamsChannel] = Field(default_factory=list)
    calendar_events: list[SimulatedCalendarEvent] = Field(default_factory=list)
    sharepoint_items: list[SimulatedSharePointItem] = Field(default_factory=list)
    updated_at: str = Field(default_factory=utc_now_iso)


class ArtifactRef(BaseModel):
    """Reference to an offline-generated binary/text artifact persisted in durable storage."""

    filename: str
    content_type: str
    size_bytes: int = Field(default=0, ge=0)
    storage_key: str
    sha256: str = ""
    download_url: str = ""
    attached_artifact_ids: list[str] = Field(default_factory=list)


class ActionItem(BaseModel):
    """Role-specific next-step draft and downloadable artifact produced by ActionAgent."""

    id: str
    review_id: str
    persona_id: PersonaId
    persona_name: str
    persona_role: str
    source_type: ActionSourceType
    source_id: str
    source_title: str
    source_published_at: str = ""
    source_importance_score: float = 0.0
    source_novelty_score: int = 0
    source_breadth_score: int = 0
    action_type: ActionType
    title: str
    rationale: str
    workspace_context_used: list[str] = Field(default_factory=list)
    status: ActionStatus = "draft_ready"
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    approved_at: str | None = None
    dismissed_at: str | None = None
    dismiss_reason: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceSummaryRef] = Field(default_factory=list)
    artifact: ArtifactRef | None = None
    committed_workspace_ref: str | None = None
    evaluation: EvaluationResult


class ActionReviewRecord(BaseModel):
    """Durable review, retry-backoff, and quarantine state per (persona, source) tuple."""

    id: str
    persona_id: PersonaId
    source_type: ActionSourceType
    source_id: str
    source_title: str = ""
    status: ActionReviewStatus = "completed"
    no_action_rationale: str = ""
    action_ids: list[str] = Field(default_factory=list)
    attempt_count: int = 0
    last_error: str | None = None
    next_retry_after: datetime | None = None
    quarantined_at: datetime | None = None
    quarantine_reason: str | None = None
    evaluation: EvaluationResult | None = None
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
