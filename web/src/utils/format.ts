const AGENT_LABELS: Record<string, string> = {
  news_scout: "News Scout",
  trusted_site_scout: "Trusted Site Scout",
  trusted_source_scout: "Trusted Source Scout",
  research_author: "Research Author",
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
