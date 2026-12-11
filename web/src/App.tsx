import { useCallback, useEffect, useLayoutEffect, useState } from "react";
import { apiClient } from "./api/client";
import {
  GoalsAndWorkflowsDrawer,
  type DrawerTab,
} from "./components/GoalsAndWorkflowsDrawer";
import { Header, type PrimaryView } from "./components/Header";
import { TodaysNewsPage } from "./pages/TodaysNewsPage";
import { TrustedSitesPage } from "./pages/TrustedSitesPage";
import { WeeklyPodcastPage } from "./pages/WeeklyPodcastPage";
import type {
  A11yPreferences,
  HeadlineFontMode,
  MotionMode,
  TextSizeMode,
  ThemeMode,
} from "./types/api";

const PREFS_STORAGE_KEY = "outside-in-a11y-prefs";

function readInitialPreferences(): A11yPreferences {
  const prefersDark =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches;
  const prefersReduced =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const fallback: A11yPreferences = {
    theme: prefersDark ? "dark" : "light",
    textSize: "standard",
    motion: prefersReduced ? "reduced" : "standard",
    headlineFont: "editorial",
  };

  try {
    const raw = window.localStorage.getItem(PREFS_STORAGE_KEY);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw) as Partial<A11yPreferences>;
    const validThemes: ThemeMode[] = ["light", "dark", "high-contrast"];
    const validSizes: TextSizeMode[] = ["standard", "large", "xlarge"];
    const validMotions: MotionMode[] = ["standard", "reduced"];
    const validHeadlines: HeadlineFontMode[] = ["editorial", "hyperlegible"];

    return {
      theme: parsed.theme && validThemes.includes(parsed.theme) ? parsed.theme : fallback.theme,
      textSize:
        parsed.textSize && validSizes.includes(parsed.textSize)
          ? parsed.textSize
          : fallback.textSize,
      motion:
        parsed.motion && validMotions.includes(parsed.motion) ? parsed.motion : fallback.motion,
      headlineFont:
        parsed.headlineFont && validHeadlines.includes(parsed.headlineFont)
          ? parsed.headlineFont
          : fallback.headlineFont,
    };
  } catch {
    return fallback;
  }
}

export function App() {
  const [activeView, setActiveView] = useState<PrimaryView>("news");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerInitialTab, setDrawerInitialTab] = useState<DrawerTab>("goals");
  const [preferences, setPreferences] = useState<A11yPreferences>(readInitialPreferences);
  const [podcastsCount, setPodcastsCount] = useState(0);
  const [suggestedSitesCount, setSuggestedSitesCount] = useState(0);
  const [unreachableCount, setUnreachableCount] = useState(0);
  const [unacknowledgedNotificationsCount, setUnacknowledgedNotificationsCount] = useState(0);
  const [agentModeLabel, setAgentModeLabel] = useState<string | undefined>(undefined);
  const [refreshToken, setRefreshToken] = useState(0);

  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = preferences.theme;
    root.dataset.textSize = preferences.textSize;
    root.dataset.motion = preferences.motion;
    root.dataset.headlineFont = preferences.headlineFont;
    try {
      window.localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(preferences));
    } catch {
      // Ignore storage quota / privacy mode errors
    }
  }, [preferences]);

  const loadSummaryCounts = useCallback(async () => {
    try {
      const status = await apiClient.getStatus();
      setPodcastsCount(status.counts.podcasts ?? 0);
      setSuggestedSitesCount(status.counts.suggested_sites);
      setUnreachableCount(status.counts.unreachable_alerts);
      setUnacknowledgedNotificationsCount(
        status.unacknowledged_notifications ??
          status.system_health?.unacknowledged_notifications ??
          0,
      );
      setAgentModeLabel(
        status.agent_mode === "real" ? "Foundry Live" : "Deterministic Local Mode",
      );
    } catch {
      // Non-blocking: pages also fetch their own primary data
    }
  }, []);

  useEffect(() => {
    void loadSummaryCounts();
  }, [loadSummaryCounts, refreshToken]);

  const triggerRefresh = useCallback(() => {
    setRefreshToken((n) => n + 1);
  }, []);

  const handleSiteCountsChange = useCallback(
    (counts: { suggested: number; unreachable: number }) => {
      setSuggestedSitesCount(counts.suggested);
      setUnreachableCount(counts.unreachable);
    },
    [],
  );

  return (
    <div className="app-shell">
      <div className="ambient-light-veil" aria-hidden="true" />
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>

      <Header
        activeView={activeView}
        onSelectView={setActiveView}
        podcastsCount={podcastsCount}
        suggestedSitesCount={suggestedSitesCount}
        unreachableCount={unreachableCount}
        unacknowledgedNotificationsCount={unacknowledgedNotificationsCount}
        agentModeLabel={agentModeLabel}
        preferences={preferences}
        onChangePreferences={setPreferences}
        onOpenDrawer={() => {
          setDrawerInitialTab("goals");
          setDrawerOpen(true);
        }}
      />

      <main id="main-content" className="main-content" tabIndex={-1}>
        <div className="container">
          {activeView === "news" && (
            <TodaysNewsPage
              refreshToken={refreshToken}
              onUnreachableCountChange={setUnreachableCount}
              onSystemNotificationsCountChange={setUnacknowledgedNotificationsCount}
              onDataMutated={triggerRefresh}
              onOpenGoalsAndLoops={() => {
                setDrawerInitialTab("loops");
                setDrawerOpen(true);
              }}
            />
          )}
          {activeView === "podcast" && (
            <WeeklyPodcastPage
              refreshToken={refreshToken}
              onEpisodesCountChange={setPodcastsCount}
              onDataMutated={triggerRefresh}
            />
          )}
          {activeView === "sites" && (
            <TrustedSitesPage
              refreshToken={refreshToken}
              onCountsChange={handleSiteCountsChange}
              onDataMutated={triggerRefresh}
            />
          )}
        </div>
      </main>

      <footer className="site-footer">
        <div className="container footer-inner">
          <span>
            Outside-in Insights • Connected AI Agents with Microsoft Foundry, Foundry IQ, Web IQ
            &amp; Decision-1.1
          </span>
          <span className="mono">v{__APP_VERSION__}</span>
        </div>
      </footer>

      <GoalsAndWorkflowsDrawer
        open={drawerOpen}
        initialTab={drawerInitialTab}
        onClose={() => setDrawerOpen(false)}
        onDataMutated={triggerRefresh}
      />
    </div>
  );
}

export default App;
