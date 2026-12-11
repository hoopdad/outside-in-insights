const AGENT_LABELS: Record<string, string> = {
  news_scout: "News Scout",
  trusted_site_scout: "Trusted Site Scout",
  trusted_source_scout: "Trusted Source Scout",
  research_author: "Research Author",
  podcast_producer: "Podcast Producer",
  feedback_provider: "Feedback Provider",
  evaluator: "Decision-1.1 Evaluator",
};

export function formatAgentName(agentKey: string): string {
  const normalized = agentKey.trim().toLowerCase().replace(/[\s-]+/g, "_");
  if (AGENT_LABELS[normalized]) {
    return AGENT_LABELS[normalized];
  }
  return agentKey
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

/**
 * Normalizes scores that may arrive on a 0..1, 0..10, or 0..100 scale into a 0..100 percentage.
 */
export function normalizeScorePercent(value: number): number {
  if (!Number.isFinite(value) || value <= 0) return 0;
  if (value <= 1) return Math.round(value * 100);
  if (value <= 10) return Math.round(value * 10);
  return Math.min(100, Math.round(value));
}

export function formatScoreLabel(value: number): string {
  const pct = normalizeScorePercent(value);
  return `${pct}/100`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "Not yet visited";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(parsed);
}

export function formatDateShort(iso: string | null | undefined): string {
  if (!iso) return "Unknown date";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(parsed);
}

export function isSafeHttpUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

export function isSafeMediaUrl(rawUrl: string): boolean {
  if (!rawUrl || !rawUrl.trim()) return false;
  if (rawUrl.startsWith("/") && !rawUrl.startsWith("//")) {
    return true;
  }
  return isSafeHttpUrl(rawUrl);
}

export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "0:00";
  const rounded = Math.round(seconds);
  const hours = Math.floor(rounded / 3600);
  const mins = Math.floor((rounded % 3600) / 60);
  const secs = rounded % 60;
  if (hours > 0) {
    return `${hours}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toFixed(1)} KB`;
  const mb = kb / 1024;
  return `${mb.toFixed(1)} MB`;
}

export function formatAudioFormat(contentType: string): string {
  const lower = (contentType || "").toLowerCase();
  if (lower.includes("mpeg") || lower.includes("mp3")) return "MP3";
  if (lower.includes("wav")) return "WAV";
  if (lower.includes("ogg")) return "OGG";
  if (lower.includes("mp4") || lower.includes("aac") || lower.includes("m4a")) return "M4A";
  const slashIdx = lower.indexOf("/");
  if (slashIdx >= 0 && slashIdx < lower.length - 1) {
    return lower.slice(slashIdx + 1).toUpperCase();
  }
  return "AUDIO";
}

export function extractHostname(rawUrl: string): string | null {
  try {
    const parsed = new URL(rawUrl);
    return parsed.hostname.replace(/^www\./i, "");
  } catch {
    return null;
  }
}

export type RichBlock =
  | { type: "heading"; text: string }
  | { type: "list"; items: string[] }
  | { type: "paragraph"; text: string };

/**
 * Parses lightweight structured prose (headings, bullet lists, paragraphs) safely into JSX blocks
 * without using dangerouslySetInnerHTML.
 */
export function parseRichBlocks(text: string): RichBlock[] {
  const blocks: RichBlock[] = [];
  const rawChunks = text
    .replace(/\r\n/g, "\n")
    .split(/\n{2,}/)
    .map((chunk) => chunk.trim())
    .filter(Boolean);

  for (const chunk of rawChunks) {
    const lines = chunk.split("\n").map((l) => l.trim()).filter(Boolean);
    if (lines.length === 1 && /^#{1,4}\s+/.test(lines[0])) {
      blocks.push({ type: "heading", text: lines[0].replace(/^#{1,4}\s+/, "") });
      continue;
    }

    if (lines.every((l) => /^[-*•]\s+/.test(l))) {
      blocks.push({
        type: "list",
        items: lines.map((l) => l.replace(/^[-*•]\s+/, "")),
      });
      continue;
    }

    // Handle chunk starting with a heading followed by body lines
    if (lines.length > 1 && /^#{1,4}\s+/.test(lines[0])) {
      blocks.push({ type: "heading", text: lines[0].replace(/^#{1,4}\s+/, "") });
      const rest = lines.slice(1);
      if (rest.every((l) => /^[-*•]\s+/.test(l))) {
        blocks.push({
          type: "list",
          items: rest.map((l) => l.replace(/^[-*•]\s+/, "")),
        });
      } else {
        blocks.push({ type: "paragraph", text: rest.join(" ") });
      }
      continue;
    }

    blocks.push({ type: "paragraph", text: lines.join(" ") });
  }

  return blocks;
}
