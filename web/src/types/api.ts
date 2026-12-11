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
  message: string;
}

export interface PodcastStoryItem {
  article_id: string;
  title: string;
  published_at: string;
  topics: string[];
  importance_score: number;
}

export interface PodcastVoiceInfo {
  voice_name: string;
  voice_id: string;
  voice_region: "US" | "UK" | "AUS" | string;
  voice_locale: string;
  voice_family: string;
}

export interface PodcastEpisode {
  id: string;
  title: string;
  published_at: string;
  listener_name: string;
  voice_name: string;
  voice_id: string;
  voice_region: string;
  voice_locale: string;
  voice_family: string;
  greeting_text: string;
  closing_text: string;
  script_markdown: string;
  audio_url: string;
  audio_content_type: string;
  audio_size_bytes: number;
  duration_seconds: number;
  stories: PodcastStoryItem[];
  evaluation?: EvaluationResult | null;
}

export interface TopStoryStockEntry {
  article_id: string;
  title: string;
  recorded_at: string;
  importance_score?: number;
}

export interface TopStoryStockStatus {
  max_size: number;
  count: number;
  entries: TopStoryStockEntry[];
  inflow_total: number;
  drained_total: number;
}

export interface PodcastsResponse {
  episodes: PodcastEpisode[];
  stock: TopStoryStockStatus;
  next_voice: PodcastVoiceInfo;
  last_listener_name: string;
  retention_limit: number;
}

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

export type FeedbackTargetType = "article" | "site" | "adhoc";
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

export interface AddendumRule {
  id: string;
  agent: string;
  rule_text: string;
  source_feedback_id: string;
  created_at: string;
  active: boolean;
}

export type AgentKey =
  | "news_scout"
  | "trusted_site_scout"
  | "research_author"
  | "podcast_producer"
  | "feedback_provider";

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
  knowledge_source: string;
  allowed_domains: string[];
  blocked_domains: string[];
  last_synced_at: string | null;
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
}

export type NotificationAction = "retry_now" | "keep_paused" | "exclude";

export interface NotificationActionResponse {
  site: SiteRecord;
  action: NotificationAction;
  acknowledged: boolean;
  message: string;
  web_iq_synced: boolean;
  web_iq_detail: Record<string, unknown> | null;
  unreachable_alerts: UnreachableAlert[];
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
    web_iq_knowledge_source: string;
    research_knowledge_base: string;
    hosted_agents: Record<string, string>;
  };
  foundry_iq_health: {
    status: string;
    configured: boolean;
    detail: string;
  };
  counts: {
    articles: number;
    trusted_sites: number;
    suggested_sites: number;
    excluded_sites: number;
    unreachable_alerts: number;
    feedback_items: number;
    workflow_runs: number;
    podcasts?: number;
    top_story_stock?: number;
  };
}

export interface WorkflowRunsResponse {
  items: WorkflowRun[];
  total: number;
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
