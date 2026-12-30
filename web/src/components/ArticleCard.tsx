import { useId, useState } from "react";
import {
  Award,
  BookOpen,
  Briefcase,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileText,
  GitBranch,
  Globe,
  Link2,
  Quote,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import type { ActionsFilterTarget } from "../pages/ActionsAlreadyTakenPage";
import type {
  ClaimSection,
  EvidenceSummaryRef,
  FeedbackRecord,
  ReadingDepth,
  ResearchArticle,
} from "../types/api";
import {
  extractHostname,
  formatDateShort,
  formatDateTime,
  formatScoreLabel,
  isSafeHttpUrl,
  normalizeScorePercent,
  parseRichBlocks,
} from "../utils/format";
import { FeedbackCard, FeedbackToggleButton } from "./FeedbackCard";

interface ArticleCardProps {
  article: ResearchArticle;
  variant?: "top-story" | "feed";
  highlighted?: boolean;
  actionCount?: number;
  onOpenActions?: (target: ActionsFilterTarget) => void;
  onSelectRelatedArticle?: (articleId: string) => void;
  onSelectStoryParent?: (articleId?: string | null, developmentId?: string | null) => void;
  onFeedbackRecorded?: (record: FeedbackRecord) => void;
}

interface UnifiedSourcePage {
  url: string;
  title: string;
  domain: string | null;
  siteName: string | null;
  publishedAt: string | null;
  reportedPublishedAt: string | null;
  crawledAt: string | null;
  excerpt: string | null;
}

const CLAIM_SECTION_LABELS: Record<ClaimSection, string> = {
  two_sentences: "2 Sentences",
  two_paragraphs: "2 Paragraphs",
  two_pages: "2 Pages",
  trends_to_watch: "Trends to Watch",
};

function formatReportedPublishedAt(raw?: string | null): string {
  const trimmed = (raw ?? "").trim();
  if (!trimmed || trimmed.toLowerCase() === "unknown") {
    return "Date unknown";
  }
  return formatDateShort(trimmed);
}

function normalizeSourceUrlKey(rawUrl: string): string {
  return rawUrl.trim().replace(/\/+$/, "").toLowerCase();
}

const DEPTH_OPTIONS: { value: ReadingDepth; label: string }[] = [
  { value: "sentences", label: "2 Sentences" },
  { value: "paragraphs", label: "2 Paragraphs" },
  { value: "pages", label: "2 Pages" },
  { value: "references", label: "References" },
];

export function ArticleCard({
  article,
  variant = "feed",
  highlighted = false,
  actionCount = 0,
  onOpenActions,
  onSelectRelatedArticle,
  onSelectStoryParent,
  onFeedbackRecorded,
}: ArticleCardProps) {
  const uid = useId();
  const [depth, setDepth] = useState<ReadingDepth>("sentences");
  const [showEvaluation, setShowEvaluation] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);

  const isTopStory = variant === "top-story";
  const breadthPct = normalizeScorePercent(article.breadth_of_impact_score);
  const noveltyPct = normalizeScorePercent(article.novelty_score);
  const feedbackPanelId = `${uid}-feedback`;
  const evalPanelId = `${uid}-eval`;
  const tabPanelId = `${uid}-panel-${depth}`;

  const evaluation = article.evaluation;
  const evalChecks = evaluation
    ? [
        {
          key: "format_match",
          label: "Format matches instructions",
          check: evaluation.checks.format_match,
        },
        {
          key: "goal_alignment",
          label: "Clearly connected to owner goals",
          check: evaluation.checks.goal_alignment,
        },
        {
          key: "language_match",
          label: "Matches owner preferred language",
          check: evaluation.checks.language_match,
        },
        {
          key: "instruction_compliance",
          label: "Follows core & feedback instructions",
          check: evaluation.checks.instruction_compliance,
        },
      ]
    : [];
  const passedChecksCount = evalChecks.filter((item) => item.check.passed).length;

  const renderProse = (text: string) => {
    const blocks = parseRichBlocks(text);
    if (blocks.length === 0) {
      return <p>{text}</p>;
    }
    return blocks.map((block, index) => {
      if (block.type === "heading") {
        return <h4 key={index}>{block.text}</h4>;
      }
      if (block.type === "list") {
        return (
          <ul key={index}>
            {block.items.map((item, itemIndex) => (
              <li key={itemIndex}>{item}</li>
            ))}
          </ul>
        );
      }
      return <p key={index}>{block.text}</p>;
    });
  };

  const claims = article.claims ?? [];
  const evidenceRefs = article.evidence_refs ?? [];
  const hasClaimProvenance = claims.length > 0 || evidenceRefs.length > 0;
  const isDevelopmentBrief = hasClaimProvenance || Boolean(article.development_id?.trim());

  const evidenceById = new Map<string, EvidenceSummaryRef>();
  for (const ev of evidenceRefs) {
    if (ev.id) {
      evidenceById.set(ev.id, ev);
    }
  }

  // Deduplicate all valid HTTP(S) source pages across both source_urls and evidence_refs
  const sourcePageMap = new Map<string, UnifiedSourcePage>();
  for (const src of article.source_urls ?? []) {
    if (!isSafeHttpUrl(src.url)) continue;
    const key = normalizeSourceUrlKey(src.url);
    const domain = extractHostname(src.url);
    sourcePageMap.set(key, {
      url: src.url,
      title: src.title?.trim() || src.site_name?.trim() || domain || src.url,
      domain,
      siteName: src.site_name?.trim() || null,
      publishedAt: src.published_at?.trim() || null,
      reportedPublishedAt: src.published_at?.trim() || null,
      crawledAt: src.crawled_at?.trim() || null,
      excerpt: src.excerpt?.trim() || null,
    });
  }
  for (const ev of evidenceRefs) {
    if (!isSafeHttpUrl(ev.url)) continue;
    const key = normalizeSourceUrlKey(ev.url);
    const domain = ev.domain?.trim() || extractHostname(ev.url);
    const existing = sourcePageMap.get(key);
    if (existing) {
      if (!existing.title || existing.title === existing.url) {
        existing.title = ev.title?.trim() || domain || ev.url;
      }
      if (!existing.domain && domain) {
        existing.domain = domain;
      }
      if (!existing.reportedPublishedAt && ev.reported_published_at?.trim()) {
        existing.reportedPublishedAt = ev.reported_published_at.trim();
      }
    } else {
      sourcePageMap.set(key, {
        url: ev.url,
        title: ev.title?.trim() || domain || ev.url,
        domain,
        siteName: null,
        publishedAt: null,
        reportedPublishedAt: ev.reported_published_at?.trim() || "unknown",
        crawledAt: null,
        excerpt: null,
      });
    }
  }
  const allSourcePages = Array.from(sourcePageMap.values());
  const relatedArticles = article.related_articles ?? [];
  const referencesCount = allSourcePages.length + relatedArticles.length;
  const sourceSiteIds = article.source_site_ids ?? [];
  const visibleTopics = article.topics.slice(0, 3);
  const storyParentId = article.story_parent_id?.trim() || null;
  const storyParentTitle = article.story_parent_title?.trim() || null;
  const storyParentArticleId = article.story_parent_article_id?.trim() || null;

  const handleStoryUpdateClick = () => {
    if (onSelectStoryParent) {
      onSelectStoryParent(storyParentArticleId, storyParentId);
      return;
    }
    const targetId = storyParentArticleId || storyParentId;
    if (targetId && onSelectRelatedArticle) {
      onSelectRelatedArticle(targetId);
    }
  };

  const renderCompassDots = (percent: number, tone: "spruce" | "brass") => {
    const totalDots = 20;
    const filledCount = Math.max(0, Math.min(totalDots, Math.round((percent / 100) * totalDots)));
    return (
      <div className={`compass-dots compass-dots--${tone}`} aria-hidden="true">
        {Array.from({ length: totalDots }, (_, idx) => {
          const isFilled = idx < filledCount;
          const isTip = filledCount > 0 && idx === filledCount - 1;
          return (
            <span
              key={idx}
              className={`compass-dot${isFilled ? " is-filled" : ""}${isTip ? " is-tip" : ""}`}
            />
          );
        })}
      </div>
    );
  };

  return (
    <article
      id={`article-${article.id}`}
      className={[
        "article-card",
        isTopStory ? "article-card-top-story" : "",
        highlighted ? "is-highlighted" : "",
      ]
        .filter(Boolean)
        .join(" ")}
      aria-labelledby={`${uid}-headline`}
    >
      <div className="article-top-bar">
        <div className="article-meta-ribbon">
          {(isTopStory || article.is_top_story_of_day) && (
            <span className="meta-flag meta-flag-top-story">
              <Award size={13} aria-hidden="true" />
              <span>Top Story of the Day</span>
            </span>
          )}

          {article.is_new_highlight && (
            <span className="meta-flag meta-flag-new">
              <Sparkles size={12} aria-hidden="true" />
              <span>New</span>
            </span>
          )}

          {storyParentId && (
            <button
              type="button"
              className="story-update-badge"
              title={
                storyParentTitle
                  ? `Story update · Follows "${storyParentTitle}"`
                  : "Story update · Jump to earlier development"
              }
              aria-label={
                storyParentTitle
                  ? `Story update — Follows ${storyParentTitle}`
                  : "Story update — Jump to earlier development"
              }
              onClick={handleStoryUpdateClick}
            >
              <GitBranch size={12} aria-hidden="true" />
              <span className="story-update-label">Story update</span>
              {storyParentTitle && (
                <span className="story-update-parent">
                  · Follows &ldquo;{storyParentTitle}&rdquo;
                </span>
              )}
            </button>
          )}

          {evaluation && (
            <button
              type="button"
              className={`meta-verify-btn ${evaluation.passed ? "is-verified" : "is-review"}`}
              aria-expanded={showEvaluation}
              aria-controls={evalPanelId}
              onClick={() => setShowEvaluation((prev) => !prev)}
            >
              <ShieldCheck size={13} aria-hidden="true" />
              <span>{evaluation.passed ? "Decision-1.1 Verified" : "Decision-1.1 Review"}</span>
              {showEvaluation ? (
                <ChevronUp size={12} aria-hidden="true" />
              ) : (
                <ChevronDown size={12} aria-hidden="true" />
              )}
            </button>
          )}

          {visibleTopics.length > 0 && (
            <div className="meta-topics" aria-label="Topics">
              {visibleTopics.map((topic, idx) => (
                <span key={topic} className="meta-topic-item">
                  {idx > 0 && (
                    <span className="meta-sep" aria-hidden="true">
                      ·
                    </span>
                  )}
                  <span>{topic}</span>
                </span>
              ))}
            </div>
          )}
        </div>

        <FeedbackToggleButton
          expanded={feedbackOpen}
          onToggle={() => setFeedbackOpen((prev) => !prev)}
          targetLabel={article.title}
          controlsId={feedbackPanelId}
        />
      </div>

      <div className="article-title-block">
        <h3 id={`${uid}-headline`} className="article-headline">
          {article.title}
        </h3>
        <div className="article-meta">
          <span className="article-meta-item">
            <Calendar size={14} aria-hidden="true" />
            <time dateTime={article.published_at}>{formatDateShort(article.published_at)}</time>
          </span>

          {!isTopStory && (
            <>
              <span className="article-meta-item tabular-num">
                Impact {formatScoreLabel(article.breadth_of_impact_score)}
              </span>
              <span className="article-meta-item tabular-num">
                Novelty {formatScoreLabel(article.novelty_score)}
              </span>
            </>
          )}

          {article.related_articles.length > 0 && (
            <span className="article-meta-item">
              <Link2 size={14} aria-hidden="true" />
              {article.related_articles.length} Foundry IQ{" "}
              {article.related_articles.length === 1 ? "connection" : "connections"}
            </span>
          )}
        </div>
      </div>

      {isTopStory && (
        <div className="botanical-scales" aria-label="Importance scoring">
          <div className="compass-scale">
            <div className="compass-scale-row">
              <span className="compass-scale-label">Breadth of Impact</span>
              <span className="compass-scale-val tabular-num">{breadthPct}/100</span>
            </div>
            <div
              className="compass-scale-track"
              role="progressbar"
              aria-label="Breadth of Impact score"
              aria-valuenow={breadthPct}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              {renderCompassDots(breadthPct, "spruce")}
              <div className="compass-hairline">
                <div className="compass-hairline-fill" style={{ width: `${breadthPct}%` }} />
              </div>
            </div>
          </div>

          <div className="compass-scale">
            <div className="compass-scale-row">
              <span className="compass-scale-label">Novelty</span>
              <span className="compass-scale-val tabular-num">{noveltyPct}/100</span>
            </div>
            <div
              className="compass-scale-track"
              role="progressbar"
              aria-label="Novelty score"
              aria-valuenow={noveltyPct}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              {renderCompassDots(noveltyPct, "brass")}
              <div className="compass-hairline">
                <div
                  className="compass-hairline-fill compass-hairline-fill--brass"
                  style={{ width: `${noveltyPct}%` }}
                />
              </div>
            </div>
          </div>
        </div>
      )}

      {showEvaluation && evaluation && (
        <div id={evalPanelId} className="evaluator-panel" aria-label="Decision-1.1 evaluation checklist">
          <div className="evaluator-header">
            <h4 className="evaluator-title">
              Evaluator Quality Gate ({evaluation.model})
            </h4>
            <span className="badge badge-neutral">
              {evaluation.revisions === 0
                ? "Passed first pass"
                : `${evaluation.revisions} revision${evaluation.revisions === 1 ? "" : "s"}`}
            </span>
          </div>
          <ul className="evaluator-list">
            {evalChecks.map(({ key, label, check }) => (
              <li key={key} className="evaluator-check">
                {check.passed ? (
                  <CheckCircle2 size={15} className="check-pass" aria-hidden="true" />
                ) : (
                  <XCircle size={15} className="check-fail" aria-hidden="true" />
                )}
                <div>
                  <strong>{label}</strong>{" "}
                  <span className="mono">({normalizeScorePercent(check.confidence)}%)</span>
                  {check.rationale && <div>{check.rationale}</div>}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="depth-bar">
        <div className="depth-tabs" role="tablist" aria-label={`Reading depth for ${article.title}`}>
          {DEPTH_OPTIONS.map((option) => {
            const selected = depth === option.value;
            const isReferences = option.value === "references";
            return (
              <button
                key={option.value}
                id={`${uid}-tab-${option.value}`}
                type="button"
                role="tab"
                className="depth-tab"
                aria-selected={selected}
                aria-controls={`${uid}-panel-${option.value}`}
                onClick={() => setDepth(option.value)}
              >
                {isReferences ? (
                  <FileText size={13} aria-hidden="true" />
                ) : (
                  <BookOpen size={13} aria-hidden="true" />
                )}
                <span>
                  {option.label}
                  {isReferences && (
                    <>
                      {" "}
                      <span className="depth-tab-count">({referencesCount})</span>
                    </>
                  )}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div
        id={tabPanelId}
        role="tabpanel"
        aria-labelledby={`${uid}-tab-${depth}`}
        className={depth === "references" ? "references-panel" : "article-body"}
      >
        {depth === "sentences" && <p>{article.two_sentences}</p>}
        {depth === "paragraphs" && renderProse(article.two_paragraphs)}
        {depth === "pages" && renderProse(article.two_pages)}
        {depth === "references" && (
          <div className="references-stack" aria-label="Attribution and References">
            <div className="references-banner">
              <h4 className="references-panel-title">Attribution &amp; References</h4>
              <span className="badge badge-neutral mono">
                {allSourcePages.length} {allSourcePages.length === 1 ? "source" : "sources"} •{" "}
                {relatedArticles.length}{" "}
                {relatedArticles.length === 1 ? "connection" : "connections"}
              </span>
            </div>

            {hasClaimProvenance && (
              <section className="references-section" aria-label="Claim-Level Citations">
                <h5 className="references-section-heading">
                  <Quote size={14} aria-hidden="true" />
                  <span>
                    Claim-Level Citations ({claims.length > 0 ? claims.length : evidenceRefs.length})
                  </span>
                </h5>

                <ol className="claim-citation-list">
                  {claims.length > 0
                    ? claims.map((claim, claimIdx) => {
                        const seenIds = new Set<string>();
                        const linkedRefs: EvidenceSummaryRef[] = [];
                        for (const evId of claim.evidence_ids ?? []) {
                          if (seenIds.has(evId)) continue;
                          seenIds.add(evId);
                          const found = evidenceById.get(evId);
                          if (found) linkedRefs.push(found);
                        }
                        const sectionLabel = claim.section
                          ? CLAIM_SECTION_LABELS[claim.section]
                          : null;

                        return (
                          <li key={`claim-${claimIdx}`} className="claim-citation-card">
                            <div className="claim-citation-header">
                              <span className="citation-index mono" aria-hidden="true">
                                C{claimIdx + 1}
                              </span>
                              <p className="claim-citation-sentence">{claim.sentence}</p>
                              {sectionLabel && (
                                <span className="badge badge-neutral">{sectionLabel}</span>
                              )}
                            </div>

                            {linkedRefs.length > 0 ? (
                              <ul className="claim-evidence-list">
                                {linkedRefs.map((ev) => {
                                  const evDomain = ev.domain?.trim() || extractHostname(ev.url);
                                  const safeEvUrl = isSafeHttpUrl(ev.url) ? ev.url : null;
                                  const reportedDate = formatReportedPublishedAt(
                                    ev.reported_published_at,
                                  );
                                  const provenanceLabel =
                                    ev.quote_source_label?.trim() || "quoted by agent from source";

                                  return (
                                    <li key={ev.id} className="claim-evidence-entry">
                                      {ev.quote?.trim() && (
                                        <blockquote className="claim-quote-block">
                                          <p className="claim-quote-text">
                                            &ldquo;{ev.quote.trim()}&rdquo;
                                          </p>
                                          <footer className="claim-quote-footer">
                                            <span className="quote-provenance-label">
                                              {provenanceLabel}
                                            </span>
                                          </footer>
                                        </blockquote>
                                      )}

                                      <div className="claim-source-meta">
                                        {safeEvUrl ? (
                                          <a
                                            href={safeEvUrl}
                                            target="_blank"
                                            rel="noopener noreferrer"
                                            className="citation-link"
                                          >
                                            <span>{ev.title?.trim() || evDomain || ev.url}</span>
                                            <ExternalLink size={13} aria-hidden="true" />
                                          </a>
                                        ) : (
                                          <span className="citation-link">
                                            {ev.title?.trim() || evDomain || ev.url}
                                          </span>
                                        )}

                                        <div className="citation-meta-row">
                                          {evDomain && (
                                            <span className="badge badge-neutral mono">
                                              {evDomain}
                                            </span>
                                          )}
                                          <span className="citation-date">
                                            <Calendar size={12} aria-hidden="true" />
                                            <span>{reportedDate}</span>
                                          </span>
                                        </div>
                                      </div>
                                    </li>
                                  );
                                })}
                              </ul>
                            ) : (
                              <p className="references-empty mono">
                                Evidence IDs: {(claim.evidence_ids ?? []).join(", ") || "none"}
                              </p>
                            )}
                          </li>
                        );
                      })
                    : evidenceRefs.map((ev, evIdx) => {
                        const evDomain = ev.domain?.trim() || extractHostname(ev.url);
                        const safeEvUrl = isSafeHttpUrl(ev.url) ? ev.url : null;
                        const reportedDate = formatReportedPublishedAt(ev.reported_published_at);
                        const provenanceLabel =
                          ev.quote_source_label?.trim() || "quoted by agent from source";

                        return (
                          <li key={ev.id || `ev-${evIdx}`} className="claim-citation-card">
                            <div className="claim-citation-header">
                              <span className="citation-index mono" aria-hidden="true">
                                C{evIdx + 1}
                              </span>
                              <p className="claim-citation-sentence">{ev.claim}</p>
                            </div>

                            <div className="claim-evidence-entry">
                              {ev.quote?.trim() && (
                                <blockquote className="claim-quote-block">
                                  <p className="claim-quote-text">
                                    &ldquo;{ev.quote.trim()}&rdquo;
                                  </p>
                                  <footer className="claim-quote-footer">
                                    <span className="quote-provenance-label">
                                      {provenanceLabel}
                                    </span>
                                  </footer>
                                </blockquote>
                              )}

                              <div className="claim-source-meta">
                                {safeEvUrl ? (
                                  <a
                                    href={safeEvUrl}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="citation-link"
                                  >
                                    <span>{ev.title?.trim() || evDomain || ev.url}</span>
                                    <ExternalLink size={13} aria-hidden="true" />
                                  </a>
                                ) : (
                                  <span className="citation-link">
                                    {ev.title?.trim() || evDomain || ev.url}
                                  </span>
                                )}

                                <div className="citation-meta-row">
                                  {evDomain && (
                                    <span className="badge badge-neutral mono">{evDomain}</span>
                                  )}
                                  <span className="citation-date">
                                    <Calendar size={12} aria-hidden="true" />
                                    <span>{reportedDate}</span>
                                  </span>
                                </div>
                              </div>
                            </div>
                          </li>
                        );
                      })}
                </ol>
              </section>
            )}

            <section
              className="references-section"
              aria-label={
                isDevelopmentBrief
                  ? "All Source Pages in this Development"
                  : "Primary Web Sources"
              }
            >
              <h5 className="references-section-heading">
                <Globe size={14} aria-hidden="true" />
                <span>
                  {isDevelopmentBrief
                    ? `Source Pages (${allSourcePages.length})`
                    : "Primary Web Sources"}
                </span>
              </h5>

              {allSourcePages.length === 0 ? (
                <p className="references-empty">
                  No primary web source URLs were recorded for this research brief.
                </p>
              ) : (
                <ol className="citation-list">
                  {allSourcePages.map((src, index) => {
                    const showDomainPill =
                      Boolean(src.domain) &&
                      (!src.siteName ||
                        src.siteName.toLowerCase() !== src.domain?.toLowerCase());
                    const publishedLabel = isDevelopmentBrief
                      ? formatReportedPublishedAt(src.reportedPublishedAt ?? src.publishedAt)
                      : src.publishedAt
                        ? `Published ${formatDateShort(src.publishedAt)}`
                        : null;
                    const crawledLabel = src.crawledAt
                      ? `Crawled ${formatDateShort(src.crawledAt)}`
                      : null;

                    return (
                      <li key={`${src.url}-${index}`} className="citation-item">
                        <span className="citation-index mono" aria-hidden="true">
                          [{index + 1}]
                        </span>
                        <div className="citation-content">
                          <div className="citation-title-row">
                            <a
                              href={src.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="citation-link"
                            >
                              <span>{src.title}</span>
                              <ExternalLink size={13} aria-hidden="true" />
                            </a>
                          </div>

                          {(src.siteName || showDomainPill || publishedLabel || crawledLabel) && (
                            <div className="citation-meta-row">
                              {src.siteName && (
                                <span className="badge badge-teal">{src.siteName}</span>
                              )}
                              {showDomainPill && src.domain && (
                                <span className="badge badge-neutral mono">{src.domain}</span>
                              )}
                              {publishedLabel && (
                                <span className="citation-date">
                                  <Calendar size={12} aria-hidden="true" />
                                  <span>{publishedLabel}</span>
                                </span>
                              )}
                              {crawledLabel && (
                                <span className="citation-date">
                                  {!publishedLabel && <Calendar size={12} aria-hidden="true" />}
                                  <span>{crawledLabel}</span>
                                </span>
                              )}
                            </div>
                          )}

                          {src.excerpt && (
                            <blockquote className="citation-excerpt">{src.excerpt}</blockquote>
                          )}

                          <div className="citation-url mono">{src.url}</div>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              )}
            </section>

            <section
              className="references-section"
              aria-label="Foundry IQ Related Research Connections"
            >
              <h5 className="references-section-heading">
                <Link2 size={14} aria-hidden="true" />
                <span>Foundry IQ Related Research Connections</span>
              </h5>

              {relatedArticles.length === 0 ? (
                <p className="references-empty">
                  No cross-article Foundry IQ connections recorded for this research brief yet.
                </p>
              ) : (
                <div className="related-grid">
                  {relatedArticles.map((rel) => (
                    <button
                      key={rel.id}
                      type="button"
                      className="related-card"
                      onClick={() => onSelectRelatedArticle?.(rel.id)}
                    >
                      <span className="related-card-title">{rel.title}</span>
                      <span className="related-card-reason">{rel.connection}</span>
                    </button>
                  ))}
                </div>
              )}
            </section>

            <section
              className="references-section"
              aria-label="Research Provenance and Evaluation Audit"
            >
              <h5 className="references-section-heading">
                <ShieldCheck size={14} aria-hidden="true" />
                <span>Research Provenance &amp; Evaluation Audit</span>
              </h5>

              <dl className="provenance-grid">
                <div className="provenance-item">
                  <dt className="provenance-label">Authored</dt>
                  <dd className="provenance-value">
                    <time dateTime={article.published_at}>
                      {formatDateTime(article.published_at)}
                    </time>
                  </dd>
                </div>

                {article.development_id && (
                  <div className="provenance-item">
                    <dt className="provenance-label">Development ID</dt>
                    <dd className="provenance-value mono">{article.development_id}</dd>
                  </div>
                )}

                <div className="provenance-item">
                  <dt className="provenance-label">Evaluator Model</dt>
                  <dd className="provenance-value mono">
                    {evaluation?.model ?? "Microsoft-Decision-1.1"}
                  </dd>
                </div>

                <div className="provenance-item">
                  <dt className="provenance-label">Pass &amp; Revision Summary</dt>
                  <dd className="provenance-value provenance-eval-summary">
                    {evaluation ? (
                      <>
                        <span
                          className={`badge ${
                            evaluation.passed ? "badge-success" : "badge-amber"
                          }`}
                        >
                          {evaluation.passed ? "Passed" : "Needs Review"}
                        </span>
                        <span>
                          {evaluation.revisions === 0
                            ? "First pass (0 revisions)"
                            : `${evaluation.revisions} revision${
                                evaluation.revisions === 1 ? "" : "s"
                              }`}
                          {evalChecks.length > 0 &&
                            ` • ${passedChecksCount}/${evalChecks.length} checks`}
                        </span>
                      </>
                    ) : (
                      <span>No evaluation audit recorded</span>
                    )}
                  </dd>
                </div>

                <div className="provenance-item">
                  <dt className="provenance-label">Source Site IDs</dt>
                  <dd className="provenance-value provenance-site-ids">
                    {sourceSiteIds.length > 0 ? (
                      sourceSiteIds.map((siteId) => (
                        <span key={siteId} className="badge badge-neutral mono">
                          {siteId}
                        </span>
                      ))
                    ) : (
                      <span>None recorded</span>
                    )}
                  </dd>
                </div>
              </dl>

              {evaluation?.revision_feedback && (
                <p className="provenance-note">
                  <strong>Revision guidance:</strong> {evaluation.revision_feedback}
                </p>
              )}
            </section>
          </div>
        )}
      </div>

      {(depth === "pages" || actionCount > 0 || Boolean(onOpenActions)) && (
        <div
          className="pages-references-footer"
          style={{
            justifyContent:
              depth === "pages" && (actionCount > 0 || Boolean(onOpenActions))
                ? "space-between"
                : "flex-start",
            flexWrap: "wrap",
            gap: "0.6rem",
          }}
        >
          {depth === "pages" && (
            <button
              type="button"
              className="references-jump-link"
              onClick={() => setDepth("references")}
            >
              <FileText size={14} aria-hidden="true" />
              <span>
                {referencesCount > 0
                  ? `View all ${referencesCount} ${referencesCount === 1 ? "source" : "sources"} & Foundry IQ connections →`
                  : "View provenance & evaluation audit →"}
              </span>
            </button>
          )}

          {(actionCount > 0 || Boolean(onOpenActions)) && (
            <button
              type="button"
              className="story-actions-btn"
              onClick={() =>
                onOpenActions?.({
                  sourceType: "article",
                  sourceId: article.id,
                  sourceTitle: article.title,
                })
              }
              title={
                actionCount > 0
                  ? `View ${actionCount} drafted or approved persona ${actionCount === 1 ? "action" : "actions"} for "${article.title}"`
                  : `Review "${article.title}" for persona actions`
              }
            >
              <Briefcase size={13} aria-hidden="true" />
              {actionCount > 0 ? (
                <>
                  <span>Actions Already Taken</span>
                  <span className="story-actions-pill">{actionCount}</span>
                </>
              ) : (
                <span>Review for Actions</span>
              )}
            </button>
          )}
        </div>
      )}

      <FeedbackCard
        targetType="article"
        targetId={article.id}
        targetLabel={article.title}
        expanded={feedbackOpen}
        panelId={feedbackPanelId}
        onFeedbackRecorded={onFeedbackRecorded}
      />
    </article>
  );
}
