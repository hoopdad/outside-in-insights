import { useId, useState } from "react";
import {
  AlertTriangle,
  Award,
  CheckCircle2,
  Clock,
  ExternalLink,
  FileSearch,
  Landmark,
  Link2,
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
  trustLinksBusy?: boolean;
  onInclude?: (site: SiteRecord) => void;
  onExclude?: (site: SiteRecord) => void;
  onToggleTrustLinks?: (site: SiteRecord, trustLinkedSites: boolean) => void;
  onFeedbackRecorded?: (record: FeedbackRecord) => void;
}

interface AutoApprovalProvenance {
  kind: "gov" | "fortune500" | "parent" | "curated";
  headline: string;
  details: string[];
}

function getAutoApprovalProvenance(site: SiteRecord): AutoApprovalProvenance | null {
  const rule = (site.auto_approval_rule ?? "").trim().toLowerCase();
  const hasParent = Boolean(
    site.trusted_via_parent_name?.trim() || site.trusted_via_parent_site_id?.trim(),
  );
  const hasFortuneEvidence = Boolean(
    site.ssl_cert_org?.trim() || site.gov_filing_reference?.trim(),
  );
  const isGovDomain = /\.gov$/i.test(site.domain.trim());

  const isParentRule =
    hasParent ||
    rule.includes("parent") ||
    rule.includes("linked") ||
    rule.includes("outbound");
  const isFortuneRule =
    rule.includes("fortune") ||
    rule.includes("ssl") ||
    rule.includes("filing") ||
    (Boolean(site.auto_approved) && hasFortuneEvidence);
  const isGovRule =
    (!isFortuneRule && rule.includes("gov")) ||
    (Boolean(site.auto_approved) && !isFortuneRule && !isParentRule && isGovDomain);

  if (!site.auto_approved && !rule && !hasParent && !hasFortuneEvidence) {
    return null;
  }

  const details: string[] = [];
  const reason = site.auto_approval_reason?.trim();

  if (isParentRule) {
    const parentName = site.trusted_via_parent_name?.trim() || "trusted parent site";
    const suffix = site.in_web_iq ? " · In allowed_domains" : "";
    if (reason) details.push(reason);
    return {
      kind: "parent",
      headline: `Auto-trusted via ${parentName}${suffix}`,
      details,
    };
  }

  if (isFortuneRule) {
    if (site.ssl_cert_org?.trim()) {
      details.push(`SSL Cert Org: ${site.ssl_cert_org.trim()}`);
    }
    if (site.gov_filing_reference?.trim()) {
      details.push(`Filing: ${site.gov_filing_reference.trim()}`);
    }
    if (reason && !details.some((item) => item.includes(reason))) {
      details.push(reason);
    }
    return {
      kind: "fortune500",
      headline: "Auto-approved · Fortune 500 SSL matches .gov filing",
      details,
    };
  }

  if (isGovRule) {
    if (reason) details.push(reason);
    return {
      kind: "gov",
      headline: "Auto-approved · Verified .gov domain",
      details,
    };
  }

  if (reason) details.push(reason);
  return {
    kind: "curated",
    headline: "Auto-approved · Trusted authority",
    details,
  };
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
  trustLinksBusy = false,
  onInclude,
  onExclude,
  onToggleTrustLinks,
  onFeedbackRecorded,
}: SiteCardProps) {
  const uid = useId();
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const feedbackPanelId = `${uid}-feedback`;
  const trustSwitchId = `${uid}-trust-links`;
  const trustSwitchLabelId = `${uid}-trust-links-label`;
  const trustSwitchHelpId = `${uid}-trust-links-help`;

  const isSuggested = site.status === "suggested";
  const isTrusted = site.status === "trusted";
  const isExcluded = site.status === "excluded";
  const isUnreachable = site.paused || site.consecutive_error_days >= 3;
  const relevancePct = normalizeScorePercent(site.goal_relevance_score);
  const aiSlop = getAiSlopBadge(site.ai_slop_risk);
  const plagiarism = getPlagiarismBadge(site.plagiarism_risk);
  const safeHref = isSafeHttpUrl(site.url) ? site.url : null;
  const autoProvenance = getAutoApprovalProvenance(site);
  const trustLinkedEnabled = Boolean(site.trust_linked_sites);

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
                In allowed_domains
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
              {site.pages_visited_count === 1 ? "page" : "pages"} visited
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
                Discovered via <span className="mono">{site.discovered_from}</span>
              </div>
            )}
          </>
        )}

        {isExcluded && (
          <div className="site-metrics-row">
            <span className="badge badge-neutral">Excluded from allowed_domains</span>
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

        {autoProvenance && (
          <div className={`site-auto-provenance site-auto-provenance--${autoProvenance.kind}`}>
            <div className="site-auto-provenance-header">
              {autoProvenance.kind === "gov" && <Landmark size={13} aria-hidden="true" />}
              {autoProvenance.kind === "fortune500" && <Award size={13} aria-hidden="true" />}
              {autoProvenance.kind === "parent" && <Link2 size={13} aria-hidden="true" />}
              {autoProvenance.kind === "curated" && <ShieldCheck size={13} aria-hidden="true" />}
              <span>{autoProvenance.headline}</span>
            </div>
            {autoProvenance.details.length > 0 && (
              <div className="site-auto-provenance-details">
                {autoProvenance.details.join(" · ")}
              </div>
            )}
          </div>
        )}

        {isTrusted && (
          <div className="site-trust-links-box">
            <div className="site-trust-links-copy">
              <label
                id={trustSwitchLabelId}
                htmlFor={trustSwitchId}
                className="site-trust-links-label"
              >
                Trust sites to which this site links
              </label>
              <span id={trustSwitchHelpId} className="site-trust-links-help">
                Auto-approved linked domains are added directly to allowed_domains for Foundry
                web_search sweeps
                {trustLinksBusy ? " — Saving…" : ""}
              </span>
            </div>
            <button
              id={trustSwitchId}
              type="button"
              role="switch"
              className="folio-switch"
              aria-checked={trustLinkedEnabled}
              aria-labelledby={trustSwitchLabelId}
              aria-describedby={trustSwitchHelpId}
              disabled={busy || trustLinksBusy}
              onClick={() => onToggleTrustLinks?.(site, !trustLinkedEnabled)}
            >
              <span className="folio-switch-thumb" aria-hidden="true" />
            </button>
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
                  <span>Include in allowed_domains</span>
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy}
                  onClick={() => onExclude?.(site)}
                >
                  <XCircle size={14} aria-hidden="true" />
                  <span>Exclude from allowed_domains</span>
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
                <span>Exclude from allowed_domains</span>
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
                <span>Include in allowed_domains</span>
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
