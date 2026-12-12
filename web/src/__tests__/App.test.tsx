import { StrictMode } from "react";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type {
  AddendumRule,
  ArticlesResponse,
  FeedbackRecord,
  NotificationActionResponse,
  NotificationsResponse,
  PodcastEpisode,
  PodcastsResponse,
  ResearchArticle,
  RevertNotificationResponse,
  SiteMutationResponse,
  SitesResponse,
  SiteTrustLinksResponse,
  SystemStatusResponse,
  UserNotification,
} from "../types/api";

const BASE_EVAL = {
  passed: true,
  revisions: 0,
  model: "Microsoft-Decision-1.1",
  checks: {
    format_match: {
      passed: true,
      confidence: 0.98,
      rationale: "Contains 2 sentences, 2 paragraphs, and 2 pages sections.",
    },
    goal_alignment: {
      passed: true,
      confidence: 0.96,
      rationale: "Directly addresses insurance underwriting modernization goals.",
    },
    language_match: {
      passed: true,
      confidence: 0.99,
      rationale: "Written in English as requested.",
    },
    instruction_compliance: {
      passed: true,
      confidence: 0.95,
      rationale: "Followed all core rules and live feedback addendums.",
    },
  },
  revision_feedback: "",
};

const TOP_STORY: ResearchArticle = {
  id: "art-top-1",
  title: "Parametric Wildfire Reinsurance Accelerates Payout Cycles",
  published_at: "2026-12-10T10:00:00Z",
  two_sentences:
    "Parametric wildfire covers are shrinking settlement timelines from months to days. Reinsurers now pair satellite thermal feeds with pre-agreed index triggers.",
  two_paragraphs:
    "Leading property reinsurers reported a sharp increase in parametric wildfire placements across western capacity renewals.\n\nActuarial teams are integrating real-time orbital infrared telemetry with catastrophe models to reduce basis risk and speed liquidity to policyholders.",
  two_pages:
    "## Executive Synthesis\n\nParametric wildfire capacity moved from niche pilot treaties into mainstream catastrophe programs during the Q4 renewal cycle.\n\n## Key Implications for Underwriting\n\n- Sub-72-hour claims verification lowers loss adjustment expenses.\n- Satellite trigger calibration narrows basis risk for commercial portfolios.",
  breadth_of_impact_score: 0.94,
  novelty_score: 0.89,
  importance_score: 0.92,
  is_top_story_of_day: true,
  is_new_highlight: true,
  topics: ["Reinsurance", "Parametric", "Catastrophe Modeling"],
  source_site_ids: ["site-1"],
  source_urls: [
    {
      title: "Insurance Journal Catastrophe Desk",
      url: "https://www.insurancejournal.com/news/national/2026/12/10/parametric-wildfire.htm",
      site_name: "Insurance Journal",
      published_at: "2026-12-10T07:30:00Z",
      crawled_at: "2026-12-10T08:15:00Z",
      excerpt:
        "Western property reinsurers expanded parametric wildfire layers by 34% in Q4 renewals.",
    },
    {
      title: "Artemis Parametric Wildfire Telemetry Review",
      url: "https://www.artemis.bm/news/parametric-wildfire-telemetry-2026/",
      site_name: "Artemis ILS",
      crawled_at: "2026-12-10T08:20:00Z",
      excerpt:
        "Orbital infrared trigger feeds cut settlement verification windows below 72 hours.",
    },
  ],
  related_articles: [
    {
      id: "art-2",
      title: "AI Claims Triage Cuts Auto Severity Leakage",
      connection: "Shared trend toward automated claims verification and faster payout liquidity.",
    },
  ],
  evaluation: BASE_EVAL,
};

const FEED_ARTICLE_PAGE_1: ResearchArticle = {
  id: "art-2",
  title: "AI Claims Triage Cuts Auto Severity Leakage",
  published_at: "2026-12-09T14:00:00Z",
  two_sentences:
    "Personal lines carriers adopting multimodal claims triage reduced severity leakage by double digits. Human adjusters now focus on complex bodily injury reviews.",
  two_paragraphs:
    "Mid-market auto insurers deploying photo-assisted triage workflows cut initial estimate turnaround times significantly.\n\nGovernance committees emphasize audit trails and human-in-the-loop escalation for contested liability claims.",
  two_pages:
    "## Operational Findings\n\nAuto claims organizations report consistent reductions in supplemental repair cycles when triage models flag hidden structural damage early.",
  breadth_of_impact_score: 0.84,
  novelty_score: 0.78,
  importance_score: 0.81,
  is_top_story_of_day: false,
  is_new_highlight: false,
  topics: ["Claims", "AI Governance"],
  source_site_ids: ["site-1"],
  source_urls: [{ title: "Carrier Management", url: "https://www.carriermanagement.com/" }],
  related_articles: [],
  evaluation: BASE_EVAL,
};

const FEED_ARTICLE_PAGE_2: ResearchArticle = {
  id: "art-3",
  title: "Cyber Insurance War-Exclusion Clauses Standardize",
  published_at: "2026-12-08T12:00:00Z",
  two_sentences:
    "London and Bermuda cyber syndicates converged on clearer state-backed exclusion language. Policyholders gain improved certainty on systemic cloud outage cover.",
  two_paragraphs:
    "Updated cyber treaty wordings clarify attribution thresholds for nation-state intrusions.\n\nBrokers note calmer renewal negotiations where silent cyber ambiguity has been removed.",
  two_pages: "## Market Update\n\nHarmonized clause structures reduce dispute friction across excess layers.",
  breadth_of_impact_score: 0.81,
  novelty_score: 0.75,
  importance_score: 0.78,
  is_top_story_of_day: false,
  is_new_highlight: false,
  topics: ["Cyber", "Underwriting"],
  source_site_ids: ["site-1"],
  source_urls: [],
  related_articles: [],
  evaluation: BASE_EVAL,
};

const UNREACHABLE_ALERT = {
  site_id: "site-paused-1",
  site_name: "Legacy Actuarial Feed",
  url: "https://legacy-actuary.example.org/rss",
  consecutive_error_days: 3,
  last_error: "HTTP 503 Service Unavailable for 3 consecutive days",
  paused: true,
  first_failed_at: "2026-12-07T08:00:00Z",
  last_attempted_at: "2026-12-10T08:00:00Z",
};

const BASE_STATUS: SystemStatusResponse = {
  status: "ok",
  service: "outside-in-api",
  version: "0.1.0",
  agent_mode: "stub",
  storage_mode: "local",
  workflow_backend: "local",
  auth_mode: "local-cli",
  models: {
    gpt_deployment: "gpt-6.2-sol",
    decision_deployment: "Decision-1.1",
    decision_model_name: "Microsoft-Decision-1.1",
    embedding_deployment: "text-embedding-3-large",
  },
  integrations: {
    foundry_configured: false,
    storage_configured: false,
    foundry_iq_configured: false,
    research_knowledge_base: "outside-in-research-kb",
    research_blob_knowledge_source: "outside-in-blob-ks",
    web_search: {
      enabled: true,
      provider: "Foundry Responses API (Web IQ)",
      model: "gpt-6.2-sol",
      reasoning_effort: "medium",
      max_allowed_domains: 100,
      active_allowed_domains_count: 2,
      facet_sweep_cooldown_hours: 24,
      last_sweep_web_search_requests: 6,
      total_web_search_requests_7d: 42,
    },
    foundry_iq: {
      status: "ready",
      healthy: true,
      mode: "local_registry",
      configured: false,
      research_kb: "outside-in-research-kb",
      blob_ks: "outside-in-blob-ks",
      scope: "offline_research_author",
      detail: "Offline Research Author KB ready.",
    },
    hosted_agents: {},
  },
  foundry_iq_health: {
    status: "ready",
    healthy: true,
    configured: false,
    research_kb: "outside-in-research-kb",
    blob_ks: "outside-in-blob-ks",
    scope: "offline_research_author",
    detail: "Offline Research Author KB ready.",
  },
  schedules: {
    news_scout: {
      cron: "*/5 * * * *",
      timezone: "UTC",
      label:
        "Every 5 min via Foundry Routine outside-in-news-scout-routine (max 1 due goal facet/run, 24h facet cooldown across allowed_domains + open companion search)",
    },
    research_author: {
      cron: "*/5 * * * *",
      timezone: "UTC",
      label:
        "Every 5 min via Foundry Routine outside-in-research-author-routine (offline clustering per sweep or drafting max 1 unit/run via Storage + Foundry IQ Research KB)",
    },
    trusted_site_scout: {
      cron: "*/5 * * * *",
      timezone: "UTC",
      label:
        "Every 5 min via Foundry Routine outside-in-trusted-site-scout-routine (max 1 companion/outbound candidate domain/run with Decision-1.1 quality vetting, 24h cooldown)",
    },
    podcast_producer: {
      cron: "0 8 * * 0",
      timezone: "UTC",
      label:
        "Weekly Sun 08:00 UTC via Foundry Routine outside-in-podcast-producer-routine (re-rank week's developments to top 7 + citation-validated Trends to Watch)",
    },
    feedback_provider: {
      cron: "event-driven",
      timezone: "UTC",
      label: "Event-driven (owner UI feedback submissions)",
    },
  },
  system_health: {
    active_trusted_sites: 2,
    paused_sites: 1,
    unprocessed_crawl_items: 4,
    oldest_unprocessed_age_minutes: 12,
    quarantined_crawl_items: 1,
    top_story_stock_count: 3,
    top_story_stock_capacity: 7,
    podcast_episodes_retained: 2,
    active_addendums_by_agent: {
      news_scout: 0,
      trusted_site_scout: 0,
      research_author: 1,
      podcast_producer: 1,
      feedback_provider: 0,
    },
    unacknowledged_notifications: 0,
    active_leases: ["news_scout"],
    evidence_count: 28,
    developments_pending: 2,
    developments_drafted: 5,
    developments_quarantined: 1,
    unclustered_sweeps: 3,
    last_sweep_web_search_requests: 6,
    total_web_search_requests_7d: 42,
    eval_trends: [
      {
        agent_name: "podcast_producer",
        total_runs: 20,
        window_size: 20,
        threshold: 11,
        window_runs: 20,
        pass_rate: 0.45,
        top_themes: [
          {
            theme: "story_transitions",
            count: 11,
            window_size: 20,
            threshold: 11,
            triggered: true,
          },
        ],
        auto_refinements_count: 1,
      },
      {
        agent_name: "research_author",
        total_runs: 15,
        window_size: 20,
        threshold: 11,
        window_runs: 15,
        pass_rate: 0.93,
        top_themes: [],
        auto_refinements_count: 0,
      },
    ],
  },
  unacknowledged_notifications: 0,
  counts: {
    articles: 3,
    developments: 8,
    evidence: 28,
    trusted_sites: 2,
    suggested_sites: 1,
    excluded_sites: 1,
    unreachable_alerts: 1,
    feedback_items: 0,
    workflow_runs: 1,
    podcasts: 2,
    top_story_stock: 3,
  },
};

const EVAL_TREND_NOTIFICATION: UserNotification = {
  id: "notif-trend-pod-1",
  kind: "instruction_updated",
  severity: "info",
  agent_name: "podcast_producer",
  title: "Podcast Producer instructions refined for 'story transitions'",
  message:
    "Automatically refined Podcast Producer live instructions after story transitions recurred in 11 of 20 runs.",
  details: {
    theme: "story_transitions",
    count: 11,
    window_size: 20,
    rule_text: "Open each subsequent story with a concise spoken transition segue sentence.",
    rationale:
      "Decision-1.1 flagged missing narrative transitions between podcast stories in 11 of the last 20 runs.",
  },
  addendum_id: "add-trend-pod-1",
  created_at: "2026-12-10T13:45:00Z",
  acknowledged: false,
  acknowledged_at: null,
  reverted: false,
  reverted_at: null,
};

const QUARANTINE_NOTIFICATION: UserNotification = {
  id: "notif-quar-res-1",
  kind: "quarantine_alert",
  severity: "warning",
  agent_name: "research_author",
  title: "Crawl item quarantined after repeated failures",
  message: "Crawl item crawl-bad-99 reached the 3-failure quarantine limit.",
  details: {
    item_id: "crawl-bad-99",
    quarantine_reason: "Repeated evaluator format rejections after 3 attempts.",
  },
  addendum_id: null,
  created_at: "2026-12-10T13:30:00Z",
  acknowledged: false,
  acknowledged_at: null,
  reverted: false,
  reverted_at: null,
};

const PODCAST_EPISODE_OLDER: PodcastEpisode = {
  id: "pod-2026-12-03",
  title: "Weekly Intelligence Briefing — Dec 3, 2026",
  published_at: "2026-12-03T08:00:00Z",
  listener_name: "Mike",
  voice_name: "Isla",
  voice_id: "en-AU-IslaNeural",
  voice_region: "AUS",
  voice_locale: "en-AU",
  voice_family: "DragonHDV3",
  greeting_text: "Hi Mike, this is Isla, bringing you the best stories of the week.",
  closing_text: "Thanks for listening, Mike. We will be back next Sunday.",
  script_markdown:
    "## Opening\n\nHi Mike, this is Isla.\n\n## Story 1\n\nCyber treaty wordings converged across London and Bermuda.",
  audio_url: "/api/podcasts/pod-2026-12-03/audio",
  audio_content_type: "audio/mpeg",
  audio_size_bytes: 1_240_000,
  duration_seconds: 198,
  stories: [
    {
      article_id: "art-3",
      title: "Cyber Insurance War-Exclusion Clauses Standardize",
      published_at: "2026-12-02T12:00:00Z",
      topics: ["Cyber", "Underwriting"],
      importance_score: 0.78,
    },
  ],
  evaluation: BASE_EVAL,
};

const PODCAST_EPISODE_LATEST: PodcastEpisode = {
  id: "pod-2026-12-10",
  title: "Weekly Intelligence Briefing — Dec 10, 2026",
  published_at: "2026-12-10T08:00:00Z",
  listener_name: "Mike",
  voice_name: "Andrew",
  voice_id: "en-US-Andrew:DragonHDLatestNeural",
  voice_region: "US",
  voice_locale: "en-US",
  voice_family: "DragonHDV3",
  greeting_text: "Hi Mike, this is Andrew, bringing you the best stories of the week.",
  closing_text: "That wraps this week's briefing, Mike. Stay ahead of the market.",
  script_markdown:
    "## Opening\n\nHi Mike, this is Andrew, bringing you the best stories of the week.\n\n## Parametric Wildfire Capacity\n\nOrbital infrared triggers cut claims settlement cycles below 72 hours.",
  audio_url: "/api/podcasts/pod-2026-12-10/audio",
  audio_content_type: "audio/mpeg",
  audio_size_bytes: 2_150_400,
  duration_seconds: 252,
  stories: [
    {
      article_id: "art-top-1",
      title: "Parametric Wildfire Reinsurance Accelerates Payout Cycles",
      published_at: "2026-12-10T10:00:00Z",
      topics: ["Reinsurance", "Parametric"],
      importance_score: 0.92,
      transition_in: "",
    },
    {
      article_id: "art-2",
      title: "AI Claims Triage Cuts Auto Severity Leakage",
      published_at: "2026-12-09T14:00:00Z",
      topics: ["Claims", "AI Governance"],
      importance_score: 0.81,
      transition_in:
        "Shifting from catastrophe reinsurance to personal lines operations, here is how multimodal triage is reshaping auto claims.",
    },
  ],
  evaluation: BASE_EVAL,
};

function makeInitialPodcasts(): PodcastsResponse {
  return {
    // Intentionally return older first to confirm UI sorts descending chronologically
    episodes: [PODCAST_EPISODE_OLDER, PODCAST_EPISODE_LATEST],
    stock: {
      max_size: 7,
      count: 3,
      entries: [
        {
          article_id: "art-q-1",
          title: "NAIC AI Governance Model Bulletin Adopted in 14 States",
          recorded_at: "2026-12-08T06:30:00Z",
          importance_score: 0.91,
        },
        {
          article_id: "art-q-2",
          title: "Secondary Perils Drive Repricing Across Commercial Property",
          recorded_at: "2026-12-09T06:30:00Z",
          importance_score: 0.86,
        },
        {
          article_id: "art-q-3",
          title: "Catastrophe Bond Issuance Sets Q4 Record",
          recorded_at: "2026-12-10T06:30:00Z",
          importance_score: 0.89,
        },
      ],
      inflow_total: 10,
      drained_total: 7,
    },
    next_voice: {
      voice_name: "Sonia",
      voice_id: "en-GB-SoniaNeural",
      voice_region: "UK",
      voice_locale: "en-GB",
      voice_family: "DragonHDV3",
    },
    last_listener_name: "Mike",
    current_listener: "Mike",
    selection_mode: "weekly_rerank",
    retention_limit: 4,
  };
}

function makeInitialSites(): SitesResponse {
  return {
    trusted: [
      {
        id: "site-1",
        name: "Insurance Journal",
        domain: "www.insurancejournal.com",
        url: "https://www.insurancejournal.com",
        status: "trusted",
        in_web_iq: true,
        description: "Property and casualty industry reporting.",
        last_visited_at: "2026-12-10T09:00:00Z",
        pages_visited_count: 14,
        visited_urls: ["https://www.insurancejournal.com/news"],
        consecutive_error_days: 0,
        first_failed_at: null,
        last_attempted_at: "2026-12-10T09:00:00Z",
        last_error: null,
        paused: false,
        goal_relevance_score: 0.95,
        ai_slop_risk: "low",
        plagiarism_risk: "low",
        discovered_from: null,
        notes: "",
      },
    ],
    suggested: [
      {
        id: "site-suggested-1",
        name: "Artemis ILS & Cat Bonds",
        domain: "www.artemis.bm",
        url: "https://www.artemis.bm",
        status: "suggested",
        in_web_iq: false,
        description: "Specialist coverage of insurance-linked securities and parametric risk transfer.",
        last_visited_at: null,
        pages_visited_count: 0,
        visited_urls: [],
        consecutive_error_days: 0,
        first_failed_at: null,
        last_attempted_at: null,
        last_error: null,
        paused: false,
        goal_relevance_score: 0.93,
        ai_slop_risk: "low",
        plagiarism_risk: "low",
        discovered_from: "www.insurancejournal.com",
        notes: "",
      },
    ],
    excluded: [
      {
        id: "site-excluded-1",
        name: "Generic Content Farm",
        domain: "content-farm.example.com",
        url: "https://content-farm.example.com",
        status: "excluded",
        in_web_iq: false,
        description: "Excluded due to low originality.",
        last_visited_at: null,
        pages_visited_count: 0,
        visited_urls: [],
        consecutive_error_days: 0,
        first_failed_at: null,
        last_attempted_at: null,
        last_error: null,
        paused: false,
        goal_relevance_score: 0.3,
        ai_slop_risk: "high",
        plagiarism_risk: "high",
        discovered_from: "www.insurancejournal.com",
        notes: "Rejected by owner.",
      },
    ],
    unreachable_alerts: [UNREACHABLE_ALERT],
    web_iq_sync_status: {
      synced: true,
      mode: "allowed_domains",
      active_domains_count: 1,
      active_domains: ["insurancejournal.com"],
      allowed_domains: ["insurancejournal.com"],
      excluded_domains_count: 1,
      blocked_domains: ["content-farm.example.com"],
      last_synced_at: "2026-12-10T09:00:00Z",
      message: "Trusted sites loaded for Foundry web_search allowed_domains.",
      detail: "Trusted sites loaded for Foundry web_search allowed_domains.",
    },
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Outside-in Insights Web App", () => {
  let sitesState: SitesResponse;
  let podcastsState: PodcastsResponse;
  let unreachableState: typeof UNREACHABLE_ALERT[];
  let notificationsState: UserNotification[];
  let addendumsState: Record<string, AddendumRule[]>;
  let customArticlesPage1: ResearchArticle[] | null;
  let customTopStory: ResearchArticle | null;
  let emptyArticlesMode: boolean;
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.dataset.theme = "light";
    document.documentElement.dataset.textSize = "standard";
    document.documentElement.dataset.motion = "standard";
    document.documentElement.dataset.headlineFont = "editorial";

    sitesState = makeInitialSites();
    podcastsState = makeInitialPodcasts();
    unreachableState = [UNREACHABLE_ALERT];
    notificationsState = [];
    addendumsState = {
      news_scout: [],
      trusted_site_scout: [],
      research_author: [
        {
          id: "add-1",
          agent: "research_author",
          rule_text: "Include quantitative loss-ratio impact whenever cited.",
          source_feedback_id: "fb-1",
          created_at: "2026-12-10T12:00:00Z",
          active: true,
          source: "owner_feedback",
        },
      ],
      podcast_producer: [
        {
          id: "add-trend-pod-1",
          agent: "podcast_producer",
          rule_text:
            "Open each subsequent story with a concise spoken transition segue sentence.",
          source_feedback_id: "trend-pod-1",
          created_at: "2026-12-10T13:45:00Z",
          active: true,
          source: "eval_trend",
          rationale:
            "Decision-1.1 flagged missing narrative transitions between podcast stories in 11 of the last 20 runs.",
          trigger_theme: "story_transitions",
          trigger_count: 11,
          trigger_window: 20,
        },
      ],
      feedback_provider: [],
    };
    customArticlesPage1 = null;
    customTopStory = null;
    emptyArticlesMode = false;

    fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.startsWith("/api/status")) {
        return jsonResponse({
          ...BASE_STATUS,
          unacknowledged_notifications: notificationsState.length,
          system_health: BASE_STATUS.system_health
            ? {
                ...BASE_STATUS.system_health,
                unacknowledged_notifications: notificationsState.length,
              }
            : undefined,
        });
      }

      if (url.startsWith("/api/notifications?") && method === "GET") {
        const res: NotificationsResponse = {
          notifications: notificationsState,
          unacknowledged_count: notificationsState.filter((n) => !n.acknowledged).length,
          eval_trends: BASE_STATUS.system_health?.eval_trends ?? [],
        };
        return jsonResponse(res);
      }

      if (url.match(/^\/api\/notifications\/[^/]+\/acknowledge$/) && method === "POST") {
        const notifId = decodeURIComponent(url.split("/")[3]);
        const target = notificationsState.find((n) => n.id === notifId);
        if (!target) return jsonResponse({ detail: "Not found" }, 404);
        const updated: UserNotification = {
          ...target,
          acknowledged: true,
          acknowledged_at: "2026-12-10T14:30:00Z",
        };
        notificationsState = notificationsState.filter((n) => n.id !== notifId);
        return jsonResponse(updated);
      }

      if (url.match(/^\/api\/notifications\/[^/]+\/revert$/) && method === "POST") {
        const notifId = decodeURIComponent(url.split("/")[3]);
        const target = notificationsState.find((n) => n.id === notifId);
        if (!target) return jsonResponse({ detail: "Not found" }, 404);
        const updated: UserNotification = {
          ...target,
          acknowledged: true,
          acknowledged_at: "2026-12-10T14:35:00Z",
          reverted: true,
          reverted_at: "2026-12-10T14:35:00Z",
        };
        notificationsState = notificationsState.filter((n) => n.id !== notifId);
        let revertedRule: AddendumRule | null = null;
        if (target.addendum_id) {
          for (const key of Object.keys(addendumsState)) {
            addendumsState[key] = addendumsState[key].map((rule) => {
              if (rule.id === target.addendum_id) {
                revertedRule = { ...rule, active: false, retired_reason: "reverted_by_owner" };
                return revertedRule;
              }
              return rule;
            });
          }
        }
        const res: RevertNotificationResponse = {
          notification: updated,
          reverted_rule: revertedRule,
        };
        return jsonResponse(res);
      }

      if (url.match(/^\/api\/developments\/[^/]+\/requeue$/) && method === "POST") {
        const devId = decodeURIComponent(url.split("/")[3]);
        notificationsState = notificationsState.filter(
          (n) => n.development_id !== devId && n.details?.development_id !== devId,
        );
        return jsonResponse({
          development: {
            id: devId,
            facets: ["parametric reinsurance"],
            title: "Parametric Wildfire Capacity Expansion",
            evidence_ids: ["ev-1"],
            status: "pending_draft",
            first_seen_at: "2026-12-10T08:00:00Z",
            last_updated_at: "2026-12-10T14:40:00Z",
            importance_score: 0.9,
            breadth_score: 0.9,
            novelty_score: 0.9,
          },
          message: "Development requeued for drafting.",
        });
      }

      if (url.startsWith("/api/articles?")) {
        if (emptyArticlesMode) {
          const emptyRes: ArticlesResponse = {
            items: [],
            top_story: null,
            page: 1,
            page_size: 5,
            total_items: 0,
            total_pages: 0,
            has_next: false,
            has_prev: false,
            search: "",
            unreachable_alerts: [],
          };
          return jsonResponse(emptyRes);
        }
        const parsed = new URL(url, "http://localhost");
        const page = Number(parsed.searchParams.get("page") ?? "1");
        if (page === 1 && customArticlesPage1) {
          return jsonResponse({
            items: customArticlesPage1,
            top_story: customTopStory ?? customArticlesPage1[0] ?? null,
            page: 1,
            page_size: 5,
            total_items: customArticlesPage1.length,
            total_pages: 1,
            has_next: false,
            has_prev: false,
            search: "",
            unreachable_alerts: unreachableState,
          });
        }
        const res: ArticlesResponse =
          page === 2
            ? {
                items: [FEED_ARTICLE_PAGE_2],
                top_story: TOP_STORY,
                page: 2,
                page_size: 5,
                total_items: 3,
                total_pages: 2,
                has_next: false,
                has_prev: true,
                search: "",
                unreachable_alerts: unreachableState,
              }
            : {
                items: [TOP_STORY, FEED_ARTICLE_PAGE_1],
                top_story: TOP_STORY,
                page: 1,
                page_size: 5,
                total_items: 3,
                total_pages: 2,
                has_next: true,
                has_prev: false,
                search: "",
                unreachable_alerts: unreachableState,
              };
        return jsonResponse(res);
      }

      if (url === "/api/sites" && method === "GET") {
        return jsonResponse({ ...sitesState, unreachable_alerts: unreachableState });
      }

      if (url.match(/^\/api\/sites\/[^/]+\/trust-links$/) && method === "PATCH") {
        const siteId = decodeURIComponent(url.split("/")[3]);
        const payload = JSON.parse(String(init?.body ?? "{}")) as {
          trust_linked_sites: boolean;
        };
        const target = sitesState.trusted.find((s) => s.id === siteId);
        if (!target) return jsonResponse({ detail: "Not found" }, 404);

        const updatedParent = {
          ...target,
          trust_linked_sites: payload.trust_linked_sites,
        };
        sitesState.trusted = sitesState.trusted.map((s) =>
          s.id === siteId ? updatedParent : s,
        );

        const autoTrustedChildren =
          payload.trust_linked_sites &&
          !sitesState.trusted.some((s) => s.id === "site-child-linked-1")
            ? [
                {
                  id: "site-child-linked-1",
                  name: "Reinsurance News Digest",
                  domain: "www.reinsurancene.ws",
                  url: "https://www.reinsurancene.ws",
                  status: "trusted" as const,
                  in_web_iq: true,
                  description: "Auto-trusted outbound reference from Insurance Journal.",
                  last_visited_at: "2026-12-10T10:30:00Z",
                  pages_visited_count: 3,
                  visited_urls: ["https://www.reinsurancene.ws/"],
                  consecutive_error_days: 0,
                  first_failed_at: null,
                  last_attempted_at: "2026-12-10T10:30:00Z",
                  last_error: null,
                  paused: false,
                  goal_relevance_score: 0.91,
                  ai_slop_risk: "low" as const,
                  plagiarism_risk: "low" as const,
                  discovered_from: target.domain,
                  notes: "",
                  auto_approved: true,
                  auto_approval_rule: "parent_trusted_links",
                  trusted_via_parent_site_id: target.id,
                  trusted_via_parent_name: target.name,
                },
              ]
            : [];

        if (autoTrustedChildren.length > 0) {
          sitesState.trusted = [...sitesState.trusted, ...autoTrustedChildren];
        }

        const res: SiteTrustLinksResponse = {
          site: updatedParent,
          auto_trusted_children: autoTrustedChildren,
          web_iq_synced: true,
          message: payload.trust_linked_sites
            ? `Enabled outbound link trust for ${target.name}. Auto-trusted ${autoTrustedChildren.length} linked site and synced to Web IQ.`
            : `Disabled outbound link trust for ${target.name}.`,
        };
        return jsonResponse(res);
      }

      if (url === "/api/podcasts" && method === "GET") {
        return jsonResponse(podcastsState);
      }

      if (url === "/api/workflows/podcast_producer/run" && method === "POST") {
        const freshEpisode: PodcastEpisode = {
          id: "pod-2026-12-11",
          title: "Weekly Intelligence Briefing — Dec 11, 2026",
          published_at: "2026-12-11T08:00:00Z",
          listener_name: "Mike",
          voice_name: "Sonia",
          voice_id: "en-GB-SoniaNeural",
          voice_region: "UK",
          voice_locale: "en-GB",
          voice_family: "DragonHDV3",
          greeting_text: "Hi Mike, this is Sonia, bringing you the best stories of the week.",
          closing_text: "Until next week, Mike.",
          script_markdown: "## Opening\n\nHi Mike, this is Sonia with your freshly produced digest.",
          audio_url: "/api/podcasts/pod-2026-12-11/audio",
          audio_content_type: "audio/mpeg",
          audio_size_bytes: 1_900_000,
          duration_seconds: 215,
          stories: [
            {
              article_id: "art-q-1",
              title: "NAIC AI Governance Model Bulletin Adopted in 14 States",
              published_at: "2026-12-08T06:30:00Z",
              topics: ["Governance", "AI"],
              importance_score: 0.91,
            },
          ],
          evaluation: BASE_EVAL,
        };
        podcastsState = {
          ...podcastsState,
          episodes: [freshEpisode, ...podcastsState.episodes].slice(0, podcastsState.retention_limit),
          stock: {
            ...podcastsState.stock,
            count: 0,
            entries: [],
            drained_total: podcastsState.stock.drained_total + podcastsState.stock.count,
          },
          next_voice: {
            voice_name: "Isla",
            voice_id: "en-AU-IslaNeural",
            voice_region: "AUS",
            voice_locale: "en-AU",
            voice_family: "DragonHDV3",
          },
        };
        return jsonResponse({
          id: "run-podcast-1",
          workflow: "podcast_producer",
          status: "succeeded",
          started_at: "2026-12-11T08:00:00Z",
          completed_at: "2026-12-11T08:00:12Z",
          revisions: 0,
          evaluation: BASE_EVAL,
          summary: "Produced Weekly Intelligence Briefing — Dec 11, 2026 with Sonia (UK).",
          artifacts_created: 1,
          details: {},
        });
      }

      if (url.match(/^\/api\/sites\/[^/]+\/decision$/) && method === "POST") {
        const siteId = decodeURIComponent(url.split("/")[3]);
        const payload = JSON.parse(String(init?.body ?? "{}")) as { action: "include" | "exclude" };
        const all = [...sitesState.trusted, ...sitesState.suggested, ...sitesState.excluded];
        const found = all.find((s) => s.id === siteId);
        if (!found) return jsonResponse({ detail: "Not found" }, 404);

        sitesState.trusted = sitesState.trusted.filter((s) => s.id !== siteId);
        sitesState.suggested = sitesState.suggested.filter((s) => s.id !== siteId);
        sitesState.excluded = sitesState.excluded.filter((s) => s.id !== siteId);

        const updated = {
          ...found,
          status: payload.action === "include" ? ("trusted" as const) : ("excluded" as const),
          in_web_iq: payload.action === "include",
        };
        if (payload.action === "include") {
          sitesState.trusted = [...sitesState.trusted, updated];
        } else {
          sitesState.excluded = [...sitesState.excluded, updated];
        }

        const mutation: SiteMutationResponse = {
          site: updated,
          web_iq_synced: true,
          web_iq_detail: { synced: true },
        };
        return jsonResponse(mutation);
      }

      if (url.match(/^\/api\/notifications\/[^/]+\/action$/) && method === "POST") {
        const siteId = decodeURIComponent(url.split("/")[3]);
        const payload = JSON.parse(String(init?.body ?? "{}")) as {
          action: "retry_now" | "keep_paused" | "exclude";
        };
        unreachableState = unreachableState.filter((a) => a.site_id !== siteId);
        const res: NotificationActionResponse = {
          site: {
            ...sitesState.trusted[0],
            id: siteId,
            name: UNREACHABLE_ALERT.site_name,
            paused: payload.action === "keep_paused",
          },
          action: payload.action,
          acknowledged: true,
          message: `Action "${payload.action}" applied to Legacy Actuarial Feed.`,
          web_iq_synced: payload.action === "exclude",
          web_iq_detail: null,
          unreachable_alerts: unreachableState,
        };
        return jsonResponse(res);
      }

      if (url === "/api/feedback" && method === "POST") {
        const payload = JSON.parse(String(init?.body ?? "{}")) as {
          message: string;
          target_type?: "article" | "site" | "adhoc";
          target_id?: string | null;
          target_label?: string | null;
        };
        const record: FeedbackRecord = {
          id: "fb-1",
          message: payload.message,
          target_type: payload.target_type ?? "adhoc",
          target_id: payload.target_id ?? null,
          target_label: payload.target_label ?? null,
          included: true,
          status: "included",
          routed_agents:
            payload.target_type === "article" ? ["research_author"] : ["research_author", "news_scout"],
          assessment_paragraph:
            "Your guidance was accepted into the live instruction addendum and will prioritize quantitative reinsurance capacity metrics in future briefs.",
          addendum_summary: "Prioritize quantitative reinsurance capacity metrics",
          error_message: null,
          evaluation: BASE_EVAL,
          created_at: "2026-12-10T14:00:00Z",
        };
        return jsonResponse(record);
      }

      if (url === "/api/goals" && method === "GET") {
        return jsonResponse({
          owner_name: "Insurance Strategy Lead",
          industry_focus: "Property & Casualty Insurance",
          goals: ["Track parametric reinsurance innovation"],
          language: "en",
          updated_at: "2026-12-10T10:00:00Z",
        });
      }

      if (url === "/api/goals" && method === "PUT") {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          owner_name?: string;
          industry_focus?: string;
          goals: string[];
          language: string;
        };
        return jsonResponse({
          owner_name: body.owner_name ?? "Insurance Strategy Lead",
          industry_focus: body.industry_focus ?? "Property & Casualty Insurance",
          goals: body.goals,
          language: body.language,
          updated_at: "2026-12-10T14:15:00Z",
        });
      }

      if (url === "/api/addendums" && method === "GET") {
        return jsonResponse({ agents: addendumsState });
      }

      if (url.startsWith("/api/workflows/runs") && method === "GET") {
        return jsonResponse({ items: [], total: 0 });
      }

      if (url === "/api/workflows/news_scout/run" && method === "POST") {
        return jsonResponse({
          id: "run-1",
          workflow: "news_scout",
          status: "succeeded",
          started_at: "2026-12-10T14:15:00Z",
          completed_at: "2026-12-10T14:15:02Z",
          revisions: 0,
          evaluation: BASE_EVAL,
          summary: "Crawled 1 trusted site with 2 new items.",
          artifacts_created: 2,
          details: {},
        });
      }

      return jsonResponse({ detail: `Unhandled mock route: ${method} ${url}` }, 404);
    });

    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("renders Today's News, Top Story gauges, Decision-1.1 checklist, and switches 2 Sentences / 2 Paragraphs / 2 Pages / References", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(
      await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles"),
    ).toBeInTheDocument();

    const topStoryCard = document.getElementById("article-art-top-1") as HTMLElement;
    expect(topStoryCard).toBeTruthy();

    expect(within(topStoryCard).getByText("Breadth of Impact")).toBeInTheDocument();
    expect(within(topStoryCard).getByText("94/100")).toBeInTheDocument();
    expect(within(topStoryCard).getByText("Novelty")).toBeInTheDocument();
    expect(within(topStoryCard).getByText("89/100")).toBeInTheDocument();

    // 4th tab renders with combined count badge (2 sources + 1 Foundry IQ connection = 3)
    const referencesTab = within(topStoryCard).getByRole("tab", { name: "References (3)" });
    expect(referencesTab).toHaveAttribute("aria-selected", "false");

    // Default depth is 2 Sentences
    expect(
      within(topStoryCard).getByText(/Parametric wildfire covers are shrinking settlement timelines/),
    ).toBeInTheDocument();

    // Switch to 2 Paragraphs
    await user.click(within(topStoryCard).getByRole("tab", { name: "2 Paragraphs" }));
    expect(
      within(topStoryCard).getByText(/Actuarial teams are integrating real-time orbital infrared/),
    ).toBeInTheDocument();

    // Switch to 2 Pages -> shows structured prose + compact footer jump link to References
    await user.click(within(topStoryCard).getByRole("tab", { name: "2 Pages" }));
    expect(within(topStoryCard).getByText("Executive Synthesis")).toBeInTheDocument();
    expect(
      within(topStoryCard).queryByText("Foundry IQ Related Research Connections"),
    ).not.toBeInTheDocument();

    const jumpToReferences = within(topStoryCard).getByRole("button", {
      name: /View all 3 sources & Foundry IQ connections →/,
    });
    await user.click(jumpToReferences);

    // References tab is now active and shows Attribution & References panel
    expect(referencesTab).toHaveAttribute("aria-selected", "true");
    expect(within(topStoryCard).getByText("Attribution & References")).toBeInTheDocument();
    expect(within(topStoryCard).getByText("Primary Web Sources")).toBeInTheDocument();

    const primaryLink = within(topStoryCard).getByRole("link", {
      name: /Insurance Journal Catastrophe Desk/,
    });
    expect(primaryLink).toHaveAttribute(
      "href",
      "https://www.insurancejournal.com/news/national/2026/12/10/parametric-wildfire.htm",
    );
    expect(primaryLink).toHaveAttribute("target", "_blank");
    expect(primaryLink).toHaveAttribute("rel", "noopener noreferrer");

    // Site name pill, domain pill, excerpt, and explicit full URL display
    expect(within(topStoryCard).getByText("Insurance Journal")).toBeInTheDocument();
    expect(within(topStoryCard).getByText("insurancejournal.com")).toBeInTheDocument();
    expect(
      within(topStoryCard).getByText(
        /Western property reinsurers expanded parametric wildfire layers by 34% in Q4 renewals\./,
      ),
    ).toBeInTheDocument();
    expect(
      within(topStoryCard).getByText(
        "https://www.insurancejournal.com/news/national/2026/12/10/parametric-wildfire.htm",
      ),
    ).toBeInTheDocument();
    expect(within(topStoryCard).getByText("Artemis ILS")).toBeInTheDocument();
    expect(
      within(topStoryCard).getByText(
        "https://www.artemis.bm/news/parametric-wildfire-telemetry-2026/",
      ),
    ).toBeInTheDocument();

    // Foundry IQ Related Research Connections
    expect(
      within(topStoryCard).getByText("Foundry IQ Related Research Connections"),
    ).toBeInTheDocument();
    const relatedBtn = within(topStoryCard).getByRole("button", {
      name: /AI Claims Triage Cuts Auto Severity Leakage/,
    });
    expect(relatedBtn).toBeInTheDocument();
    expect(
      within(topStoryCard).getByText(
        "Shared trend toward automated claims verification and faster payout liquidity.",
      ),
    ).toBeInTheDocument();

    await user.click(relatedBtn);
    expect(document.getElementById("article-art-2")).toHaveClass("is-highlighted");

    // Research Provenance & Evaluation Audit
    expect(
      within(topStoryCard).getByText("Research Provenance & Evaluation Audit"),
    ).toBeInTheDocument();
    expect(within(topStoryCard).getByText("Microsoft-Decision-1.1")).toBeInTheDocument();
    expect(within(topStoryCard).getByText(/First pass \(0 revisions\)/)).toBeInTheDocument();
    expect(within(topStoryCard).getByText("site-1")).toBeInTheDocument();

    // Expand Decision-1.1 Evaluator 4-question checklist
    await user.click(within(topStoryCard).getByRole("button", { name: /Decision-1\.1 Verified/ }));
    expect(within(topStoryCard).getByText("Format matches instructions")).toBeInTheDocument();
    expect(within(topStoryCard).getByText("Clearly connected to owner goals")).toBeInTheDocument();
    expect(within(topStoryCard).getByText("Matches owner preferred language")).toBeInTheDocument();
    expect(
      within(topStoryCard).getByText("Follows core & feedback instructions"),
    ).toBeInTheDocument();
  });

  it("renders a clean editorial empty state when zero articles are seeded and opens Goals & Loops", async () => {
    const user = userEvent.setup();
    emptyArticlesMode = true;

    render(<App />);

    const emptyRegion = await screen.findByRole("region", {
      name: "No research articles published yet",
    });
    expect(
      within(emptyRegion).getByText(/No mock or demo articles are seeded/i),
    ).toBeInTheDocument();

    await user.click(within(emptyRegion).getByRole("button", { name: /Open Goals & Loops/i }));

    const drawer = await screen.findByRole("dialog", { name: /Goals, Addendums & Agent Loops/i });
    expect(within(drawer).getByRole("tab", { name: /Foundry & Loops/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(
      within(drawer).getByText("Every 5 min • Foundry Routine • 1 due facet/run (*/5 * * * *)"),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText(
        "Every 5 min • Foundry Routine • offline cluster or 1 dev/run (*/5 * * * *)",
      ),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText("Every 5 min • Foundry Routine • max 1 candidate/run (*/5 * * * *)"),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText("Weekly Sun 08:00 UTC • Foundry Routine (0 8 * * 0)"),
    ).toBeInTheDocument();
  });

  it("supports blog-style pagination controls across pages", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("AI Claims Triage Cuts Auto Severity Leakage")).toBeInTheDocument();
    expect(screen.getByText("Page 1 of 2 • 3 briefs")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));

    expect(
      await screen.findByText("Cyber Insurance War-Exclusion Clauses Standardize"),
    ).toBeInTheDocument();
    expect(screen.getByText("Page 2 of 2 • 3 briefs")).toBeInTheDocument();
  });

  it("starts per-item feedback collapsed, expands on click, submits on Enter, and keeps bottom Feedback for Outside-in permanently expanded", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles");

    const topStoryCard = document.getElementById("article-art-top-1") as HTMLElement;
    const toggleBtn = within(topStoryCard).getByRole("button", {
      name: /Give feedback on Parametric Wildfire Reinsurance/,
    });
    expect(toggleBtn).toHaveAttribute("aria-expanded", "false");
    expect(within(topStoryCard).queryByRole("textbox")).not.toBeInTheDocument();

    // Expand item feedback and submit via Enter
    await user.click(toggleBtn);
    expect(toggleBtn).toHaveAttribute("aria-expanded", "true");
    const itemInput = within(topStoryCard).getByRole("textbox");
    await user.type(itemInput, "Include loss ratio impact next time{enter}");

    expect(await within(topStoryCard).findByText("Included")).toBeInTheDocument();
    expect(within(topStoryCard).getByText("Research Author")).toBeInTheDocument();
    expect(
      within(topStoryCard).getByText(/prioritize quantitative reinsurance capacity metrics/),
    ).toBeInTheDocument();

    // Permanently expanded bottom Feedback for Outside-in window
    const bottomPanel = screen.getByRole("region", { name: "Feedback for Outside-in" });
    const adhocInput = within(bottomPanel).getByRole("textbox");
    await user.type(adhocInput, "Watch European Solvency II updates{enter}");

    expect(await within(bottomPanel).findByText("Included")).toBeInTheDocument();
    expect(within(bottomPanel).getByText("News Scout")).toBeInTheDocument();
  });

  it("handles 3-day unreachable site banner actions", async () => {
    const user = userEvent.setup();
    render(<App />);

    const banner = await screen.findByRole("region", { name: "Unreachable trusted sites alert" });
    expect(within(banner).getByText(/Legacy Actuarial Feed/)).toBeInTheDocument();

    await user.click(within(banner).getByRole("button", { name: "Retry Now" }));

    expect(
      await screen.findByText('Action "retry_now" applied to Legacy Actuarial Feed.'),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(
        screen.queryByRole("region", { name: "Unreachable trusted sites alert" }),
      ).not.toBeInTheDocument();
    });
  });

  it("navigates to Trusted Sites and supports Include in allowed_domains and Exclude from allowed_domains actions", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles");
    await user.click(screen.getByRole("button", { name: /Trusted Sites/ }));

    expect(await screen.findByText("Artemis ILS & Cat Bonds")).toBeInTheDocument();
    expect(screen.getByText("In allowed_domains")).toBeInTheDocument();
    expect(screen.getByText("Goal Relevance 93%")).toBeInTheDocument();
    expect(screen.getByText("Low AI-Slop Risk")).toBeInTheDocument();
    expect(screen.getByText("Original Content Verified")).toBeInTheDocument();
    expect(screen.getByText(/Discovered via/)).toBeInTheDocument();

    // Linked-site toggle copy explains allowed_domains for Foundry web_search
    expect(
      screen.getByText(
        /Auto-approved linked domains are added directly to allowed_domains for Foundry web_search sweeps/i,
      ),
    ).toBeInTheDocument();

    // Include suggested site in allowed_domains
    await user.click(screen.getByRole("button", { name: "Include in allowed_domains" }));
    expect(
      await screen.findByText(
        /Artemis ILS & Cat Bonds — Site included in allowed_domains for Web IQ search\./,
      ),
    ).toBeInTheDocument();

    // Exclude active site from allowed_domains
    const activeSection = screen.getByRole("region", { name: /Active Trusted Sites/i });
    const excludeButtons = within(activeSection).getAllByRole("button", {
      name: "Exclude from allowed_domains",
    });
    await user.click(excludeButtons[0]);
    expect(
      await screen.findByText(/Site excluded from allowed_domains\./),
    ).toBeInTheDocument();

    // Expand Excluded Sites and verify badge + re-include button
    await user.click(screen.getByRole("button", { name: /Excluded Sites/ }));
    expect(screen.getAllByText("Excluded from allowed_domains").length).toBeGreaterThanOrEqual(1);
  });

  it("renders the compact museum-matted HeroBanner and accessible compass dot-scales on Today's News", async () => {
    render(<App />);

    expect(
      await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles"),
    ).toBeInTheDocument();

    const heroFigure = screen.getByRole("figure", {
      name: /Outside-in Insights sunlit library scene/i,
    });
    const heroImg = within(heroFigure).getByRole("img", {
      name: /Sunlit botanical library/i,
    });
    expect(heroImg).toHaveAttribute("src");
    expect(heroImg.getAttribute("src")).toBeTruthy();

    const topStoryCard = document.getElementById("article-art-top-1") as HTMLElement;
    const impactBar = within(topStoryCard).getByRole("progressbar", {
      name: "Breadth of Impact score",
    });
    expect(impactBar).toHaveAttribute("aria-valuenow", "94");
    const noveltyBar = within(topStoryCard).getByRole("progressbar", {
      name: "Novelty score",
    });
    expect(noveltyBar).toHaveAttribute("aria-valuenow", "89");
  });

  it("toggles Light, Dark, and High Contrast themes plus text size, hyperlegible headlines, and reduced motion", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles");

    await user.click(
      screen.getByRole("button", { name: "Display and accessibility settings" }),
    );

    const dialog = screen.getByRole("dialog", { name: "Display and accessibility settings" });
    await user.click(within(dialog).getByRole("button", { name: "Dark" }));
    expect(document.documentElement.dataset.theme).toBe("dark");

    await user.click(within(dialog).getByRole("button", { name: "High Contrast" }));
    expect(document.documentElement.dataset.theme).toBe("high-contrast");

    await user.click(within(dialog).getByRole("button", { name: "125%" }));
    expect(document.documentElement.dataset.textSize).toBe("xlarge");

    await user.click(within(dialog).getByRole("button", { name: "All-Sans" }));
    expect(document.documentElement.dataset.headlineFont).toBe("hyperlegible");

    await user.click(within(dialog).getByRole("button", { name: "Reduced" }));
    expect(document.documentElement.dataset.motion).toBe("reduced");

    const persisted = JSON.parse(window.localStorage.getItem("outside-in-a11y-prefs") ?? "{}");
    expect(persisted).toEqual({
      theme: "high-contrast",
      textSize: "xlarge",
      motion: "reduced",
      headlineFont: "hyperlegible",
    });
  });

  it("opens Goals, Addendums & Agent Loops drawer, saves goals, inspects addendums, and runs a workflow", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles");
    await user.click(screen.getByRole("button", { name: /Open goals, instruction addendums/i }));

    const drawer = await screen.findByRole("dialog", { name: /Goals, Addendums & Agent Loops/i });
    expect(await within(drawer).findByDisplayValue("Track parametric reinsurance innovation")).toBeInTheDocument();

    await user.click(within(drawer).getByRole("button", { name: "Save Goals" }));
    expect(
      await within(drawer).findByText("Owner goals and preferred language saved for all agents."),
    ).toBeInTheDocument();

    await user.click(within(drawer).getByRole("tab", { name: "Addendums" }));
    expect(
      within(drawer).getByText("Include quantitative loss-ratio impact whenever cited."),
    ).toBeInTheDocument();
    expect(within(drawer).getByText("Owner Feedback")).toBeInTheDocument();
    expect(within(drawer).getByText("Eval Trend (11/20)")).toBeInTheDocument();
    expect(
      within(drawer).getByText(
        /Decision-1\.1 flagged missing narrative transitions between podcast stories/,
      ),
    ).toBeInTheDocument();

    await user.click(within(drawer).getByRole("tab", { name: /Foundry & Loops/i }));
    expect(within(drawer).getByText("gpt-6.2-sol")).toBeInTheDocument();
    expect(within(drawer).getByText("Microsoft-Decision-1.1")).toBeInTheDocument();
    expect(within(drawer).getByText("Web IQ (web_search)")).toBeInTheDocument();
    expect(
      within(drawer).getByText(/2 allowed_domains · medium reasoning · 42 reqs \(7d\)/),
    ).toBeInTheDocument();
    expect(within(drawer).getByText("Foundry IQ Research KB (Offline)")).toBeInTheDocument();
    expect(
      within(drawer).getByText("Every 5 min • Foundry Routine • 1 due facet/run (*/5 * * * *)"),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText(
        "Every 5 min • Foundry Routine • offline cluster or 1 dev/run (*/5 * * * *)",
      ),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText("Every 5 min • Foundry Routine • max 1 candidate/run (*/5 * * * *)"),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText("Weekly Sun 08:00 UTC • Foundry Routine (0 8 * * 0)"),
    ).toBeInTheDocument();
    expect(within(drawer).getByText("Event-driven • On feedback submit")).toBeInTheDocument();

    // Systems Health & Stocks readout (Evidence Ledger + Development Stock + Podcast Stock + Eval Trends)
    const healthCard = within(drawer).getByRole("region", {
      name: "Systems Health and Stocks",
    });
    expect(within(healthCard).getByText("28 records")).toBeInTheDocument();
    expect(within(healthCard).getByText("2 pending")).toBeInTheDocument();
    expect(within(healthCard).getByText("5 drafted")).toBeInTheDocument();
    expect(within(healthCard).getByText("1 quarantined")).toBeInTheDocument();
    expect(within(healthCard).getByText("3 unclustered sweeps")).toBeInTheDocument();
    expect(within(healthCard).getByText("4 (12m old)")).toBeInTheDocument();
    expect(within(healthCard).getByText("3 / 7")).toBeInTheDocument();
    expect(within(healthCard).getByText("45% pass (20/20)")).toBeInTheDocument();
    expect(
      within(healthCard).getByText(/story transitions 11\/20 \(trigger 11\)/),
    ).toBeInTheDocument();
    expect(within(healthCard).getByText("1 auto-refined")).toBeInTheDocument();

    const runButtons = within(drawer).getAllByRole("button", { name: "Run" });
    await user.click(runButtons[0]);
    expect(
      await within(drawer).findByText(/News Scout completed \(succeeded\)/),
    ).toBeInTheDocument();
  });

  it("renders Weekly Podcast in descending chronological order with HTTP Range streaming audio, Stock-and-Flow status, transcript disclosure, and Produce Episode Now", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles");

    const podcastTab = screen.getByRole("button", { name: /Weekly Podcast/ });
    expect(within(podcastTab).getByText("2")).toBeInTheDocument();
    await user.click(podcastTab);

    // Top Stock-and-Flow Editorial Ribbon (End-of-Week Top-7 Re-Ranking)
    const ribbon = await screen.findByRole("region", {
      name: "Weekly Podcast Stock and Flow status",
    });
    expect(
      within(ribbon).getByText("End-of-Week Top-7 Re-Ranking (novelty × breadth)"),
    ).toBeInTheDocument();
    expect(
      within(ribbon).getByText("3 / 7 top developments ranked for next broadcast"),
    ).toBeInTheDocument();
    expect(within(ribbon).getByText(/Weekly re-rank \(novelty × breadth\)/)).toBeInTheDocument();
    expect(within(ribbon).getByText(/Inflow 10 · Drained 7/)).toBeInTheDocument();
    expect(
      within(ribbon).getByText("NAIC AI Governance Model Bulletin Adopted in 14 States"),
    ).toBeInTheDocument();
    expect(within(ribbon).getByText("Sonia · UK")).toBeInTheDocument();
    expect(within(ribbon).getByText("Mike")).toBeInTheDocument();
    const stockMeter = within(ribbon).getByRole("progressbar", {
      name: "Top-7 Re-Ranked Developments Stock",
    });
    expect(stockMeter).toHaveAttribute("aria-valuenow", "3");
    expect(stockMeter).toHaveAttribute("aria-valuemax", "7");

    // Episodes are sorted in descending chronological order (Dec 10 before Dec 3)
    const episodeCards = Array.from(document.querySelectorAll("article.podcast-card"));
    expect(episodeCards).toHaveLength(2);
    expect(episodeCards[0]).toHaveAttribute("id", "podcast-pod-2026-12-10");
    expect(episodeCards[1]).toHaveAttribute("id", "podcast-pod-2026-12-03");
    expect(within(episodeCards[0] as HTMLElement).getByText("Latest Episode")).toBeInTheDocument();

    // Native streaming <audio> element with exact API Range URL
    const leadAudio = episodeCards[0].querySelector("audio");
    expect(leadAudio).not.toBeNull();
    expect(leadAudio).toHaveAttribute("src", "/api/podcasts/pod-2026-12-10/audio");
    expect(leadAudio).toHaveAttribute("preload", "metadata");
    expect(leadAudio).toHaveAttribute("controls");
    expect(
      within(episodeCards[0] as HTMLElement).getByText("Streamed via HTTP Range · MP3"),
    ).toBeInTheDocument();
    expect(
      within(episodeCards[0] as HTMLElement).getByText(/Hi Mike, this is Andrew/),
    ).toBeInTheDocument();

    // Expand Full Script / Transcript disclosure
    const transcriptBtn = within(episodeCards[0] as HTMLElement).getByRole("button", {
      name: /Full Script \/ Transcript/,
    });
    expect(transcriptBtn).toHaveAttribute("aria-expanded", "false");
    await user.click(transcriptBtn);
    expect(transcriptBtn).toHaveAttribute("aria-expanded", "true");
    expect(
      within(episodeCards[0] as HTMLElement).getByText(
        /Orbital infrared triggers cut claims settlement cycles below 72 hours/,
      ),
    ).toBeInTheDocument();

    // Expand Decision-1.1 Verified checklist and per-episode single-turn feedback
    await user.click(
      within(episodeCards[0] as HTMLElement).getByRole("button", {
        name: /Decision-1\.1 Verified/,
      }),
    );
    expect(
      within(episodeCards[0] as HTMLElement).getByText("Format matches instructions"),
    ).toBeInTheDocument();

    const episodeFeedbackToggle = within(episodeCards[0] as HTMLElement).getByRole("button", {
      name: /Give feedback on Weekly Intelligence Briefing — Dec 10, 2026/,
    });
    expect(episodeFeedbackToggle).toHaveAttribute("aria-expanded", "false");
    await user.click(episodeFeedbackToggle);
    expect(episodeFeedbackToggle).toHaveAttribute("aria-expanded", "true");

    // Bottom permanently expanded feedback panel is present on Weekly Podcast page
    expect(screen.getByRole("region", { name: "Feedback for Outside-in" })).toBeInTheDocument();

    // Produce Episode Now triggers POST /api/workflows/podcast_producer/run and refreshes feed
    await user.click(screen.getByRole("button", { name: "Produce Episode Now" }));
    expect(
      await screen.findByText(/Podcast Producer completed \(succeeded\)/),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Weekly Intelligence Briefing — Dec 11, 2026"),
    ).toBeInTheDocument();
    expect(
      within(ribbon).getByText("0 / 7 top developments ranked for next broadcast"),
    ).toBeInTheDocument();
    expect(within(ribbon).getByText("Isla · AUS")).toBeInTheDocument();
  });

  it("renders graceful Weekly Podcast empty state when zero episodes have been produced yet", async () => {
    const user = userEvent.setup();
    podcastsState = {
      ...makeInitialPodcasts(),
      episodes: [],
    };

    render(<App />);
    await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles");
    await user.click(screen.getByRole("button", { name: /Weekly Podcast/ }));

    const emptyRegion = await screen.findByRole("region", {
      name: "No weekly podcast episodes produced yet",
    });
    expect(within(emptyRegion).getByText(/End-of-Week Top-7 Re-Ranking/i)).toBeInTheDocument();
    expect(within(emptyRegion).getByText(/Trends to Watch/i)).toBeInTheDocument();
    expect(
      within(emptyRegion).getByRole("button", { name: "Produce Episode Now" }),
    ).toBeInTheDocument();
  });

  it("toggles 'Trust sites to which this site links' via PATCH /api/sites/{id}/trust-links and displays .gov, Fortune 500 SSL, and parent auto-approval provenance", async () => {
    const user = userEvent.setup();
    sitesState.trusted = [
      ...sitesState.trusted,
      {
        id: "site-gov-1",
        name: "Federal Insurance Office (Treasury)",
        domain: "home.treasury.gov",
        url: "https://home.treasury.gov/policy-issues/financial-markets-financial-institutions-and-fiscal-service/federal-insurance-office",
        status: "trusted",
        in_web_iq: true,
        description: "Official US Treasury insurance sector reports.",
        last_visited_at: "2026-12-10T09:10:00Z",
        pages_visited_count: 8,
        visited_urls: [],
        consecutive_error_days: 0,
        first_failed_at: null,
        last_attempted_at: "2026-12-10T09:10:00Z",
        last_error: null,
        paused: false,
        goal_relevance_score: 0.94,
        ai_slop_risk: "low",
        plagiarism_risk: "low",
        discovered_from: "www.insurancejournal.com",
        notes: "",
        auto_approved: true,
        auto_approval_rule: "gov_domain",
      },
      {
        id: "site-f500-1",
        name: "Chubb Newsroom",
        domain: "news.chubb.com",
        url: "https://news.chubb.com",
        status: "trusted",
        in_web_iq: true,
        description: "Global P&C insurer press releases and underwriting insights.",
        last_visited_at: "2026-12-10T09:20:00Z",
        pages_visited_count: 5,
        visited_urls: [],
        consecutive_error_days: 0,
        first_failed_at: null,
        last_attempted_at: "2026-12-10T09:20:00Z",
        last_error: null,
        paused: false,
        goal_relevance_score: 0.92,
        ai_slop_risk: "low",
        plagiarism_risk: "low",
        discovered_from: "www.insurancejournal.com",
        notes: "",
        auto_approved: true,
        auto_approval_rule: "fortune_500_ssl_gov_filing",
        ssl_cert_org: "Chubb Limited",
        gov_filing_reference: "SEC CIK 0000896159",
      },
      {
        id: "site-curated-1",
        name: "NAIC Research Center",
        domain: "content.naic.org",
        url: "https://content.naic.org",
        status: "trusted",
        in_web_iq: true,
        description: "National Association of Insurance Commissioners standards and data.",
        last_visited_at: "2026-12-10T09:25:00Z",
        pages_visited_count: 6,
        visited_urls: [],
        consecutive_error_days: 0,
        first_failed_at: null,
        last_attempted_at: "2026-12-10T09:25:00Z",
        last_error: null,
        paused: false,
        goal_relevance_score: 0.96,
        ai_slop_risk: "low",
        plagiarism_risk: "low",
        discovered_from: null,
        notes: "",
        auto_approved: true,
        auto_approval_rule: "curated_authority",
      },
    ];

    render(<App />);
    await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles");
    await user.click(screen.getByRole("button", { name: /Trusted Sites/ }));

    // Verify .gov, Fortune 500 SSL ↔ .gov filing, and curated authority provenance metadata
    expect(await screen.findByText("Auto-approved · Verified .gov domain")).toBeInTheDocument();
    expect(
      screen.getByText("Auto-approved · Fortune 500 SSL matches .gov filing"),
    ).toBeInTheDocument();
    expect(screen.getByText(/SSL Cert Org: Chubb Limited/)).toBeInTheDocument();
    expect(screen.getByText(/Filing: SEC CIK 0000896159/)).toBeInTheDocument();
    expect(screen.getByText("Auto-approved · Trusted authority")).toBeInTheDocument();

    // Toggle "Trust sites to which this site links" on Insurance Journal
    const ijHeading = screen.getByRole("heading", { name: "Insurance Journal" });
    const ijCard = ijHeading.closest("article") as HTMLElement;
    const trustSwitch = within(ijCard).getByRole("switch", {
      name: "Trust sites to which this site links",
    });
    expect(trustSwitch).toHaveAttribute("aria-checked", "false");

    await user.click(trustSwitch);

    // Assert PATCH request payload
    await waitFor(() => {
      const patchCall = fetchMock.mock.calls.find(
        ([callUrl, callInit]) =>
          String(callUrl) === "/api/sites/site-1/trust-links" &&
          String((callInit as RequestInit | undefined)?.method ?? "").toUpperCase() === "PATCH",
      );
      expect(patchCall).toBeTruthy();
      expect(JSON.parse(String((patchCall?.[1] as RequestInit).body))).toEqual({
        trust_linked_sites: true,
      });
    });

    // Confirmation notice and newly auto-trusted child provenance
    expect(
      await screen.findByText(/Auto-trusted 1 linked site and synced to Web IQ/),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Auto-trusted via Insurance Journal · In allowed_domains"),
    ).toBeInTheDocument();
    expect(
      within(ijHeading.closest("article") as HTMLElement).getByRole("switch", {
        name: "Trust sites to which this site links",
      }),
    ).toHaveAttribute("aria-checked", "true");
  });

  it("renders eval-trend instruction refinement and quarantine notifications with Acknowledge and Revert Rule actions", async () => {
    const user = userEvent.setup();
    notificationsState = [EVAL_TREND_NOTIFICATION, QUARANTINE_NOTIFICATION];

    render(<App />);

    const banner = await screen.findByRole("region", {
      name: "System and instruction refinement notifications",
    });
    expect(within(banner).getByText("Instruction Auto-Refined")).toBeInTheDocument();
    expect(within(banner).getByText("Item Quarantined")).toBeInTheDocument();
    expect(within(banner).getByText("Podcast Producer")).toBeInTheDocument();
    expect(within(banner).getByText("11 / 20 runs")).toBeInTheDocument();
    expect(
      within(banner).getByText(
        "Open each subsequent story with a concise spoken transition segue sentence.",
      ),
    ).toBeInTheDocument();
    expect(
      within(banner).getByText(
        /Decision-1\.1 flagged missing narrative transitions between podcast stories/,
      ),
    ).toBeInTheDocument();
    expect(
      within(banner).getByText(/Repeated evaluator format rejections after 3 attempts\./),
    ).toBeInTheDocument();

    // Header pill reflects unacknowledged system notification count
    expect(
      screen.getByLabelText("2 unacknowledged system notifications"),
    ).toBeInTheDocument();

    // Revert Rule calls POST /api/notifications/{id}/revert with same-origin referrer/credentials
    await user.click(within(banner).getByRole("button", { name: "Revert Rule" }));
    await waitFor(() => {
      const revertCall = fetchMock.mock.calls.find(
        ([callUrl, callInit]) =>
          String(callUrl) === "/api/notifications/notif-trend-pod-1/revert" &&
          String((callInit as RequestInit | undefined)?.method ?? "").toUpperCase() === "POST",
      );
      expect(revertCall).toBeTruthy();
      expect((revertCall?.[1] as RequestInit | undefined)?.referrerPolicy).toBe("same-origin");
      expect((revertCall?.[1] as RequestInit | undefined)?.credentials).toBe("same-origin");
    });
    expect(
      await screen.findByText(/Reverted auto-refined instruction rule/),
    ).toBeInTheDocument();

    // Acknowledge the remaining quarantine alert sends same-origin referrer/credentials and clears banner
    await user.click(within(banner).getByRole("button", { name: "Acknowledge" }));
    await waitFor(() => {
      const ackCall = fetchMock.mock.calls.find(
        ([callUrl, callInit]) =>
          String(callUrl) === "/api/notifications/notif-quar-res-1/acknowledge" &&
          String((callInit as RequestInit | undefined)?.method ?? "").toUpperCase() === "POST",
      );
      expect(ackCall).toBeTruthy();
      expect((ackCall?.[1] as RequestInit | undefined)?.referrerPolicy).toBe("same-origin");
      expect((ackCall?.[1] as RequestInit | undefined)?.credentials).toBe("same-origin");
      expect(
        screen.queryByRole("region", {
          name: "System and instruction refinement notifications",
        }),
      ).not.toBeInTheDocument();
    });
  });

  it("preserves plain-text error details when an API mutation fails with non-JSON 403", async () => {
    const user = userEvent.setup();
    notificationsState = [EVAL_TREND_NOTIFICATION];
    const baseImpl = fetchMock.getMockImplementation() as (
      input: RequestInfo | URL,
      init?: RequestInit,
    ) => Promise<Response>;
    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url === "/api/notifications/notif-trend-pod-1/acknowledge") {
        return new Response("Forbidden by auth middleware", {
          status: 403,
          headers: { "Content-Type": "text/plain" },
        });
      }
      return baseImpl(input, init);
    });

    render(<App />);
    const banner = await screen.findByRole("region", {
      name: "System and instruction refinement notifications",
    });
    await user.click(within(banner).getByRole("button", { name: "Acknowledge" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Forbidden by auth middleware");
  });

  it("renders quarantine reason fallback when backend notification provides details.reason", async () => {
    notificationsState = [
      {
        ...QUARANTINE_NOTIFICATION,
        id: "notif-quar-reason-fallback",
        details: {
          item_id: "crawl-bad-100",
          reason: "Exceeded max research retries via details.reason fallback.",
        },
      },
    ];

    render(<App />);

    const banner = await screen.findByRole("region", {
      name: "System and instruction refinement notifications",
    });
    expect(within(banner).getByText("Item Quarantined")).toBeInTheDocument();
    expect(
      within(banner).getByText(/Exceeded max research retries via details\.reason fallback\./),
    ).toBeInTheDocument();
  });

  it("renders podcast story transition_in segue cues in both chapter list and expanded transcript view", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles");
    await user.click(screen.getByRole("button", { name: /Weekly Podcast/ }));

    const leadCard = (await screen.findByText("Weekly Intelligence Briefing — Dec 10, 2026")).closest(
      "article",
    ) as HTMLElement;
    const expectedSegue =
      /Shifting from catastrophe reinsurance to personal lines operations, here is how multimodal triage is reshaping auto claims\./;

    // Rendered in story chapter list before transcript is even expanded
    expect(within(leadCard).getByText(expectedSegue)).toBeInTheDocument();

    // Expanding Full Script / Transcript also shows the transition_in segue cue inside the transcript panel
    const transcriptBtn = within(leadCard).getByRole("button", {
      name: /Full Script \/ Transcript/,
    });
    await user.click(transcriptBtn);
    const transcriptPanel = document.getElementById(
      transcriptBtn.getAttribute("aria-controls") ?? "",
    ) as HTMLElement;
    expect(transcriptPanel).toBeTruthy();
    expect(within(transcriptPanel).getByText(expectedSegue)).toBeInTheDocument();
  });

  it("renders claim-level citations with 'quoted by agent from source' labels, deduplicated multi-source pages, 'Date unknown', and clickable Story update badge linking to earlier development", async () => {
    const user = userEvent.setup();
    const earlierArticle: ResearchArticle = {
      ...FEED_ARTICLE_PAGE_1,
      id: "art-parent-10",
      development_id: "dev-parent-10",
      title: "Earlier Parametric Catastrophe Bond Pilot Launches",
    };

    const developmentUpdateArticle: ResearchArticle = {
      ...TOP_STORY,
      id: "art-dev-20",
      development_id: "dev-update-20",
      title: "Parametric Wildfire Capacity Doubles Across Q4 Renewals",
      story_parent_id: "dev-parent-10",
      story_parent_title: "Earlier Parametric Catastrophe Bond Pilot Launches",
      story_parent_article_id: "art-parent-10",
      claims: [
        {
          sentence: "Western reinsurers expanded parametric wildfire layers by 34% in Q4 renewals.",
          evidence_ids: ["ev-1", "ev-2"],
          section: "two_sentences",
        },
        {
          sentence: "Satellite thermal triggers lowered settlement verification under 72 hours.",
          evidence_ids: ["ev-3"],
          section: "two_paragraphs",
        },
      ],
      evidence_refs: [
        {
          id: "ev-1",
          claim: "Western reinsurers expanded parametric wildfire layers by 34%.",
          quote: "Parametric wildfire treaty capacity rose 34% year-over-year in Q4 renewals.",
          quote_source_label: "quoted by agent from source",
          url: "https://www.insurancejournal.com/news/national/2026/12/10/parametric-wildfire.htm",
          title: "Insurance Journal Catastrophe Desk",
          domain: "insurancejournal.com",
          reported_published_at: "2026-12-10T07:30:00Z",
          facet: "parametric reinsurance",
        },
        {
          id: "ev-2",
          claim: "Brokers cited strong ILS investor demand for wildfire triggers.",
          quote: "ILS fund managers allocated fresh capital to indexed wildfire layers.",
          url: "https://www.artemis.bm/news/parametric-wildfire-telemetry-2026/",
          title: "Artemis Parametric Wildfire Telemetry Review",
          domain: "artemis.bm",
          reported_published_at: "unknown",
          facet: "parametric reinsurance",
        },
        {
          id: "ev-3",
          claim: "Orbital infrared feeds verified payouts in under 72 hours.",
          quote: "Infrared satellite telemetry cut wildfire payout verification to under 72 hours.",
          url: "https://www.reinsurancene.ws/satellite-wildfire-triggers-2026/",
          title: "Reinsurance News Satellite Brief",
          domain: "reinsurancene.ws",
          reported_published_at: "unknown",
          facet: "parametric reinsurance",
        },
      ],
      // Includes 2 URLs overlapping with evidence_refs; unique source pages across both = 3
      source_urls: TOP_STORY.source_urls,
    };

    customArticlesPage1 = [developmentUpdateArticle, earlierArticle];
    customTopStory = developmentUpdateArticle;

    render(<App />);

    expect(
      await screen.findByText("Parametric Wildfire Capacity Doubles Across Q4 Renewals"),
    ).toBeInTheDocument();

    const devCard = document.getElementById("article-art-dev-20") as HTMLElement;
    expect(devCard).toBeTruthy();

    // Story update badge links to earlier development article and highlights it on click
    const storyUpdateBtn = within(devCard).getByRole("button", {
      name: /Story update — Follows Earlier Parametric Catastrophe Bond Pilot Launches/i,
    });
    expect(within(storyUpdateBtn).getByText("Story update")).toBeInTheDocument();
    await user.click(storyUpdateBtn);
    expect(document.getElementById("article-art-parent-10")).toHaveClass("is-highlighted");

    // References tab count reflects 3 deduplicated source pages + 1 Foundry IQ connection = 4
    await user.click(within(devCard).getByRole("tab", { name: "References (4)" }));

    // Claim-Level Citations section with explicit "quoted by agent from source" labels & "Date unknown"
    const claimsSection = within(devCard).getByRole("region", { name: "Claim-Level Citations" });
    expect(
      within(claimsSection).getByText(
        "Western reinsurers expanded parametric wildfire layers by 34% in Q4 renewals.",
      ),
    ).toBeInTheDocument();
    expect(
      within(claimsSection).getByText(
        /Parametric wildfire treaty capacity rose 34% year-over-year in Q4 renewals\./,
      ),
    ).toBeInTheDocument();
    expect(within(claimsSection).getAllByText("quoted by agent from source")).toHaveLength(3);
    expect(within(claimsSection).getAllByText("Date unknown").length).toBeGreaterThanOrEqual(2);

    const claimExternalLink = within(claimsSection).getByRole("link", {
      name: /Reinsurance News Satellite Brief/,
    });
    expect(claimExternalLink).toHaveAttribute(
      "href",
      "https://www.reinsurancene.ws/satellite-wildfire-triggers-2026/",
    );
    expect(claimExternalLink).toHaveAttribute("target", "_blank");
    expect(claimExternalLink).toHaveAttribute("rel", "noopener noreferrer");

    // All Source Pages in this Development combines & deduplicates to 3 unique URLs
    const allSourcesSection = within(devCard).getByRole("region", {
      name: "All Source Pages in this Development",
    });
    expect(within(allSourcesSection).getByText("Source Pages (3)")).toBeInTheDocument();
    expect(within(allSourcesSection).getByText("reinsurancene.ws")).toBeInTheDocument();
    expect(within(allSourcesSection).getByText("artemis.bm")).toBeInTheDocument();
    expect(within(allSourcesSection).getByText("insurancejournal.com")).toBeInTheDocument();
    expect(within(allSourcesSection).getAllByRole("link")).toHaveLength(3);

    // Development ID shown in provenance audit
    expect(within(devCard).getByText("dev-update-20")).toBeInTheDocument();
  });

  it("renders legacy CrawlItem-based articles cleanly without claim-level fields in References tab", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByText("AI Claims Triage Cuts Auto Severity Leakage");
    const legacyCard = document.getElementById("article-art-2") as HTMLElement;
    expect(legacyCard).toBeTruthy();

    // No Story update badge on non-update legacy article
    expect(within(legacyCard).queryByText("Story update")).not.toBeInTheDocument();

    await user.click(within(legacyCard).getByRole("tab", { name: "References (1)" }));
    expect(within(legacyCard).queryByText(/Claim-Level Citations/)).not.toBeInTheDocument();
    expect(within(legacyCard).getByText("Primary Web Sources")).toBeInTheDocument();
    expect(
      within(legacyCard).getByRole("link", { name: /Carrier Management/ }),
    ).toHaveAttribute("href", "https://www.carriermanagement.com/");
  });

  it("renders closing Trends to Watch segment with claim-level citations on Weekly Podcast episodes", async () => {
    const user = userEvent.setup();
    podcastsState = {
      ...makeInitialPodcasts(),
      episodes: [
        {
          ...PODCAST_EPISODE_LATEST,
          selection_mode: "weekly_rerank",
          trends_to_watch: {
            title: "Trends to Watch",
            transition_in: "Before we wrap up, here are two structural shifts to monitor next week.",
            spoken_script:
              "Parametric catastrophe structures and state AI governance bulletins are converging across commercial renewals.",
            claims: [
              {
                sentence: "Fourteen state insurance departments adopted the NAIC AI governance model bulletin.",
                evidence_ids: ["ev-trend-1"],
                section: "trends_to_watch",
              },
            ],
            evidence_refs: [
              {
                id: "ev-trend-1",
                claim: "Fourteen states adopted the NAIC AI governance model bulletin.",
                quote: "Fourteen jurisdictions have formally issued the NAIC AI governance bulletin.",
                quote_source_label: "quoted by agent from source",
                url: "https://content.naic.org/article/ai-governance-bulletin-2026",
                title: "NAIC AI Governance Adoption Tracker",
                domain: "content.naic.org",
                reported_published_at: "unknown",
              },
            ],
            development_ids: ["dev-q-1"],
          },
        },
        PODCAST_EPISODE_OLDER,
      ],
    };

    render(<App />);
    await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles");
    await user.click(screen.getByRole("button", { name: /Weekly Podcast/ }));

    const leadCard = (await screen.findByText("Weekly Intelligence Briefing — Dec 10, 2026")).closest(
      "article",
    ) as HTMLElement;
    const trendsSection = within(leadCard).getByRole("region", { name: "Trends to Watch" });

    expect(
      within(trendsSection).getByText(
        /Before we wrap up, here are two structural shifts to monitor next week\./,
      ),
    ).toBeInTheDocument();
    expect(
      within(trendsSection).getByText(
        /Parametric catastrophe structures and state AI governance bulletins are converging/,
      ),
    ).toBeInTheDocument();
    expect(
      within(trendsSection).getByText(
        "Fourteen state insurance departments adopted the NAIC AI governance model bulletin.",
      ),
    ).toBeInTheDocument();
    expect(within(trendsSection).getByText("quoted by agent from source")).toBeInTheDocument();
    expect(within(trendsSection).getByText("Date unknown")).toBeInTheDocument();
    expect(within(trendsSection).getByText("content.naic.org")).toBeInTheDocument();

    const trendLink = within(trendsSection).getByRole("link", {
      name: /NAIC AI Governance Adoption Tracker/,
    });
    expect(trendLink).toHaveAttribute(
      "href",
      "https://content.naic.org/article/ai-governance-bulletin-2026",
    );
    expect(trendLink).toHaveAttribute("target", "_blank");
    expect(trendLink).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("handles development_quarantined notifications with a Requeue Development action button", async () => {
    const user = userEvent.setup();
    notificationsState = [
      {
        id: "notif-dev-quar-1",
        kind: "development_quarantined",
        severity: "warning",
        agent_name: "research_author",
        title: "Development quarantined after repeated citation validation failures",
        message: "Development dev-quar-42 failed deterministic citation checks 3 times.",
        details: {
          development_id: "dev-quar-42",
          quarantine_reason: "Unresolved evidence_id reference after 3 attempts.",
        },
        addendum_id: null,
        development_id: "dev-quar-42",
        created_at: "2026-12-10T14:20:00Z",
        acknowledged: false,
        acknowledged_at: null,
        reverted: false,
        reverted_at: null,
      },
    ];

    render(<App />);

    const banner = await screen.findByRole("region", {
      name: "System and instruction refinement notifications",
    });
    expect(within(banner).getByText("Development Quarantined")).toBeInTheDocument();
    expect(
      within(banner).getByText(/Unresolved evidence_id reference after 3 attempts\./),
    ).toBeInTheDocument();

    await user.click(within(banner).getByRole("button", { name: "Requeue Development" }));

    await waitFor(() => {
      const requeueCall = fetchMock.mock.calls.find(
        ([callUrl, callInit]) =>
          String(callUrl) === "/api/developments/dev-quar-42/requeue" &&
          String((callInit as RequestInit | undefined)?.method ?? "").toUpperCase() === "POST",
      );
      expect(requeueCall).toBeTruthy();
    });

    expect(
      await screen.findByText("Development requeued for drafting."),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(
        screen.queryByRole("region", {
          name: "System and instruction refinement notifications",
        }),
      ).not.toBeInTheDocument();
    });
  });

  it("retries the failed notification acknowledge mutation when clicking Retry on the error alert", async () => {
    const user = userEvent.setup();
    notificationsState = [EVAL_TREND_NOTIFICATION];
    let ackAttempts = 0;
    const baseImpl = fetchMock.getMockImplementation() as (
      input: RequestInfo | URL,
      init?: RequestInit,
    ) => Promise<Response>;
    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      if (url === "/api/notifications/notif-trend-pod-1/acknowledge" && method === "POST") {
        ackAttempts += 1;
        if (ackAttempts === 1) {
          return new Response("Transient 403 from auth middleware", {
            status: 403,
            headers: { "Content-Type": "text/plain" },
          });
        }
      }
      return baseImpl(input, init);
    });

    render(<App />);
    const banner = await screen.findByRole("region", {
      name: "System and instruction refinement notifications",
    });

    await user.click(within(banner).getByRole("button", { name: "Acknowledge" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Transient 403 from auth middleware");
    expect(ackAttempts).toBe(1);
    expect(
      screen.getByRole("region", {
        name: "System and instruction refinement notifications",
      }),
    ).toBeInTheDocument();

    await user.click(within(alert).getByRole("button", { name: "Retry" }));

    await waitFor(() => {
      expect(ackAttempts).toBe(2);
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      expect(
        screen.queryByRole("region", {
          name: "System and instruction refinement notifications",
        }),
      ).not.toBeInTheDocument();
    });

    expect(await screen.findByText("System notification acknowledged.")).toBeInTheDocument();
    expect(
      screen.queryByLabelText(/unacknowledged system notification/i),
    ).not.toBeInTheDocument();
  });

  it("acknowledges a system notification under React StrictMode without cross-component setState errors", async () => {
    const user = userEvent.setup();
    notificationsState = [EVAL_TREND_NOTIFICATION, QUARANTINE_NOTIFICATION];
    const consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);

    try {
      render(
        <StrictMode>
          <App />
        </StrictMode>,
      );

      const banner = await screen.findByRole("region", {
        name: "System and instruction refinement notifications",
      });
      expect(
        await screen.findByLabelText("2 unacknowledged system notifications"),
      ).toBeInTheDocument();

      const ackButtons = within(banner).getAllByRole("button", { name: "Acknowledge" });
      await user.click(ackButtons[0]);

      expect(await screen.findByText("System notification acknowledged.")).toBeInTheDocument();
      expect(
        await screen.findByLabelText("1 unacknowledged system notification"),
      ).toBeInTheDocument();

      const crossComponentErrors = consoleErrorSpy.mock.calls.filter((args) =>
        args.some((arg) => String(arg).includes("Cannot update a component")),
      );
      expect(crossComponentErrors).toHaveLength(0);
    } finally {
      consoleErrorSpy.mockRestore();
    }
  });

  it("reloads articles when clicking Retry after an initial article-load failure", async () => {
    const user = userEvent.setup();
    let articleAttempts = 0;
    const baseImpl = fetchMock.getMockImplementation() as (
      input: RequestInfo | URL,
      init?: RequestInit,
    ) => Promise<Response>;
    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.startsWith("/api/articles?")) {
        articleAttempts += 1;
        if (articleAttempts === 1) {
          return jsonResponse({ detail: "Temporary briefings outage" }, 503);
        }
      }
      return baseImpl(input, init);
    });

    render(<App />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Temporary briefings outage");
    expect(articleAttempts).toBe(1);

    await user.click(within(alert).getByRole("button", { name: "Retry" }));

    expect(
      await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles"),
    ).toBeInTheDocument();
    expect(articleAttempts).toBe(2);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
