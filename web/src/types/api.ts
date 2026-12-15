export interface EvaluationCheck {
  passed: boolean;
  confidence: number;
  rationale: string;
}

export interface EvaluationChecks {
  format_match: EvaluationCheck;
  goal_alignment: EvaluationCheck;
  language_match: EvaluationCheck;
  instruction_compliance: EvaluationCheck;
}

export interface EvaluationResult {
  passed: boolean;
  revisions: number;
  model: string;
  checks: EvaluationChecks;
  revision_feedback: string;
}

export interface SourceRef {
  title: string;
  url: string;
  site_name?: string | null;
  published_at?: string | null;
  crawled_at?: string | null;
  excerpt?: string | null;
}

export interface RelatedArticleRef {
  id: string;
  title: string;
  connection: string;
}

export type ClaimSection =
  | "two_sentences"
  | "two_paragraphs"
  | "two_pages"
  | "trends_to_watch";

export interface ClaimCitation {
  sentence: string;
  evidence_ids: string[];
  section?: ClaimSection;
}

export interface EvidenceSummaryRef {
  id: string;
  claim: string;
  quote: string;
  quote_source_label?: string;
  url: string;
  title: string;
  domain: string;
  reported_published_at?: string;
  facet?: string;
}

export type DevelopmentStatus =
  | "pending_draft"
  | "drafted"
  | "failed"
  | "quarantined";

export interface Development {
  id: string;
  facets: string[];
  title: string;
  summary_hint?: string;
  evidence_ids: string[];
  status: DevelopmentStatus;
  story_parent_id?: string | null;
  story_parent_title?: string | null;
  story_parent_article_id?: string | null;
  article_id?: string | null;
  first_seen_at: string;
  last_updated_at: string;
  importance_score: number;
  breadth_score: number;
  novelty_score: number;
  attempt_count?: number;
  last_error?: string | null;
  next_retry_after?: string | null;
  quarantined_at?: string | null;
  quarantine_reason?: string | null;
}

export interface DevelopmentsListResponse {
  items: Development[];
  total: number;
}

export interface DevelopmentRequeueResponse {
  development: Development;
  message: string;
}

export interface ResearchArticle {
  id: string;
  title: string;
  published_at: string;
  two_sentences: string;
  two_paragraphs: string;
  two_pages: string;
  breadth_of_impact_score: number;
  novelty_score: number;
  importance_score: number;
  is_top_story_of_day: boolean;
  is_new_highlight: boolean;
  topics: string[];
  source_site_ids: string[];
  source_urls: SourceRef[];
  related_articles: RelatedArticleRef[];
  evaluation: EvaluationResult;
  development_id?: string | null;
  claims?: ClaimCitation[];
  evidence_refs?: EvidenceSummaryRef[];
  story_parent_id?: string | null;
  story_parent_title?: string | null;
  story_parent_article_id?: string | null;
}

export type SiteStatus = "trusted" | "suggested" | "excluded";
export type RiskLevel = "low" | "medium" | "high";

export interface SiteRecord {
  id: string;
  name: string;
  domain: string;
  url: string;
  status: SiteStatus;
  in_web_iq: boolean;
  description: string;
  last_visited_at: string | null;
  pages_visited_count: number;
  visited_urls: string[];
  consecutive_error_days: number;
  first_failed_at: string | null;
  last_attempted_at: string | null;
  last_error: string | null;
  paused: boolean;
  goal_relevance_score: number;
  ai_slop_risk: RiskLevel;
  plagiarism_risk: RiskLevel;
  discovered_from: string | null;
  notes: string;
  trust_linked_sites?: boolean;
  trust_depth?: number;
  alert_acknowledged?: boolean;
  alert_acknowledged_at?: string | null;
  auto_approved?: boolean;
  auto_approval_rule?: string | null;
  auto_approval_reason?: string | null;
  ssl_cert_org?: string | null;
  gov_filing_reference?: string | null;
  trusted_via_parent_site_id?: string | null;
  trusted_via_parent_name?: string | null;
}

export interface SiteTrustLinksResponse {
  site: SiteRecord;
  auto_trusted_children: SiteRecord[];
  web_iq_synced: boolean;
  web_iq_sync_status?: WebIqSyncStatus;
  message: string;
  capped_count?: number;
  max_linked_sites_per_parent?: number | null;
}

export interface PodcastStorySegment {
  article_id: string;
  title: string;
  published_at: string;
  topics: string[];
  importance_score: number;
  script_text?: string;
  transition_in?: string;
  segment_blob_path?: string | null;
  duration_seconds?: number;
  development_id?: string | null;
}

export type PodcastStoryItem = PodcastStorySegment;

export interface PodcastTrendsSegment {
  title?: string;
  spoken_script?: string;
  transition_in?: string;
  claims?: ClaimCitation[];
  evidence_refs?: EvidenceSummaryRef[];
  development_ids?: string[];
}

export interface PodcastVoiceInfo {
  voice_name: string;
  voice_id: string;
  voice_region: "US" | "UK" | "AUS" | string;
  voice_locale: string;
  voice_family: string;
  style?: string;
}

export interface PodcastEpisode {
  id: string;
  title: string;
  published_at: string;
  week_label?: string;
  listener_name: string;
  voice_name: string;
  voice_id: string;
  voice_region: string;
  voice_locale: string;
  voice_family: string;
  greeting_text: string;
  closing_text: string;
  script_markdown: string;
  summary?: string;
  story_count?: number;
  audio_blob_path?: string;
  audio_url: string;
  audio_content_type: string;
  audio_size_bytes: number;
  duration_seconds: number;
  language?: string;
  stories: PodcastStoryItem[];
  evaluation?: EvaluationResult | null;
  trends_to_watch?: PodcastTrendsSegment | null;
  selection_mode?: string;
}

export interface TopStoryStockEntry {
  article_id: string;
  title: string;
  published_at?: string;
  recorded_at: string;
  topics?: string[];
  importance_score?: number;
  development_id?: string | null;
}

export interface TopStoryStockStatus {
  max_size: number;
  count: number;
  entries: TopStoryStockEntry[];
  inflow_queue?: TopStoryStockEntry[];
  inflow_total: number;
  drained_total: number;
  updated_at?: string;
}

export interface PodcastsResponse {
  episodes: PodcastEpisode[];
  stock: TopStoryStockStatus;
  top_story_stock?: TopStoryStockStatus;
  next_voice: PodcastVoiceInfo;
  last_listener_name: string;
  current_listener?: string;
  selection_mode?: string;
  retention_limit: number;
}

export type PodcastListResponse = PodcastsResponse;

export interface UnreachableAlert {
  site_id: string;
  site_name: string;
  url: string;
  consecutive_error_days: number;
  last_error: string | null;
  paused: boolean;
  first_failed_at: string | null;
  last_attempted_at: string | null;
}

export type FeedbackTargetType = "article" | "site" | "adhoc" | "action";
export type FeedbackStatus =
  | "included"
  | "rejected_conflict"
  | "rejected_redundant"
  | "rejected_goal_deviation"
  | "error";

export interface FeedbackRecord {
  id: string;
  message: string;
  target_type: FeedbackTargetType;
  target_id: string | null;
  target_label: string | null;
  included: boolean;
  status: FeedbackStatus;
  routed_agents: string[];
  assessment_paragraph: string;
  addendum_summary: string | null;
  error_message: string | null;
  evaluation: EvaluationResult | null;
  created_at: string;
}

export interface FeedbackSubmitRequest {
  message: string;
  target_type?: FeedbackTargetType;
  target_id?: string | null;
  target_label?: string | null;
}

export interface GoalConfig {
  owner_name: string;
  industry_focus: string;
  goals: string[];
  language: string;
  updated_at: string;
}

export interface GoalUpdateRequest {
  owner_name?: string;
  industry_focus?: string;
  goals: string[];
  language: string;
}

export type AddendumSource = "owner_feedback" | "eval_trend";

export interface AddendumRule {
  id: string;
  agent: string;
  rule_text: string;
  source_feedback_id: string;
  created_at: string;
  active: boolean;
  source?: AddendumSource;
  source_trend_id?: string | null;
  rationale?: string | null;
  trigger_theme?: string | null;
  trigger_count?: number | null;
  trigger_window?: number | null;
  retired_at?: string | null;
  retired_reason?: string | null;
}

export type NotificationKind =
  | "instruction_updated"
  | "eval_trend_rule_applied"
  | "site_unreachable"
  | "quarantine_alert"
  | "crawl_quarantined"
  | "development_quarantined"
  | "action_review_quarantined"
  | "system_health";

export type NotificationSeverity = "info" | "warning" | "action_required";

export interface UserNotification {
  id: string;
  kind: NotificationKind;
  severity: NotificationSeverity;
  agent_name?: string | null;
  title: string;
  message: string;
  details: Record<string, unknown>;
  addendum_id?: string | null;
  development_id?: string | null;
  action_review_id?: string | null;
  created_at: string;
  acknowledged: boolean;
  acknowledged_at?: string | null;
  reverted: boolean;
  reverted_at?: string | null;
}

export interface EvalTrendThemeStat {
  theme: string;
  count: number;
  window_size: number;
  threshold: number;
  triggered: boolean;
}

export interface AgentEvalTrendSummary {
  agent_name: string;
  total_runs: number;
  window_size: number;
  threshold: number;
  window_runs: number;
  pass_rate: number;
  top_themes: EvalTrendThemeStat[];
  auto_refinements_count: number;
}

export interface NotificationsResponse {
  notifications: UserNotification[];
  unacknowledged_count: number;
  eval_trends: AgentEvalTrendSummary[];
}

export interface RevertNotificationResponse {
  notification: UserNotification;
  reverted_rule: AddendumRule | null;
}

export interface SystemHealthMetrics {
  active_trusted_sites: number;
  paused_sites: number;
  unprocessed_crawl_items: number;
  oldest_unprocessed_age_minutes?: number | null;
  quarantined_crawl_items: number;
  top_story_stock_count: number;
  top_story_stock_capacity: number;
  podcast_episodes_retained: number;
  active_addendums_by_agent: Record<string, number>;
  unacknowledged_notifications: number;
  active_leases: string[];
  eval_trends: AgentEvalTrendSummary[];
  evidence_count?: number;
  developments_pending?: number;
  developments_drafted?: number;
  developments_quarantined?: number;
  unclustered_sweeps?: number;
  last_sweep_web_search_requests?: number;
  total_web_search_requests_7d?: number;
  actions_draft_ready?: number;
  actions_approved?: number;
  action_reviews_quarantined?: number;
}

export type SystemHealthSummary = SystemHealthMetrics;

export interface WorkflowScheduleInfo {
  cron: string;
  timezone: string;
  label: string;
}

export type AgentKey =
  | "news_scout"
  | "trusted_site_scout"
  | "research_author"
  | "podcast_producer"
  | "feedback_provider"
  | "action_agent";

export interface AddendumsResponse {
  agents: Partial<Record<AgentKey, AddendumRule[]>>;
}

export interface WorkflowRun {
  id: string;
  workflow: string;
  status: "succeeded" | "failed" | "needs_review";
  started_at: string;
  completed_at: string;
  revisions: number;
  evaluation: EvaluationResult | null;
  summary: string;
  artifacts_created: number;
  details: Record<string, unknown>;
}

export interface ArticlesResponse {
  items: ResearchArticle[];
  top_story: ResearchArticle | null;
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
  has_next: boolean;
  has_prev: boolean;
  search: string;
  unreachable_alerts: UnreachableAlert[];
}

export interface WebIqSyncStatus {
  synced: boolean;
  mode: string;
  knowledge_source?: string;
  active_domains_count?: number;
  active_domains?: string[];
  allowed_domains: string[];
  excluded_domains_count?: number;
  blocked_domains: string[];
  last_synced_at: string | null;
  message?: string;
  detail: string;
}

export interface SitesResponse {
  trusted: SiteRecord[];
  suggested: SiteRecord[];
  excluded: SiteRecord[];
  unreachable_alerts: UnreachableAlert[];
  web_iq_sync_status: WebIqSyncStatus;
}

export interface SiteMutationResponse {
  site: SiteRecord;
  web_iq_synced: boolean;
  web_iq_detail: Record<string, unknown>;
  web_iq_sync_status?: WebIqSyncStatus;
}

export type NotificationAction = "retry_now" | "keep_paused" | "exclude";

export interface NotificationActionResponse {
  site: SiteRecord;
  action: NotificationAction;
  acknowledged: boolean;
  message: string;
  web_iq_synced: boolean;
  web_iq_detail: Record<string, unknown> | null;
  web_iq_sync_status?: WebIqSyncStatus;
  unreachable_alerts: UnreachableAlert[];
}

export interface WebSearchIntegrationStatus {
  enabled: boolean;
  provider: string;
  model: string;
  reasoning_effort: string;
  max_allowed_domains: number;
  active_allowed_domains_count: number;
  facet_sweep_cooldown_hours: number;
  last_sweep_web_search_requests: number;
  total_web_search_requests_7d: number;
}

export interface FoundryIqHealthStatus {
  status: string;
  healthy?: boolean;
  mode?: string;
  configured: boolean;
  research_kb?: string;
  blob_ks?: string;
  scope?: string;
  detail: string;
  http_status?: number;
  error?: string;
}

export interface SystemStatusResponse {
  status: string;
  service: string;
  version: string;
  agent_mode: string;
  storage_mode: string;
  workflow_backend: string;
  auth_mode: string;
  models: {
    gpt_deployment: string;
    decision_deployment: string;
    decision_model_name: string;
    embedding_deployment: string;
  };
  integrations: {
    foundry_configured: boolean;
    storage_configured: boolean;
    foundry_iq_configured: boolean;
    web_iq_knowledge_source?: string;
    research_knowledge_base: string;
    research_blob_knowledge_source?: string;
    web_search?: WebSearchIntegrationStatus;
    foundry_iq?: FoundryIqHealthStatus;
    hosted_agents: Record<string, string>;
  };
  foundry_iq_health: FoundryIqHealthStatus;
  schedules?: Record<string, WorkflowScheduleInfo>;
  system_health?: SystemHealthMetrics;
  unacknowledged_notifications?: number;
  counts: {
    articles: number;
    developments?: number;
    evidence?: number;
    trusted_sites: number;
    suggested_sites: number;
    excluded_sites: number;
    unreachable_alerts: number;
    feedback_items: number;
    workflow_runs: number;
    podcasts?: number;
    top_story_stock?: number;
    actions_draft_ready?: number;
    actions_approved?: number;
    action_reviews_quarantined?: number;
  };
}

export type StatusResponse = SystemStatusResponse;

export interface WorkflowRunsResponse {
  items: WorkflowRun[];
  total: number;
}

/* Persona-Driven Action Agent & Simulated M365 Workspace */

export type PersonaId =
  | "commercial_ae"
  | "chief_risk_actuary"
  | "regulatory_counsel";

export type ActionType =
  | "pitch_deck"
  | "proposal_doc"
  | "calendar_invite"
  | "email_draft"
  | "teams_message"
  | "sharepoint_brief";

export type ActionStatus = "draft_ready" | "approved" | "dismissed";

export type ActionSourceType = "article" | "weekly_trend";

export type ActionReviewStatus =
  | "completed"
  | "no_action_needed"
  | "failed"
  | "quarantined";

export interface PersonaProfile {
  id: PersonaId;
  name: string;
  role_title: string;
  department: string;
  company_name: string;
  email: string;
  avatar_initials: string;
  job_description: string;
  priorities: string[];
  products_or_policies: string[];
  sharepoint_site_name: string;
}

export interface PersonaWorkspaceCounts {
  emails: number;
  teams_messages: number;
  calendar_events: number;
  sharepoint_items: number;
}

export interface PersonaSummary {
  profile: PersonaProfile;
  draft_ready_count: number;
  approved_count: number;
  dismissed_count: number;
  workspace_counts: PersonaWorkspaceCounts;
}

export interface PersonasResponse {
  items: PersonaSummary[];
  total: number;
}

export interface SimulatedEmail {
  id: string;
  folder: "inbox" | "sent" | "drafts" | string;
  from_name: string;
  from_email: string;
  to: string[];
  cc?: string[];
  subject: string;
  body: string;
  received_at?: string;
  sent_at?: string;
  unread?: boolean;
  is_read?: boolean;
  attachments?: Array<string | Record<string, string>>;
  thread_id?: string | null;
  committed_from_action_id?: string | null;
  source_action_id?: string | null;
  artifact_download_url?: string | null;
}

export interface SimulatedTeamsMessage {
  id: string;
  channel_id?: string;
  channel_name?: string;
  author_name: string;
  author_email?: string;
  author_role?: string;
  posted_at: string;
  headline?: string;
  body_markdown?: string;
  body?: string;
  bullets?: string[];
  mentions?: string[];
  committed_from_action_id?: string | null;
  source_action_id?: string | null;
}

export interface SimulatedTeamsChannel {
  id: string;
  name: string;
  description?: string;
  members?: Array<string | Record<string, string>>;
  messages: SimulatedTeamsMessage[];
}

export interface SimulatedCalendarEvent {
  id: string;
  subject?: string;
  title?: string;
  organizer_name?: string;
  organizer_email?: string;
  attendees: Array<string | { name?: string; email: string }>;
  start_iso?: string;
  end_iso?: string;
  start_at?: string;
  end_at?: string;
  timezone?: string;
  location?: string;
  agenda?: string | string[];
  status?: "busy" | "confirmed" | "tentative" | "cancelled" | string;
  committed_from_action_id?: string | null;
  source_action_id?: string | null;
  artifact_download_url?: string | null;
}

export interface SimulatedSharePointItem {
  id: string;
  library_id: string;
  library_name: string;
  title: string;
  item_type: "document" | "page" | "deck" | "brief" | "template" | string;
  filename?: string | null;
  category?: string;
  content_type?: string | null;
  summary: string;
  body_markdown?: string;
  author?: string;
  author_name?: string;
  updated_at: string;
  tags?: string[];
  download_url?: string | null;
  committed_from_action_id?: string | null;
  source_action_id?: string | null;
}

export interface PersonaWorkspace {
  persona_id: PersonaId;
  company_name: string;
  sharepoint_site_name: string;
  sharepoint_libraries: Array<{ id: string; name: string }>;
  contacts: Array<{ name: string; email: string; role?: string; org?: string }>;
  outlook_emails?: SimulatedEmail[];
  emails?: SimulatedEmail[];
  teams_channels: SimulatedTeamsChannel[];
  calendar_events: SimulatedCalendarEvent[];
  sharepoint_items: SimulatedSharePointItem[];
  updated_at: string;
  last_reset_at?: string | null;
  profile?: PersonaProfile;
}

export interface PersonaWorkspaceResetResponse {
  persona_id?: PersonaId;
  workspace: PersonaWorkspace;
  message: string;
}

export interface ArtifactRef {
  filename: string;
  content_type: string;
  size_bytes: number;
  storage_key: string;
  sha256: string;
  download_url: string;
  attached_artifact_ids?: string[];
}

export interface EmailDraftPayload {
  to: string[];
  cc?: string[];
  subject: string;
  body_text?: string;
  body?: string;
  body_html?: string;
  attachments?: string[];
  attached_action_ids?: string[];
  companion_action_type?: string;
  reply_to_email_id?: string | null;
}

export interface TeamsMessagePayload {
  channel_id: string;
  channel_name?: string;
  headline: string;
  body_markdown?: string;
  body?: string;
  bullets?: string[];
  mentions?: string[];
}

export interface CalendarInvitePayload {
  subject?: string;
  title?: string;
  attendees: Array<string | { name?: string; email: string }>;
  start_iso?: string;
  end_iso?: string;
  start_at?: string;
  end_at?: string;
  timezone?: string;
  location?: string;
  agenda?: string | string[];
  agenda_items?: string[];
  description?: string;
  conflict_free?: boolean;
}

export interface PitchDeckSlide {
  slide_number?: number;
  title: string;
  subtitle?: string;
  bullets: string[];
  speaker_notes?: string;
  citation_ids?: string[];
  callout?: string;
}

export interface PitchDeckPayload {
  deck_title: string;
  subtitle?: string;
  audience?: string;
  sharepoint_library_id?: string;
  target_library_id?: string;
  target_library_name?: string;
  slides: PitchDeckSlide[];
}

export interface DocSection {
  heading: string;
  body: string;
  bullets?: string[];
}

export interface ProposalDocPayload {
  document_title?: string;
  doc_title?: string;
  subtitle?: string;
  document_kind?: "proposal" | "risk_memo" | "compliance_memo" | string;
  recipient_or_audience?: string;
  audience?: string;
  executive_summary: string;
  callout?: string;
  sections: DocSection[];
  recommended_next_steps?: string[];
  sharepoint_library_id?: string;
  target_library_id?: string;
  target_library_name?: string;
}

export interface SharePointBriefPayload {
  sharepoint_library_id?: string;
  library_id?: string;
  library_name?: string;
  site_name?: string;
  category?: string;
  page_title: string;
  summary: string;
  callout?: string;
  sections: DocSection[];
  related_workspace_docs?: string[];
  tags?: string[];
  recommended_next_steps?: string[];
}

export interface ActionItem {
  id: string;
  review_id: string;
  persona_id: PersonaId;
  persona_name: string;
  persona_role: string;
  source_type: ActionSourceType;
  source_id: string;
  source_title: string;
  source_published_at: string;
  source_importance_score: number;
  source_novelty_score: number;
  source_breadth_score: number;
  action_type: ActionType;
  title: string;
  rationale: string;
  workspace_context_used: string[];
  status: ActionStatus;
  created_at: string;
  updated_at: string;
  approved_at?: string | null;
  dismissed_at?: string | null;
  dismiss_reason?: string | null;
  payload: Record<string, unknown>;
  evidence_ids: string[];
  evidence_refs: EvidenceSummaryRef[];
  artifact?: ArtifactRef | null;
  committed_workspace_ref?: string | null;
  evaluation: EvaluationResult;
}

export interface ActionReviewRecord {
  id: string;
  persona_id: PersonaId;
  source_type: ActionSourceType;
  source_id: string;
  source_title: string;
  status: ActionReviewStatus;
  no_action_rationale?: string;
  action_ids: string[];
  attempt_count: number;
  last_error?: string | null;
  next_retry_after?: string | null;
  quarantined_at?: string | null;
  quarantine_reason?: string | null;
  evaluation?: EvaluationResult | null;
  created_at: string;
  updated_at: string;
}

export interface ActionsListResponse {
  items: ActionItem[];
  total: number;
  reviews: ActionReviewRecord[];
  counts_by_source: Record<string, number>;
  counts_by_persona: Record<string, Record<string, number>>;
}

export interface ActionMutationResponse {
  action: ActionItem;
  message: string;
}

export interface ActionApproveResponse {
  action: ActionItem;
  workspace: PersonaWorkspace;
  message: string;
}

export interface ActionReviewTriggerRequest {
  persona_id?: PersonaId | "all";
  source_type?: ActionSourceType;
  source_id?: string;
  force?: boolean;
  max_items?: number;
}

export interface ActionReviewRequeueResponse {
  review: ActionReviewRecord;
  message: string;
}

export type ReadingDepth = "sentences" | "paragraphs" | "pages" | "references";
export type ThemeMode = "light" | "dark" | "high-contrast";
export type TextSizeMode = "standard" | "large" | "xlarge";
export type MotionMode = "standard" | "reduced";
export type HeadlineFontMode = "editorial" | "hyperlegible";

export interface A11yPreferences {
  theme: ThemeMode;
  textSize: TextSizeMode;
  motion: MotionMode;
  headlineFont: HeadlineFontMode;
}
