import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  Activity,
  CheckCircle2,
  Clock,
  Cpu,
  Play,
  Plus,
  Save,
  ShieldCheck,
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

const WORKFLOW_LIST: {
  key: AgentKey;
  label: string;
  desc: string;
  schedule: string;
  scheduleKind: "cron" | "event";
}[] = [
  {
    key: "news_scout",
    label: "News Scout",
    desc: "Crawls trusted Web IQ sites for new content since last visit.",
    schedule: "Scheduled • Daily 06:00 UTC",
    scheduleKind: "cron",
  },
  {
    key: "research_author",
    label: "Research Author",
    desc: "Writes 2-sentence / 2-paragraph / 2-page briefs via Foundry IQ.",
    schedule: "Scheduled • Daily 06:30 UTC",
    scheduleKind: "cron",
  },
  {
    key: "trusted_site_scout",
    label: "Trusted Site Scout",
    desc: "Evaluates outbound links for relevance, anti-AI-slop, and originality.",
    schedule: "Scheduled • Weekly Mon 07:00 UTC",
    scheduleKind: "cron",
  },
  {
    key: "podcast_producer",
    label: "Podcast Producer",
    desc: "Drains the 7-day Top-Story Stock into a narrated weekly podcast with rotating US → UK → AUS hosts.",
    schedule: "Scheduled • Weekly Sun 08:00 UTC",
    scheduleKind: "cron",
  },
  {
    key: "feedback_provider",
    label: "Feedback Provider",
    desc: "Validates & reconciles feedback addendums against core goals.",
    schedule: "Event-driven • On feedback submit",
    scheduleKind: "event",
  },
];

const AGENT_KEYS: AgentKey[] = [
  "news_scout",
  "trusted_site_scout",
  "research_author",
  "podcast_producer",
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
        `${formatAgentName(workflow)} completed (${run.status})${run.summary ? ` — ${run.summary}` : ""}`,
      );
      await loadDrawerData();
      onDataMutated?.();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : `Unable to trigger ${formatAgentName(workflow)}.`,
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
                const rules = addendums?.agents?.[agentKey] ?? [];
                return (
                  <div key={agentKey} className="drawer-card">
                    <h3 className="drawer-card-title">
                      <span>{formatAgentName(agentKey)}</span>
                      <span className="badge badge-neutral">
                        {rules.length} active {rules.length === 1 ? "rule" : "rules"}
                      </span>
                    </h3>
                    {rules.length === 0 ? (
                      <p className="feedback-hint">
                        No feedback addendums yet — running on core instructions.
                      </p>
                    ) : (
                      <ul className="addendum-list">
                        {rules.map((rule) => (
                          <li key={rule.id}>
                            <div>{rule.rule_text}</div>
                            <span className="feedback-hint">
                              Added {formatDateTime(rule.created_at)}
                            </span>
                          </li>
                        ))}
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
                      <span className="status-k">Foundry IQ</span>
                      <span className="status-v">
                        {status.foundry_iq_health.status} • {status.integrations.research_knowledge_base}
                      </span>
                    </div>
                    <div className="status-kv">
                      <span className="status-k">Web IQ Source</span>
                      <span className="status-v mono">
                        {status.integrations.web_iq_knowledge_source}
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
                        >
                          {wf.scheduleKind === "cron" ? (
                            <Clock size={11} aria-hidden="true" />
                          ) : (
                            <Zap size={11} aria-hidden="true" />
                          )}
                          <span>{wf.schedule}</span>
                        </span>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={runningWorkflow !== null}
                          onClick={() => void handleRunWorkflow(wf.key)}
                        >
                          <Play size={13} aria-hidden="true" />
                          <span>{runningWorkflow === wf.key ? "Running…" : "Run"}</span>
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
                            {formatAgentName(run.workflow)}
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
