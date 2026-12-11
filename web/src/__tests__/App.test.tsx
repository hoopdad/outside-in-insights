import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type {
  ArticlesResponse,
  FeedbackRecord,
  NotificationActionResponse,
  ResearchArticle,
  SiteMutationResponse,
  SitesResponse,
  SystemStatusResponse,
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
    web_iq_knowledge_source: "outside-in-web-iq",
    research_knowledge_base: "outside-in-research-kb",
    hosted_agents: {},
  },
  foundry_iq_health: {
    status: "stub",
    configured: false,
    detail: "Local deterministic mode",
  },
  counts: {
    articles: 3,
    trusted_sites: 2,
    suggested_sites: 1,
    excluded_sites: 1,
    unreachable_alerts: 1,
    feedback_items: 0,
    workflow_runs: 1,
  },
};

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
      mode: "local",
      knowledge_source: "outside-in-web-iq",
      allowed_domains: ["www.insurancejournal.com"],
      blocked_domains: ["content-farm.example.com"],
      last_synced_at: "2026-12-10T09:00:00Z",
      detail: "Synced with Web IQ",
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
  let unreachableState: typeof UNREACHABLE_ALERT[];
  let emptyArticlesMode: boolean;
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.dataset.theme = "light";
    document.documentElement.dataset.textSize = "standard";
    document.documentElement.dataset.motion = "standard";
    document.documentElement.dataset.headlineFont = "editorial";

    sitesState = makeInitialSites();
    unreachableState = [UNREACHABLE_ALERT];
    emptyArticlesMode = false;

    fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.startsWith("/api/status")) {
        return jsonResponse(BASE_STATUS);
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
        return jsonResponse({
          agents: {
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
              },
            ],
            feedback_provider: [],
          },
        });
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
    expect(within(drawer).getByText("Scheduled • Daily 06:00 UTC")).toBeInTheDocument();
    expect(within(drawer).getByText("Scheduled • Daily 06:30 UTC")).toBeInTheDocument();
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

  it("navigates to Trusted Sites and supports Include in Web IQ and Exclude actions", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles");
    await user.click(screen.getByRole("button", { name: /Trusted Sites/ }));

    expect(await screen.findByText("Artemis ILS & Cat Bonds")).toBeInTheDocument();
    expect(screen.getByText("Goal Relevance 93%")).toBeInTheDocument();
    expect(screen.getByText("Low AI-Slop Risk")).toBeInTheDocument();
    expect(screen.getByText("Original Content Verified")).toBeInTheDocument();
    expect(screen.getByText(/Discovered via link from/)).toBeInTheDocument();

    // Include suggested site in Web IQ
    await user.click(screen.getByRole("button", { name: "Include in Web IQ" }));
    expect(
      await screen.findByText("Artemis ILS & Cat Bonds has been included in Web IQ (Web IQ synced)."),
    ).toBeInTheDocument();

    // Exclude active site from Web IQ
    const activeSection = screen.getByRole("region", { name: /Active Trusted Sites/i });
    const excludeButtons = within(activeSection).getAllByRole("button", { name: "Exclude" });
    await user.click(excludeButtons[0]);
    expect(
      await screen.findByText(/has been excluded from Web IQ/),
    ).toBeInTheDocument();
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

    await user.click(within(drawer).getByRole("tab", { name: /Foundry & Loops/i }));
    expect(within(drawer).getByText("gpt-6.2-sol")).toBeInTheDocument();
    expect(within(drawer).getByText("Microsoft-Decision-1.1")).toBeInTheDocument();
    expect(within(drawer).getByText("Scheduled • Daily 06:00 UTC")).toBeInTheDocument();
    expect(within(drawer).getByText("Scheduled • Daily 06:30 UTC")).toBeInTheDocument();
    expect(within(drawer).getByText("Scheduled • Weekly Mon 07:00 UTC")).toBeInTheDocument();
    expect(within(drawer).getByText("Event-driven • On feedback submit")).toBeInTheDocument();

    const runButtons = within(drawer).getAllByRole("button", { name: "Run" });
    await user.click(runButtons[0]);
    expect(
      await within(drawer).findByText(/News Scout completed \(succeeded\)/),
    ).toBeInTheDocument();
  });
});
