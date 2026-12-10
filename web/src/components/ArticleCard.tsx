import { useId, useState } from "react";
import {
  Award,
  BookOpen,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileText,
  Globe,
  Link2,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import type { FeedbackRecord, ReadingDepth, ResearchArticle } from "../types/api";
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
  onSelectRelatedArticle?: (articleId: string) => void;
  onFeedbackRecorded?: (record: FeedbackRecord) => void;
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
  onSelectRelatedArticle,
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

  const validSources = (article.source_urls ?? []).filter((src) => isSafeHttpUrl(src.url));
  const relatedArticles = article.related_articles ?? [];
  const referencesCount = validSources.length + relatedArticles.length;
  const sourceSiteIds = article.source_site_ids ?? [];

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
        <div className="article-badges">
          {(isTopStory || article.is_top_story_of_day) && (
            <span className="badge badge-amber">
              <Award size={13} aria-hidden="true" />
              Top Story of the Day
            </span>
          )}

          {article.is_new_highlight && (
            <span className="badge badge-teal">
              <Sparkles size={13} aria-hidden="true" />
              New
            </span>
          )}

          {evaluation && (
            <button
              type="button"
              className={`badge ${evaluation.passed ? "badge-success" : "badge-amber"}`}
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

          {article.topics.slice(0, 3).map((topic) => (
            <span key={topic} className="badge badge-neutral">
              {topic}
            </span>
          ))}
        </div>

        <FeedbackToggleButton
          expanded={feedbackOpen}
          onToggle={() => setFeedbackOpen((prev) => !prev)}
          targetLabel={article.title}
          controlsId={feedbackPanelId}
        />
      </div>

      <div>
        <h3 id={`${uid}-headline`} className="article-headline">
          {article.title}
        </h3>
        <div className="article-meta" style={{ marginTop: "0.45rem" }}>
          <span className="article-meta-item">
            <Calendar size={14} aria-hidden="true" />
            <time dateTime={article.published_at}>{formatDateShort(article.published_at)}</time>
          </span>

          {!isTopStory && (
            <>
              <span className="article-meta-item mono">
                Impact {formatScoreLabel(article.breadth_of_impact_score)}
              </span>
              <span className="article-meta-item mono">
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
        <div className="score-strip" aria-label="Importance scoring">
          <div className="score-metric">
            <div className="score-metric-row">
              <span className="score-metric-label">Breadth of Impact</span>
              <span className="score-metric-val">{breadthPct}/100</span>
            </div>
            <div
              className="score-bar-track"
              role="progressbar"
              aria-label="Breadth of Impact score"
              aria-valuenow={breadthPct}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div className="score-bar-fill" style={{ width: `${breadthPct}%` }} />
            </div>
          </div>

          <div className="score-metric">
            <div className="score-metric-row">
              <span className="score-metric-label">Novelty</span>
              <span className="score-metric-val">{noveltyPct}/100</span>
            </div>
            <div
              className="score-bar-track"
              role="progressbar"
              aria-label="Novelty score"
              aria-valuenow={noveltyPct}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div
                className="score-bar-fill score-bar-fill-amber"
                style={{ width: `${noveltyPct}%` }}
              />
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
                {validSources.length} {validSources.length === 1 ? "source" : "sources"} •{" "}
                {relatedArticles.length}{" "}
                {relatedArticles.length === 1 ? "connection" : "connections"}
              </span>
            </div>

            <section className="references-section" aria-label="Primary Web Sources">
              <h5 className="references-section-heading">
                <Globe size={14} aria-hidden="true" />
                <span>Primary Web Sources</span>
              </h5>

              {validSources.length === 0 ? (
                <p className="references-empty">
                  No primary web source URLs were recorded for this research brief.
                </p>
              ) : (
                <ol className="citation-list">
                  {validSources.map((src, index) => {
                    const domain = extractHostname(src.url);
                    const siteName = src.site_name?.trim() || null;
                    const showDomainPill =
                      Boolean(domain) &&
                      (!siteName || siteName.toLowerCase() !== domain?.toLowerCase());
                    const publishedLabel = src.published_at
                      ? `Published ${formatDateShort(src.published_at)}`
                      : null;
                    const crawledLabel = src.crawled_at
                      ? `Crawled ${formatDateShort(src.crawled_at)}`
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
                              <span>{src.title?.trim() || siteName || domain || src.url}</span>
                              <ExternalLink size={13} aria-hidden="true" />
                            </a>
                          </div>

                          {(siteName || showDomainPill || publishedLabel || crawledLabel) && (
                            <div className="citation-meta-row">
                              {siteName && <span className="badge badge-teal">{siteName}</span>}
                              {showDomainPill && domain && (
                                <span className="badge badge-neutral mono">{domain}</span>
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

                          {src.excerpt?.trim() && (
                            <blockquote className="citation-excerpt">
                              {src.excerpt.trim()}
                            </blockquote>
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

      {depth === "pages" && (
        <div className="pages-references-footer">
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
