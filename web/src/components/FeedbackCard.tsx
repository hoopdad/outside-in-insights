import { useId, useState, type FormEvent } from "react";
import { AlertCircle, CheckCircle2, MessageSquarePlus, Send, Sparkles } from "lucide-react";
import { apiClient, ApiError } from "../api/client";
import type { FeedbackRecord, FeedbackStatus, FeedbackTargetType } from "../types/api";
import { formatAgentName } from "../utils/format";

export interface FeedbackToggleButtonProps {
  expanded: boolean;
  onToggle: () => void;
  targetLabel: string;
  controlsId: string;
}

export function FeedbackToggleButton({
  expanded,
  onToggle,
  targetLabel,
  controlsId,
}: FeedbackToggleButtonProps) {
  const label = `Give feedback on ${targetLabel}`;
  return (
    <button
      type="button"
      className="btn-icon"
      aria-expanded={expanded}
      aria-controls={controlsId}
      aria-label={label}
      title={label}
      onClick={onToggle}
    >
      <MessageSquarePlus size={16} aria-hidden="true" />
    </button>
  );
}

interface FeedbackCardProps {
  targetType: FeedbackTargetType;
  targetId?: string | null;
  targetLabel?: string | null;
  alwaysExpanded?: boolean;
  expanded?: boolean;
  panelId?: string;
  placeholder?: string;
  onFeedbackRecorded?: (record: FeedbackRecord) => void;
}

function getStatusBadge(status: FeedbackStatus): {
  label: string;
  badgeClass: string;
  resultClass: string;
  isError: boolean;
} {
  switch (status) {
    case "included":
      return {
        label: "Included",
        badgeClass: "badge badge-success",
        resultClass: "feedback-result feedback-result-included",
        isError: false,
      };
    case "rejected_conflict":
      return {
        label: "Not Included • Conflict",
        badgeClass: "badge badge-amber",
        resultClass: "feedback-result feedback-result-warning",
        isError: false,
      };
    case "rejected_redundant":
      return {
        label: "Not Included • Redundant",
        badgeClass: "badge badge-amber",
        resultClass: "feedback-result feedback-result-warning",
        isError: false,
      };
    case "rejected_goal_deviation":
      return {
        label: "Not Included • Outside Core Goals",
        badgeClass: "badge badge-amber",
        resultClass: "feedback-result feedback-result-warning",
        isError: false,
      };
    case "error":
    default:
      return {
        label: "Error",
        badgeClass: "badge badge-danger",
        resultClass: "feedback-result feedback-result-error",
        isError: true,
      };
  }
}

export function FeedbackCard({
  targetType,
  targetId = null,
  targetLabel = null,
  alwaysExpanded = false,
  expanded = false,
  panelId,
  placeholder,
  onFeedbackRecorded,
}: FeedbackCardProps) {
  const autoId = useId();
  const inputId = `${autoId}-input`;
  const [message, setMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<FeedbackRecord | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);

  const isVisible = alwaysExpanded || expanded;
  if (!isVisible) {
    return null;
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = message.trim();
    if (!trimmed || submitting) return;

    setSubmitting(true);
    setErrorText(null);
    try {
      const response = await apiClient.submitFeedback({
        message: trimmed,
        target_type: targetType,
        target_id: targetId,
        target_label: targetLabel,
      });
      setResult(response);
      setMessage("");
      onFeedbackRecorded?.(response);
    } catch (err) {
      const detail =
        err instanceof ApiError
          ? err.detail
          : err instanceof Error
            ? err.message
            : "Unable to send feedback right now.";
      setErrorText(detail);
      setResult(null);
    } finally {
      setSubmitting(false);
    }
  };

  const defaultPlaceholder = alwaysExpanded
    ? "Share steering feedback for any agent (e.g., focus more on parametric reinsurance claims) and press Enter…"
    : targetType === "action"
      ? "Steer how the Action Agent drafts proposals, emails, decks, or meetings…"
      : `Send single-turn feedback for ${targetLabel ?? "this item"} and press Enter…`;

  const statusMeta = result ? getStatusBadge(result.status) : null;

  const innerContent = (
    <>
      <form className="feedback-form" onSubmit={handleSubmit}>
        <label htmlFor={inputId} className="sr-only">
          {alwaysExpanded
            ? "Feedback for Outside-in"
            : targetType === "action"
              ? `Single-turn feedback for action ${targetLabel ?? "draft"}`
              : `Single-turn feedback for ${targetLabel ?? "item"}`}
        </label>
        <div className="feedback-input-row">
          <input
            id={inputId}
            type="text"
            className="text-input"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            placeholder={placeholder ?? defaultPlaceholder}
            disabled={submitting}
            autoComplete="off"
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={submitting || !message.trim()}
            aria-label={alwaysExpanded ? "Submit feedback for Outside-in" : "Submit item feedback"}
          >
            <Send size={14} aria-hidden="true" />
            <span>{submitting ? "Sending…" : "Send"}</span>
          </button>
        </div>
        <p className="feedback-hint">
          Single turn, not a chat — press Enter to route directly to the Feedback Provider agent.
        </p>
      </form>

      <div aria-live="polite" aria-atomic="true">
        {errorText && (
          <div className="feedback-result feedback-result-error" role="alert">
            <div className="feedback-result-header">
              <span className="badge badge-danger">
                <AlertCircle size={13} aria-hidden="true" />
                Error
              </span>
            </div>
            <p className="feedback-assessment">{errorText}</p>
          </div>
        )}

        {result && statusMeta && (
          <div className={statusMeta.resultClass}>
            <div className="feedback-result-header">
              <span className={statusMeta.badgeClass}>
                {result.included ? (
                  <CheckCircle2 size={13} aria-hidden="true" />
                ) : (
                  <AlertCircle size={13} aria-hidden="true" />
                )}
                {statusMeta.label}
              </span>

              {result.routed_agents.map((agent) => (
                <span key={agent} className="badge badge-cobalt">
                  {formatAgentName(agent)}
                </span>
              ))}

              {result.addendum_summary && (
                <span className="badge badge-neutral">Addendum updated</span>
              )}
            </div>

            {result.error_message && (
              <p className="feedback-assessment">{result.error_message}</p>
            )}

            {result.assessment_paragraph && (
              <p className="feedback-assessment">{result.assessment_paragraph}</p>
            )}
          </div>
        )}
      </div>
    </>
  );

  if (alwaysExpanded) {
    return (
      <section
        id={panelId}
        className="feedback-bottom-panel"
        aria-labelledby={`${autoId}-heading`}
      >
        <div className="feedback-bottom-header">
          <h2 id={`${autoId}-heading`} className="feedback-bottom-title">
            <Sparkles size={18} aria-hidden="true" />
            Feedback for Outside-in
          </h2>
          <span className="badge badge-teal">Live Addendum Steering</span>
        </div>
        {innerContent}
      </section>
    );
  }

  return (
    <div id={panelId} className="feedback-inline-wrap">
      {innerContent}
    </div>
  );
}
