import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  Activity,
  CheckCircle2,
  Clock,
  Cpu,
  Gauge,
  Play,
  Plus,
  Save,
  ShieldCheck,
  Sparkles,
  Target,
  Trash2,
  X,
  XCircle,
  Zap,
} from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import type {
  AddendumsResponse,
  AgentKey,
  GoalConfig,
  SystemStatusResponse,
  WorkflowRun,
} from "../types/api";
import { formatAgentName, formatDateTime } from "../utils/format";

export type DrawerTab = "goals" | "addendums" | "loops";

interface GoalsAndWorkflowsDrawerProps {
  open: boolean;
  initialTab?: DrawerTab;
  onClose: () => void;
  onDataMutated?: () => void;
}

const DRAWER_AGENT_LABELS: Record<AgentKey, string> = {
  news_scout: "News Scout",
  trusted_site_scout: "Trusted Site Scout",
  research_author: "Research Author",
  podcast_producer: "Podcast Producer",
  action_agent: "Action Agent",
  feedback_provider: "Feedback Provider",
};

function getDrawerAgentLabel(agentKey: string): string {
  const normalized = agentKey.trim().toLowerCase().replace(/[\s-]+/g, "_") as AgentKey;
  return DRAWER_AGENT_LABELS[normalized] ?? formatAgentName(agentKey);
}

const WORKFLOW_LIST: {
  key: AgentKey;
  label: string;
  desc: string;
  schedule: string;
  scheduleKind: "cron" | "event";
  runLabel?: string;
}[] = [
  {
    key: "news_scout",
    label: "News Scout",
    desc: "Runs daily per-goal-facet sweeps across trusted allowed_domains via Foundry web_search plus an open companion search (Foundry Routine every 5 min, 24h facet cooldown).",
    schedule: "Every 5 min • Foundry Routine • 1 due facet/run (*/5 * * * *)",
    scheduleKind: "cron",
  },
  {
    key: "research_author",
    label: "Research Author",
    desc: "Runs strictly offline (Storage + Foundry IQ Research KB only): clusters sweeps into developments, drafts FIFO briefs, and enforces deterministic citation validation.",
    schedule: "Every 5 min • Foundry Routine • offline cluster or 1 dev/run (*/5 * * * *)",
    scheduleKind: "cron",
  },
  {
    key: "trusted_site_scout",
    label: "Trusted Source Scout",
    desc: "Vets candidate domains from open companion search and trusted outbound links with Decision-1.1 quality checks (max 1 candidate/run, 24h cooldown) into allowed_domains.",
    schedule: "Every 5 min • Foundry Routine • max 1 candidate/run (*/5 * * * *)",
    scheduleKind: "cron",
  },
  {
    key: "podcast_producer",
    label: "Podcast Producer",
    desc: "Re-ranks the week's developments by novelty × breadth into the top 7, authors a citation-validated Trends to Watch segment, and narrates with rotating US → UK → AUS hosts.",
    schedule: "Weekly Sun 08:00 UTC • Foundry Routine (0 8 * * 0)",
    scheduleKind: "cron",
  },
  {
    key: "action_agent",
    label: "Action Agent",
    desc: "Runs strictly offline across the 3 Insurance personas to draft Decision-1.1 verified next steps and real Office artifacts (.pptx, .docx, .ics, .eml, Teams, SharePoint) from published stories and Trends to Watch.",
    schedule: "Every 5 min • outside-in-action-agent-routine (*/5 * * * *)",
    scheduleKind: "cron",
    runLabel: "Run Action Agent",
  },
  {
    key: "feedback_provider",
    label: "Feedback Provider",
    desc: "Validates & reconciles feedback addendums against core goals.",
    schedule: "Event-driven • On feedback submit",
    scheduleKind: "event",
  },
];

function formatAgeMinutes(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || !Number.isFinite(minutes)) {
    return "";
  }
  if (minutes < 1) {
    return "< 1m old";
  }
  if (minutes < 60) {
    return `${Math.round(minutes)}m old`;
  }
  const hours = minutes / 60;
  return `${hours.toFixed(1)}h old`;
}

function formatScheduleLabel(
  wf: (typeof WORKFLOW_LIST)[number],
  status: SystemStatusResponse | null,
): string {
  if (wf.scheduleKind === "event") {
    return wf.schedule;
  }
  const live = status?.schedules?.[wf.key];
  if (live && live.cron) {
    const label = live.label?.trim();
    if (label && label.length <= 56) {
      return label.includes(live.cron) ? label : `${label} (${live.cron})`;
    }
    return wf.schedule.includes(live.cron) ? wf.schedule : `${wf.schedule} (${live.cron})`;
  }
  return wf.schedule;
}

const AGENT_KEYS: AgentKey[] = [
  "news_scout",
  "trusted_site_scout",
  "research_author",
  "podcast_producer",
  "action_agent",
  "feedback_provider",
];

export function GoalsAndWorkflowsDrawer({
  open,
  initialTab = "goals",
  onClose,
  onDataMutated,
}: GoalsAndWorkflowsDrawerProps) {
  const [activeTab, setActiveTab] = useState<DrawerTab>(initialTab);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [goalConfig, setGoalConfig] = useState<GoalConfig | null>(null);
  const [ownerName, setOwnerName] = useState("");
  const [industryFocus, setIndustryFocus] = useState("");
  const [language, setLanguage] = useState("en");
  const [goals, setGoals] = useState<string[]>([]);
  const [newGoal, setNewGoal] = useState("");
  const [savingGoals, setSavingGoals] = useState(false);

  const [addendums, setAddendums] = useState<AddendumsResponse | null>(null);
  const [status, setStatus] = useState<SystemStatusResponse | null>(null);
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [runningWorkflow, setRunningWorkflow] = useState<AgentKey | null>(null);
  const [feedbackRunMessage, setFeedbackRunMessage] = useState(
    "Highlight quantitative underwriting and reinsurance trends in briefings.",
  );

  const loadDrawerData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [goalsRes, addendumsRes, statusRes, runsRes] = await Promise.all([
        apiClient.getGoals(),
        apiClient.getAddendums(),
        apiClient.getStatus(),
        apiClient.getWorkflowRuns(15),
      ]);
      setGoalConfig(goalsRes);
      setOwnerName(goalsRes.owner_name);
      setIndustryFocus(goalsRes.industry_focus);
      setLanguage(goalsRes.language);
      setGoals(goalsRes.goals);
      setAddendums(addendumsRes);
      setStatus(statusRes);
      setRuns(runsRes.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to load agent configuration.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    setActiveTab(initialTab);
    void loadDrawerData();
  }, [open, initialTab, loadDrawerData]);

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const handleSaveGoals = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleanedGoals = goals.map((g) => g.trim()).filter(Boolean);
    if (cleanedGoals.length === 0) {
      setError("Please include at least one owner goal.");
      return;
    }

    setSavingGoals(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiClient.updateGoals({
        owner_name: ownerName.trim() || undefined,
        industry_focus: industryFocus.trim() || undefined,
        goals: cleanedGoals,
        language: language.trim() || "en",
      });
      setGoalConfig(updated);
      setGoals(updated.goals);
      setNotice("Owner goals and preferred language saved for all agents.");
      onDataMutated?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to save owner goals.");
    } finally {
      setSavingGoals(false);
    }
  };

  const handleAddGoal = () => {
    const trimmed = newGoal.trim();
    if (!trimmed) return;
    setGoals((prev) => [...prev, trimmed]);
    setNewGoal("");
  };

  const handleRunWorkflow = async (workflow: AgentKey) => {
    if (runningWorkflow) return;
    if (workflow === "feedback_provider" && !feedbackRunMessage.trim()) {
      setError("Enter a feedback message before running the Feedback Provider workflow.");
      return;
    }
    setRunningWorkflow(workflow);
    setError(null);
    setNotice(null);
    try {
      const run = await apiClient.runWorkflow(
        workflow,
        workflow === "feedback_provider" ? { message: feedbackRunMessage.trim() } : undefined,
      );
      setNotice(
        `${getDrawerAgentLabel(workflow)} completed (${run.status})${run.summary ? ` — ${run.summary}` : ""}`,
      );
      await loadDrawerData();
      onDataMutated?.();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : `Unable to trigger ${getDrawerAgentLabel(workflow)}.`,
      );
    } finally {
      setRunningWorkflow(null);
    }
  };

  return (
    <div
      className="drawer-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        className="drawer-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="goals-drawer-title"
      >
        <div className="drawer-header">
          <h2 id="goals-drawer-title" className="drawer-title">
            Goals, Addendums &amp; Agent Loops
          </h2>
          <button
            type="button"
            className="btn-icon"
            aria-label="Close drawer"
            onClick={onClose}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="drawer-tabs" role="tablist" aria-label="Agent workspace sections">
          <button
            type="button"
            role="tab"
            className="depth-tab"
            aria-selected={activeTab === "goals"}
            onClick={() => setActiveTab("goals")}
          >
            <Target size={14} aria-hidden="true" />
            <span>Owner Goals</span>
          </button>
          <button
            type="button"
            role="tab"
            className="depth-tab"
            aria-selected={activeTab === "addendums"}
            onClick={() => setActiveTab("addendums")}
          >
            <ShieldCheck size={14} aria-hidden="true" />
            <span>Addendums</span>
          </button>
          <button
            type="button"
            role="tab"
            className="depth-tab"
            aria-selected={activeTab === "loops"}
            onClick={() => setActiveTab("loops")}
          >
            <Activity size={14} aria-hidden="true" />
            <span>Foundry &amp; Loops</span>
          </button>
        </div>

        <div className="drawer-body">
          <div aria-live="polite">
            {notice && <div className="live-notice">{notice}</div>}
            {error && <div className="live-notice live-notice-error">{error}</div>}
          </div>

          {loading && !goalConfig && <p className="site-desc">Loading agent configuration…</p>}

          {activeTab === "goals" && (
            <form onSubmit={handleSaveGoals} className="page-stack" style={{ gap: "1rem" }}>
              <div className="drawer-card">
                <h3 className="drawer-card-title">Owner Context &amp; Language</h3>
                <div className="form-field">
                  <label htmlFor="goal-owner-name" className="form-label">
                    Owner Name
                  </label>
                  <input
                    id="goal-owner-name"
                    type="text"
                    className="text-input"
                    value={ownerName}
                    onChange={(e) => setOwnerName(e.target.value)}
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="goal-industry" className="form-label">
                    Industry Focus
                  </label>
                  <input
                    id="goal-industry"
                    type="text"
                    className="text-input"
                    value={industryFocus}
                    onChange={(e) => setIndustryFocus(e.target.value)}
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="goal-language" className="form-label">
                    Preferred Language
                  </label>
                  <select
                    id="goal-language"
                    className="select-input"
                    value={language}
                    onChange={(e) => setLanguage(e.target.value)}
                  >
                    {!["en", "en-US", "es", "fr", "de", "sv", "ja"].includes(language) && language && (
                      <option value={language}>{language}</option>
                    )}
                    <option value="en">English (en)</option>
                    <option value="en-US">English — US (en-US)</option>
                    <option value="es">Spanish (es)</option>
                    <option value="fr">French (fr)</option>
                    <option value="de">German (de)</option>
                    <option value="sv">Swedish (sv)</option>
                    <option value="ja">Japanese (ja)</option>
                  </select>
                </div>
              </div>

              <div className="drawer-card">
                <h3 className="drawer-card-title">Shared Goals Accessed by All Agents</h3>
                {goals.map((goal, idx) => (
                  <div key={idx} className="goal-row">
                    <input
                      type="text"
                      className="text-input"
                      aria-label={`Goal ${idx + 1}`}
                      value={goal}
                      onChange={(e) =>
                        setGoals((prev) =>
                          prev.map((item, i) => (i === idx ? e.target.value : item)),
                        )
                      }
                    />
                    <button
                      type="button"
                      className="btn-icon"
                      aria-label={`Remove goal ${idx + 1}`}
                      onClick={() => setGoals((prev) => prev.filter((_, i) => i !== idx))}
                    >
                      <Trash2 size={14} aria-hidden="true" />
                    </button>
                  </div>
                ))}

                <div className="goal-row">
                  <input
                    type="text"
                    className="text-input"
                    placeholder="Add a new monitoring goal…"
                    aria-label="New owner goal"
                    value={newGoal}
                    onChange={(e) => setNewGoal(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        handleAddGoal();
                      }
                    }}
                  />
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={handleAddGoal}
                    disabled={!newGoal.trim()}
                  >
                    <Plus size={14} aria-hidden="true" />
                    <span>Add</span>
                  </button>
                </div>

                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span className="feedback-hint">
                    {goalConfig?.updated_at
                      ? `Updated ${formatDateTime(goalConfig.updated_at)}`
                      : ""}
                  </span>
                  <button type="submit" className="btn btn-primary" disabled={savingGoals}>
                    <Save size={14} aria-hidden="true" />
                    <span>{savingGoals ? "Saving…" : "Save Goals"}</span>
                  </button>
                </div>
              </div>
            </form>
          )}

          {activeTab === "addendums" && (
            <div className="page-stack" style={{ gap: "0.9rem" }}>
              <p className="site-desc">
                Live feedback-driven instruction addendums stored in Azure Storage and read by each
                agent on every loop without restarting.
              </p>

              {AGENT_KEYS.map((agentKey) => {
                const allRules = addendums?.agents?.[agentKey] ?? [];
                const activeRules = allRules.filter((rule) => rule.active !== false);
                return (
                  <div key={agentKey} className="drawer-card">
                    <h3 className="drawer-card-title">
                      <span>{getDrawerAgentLabel(agentKey)}</span>
                      <span className="badge badge-neutral">
                        {activeRules.length} active {activeRules.length === 1 ? "rule" : "rules"}
                      </span>
                    </h3>
                    {activeRules.length === 0 ? (
                      <p className="feedback-hint">
                        No active instruction addendums yet — running on core instructions.
                      </p>
                    ) : (
                      <ul className="addendum-list">
                        {activeRules.map((rule) => {
                          const isEvalTrend = rule.source === "eval_trend";
                          const trendRatio =
                            typeof rule.trigger_count === "number" &&
                            typeof rule.trigger_window === "number"
                              ? `${rule.trigger_count}/${rule.trigger_window}`
                              : null;
                          return (
                            <li key={rule.id} className="addendum-item">
                              <div className="addendum-item-head">
                                <span
                                  className={`badge ${
                                    isEvalTrend ? "badge-teal" : "badge-neutral"
                                  }`}
                                >
                                  {isEvalTrend && <Sparkles size={11} aria-hidden="true" />}
                                  <span>
                                    {isEvalTrend
                                      ? trendRatio
                                        ? `Eval Trend (${trendRatio})`
                                        : "Eval Trend"
                                      : "Owner Feedback"}
                                  </span>
                                </span>
                                <span className="feedback-hint">
                                  Added {formatDateTime(rule.created_at)}
                                </span>
                              </div>
                              <div className="addendum-rule-text">{rule.rule_text}</div>
                              {isEvalTrend && rule.rationale && (
                                <p className="addendum-rationale">{rule.rationale}</p>
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {activeTab === "loops" && (
            <div className="page-stack" style={{ gap: "1rem" }}>
              {status && (
                <div className="drawer-card">
                  <h3 className="drawer-card-title">
                    <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                      <Cpu size={15} aria-hidden="true" />
                      Microsoft Foundry &amp; IQ Status
                    </span>
                    <span className="badge badge-teal">{status.agent_mode}</span>
                  </h3>
                  <div className="status-grid">
                    <div className="status-kv">
                      <span className="status-k">Reasoning Model</span>
                      <span className="status-v mono">{status.models.gpt_deployment}</span>
                    </div>
                    <div className="status-kv">
                      <span className="status-k">Evaluator Model</span>
                      <span className="status-v mono">{status.models.decision_model_name}</span>
                    </div>
                    <div className="status-kv">
                      <span className="status-k">Web IQ (web_search)</span>
                      <span className="status-v mono">
                        {status.integrations.web_search ? (
                          <>
                            {status.integrations.web_search.active_allowed_domains_count}{" "}
                            allowed_domains · {status.integrations.web_search.reasoning_effort}{" "}
                            reasoning ·{" "}
                            {status.integrations.web_search.total_web_search_requests_7d} reqs (7d)
                          </>
                        ) : (
                          <>{status.counts.trusted_sites} allowed_domains</>
                        )}
                      </span>
                    </div>
                    <div className="status-kv">
                      <span className="status-k">Foundry IQ Research KB (Offline)</span>
                      <span className="status-v">
                        {status.integrations.foundry_iq?.status ??
                          status.foundry_iq_health.status}{" "}
                        • {status.integrations.research_knowledge_base}
                      </span>
                    </div>
                    <div className="status-kv">
                      <span className="status-k">Workflow Backend</span>
                      <span className="status-v">{status.workflow_backend}</span>
                    </div>
                    <div className="status-kv">
                      <span className="status-k">Storage Mode</span>
                      <span className="status-v">{status.storage_mode}</span>
                    </div>
                  </div>
                </div>
              )}

              {status?.system_health && (
                <div
                  className="drawer-card"
                  role="region"
                  aria-label="Systems Health and Stocks"
                >
                  <h3 className="drawer-card-title">
                    <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                      <Gauge size={15} aria-hidden="true" />
                      Systems Health &amp; Stocks
                    </span>
                    <span className="badge badge-neutral">
                      {status.system_health.active_trusted_sites} active ·{" "}
                      {status.system_health.paused_sites} paused sites
                    </span>
                  </h3>

                  <div className="status-grid">
                    <div className="status-kv">
                      <span className="status-k">Evidence Ledger</span>
                      <span className="status-v mono">
                        {status.system_health.evidence_count ?? status.counts.evidence ?? 0} records
                      </span>
                    </div>

                    <div className="status-kv">
                      <span className="status-k">Top-7 Podcast Stock</span>
                      <span className="status-v mono">
                        {status.system_health.top_story_stock_count} /{" "}
                        {status.system_health.top_story_stock_capacity}
                      </span>
                    </div>

                    <div className="status-kv">
                      <span className="status-k">Unprocessed Crawl Backlog</span>
                      <span className="status-v mono">
                        {status.system_health.unprocessed_crawl_items}
                        {status.system_health.oldest_unprocessed_age_minutes != null
                          ? ` (${formatAgeMinutes(
                              status.system_health.oldest_unprocessed_age_minutes,
                            )})`
                          : ""}
                      </span>
                    </div>

                    <div
                      className={`status-kv${
                        status.system_health.quarantined_crawl_items > 0
                          ? " status-kv-warn"
                          : ""
                      }`}
                    >
                      <span className="status-k">Quarantined Crawl Items</span>
                      <span className="status-v mono">
                        {status.system_health.quarantined_crawl_items}
                      </span>
                    </div>

                    <div className="status-kv">
                      <span className="status-k">Active Workflow Leases</span>
                      <span className="status-v">
                        {status.system_health.active_leases.length > 0
                          ? status.system_health.active_leases.map(getDrawerAgentLabel).join(", ")
                          : "None active"}
                      </span>
                    </div>

                    {(status.system_health.actions_draft_ready ??
                      status.counts.actions_draft_ready) !== undefined && (
                      <div className="status-kv">
                        <span className="status-k">Draft Actions Ready</span>
                        <span className="status-v mono">
                          {status.system_health.actions_draft_ready ??
                            status.counts.actions_draft_ready}
                        </span>
                      </div>
                    )}

                    {(status.system_health.actions_approved ?? status.counts.actions_approved) !==
                      undefined && (
                      <div className="status-kv">
                        <span className="status-k">Approved Actions</span>
                        <span className="status-v mono">
                          {status.system_health.actions_approved ?? status.counts.actions_approved}
                        </span>
                      </div>
                    )}

                    {(status.system_health.action_reviews_quarantined ??
                      status.counts.action_reviews_quarantined) !== undefined && (
                      <div
                        className={`status-kv${
                          (status.system_health.action_reviews_quarantined ??
                            status.counts.action_reviews_quarantined ??
                            0) > 0
                            ? " status-kv-warn"
                            : ""
                        }`}
                      >
                        <span className="status-k">Quarantined Reviews</span>
                        <span className="status-v mono">
                          {status.system_health.action_reviews_quarantined ??
                            status.counts.action_reviews_quarantined}
                        </span>
                      </div>
                    )}
                  </div>

                  <div className="dev-stock-block">
                    <span className="status-k">Development Stock</span>
                    <div className="dev-stock-chips" aria-label="Development Stock breakdown">
                      <span className="dev-stock-chip dev-stock-chip--pending mono">
                        {status.system_health.developments_pending ?? 0} pending
                      </span>
                      <span className="dev-stock-chip dev-stock-chip--drafted mono">
                        {status.system_health.developments_drafted ?? 0} drafted
                      </span>
                      <span
                        className={`dev-stock-chip mono${
                          (status.system_health.developments_quarantined ?? 0) > 0
                            ? " dev-stock-chip--quarantined"
                            : ""
                        }`}
                      >
                        {status.system_health.developments_quarantined ?? 0} quarantined
                      </span>
                      <span className="dev-stock-chip dev-stock-chip--sweeps mono">
                        {status.system_health.unclustered_sweeps ?? 0} unclustered sweeps
                      </span>
                    </div>
                  </div>

                  {status.system_health.eval_trends.length > 0 && (
                    <div className="health-trends-block">
                      <span className="status-k">Per-Agent Eval Pass Rate &amp; Trend Progress</span>
                      <ul className="health-trends-list">
                        {status.system_health.eval_trends.map((trend) => {
                          const topTheme = trend.top_themes[0];
                          const passPct = Math.round(trend.pass_rate * 100);
                          return (
                            <li key={trend.agent_name} className="health-trend-row">
                              <div className="health-trend-head">
                                <strong>{getDrawerAgentLabel(trend.agent_name)}</strong>
                                <span className="mono health-trend-pass">
                                  {trend.window_runs > 0
                                    ? `${passPct}% pass (${trend.window_runs}/${trend.window_size})`
                                    : `0/${trend.window_size} runs`}
                                </span>
                              </div>
                              <div className="health-trend-meta">
                                {topTheme ? (
                                  <span className="mono">
                                    Top theme: {topTheme.theme.replace(/_/g, " ")}{" "}
                                    {topTheme.count}/{topTheme.window_size} (trigger{" "}
                                    {topTheme.threshold})
                                  </span>
                                ) : (
                                  <span>No recurring failure themes in window</span>
                                )}
                                {trend.auto_refinements_count > 0 && (
                                  <span className="badge badge-teal">
                                    {trend.auto_refinements_count} auto-refined
                                  </span>
                                )}
                              </div>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              <div className="drawer-card">
                <h3 className="drawer-card-title">Run Agent Workflows On Demand</h3>
                {WORKFLOW_LIST.map((wf) => (
                  <div key={wf.key} className="workflow-run-row workflow-trigger-row">
                    <div className="workflow-trigger-top">
                      <strong className="workflow-trigger-title">{wf.label}</strong>
                      <div className="workflow-trigger-controls">
                        <span
                          className={`badge workflow-schedule-badge ${
                            wf.scheduleKind === "cron" ? "badge-cobalt" : "badge-neutral"
                          }`}
                          title={status?.schedules?.[wf.key]?.label ?? wf.schedule}
                        >
                          {wf.scheduleKind === "cron" ? (
                            <Clock size={11} aria-hidden="true" />
                          ) : (
                            <Zap size={11} aria-hidden="true" />
                          )}
                          <span>{formatScheduleLabel(wf, status)}</span>
                        </span>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={runningWorkflow !== null}
                          onClick={() => void handleRunWorkflow(wf.key)}
                        >
                          <Play size={13} aria-hidden="true" />
                          <span>
                            {runningWorkflow === wf.key ? "Running…" : (wf.runLabel ?? "Run")}
                          </span>
                        </button>
                      </div>
                    </div>
                    <div className="feedback-hint">{wf.desc}</div>
                    {wf.key === "feedback_provider" && (
                      <input
                        type="text"
                        className="text-input"
                        style={{ marginTop: "0.35rem" }}
                        aria-label="Feedback Provider test message"
                        value={feedbackRunMessage}
                        onChange={(e) => setFeedbackRunMessage(e.target.value)}
                      />
                    )}
                  </div>
                ))}
              </div>

              <div className="drawer-card">
                <h3 className="drawer-card-title">Recent Decision-1.1 Evaluator Runs</h3>
                {runs.length === 0 ? (
                  <p className="feedback-hint">No workflow runs recorded yet.</p>
                ) : (
                  runs.slice(0, 10).map((run) => (
                    <div key={run.id} className="workflow-run-row">
                      <div style={{ flex: "1 1 220px" }}>
                        <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", flexWrap: "wrap" }}>
                          <strong style={{ fontSize: "0.86rem" }}>
                            {getDrawerAgentLabel(run.workflow)}
                          </strong>
                          <span
                            className={`badge ${
                              run.status === "succeeded"
                                ? "badge-success"
                                : run.status === "needs_review"
                                  ? "badge-amber"
                                  : "badge-danger"
                            }`}
                          >
                            {run.status === "succeeded" ? (
                              <CheckCircle2 size={11} aria-hidden="true" />
                            ) : (
                              <XCircle size={11} aria-hidden="true" />
                            )}
                            {run.status}
                          </span>
                          {run.evaluation && (
                            <span className="badge badge-neutral">
                              {run.evaluation.model} • {run.revisions} rev
                            </span>
                          )}
                        </div>
                        {run.summary && <div className="feedback-hint">{run.summary}</div>}
                        <div className="feedback-hint">{formatDateTime(run.completed_at)}</div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
