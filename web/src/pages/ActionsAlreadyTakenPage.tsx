import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import {
  AlertTriangle,
  Briefcase,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  Filter,
  LayoutGrid,
  ListChecks,
  Newspaper,
  Play,
  RefreshCw,
  RotateCcw,
  Sparkles,
  TrendingUp,
  Users,
  X,
} from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import { ActionCard } from "../components/ActionCard";
import { FeedbackCard } from "../components/FeedbackCard";
import {
  M365WorkspaceViewer,
  type M365AppTab,
} from "../components/M365WorkspaceViewer";
import type {
  ActionItem,
  ActionReviewRecord,
  ActionReviewTriggerRequest,
  ActionsListResponse,
  ActionSourceType,
  ActionStatus,
  ActionType,
  PersonaId,
  PersonaProfile,
  PersonaSummary,
  PersonaWorkspace,
} from "../types/api";
import { formatDateTime } from "../utils/format";

export interface ActionsFilterTarget {
  personaId?: PersonaId;
  sourceType?: ActionSourceType;
  sourceId?: string;
  sourceTitle?: string;
}

export interface ActionsAlreadyTakenPageProps {
  refreshToken: number;
  initialTarget?: ActionsFilterTarget | null;
  onClearInitialTarget?: () => void;
  onPendingCountChange?: (count: number) => void;
  onDataMutated?: () => void;
  onOpenArticle?: (articleId: string) => void;
  onOpenPodcast?: () => void;
}

type ActionsSubTab = "queue" | "workspace";
type StatusFilter = "all" | ActionStatus;
type SourceTypeFilter = "all" | ActionSourceType;
type ReviewingMode = "single" | "all" | null;

interface StatusNotice {
  message: string;
  viewWorkspaceAction?: ActionItem;
}

interface ActiveSourceFilter {
  sourceType?: ActionSourceType;
  sourceId: string;
  sourceTitle?: string;
}

const DEFAULT_PERSONA_ID: PersonaId = "commercial_ae";

const PERSONA_ORDER: PersonaId[] = [
  "commercial_ae",
  "chief_risk_actuary",
  "regulatory_counsel",
];

function buildTargetKey(target: ActionsFilterTarget | null | undefined): string {
  if (!target) return "";
  return [
    target.personaId ?? "",
    target.sourceType ?? "",
    target.sourceId ?? "",
    target.sourceTitle ?? "",
  ].join("|");
}

const STATUS_SORT_ORDER: Record<ActionStatus, number> = {
  draft_ready: 0,
  approved: 1,
  dismissed: 2,
};

function getM365AppTabForAction(actionType: ActionType): M365AppTab {
  switch (actionType) {
    case "email_draft":
      return "outlook";
    case "teams_message":
      return "teams";
    case "calendar_invite":
      return "calendar";
    case "pitch_deck":
    case "proposal_doc":
    case "sharepoint_brief":
      return "sharepoint";
  }
}

function getM365AppLabel(tab: M365AppTab): string {
  switch (tab) {
    case "outlook":
      return "Outlook Mail";
    case "teams":
      return "Teams Chat";
    case "calendar":
      return "Outlook Calendar";
    case "sharepoint":
      return "SharePoint";
    default:
      return "Simulated M365 Apps";
  }
}

function getSourceTypeLabel(sourceType?: ActionSourceType): string {
  if (sourceType === "weekly_trend") return "Weekly Trend";
  if (sourceType === "article") return "News Story";
  return "Source Item";
}

function extractErrorDetail(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.detail;
  if (err instanceof Error && err.message.trim()) return err.message;
  return fallback;
}

function LiveSpinner({ size = 14 }: { size?: number }) {
  const reducedMotion =
    typeof document !== "undefined" &&
    document.documentElement.dataset.motion === "reduced";

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.4"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="9" opacity="0.25" />
      <path d="M21 12a9 9 0 0 0-9-9">
        {!reducedMotion && (
          <animateTransform
            attributeName="transform"
            type="rotate"
            from="0 12 12"
            to="360 12 12"
            dur="0.85s"
            repeatCount="indefinite"
          />
        )}
      </path>
    </svg>
  );
}

export function ActionsAlreadyTakenPage({
  refreshToken,
  initialTarget = null,
  onClearInitialTarget,
  onPendingCountChange,
  onDataMutated,
  onOpenArticle,
  onOpenPodcast,
}: ActionsAlreadyTakenPageProps) {
  const uid = useId();
  const demoContextPanelId = `${uid}-demo-context`;
  const queueTabId = `${uid}-tab-queue`;
  const queuePanelId = `${uid}-panel-queue`;
  const workspaceTabId = `${uid}-tab-workspace`;
  const workspacePanelId = `${uid}-panel-workspace`;
  const noActionPanelId = `${uid}-no-action-panel`;

  const [personas, setPersonas] = useState<PersonaSummary[]>([]);
  const [activePersonaId, setActivePersonaId] = useState<PersonaId>(
    initialTarget?.personaId ?? DEFAULT_PERSONA_ID,
  );
  const [sourceFilter, setSourceFilter] = useState<ActiveSourceFilter | null>(
    initialTarget?.sourceId
      ? {
          sourceType: initialTarget.sourceType,
          sourceId: initialTarget.sourceId,
          sourceTitle: initialTarget.sourceTitle,
        }
      : null,
  );
  const [sourceCountsByPersona, setSourceCountsByPersona] = useState<Record<
    PersonaId,
    number
  > | null>(null);

  const [actions, setActions] = useState<ActionItem[]>([]);
  const [reviews, setReviews] = useState<ActionReviewRecord[]>([]);
  const [workspace, setWorkspace] = useState<PersonaWorkspace | null>(null);

  const [activeSubTab, setActiveSubTab] = useState<ActionsSubTab>("queue");
  const [workspaceAppTab, setWorkspaceAppTab] = useState<M365AppTab>("outlook");
  const [highlightedActionId, setHighlightedActionId] = useState<string | null>(null);
  const [workspaceFocusSeq, setWorkspaceFocusSeq] = useState(0);

  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [sourceTypeFilter, setSourceTypeFilter] = useState<SourceTypeFilter>("all");
  const [demoContextOpen, setDemoContextOpen] = useState(false);
  const [noActionOpen, setNoActionOpen] = useState(false);

  const [initialLoading, setInitialLoading] = useState(true);
  const [personaLoading, setPersonaLoading] = useState(false);
  const [reviewingMode, setReviewingMode] = useState<ReviewingMode>(null);
  const [resettingWorkspace, setResettingWorkspace] = useState(false);
  const [busyActionId, setBusyActionId] = useState<string | null>(null);
  const [requeuingReviewId, setRequeuingReviewId] = useState<string | null>(null);

  const [statusNotice, setStatusNotice] = useState<StatusNotice | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadSeqRef = useRef(0);
  const mountedRef = useRef(true);
  const pendingAutoSelectSourceRef = useRef<string | null>(
    initialTarget?.sourceId && !initialTarget.personaId ? initialTarget.sourceId : null,
  );
  const lastAppliedTargetKeyRef = useRef<string>(buildTargetKey(initialTarget));
  const personaTabRefs = useRef<Partial<Record<PersonaId, HTMLButtonElement | null>>>({});
  const subTabRefs = useRef<Partial<Record<ActionsSubTab, HTMLButtonElement | null>>>({});

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const nextKey = buildTargetKey(initialTarget);
    if (nextKey === lastAppliedTargetKeyRef.current) {
      return;
    }
    lastAppliedTargetKeyRef.current = nextKey;

    if (initialTarget?.personaId) {
      setActivePersonaId(initialTarget.personaId);
    }
    if (initialTarget?.sourceId) {
      pendingAutoSelectSourceRef.current = initialTarget.personaId
        ? null
        : initialTarget.sourceId;
      setSourceCountsByPersona(null);
      setSourceFilter({
        sourceType: initialTarget.sourceType,
        sourceId: initialTarget.sourceId,
        sourceTitle: initialTarget.sourceTitle,
      });
      setActiveSubTab("queue");
      setStatusFilter("all");
      setSourceTypeFilter("all");
    } else if (initialTarget === null) {
      pendingAutoSelectSourceRef.current = null;
      setSourceCountsByPersona(null);
      setSourceFilter(null);
    }
  }, [
    initialTarget,
    initialTarget?.personaId,
    initialTarget?.sourceId,
    initialTarget?.sourceType,
    initialTarget?.sourceTitle,
  ]);

  const reportPendingCount = useCallback(
    (items: PersonaSummary[]) => {
      const totalDraftReady = items.reduce(
        (sum, entry) => sum + Math.max(0, entry.draft_ready_count ?? 0),
        0,
      );
      onPendingCountChange?.(totalDraftReady);
    },
    [onPendingCountChange],
  );

  const refreshPersonasOnly = useCallback(async () => {
    try {
      const res = await apiClient.getPersonas();
      if (!mountedRef.current) return;
      setPersonas(res.items);
      reportPendingCount(res.items);
    } catch {
      // Non-blocking: local counts remain intact until next full reload
    }
  }, [reportPendingCount]);

  const loadPageData = useCallback(
    async (
      personaId: PersonaId,
      activeFilter: ActiveSourceFilter | null,
      options?: { isInitial?: boolean },
    ) => {
      const seq = ++loadSeqRef.current;
      if (options?.isInitial) {
        setInitialLoading(true);
      } else {
        setPersonaLoading(true);
      }
      setError(null);

      const sourceActionsPromise: Promise<ActionsListResponse | null> = activeFilter?.sourceId
        ? apiClient.getActions({
            ...(activeFilter.sourceType ? { sourceType: activeFilter.sourceType } : {}),
            sourceId: activeFilter.sourceId,
          })
        : Promise.resolve(null);

      const [personasResult, actionsResult, workspaceResult, sourceActionsResult] =
        await Promise.allSettled([
          apiClient.getPersonas(),
          apiClient.getActions({
            personaId,
            ...(activeFilter?.sourceType ? { sourceType: activeFilter.sourceType } : {}),
            ...(activeFilter?.sourceId ? { sourceId: activeFilter.sourceId } : {}),
          }),
          apiClient.getPersonaWorkspace(personaId),
          sourceActionsPromise,
        ]);

      if (!mountedRef.current || seq !== loadSeqRef.current) {
        return;
      }

      if (!activeFilter?.sourceId) {
        setSourceCountsByPersona(null);
      } else if (
        sourceActionsResult.status === "fulfilled" &&
        sourceActionsResult.value !== null
      ) {
        const sourceItems = sourceActionsResult.value.items;
        const nextSourceCounts: Record<PersonaId, number> = {
          commercial_ae: 0,
          chief_risk_actuary: 0,
          regulatory_counsel: 0,
        };
        const activeNonDismissedCounts: Record<PersonaId, number> = {
          commercial_ae: 0,
          chief_risk_actuary: 0,
          regulatory_counsel: 0,
        };
        for (const item of sourceItems) {
          nextSourceCounts[item.persona_id] = (nextSourceCounts[item.persona_id] ?? 0) + 1;
          if (item.status !== "dismissed") {
            activeNonDismissedCounts[item.persona_id] =
              (activeNonDismissedCounts[item.persona_id] ?? 0) + 1;
          }
        }
        setSourceCountsByPersona(nextSourceCounts);

        if (pendingAutoSelectSourceRef.current === activeFilter.sourceId) {
          pendingAutoSelectSourceRef.current = null;
          const orderedPersonaIds: PersonaId[] =
            personasResult.status === "fulfilled" && personasResult.value.items.length > 0
              ? personasResult.value.items.map((entry) => entry.profile.id)
              : PERSONA_ORDER;

          const currentTotal = nextSourceCounts[personaId] ?? 0;
          const currentActive = activeNonDismissedCounts[personaId] ?? 0;
          const firstActivePersona = orderedPersonaIds.find(
            (pid) => (activeNonDismissedCounts[pid] ?? 0) > 0,
          );
          const firstAnyPersona =
            firstActivePersona ??
            orderedPersonaIds.find((pid) => (nextSourceCounts[pid] ?? 0) > 0) ??
            sourceItems[0]?.persona_id;

          const targetPersona =
            currentTotal === 0
              ? firstAnyPersona
              : currentActive === 0
                ? firstActivePersona
                : undefined;

          if (targetPersona && targetPersona !== personaId) {
            if (personasResult.status === "fulfilled") {
              setPersonas(personasResult.value.items);
              reportPendingCount(personasResult.value.items);
              setInitialLoading(false);
            }
            setPersonaLoading(true);
            setActivePersonaId(targetPersona);
            return;
          }
        }
      } else {
        setSourceCountsByPersona(null);
        if (pendingAutoSelectSourceRef.current === activeFilter.sourceId) {
          pendingAutoSelectSourceRef.current = null;
        }
      }

      const errors: string[] = [];

      if (personasResult.status === "fulfilled") {
        setPersonas(personasResult.value.items);
        reportPendingCount(personasResult.value.items);
      } else {
        errors.push(
          extractErrorDetail(personasResult.reason, "Unable to load persona profiles."),
        );
      }

      if (actionsResult.status === "fulfilled") {
        setActions(actionsResult.value.items);
        setReviews(actionsResult.value.reviews ?? []);
      } else {
        errors.push(
          extractErrorDetail(actionsResult.reason, "Unable to load persona action queue."),
        );
      }

      if (workspaceResult.status === "fulfilled") {
        setWorkspace(workspaceResult.value);
      } else {
        errors.push(
          extractErrorDetail(
            workspaceResult.reason,
            "Unable to load simulated M365 workspace.",
          ),
        );
      }

      if (errors.length > 0) {
        setError(errors.join(" • "));
      }

      setInitialLoading(false);
      setPersonaLoading(false);
    },
    [reportPendingCount],
  );

  const hasLoadedOnceRef = useRef(false);
  useEffect(() => {
    const isInitial = !hasLoadedOnceRef.current;
    hasLoadedOnceRef.current = true;
    void loadPageData(activePersonaId, sourceFilter, { isInitial });
  }, [activePersonaId, sourceFilter, refreshToken, loadPageData]);

  const activePersonaSummary = useMemo(
    () => personas.find((entry) => entry.profile.id === activePersonaId) ?? personas[0] ?? null,
    [personas, activePersonaId],
  );

  const activePersona: PersonaProfile | null =
    activePersonaSummary?.profile ?? workspace?.profile ?? null;

  const totalPendingAcrossPersonas = useMemo(
    () =>
      personas.reduce((sum, entry) => sum + Math.max(0, entry.draft_ready_count ?? 0), 0),
    [personas],
  );

  const totalApprovedAcrossPersonas = useMemo(
    () => personas.reduce((sum, entry) => sum + Math.max(0, entry.approved_count ?? 0), 0),
    [personas],
  );

  const personaActions = useMemo(
    () => actions.filter((item) => item.persona_id === activePersonaId),
    [actions, activePersonaId],
  );

  const statusCounts = useMemo(() => {
    const scopedBySource =
      sourceTypeFilter === "all"
        ? personaActions
        : personaActions.filter((item) => item.source_type === sourceTypeFilter);

    let draft_ready = 0;
    let approved = 0;
    let dismissed = 0;
    for (const item of scopedBySource) {
      if (item.status === "draft_ready") draft_ready += 1;
      else if (item.status === "approved") approved += 1;
      else if (item.status === "dismissed") dismissed += 1;
    }
    return {
      all: scopedBySource.length,
      draft_ready,
      approved,
      dismissed,
    };
  }, [personaActions, sourceTypeFilter]);

  const sourceCounts = useMemo(() => {
    const scopedByStatus =
      statusFilter === "all"
        ? personaActions
        : personaActions.filter((item) => item.status === statusFilter);

    let article = 0;
    let weekly_trend = 0;
    for (const item of scopedByStatus) {
      if (item.source_type === "article") article += 1;
      else if (item.source_type === "weekly_trend") weekly_trend += 1;
    }
    return {
      all: scopedByStatus.length,
      article,
      weekly_trend,
    };
  }, [personaActions, statusFilter]);

  const filteredActions = useMemo(() => {
    return personaActions
      .filter((item) => {
        if (statusFilter !== "all" && item.status !== statusFilter) return false;
        if (sourceTypeFilter !== "all" && item.source_type !== sourceTypeFilter) return false;
        return true;
      })
      .sort((a, b) => {
        const statusDiff = STATUS_SORT_ORDER[a.status] - STATUS_SORT_ORDER[b.status];
        if (statusDiff !== 0) return statusDiff;
        const aTime = new Date(a.updated_at || a.created_at).getTime();
        const bTime = new Date(b.updated_at || b.created_at).getTime();
        return bTime - aTime;
      });
  }, [personaActions, statusFilter, sourceTypeFilter]);

  const scopedReviews = useMemo(() => {
    return reviews
      .filter((review) => {
        if (review.persona_id !== activePersonaId) return false;
        if (sourceFilter?.sourceId && review.source_id !== sourceFilter.sourceId) return false;
        if (sourceTypeFilter !== "all" && review.source_type !== sourceTypeFilter) return false;
        return true;
      })
      .sort(
        (a, b) =>
          new Date(b.updated_at || b.created_at).getTime() -
          new Date(a.updated_at || a.created_at).getTime(),
      );
  }, [reviews, activePersonaId, sourceFilter, sourceTypeFilter]);

  const noActionReviews = useMemo(
    () => scopedReviews.filter((review) => review.status === "no_action_needed"),
    [scopedReviews],
  );

  const quarantinedReviews = useMemo(
    () => scopedReviews.filter((review) => review.status === "quarantined"),
    [scopedReviews],
  );

  const resolvedSourceFilterTitle = useMemo(() => {
    if (!sourceFilter) return null;
    if (sourceFilter.sourceTitle?.trim()) return sourceFilter.sourceTitle.trim();
    const matchedAction = actions.find((item) => item.source_id === sourceFilter.sourceId);
    if (matchedAction?.source_title) return matchedAction.source_title;
    const matchedReview = reviews.find((item) => item.source_id === sourceFilter.sourceId);
    if (matchedReview?.source_title) return matchedReview.source_title;
    return sourceFilter.sourceId;
  }, [sourceFilter, actions, reviews]);

  const workspaceItemCount = useMemo(() => {
    if (workspace && workspace.persona_id === activePersonaId) {
      const emailCount = (workspace.outlook_emails ?? workspace.emails ?? []).length;
      const teamsCount = workspace.teams_channels.reduce(
        (sum, ch) => sum + ch.messages.length,
        0,
      );
      return (
        emailCount +
        teamsCount +
        workspace.calendar_events.length +
        workspace.sharepoint_items.length
      );
    }
    const counts = activePersonaSummary?.workspace_counts;
    if (!counts) return 0;
    return (
      counts.emails +
      counts.teams_messages +
      counts.calendar_events +
      counts.sharepoint_items
    );
  }, [workspace, activePersonaId, activePersonaSummary]);

  const handleSelectPersona = (nextPersonaId: PersonaId) => {
    if (nextPersonaId === activePersonaId) return;
    pendingAutoSelectSourceRef.current = null;
    setActivePersonaId(nextPersonaId);
    setHighlightedActionId(null);
    setStatusNotice(null);
  };

  const handlePersonaKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) => {
    if (personas.length <= 1) return;
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") {
      nextIndex = (index + 1) % personas.length;
    } else if (event.key === "ArrowLeft") {
      nextIndex = (index - 1 + personas.length) % personas.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = personas.length - 1;
    }
    if (nextIndex !== null) {
      event.preventDefault();
      const targetId = personas[nextIndex].profile.id;
      handleSelectPersona(targetId);
      personaTabRefs.current[targetId]?.focus();
    }
  };

  const handleSubTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    const order: ActionsSubTab[] = ["queue", "workspace"];
    const currentIndex = order.indexOf(activeSubTab);
    let nextTab: ActionsSubTab | null = null;
    if (event.key === "ArrowRight") {
      nextTab = order[(currentIndex + 1) % order.length];
    } else if (event.key === "ArrowLeft") {
      nextTab = order[(currentIndex - 1 + order.length) % order.length];
    } else if (event.key === "Home") {
      nextTab = order[0];
    } else if (event.key === "End") {
      nextTab = order[order.length - 1];
    }
    if (nextTab) {
      event.preventDefault();
      setActiveSubTab(nextTab);
      subTabRefs.current[nextTab]?.focus();
    }
  };

  const handleClearSourceFilter = () => {
    pendingAutoSelectSourceRef.current = null;
    setSourceCountsByPersona(null);
    setSourceFilter(null);
    onClearInitialTarget?.();
  };

  const handleTriggerReview = async (mode: "single" | "all") => {
    if (reviewingMode !== null || resettingWorkspace) return;
    setReviewingMode(mode);
    setError(null);
    setStatusNotice(null);

    const requestPayload: ActionReviewTriggerRequest = {
      persona_id: mode === "all" ? "all" : activePersonaId,
      force: true,
      max_items: mode === "all" ? 3 : 1,
      ...(sourceFilter
        ? {
            ...(sourceFilter.sourceType ? { source_type: sourceFilter.sourceType } : {}),
            source_id: sourceFilter.sourceId,
          }
        : {}),
    };

    try {
      const run = await apiClient.triggerActionReview(requestPayload);
      const artifactNote =
        run.artifacts_created > 0
          ? ` · ${run.artifacts_created} ${
              run.artifacts_created === 1 ? "artifact" : "artifacts"
            } prepared`
          : "";
      const summarySuffix = run.summary ? ` — ${run.summary}` : "";
      const scopeLabel =
        mode === "all"
          ? "All 3 Personas"
          : activePersona?.name ?? "Active Persona";

      setStatusNotice({
        message: `Action Agent review for ${scopeLabel} finished (${run.status})${artifactNote}${summarySuffix}`,
      });
      await loadPageData(activePersonaId, sourceFilter);
      onDataMutated?.();
    } catch (err) {
      setError(
        extractErrorDetail(
          err,
          "Unable to run Persona Action Agent review right now.",
        ),
      );
    } finally {
      if (mountedRef.current) {
        setReviewingMode(null);
      }
    }
  };

  const handleResetWorkspace = async () => {
    if (resettingWorkspace || reviewingMode !== null) return;
    setResettingWorkspace(true);
    setError(null);
    setStatusNotice(null);

    try {
      const res = await apiClient.resetPersonaWorkspace(activePersonaId);
      if (!mountedRef.current) return;
      setWorkspace(res.workspace);
      setHighlightedActionId(null);
      setStatusNotice({
        message:
          res.message?.trim() ||
          `Reset simulated M365 workspace for ${
            activePersona?.name ?? activePersonaId
          } back to the seeded Crestline Specialty Insurance fixtures.`,
      });
      await loadPageData(activePersonaId, sourceFilter);
      onDataMutated?.();
    } catch (err) {
      setError(
        extractErrorDetail(
          err,
          "Unable to reset the simulated M365 workspace right now.",
        ),
      );
    } finally {
      if (mountedRef.current) {
        setResettingWorkspace(false);
      }
    }
  };

  const handleViewInWorkspace = useCallback(
    (action: ActionItem) => {
      const targetTab = getM365AppTabForAction(action.action_type);
      if (action.persona_id !== activePersonaId) {
        setActivePersonaId(action.persona_id);
      }
      setWorkspaceAppTab(targetTab);
      setHighlightedActionId(action.id);
      setWorkspaceFocusSeq((seq) => seq + 1);
      setActiveSubTab("workspace");
    },
    [activePersonaId],
  );

  const handleApproveAction = async (actionId: string) => {
    setBusyActionId(actionId);
    setError(null);
    try {
      const res = await apiClient.approveAction(actionId);
      if (!mountedRef.current) return;

      setActions((prev) =>
        prev.map((item) => (item.id === actionId ? res.action : item)),
      );
      if (res.workspace && res.workspace.persona_id === activePersonaId) {
        setWorkspace(res.workspace);
      }

      const targetAppTab = getM365AppTabForAction(res.action.action_type);
      setStatusNotice({
        message:
          res.message?.trim() ||
          `Approved "${res.action.title}" and committed it to ${getM365AppLabel(
            targetAppTab,
          )}.`,
        viewWorkspaceAction: res.action,
      });

      await refreshPersonasOnly();
      onDataMutated?.();
    } catch (err) {
      const detail = extractErrorDetail(
        err,
        "Unable to approve and commit this action right now.",
      );
      if (mountedRef.current) {
        setError(detail);
      }
      throw err instanceof Error && err.message.trim() ? err : new Error(detail);
    } finally {
      if (mountedRef.current) {
        setBusyActionId(null);
      }
    }
  };

  const handleDismissAction = async (actionId: string, reason?: string) => {
    setBusyActionId(actionId);
    setError(null);
    try {
      const res = await apiClient.dismissAction(actionId, reason);
      if (!mountedRef.current) return;

      setActions((prev) =>
        prev.map((item) => (item.id === actionId ? res.action : item)),
      );
      setStatusNotice({
        message: res.message?.trim() || `Dismissed "${res.action.title}".`,
      });

      await refreshPersonasOnly();
      onDataMutated?.();
    } catch (err) {
      const detail = extractErrorDetail(
        err,
        "Unable to dismiss this action right now.",
      );
      if (mountedRef.current) {
        setError(detail);
      }
      throw err instanceof Error && err.message.trim() ? err : new Error(detail);
    } finally {
      if (mountedRef.current) {
        setBusyActionId(null);
      }
    }
  };

  const handleSaveEditAction = async (
    actionId: string,
    update: { title?: string; payload: Record<string, unknown> },
  ) => {
    setBusyActionId(actionId);
    setError(null);
    try {
      const res = await apiClient.updateAction(actionId, update);
      if (!mountedRef.current) return;

      setActions((prev) =>
        prev.map((item) => (item.id === actionId ? res.action : item)),
      );
      const artifactFile = res.action.artifact?.filename;
      setStatusNotice({
        message:
          res.message?.trim() ||
          (artifactFile
            ? `Saved edits to "${res.action.title}" and regenerated ${artifactFile}.`
            : `Saved edits to "${res.action.title}".`),
      });
      onDataMutated?.();
    } catch (err) {
      const detail = extractErrorDetail(
        err,
        "Unable to save edits and regenerate the artifact right now.",
      );
      if (mountedRef.current) {
        setError(detail);
      }
      throw err instanceof Error && err.message.trim() ? err : new Error(detail);
    } finally {
      if (mountedRef.current) {
        setBusyActionId(null);
      }
    }
  };

  const handleJumpToSource = useCallback(
    (sourceType: ActionSourceType, sourceId: string) => {
      if (sourceType === "article") {
        onOpenArticle?.(sourceId);
      } else if (sourceType === "weekly_trend") {
        onOpenPodcast?.();
      }
    },
    [onOpenArticle, onOpenPodcast],
  );

  const handleRequeueReview = async (review: ActionReviewRecord) => {
    setRequeuingReviewId(review.id);
    setError(null);
    try {
      const res = await apiClient.requeueActionReview(review.id);
      if (!mountedRef.current) return;
      setStatusNotice({
        message:
          res.message?.trim() ||
          `Requeued quarantined review for "${review.source_title}".`,
      });
      await loadPageData(activePersonaId, sourceFilter);
      onDataMutated?.();
    } catch (err) {
      setError(
        extractErrorDetail(
          err,
          `Unable to requeue quarantined review for "${review.source_title}".`,
        ),
      );
    } finally {
      if (mountedRef.current) {
        setRequeuingReviewId(null);
      }
    }
  };

  const companyName =
    activePersona?.company_name || workspace?.company_name || "Crestline Specialty Insurance";
  const isBusyToolbar = reviewingMode !== null || resettingWorkspace;

  return (
    <div className="page-stack">
      <div className="section-header">
        <div>
          <h2 className="section-title">Actions Already Taken</h2>
          <p className="section-lead">
            The role-aware Action Agent reviews high-impact news briefings and weekly Trends to
            Watch, prepares real work artifacts offline (.pptx, .docx, .eml, .ics, Teams briefs,
            and SharePoint pages), and leaves final sign-off and workspace commits in your hands.
          </p>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.45rem" }}>
          <span className="badge badge-amber">
            <Sparkles size={12} aria-hidden="true" />
            {totalPendingAcrossPersonas} awaiting approval
          </span>
          <span className="badge badge-success">
            <CheckCircle2 size={12} aria-hidden="true" />
            {totalApprovedAcrossPersonas} approved
          </span>
        </div>
      </div>

      <div className="live-region-slot" aria-live="polite" aria-atomic="true">
        {statusNotice && (
          <div className="live-notice">
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                alignItems: "center",
                gap: "0.65rem",
              }}
            >
              <span>{statusNotice.message}</span>
              {statusNotice.viewWorkspaceAction && (
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => handleViewInWorkspace(statusNotice.viewWorkspaceAction!)}
                >
                  <ExternalLink size={13} aria-hidden="true" />
                  <span>View in Simulated M365 Apps</span>
                </button>
              )}
            </div>
            <button
              type="button"
              className="btn-icon"
              aria-label="Dismiss action status notice"
              onClick={() => setStatusNotice(null)}
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        )}
      </div>

      {error && (
        <div className="live-notice live-notice-error" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void loadPageData(activePersonaId, sourceFilter)}
          >
            Retry
          </button>
        </div>
      )}

      {initialLoading && personas.length === 0 ? (
        <div className="state-card" role="status">
          Loading Insurance Industry personas, prepared work artifacts, and simulated M365
          workspaces…
        </div>
      ) : (
        <>
          {personas.length > 0 && (
            <div
              className="persona-switcher"
              role="tablist"
              aria-label="Insurance Industry Personas"
            >
              {personas.map((entry, idx) => {
                const { profile } = entry;
                const isSelected = profile.id === activePersonaId;
                const isSourceScoped = Boolean(
                  sourceFilter && sourceCountsByPersona !== null,
                );
                const badgeCount = isSourceScoped
                  ? (sourceCountsByPersona?.[profile.id] ?? 0)
                  : entry.draft_ready_count;
                const sourceScopeNoun =
                  sourceFilter?.sourceType === "weekly_trend"
                    ? "this weekly trend"
                    : sourceFilter?.sourceType === "article"
                      ? "this story"
                      : "this source item";
                const badgeLabel = isSourceScoped
                  ? `${badgeCount} ${
                      badgeCount === 1 ? "action" : "actions"
                    } for ${sourceScopeNoun}`
                  : `${entry.draft_ready_count} ${
                      entry.draft_ready_count === 1 ? "action" : "actions"
                    } awaiting approval`;

                return (
                  <button
                    key={profile.id}
                    ref={(el) => {
                      personaTabRefs.current[profile.id] = el;
                    }}
                    type="button"
                    role="tab"
                    id={`${uid}-persona-${profile.id}`}
                    className="persona-tab"
                    aria-selected={isSelected}
                    aria-controls={activeSubTab === "queue" ? queuePanelId : workspacePanelId}
                    tabIndex={isSelected ? 0 : -1}
                    onClick={() => handleSelectPersona(profile.id)}
                    onKeyDown={(event) => handlePersonaKeyDown(event, idx)}
                  >
                    <span className="persona-avatar" aria-hidden="true">
                      {profile.avatar_initials}
                    </span>
                    <span className="persona-meta">
                      <span className="persona-name">{profile.name}</span>
                      <span className="persona-role">{profile.role_title}</span>
                    </span>
                    <span
                      className="persona-badge"
                      title={badgeLabel}
                      aria-label={badgeLabel}
                      style={
                        isSourceScoped && badgeCount === 0 && !isSelected
                          ? {
                              background: "var(--bg-surface-subtle)",
                              color: "var(--ink-secondary)",
                              borderColor: "var(--border-subtle)",
                            }
                          : undefined
                      }
                    >
                      {badgeCount}
                    </span>
                  </button>
                );
              })}
            </div>
          )}

          <section
            className="demo-context-strip"
            aria-label="Demo Workspace Context and Action Agent Controls"
          >
            <div className="demo-context-header">
              <div style={{ display: "flex", flexDirection: "column", gap: "0.2rem", minWidth: 0, flex: "1 1 280px" }}>
                <button
                  type="button"
                  className="demo-context-toggle"
                  aria-expanded={demoContextOpen}
                  aria-controls={demoContextPanelId}
                  onClick={() => setDemoContextOpen((prev) => !prev)}
                >
                  {demoContextOpen ? (
                    <ChevronDown size={15} aria-hidden="true" />
                  ) : (
                    <ChevronRight size={15} aria-hidden="true" />
                  )}
                  <Building2 size={15} aria-hidden="true" />
                  <span>Demo Workspace Context — {companyName}</span>
                </button>
                <p
                  style={{
                    margin: 0,
                    fontSize: "0.81rem",
                    lineHeight: 1.48,
                    color: "var(--ink-secondary)",
                    maxWidth: "74ch",
                  }}
                >
                  <strong>{companyName}</strong> and the Outlook Mail, Teams Chat, Outlook
                  Calendar, and SharePoint fixtures below are demo workspace resources so every
                  generated draft and downloadable artifact reads naturally without
                  &ldquo;hypothetical&rdquo; boilerplate.
                </p>
              </div>

              <div className="demo-context-controls">
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={isBusyToolbar}
                  onClick={() => void handleTriggerReview("single")}
                >
                  {reviewingMode === "single" ? (
                    <LiveSpinner size={14} />
                  ) : (
                    <Play size={14} aria-hidden="true" />
                  )}
                  <span>
                    {reviewingMode === "single"
                      ? "Running Persona Review…"
                      : "Run Persona Review Now"}
                  </span>
                </button>

                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={isBusyToolbar}
                  onClick={() => void handleTriggerReview("all")}
                >
                  {reviewingMode === "all" ? (
                    <LiveSpinner size={14} />
                  ) : (
                    <Users size={14} aria-hidden="true" />
                  )}
                  <span>
                    {reviewingMode === "all"
                      ? "Reviewing All 3…"
                      : "Review All 3 Personas"}
                  </span>
                </button>

                <button
                  type="button"
                  className="btn btn-subtle btn-sm"
                  disabled={isBusyToolbar}
                  onClick={() => void handleResetWorkspace()}
                >
                  {resettingWorkspace ? (
                    <LiveSpinner size={14} />
                  ) : (
                    <RotateCcw size={14} aria-hidden="true" />
                  )}
                  <span>
                    {resettingWorkspace ? "Resetting…" : "Reset Demo Workspace"}
                  </span>
                </button>
              </div>
            </div>

            {demoContextOpen && activePersona && (
              <div id={demoContextPanelId} className="demo-context-body">
                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "center",
                    gap: "0.45rem 0.75rem",
                    fontSize: "0.82rem",
                    color: "var(--ink-secondary)",
                  }}
                >
                  <span className="badge badge-teal">{activePersona.department}</span>
                  <span className="mono">{activePersona.email}</span>
                  <span className="meta-sep" aria-hidden="true">
                    ·
                  </span>
                  <span>
                    SharePoint Portal: <strong>{activePersona.sharepoint_site_name}</strong>
                  </span>
                </div>

                <div className="demo-context-grid">
                  <div>
                    <h3
                      style={{
                        margin: "0 0 0.4rem",
                        fontSize: "0.78rem",
                        fontWeight: 700,
                        letterSpacing: "0.055em",
                        textTransform: "uppercase",
                        color: "var(--ink-muted)",
                      }}
                    >
                      Role Mandate
                    </h3>
                    <p
                      style={{
                        margin: 0,
                        fontSize: "0.87rem",
                        lineHeight: 1.56,
                        color: "var(--ink-primary)",
                      }}
                    >
                      {activePersona.job_description}
                    </p>
                  </div>

                  <div>
                    <h3
                      style={{
                        margin: "0 0 0.4rem",
                        fontSize: "0.78rem",
                        fontWeight: 700,
                        letterSpacing: "0.055em",
                        textTransform: "uppercase",
                        color: "var(--ink-muted)",
                      }}
                    >
                      Strategic Priorities
                    </h3>
                    <ul
                      style={{
                        margin: 0,
                        paddingLeft: "1.1rem",
                        display: "flex",
                        flexDirection: "column",
                        gap: "0.3rem",
                        fontSize: "0.86rem",
                        lineHeight: 1.48,
                        color: "var(--ink-primary)",
                      }}
                    >
                      {activePersona.priorities.map((priority, idx) => (
                        <li key={idx}>{priority}</li>
                      ))}
                    </ul>
                  </div>

                  <div>
                    <h3
                      style={{
                        margin: "0 0 0.4rem",
                        fontSize: "0.78rem",
                        fontWeight: 700,
                        letterSpacing: "0.055em",
                        textTransform: "uppercase",
                        color: "var(--ink-muted)",
                      }}
                    >
                      Flagship Products &amp; Policies
                    </h3>
                    <ul
                      style={{
                        margin: 0,
                        paddingLeft: "1.1rem",
                        display: "flex",
                        flexDirection: "column",
                        gap: "0.3rem",
                        fontSize: "0.86rem",
                        lineHeight: 1.48,
                        color: "var(--ink-primary)",
                      }}
                    >
                      {activePersona.products_or_policies.map((item, idx) => (
                        <li key={idx}>{item}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              </div>
            )}
          </section>

          {sourceFilter && (
            <div
              className="actions-source-filter-banner"
              role="region"
              aria-label="Active source filter"
            >
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  gap: "0.5rem",
                  minWidth: 0,
                }}
              >
                <Filter size={15} aria-hidden="true" />
                <span>
                  <strong>Filtered to:</strong> {resolvedSourceFilterTitle}
                </span>
                {sourceFilter.sourceType && (
                  <span className="badge badge-teal">
                    {sourceFilter.sourceType === "weekly_trend" ? (
                      <TrendingUp size={12} aria-hidden="true" />
                    ) : (
                      <Newspaper size={12} aria-hidden="true" />
                    )}
                    {getSourceTypeLabel(sourceFilter.sourceType)}
                  </span>
                )}
              </div>

              <button
                type="button"
                className="btn btn-sm"
                onClick={handleClearSourceFilter}
              >
                <X size={13} aria-hidden="true" />
                <span>Show All Stories &amp; Trends</span>
              </button>
            </div>
          )}

          <div
            className="actions-subtabs"
            role="tablist"
            aria-label="Persona Actions Views"
          >
            <button
              ref={(el) => {
                subTabRefs.current.queue = el;
              }}
              id={queueTabId}
              type="button"
              role="tab"
              className="actions-subtab"
              aria-selected={activeSubTab === "queue"}
              aria-controls={queuePanelId}
              tabIndex={activeSubTab === "queue" ? 0 : -1}
              onClick={() => setActiveSubTab("queue")}
              onKeyDown={handleSubTabKeyDown}
            >
              <ListChecks size={16} aria-hidden="true" />
              <span>Action Queue &amp; Artifacts</span>
              <span className="nav-count-pill">{personaActions.length}</span>
            </button>

            <button
              ref={(el) => {
                subTabRefs.current.workspace = el;
              }}
              id={workspaceTabId}
              type="button"
              role="tab"
              className="actions-subtab"
              aria-selected={activeSubTab === "workspace"}
              aria-controls={workspacePanelId}
              tabIndex={activeSubTab === "workspace" ? 0 : -1}
              onClick={() => setActiveSubTab("workspace")}
              onKeyDown={handleSubTabKeyDown}
            >
              <LayoutGrid size={16} aria-hidden="true" />
              <span>Simulated M365 Apps</span>
              <span className="nav-count-pill nav-count-pill-system">
                {workspaceItemCount}
              </span>
            </button>
          </div>

          {activeSubTab === "queue" && (
            <section
              id={queuePanelId}
              role="tabpanel"
              aria-labelledby={queueTabId}
              className="page-stack"
              style={{ gap: "1.15rem" }}
            >
              <div className="actions-toolbar">
                <div
                  className="actions-filter-bar"
                  role="group"
                  aria-label="Filter actions by approval status"
                >
                  {(
                    [
                      { key: "all", label: "All", count: statusCounts.all },
                      {
                        key: "draft_ready",
                        label: "Awaiting Approval",
                        count: statusCounts.draft_ready,
                      },
                      { key: "approved", label: "Approved", count: statusCounts.approved },
                      { key: "dismissed", label: "Dismissed", count: statusCounts.dismissed },
                    ] as const
                  ).map((pill) => {
                    const active = statusFilter === pill.key;
                    return (
                      <button
                        key={pill.key}
                        type="button"
                        className={`btn btn-sm ${active ? "btn-primary" : "btn-subtle"}`}
                        aria-pressed={active}
                        onClick={() => setStatusFilter(pill.key)}
                      >
                        <span>{pill.label}</span>
                        <span className="mono" style={{ opacity: active ? 0.92 : 0.78 }}>
                          ({pill.count})
                        </span>
                      </button>
                    );
                  })}
                </div>

                <div
                  className="actions-filter-bar"
                  role="group"
                  aria-label="Filter actions by source"
                >
                  <span
                    style={{
                      fontSize: "0.76rem",
                      fontWeight: 700,
                      letterSpacing: "0.055em",
                      textTransform: "uppercase",
                      color: "var(--ink-muted)",
                    }}
                  >
                    Source:
                  </span>
                  {(
                    [
                      { key: "all", label: "All", count: sourceCounts.all },
                      { key: "article", label: "News Stories", count: sourceCounts.article },
                      {
                        key: "weekly_trend",
                        label: "Weekly Trends",
                        count: sourceCounts.weekly_trend,
                      },
                    ] as const
                  ).map((pill) => {
                    const active = sourceTypeFilter === pill.key;
                    return (
                      <button
                        key={pill.key}
                        type="button"
                        className={`btn btn-sm ${active ? "btn-primary" : "btn-subtle"}`}
                        aria-pressed={active}
                        onClick={() => setSourceTypeFilter(pill.key)}
                      >
                        <span>{pill.label}</span>
                        <span className="mono" style={{ opacity: active ? 0.92 : 0.78 }}>
                          ({pill.count})
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {personaLoading && personaActions.length === 0 ? (
                <div className="state-card" role="status">
                  Loading prepared actions for {activePersona?.name ?? "selected persona"}…
                </div>
              ) : personaActions.length === 0 ? (
                <section
                  className="state-card empty-news-card"
                  aria-label="No actions prepared yet for this persona"
                >
                  <div className="empty-news-icon" aria-hidden="true">
                    <Briefcase size={26} />
                  </div>
                  <h3 className="empty-news-title">
                    {sourceFilter
                      ? `No actions prepared for ${
                          activePersona?.name ?? "this persona"
                        } on this item yet`
                      : `No actions prepared for ${
                          activePersona?.name ?? "this persona"
                        } yet`}
                  </h3>
                  <p className="empty-news-copy">
                    The role-aware <strong>Action Agent</strong> reviews high-impact verified
                    news stories and weekly <strong>Trends to Watch</strong> against{" "}
                    <strong>{activePersona?.name ?? "this persona"}&apos;s</strong>{" "}
                    {companyName} role mandate and workspace, preparing real downloadable{" "}
                    <code>.pptx</code>, <code>.docx</code>, <code>.eml</code>,{" "}
                    <code>.ics</code>, Teams, and SharePoint artifacts offline for your approval.
                  </p>
                  <p className="empty-news-schedule">
                    All drafts remain strictly <strong>Awaiting Approval</strong> until you
                    review, optionally edit, and commit them into the simulated M365 workspace.
                  </p>
                  <div className="empty-news-actions">
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={isBusyToolbar}
                      onClick={() => void handleTriggerReview("single")}
                    >
                      {reviewingMode === "single" ? (
                        <LiveSpinner size={15} />
                      ) : (
                        <Play size={15} aria-hidden="true" />
                      )}
                      <span>
                        {reviewingMode === "single"
                          ? "Running Persona Review…"
                          : "Run Persona Review Now"}
                      </span>
                    </button>

                    {sourceFilter && (
                      <button
                        type="button"
                        className="btn"
                        onClick={handleClearSourceFilter}
                      >
                        Show All Stories &amp; Trends
                      </button>
                    )}
                  </div>
                </section>
              ) : filteredActions.length === 0 ? (
                <div className="state-card">
                  <p style={{ margin: "0 0 0.85rem" }}>
                    No actions match the selected approval status or source filter for{" "}
                    <strong>{activePersona?.name ?? "this persona"}</strong>.
                  </p>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      setStatusFilter("all");
                      setSourceTypeFilter("all");
                    }}
                  >
                    Reset Filters
                  </button>
                </div>
              ) : (
                <div className="page-stack" style={{ gap: "1.15rem" }}>
                  {filteredActions.map((action) => (
                    <ActionCard
                      key={action.id}
                      action={action}
                      busy={busyActionId === action.id}
                      onApprove={handleApproveAction}
                      onDismiss={handleDismissAction}
                      onSaveEdit={handleSaveEditAction}
                      onJumpToSource={handleJumpToSource}
                      onViewInWorkspace={handleViewInWorkspace}
                      onFeedbackSubmitted={() => onDataMutated?.()}
                    />
                  ))}
                </div>
              )}

              {quarantinedReviews.length > 0 && (
                <section
                  className="unreachable-banner"
                  aria-label="Quarantined Action Agent reviews"
                >
                  <div className="unreachable-header">
                    <AlertTriangle
                      size={18}
                      className="unreachable-icon"
                      aria-hidden="true"
                    />
                    <div>
                      <h3 className="unreachable-title">
                        Quarantined Reviews Requiring Attention ({quarantinedReviews.length})
                      </h3>
                      <p className="unreachable-desc">
                        These story reviews reached the bounded-autonomy retry cap after repeated
                        validation or quality-gate failures. Requeue any item to schedule a fresh
                        review pass.
                      </p>
                    </div>
                  </div>

                  <ul className="unreachable-list" style={{ gap: "0.6rem" }}>
                    {quarantinedReviews.map((review) => {
                      const isRequeuing = requeuingReviewId === review.id;
                      return (
                        <li
                          key={review.id}
                          style={{
                            display: "flex",
                            flexWrap: "wrap",
                            alignItems: "center",
                            justifyContent: "space-between",
                            gap: "0.75rem",
                            padding: "0.75rem 0.9rem",
                            borderRadius: "var(--radius-sm)",
                            border: "var(--border-width) solid var(--accent-amber-border)",
                            background: "var(--bg-surface)",
                          }}
                        >
                          <div style={{ display: "flex", flexDirection: "column", gap: "0.25rem", minWidth: 0, flex: "1 1 260px" }}>
                            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.45rem" }}>
                              <span className="badge badge-danger">Quarantined</span>
                              <span className="badge badge-neutral">
                                {getSourceTypeLabel(review.source_type)}
                              </span>
                              <strong style={{ fontSize: "0.9rem", color: "var(--ink-primary)" }}>
                                {review.source_title}
                              </strong>
                            </div>
                            <p style={{ margin: 0, fontSize: "0.83rem", color: "var(--ink-secondary)" }}>
                              {review.quarantine_reason ||
                                review.last_error ||
                                "Review paused after repeated evaluation failures."}
                            </p>
                            <span className="mono" style={{ fontSize: "0.75rem", color: "var(--ink-muted)" }}>
                              Attempts: {review.attempt_count} · Updated{" "}
                              {formatDateTime(review.quarantined_at || review.updated_at)}
                            </span>
                          </div>

                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={isRequeuing}
                            onClick={() => void handleRequeueReview(review)}
                          >
                            {isRequeuing ? (
                              <LiveSpinner size={13} />
                            ) : (
                              <RefreshCw size={13} aria-hidden="true" />
                            )}
                            <span>{isRequeuing ? "Requeuing…" : "Requeue"}</span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              )}

              {noActionReviews.length > 0 && (
                <section
                  aria-label="Stories reviewed with no action needed"
                  className="page-stack"
                  style={{ gap: "0.65rem" }}
                >
                  <div>
                    <button
                      type="button"
                      className="collapsible-toggle"
                      aria-expanded={noActionOpen}
                      aria-controls={noActionPanelId}
                      onClick={() => setNoActionOpen((prev) => !prev)}
                    >
                      {noActionOpen ? (
                        <ChevronDown size={16} aria-hidden="true" />
                      ) : (
                        <ChevronRight size={16} aria-hidden="true" />
                      )}
                      <span>
                        Stories Reviewed — No Action Needed ({noActionReviews.length})
                      </span>
                    </button>
                  </div>

                  {noActionOpen && (
                    <div
                      id={noActionPanelId}
                      className="page-stack"
                      style={{ gap: "0.6rem" }}
                    >
                      {noActionReviews.map((review) => {
                        const canJump =
                          (review.source_type === "article" && Boolean(onOpenArticle)) ||
                          (review.source_type === "weekly_trend" && Boolean(onOpenPodcast));
                        return (
                          <div
                            key={review.id}
                            className="action-source-banner"
                            style={{
                              flexDirection: "column",
                              alignItems: "stretch",
                              gap: "0.38rem",
                              padding: "0.78rem 1rem",
                            }}
                          >
                            <div
                              style={{
                                display: "flex",
                                flexWrap: "wrap",
                                alignItems: "center",
                                justifyContent: "space-between",
                                gap: "0.45rem 0.75rem",
                              }}
                            >
                              <div
                                style={{
                                  display: "flex",
                                  flexWrap: "wrap",
                                  alignItems: "center",
                                  gap: "0.45rem",
                                }}
                              >
                                <span className="badge badge-neutral">
                                  {getSourceTypeLabel(review.source_type)}
                                </span>
                                {canJump ? (
                                  <button
                                    type="button"
                                    className="btn-subtle"
                                    style={{
                                      border: 0,
                                      padding: 0,
                                      background: "transparent",
                                      color: "var(--accent-primary)",
                                      fontWeight: 700,
                                      textDecoration: "underline",
                                      textUnderlineOffset: "0.18em",
                                      cursor: "pointer",
                                      textAlign: "left",
                                    }}
                                    onClick={() =>
                                      handleJumpToSource(review.source_type, review.source_id)
                                    }
                                  >
                                    {review.source_title}
                                  </button>
                                ) : (
                                  <strong style={{ color: "var(--ink-primary)" }}>
                                    {review.source_title}
                                  </strong>
                                )}
                              </div>
                              <time
                                className="mono"
                                dateTime={review.updated_at || review.created_at}
                                style={{ fontSize: "0.75rem", color: "var(--ink-muted)" }}
                              >
                                Reviewed {formatDateTime(review.updated_at || review.created_at)}
                              </time>
                            </div>
                            <p
                              style={{
                                margin: 0,
                                fontSize: "0.86rem",
                                lineHeight: 1.54,
                                color: "var(--ink-secondary)",
                                maxWidth: "var(--prose-max)",
                              }}
                            >
                              {review.no_action_rationale?.trim() ||
                                "Evaluated against this persona's mandate and current workspace; no outreach or artifact warranted."}
                            </p>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </section>
              )}
            </section>
          )}

          {activeSubTab === "workspace" && (
            <section
              id={workspacePanelId}
              role="tabpanel"
              aria-labelledby={workspaceTabId}
              className="page-stack"
              style={{ gap: "1rem" }}
            >
              {workspace && activePersona && workspace.persona_id === activePersonaId ? (
                <M365WorkspaceViewer
                  key={`${activePersonaId}-${workspaceFocusSeq}`}
                  workspace={workspace}
                  persona={activePersona}
                  initialAppTab={workspaceAppTab}
                  highlightActionId={highlightedActionId}
                />
              ) : (
                <div className="state-card" role="status">
                  Loading simulated M365 workspace (Outlook Mail, Teams Chat, Outlook Calendar,
                  and SharePoint) for {activePersona?.name ?? "selected persona"}…
                </div>
              )}
            </section>
          )}
        </>
      )}

      <FeedbackCard
        targetType="action"
        alwaysExpanded
        placeholder="Share steering feedback for Action Agent artifacts, tone, persona priorities, or outreach timing and press Enter…"
        onFeedbackRecorded={() => onDataMutated?.()}
      />
    </div>
  );
}
