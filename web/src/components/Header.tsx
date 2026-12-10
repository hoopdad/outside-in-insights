import { Compass, Globe, Newspaper, Settings2 } from "lucide-react";
import type { A11yPreferences } from "../types/api";
import { A11yControls } from "./A11yControls";

export type PrimaryView = "news" | "sites";

interface HeaderProps {
  activeView: PrimaryView;
  onSelectView: (view: PrimaryView) => void;
  suggestedSitesCount: number;
  unreachableCount: number;
  agentModeLabel?: string;
  preferences: A11yPreferences;
  onChangePreferences: (next: A11yPreferences) => void;
  onOpenDrawer: () => void;
}

export function Header({
  activeView,
  onSelectView,
  suggestedSitesCount,
  unreachableCount,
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
            <Compass size={20} />
          </div>
          <div className="brand-text">
            <h1 className="brand-title">Outside-in Insights</h1>
            <span className="brand-subtitle">
              Executive Intelligence Briefing{agentModeLabel ? ` • ${agentModeLabel}` : ""}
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
    </header>
  );
}
