import { useId, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ExternalLink,
  FileSearch,
  PlusCircle,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import type { FeedbackRecord, RiskLevel, SiteRecord } from "../types/api";
import { formatDateTime, isSafeHttpUrl, normalizeScorePercent } from "../utils/format";
import { FeedbackCard, FeedbackToggleButton } from "./FeedbackCard";

interface SiteCardProps {
  site: SiteRecord;
  busy?: boolean;
  onInclude?: (site: SiteRecord) => void;
  onExclude?: (site: SiteRecord) => void;
  onFeedbackRecorded?: (record: FeedbackRecord) => void;
}

function getAiSlopBadge(risk: RiskLevel): { label: string; className: string } {
  if (risk === "low") return { label: "Low AI-Slop Risk", className: "badge badge-success" };
  if (risk === "medium") return { label: "Moderate AI-Slop Risk", className: "badge badge-amber" };
  return { label: "High AI-Slop Risk", className: "badge badge-danger" };
}

function getPlagiarismBadge(risk: RiskLevel): { label: string; className: string } {
  if (risk === "low")
    return { label: "Original Content Verified", className: "badge badge-success" };
  if (risk === "medium")
    return { label: "Moderate Plagiarism Risk", className: "badge badge-amber" };
  return { label: "High Plagiarism Risk", className: "badge badge-danger" };
}

export function SiteCard({
  site,
  busy = false,
  onInclude,
  onExclude,
  onFeedbackRecorded,
}: SiteCardProps) {
  const uid = useId();
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const feedbackPanelId = `${uid}-feedback`;

  const isSuggested = site.status === "suggested";
  const isTrusted = site.status === "trusted";
  const isExcluded = site.status === "excluded";
  const isUnreachable = site.paused || site.consecutive_error_days >= 3;
  const relevancePct = normalizeScorePercent(site.goal_relevance_score);
  const aiSlop = getAiSlopBadge(site.ai_slop_risk);
  const plagiarism = getPlagiarismBadge(site.plagiarism_risk);
  const safeHref = isSafeHttpUrl(site.url) ? site.url : null;

  return (
    <article
      className={`site-card ${isSuggested ? "site-card-suggested" : ""}`}
      aria-labelledby={`${uid}-name`}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: "0.7rem" }}>
        <div className="site-card-header">
          <div style={{ minWidth: 0 }}>
            <h3 id={`${uid}-name`} className="site-title">
              {site.name}
            </h3>
            {safeHref ? (
              <a
                href={safeHref}
                target="_blank"
                rel="noopener noreferrer"
                className="site-domain"
              >
                {site.domain}{" "}
                <ExternalLink
                  size={12}
                  aria-hidden="true"
                  style={{ verticalAlign: "middle" }}
                />
              </a>
            ) : (
              <span className="site-domain">{site.domain}</span>
            )}
          </div>

          <FeedbackToggleButton
            expanded={feedbackOpen}
            onToggle={() => setFeedbackOpen((prev) => !prev)}
            targetLabel={site.name}
            controlsId={feedbackPanelId}
          />
        </div>

        {site.description && <p className="site-desc">{site.description}</p>}

        {isTrusted && (
          <div className="site-metrics-row">
            {site.in_web_iq && (
              <span className="badge badge-teal">
                <ShieldCheck size={12} aria-hidden="true" />
                Web IQ Active
              </span>
            )}
            {isUnreachable ? (
              <span className="badge badge-danger">
                <AlertTriangle size={12} aria-hidden="true" />
                Paused • {site.consecutive_error_days}d unreachable
              </span>
            ) : (
              <span className="badge badge-success">
                <CheckCircle2 size={12} aria-hidden="true" />
                Healthy
              </span>
            )}
            <span className="badge badge-neutral">
              <FileSearch size={12} aria-hidden="true" />
              {site.pages_visited_count}{" "}
              {site.pages_visited_count === 1 ? "page" : "pages"} crawled
            </span>
          </div>
        )}

        {isSuggested && (
          <>
            <div className="site-metrics-row">
              <span className="badge badge-cobalt">
                <Sparkles size={12} aria-hidden="true" />
                Goal Relevance {relevancePct}%
              </span>
              <span className={aiSlop.className}>{aiSlop.label}</span>
              <span className={plagiarism.className}>{plagiarism.label}</span>
            </div>

            {site.discovered_from && (
              <div className="site-provenance">
                Discovered via link from <span className="mono">{site.discovered_from}</span>
              </div>
            )}
          </>
        )}

        {isExcluded && (
          <div className="site-metrics-row">
            <span className="badge badge-neutral">Excluded from Web IQ</span>
          </div>
        )}

        {isTrusted && (
          <div className="article-meta">
            <span className="article-meta-item">
              <Clock size={13} aria-hidden="true" />
              Last visited: {formatDateTime(site.last_visited_at)}
            </span>
          </div>
        )}

        {site.notes && <p className="feedback-hint">{site.notes}</p>}
      </div>

      <div>
        <div className="site-card-footer">
          <div className="site-actions">
            {isSuggested && (
              <>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={busy}
                  onClick={() => onInclude?.(site)}
                >
                  <PlusCircle size={14} aria-hidden="true" />
                  <span>Include in Web IQ</span>
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy}
                  onClick={() => onExclude?.(site)}
                >
                  <XCircle size={14} aria-hidden="true" />
                  <span>Exclude</span>
                </button>
              </>
            )}

            {isTrusted && (
              <button
                type="button"
                className="btn btn-danger-outline btn-sm"
                disabled={busy}
                onClick={() => onExclude?.(site)}
              >
                <XCircle size={14} aria-hidden="true" />
                <span>Exclude</span>
              </button>
            )}

            {isExcluded && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={busy}
                onClick={() => onInclude?.(site)}
              >
                <PlusCircle size={14} aria-hidden="true" />
                <span>Re-include in Web IQ</span>
              </button>
            )}
          </div>
        </div>

        <FeedbackCard
          targetType="site"
          targetId={site.id}
          targetLabel={site.name}
          expanded={feedbackOpen}
          panelId={feedbackPanelId}
          onFeedbackRecorded={onFeedbackRecorded}
        />
      </div>
    </article>
  );
}
