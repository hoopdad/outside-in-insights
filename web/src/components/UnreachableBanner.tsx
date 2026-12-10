import { useState } from "react";
import { AlertTriangle, PauseCircle, RefreshCw, Trash2 } from "lucide-react";
import type { NotificationAction, UnreachableAlert } from "../types/api";
import { formatDateTime } from "../utils/format";

interface UnreachableBannerProps {
  alerts: UnreachableAlert[];
  onAction: (siteId: string, action: NotificationAction) => Promise<void>;
}

export function UnreachableBanner({ alerts, onAction }: UnreachableBannerProps) {
  const [busySiteId, setBusySiteId] = useState<string | null>(null);

  if (alerts.length === 0) {
    return null;
  }

  const handleAction = async (siteId: string, action: NotificationAction) => {
    if (busySiteId) return;
    setBusySiteId(siteId);
    try {
      await onAction(siteId, action);
    } finally {
      setBusySiteId(null);
    }
  };

  return (
    <section
      className="unreachable-banner"
      aria-label="Unreachable trusted sites alert"
      role="region"
    >
      <div className="unreachable-header">
        <AlertTriangle size={20} className="unreachable-icon" aria-hidden="true" />
        <div>
          <h2 className="unreachable-title">
            {alerts.length === 1
              ? "1 Trusted Site Unreachable for 3+ Days — Crawl Paused"
              : `${alerts.length} Trusted Sites Unreachable for 3+ Days — Crawls Paused`}
          </h2>
          <p className="unreachable-desc">
            News Scout paused automatic crawl attempts after 3 successive days of connectivity
            failures. Choose whether to retry now, keep the site paused, or exclude it from Web IQ.
          </p>
        </div>
      </div>

      <ul className="unreachable-list">
        {alerts.map((alert) => {
          const isBusy = busySiteId === alert.site_id;
          return (
            <li key={alert.site_id} className="unreachable-item">
              <div className="unreachable-item-meta">
                <span className="unreachable-domain">
                  {alert.site_name} ({alert.url})
                </span>
                <span className="unreachable-reason">
                  {alert.consecutive_error_days} consecutive days unreachable
                  {alert.last_error ? ` • ${alert.last_error}` : ""}
                  {alert.last_attempted_at
                    ? ` • Last attempt ${formatDateTime(alert.last_attempted_at)}`
                    : ""}
                </span>
              </div>

              <div className="unreachable-actions">
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={isBusy}
                  onClick={() => handleAction(alert.site_id, "retry_now")}
                >
                  <RefreshCw size={13} aria-hidden="true" />
                  <span>Retry Now</span>
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={isBusy}
                  onClick={() => handleAction(alert.site_id, "keep_paused")}
                >
                  <PauseCircle size={13} aria-hidden="true" />
                  <span>Keep Paused</span>
                </button>
                <button
                  type="button"
                  className="btn btn-danger-outline btn-sm"
                  disabled={isBusy}
                  onClick={() => handleAction(alert.site_id, "exclude")}
                >
                  <Trash2 size={13} aria-hidden="true" />
                  <span>Exclude Site</span>
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
