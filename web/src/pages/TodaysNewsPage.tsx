import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ChevronLeft, ChevronRight, Newspaper, Search, Settings2, X } from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import { ArticleCard } from "../components/ArticleCard";
import { FeedbackCard } from "../components/FeedbackCard";
import { HeroBanner } from "../components/HeroBanner";
import { SystemNotificationsBanner } from "../components/SystemNotificationsBanner";
import { UnreachableBanner } from "../components/UnreachableBanner";
import type {
  ArticlesResponse,
  NotificationAction,
  ResearchArticle,
  UserNotification,
} from "../types/api";
import type { ActionsFilterTarget } from "./ActionsAlreadyTakenPage";

interface TodaysNewsPageProps {
  refreshToken: number;
  onUnreachableCountChange?: (count: number) => void;
  onSystemNotificationsCountChange?: (count: number) => void;
  onDataMutated?: () => void;
  onOpenGoalsAndLoops?: () => void;
  onOpenActions?: (target: ActionsFilterTarget) => void;
  focusArticleId?: string | null;
  onFocusArticleHandled?: () => void;
}

interface NotificationsState {
  items: UserNotification[];
  unacknowledgedCount: number | null;
}

interface ErrorState {
  message: string;
  retry: (() => Promise<void>) | null;
}

const PAGE_SIZE = 5;

function removeNotifications(
  prev: NotificationsState,
  predicate: (item: UserNotification) => boolean,
): NotificationsState {
  const nextItems = prev.items.filter(predicate);
  const removedCount = prev.items.length - nextItems.length;
  return {
    items: nextItems,
    unacknowledgedCount:
      prev.unacknowledgedCount !== null
        ? Math.max(0, prev.unacknowledgedCount - removedCount)
        : nextItems.length,
  };
}

export function TodaysNewsPage({
  refreshToken,
  onUnreachableCountChange,
  onSystemNotificationsCountChange,
  onDataMutated,
  onOpenGoalsAndLoops,
  onOpenActions,
  focusArticleId = null,
  onFocusArticleHandled,
}: TodaysNewsPageProps) {
  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [data, setData] = useState<ArticlesResponse | null>(null);
  const [actionCountsBySource, setActionCountsBySource] = useState<Record<string, number>>({});
  const [notificationsState, setNotificationsState] = useState<NotificationsState>({
    items: [],
    unacknowledgedCount: null,
  });
  const [loading, setLoading] = useState(true);
  const [errorState, setErrorState] = useState<ErrorState | null>(null);
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);
  const [highlightedId, setHighlightedId] = useState<string | null>(null);
  const [linkedArticle, setLinkedArticle] = useState<ResearchArticle | null>(null);

  const systemNotifications = notificationsState.items;

  const loadArticles = useCallback(async () => {
    setLoading(true);
    setErrorState(null);
    try {
      const response = await apiClient.getArticles({
        page,
        pageSize: PAGE_SIZE,
        search: appliedSearch,
      });
      setData(response);
      onUnreachableCountChange?.(response.unreachable_alerts.length);
    } catch (err) {
      setErrorState({
        message:
          err instanceof ApiError
            ? err.detail
            : "Unable to load today's research briefings.",
        retry: null,
      });
    } finally {
      setLoading(false);
    }
  }, [page, appliedSearch, onUnreachableCountChange]);

  const loadSystemNotifications = useCallback(async () => {
    try {
      const res = await apiClient.fetchNotifications(false);
      setNotificationsState({
        items: res.notifications,
        unacknowledgedCount: res.unacknowledged_count,
      });
    } catch {
      // Non-blocking: primary news briefings still render if notifications fail
    }
  }, []);

  useEffect(() => {
    void loadArticles();
  }, [loadArticles, refreshToken]);

  useEffect(() => {
    void loadSystemNotifications();
  }, [loadSystemNotifications, refreshToken]);

  useEffect(() => {
    let cancelled = false;
    apiClient
      .getActions()
      .then((res) => {
        if (!cancelled && res?.counts_by_source && typeof res.counts_by_source === "object") {
          setActionCountsBySource(res.counts_by_source);
        }
      })
      .catch(() => {
        // Non-blocking: briefings still render if /api/actions is unavailable
      });
    return () => {
      cancelled = true;
    };
  }, [refreshToken]);

  useEffect(() => {
    if (notificationsState.unacknowledgedCount !== null) {
      onSystemNotificationsCountChange?.(notificationsState.unacknowledgedCount);
    }
  }, [notificationsState.unacknowledgedCount, onSystemNotificationsCountChange]);

  const handleAcknowledgeNotification = async (notificationId: string): Promise<void> => {
    setErrorState(null);
    try {
      await apiClient.acknowledgeNotification(notificationId);
      setNotificationsState((prev) =>
        removeNotifications(prev, (item) => item.id !== notificationId),
      );
      setBannerMessage("System notification acknowledged.");
      onDataMutated?.();
    } catch (err) {
      setErrorState({
        message:
          err instanceof ApiError
            ? err.detail
            : "Could not acknowledge system notification.",
        retry: () => handleAcknowledgeNotification(notificationId),
      });
    }
  };

  const handleRevertNotification = async (notificationId: string): Promise<void> => {
    setErrorState(null);
    try {
      const res = await apiClient.revertNotification(notificationId);
      setNotificationsState((prev) =>
        removeNotifications(prev, (item) => item.id !== notificationId),
      );
      setBannerMessage(
        res.reverted_rule
          ? `Reverted auto-refined instruction rule (${res.reverted_rule.id}) and deactivated addendum.`
          : "Reverted instruction update notification.",
      );
      onDataMutated?.();
    } catch (err) {
      setErrorState({
        message:
          err instanceof ApiError
            ? err.detail
            : "Could not revert auto-refined instruction rule.",
        retry: () => handleRevertNotification(notificationId),
      });
    }
  };

  const handleRequeueDevelopment = async (
    developmentId: string,
    notificationId: string,
  ): Promise<void> => {
    setErrorState(null);
    try {
      const res = await apiClient.requeueDevelopment(developmentId);
      setNotificationsState((prev) =>
        removeNotifications(
          prev,
          (item) =>
            item.id !== notificationId &&
            item.development_id !== developmentId &&
            item.details?.development_id !== developmentId,
        ),
      );
      setBannerMessage(res.message || `Development '${developmentId}' requeued for drafting.`);
      onDataMutated?.();
    } catch (err) {
      setErrorState({
        message:
          err instanceof ApiError
            ? err.detail
            : "Could not requeue quarantined development.",
        retry: () => handleRequeueDevelopment(developmentId, notificationId),
      });
    }
  };

  const handleRequeueCrawlItem = async (
    itemId: string,
    notificationId: string,
  ): Promise<void> => {
    setErrorState(null);
    try {
      await apiClient.requeueCrawlItem(itemId);
      await apiClient.acknowledgeNotification(notificationId).catch(() => undefined);
      setNotificationsState((prev) =>
        removeNotifications(prev, (item) => item.id !== notificationId),
      );
      setBannerMessage(`Crawl item '${itemId}' requeued for processing.`);
      onDataMutated?.();
    } catch (err) {
      setErrorState({
        message:
          err instanceof ApiError
            ? err.detail
            : "Could not requeue quarantined crawl item.",
        retry: () => handleRequeueCrawlItem(itemId, notificationId),
      });
    }
  };

  const handleRequeueActionReview = async (
    reviewId: string,
    notificationId: string,
  ): Promise<void> => {
    setErrorState(null);
    try {
      const res = await apiClient.requeueActionReview(reviewId);
      await apiClient.acknowledgeNotification(notificationId).catch(() => undefined);
      setNotificationsState((prev) =>
        removeNotifications(
          prev,
          (item) =>
            item.id !== notificationId &&
            item.action_review_id !== reviewId &&
            item.details?.action_review_id !== reviewId &&
            item.details?.review_id !== reviewId,
        ),
      );
      setBannerMessage(res.message || `Action review '${reviewId}' requeued for processing.`);
      onDataMutated?.();
    } catch (err) {
      setErrorState({
        message:
          err instanceof ApiError
            ? err.detail
            : "Could not requeue quarantined action review.",
        retry: () => handleRequeueActionReview(reviewId, notificationId),
      });
    }
  };

  const handleSearchSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setPage(1);
    setAppliedSearch(searchInput.trim());
  };

  const handleClearSearch = () => {
    setSearchInput("");
    setAppliedSearch("");
    setPage(1);
  };

  const handleUnreachableAction = async (
    siteId: string,
    action: NotificationAction,
  ): Promise<void> => {
    setErrorState(null);
    try {
      const res = await apiClient.actOnUnreachableAlert(siteId, action);
      setBannerMessage(res.message);
      setData((prev) =>
        prev ? { ...prev, unreachable_alerts: res.unreachable_alerts } : prev,
      );
      onUnreachableCountChange?.(res.unreachable_alerts.length);
      onDataMutated?.();
    } catch (err) {
      setErrorState({
        message:
          err instanceof ApiError
            ? err.detail
            : "Could not apply unreachable-site action.",
        retry: () => handleUnreachableAction(siteId, action),
      });
    }
  };

  const handleSelectRelatedArticle = useCallback(async (articleId: string): Promise<void> => {
    setErrorState(null);
    const existingEl = document.getElementById(`article-${articleId}`);
    if (existingEl) {
      setHighlightedId(articleId);
      existingEl.scrollIntoView?.({ behavior: "smooth", block: "start" });
      return;
    }

    try {
      const fetched = await apiClient.getArticle(articleId);
      setLinkedArticle(fetched);
      setHighlightedId(fetched.id);
    } catch (err) {
      setErrorState({
        message:
          err instanceof ApiError
            ? err.detail
            : "Unable to open the linked Foundry IQ report.",
        retry: () => handleSelectRelatedArticle(articleId),
      });
    }
  }, []);

  useEffect(() => {
    if (!focusArticleId || loading || !data) return;
    void handleSelectRelatedArticle(focusArticleId);
    onFocusArticleHandled?.();
  }, [focusArticleId, loading, data, handleSelectRelatedArticle, onFocusArticleHandled]);

  const handleSelectStoryParent = async (
    parentArticleId?: string | null,
    parentDevelopmentId?: string | null,
  ) => {
    if (parentArticleId) {
      await handleSelectRelatedArticle(parentArticleId);
      return;
    }
    if (!parentDevelopmentId) return;

    const loadedArticles = [
      ...(data?.top_story ? [data.top_story] : []),
      ...(data?.items ?? []),
    ];
    const matchingLoaded = loadedArticles.find(
      (item) => item.development_id === parentDevelopmentId || item.id === parentDevelopmentId,
    );
    if (matchingLoaded) {
      await handleSelectRelatedArticle(matchingLoaded.id);
      return;
    }

    try {
      const dev = await apiClient.getDevelopment(parentDevelopmentId);
      if (dev.article_id) {
        await handleSelectRelatedArticle(dev.article_id);
        return;
      }
      setBannerMessage(`Earlier development "${dev.title}" has not been drafted as an article yet.`);
    } catch {
      await handleSelectRelatedArticle(parentDevelopmentId);
    }
  };

  const articles = data?.items ?? [];
  const topStory =
    !appliedSearch && page === 1 && data?.top_story ? data.top_story : null;
  const feedItems = articles.filter(
    (item) => !topStory || item.id !== topStory.id,
  );
  const isFreshEmptyState =
    !appliedSearch && !topStory && articles.length === 0 && (data?.total_items ?? 0) === 0;
  const totalPages = Math.max(1, data?.total_pages ?? 1);
  const pageNumbers = Array.from({ length: totalPages }, (_, index) => index + 1);

  return (
    <div className="page-stack">
      <div className="live-region-slot" aria-live="polite" aria-atomic="true">
        {bannerMessage && (
          <div className="live-notice">
            <span>{bannerMessage}</span>
            <button
              type="button"
              className="btn-icon"
              aria-label="Dismiss status notice"
              onClick={() => setBannerMessage(null)}
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        )}
      </div>

      <HeroBanner />

      {systemNotifications.length > 0 && (
        <SystemNotificationsBanner
          notifications={systemNotifications}
          onAcknowledge={handleAcknowledgeNotification}
          onRevert={handleRevertNotification}
          onRequeueDevelopment={handleRequeueDevelopment}
          onRequeueCrawl={handleRequeueCrawlItem}
          onRequeueActionReview={handleRequeueActionReview}
        />
      )}

      {data && data.unreachable_alerts.length > 0 && (
        <UnreachableBanner
          alerts={data.unreachable_alerts}
          onAction={handleUnreachableAction}
        />
      )}

      {errorState && (
        <div className="live-notice live-notice-error" role="alert">
          <span>{errorState.message}</span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void (errorState.retry ?? loadArticles)()}
          >
            Retry
          </button>
        </div>
      )}

      {loading && !data ? (
        <div className="state-card" role="status">
          Loading today&apos;s Outside-in Intelligence briefings…
        </div>
      ) : (
        <>
          {topStory && (
            <section aria-labelledby="top-story-section-heading">
              <div className="section-header section-header-compact">
                <h2 id="top-story-section-heading" className="section-title">
                  Top Story of the Day
                </h2>
                <span className="section-meta-note">
                  Ranked by Breadth of Impact &amp; Novelty
                </span>
              </div>

              <ArticleCard
                article={topStory}
                variant="top-story"
                highlighted={highlightedId === topStory.id}
                actionCount={actionCountsBySource[topStory.id] ?? 0}
                onOpenActions={onOpenActions}
                onSelectRelatedArticle={handleSelectRelatedArticle}
                onSelectStoryParent={handleSelectStoryParent}
              />
            </section>
          )}

          {linkedArticle && (
            <section aria-labelledby="linked-report-heading">
              <div className="section-header section-header-compact">
                <h2 id="linked-report-heading" className="section-title">
                  Linked Research Report
                </h2>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setLinkedArticle(null)}
                >
                  <X size={14} aria-hidden="true" />
                  <span>Close linked report</span>
                </button>
              </div>
              <ArticleCard
                article={linkedArticle}
                variant="feed"
                highlighted
                actionCount={actionCountsBySource[linkedArticle.id] ?? 0}
                onOpenActions={onOpenActions}
                onSelectRelatedArticle={handleSelectRelatedArticle}
                onSelectStoryParent={handleSelectStoryParent}
              />
            </section>
          )}

          <section aria-labelledby="briefings-feed-heading" className="page-stack" style={{ gap: "1.15rem" }}>
            <div className="section-header">
              <div>
                <h2 id="briefings-feed-heading" className="section-title">
                  Today&apos;s News
                </h2>
                <p className="section-lead">
                  Switch any brief between 2 Sentences, 2 Paragraphs, 2 Pages, and References to
                  inspect full context, primary source citations, and Foundry IQ connections.
                </p>
              </div>

              <form className="feed-toolbar" role="search" onSubmit={handleSearchSubmit}>
                <div className="search-box">
                  <Search size={15} className="search-icon" aria-hidden="true" />
                  <label htmlFor="briefing-search-input" className="sr-only">
                    Filter research briefings
                  </label>
                  <input
                    id="briefing-search-input"
                    type="search"
                    className="text-input search-input"
                    placeholder="Filter briefings by topic or title…"
                    value={searchInput}
                    onChange={(event) => setSearchInput(event.target.value)}
                  />
                </div>
                <button type="submit" className="btn btn-sm">
                  Search
                </button>
                {appliedSearch && (
                  <button
                    type="button"
                    className="btn btn-subtle btn-sm"
                    onClick={handleClearSearch}
                  >
                    Clear
                  </button>
                )}
              </form>
            </div>

            {isFreshEmptyState ? (
              <div
                className="state-card empty-news-card"
                role="region"
                aria-label="No research articles published yet"
              >
                <div className="empty-news-icon" aria-hidden="true">
                  <Newspaper size={26} />
                </div>
                <h3 className="empty-news-title">No research briefings published yet</h3>
                <p className="empty-news-copy">
                  No mock or demo articles are seeded in this deployment. Every brief is discovered
                  live across your trusted Web IQ <code>allowed_domains</code> by{" "}
                  <strong>News Scout</strong> and synthesized offline from the Evidence Ledger &amp;
                  Foundry IQ Research KB by <strong>Research Author</strong>.
                </p>
                <p className="empty-news-schedule">
                  Open <strong>Goals &amp; Loops</strong> to trigger News Scout and Research Author
                  immediately, or wait for the next 5-minute Foundry Routine tick (1 due goal
                  facet/run with 24h cooldown; offline clustering or 1 development/run).
                </p>
                {onOpenGoalsAndLoops && (
                  <div className="empty-news-actions">
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={onOpenGoalsAndLoops}
                    >
                      <Settings2 size={15} aria-hidden="true" />
                      <span>Open Goals &amp; Loops</span>
                    </button>
                  </div>
                )}
              </div>
            ) : feedItems.length === 0 ? (
              <div className="state-card">
                {topStory && !appliedSearch
                  ? "Today's Top Story is highlighted above. Additional briefings will appear here after the next Research Author run."
                  : `No briefings matched "${appliedSearch}".`}
              </div>
            ) : (
              <div className="page-stack" style={{ gap: "1.1rem" }}>
                {feedItems.map((article) => (
                  <ArticleCard
                    key={article.id}
                    article={article}
                    variant="feed"
                    highlighted={highlightedId === article.id}
                    actionCount={actionCountsBySource[article.id] ?? 0}
                    onOpenActions={onOpenActions}
                    onSelectRelatedArticle={handleSelectRelatedArticle}
                    onSelectStoryParent={handleSelectStoryParent}
                  />
                ))}
              </div>
            )}

            {data && data.total_items > 0 && (
              <nav className="pagination-bar" aria-label="Briefings pagination">
                <span className="pagination-summary">
                  Page {data.page} of {totalPages} • {data.total_items}{" "}
                  {data.total_items === 1 ? "brief" : "briefs"}
                </span>

                <div className="pagination-controls">
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={!data.has_prev || page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                  >
                    <ChevronLeft size={14} aria-hidden="true" />
                    <span>Previous</span>
                  </button>

                  {pageNumbers.map((num) => (
                    <button
                      key={num}
                      type="button"
                      className="btn btn-sm page-btn"
                      aria-current={num === data.page ? "page" : undefined}
                      aria-label={`Page ${num}`}
                      onClick={() => setPage(num)}
                    >
                      {num}
                    </button>
                  ))}

                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={!data.has_next || page >= totalPages}
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  >
                    <span>Next</span>
                    <ChevronRight size={14} aria-hidden="true" />
                  </button>
                </div>
              </nav>
            )}
          </section>
        </>
      )}

      <FeedbackCard targetType="adhoc" alwaysExpanded />
    </div>
  );
}
