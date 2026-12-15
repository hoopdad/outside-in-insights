import { Briefcase, Globe, Headphones, Newspaper, Settings2 } from "lucide-react";
import type { A11yPreferences } from "../types/api";
import { A11yControls } from "./A11yControls";

export type PrimaryView = "news" | "actions" | "podcast" | "sites";

interface HeaderProps {
  activeView: PrimaryView;
  onSelectView: (view: PrimaryView) => void;
  pendingActionsCount?: number;
  podcastsCount?: number;
  suggestedSitesCount: number;
  unreachableCount: number;
  unacknowledgedNotificationsCount?: number;
  agentModeLabel?: string;
  preferences: A11yPreferences;
  onChangePreferences: (next: A11yPreferences) => void;
  onOpenDrawer: () => void;
}

export function Header({
  activeView,
  onSelectView,
  pendingActionsCount = 0,
  podcastsCount = 0,
  suggestedSitesCount,
  unreachableCount,
  unacknowledgedNotificationsCount = 0,
  agentModeLabel,
  preferences,
  onChangePreferences,
  onOpenDrawer,
}: HeaderProps) {
  return (
    <header className="masthead">
      <div className="container masthead-inner">
        <div className="brand-group">
          <div className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 28 28" width="22" height="22" fill="none">
              <circle cx="14" cy="14" r="11.2" stroke="currentColor" strokeWidth="1.35" opacity="0.45" />
              <path
                d="M4.8 17.6C9.2 11.4 18.8 11.4 23.2 17.6"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
              />
              <circle cx="14" cy="12.2" r="2.25" fill="var(--accent-brass)" />
            </svg>
          </div>
          <div className="brand-text">
            <h1 className="brand-title">Outside-in Insights</h1>
            <span className="brand-subtitle">
              Executive Intelligence Briefing{agentModeLabel ? ` · ${agentModeLabel}` : ""}
            </span>
          </div>
        </div>

        <nav className="primary-nav" aria-label="Primary navigation">
          <button
            type="button"
            className="nav-tab"
            aria-current={activeView === "news" ? "page" : undefined}
            onClick={() => onSelectView("news")}
          >
            <Newspaper size={15} aria-hidden="true" />
            <span>Today&apos;s News</span>
            {unreachableCount > 0 && (
              <span
                className="nav-count-pill"
                aria-label={`${unreachableCount} unreachable site alerts`}
                title={`${unreachableCount} unreachable site alert${unreachableCount === 1 ? "" : "s"}`}
              >
                {unreachableCount}
              </span>
            )}
            {unacknowledgedNotificationsCount > 0 && (
              <span
                className="nav-count-pill nav-count-pill-system"
                aria-label={`${unacknowledgedNotificationsCount} unacknowledged system ${unacknowledgedNotificationsCount === 1 ? "notification" : "notifications"}`}
                title={`${unacknowledgedNotificationsCount} unacknowledged system ${unacknowledgedNotificationsCount === 1 ? "notification" : "notifications"}`}
              >
                {unacknowledgedNotificationsCount}
              </span>
            )}
          </button>

          <button
            type="button"
            className="nav-tab"
            aria-current={activeView === "actions" ? "page" : undefined}
            onClick={() => onSelectView("actions")}
          >
            <Briefcase size={15} aria-hidden="true" />
            <span>Actions Already Taken</span>
            {pendingActionsCount > 0 && (
              <span
                className="nav-count-pill badge-amber"
                aria-label={`${pendingActionsCount} pending ${pendingActionsCount === 1 ? "action" : "actions"} awaiting approval`}
                title={`${pendingActionsCount} pending ${pendingActionsCount === 1 ? "action" : "actions"} awaiting approval`}
              >
                {pendingActionsCount}
              </span>
            )}
          </button>

          <button
            type="button"
            className="nav-tab"
            aria-current={activeView === "podcast" ? "page" : undefined}
            onClick={() => onSelectView("podcast")}
          >
            <Headphones size={15} aria-hidden="true" />
            <span>Weekly Podcast</span>
            {podcastsCount > 0 && (
              <span
                className="nav-count-pill"
                aria-label={`${podcastsCount} podcast ${podcastsCount === 1 ? "episode" : "episodes"}`}
                title={`${podcastsCount} podcast ${podcastsCount === 1 ? "episode" : "episodes"}`}
              >
                {podcastsCount}
              </span>
            )}
          </button>

          <button
            type="button"
            className="nav-tab"
            aria-current={activeView === "sites" ? "page" : undefined}
            onClick={() => onSelectView("sites")}
          >
            <Globe size={15} aria-hidden="true" />
            <span>Trusted Sites</span>
            {suggestedSitesCount > 0 && (
              <span
                className="nav-count-pill"
                aria-label={`${suggestedSitesCount} suggested sites`}
                title={`${suggestedSitesCount} suggested site${suggestedSitesCount === 1 ? "" : "s"}`}
              >
                {suggestedSitesCount}
              </span>
            )}
          </button>
        </nav>

        <div className="masthead-actions">
          <button
            type="button"
            className="btn btn-sm"
            onClick={onOpenDrawer}
            aria-label="Open goals, instruction addendums, and agent loops drawer"
          >
            <Settings2 size={15} aria-hidden="true" />
            <span>Goals &amp; Loops</span>
          </button>

          <A11yControls preferences={preferences} onChange={onChangePreferences} />
        </div>
      </div>

      <svg
        className="masthead-horizon-wave"
        viewBox="0 0 1200 14"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <path
          className="masthead-horizon-path"
          d="M -40 9 C 280 2, 760 13, 1240 5"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.15"
        />
      </svg>
    </header>
  );
}
