import { useCallback, useEffect, useId, useState } from "react";
import {
  Briefcase,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileText,
  Headphones,
  Mic,
  Play,
  Quote,
  Radio,
  ShieldCheck,
  TrendingUp,
  User,
  Volume2,
  X,
  XCircle,
} from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import { FeedbackCard, FeedbackToggleButton } from "../components/FeedbackCard";
import type {
  EvidenceSummaryRef,
  PodcastEpisode,
  PodcastsResponse,
  PodcastTrendsSegment,
} from "../types/api";
import type { ActionsFilterTarget } from "./ActionsAlreadyTakenPage";
import {
  extractHostname,
  formatAudioFormat,
  formatDateShort,
  formatDuration,
  formatFileSize,
  isSafeHttpUrl,
  isSafeMediaUrl,
  normalizeScorePercent,
  parseRichBlocks,
} from "../utils/format";

function formatReportedPublishedAt(raw?: string | null): string {
  const trimmed = (raw ?? "").trim();
  if (!trimmed || trimmed.toLowerCase() === "unknown") {
    return "Date unknown";
  }
  return formatDateShort(trimmed);
}

function hasTrendsContent(trends: PodcastTrendsSegment | null | undefined): trends is PodcastTrendsSegment {
  if (!trends) return false;
  return Boolean(
    trends.spoken_script?.trim() ||
      trends.transition_in?.trim() ||
      (trends.claims && trends.claims.length > 0) ||
      (trends.evidence_refs && trends.evidence_refs.length > 0),
  );
}

interface WeeklyPodcastPageProps {
  refreshToken: number;
  onEpisodesCountChange?: (count: number) => void;
  onDataMutated?: () => void;
  onOpenActions?: (target: ActionsFilterTarget) => void;
}

const ROTATION_REGIONS = ["US", "UK", "AUS"] as const;

interface PodcastEpisodeCardProps {
  episode: PodcastEpisode;
  isLead: boolean;
  trendActionCount?: number;
  onOpenActions?: (target: ActionsFilterTarget) => void;
}

function PodcastEpisodeCard({
  episode,
  isLead,
  trendActionCount = 0,
  onOpenActions,
}: PodcastEpisodeCardProps) {
  const uid = useId();
  const [transcriptOpen, setTranscriptOpen] = useState(false);
  const [showEvaluation, setShowEvaluation] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);

  const feedbackPanelId = `${uid}-feedback`;
  const transcriptPanelId = `${uid}-transcript`;
  const evalPanelId = `${uid}-eval`;

  const safeAudioUrl = isSafeMediaUrl(episode.audio_url) ? episode.audio_url : null;
  const audioFormat = formatAudioFormat(episode.audio_content_type);
  const evaluation = episode.evaluation ?? null;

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

  const renderTranscriptContent = () => {
    const storiesWithSegue = episode.stories
      .map((story, idx) => ({
        index: idx,
        title: story.title,
        transitionIn: (story.transition_in ?? "").trim(),
        scriptText: (story.script_text ?? "").trim(),
      }))
      .filter((entry) => Boolean(entry.transitionIn));

    if (!episode.script_markdown) {
      if (episode.stories.some((s) => Boolean(s.script_text?.trim()))) {
        return (
          <>
            {episode.greeting_text && (
              <>
                <h4>Opening</h4>
                <p>{episode.greeting_text}</p>
              </>
            )}
            {episode.stories.map((story, idx) => {
              const segue = (story.transition_in ?? "").trim();
              return (
                <div key={story.article_id}>
                  {segue && (
                    <p
                      className="podcast-transcript-segue"
                      aria-label={`Transition into story ${idx + 1}`}
                    >
                      <span className="podcast-story-segue-label">Story Segue</span>
                      <span>&ldquo;{segue}&rdquo;</span>
                    </p>
                  )}
                  <h4>
                    Story {idx + 1}: {story.title}
                  </h4>
                  {story.script_text && <p>{story.script_text}</p>}
                </div>
              );
            })}
          </>
        );
      }
      return <p>Transcript not available for this broadcast.</p>;
    }

    const blocks = parseRichBlocks(episode.script_markdown);
    if (blocks.length === 0) {
      return <p>{episode.script_markdown}</p>;
    }

    const renderedSegueIndices = new Set<number>();
    const markdownLower = episode.script_markdown.toLowerCase();

    const findMatchingSegue = (headingText: string) => {
      const headingLower = headingText.trim().toLowerCase();
      return storiesWithSegue.find((entry) => {
        if (renderedSegueIndices.has(entry.index)) return false;
        const storyPrefix = `story ${entry.index + 1}`;
        const titleLower = entry.title.trim().toLowerCase();
        return (
          headingLower.startsWith(storyPrefix) ||
          (titleLower.length >= 6 &&
            (headingLower.includes(titleLower) || titleLower.includes(headingLower)))
        );
      });
    };

    const renderedBlocks = blocks.map((block, index) => {
      if (block.type === "heading") {
        const matched = findMatchingSegue(block.text);
        if (matched) {
          renderedSegueIndices.add(matched.index);
        }
        const alreadyInScript =
          matched !== undefined &&
          markdownLower.includes(matched.transitionIn.toLowerCase());
        return (
          <div key={index}>
            {matched && !alreadyInScript && (
              <p
                className="podcast-transcript-segue"
                aria-label={`Transition into story ${matched.index + 1}`}
              >
                <span className="podcast-story-segue-label">Story Segue</span>
                <span>&ldquo;{matched.transitionIn}&rdquo;</span>
              </p>
            )}
            <h4>{block.text}</h4>
          </div>
        );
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

    const unmatchedSegues = storiesWithSegue.filter(
      (entry) =>
        !renderedSegueIndices.has(entry.index) &&
        !markdownLower.includes(entry.transitionIn.toLowerCase()),
    );

    return (
      <>
        {renderedBlocks}
        {unmatchedSegues.length > 0 && (
          <div className="podcast-transcript-segues">
            <h4 className="podcast-subhead">Story Transitions</h4>
            {unmatchedSegues.map((entry) => (
              <p
                key={entry.index}
                className="podcast-transcript-segue"
                aria-label={`Transition into story ${entry.index + 1}`}
              >
                <span className="podcast-story-segue-label">
                  Story {entry.index + 1} Segue
                </span>
                <span>&ldquo;{entry.transitionIn}&rdquo;</span>
              </p>
            ))}
          </div>
        )}
      </>
    );
  };

  const voiceLine = `${episode.voice_name} (${episode.voice_region}${
    episode.voice_family ? ` · ${episode.voice_family}` : ""
  })`;
  const showClosingSeparately =
    Boolean(episode.closing_text?.trim()) &&
    !episode.script_markdown.includes(episode.closing_text.trim());

  return (
    <article
      id={`podcast-${episode.id}`}
      className={`article-card podcast-card${isLead ? " article-card-top-story podcast-card-lead" : ""}`}
      aria-labelledby={`${uid}-headline`}
    >
      <div className="article-top-bar">
        <div className="article-meta-ribbon">
          {isLead && (
            <span className="meta-flag meta-flag-top-story">
              <Radio size={13} aria-hidden="true" />
              <span>Latest Episode</span>
            </span>
          )}

          <div className="podcast-provenance-meta">
            <time dateTime={episode.published_at}>{formatDateShort(episode.published_at)}</time>
            <span className="meta-sep" aria-hidden="true">
              ·
            </span>
            <span>{voiceLine}</span>
            <span className="meta-sep" aria-hidden="true">
              ·
            </span>
            <span className="mono">{formatDuration(episode.duration_seconds)}</span>
          </div>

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
        </div>

        <FeedbackToggleButton
          expanded={feedbackOpen}
          onToggle={() => setFeedbackOpen((prev) => !prev)}
          targetLabel={episode.title}
          controlsId={feedbackPanelId}
        />
      </div>

      <div className="article-title-block">
        <h3 id={`${uid}-headline`} className="article-headline">
          {episode.title}
        </h3>
        {episode.greeting_text && (
          <blockquote className="podcast-greeting">
            &ldquo;{episode.greeting_text}&rdquo;
          </blockquote>
        )}
      </div>

      {showEvaluation && evaluation && (
        <div id={evalPanelId} className="evaluator-panel" aria-label="Decision-1.1 evaluation checklist">
          <div className="evaluator-header">
            <h4 className="evaluator-title">Evaluator Quality Gate ({evaluation.model})</h4>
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

      <div className="podcast-player" role="region" aria-label={`Audio player for ${episode.title}`}>
        <div className="podcast-player-meta">
          <span className="podcast-stream-label">
            <Volume2 size={15} aria-hidden="true" />
            <span>Streamed via HTTP Range · {audioFormat}</span>
          </span>
          <span className="podcast-player-stats mono">
            {formatDuration(episode.duration_seconds)} · {formatFileSize(episode.audio_size_bytes)}
          </span>
        </div>

        {safeAudioUrl ? (
          <audio
            className="podcast-audio"
            controls
            preload="metadata"
            src={safeAudioUrl}
            aria-label={`Play ${episode.title}`}
          >
            Your browser does not support native audio playback.
          </audio>
        ) : (
          <p className="feedback-hint">Audio stream URL is unavailable for this episode.</p>
        )}
      </div>

      {episode.stories.length > 0 && (
        <section
          className="podcast-chapters"
          aria-labelledby={`${uid}-chapters-heading`}
        >
          <h4 id={`${uid}-chapters-heading`} className="podcast-subhead">
            Covered Stories ({episode.stories.length})
          </h4>
          <ol className="podcast-chapter-list">
            {episode.stories.map((story, idx) => {
              const chapterNum = String(idx + 1).padStart(2, "0");
              const topics = story.topics.slice(0, 3);
              const transitionCue = (story.transition_in ?? "").trim();
              return (
                <li key={story.article_id} className="podcast-chapter-item">
                  <span className="podcast-chapter-num mono" aria-hidden="true">
                    {chapterNum}
                  </span>
                  <div className="podcast-chapter-body">
                    {transitionCue && (
                      <p
                        className="podcast-story-segue"
                        aria-label={`Transition into story ${idx + 1}`}
                      >
                        <span className="podcast-story-segue-label">Segue</span>
                        <span>&ldquo;{transitionCue}&rdquo;</span>
                      </p>
                    )}
                    <div className="podcast-chapter-title">{story.title}</div>
                    <div className="podcast-chapter-meta">
                      <time dateTime={story.published_at}>{formatDateShort(story.published_at)}</time>
                      <span className="meta-sep" aria-hidden="true">
                        ·
                      </span>
                      <span className="mono">
                        Importance {normalizeScorePercent(story.importance_score)}/100
                      </span>
                      {topics.length > 0 && (
                        <>
                          <span className="meta-sep" aria-hidden="true">
                            ·
                          </span>
                          <span>{topics.join(" · ")}</span>
                        </>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ol>
        </section>
      )}

      {hasTrendsContent(episode.trends_to_watch) && (() => {
        const trends = episode.trends_to_watch;
        const trendsTitle = trends.title?.trim() || "Trends to Watch";
        const trendsClaims = trends.claims ?? [];
        const trendsEvidence = trends.evidence_refs ?? [];
        const trendsEvidenceById = new Map<string, EvidenceSummaryRef>();
        for (const ev of trendsEvidence) {
          if (ev.id) {
            trendsEvidenceById.set(ev.id, ev);
          }
        }
        const scriptBlocks = trends.spoken_script?.trim()
          ? parseRichBlocks(trends.spoken_script.trim())
          : [];
        const citationCount = trendsClaims.length > 0 ? trendsClaims.length : trendsEvidence.length;

        return (
          <section
            className="podcast-trends-section"
            aria-labelledby={`${uid}-trends-heading`}
          >
            <div className="podcast-trends-header">
              <h4 id={`${uid}-trends-heading`} className="podcast-trends-title">
                <TrendingUp size={15} aria-hidden="true" />
                <span>{trendsTitle}</span>
              </h4>
              <div
                style={{
                  display: "inline-flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  gap: "0.5rem",
                }}
              >
                {citationCount > 0 && (
                  <span className="badge badge-teal mono">
                    {citationCount} {citationCount === 1 ? "citation" : "citations"}
                  </span>
                )}
                {(trendActionCount > 0 || Boolean(onOpenActions)) && (
                  <button
                    type="button"
                    className="story-actions-btn"
                    onClick={() =>
                      onOpenActions?.({
                        sourceType: "weekly_trend",
                        sourceId: episode.id,
                        sourceTitle: trends.title?.trim() || episode.title,
                      })
                    }
                    title={
                      trendActionCount > 0
                        ? `View ${trendActionCount} persona ${trendActionCount === 1 ? "action" : "actions"} for "${trendsTitle}"`
                        : `Generate persona actions for "${trendsTitle}"`
                    }
                  >
                    <Briefcase size={13} aria-hidden="true" />
                    {trendActionCount > 0 ? (
                      <>
                        <span>Trend Actions</span>
                        <span className="story-actions-pill">{trendActionCount}</span>
                      </>
                    ) : (
                      <span>Generate Trend Actions</span>
                    )}
                  </button>
                )}
              </div>
            </div>

            {trends.transition_in?.trim() && (
              <p className="podcast-story-segue" aria-label="Trends to Watch transition">
                <span className="podcast-story-segue-label">Closing Segue</span>
                <span>&ldquo;{trends.transition_in.trim()}&rdquo;</span>
              </p>
            )}

            {scriptBlocks.length > 0 && (
              <div className="podcast-trends-script">
                {scriptBlocks.map((block, blockIdx) => {
                  if (block.type === "heading") {
                    return <h5 key={blockIdx}>{block.text}</h5>;
                  }
                  if (block.type === "list") {
                    return (
                      <ul key={blockIdx}>
                        {block.items.map((item, itemIdx) => (
                          <li key={itemIdx}>{item}</li>
                        ))}
                      </ul>
                    );
                  }
                  return <p key={blockIdx}>{block.text}</p>;
                })}
              </div>
            )}

            {(trendsClaims.length > 0 || trendsEvidence.length > 0) && (
              <div
                className="podcast-trends-citations"
                aria-label="Trends to Watch claim-level citations"
              >
                <h5 className="references-section-heading">
                  <Quote size={13} aria-hidden="true" />
                  <span>Claim-Level Citations ({citationCount})</span>
                </h5>

                <ol className="claim-citation-list">
                  {trendsClaims.length > 0
                    ? trendsClaims.map((claim, claimIdx) => {
                        const seenIds = new Set<string>();
                        const linkedRefs: EvidenceSummaryRef[] = [];
                        for (const evId of claim.evidence_ids ?? []) {
                          if (seenIds.has(evId)) continue;
                          seenIds.add(evId);
                          const found = trendsEvidenceById.get(evId);
                          if (found) linkedRefs.push(found);
                        }

                        return (
                          <li key={`trend-claim-${claimIdx}`} className="claim-citation-card">
                            <div className="claim-citation-header">
                              <span className="citation-index mono" aria-hidden="true">
                                T{claimIdx + 1}
                              </span>
                              <p className="claim-citation-sentence">{claim.sentence}</p>
                            </div>

                            {linkedRefs.length > 0 && (
                              <ul className="claim-evidence-list">
                                {linkedRefs.map((ev) => {
                                  const evDomain = ev.domain?.trim() || extractHostname(ev.url);
                                  const safeEvUrl = isSafeHttpUrl(ev.url) ? ev.url : null;
                                  const reportedDate = formatReportedPublishedAt(
                                    ev.reported_published_at,
                                  );
                                  const provenanceLabel =
                                    ev.quote_source_label?.trim() ||
                                    "quoted by agent from source";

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
                            )}
                          </li>
                        );
                      })
                    : trendsEvidence.map((ev, evIdx) => {
                        const evDomain = ev.domain?.trim() || extractHostname(ev.url);
                        const safeEvUrl = isSafeHttpUrl(ev.url) ? ev.url : null;
                        const reportedDate = formatReportedPublishedAt(ev.reported_published_at);
                        const provenanceLabel =
                          ev.quote_source_label?.trim() || "quoted by agent from source";

                        return (
                          <li key={ev.id || `trend-ev-${evIdx}`} className="claim-citation-card">
                            <div className="claim-citation-header">
                              <span className="citation-index mono" aria-hidden="true">
                                T{evIdx + 1}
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
              </div>
            )}
          </section>
        );
      })()}

      <div className="podcast-transcript-section">
        <button
          type="button"
          className="podcast-disclosure-btn"
          aria-expanded={transcriptOpen}
          aria-controls={transcriptPanelId}
          onClick={() => setTranscriptOpen((prev) => !prev)}
        >
          <FileText size={15} aria-hidden="true" />
          <span>Full Script / Transcript</span>
          {transcriptOpen ? (
            <ChevronUp size={15} aria-hidden="true" />
          ) : (
            <ChevronDown size={15} aria-hidden="true" />
          )}
        </button>

        {transcriptOpen && (
          <div id={transcriptPanelId} className="podcast-transcript-body article-body">
            {renderTranscriptContent()}
            {showClosingSeparately && (
              <p className="podcast-closing-line">
                <em>{episode.closing_text}</em>
              </p>
            )}
          </div>
        )}
      </div>

      <FeedbackCard
        targetType="adhoc"
        targetId={episode.id}
        targetLabel={`Weekly Podcast: ${episode.title}`}
        expanded={feedbackOpen}
        panelId={feedbackPanelId}
        placeholder={`Share feedback on "${episode.title}" pacing, topics, or narration and press Enter…`}
      />
    </article>
  );
}

export function WeeklyPodcastPage({
  refreshToken,
  onEpisodesCountChange,
  onDataMutated,
  onOpenActions,
}: WeeklyPodcastPageProps) {
  const [data, setData] = useState<PodcastsResponse | null>(null);
  const [actionCountsBySource, setActionCountsBySource] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [producing, setProducing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [queueExpanded, setQueueExpanded] = useState(true);

  const loadPodcasts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await apiClient.getPodcasts();
      setData(response);
      onEpisodesCountChange?.(response.episodes.length);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : "Unable to load Weekly Podcast episodes and Top-Story Stock.",
      );
    } finally {
      setLoading(false);
    }
  }, [onEpisodesCountChange]);

  useEffect(() => {
    void loadPodcasts();
  }, [loadPodcasts, refreshToken]);

  useEffect(() => {
    let cancelled = false;
    apiClient
      .getActions()
      .then((res) => {
        if (!cancelled && res?.counts_by_source && typeof res.counts_by_source === "object") {
          setActionCountsBySource(res.counts_by_source);
        }
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [refreshToken]);

  const handleProduceNow = async () => {
    if (producing) return;
    setProducing(true);
    setError(null);
    setStatusMessage(null);
    try {
      const run = await apiClient.runWorkflow("podcast_producer");
      const summarySuffix = run.summary ? ` — ${run.summary}` : "";
      setStatusMessage(`Podcast Producer completed (${run.status})${summarySuffix}`);
      await loadPodcasts();
      onDataMutated?.();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : "Unable to produce a new Weekly Podcast episode right now.",
      );
    } finally {
      setProducing(false);
    }
  };

  const stock = data?.top_story_stock ?? data?.stock;
  const stockMax = Math.max(1, stock?.max_size ?? 7);
  const stockCount = Math.max(0, stock?.count ?? stock?.entries.length ?? 0);
  const retentionLimit = Math.max(1, data?.retention_limit ?? 4);
  const sortedEpisodes = [...(data?.episodes ?? [])]
    .sort(
      (a, b) => new Date(b.published_at).getTime() - new Date(a.published_at).getTime(),
    )
    .slice(0, retentionLimit);

  const activeRegion = (data?.next_voice.voice_region ?? "US").toUpperCase();
  const listenerName =
    data?.current_listener?.trim() || data?.last_listener_name?.trim() || "friend";

  return (
    <div className="page-stack">
      <div className="section-header">
        <div>
          <h2 className="section-title">Weekly Podcast</h2>
          <p className="section-lead">
            Sunday audio digest re-ranking the week&apos;s developments by novelty × breadth into a
            Top-7 broadcast with a closing Trends to Watch segment and rotating US, UK, and AUS
            hosts, streamed directly via HTTP Range from Azure Blob Storage.
          </p>
        </div>

        <button
          type="button"
          className="btn btn-primary"
          disabled={producing}
          onClick={() => void handleProduceNow()}
        >
          <Play size={14} aria-hidden="true" />
          <span>{producing ? "Producing Episode…" : "Produce Episode Now"}</span>
        </button>
      </div>

      <div className="live-region-slot" aria-live="polite" aria-atomic="true">
        {statusMessage && (
          <div className="live-notice">
            <span>{statusMessage}</span>
            <button
              type="button"
              className="btn-icon"
              aria-label="Dismiss podcast status notice"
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
          <button type="button" className="btn btn-sm" onClick={() => void loadPodcasts()}>
            Retry
          </button>
        </div>
      )}

      {loading && !data ? (
        <div className="state-card" role="status">
          Loading Weekly Podcast broadcasts and End-of-Week Top-7 Re-Ranking stock…
        </div>
      ) : (
        <>
          {data && stock && (
            <section
              className="podcast-ribbon"
              aria-label="Weekly Podcast Stock and Flow status"
            >
              <div className="podcast-ribbon-main">
                <div className="podcast-ribbon-eyebrow">
                  End-of-Week Top-7 Re-Ranking (novelty × breadth)
                </div>

                <div
                  className="podcast-stock-meter"
                  role="progressbar"
                  aria-label="Top-7 Re-Ranked Developments Stock"
                  aria-valuenow={Math.min(stockCount, stockMax)}
                  aria-valuemin={0}
                  aria-valuemax={stockMax}
                >
                  <div className="podcast-stock-nodes" aria-hidden="true">
                    {Array.from({ length: stockMax }, (_, idx) => {
                      const isFilled = idx < stockCount;
                      const isTip = stockCount > 0 && idx === Math.min(stockCount, stockMax) - 1;
                      const entry = stock.entries[idx];
                      return (
                        <span
                          key={idx}
                          className={`podcast-stock-node${isFilled ? " is-filled" : ""}${
                            isTip ? " is-tip" : ""
                          }`}
                          title={entry ? `${idx + 1}. ${entry.title}` : `Slot ${idx + 1} open`}
                        >
                          <span className="podcast-stock-node-index mono">{idx + 1}</span>
                        </span>
                      );
                    })}
                  </div>
                  <div className="podcast-stock-summary">
                    <strong className="tabular-num">
                      {stockCount} / {stockMax} top developments ranked for next broadcast
                    </strong>
                    <span className="podcast-stock-flow-meta mono">
                      Weekly re-rank (novelty × breadth) · Inflow {stock.inflow_total} · Drained{" "}
                      {stock.drained_total} · Retention {retentionLimit} episodes
                    </span>
                  </div>
                </div>

                {stock.entries.length > 0 ? (
                  <div className="podcast-stock-queue">
                    <button
                      type="button"
                      className="podcast-queue-toggle"
                      aria-expanded={queueExpanded}
                      aria-controls="podcast-queued-stories"
                      onClick={() => setQueueExpanded((prev) => !prev)}
                    >
                      <span>
                        {queueExpanded
                          ? "Hide top-7 ranked developments"
                          : "Show top-7 ranked developments"}{" "}
                        ({stock.entries.length})
                      </span>
                      {queueExpanded ? (
                        <ChevronUp size={14} aria-hidden="true" />
                      ) : (
                        <ChevronDown size={14} aria-hidden="true" />
                      )}
                    </button>

                    {queueExpanded && (
                      <ol
                        id="podcast-queued-stories"
                        className="podcast-stock-list"
                        aria-label="Top-7 ranked developments for next broadcast"
                      >
                        {stock.entries.map((entry, idx) => (
                          <li key={entry.article_id} className="podcast-stock-list-item">
                            <span className="podcast-stock-item-num mono" aria-hidden="true">
                              {String(idx + 1).padStart(2, "0")}
                            </span>
                            <span className="podcast-stock-item-title">{entry.title}</span>
                            <span className="podcast-stock-item-meta mono">
                              {formatDateShort(entry.recorded_at)}
                              {typeof entry.importance_score === "number"
                                ? ` · ${normalizeScorePercent(entry.importance_score)}/100`
                                : ""}
                            </span>
                          </li>
                        ))}
                      </ol>
                    )}
                  </div>
                ) : (
                  <p className="podcast-stock-empty-note">
                    No developments ranked for this week yet — News Scout and Research Author build
                    the week&apos;s developments for End-of-Week Top-7 Re-Ranking (novelty ×
                    breadth).
                  </p>
                )}
              </div>

              <div className="podcast-ribbon-aside">
                <div className="podcast-ribbon-stat">
                  <span className="podcast-ribbon-eyebrow">
                    <Mic size={13} aria-hidden="true" />
                    <span>Next Host in Rotation</span>
                  </span>
                  <div className="podcast-ribbon-value">
                    {data.next_voice.voice_name} · {data.next_voice.voice_region}
                  </div>
                  <div className="podcast-ribbon-sub">
                    <span>{data.next_voice.voice_family}</span>
                    <span className="meta-sep" aria-hidden="true">
                      ·
                    </span>
                    <span className="podcast-rotation-sequence" aria-label="Voice region rotation US to UK to AUS">
                      {ROTATION_REGIONS.map((region, idx) => (
                        <span key={region}>
                          {idx > 0 && <span aria-hidden="true"> → </span>}
                          <span
                            className={
                              activeRegion === region ? "podcast-region-active" : undefined
                            }
                          >
                            {region}
                          </span>
                        </span>
                      ))}
                    </span>
                  </div>
                </div>

                <div className="podcast-ribbon-stat">
                  <span className="podcast-ribbon-eyebrow">
                    <User size={13} aria-hidden="true" />
                    <span>Greeting Listener</span>
                  </span>
                  <div className="podcast-ribbon-value">{listenerName}</div>
                  <div className="podcast-ribbon-sub">
                    Personalized from Entra ID sign-in profile
                  </div>
                </div>
              </div>
            </section>
          )}

          {sortedEpisodes.length === 0 ? (
            <section
              className="state-card empty-news-card"
              aria-label="No weekly podcast episodes produced yet"
            >
              <div className="empty-news-icon" aria-hidden="true">
                <Headphones size={26} />
              </div>
              <h3 className="empty-news-title">No weekly podcast episodes produced yet</h3>
              <p className="empty-news-copy">
                Every Sunday at <strong>08:00 UTC</strong>, <strong>Podcast Producer</strong>{" "}
                performs an <strong>End-of-Week Top-7 Re-Ranking</strong> (
                <code>novelty × breadth</code>) of the week&apos;s developments, writes a
                citation-validated <strong>Trends to Watch</strong> closing segment, and narrates
                the broadcast with rotating <strong>US → UK → AUS</strong> hosts, retaining the
                latest {retentionLimit} episodes in Azure Blob Storage.
              </p>
              <p className="empty-news-schedule tabular-num">
                Currently <strong>{stockCount}</strong> of <strong>{stockMax}</strong> top
                developments ranked for the next broadcast.
              </p>
              <div className="empty-news-actions">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={producing}
                  onClick={() => void handleProduceNow()}
                >
                  <Play size={15} aria-hidden="true" />
                  <span>{producing ? "Producing Episode…" : "Produce Episode Now"}</span>
                </button>
              </div>
            </section>
          ) : (
            <section
              aria-labelledby="podcast-episodes-heading"
              className="page-stack"
              style={{ gap: "1.15rem" }}
            >
              <div className="section-header section-header-compact">
                <h3 id="podcast-episodes-heading" className="drawer-title">
                  Latest {retentionLimit} Broadcasts
                </h3>
                <span className="section-meta-note">
                  {sortedEpisodes.length} retained in Azure Blob Storage · Newest first
                </span>
              </div>

              <div className="page-stack" style={{ gap: "1.2rem" }}>
                {sortedEpisodes.map((episode, index) => (
                  <PodcastEpisodeCard
                    key={episode.id}
                    episode={episode}
                    isLead={index === 0}
                    trendActionCount={actionCountsBySource[episode.id] ?? 0}
                    onOpenActions={onOpenActions}
                  />
                ))}
              </div>
            </section>
          )}
        </>
      )}

      <FeedbackCard
        targetType="adhoc"
        alwaysExpanded
        placeholder="Share steering feedback for Weekly Podcast tone, stories, or any agent and press Enter…"
      />
    </div>
  );
}
