import { useState } from "react";
import { AlertTriangle, Check, RefreshCw, RotateCcw, ShieldAlert, Sparkles } from "lucide-react";
import { apiClient, requeueCrawlItem, requeueDevelopment } from "../api/client";
import type { NotificationKind, UserNotification } from "../types/api";
import { formatAgentName, formatDateTime } from "../utils/format";

const AGENT_DISPLAY_LABELS: Record<string, string> = {
  news_scout: "News Scout",
  trusted_site_scout: "Trusted Site Scout",
  trusted_source_scout: "Trusted Source Scout",
  research_author: "Research Author",
  podcast_producer: "Podcast Producer",
  feedback_provider: "Feedback Provider",
  action_agent: "Action Agent",
  evaluator: "Decision-1.1 Evaluator",
};

function getAgentDisplayLabel(agentName: string): string {
  const normalized = agentName.trim().toLowerCase().replace(/[\s-]+/g, "_");
  return AGENT_DISPLAY_LABELS[normalized] ?? formatAgentName(agentName);
}

interface SystemNotificationsBannerProps {
  notifications: UserNotification[];
  onAcknowledge: (notificationId: string) => Promise<void>;
  onRevert: (notificationId: string) => Promise<void>;
  onRequeueDevelopment?: (developmentId: string, notificationId: string) => Promise<void>;
  onRequeueCrawl?: (itemId: string, notificationId: string) => Promise<void>;
  onRequeueActionReview?: (reviewId: string, notificationId: string) => Promise<void>;
}

function isInstructionNotification(kind: NotificationKind): boolean {
  return kind === "instruction_updated" || kind === "eval_trend_rule_applied";
}

function getNotificationBadge(kind: NotificationKind): {
  label: string;
  className: string;
} {
  switch (kind) {
    case "instruction_updated":
    case "eval_trend_rule_applied":
      return {
        label: "Instruction Auto-Refined",
        className: "badge badge-teal",
      };
    case "development_quarantined":
      return {
        label: "Development Quarantined",
        className: "badge badge-amber",
      };
    case "action_review_quarantined":
      return {
        label: "Action Review Quarantined",
        className: "badge badge-amber",
      };
    case "quarantine_alert":
    case "crawl_quarantined":
      return {
        label: "Item Quarantined",
        className: "badge badge-amber",
      };
    case "site_unreachable":
      return {
        label: "Site Unreachable",
        className: "badge badge-amber",
      };
    default:
      return {
        label: "System Health",
        className: "badge badge-cobalt",
      };
  }
}

function readStringDetail(details: Record<string, unknown>, key: string): string | null {
  const val = details[key];
  if (typeof val === "string" && val.trim()) {
    return val.trim();
  }
  return null;
}

function readNumberDetail(details: Record<string, unknown>, key: string): number | null {
  const val = details[key];
  if (typeof val === "number" && Number.isFinite(val)) {
    return val;
  }
  return null;
}

export function SystemNotificationsBanner({
  notifications,
  onAcknowledge,
  onRevert,
  onRequeueDevelopment,
  onRequeueCrawl,
  onRequeueActionReview,
}: SystemNotificationsBannerProps) {
  const [busyId, setBusyId] = useState<string | null>(null);

  if (notifications.length === 0) {
    return null;
  }

  const handleAcknowledge = async (notificationId: string) => {
    if (busyId) return;
    setBusyId(notificationId);
    try {
      await onAcknowledge(notificationId);
    } finally {
      setBusyId(null);
    }
  };

  const handleRevert = async (notificationId: string) => {
    if (busyId) return;
    setBusyId(notificationId);
    try {
      await onRevert(notificationId);
    } finally {
      setBusyId(null);
    }
  };

  const handleRequeueDevelopment = async (developmentId: string, notificationId: string) => {
    if (busyId) return;
    setBusyId(notificationId);
    try {
      if (onRequeueDevelopment) {
        await onRequeueDevelopment(developmentId, notificationId);
      } else {
        await requeueDevelopment(developmentId);
        await onAcknowledge(notificationId);
      }
    } finally {
      setBusyId(null);
    }
  };

  const handleRequeueCrawl = async (itemId: string, notificationId: string) => {
    if (busyId) return;
    setBusyId(notificationId);
    try {
      if (onRequeueCrawl) {
        await onRequeueCrawl(itemId, notificationId);
      } else {
        await requeueCrawlItem(itemId);
        await onAcknowledge(notificationId);
      }
    } finally {
      setBusyId(null);
    }
  };

  const handleRequeueActionReview = async (reviewId: string, notificationId: string) => {
    if (busyId) return;
    setBusyId(notificationId);
    try {
      if (onRequeueActionReview) {
        await onRequeueActionReview(reviewId, notificationId);
      } else {
        await apiClient.requeueActionReview(reviewId);
        await onAcknowledge(notificationId);
      }
    } finally {
      setBusyId(null);
    }
  };

  const hasInstructionRefinements = notifications.some((item) =>
    isInstructionNotification(item.kind),
  );

  return (
    <section
      className="system-notifications-banner"
      aria-label="System and instruction refinement notifications"
      role="region"
    >
      <div className="system-notifications-header">
        {hasInstructionRefinements ? (
          <Sparkles size={20} className="system-notifications-icon" aria-hidden="true" />
        ) : (
          <AlertTriangle size={20} className="system-notifications-icon-warn" aria-hidden="true" />
        )}
        <div>
          <h2 className="system-notifications-title">
            {notifications.length === 1
              ? "1 System Update Requiring Review"
              : `${notifications.length} System Updates Requiring Review`}
          </h2>
          <p className="system-notifications-desc">
            Automated evaluation trend refinements and pipeline safeguards are logged transparently
            so you can inspect, acknowledge, requeue, or revert live instruction changes in one
            click.
          </p>
        </div>
      </div>

      <ul className="system-notifications-list">
        {notifications.map((notif) => {
          const isBusy = busyId === notif.id;
          const badge = getNotificationBadge(notif.kind);
          const details = notif.details ?? {};
          const trendCount = readNumberDetail(details, "count");
          const trendWindow = readNumberDetail(details, "window_size");
          const theme = readStringDetail(details, "theme");
          const ruleText = readStringDetail(details, "rule_text");
          const rationale = readStringDetail(details, "rationale");
          const quarantineReason =
            readStringDetail(details, "quarantine_reason") ??
            readStringDetail(details, "reason");
          const developmentId =
            notif.development_id?.trim() || readStringDetail(details, "development_id");
          const crawlItemId =
            readStringDetail(details, "item_id") ?? readStringDetail(details, "crawl_item_id");
          const actionReviewId =
            notif.action_review_id?.trim() ||
            readStringDetail(details, "action_review_id") ||
            readStringDetail(details, "review_id");
          const agentDisplayName = notif.agent_name
            ? getAgentDisplayLabel(notif.agent_name)
            : notif.kind === "action_review_quarantined"
              ? "Action Agent"
              : null;

          const isInstruction = isInstructionNotification(notif.kind);
          const canRevert = isInstruction && Boolean(notif.addendum_id) && !notif.reverted;
          const canRequeueDevelopment =
            notif.kind === "development_quarantined" && Boolean(developmentId);
          const canRequeueActionReview =
            notif.kind === "action_review_quarantined" && Boolean(actionReviewId);
          const canRequeueCrawl =
            (notif.kind === "quarantine_alert" || notif.kind === "crawl_quarantined") &&
            Boolean(crawlItemId);

          return (
            <li
              key={notif.id}
              className={`system-notification-item system-notification-item--${notif.kind}`}
            >
              <div className="system-notification-top">
                <div className="system-notification-badges">
                  <span className={badge.className}>
                    {isInstruction ? (
                      <Sparkles size={11} aria-hidden="true" />
                    ) : (
                      <ShieldAlert size={11} aria-hidden="true" />
                    )}
                    <span>{badge.label}</span>
                  </span>

                  {agentDisplayName && (
                    <span className="badge badge-neutral">
                      {agentDisplayName}
                    </span>
                  )}

                  {trendCount !== null && trendWindow !== null && (
                    <span className="badge badge-cobalt mono">
                      {trendCount} / {trendWindow} runs
                    </span>
                  )}

                  {theme && (
                    <span className="system-notification-theme">
                      Theme: {theme.replace(/_/g, " ")}
                    </span>
                  )}
                </div>

                <time className="system-notification-time mono" dateTime={notif.created_at}>
                  {formatDateTime(notif.created_at)}
                </time>
              </div>

              <div className="system-notification-body">
                <h3 className="system-notification-item-title">{notif.title}</h3>
                <p className="system-notification-message">{notif.message}</p>

                {ruleText && (
                  <div className="system-notification-rule">
                    <span className="system-notification-label">New Live Instruction Rule</span>
                    <p className="system-notification-rule-text">{ruleText}</p>
                  </div>
                )}

                {rationale && (
                  <p className="system-notification-rationale">
                    <strong>Reasoning rationale:</strong> {rationale}
                  </p>
                )}

                {quarantineReason && !rationale && (
                  <p className="system-notification-rationale">
                    <strong>Quarantine reason:</strong> {quarantineReason}
                  </p>
                )}
              </div>

              <div className="system-notification-actions">
                {canRequeueDevelopment && developmentId && (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={isBusy}
                    onClick={() => void handleRequeueDevelopment(developmentId, notif.id)}
                  >
                    <RefreshCw size={13} aria-hidden="true" />
                    <span>Requeue Development</span>
                  </button>
                )}

                {canRequeueActionReview && actionReviewId && (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={isBusy}
                    onClick={() => void handleRequeueActionReview(actionReviewId, notif.id)}
                  >
                    <RefreshCw size={13} aria-hidden="true" />
                    <span>Requeue Review</span>
                  </button>
                )}

                {canRequeueCrawl && crawlItemId && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={isBusy}
                    onClick={() => void handleRequeueCrawl(crawlItemId, notif.id)}
                  >
                    <RefreshCw size={13} aria-hidden="true" />
                    <span>Requeue Crawl Item</span>
                  </button>
                )}

                <button
                  type="button"
                  className={
                    canRequeueDevelopment || canRequeueActionReview
                      ? "btn btn-sm"
                      : "btn btn-primary btn-sm"
                  }
                  disabled={isBusy}
                  onClick={() => void handleAcknowledge(notif.id)}
                >
                  <Check size={13} aria-hidden="true" />
                  <span>Acknowledge</span>
                </button>

                {canRevert && (
                  <button
                    type="button"
                    className="btn btn-danger-outline btn-sm"
                    disabled={isBusy}
                    onClick={() => void handleRevert(notif.id)}
                  >
                    <RotateCcw size={13} aria-hidden="true" />
                    <span>Revert Rule</span>
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
