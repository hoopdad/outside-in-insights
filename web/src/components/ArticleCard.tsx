import { useId, useState } from "react";
import {
  Award,
  BookOpen,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Link2,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import type { FeedbackRecord, ReadingDepth, ResearchArticle } from "../types/api";
import {
  formatDateShort,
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
  { value: "two_sentences", label: "2 Sentences" },
  { value: "two_paragraphs", label: "2 Paragraphs" },
  { value: "two_pages", label: "2 Pages" },
];

export function ArticleCard({
  article,
  variant = "feed",
  highlighted = false,
  onSelectRelatedArticle,
  onFeedbackRecorded,
}: ArticleCardProps) {
  const uid = useId();
  const [depth, setDepth] = useState<ReadingDepth>("two_sentences");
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
                <BookOpen size={13} aria-hidden="true" />
                <span>{option.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div
        id={tabPanelId}
        role="tabpanel"
        aria-labelledby={`${uid}-tab-${depth}`}
        className="article-body"
      >
        {depth === "two_sentences" && <p>{article.two_sentences}</p>}
        {depth === "two_paragraphs" && renderProse(article.two_paragraphs)}
        {depth === "two_pages" && renderProse(article.two_pages)}
      </div>

      {depth === "two_pages" && validSources.length > 0 && (
        <div className="sources-row" aria-label="Source references">
          <span>Sources:</span>
          {validSources.map((src) => (
            <a
              key={src.url}
              href={src.url}
              target="_blank"
              rel="noopener noreferrer"
              className="source-chip"
            >
              <span>{src.title || src.url}</span>
              <ExternalLink size={12} aria-hidden="true" />
            </a>
          ))}
        </div>
      )}

      {depth === "two_pages" && article.related_articles.length > 0 && (
        <div className="related-block" aria-label="Foundry IQ related articles">
          <h4 className="related-heading">
            <Link2 size={14} aria-hidden="true" />
            Foundry IQ Related Reports
          </h4>
          <div className="related-grid">
            {article.related_articles.map((rel) => (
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
