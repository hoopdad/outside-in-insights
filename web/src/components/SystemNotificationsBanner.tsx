import { useState } from "react";
import { AlertTriangle, Check, RotateCcw, ShieldAlert, Sparkles } from "lucide-react";
import type { NotificationKind, UserNotification } from "../types/api";
import { formatAgentName, formatDateTime } from "../utils/format";

interface SystemNotificationsBannerProps {
  notifications: UserNotification[];
  onAcknowledge: (notificationId: string) => Promise<void>;
  onRevert: (notificationId: string) => Promise<void>;
}

function getNotificationBadge(kind: NotificationKind): {
  label: string;
  className: string;
} {
  switch (kind) {
    case "instruction_updated":
      return {
        label: "Instruction Auto-Refined",
        className: "badge badge-teal",
      };
    case "quarantine_alert":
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

  const hasInstructionRefinements = notifications.some(
    (item) => item.kind === "instruction_updated",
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
            so you can inspect, acknowledge, or revert live instruction changes in one click.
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
          const canRevert =
            notif.kind === "instruction_updated" &&
            Boolean(notif.addendum_id) &&
            !notif.reverted;

          return (
            <li
              key={notif.id}
              className={`system-notification-item system-notification-item--${notif.kind}`}
            >
              <div className="system-notification-top">
                <div className="system-notification-badges">
                  <span className={badge.className}>
                    {notif.kind === "instruction_updated" ? (
                      <Sparkles size={11} aria-hidden="true" />
                    ) : (
                      <ShieldAlert size={11} aria-hidden="true" />
                    )}
                    <span>{badge.label}</span>
                  </span>

                  {notif.agent_name && (
                    <span className="badge badge-neutral">
                      {formatAgentName(notif.agent_name)}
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
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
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
