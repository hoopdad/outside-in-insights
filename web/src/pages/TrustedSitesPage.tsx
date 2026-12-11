import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  ChevronDown,
  ChevronRight,
  Plus,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import { FeedbackCard } from "../components/FeedbackCard";
import { SiteCard } from "../components/SiteCard";
import { UnreachableBanner } from "../components/UnreachableBanner";
import type {
  NotificationAction,
  SiteRecord,
  SitesResponse,
} from "../types/api";

interface TrustedSitesPageProps {
  refreshToken: number;
  onCountsChange?: (counts: { suggested: number; unreachable: number }) => void;
  onDataMutated?: () => void;
}

export function TrustedSitesPage({
  refreshToken,
  onCountsChange,
  onDataMutated,
}: TrustedSitesPageProps) {
  const [data, setData] = useState<SitesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [busySiteId, setBusySiteId] = useState<string | null>(null);
  const [busyTrustLinksSiteId, setBusyTrustLinksSiteId] = useState<string | null>(null);
  const [showExcluded, setShowExcluded] = useState(false);

  const [showAddForm, setShowAddForm] = useState(false);
  const [newName, setNewName] = useState("");
  const [newUrl, setNewUrl] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [addingSite, setAddingSite] = useState(false);

  const loadSites = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await apiClient.getSites();
      setData(response);
      onCountsChange?.({
        suggested: response.suggested.length,
        unreachable: response.unreachable_alerts.length,
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to load trusted sites.");
    } finally {
      setLoading(false);
    }
  }, [onCountsChange]);

  useEffect(() => {
    void loadSites();
  }, [loadSites, refreshToken]);

  const handleDecision = async (site: SiteRecord, action: "include" | "exclude") => {
    setBusySiteId(site.id);
    setError(null);
    try {
      await apiClient.decideSite(site.id, action);
      setStatusMessage(
        action === "include"
          ? `${site.name} — Site included in allowed_domains for Web IQ search.`
          : `${site.name} — Site excluded from allowed_domains.`,
      );
      await loadSites();
      onDataMutated?.();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : `Failed to ${action} ${site.name}.`,
      );
    } finally {
      setBusySiteId(null);
    }
  };

  const handleToggleTrustLinks = async (site: SiteRecord, trustLinkedSites: boolean) => {
    setBusyTrustLinksSiteId(site.id);
    setError(null);
    try {
      const result = await apiClient.setSiteTrustLinks(site.id, trustLinkedSites);
      const autoCount = result.auto_trusted_children?.length ?? 0;
      const baseMessage =
        result.message?.trim() ||
        (trustLinkedSites
          ? `Enabled outbound link trust for ${site.name} — auto-approved linked domains will be added directly to allowed_domains.`
          : `Disabled outbound link trust for ${site.name}.`);
      const extraParts: string[] = [];
      if (autoCount > 0 && !baseMessage.includes(String(autoCount))) {
        extraParts.push(
          `${autoCount} linked ${autoCount === 1 ? "site" : "sites"} auto-trusted`,
        );
      }
      if (
        result.web_iq_synced &&
        !/allowed_domains|web iq/i.test(baseMessage)
      ) {
        extraParts.push("updated allowed_domains");
      }
      setStatusMessage(
        extraParts.length > 0 ? `${baseMessage} (${extraParts.join(" · ")})` : baseMessage,
      );
      await loadSites();
      onDataMutated?.();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : `Failed to update linked-site trust for ${site.name}.`,
      );
    } finally {
      setBusyTrustLinksSiteId(null);
    }
  };

  const handleAddSite = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!newName.trim() || !newUrl.trim() || addingSite) return;
    setAddingSite(true);
    setError(null);
    try {
      const result = await apiClient.addSite({
        name: newName.trim(),
        url: newUrl.trim(),
        description: newDescription.trim() || undefined,
      });
      setStatusMessage(
        `${result.site.name} — Site included in allowed_domains for Web IQ search.`,
      );
      setNewName("");
      setNewUrl("");
      setNewDescription("");
      setShowAddForm(false);
      await loadSites();
      onDataMutated?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to add trusted site.");
    } finally {
      setAddingSite(false);
    }
  };

  const handleUnreachableAction = async (siteId: string, action: NotificationAction) => {
    setError(null);
    try {
      const res = await apiClient.actOnUnreachableAlert(siteId, action);
      setStatusMessage(res.message);
      await loadSites();
      onDataMutated?.();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : "Unable to process unreachable-site decision.",
      );
    }
  };

  const trustedCount = data?.trusted.length ?? 0;
  const suggestedCount = data?.suggested.length ?? 0;
  const excludedCount = data?.excluded.length ?? 0;
  const syncStatus = data?.web_iq_sync_status;

  return (
    <div className="page-stack">
      <div className="section-header">
        <div>
          <h2 className="section-title">Trusted Sites</h2>
          <p className="section-lead">
            Manage the trusted domains passed to Foundry <code>web_search</code> (
            <code>allowed_domains</code>) for News Scout sweeps, and review candidate sources
            discovered via open companion search and outbound links.
          </p>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.55rem" }}>
          {syncStatus && (
            <span
              className={`badge ${syncStatus.synced ? "badge-success" : "badge-amber"}`}
              title={syncStatus.message || syncStatus.detail}
            >
              <ShieldCheck size={13} aria-hidden="true" />
              Web IQ allowed_domains • {trustedCount} active{" "}
              {trustedCount === 1 ? "domain" : "domains"}
            </span>
          )}

          <button
            type="button"
            className="btn btn-primary btn-sm"
            aria-expanded={showAddForm}
            onClick={() => setShowAddForm((prev) => !prev)}
          >
            <Plus size={14} aria-hidden="true" />
            <span>Add Trusted Site</span>
          </button>
        </div>
      </div>

      <div className="live-region-slot" aria-live="polite" aria-atomic="true">
        {statusMessage && (
          <div className="live-notice">
            <span>{statusMessage}</span>
            <button
              type="button"
              className="btn-icon"
              aria-label="Dismiss confirmation"
              onClick={() => setStatusMessage(null)}
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        )}
      </div>

      {error && (
        <div className="live-notice live-notice-error" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-sm" onClick={() => void loadSites()}>
            Retry
          </button>
        </div>
      )}

      {showAddForm && (
        <form className="add-site-form" onSubmit={handleAddSite} aria-label="Add trusted site">
          <div className="form-field">
            <label htmlFor="add-site-name" className="form-label">
              Publication Name
            </label>
            <input
              id="add-site-name"
              type="text"
              className="text-input"
              required
              placeholder="e.g., Artemis Reinsurance News"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
            />
          </div>

          <div className="form-field">
            <label htmlFor="add-site-url" className="form-label">
              Public HTTPS URL
            </label>
            <input
              id="add-site-url"
              type="url"
              className="text-input"
              required
              placeholder="https://example.org/news"
              value={newUrl}
              onChange={(e) => setNewUrl(e.target.value)}
            />
          </div>

          <div className="form-field">
            <label htmlFor="add-site-desc" className="form-label">
              Description (optional)
            </label>
            <input
              id="add-site-desc"
              type="text"
              className="text-input"
              placeholder="Why this source is trusted"
              value={newDescription}
              onChange={(e) => setNewDescription(e.target.value)}
            />
          </div>

          <div style={{ display: "flex", gap: "0.45rem" }}>
            <button type="submit" className="btn btn-primary" disabled={addingSite}>
              {addingSite ? "Adding…" : "Add to allowed_domains"}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => setShowAddForm(false)}
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {data && data.unreachable_alerts.length > 0 && (
        <UnreachableBanner
          alerts={data.unreachable_alerts}
          onAction={handleUnreachableAction}
        />
      )}

      {loading && !data ? (
        <div className="state-card" role="status">
          Loading Web IQ allowed_domains trusted sites and candidate discoveries…
        </div>
      ) : (
        <>
          <section aria-labelledby="active-sites-heading" className="page-stack" style={{ gap: "0.95rem" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
              <h3 id="active-sites-heading" className="drawer-title">
                Active Trusted Sites (allowed_domains)
              </h3>
              <span className="badge badge-teal">{trustedCount} in allowed_domains</span>
            </div>

            {trustedCount === 0 ? (
              <div className="state-card">
                No active trusted sites yet. Add a public site above or include a suggested source
                in allowed_domains below.
              </div>
            ) : (
              <div className="sites-grid">
                {(data?.trusted ?? []).map((site) => (
                  <SiteCard
                    key={site.id}
                    site={site}
                    busy={busySiteId === site.id}
                    trustLinksBusy={busyTrustLinksSiteId === site.id}
                    onExclude={(target) => void handleDecision(target, "exclude")}
                    onToggleTrustLinks={(target, enabled) =>
                      void handleToggleTrustLinks(target, enabled)
                    }
                  />
                ))}
              </div>
            )}
          </section>

          <section aria-labelledby="suggested-sites-heading" className="page-stack" style={{ gap: "0.95rem" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
              <h3 id="suggested-sites-heading" className="drawer-title">
                Suggested by Trusted Source Scout
              </h3>
              <span className="badge badge-cobalt">
                <Sparkles size={12} aria-hidden="true" />
                {suggestedCount} pending review
              </span>
            </div>

            {suggestedCount === 0 ? (
              <div className="state-card">
                All discovered sites have been reviewed. Run News Scout or Trusted Source Scout to
                evaluate new companion search and outbound-link candidates.
              </div>
            ) : (
              <div className="sites-grid">
                {(data?.suggested ?? []).map((site) => (
                  <SiteCard
                    key={site.id}
                    site={site}
                    busy={busySiteId === site.id}
                    onInclude={(target) => void handleDecision(target, "include")}
                    onExclude={(target) => void handleDecision(target, "exclude")}
                  />
                ))}
              </div>
            )}
          </section>

          <section aria-labelledby="excluded-sites-toggle" className="page-stack" style={{ gap: "0.75rem" }}>
            <div>
              <button
                id="excluded-sites-toggle"
                type="button"
                className="collapsible-toggle"
                aria-expanded={showExcluded}
                aria-controls="excluded-sites-panel"
                onClick={() => setShowExcluded((prev) => !prev)}
              >
                {showExcluded ? (
                  <ChevronDown size={16} aria-hidden="true" />
                ) : (
                  <ChevronRight size={16} aria-hidden="true" />
                )}
                <span>Excluded Sites ({excludedCount})</span>
              </button>
            </div>

            {showExcluded && (
              <div id="excluded-sites-panel">
                {excludedCount === 0 ? (
                  <div className="state-card">No sites are currently excluded.</div>
                ) : (
                  <div className="sites-grid">
                    {(data?.excluded ?? []).map((site) => (
                      <SiteCard
                        key={site.id}
                        site={site}
                        busy={busySiteId === site.id}
                        onInclude={(target) => void handleDecision(target, "include")}
                      />
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>
        </>
      )}

      <FeedbackCard targetType="adhoc" alwaysExpanded />
    </div>
  );
}
