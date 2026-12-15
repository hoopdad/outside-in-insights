import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import {
  AlertCircle,
  ArrowUpRight,
  BookOpen,
  Calendar,
  CalendarCheck2,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Clock,
  Copy,
  Download,
  ExternalLink,
  FileText,
  FolderOpen,
  Hash,
  Layers,
  Mail,
  MapPin,
  MessageSquare,
  Newspaper,
  Paperclip,
  Pencil,
  Quote,
  Radio,
  ShieldCheck,
  StickyNote,
  Users,
  X,
  XCircle,
} from "lucide-react";
import { apiClient } from "../api/client";
import type {
  ActionItem,
  ActionSourceType,
  ActionStatus,
  ActionType,
  EvidenceSummaryRef,
} from "../types/api";
import {
  extractHostname,
  formatDateShort,
  formatDateTime,
  formatFileSize,
  formatScoreLabel,
  isSafeHttpUrl,
  normalizeScorePercent,
} from "../utils/format";
import { FeedbackCard, FeedbackToggleButton } from "./FeedbackCard";
import {
  ACTION_TYPE_TO_MICROSOFT_SERVICE,
  MicrosoftServiceIcon,
  type MicrosoftServiceId,
} from "./MicrosoftServiceIcon";

export interface ActionCardProps {
  action: ActionItem;
  busy?: boolean;
  onApprove: (actionId: string) => Promise<void> | void;
  onDismiss: (actionId: string, reason?: string) => Promise<void> | void;
  onSaveEdit: (
    actionId: string,
    update: { title?: string; payload: Record<string, unknown> },
  ) => Promise<void> | void;
  onJumpToSource?: (sourceType: ActionSourceType, sourceId: string) => void;
  onViewInWorkspace?: (action: ActionItem) => void;
  onFeedbackSubmitted?: () => void;
}

interface ActionTypeMeta {
  service: MicrosoftServiceId;
  label: string;
  approveLabel: string;
  previewHeader: string;
  defaultExt: string;
  renderIcon: (size?: number) => ReactNode;
}

const ACTION_TYPE_META: Record<ActionType, ActionTypeMeta> = {
  pitch_deck: {
    service: ACTION_TYPE_TO_MICROSOFT_SERVICE.pitch_deck,
    label: "PowerPoint Pitch Deck",
    approveLabel: "Approve & Publish to SharePoint",
    previewHeader: "PowerPoint Presentation Preview",
    defaultExt: ".pptx",
    renderIcon: (size = 16) => (
      <MicrosoftServiceIcon
        service={ACTION_TYPE_TO_MICROSOFT_SERVICE.pitch_deck}
        size={size}
        decorative
      />
    ),
  },
  proposal_doc: {
    service: ACTION_TYPE_TO_MICROSOFT_SERVICE.proposal_doc,
    label: "Word Proposal / Memo",
    approveLabel: "Approve & Publish to SharePoint",
    previewHeader: "Word Document Preview",
    defaultExt: ".docx",
    renderIcon: (size = 16) => (
      <MicrosoftServiceIcon
        service={ACTION_TYPE_TO_MICROSOFT_SERVICE.proposal_doc}
        size={size}
        decorative
      />
    ),
  },
  calendar_invite: {
    service: ACTION_TYPE_TO_MICROSOFT_SERVICE.calendar_invite,
    label: "Calendar Invite",
    approveLabel: "Approve & Book",
    previewHeader: "Outlook Calendar Invite Preview",
    defaultExt: ".ics",
    renderIcon: (size = 16) => (
      <MicrosoftServiceIcon
        service={ACTION_TYPE_TO_MICROSOFT_SERVICE.calendar_invite}
        size={size}
        decorative
      />
    ),
  },
  email_draft: {
    service: ACTION_TYPE_TO_MICROSOFT_SERVICE.email_draft,
    label: "Outlook Email Draft",
    approveLabel: "Approve & Send",
    previewHeader: "Outlook Compose Preview",
    defaultExt: ".eml",
    renderIcon: (size = 16) => (
      <MicrosoftServiceIcon
        service={ACTION_TYPE_TO_MICROSOFT_SERVICE.email_draft}
        size={size}
        decorative
      />
    ),
  },
  teams_message: {
    service: ACTION_TYPE_TO_MICROSOFT_SERVICE.teams_message,
    label: "Teams Message",
    approveLabel: "Approve & Post",
    previewHeader: "Microsoft Teams Channel Card",
    defaultExt: ".md",
    renderIcon: (size = 16) => (
      <MicrosoftServiceIcon
        service={ACTION_TYPE_TO_MICROSOFT_SERVICE.teams_message}
        size={size}
        decorative
      />
    ),
  },
  sharepoint_brief: {
    service: ACTION_TYPE_TO_MICROSOFT_SERVICE.sharepoint_brief,
    label: "SharePoint Brief",
    approveLabel: "Approve & Publish to SharePoint",
    previewHeader: "SharePoint Site Page Preview",
    defaultExt: ".html",
    renderIcon: (size = 16) => (
      <MicrosoftServiceIcon
        service={ACTION_TYPE_TO_MICROSOFT_SERVICE.sharepoint_brief}
        size={size}
        decorative
      />
    ),
  },
};

const STATUS_META: Record<
  ActionStatus,
  { label: string; badgeClass: string; renderIcon: () => ReactNode }
> = {
  draft_ready: {
    label: "Awaiting Approval",
    badgeClass: "action-status-badge action-status-draft",
    renderIcon: () => <Clock size={12} aria-hidden="true" />,
  },
  approved: {
    label: "Approved & Committed",
    badgeClass: "action-status-badge action-status-approved",
    renderIcon: () => <CheckCircle2 size={12} aria-hidden="true" />,
  },
  dismissed: {
    label: "Dismissed",
    badgeClass: "action-status-badge action-status-dismissed",
    renderIcon: () => <XCircle size={12} aria-hidden="true" />,
  },
};

interface IndexedEvidence {
  code: string;
  index: number;
  ref: EvidenceSummaryRef;
}

interface NormalizedSlide {
  title: string;
  subtitle: string;
  kicker: string;
  callout: string;
  bullets: string[];
  speakerNotes: string;
  citationIds: string[];
}

interface NormalizedSection {
  heading: string;
  body: string;
  bullets: string[];
  citationIds: string[];
}

interface NormalizedRelatedDoc {
  title: string;
  library: string;
  note: string;
  url: string | null;
}

interface EditableSlide {
  title: string;
  bulletsText: string;
  speakerNotes: string;
}

interface DraftEditorState {
  title: string;
  // email_draft
  emailSubject: string;
  emailBody: string;
  // teams_message
  teamsHeadline: string;
  teamsBody: string;
  teamsBulletsText: string;
  // calendar_invite
  calendarSubject: string;
  calendarLocation: string;
  calendarAgendaText: string;
  // pitch_deck
  deckTitle: string;
  deckSlides: EditableSlide[];
  editingSlideIndex: number;
  // proposal_doc
  docTitle: string;
  executiveSummary: string;
  nextStepsText: string;
  // sharepoint_brief
  pageTitle: string;
  pageSummary: string;
}

function asRecord(value: unknown): Record<string, unknown> {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return {};
}

function asRecordArray(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  return value.filter(
    (entry): entry is Record<string, unknown> =>
      Boolean(entry) && typeof entry === "object" && !Array.isArray(entry),
  );
}

function asString(value: unknown, fallback = ""): string {
  if (typeof value === "string") {
    const trimmed = value.trim();
    return trimmed || fallback;
  }
  return fallback;
}

function asStringArray(value: unknown): string[] {
  if (typeof value === "string") {
    const trimmed = value.trim();
    return trimmed ? [trimmed] : [];
  }
  if (!Array.isArray(value)) return [];
  const items: string[] = [];
  for (const entry of value) {
    if (typeof entry === "string") {
      const cleaned = entry.trim();
      if (cleaned) items.push(cleaned);
    } else if (entry && typeof entry === "object" && !Array.isArray(entry)) {
      const rec = entry as Record<string, unknown>;
      const text = asString(
        rec.text ?? rec.title ?? rec.name ?? rec.label ?? rec.summary ?? rec.filename,
      );
      if (text) items.push(text);
    }
  }
  return items;
}

function formatContactEntry(entry: unknown): string {
  if (typeof entry === "string") {
    return entry.trim();
  }
  if (entry && typeof entry === "object" && !Array.isArray(entry)) {
    const rec = entry as Record<string, unknown>;
    const name = asString(rec.name ?? rec.display_name ?? rec.cn);
    const email = asString(rec.email ?? rec.address ?? rec.email_address);
    if (name && email && !name.includes(email)) {
      return `${name} <${email}>`;
    }
    return email || name;
  }
  return "";
}

function extractContacts(value: unknown): string[] {
  if (typeof value === "string") {
    return value
      .split(",")
      .map((part) => part.trim())
      .filter(Boolean);
  }
  if (!Array.isArray(value)) return [];
  return value.map(formatContactEntry).filter(Boolean);
}

function parseLinesToArray(text: string): string[] {
  return text
    .replace(/\r\n/g, "\n")
    .split("\n")
    .map((line) => line.trimStart().replace(/^(?:[-*•]\s+|\d+[.)]\s+)/, "").trim())
    .filter(Boolean);
}

function splitParagraphs(text: string): string[] {
  return text
    .replace(/\r\n/g, "\n")
    .split(/\n\s*\n/)
    .map((chunk) => chunk.trim())
    .filter(Boolean);
}

function formatReportedPublishedAt(raw?: string | null): string {
  const trimmed = (raw ?? "").trim();
  if (!trimmed || trimmed.toLowerCase() === "unknown") {
    return "Date unknown";
  }
  return formatDateShort(trimmed);
}

function formatUtcRange(
  startRaw: string,
  endRaw: string,
): { rangeText: string; durationLabel: string | null } {
  if (!startRaw) {
    return { rangeText: "Time slot pending", durationLabel: null };
  }
  const start = new Date(startRaw);
  const end = endRaw ? new Date(endRaw) : null;
  if (Number.isNaN(start.getTime())) {
    return {
      rangeText: endRaw ? `${startRaw} – ${endRaw}` : startRaw,
      durationLabel: null,
    };
  }

  const dateFmt = new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    weekday: "short",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
  const timeFmt = new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });

  if (!end || Number.isNaN(end.getTime())) {
    return {
      rangeText: `${dateFmt.format(start)} · ${timeFmt.format(start)} UTC`,
      durationLabel: null,
    };
  }

  const diffMins = Math.round((end.getTime() - start.getTime()) / 60000);
  const durationLabel =
    diffMins > 0
      ? diffMins >= 60 && diffMins % 60 === 0
        ? `${diffMins / 60} hr`
        : `${diffMins} min`
      : null;

  const sameUtcDay =
    start.getUTCFullYear() === end.getUTCFullYear() &&
    start.getUTCMonth() === end.getUTCMonth() &&
    start.getUTCDate() === end.getUTCDate();

  if (sameUtcDay) {
    return {
      rangeText: `${dateFmt.format(start)} · ${timeFmt.format(start)}–${timeFmt.format(end)} UTC`,
      durationLabel,
    };
  }

  return {
    rangeText: `${dateFmt.format(start)} ${timeFmt.format(start)} UTC – ${dateFmt.format(end)} ${timeFmt.format(end)} UTC`,
    durationLabel,
  };
}

function getDownloadLabel(actionType: ActionType, filename?: string | null): string {
  const cleanName = (filename ?? "").trim().toLowerCase();
  const dotIdx = cleanName.lastIndexOf(".");
  const ext = dotIdx >= 0 && dotIdx < cleanName.length - 1 ? cleanName.slice(dotIdx) : "";
  if (ext === ".pptx" || ext === ".docx" || ext === ".ics" || ext === ".eml" || ext === ".md" || ext === ".html") {
    return `Download ${ext}`;
  }
  return `Download ${ACTION_TYPE_META[actionType].defaultExt}`;
}

function buildEvidenceIndex(evidenceRefs: EvidenceSummaryRef[]): {
  items: IndexedEvidence[];
  lookup: Map<string, IndexedEvidence>;
} {
  const items: IndexedEvidence[] = [];
  const lookup = new Map<string, IndexedEvidence>();
  evidenceRefs.forEach((ref, idx) => {
    const code = `C${idx + 1}`;
    const entry: IndexedEvidence = { code, index: idx, ref };
    items.push(entry);
    if (ref.id) {
      lookup.set(ref.id, entry);
      lookup.set(ref.id.toLowerCase(), entry);
    }
    lookup.set(code, entry);
    lookup.set(code.toLowerCase(), entry);
    lookup.set(`[${code}]`, entry);
    lookup.set(`[${code.toLowerCase()}]`, entry);
  });
  return { items, lookup };
}

function resolveCitationChips(
  rawIds: string[],
  lookup: Map<string, IndexedEvidence>,
): IndexedEvidence[] {
  const seen = new Set<string>();
  const resolved: IndexedEvidence[] = [];
  for (const raw of rawIds) {
    const stripped = raw.trim().replace(/^\[|\]$/g, "");
    const found =
      lookup.get(raw.trim()) ??
      lookup.get(stripped) ??
      lookup.get(stripped.toLowerCase());
    if (found && !seen.has(found.code)) {
      seen.add(found.code);
      resolved.push(found);
    }
  }
  return resolved;
}

function renderContextChipIcon(chipText: string): ReactNode {
  const lower = chipText.toLowerCase();
  if (lower.startsWith("outlook:") || lower.includes("mail") || lower.includes("thread")) {
    return <Mail size={12} aria-hidden="true" />;
  }
  if (lower.startsWith("calendar:") || lower.includes("slot") || lower.includes("meeting")) {
    return <Calendar size={12} aria-hidden="true" />;
  }
  if (lower.startsWith("teams:") || lower.includes("#")) {
    return <MessageSquare size={12} aria-hidden="true" />;
  }
  if (lower.startsWith("sharepoint:") || lower.includes("dossier") || lower.includes("policy")) {
    return <FolderOpen size={12} aria-hidden="true" />;
  }
  return <Layers size={12} aria-hidden="true" />;
}

/* ---------------------------------------------------------------------------
 * Payload Normalizers (compatible with action_validator.py, action_artifacts.py,
 * and web/src/types/api.ts shapes)
 * -------------------------------------------------------------------------*/

function extractEmailData(action: ActionItem) {
  const payload = asRecord(action.payload);
  const to = extractContacts(payload.to ?? payload.recipients ?? payload.to_recipients);
  const cc = extractContacts(payload.cc ?? payload.cc_recipients);
  const subject = asString(payload.subject ?? payload.title, action.title);
  const greeting = asString(payload.greeting ?? payload.salutation);
  const rawBody =
    payload.body_text ?? payload.body ?? payload.message ?? payload.paragraphs;
  let body = "";
  if (Array.isArray(rawBody)) {
    body = asStringArray(rawBody).join("\n\n");
  } else {
    body = asString(rawBody);
  }
  const bullets = asStringArray(payload.key_points ?? payload.bullets ?? payload.highlights);
  const closing = asString(payload.call_to_action ?? payload.closing ?? payload.next_step);

  const companionLabels: string[] = [];
  const seenLabels = new Set<string>();
  const addChip = (label: string) => {
    const clean = label.trim();
    if (clean && !seenLabels.has(clean.toLowerCase())) {
      seenLabels.add(clean.toLowerCase());
      companionLabels.push(clean);
    }
  };

  for (const att of asStringArray(payload.attachments)) {
    addChip(att);
  }

  const companionType = asString(payload.companion_action_type) as ActionType | "";
  if (companionType && companionType in ACTION_TYPE_META) {
    const meta = ACTION_TYPE_META[companionType];
    addChip(`Companion ${meta.label} (${meta.defaultExt})`);
  } else if (companionType) {
    addChip(`Companion attachment: ${companionType}`);
  }

  const attachedActionIds = asStringArray(payload.attached_action_ids);
  const attachedIds = action.artifact?.attached_artifact_ids ?? [];
  if (attachedIds.length > 0 && companionLabels.length === 0) {
    for (const id of attachedIds) {
      addChip(`Attached artifact: ${id}`);
    }
  } else if (attachedActionIds.length > 0 && companionLabels.length === 0) {
    addChip(
      attachedActionIds.length === 1
        ? "Companion artifact attached"
        : `${attachedActionIds.length} companion artifacts attached`,
    );
  }

  return {
    to,
    cc,
    subject,
    greeting,
    body,
    bullets,
    closing,
    companionLabels,
    hasAttachedArtifacts: companionLabels.length > 0,
  };
}

function extractTeamsData(action: ActionItem) {
  const payload = asRecord(action.payload);
  const rawChannel = asString(
    payload.channel_name ?? payload.channel ?? payload.channel_id ?? payload.target_channel,
    "general",
  );
  const channelName = rawChannel.replace(/^#+/, "");
  const mentions = asStringArray(payload.mentions ?? payload.at_mentions).map((mention) =>
    mention.startsWith("@") ? mention : `@${mention}`,
  );
  const headline = asString(payload.headline ?? payload.title, action.title);
  const body = asString(
    payload.body_markdown ?? payload.body ?? payload.summary ?? payload.message,
  );
  const bullets = asStringArray(
    payload.bullets ?? payload.key_points ?? payload.highlights ?? payload.action_items,
  );
  const callToAction = asString(payload.call_to_action ?? payload.next_step ?? payload.ask);

  return { channelName, mentions, headline, body, bullets, callToAction };
}

function buildTeamsMarkdown(
  teams: ReturnType<typeof extractTeamsData>,
  action: ActionItem,
  evidenceItems: IndexedEvidence[],
): string {
  const lines: string[] = [
    `**Channel:** #${teams.channelName}`,
    `**From:** ${action.persona_name} — ${action.persona_role}`,
  ];
  if (teams.mentions.length > 0) {
    lines.push(`**Mentions:** ${teams.mentions.join(", ")}`);
  }
  lines.push("", "---", "", `### **${teams.headline}**`);
  if (teams.body) {
    lines.push("", teams.body);
  }
  if (teams.bullets.length > 0) {
    lines.push("");
    for (const bullet of teams.bullets) {
      lines.push(`- ${bullet}`);
    }
  }
  if (teams.callToAction) {
    lines.push("", `**Recommended Next Step:** ${teams.callToAction}`);
  }
  if (evidenceItems.length > 0) {
    lines.push("", "**Verified References**");
    for (const item of evidenceItems) {
      const domain = item.ref.domain?.trim() || extractHostname(item.ref.url) || "Verified source";
      const safeUrl = isSafeHttpUrl(item.ref.url) ? item.ref.url : null;
      const title = item.ref.title?.trim() || domain;
      if (safeUrl) {
        lines.push(`- **[${item.code}]** [${title}](${safeUrl}) — \`${domain}\``);
      } else {
        lines.push(`- **[${item.code}]** ${title} — \`${domain}\``);
      }
    }
  }
  return lines.join("\n").trim();
}

function extractCalendarData(action: ActionItem) {
  const payload = asRecord(action.payload);
  const subject = asString(payload.subject ?? payload.summary ?? payload.title, action.title);
  const startIso = asString(
    payload.start_iso ?? payload.start_at ?? payload.start_time ?? payload.start,
  );
  const endIso = asString(payload.end_iso ?? payload.end_at ?? payload.end_time ?? payload.end);
  const location = asString(payload.location, "Microsoft Teams Meeting");
  const attendees = extractContacts(payload.attendees ?? payload.participants);
  const conflictFree = payload.conflict_free !== false;

  const rawAgenda = payload.agenda ?? payload.agenda_items ?? payload.bullets;
  let agendaItems: string[] = [];
  if (Array.isArray(rawAgenda)) {
    agendaItems = asStringArray(rawAgenda);
  } else if (typeof rawAgenda === "string" && rawAgenda.trim()) {
    agendaItems = parseLinesToArray(rawAgenda);
  }
  if (agendaItems.length === 0 && Array.isArray(payload.agenda_items)) {
    agendaItems = asStringArray(payload.agenda_items);
  }

  const description = asString(
    payload.description ?? payload.objective ?? payload.notes ?? payload.context,
  );

  return {
    subject,
    startIso,
    endIso,
    location,
    attendees,
    conflictFree,
    agendaItems,
    description,
  };
}

function extractPitchDeckData(action: ActionItem) {
  const payload = asRecord(action.payload);
  const deckTitle = asString(payload.deck_title ?? payload.title, action.title);
  const subtitle = asString(payload.subtitle);
  const audience = asString(payload.audience ?? payload.target_account ?? payload.recipient);
  const libraryName = asString(
    payload.target_library_name ?? payload.sharepoint_library_name ?? payload.sharepoint_library_id,
  );

  const rawSlides = asRecordArray(payload.slides);
  const slides: NormalizedSlide[] = rawSlides.map((slide, idx) => ({
    title: asString(slide.title ?? slide.heading, `Slide ${idx + 1}`),
    subtitle: asString(slide.subtitle ?? slide.key_message),
    kicker: asString(slide.kicker),
    callout: asString(slide.callout),
    bullets: asStringArray(slide.bullets ?? slide.points ?? slide.items),
    speakerNotes: asString(slide.speaker_notes ?? slide.notes),
    citationIds: asStringArray(slide.citation_ids ?? slide.evidence_ids ?? slide.citations),
  }));

  return { deckTitle, subtitle, audience, libraryName, slides };
}

function extractSections(raw: unknown): NormalizedSection[] {
  return asRecordArray(raw).map((sec, idx) => ({
    heading: asString(sec.heading ?? sec.title, `Section ${idx + 1}`),
    body: asString(sec.body ?? sec.content ?? sec.narrative),
    bullets: asStringArray(sec.bullets ?? sec.points ?? sec.items),
    citationIds: asStringArray(sec.citation_ids ?? sec.evidence_ids ?? sec.citations),
  }));
}

function extractProposalData(action: ActionItem) {
  const payload = asRecord(action.payload);
  const docTitle = asString(
    payload.document_title ?? payload.doc_title ?? payload.title,
    action.title,
  );
  const subtitle = asString(payload.subtitle);
  const docKind = asString(
    payload.document_kind ?? payload.kind ?? payload.doc_type,
    "Executive Proposal",
  );
  const rawAudience = payload.audience ?? payload.recipient ?? payload.prepared_for;
  const audience = Array.isArray(rawAudience)
    ? asStringArray(rawAudience).join(", ")
    : asString(rawAudience);
  const executiveSummary = asString(payload.executive_summary ?? payload.summary);
  const callout = asString(payload.callout);
  const sections = extractSections(payload.sections);
  const nextSteps = asStringArray(
    payload.recommended_next_steps ?? payload.next_steps ?? payload.action_items,
  );

  return { docTitle, subtitle, docKind, audience, executiveSummary, callout, sections, nextSteps };
}

function extractSharePointData(action: ActionItem) {
  const payload = asRecord(action.payload);
  const pageTitle = asString(payload.page_title ?? payload.title, action.title);
  const subtitle = asString(payload.subtitle);
  const siteName = asString(
    payload.site_name ??
      payload.library_name ??
      payload.library ??
      payload.hub ??
      payload.sharepoint_site ??
      payload.sharepoint_library_id ??
      payload.library_id,
    "Crestline SharePoint Portal",
  );
  const category = asString(
    payload.category ?? payload.page_kind ?? payload.badge,
    "Market Advisory",
  );
  const summary = asString(payload.summary ?? payload.executive_summary);
  const callout = asString(payload.callout);
  const sections = extractSections(payload.sections);
  const nextSteps = asStringArray(payload.recommended_next_steps ?? payload.next_steps);
  const tags = asStringArray(payload.tags);

  const rawRelated =
    payload.related_documents ??
    payload.related_workspace_documents ??
    payload.workspace_documents ??
    payload.related_docs;

  const relatedDocs: NormalizedRelatedDoc[] = [];
  const entries = Array.isArray(rawRelated)
    ? rawRelated
    : rawRelated !== undefined && rawRelated !== null
      ? [rawRelated]
      : [];

  for (const entry of entries) {
    if (typeof entry === "string" && entry.trim()) {
      relatedDocs.push({ title: entry.trim(), library: "", note: "", url: null });
    } else if (entry && typeof entry === "object" && !Array.isArray(entry)) {
      const rec = entry as Record<string, unknown>;
      const title = asString(rec.title ?? rec.name);
      if (!title) continue;
      const rawUrl = asString(rec.url);
      relatedDocs.push({
        title,
        library: asString(rec.library ?? rec.folder ?? rec.path),
        note: asString(rec.note ?? rec.description),
        url: rawUrl && isSafeHttpUrl(rawUrl) ? rawUrl : null,
      });
    }
  }

  return {
    pageTitle,
    subtitle,
    siteName,
    category,
    summary,
    callout,
    sections,
    nextSteps,
    tags,
    relatedDocs,
  };
}

function buildInitialEditorState(action: ActionItem, currentSlideIndex: number): DraftEditorState {
  const email = extractEmailData(action);
  const teams = extractTeamsData(action);
  const calendar = extractCalendarData(action);
  const deck = extractPitchDeckData(action);
  const proposal = extractProposalData(action);
  const sp = extractSharePointData(action);

  const deckSlides: EditableSlide[] = deck.slides.map((slide) => ({
    title: slide.title,
    bulletsText: slide.bullets.join("\n"),
    speakerNotes: slide.speakerNotes,
  }));

  return {
    title: action.title,
    emailSubject: email.subject,
    emailBody: email.body,
    teamsHeadline: teams.headline,
    teamsBody: teams.body,
    teamsBulletsText: teams.bullets.join("\n"),
    calendarSubject: calendar.subject,
    calendarLocation: calendar.location,
    calendarAgendaText: calendar.agendaItems.join("\n"),
    deckTitle: deck.deckTitle,
    deckSlides,
    editingSlideIndex: Math.min(currentSlideIndex, Math.max(0, deckSlides.length - 1)),
    docTitle: proposal.docTitle,
    executiveSummary: proposal.executiveSummary,
    nextStepsText: proposal.nextSteps.join("\n"),
    pageTitle: sp.pageTitle,
    pageSummary: sp.summary,
  };
}

function buildUpdatedPayload(
  action: ActionItem,
  state: DraftEditorState,
): Record<string, unknown> {
  const base: Record<string, unknown> = { ...action.payload };

  switch (action.action_type) {
    case "email_draft": {
      const subject = state.emailSubject.trim() || action.title;
      const body = state.emailBody.trim();
      return {
        ...base,
        subject,
        body_text: body,
        body,
      };
    }

    case "teams_message": {
      const headline = state.teamsHeadline.trim() || action.title;
      const body = state.teamsBody.trim();
      const bullets = parseLinesToArray(state.teamsBulletsText);
      const updated: Record<string, unknown> = {
        ...base,
        headline,
        body_markdown: body,
        body,
      };
      if ("summary" in base) {
        updated.summary = body;
      }
      if (bullets.length > 0 || "bullets" in base) {
        updated.bullets = bullets;
      }
      return updated;
    }

    case "calendar_invite": {
      const subject = state.calendarSubject.trim() || action.title;
      const location = state.calendarLocation.trim() || "Microsoft Teams Meeting";
      const agenda = parseLinesToArray(state.calendarAgendaText);
      const updated: Record<string, unknown> = {
        ...base,
        subject,
        title: subject,
        location,
        agenda,
      };
      if ("summary" in base) {
        updated.summary = subject;
      }
      if ("agenda_items" in base) {
        updated.agenda_items = agenda;
      }
      return updated;
    }

    case "pitch_deck": {
      const existingSlides = asRecordArray(base.slides);
      const mergedSlides = state.deckSlides.map((edited, idx) => {
        const orig = existingSlides[idx] ?? {};
        const nextBullets = parseLinesToArray(edited.bulletsText);
        const nextNotes = edited.speakerNotes.trim();
        const slideObj: Record<string, unknown> = {
          ...orig,
          title: edited.title.trim() || `Slide ${idx + 1}`,
          bullets: nextBullets.length > 0 ? nextBullets : asStringArray(orig.bullets),
          speaker_notes: nextNotes,
        };
        if ("notes" in orig) {
          slideObj.notes = nextNotes;
        }
        return slideObj;
      });
      return {
        ...base,
        deck_title: state.deckTitle.trim() || action.title,
        slides: mergedSlides,
      };
    }

    case "proposal_doc": {
      const docTitle = state.docTitle.trim() || action.title;
      const executiveSummary = state.executiveSummary.trim();
      const nextSteps = parseLinesToArray(state.nextStepsText);
      const updated: Record<string, unknown> = {
        ...base,
        document_title: docTitle,
        doc_title: docTitle,
        executive_summary: executiveSummary,
        recommended_next_steps: nextSteps,
      };
      if ("summary" in base) {
        updated.summary = executiveSummary;
      }
      return updated;
    }

    case "sharepoint_brief": {
      const pageTitle = state.pageTitle.trim() || action.title;
      const summary = state.pageSummary.trim();
      const updated: Record<string, unknown> = {
        ...base,
        page_title: pageTitle,
        summary,
      };
      if ("executive_summary" in base) {
        updated.executive_summary = summary;
      }
      return updated;
    }
  }
}

/* ---------------------------------------------------------------------------
 * ActionCard Component
 * -------------------------------------------------------------------------*/

export function ActionCard({
  action,
  busy = false,
  onApprove,
  onDismiss,
  onSaveEdit,
  onJumpToSource,
  onViewInWorkspace,
  onFeedbackSubmitted,
}: ActionCardProps) {
  const uid = useId();
  const [showEvaluation, setShowEvaluation] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [activeCitationCode, setActiveCitationCode] = useState<string | "all" | null>(null);
  const [slideIndex, setSlideIndex] = useState(0);
  const [notesOpen, setNotesOpen] = useState(false);
  const [copiedMarkdown, setCopiedMarkdown] = useState(false);
  const [isEditing, setIsEditing] = useState(false);
  const [editorState, setEditorState] = useState<DraftEditorState | null>(null);
  const [dismissOpen, setDismissOpen] = useState(false);
  const [dismissReason, setDismissReason] = useState("");
  const [pendingOp, setPendingOp] = useState<"approve" | "dismiss" | "save" | null>(null);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const [collapsedSections, setCollapsedSections] = useState<Record<number, boolean>>({});
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  // Reset transient card state if a different action ID is rendered in-place
  useEffect(() => {
    setSlideIndex(0);
    setNotesOpen(false);
    setActiveCitationCode(null);
    setIsEditing(false);
    setEditorState(null);
    setDismissOpen(false);
    setDismissReason("");
    setMutationError(null);
    setCollapsedSections({});
  }, [action.id]);

  const typeMeta = ACTION_TYPE_META[action.action_type];
  const statusMeta = STATUS_META[action.status];
  const isLocked = busy || pendingOp !== null;

  const evalPanelId = `${uid}-eval`;
  const feedbackPanelId = `${uid}-feedback`;
  const citationDrawerId = `${uid}-citations`;
  const editorPanelId = `${uid}-editor`;
  const notesPanelId = `${uid}-slide-notes`;

  const { items: evidenceItems, lookup: evidenceLookup } = useMemo(
    () => buildEvidenceIndex(action.evidence_refs ?? []),
    [action.evidence_refs],
  );

  const evaluation = action.evaluation;
  const evalChecks = useMemo(() => {
    if (!evaluation?.checks) return [];
    const entries: Array<{
      key: string;
      label: string;
      check: ActionItem["evaluation"]["checks"]["format_match"];
    }> = [];
    if (evaluation.checks.format_match) {
      entries.push({
        key: "format_match",
        label: "Format matches instructions",
        check: evaluation.checks.format_match,
      });
    }
    if (evaluation.checks.goal_alignment) {
      entries.push({
        key: "goal_alignment",
        label: "Clearly connected to owner & role goals",
        check: evaluation.checks.goal_alignment,
      });
    }
    if (evaluation.checks.language_match) {
      entries.push({
        key: "language_match",
        label: "Matches preferred language & tone",
        check: evaluation.checks.language_match,
      });
    }
    if (evaluation.checks.instruction_compliance) {
      entries.push({
        key: "instruction_compliance",
        label: "Follows core & feedback instructions",
        check: evaluation.checks.instruction_compliance,
      });
    }
    return entries;
  }, [evaluation]);

  const passedChecksCount = evalChecks.filter((item) => item.check.passed).length;
  const evalTooltip = evaluation
    ? `${evaluation.passed ? "Verified" : "Needs review"} by ${evaluation.model} · ${passedChecksCount}/${evalChecks.length} checks passed (${evaluation.revisions === 0 ? "first pass" : `${evaluation.revisions} revision${evaluation.revisions === 1 ? "" : "s"}`})`
    : undefined;

  const openCitation = (code: string) => {
    setActiveCitationCode((prev) => (prev === code ? null : code));
  };

  const handleOpenEditor = () => {
    setMutationError(null);
    setDismissOpen(false);
    setEditorState(buildInitialEditorState(action, slideIndex));
    setIsEditing(true);
  };

  const handleCancelEditor = () => {
    setIsEditing(false);
    setEditorState(null);
    setMutationError(null);
  };

  const handleSubmitEdit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!editorState || isLocked) return;

    setPendingOp("save");
    setMutationError(null);
    try {
      const updatedPayload = buildUpdatedPayload(action, editorState);
      const nextTitle = editorState.title.trim() || action.title;
      await onSaveEdit(action.id, { title: nextTitle, payload: updatedPayload });
      if (action.action_type === "pitch_deck") {
        setSlideIndex(editorState.editingSlideIndex);
      }
      setIsEditing(false);
      setEditorState(null);
    } catch (err) {
      setMutationError(
        err instanceof Error ? err.message : "Unable to save draft edits right now.",
      );
    } finally {
      setPendingOp(null);
    }
  };

  const handleApproveClick = async () => {
    if (isLocked) return;
    setPendingOp("approve");
    setMutationError(null);
    try {
      await onApprove(action.id);
      setIsEditing(false);
      setEditorState(null);
      setDismissOpen(false);
    } catch (err) {
      setMutationError(
        err instanceof Error ? err.message : "Unable to approve and commit this draft.",
      );
    } finally {
      setPendingOp(null);
    }
  };

  const handleConfirmDismiss = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isLocked) return;
    setPendingOp("dismiss");
    setMutationError(null);
    try {
      const reason = dismissReason.trim();
      await onDismiss(action.id, reason || undefined);
      setDismissOpen(false);
      setDismissReason("");
      setIsEditing(false);
      setEditorState(null);
    } catch (err) {
      setMutationError(
        err instanceof Error ? err.message : "Unable to dismiss this draft right now.",
      );
    } finally {
      setPendingOp(null);
    }
  };

  const handleCopyTeamsMarkdown = async (markdown: string) => {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(markdown);
      } else {
        const area = document.createElement("textarea");
        area.value = markdown;
        area.setAttribute("readonly", "");
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        document.body.removeChild(area);
      }
      setCopiedMarkdown(true);
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
      copyTimerRef.current = window.setTimeout(() => {
        setCopiedMarkdown(false);
        copyTimerRef.current = null;
      }, 2200);
    } catch {
      setMutationError("Copy failed — select text from the Teams preview or download the .md file.");
    }
  };

  const renderSectionCitationBadges = (citationIds: string[]) => {
    const chips = resolveCitationChips(citationIds, evidenceLookup);
    if (chips.length === 0) return null;
    return (
      <div className="action-citations-row" aria-label="Supporting citations">
        {chips.map((chip) => {
          const isOpen = activeCitationCode === chip.code || activeCitationCode === "all";
          return (
            <button
              key={chip.code}
              type="button"
              className={`badge ${isOpen ? "badge-teal" : "badge-neutral"} mono`}
              aria-expanded={isOpen}
              aria-controls={citationDrawerId}
              title={`Inspect source ${chip.code}: ${chip.ref.title || chip.ref.domain}`}
              onClick={() => openCitation(chip.code)}
              style={{ cursor: "pointer" }}
            >
              {chip.code}
            </button>
          );
        })}
      </div>
    );
  };

  const renderPreview = () => {
    switch (action.action_type) {
      case "email_draft": {
        const email = extractEmailData(action);
        const paragraphs = splitParagraphs(email.body);
        return (
          <div className="preview-frame" aria-label="Outlook email draft preview">
            <div className="preview-frame-header">
              <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                {typeMeta.renderIcon(16)}
                <span>{typeMeta.previewHeader}</span>
              </span>
              <span className="badge badge-neutral mono">Draft · X-Unsent</span>
            </div>
            <div className="preview-email">
              <div className="preview-email-headers">
                <div className="preview-email-row">
                  <span className="preview-email-label">To</span>
                  <span>
                    {email.to.length > 0 ? email.to.join(", ") : "Workspace recipient"}
                  </span>
                </div>
                {email.cc.length > 0 && (
                  <div className="preview-email-row">
                    <span className="preview-email-label">Cc</span>
                    <span>{email.cc.join(", ")}</span>
                  </div>
                )}
                <div className="preview-email-row">
                  <span className="preview-email-label">Subject</span>
                  <strong>{email.subject}</strong>
                </div>
              </div>

              <div className="preview-email-body">
                {email.greeting && <p style={{ margin: "0 0 0.75rem" }}>{email.greeting}</p>}
                {paragraphs.length > 0 ? (
                  paragraphs.map((para, idx) => (
                    <p
                      key={idx}
                      style={{
                        margin: idx === paragraphs.length - 1 ? 0 : "0 0 0.75rem",
                      }}
                    >
                      {para}
                    </p>
                  ))
                ) : (
                  <p style={{ margin: 0 }}>Draft email body ready for review.</p>
                )}
                {email.bullets.length > 0 && (
                  <ul className="preview-teams-bullets" style={{ marginTop: "0.7rem" }}>
                    {email.bullets.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                )}
                {email.closing && (
                  <p style={{ margin: "0.75rem 0 0", fontWeight: 600 }}>{email.closing}</p>
                )}
              </div>

              {email.hasAttachedArtifacts && (
                <div className="action-context-chips" aria-label="Email attachments">
                  {email.companionLabels.map((label) =>
                    action.artifact ? (
                      <a
                        key={label}
                        href={apiClient.getActionArtifactUrl(action.id)}
                        download={action.artifact.filename}
                        className="preview-attachment-chip"
                      >
                        <Paperclip size={13} aria-hidden="true" />
                        <span>{label}</span>
                      </a>
                    ) : (
                      <span key={label} className="preview-attachment-chip">
                        <Paperclip size={13} aria-hidden="true" />
                        <span>{label}</span>
                      </span>
                    ),
                  )}
                </div>
              )}
            </div>
          </div>
        );
      }

      case "teams_message": {
        const teams = extractTeamsData(action);
        const markdown = buildTeamsMarkdown(teams, action, evidenceItems);
        const paragraphs = splitParagraphs(teams.body);
        return (
          <div className="preview-frame" aria-label="Microsoft Teams message preview">
            <div className="preview-frame-header">
              <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                {typeMeta.renderIcon(16)}
                <span>{typeMeta.previewHeader}</span>
              </span>
              <button
                type="button"
                className="btn btn-subtle btn-sm"
                onClick={() => void handleCopyTeamsMarkdown(markdown)}
                aria-label="Copy Teams message as Markdown"
              >
                {copiedMarkdown ? (
                  <>
                    <Check size={13} aria-hidden="true" />
                    <span>Copied</span>
                  </>
                ) : (
                  <>
                    <Copy size={13} aria-hidden="true" />
                    <span>Copy Markdown</span>
                  </>
                )}
              </button>
            </div>
            <div className="preview-teams">
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "0.45rem",
                }}
              >
                <span className="preview-teams-channel">
                  <Hash size={13} aria-hidden="true" />
                  <span>{teams.channelName}</span>
                </span>
                <span className="sr-only" role="status" aria-live="polite">
                  {copiedMarkdown ? "Teams Markdown copied to clipboard." : ""}
                </span>
              </div>

              {teams.mentions.length > 0 && (
                <div className="preview-teams-mentions" aria-label="Mentioned colleagues">
                  {teams.mentions.map((mention) => (
                    <span key={mention} className="badge badge-cobalt">
                      {mention}
                    </span>
                  ))}
                </div>
              )}

              <h4 className="preview-teams-headline">{teams.headline}</h4>

              {paragraphs.map((para, idx) => (
                <p
                  key={idx}
                  style={{
                    margin: 0,
                    fontSize: "0.92rem",
                    lineHeight: 1.6,
                    color: "var(--ink-primary)",
                  }}
                >
                  {para}
                </p>
              ))}

              {teams.bullets.length > 0 && (
                <ul className="preview-teams-bullets">
                  {teams.bullets.map((bullet, idx) => (
                    <li key={idx}>{bullet}</li>
                  ))}
                </ul>
              )}

              {teams.callToAction && (
                <p
                  style={{
                    margin: "0.15rem 0 0",
                    fontSize: "0.88rem",
                    fontWeight: 600,
                    color: "var(--accent-primary)",
                  }}
                >
                  Next step: {teams.callToAction}
                </p>
              )}
            </div>
          </div>
        );
      }

      case "calendar_invite": {
        const cal = extractCalendarData(action);
        const { rangeText, durationLabel } = formatUtcRange(cal.startIso, cal.endIso);
        return (
          <div className="preview-frame" aria-label="Outlook calendar invitation preview">
            <div className="preview-frame-header">
              <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                {typeMeta.renderIcon(16)}
                <span>{typeMeta.previewHeader}</span>
              </span>
              {durationLabel && <span className="badge badge-neutral mono">{durationLabel}</span>}
            </div>
            <div className="preview-calendar">
              <h4 className="preview-teams-headline">{cal.subject}</h4>

              <div className="preview-calendar-slot">
                <span style={{ display: "inline-flex", alignItems: "center", gap: "0.42rem" }}>
                  <Calendar size={14} aria-hidden="true" />
                  <span>{rangeText}</span>
                </span>
                {cal.conflictFree ? (
                  <span className="preview-calendar-free-badge">
                    <CalendarCheck2 size={13} aria-hidden="true" />
                    <span>Conflict-Free Slot Verified</span>
                  </span>
                ) : (
                  <span className="badge badge-amber">Check Calendar Availability</span>
                )}
              </div>

              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  gap: "0.45rem 1rem",
                  fontSize: "0.85rem",
                  color: "var(--ink-secondary)",
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
                  <MapPin size={14} aria-hidden="true" />
                  <span>{cal.location}</span>
                </span>
              </div>

              {cal.attendees.length > 0 && (
                <div className="preview-calendar-attendees" aria-label="Invited attendees">
                  <Users size={14} aria-hidden="true" />
                  {cal.attendees.map((attendee) => (
                    <span key={attendee} className="badge badge-neutral">
                      {attendee}
                    </span>
                  ))}
                </div>
              )}

              {(cal.description || cal.agendaItems.length > 0) && (
                <div className="preview-calendar-agenda">
                  {cal.description && (
                    <p style={{ margin: cal.agendaItems.length > 0 ? "0 0 0.55rem" : 0 }}>
                      {cal.description}
                    </p>
                  )}
                  {cal.agendaItems.length > 0 && (
                    <>
                      <strong
                        style={{
                          display: "block",
                          fontSize: "0.78rem",
                          letterSpacing: "0.04em",
                          textTransform: "uppercase",
                          color: "var(--ink-muted)",
                          marginBottom: "0.35rem",
                        }}
                      >
                        Agenda
                      </strong>
                      <ul className="preview-teams-bullets">
                        {cal.agendaItems.map((item, idx) => (
                          <li key={idx}>{item}</li>
                        ))}
                      </ul>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        );
      }

      case "pitch_deck": {
        const deck = extractPitchDeckData(action);
        const totalSlides = deck.slides.length;
        const safeIndex = totalSlides > 0 ? Math.min(slideIndex, totalSlides - 1) : 0;
        const currentSlide = totalSlides > 0 ? deck.slides[safeIndex] : null;

        const handleDeckKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
          if (totalSlides <= 1) return;
          const target = event.target as HTMLElement | null;
          if (
            target &&
            (target.tagName === "INPUT" ||
              target.tagName === "TEXTAREA" ||
              target.tagName === "SELECT")
          ) {
            return;
          }
          if (event.key === "ArrowLeft") {
            event.preventDefault();
            setSlideIndex((prev) => Math.max(0, prev - 1));
          } else if (event.key === "ArrowRight") {
            event.preventDefault();
            setSlideIndex((prev) => Math.min(totalSlides - 1, prev + 1));
          } else if (event.key === "Home") {
            event.preventDefault();
            setSlideIndex(0);
          } else if (event.key === "End") {
            event.preventDefault();
            setSlideIndex(totalSlides - 1);
          }
        };

        return (
          <div
            className="preview-frame"
            aria-label={`PowerPoint pitch deck preview: ${deck.deckTitle}`}
            onKeyDown={handleDeckKeyDown}
          >
            <div className="preview-frame-header">
              <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                {typeMeta.renderIcon(16)}
                <span>{deck.deckTitle}</span>
              </span>
              <span
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.45rem",
                  flexWrap: "wrap",
                }}
              >
                {deck.audience && <span className="badge badge-neutral">{deck.audience}</span>}
                {totalSlides > 0 && (
                  <span className="badge badge-teal mono tabular-num">
                    Slide {safeIndex + 1} of {totalSlides}
                  </span>
                )}
              </span>
            </div>

            <div className="preview-deck">
              {deck.subtitle && (
                <p style={{ margin: 0, fontSize: "0.86rem", color: "var(--ink-secondary)" }}>
                  {deck.subtitle}
                </p>
              )}

              {currentSlide ? (
                <>
                  <div
                    className="preview-slide-stage"
                    tabIndex={0}
                    role="region"
                    aria-roledescription="slide"
                    aria-label={`Slide ${safeIndex + 1} of ${totalSlides}: ${currentSlide.title}`}
                  >
                    <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
                      {currentSlide.kicker && (
                        <span
                          className="mono"
                          style={{
                            fontSize: "0.72rem",
                            fontWeight: 700,
                            letterSpacing: "0.06em",
                            textTransform: "uppercase",
                            color: "var(--accent-primary)",
                          }}
                        >
                          {currentSlide.kicker}
                        </span>
                      )}

                      <h4 className="preview-slide-title">{currentSlide.title}</h4>

                      {currentSlide.subtitle && (
                        <p
                          style={{
                            margin: 0,
                            fontSize: "0.9rem",
                            fontStyle: "italic",
                            color: "var(--accent-primary)",
                            fontWeight: 600,
                          }}
                        >
                          {currentSlide.subtitle}
                        </p>
                      )}

                      {currentSlide.bullets.length > 0 && (
                        <ul className="preview-slide-bullets">
                          {currentSlide.bullets.map((bullet, bIdx) => (
                            <li key={bIdx}>{bullet}</li>
                          ))}
                        </ul>
                      )}

                      {currentSlide.callout && (
                        <div className="preview-doc-callout">{currentSlide.callout}</div>
                      )}
                    </div>

                    {currentSlide.citationIds.length > 0 &&
                      renderSectionCitationBadges(currentSlide.citationIds)}
                  </div>

                  <div className="preview-slide-controls">
                    <div style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                      <button
                        type="button"
                        className="btn btn-subtle btn-sm"
                        disabled={safeIndex === 0}
                        onClick={() => setSlideIndex((prev) => Math.max(0, prev - 1))}
                        aria-label="Previous slide"
                      >
                        <ChevronLeft size={14} aria-hidden="true" />
                        <span>Prev</span>
                      </button>
                      <button
                        type="button"
                        className="btn btn-subtle btn-sm"
                        disabled={safeIndex >= totalSlides - 1}
                        onClick={() =>
                          setSlideIndex((prev) => Math.min(totalSlides - 1, prev + 1))
                        }
                        aria-label="Next slide"
                      >
                        <span>Next</span>
                        <ChevronRight size={14} aria-hidden="true" />
                      </button>
                      <span className="tabular-num" style={{ marginLeft: "0.35rem" }}>
                        Slide {safeIndex + 1} of {totalSlides}
                      </span>
                    </div>

                    {currentSlide.speakerNotes && (
                      <button
                        type="button"
                        className="btn btn-subtle btn-sm"
                        aria-expanded={notesOpen}
                        aria-controls={notesPanelId}
                        onClick={() => setNotesOpen((prev) => !prev)}
                      >
                        <StickyNote size={13} aria-hidden="true" />
                        <span>Speaker Notes</span>
                        {notesOpen ? (
                          <ChevronUp size={13} aria-hidden="true" />
                        ) : (
                          <ChevronDown size={13} aria-hidden="true" />
                        )}
                      </button>
                    )}
                  </div>

                  {notesOpen && currentSlide.speakerNotes && (
                    <div id={notesPanelId} className="preview-slide-notes">
                      <strong style={{ display: "block", marginBottom: "0.25rem" }}>
                        Speaker Notes — Slide {safeIndex + 1}
                      </strong>
                      <span>{currentSlide.speakerNotes}</span>
                    </div>
                  )}
                </>
              ) : (
                <div className="preview-slide-stage">
                  <h4 className="preview-slide-title">{deck.deckTitle}</h4>
                  <p style={{ margin: 0, color: "var(--ink-secondary)" }}>
                    Slide outline ready to download as PowerPoint (.pptx).
                  </p>
                </div>
              )}
            </div>
          </div>
        );
      }

      case "proposal_doc": {
        const doc = extractProposalData(action);
        return (
          <div className="preview-frame" aria-label={`Word document preview: ${doc.docTitle}`}>
            <div className="preview-frame-header">
              <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                {typeMeta.renderIcon(16)}
                <span>{typeMeta.previewHeader}</span>
              </span>
              <span className="badge badge-neutral">{doc.docKind}</span>
            </div>

            <div className="preview-doc">
              <div style={{ display: "flex", flexDirection: "column", gap: "0.28rem" }}>
                <h4 className="preview-slide-title">{doc.docTitle}</h4>
                {doc.subtitle && (
                  <p style={{ margin: 0, fontSize: "0.9rem", color: "var(--ink-secondary)" }}>
                    {doc.subtitle}
                  </p>
                )}
                {doc.audience && (
                  <div className="preview-sharepoint-meta" style={{ marginTop: "0.3rem" }}>
                    <Users size={13} aria-hidden="true" />
                    <span>Prepared for: {doc.audience}</span>
                  </div>
                )}
              </div>

              {doc.executiveSummary && (
                <div className="preview-doc-callout">
                  <strong
                    style={{
                      display: "block",
                      fontSize: "0.75rem",
                      letterSpacing: "0.05em",
                      textTransform: "uppercase",
                      color: "var(--accent-primary)",
                      marginBottom: "0.3rem",
                    }}
                  >
                    Executive Summary
                  </strong>
                  {splitParagraphs(doc.executiveSummary).map((para, idx, all) => (
                    <p
                      key={idx}
                      style={{ margin: idx === all.length - 1 ? 0 : "0 0 0.5rem" }}
                    >
                      {para}
                    </p>
                  ))}
                </div>
              )}

              {doc.callout && (
                <div className="preview-slide-notes">
                  <strong>Key Callout: </strong>
                  {doc.callout}
                </div>
              )}

              {doc.sections.map((sec, idx) => {
                const isCollapsed = Boolean(collapsedSections[idx]);
                const secPanelId = `${uid}-doc-sec-${idx}`;
                return (
                  <section key={`${sec.heading}-${idx}`} className="preview-doc-section">
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "0.5rem",
                      }}
                    >
                      <h5>{sec.heading}</h5>
                      {doc.sections.length > 2 && (
                        <button
                          type="button"
                          className="btn btn-subtle btn-sm"
                          aria-expanded={!isCollapsed}
                          aria-controls={secPanelId}
                          onClick={() =>
                            setCollapsedSections((prev) => ({ ...prev, [idx]: !prev[idx] }))
                          }
                        >
                          {isCollapsed ? (
                            <>
                              <span>Expand</span>
                              <ChevronDown size={13} aria-hidden="true" />
                            </>
                          ) : (
                            <>
                              <span>Collapse</span>
                              <ChevronUp size={13} aria-hidden="true" />
                            </>
                          )}
                        </button>
                      )}
                    </div>

                    {!isCollapsed && (
                      <div
                        id={secPanelId}
                        style={{ display: "flex", flexDirection: "column", gap: "0.42rem" }}
                      >
                        {splitParagraphs(sec.body).map((para, pIdx) => (
                          <p key={pIdx}>{para}</p>
                        ))}
                        {sec.bullets.length > 0 && (
                          <ul className="preview-teams-bullets">
                            {sec.bullets.map((bullet, bIdx) => (
                              <li key={bIdx}>{bullet}</li>
                            ))}
                          </ul>
                        )}
                        {sec.citationIds.length > 0 &&
                          renderSectionCitationBadges(sec.citationIds)}
                      </div>
                    )}
                  </section>
                );
              })}

              {doc.nextSteps.length > 0 && (
                <div className="preview-doc-steps">
                  <strong
                    style={{
                      fontSize: "0.78rem",
                      letterSpacing: "0.05em",
                      textTransform: "uppercase",
                      color: "var(--accent-primary)",
                    }}
                  >
                    Recommended Next Steps
                  </strong>
                  <ol>
                    {doc.nextSteps.map((step, idx) => (
                      <li key={idx}>{step}</li>
                    ))}
                  </ol>
                </div>
              )}
            </div>
          </div>
        );
      }

      case "sharepoint_brief": {
        const sp = extractSharePointData(action);
        return (
          <div
            className="preview-frame"
            aria-label={`SharePoint site page preview: ${sp.pageTitle}`}
          >
            <div className="preview-frame-header">
              <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                {typeMeta.renderIcon(16)}
                <span>{typeMeta.previewHeader}</span>
              </span>
              <span className="badge badge-teal">{sp.category}</span>
            </div>

            <div className="preview-sharepoint">
              <div className="preview-sharepoint-meta">
                <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
                  <FolderOpen size={13} aria-hidden="true" />
                  <span>{sp.siteName}</span>
                </span>
                <span className="badge badge-neutral">{sp.category}</span>
                {sp.tags.map((tag) => (
                  <span key={tag} className="badge badge-neutral">
                    {tag}
                  </span>
                ))}
              </div>

              <div style={{ display: "flex", flexDirection: "column", gap: "0.28rem" }}>
                <h4 className="preview-slide-title">{sp.pageTitle}</h4>
                {sp.subtitle && (
                  <p style={{ margin: 0, fontSize: "0.9rem", color: "var(--ink-secondary)" }}>
                    {sp.subtitle}
                  </p>
                )}
              </div>

              {sp.summary && (
                <div className="preview-doc-callout">
                  {splitParagraphs(sp.summary).map((para, idx, all) => (
                    <p
                      key={idx}
                      style={{ margin: idx === all.length - 1 ? 0 : "0 0 0.5rem" }}
                    >
                      {para}
                    </p>
                  ))}
                </div>
              )}

              {sp.callout && (
                <div className="preview-slide-notes">
                  <strong>Advisory Highlight: </strong>
                  {sp.callout}
                </div>
              )}

              {sp.sections.map((sec, idx) => (
                <section key={`${sec.heading}-${idx}`} className="preview-doc-section">
                  <h5>{sec.heading}</h5>
                  {splitParagraphs(sec.body).map((para, pIdx) => (
                    <p key={pIdx}>{para}</p>
                  ))}
                  {sec.bullets.length > 0 && (
                    <ul className="preview-teams-bullets">
                      {sec.bullets.map((bullet, bIdx) => (
                        <li key={bIdx}>{bullet}</li>
                      ))}
                    </ul>
                  )}
                  {sec.citationIds.length > 0 && renderSectionCitationBadges(sec.citationIds)}
                </section>
              ))}

              {sp.nextSteps.length > 0 && (
                <div className="preview-doc-steps">
                  <strong
                    style={{
                      fontSize: "0.78rem",
                      letterSpacing: "0.05em",
                      textTransform: "uppercase",
                      color: "var(--accent-primary)",
                    }}
                  >
                    Recommended Next Steps
                  </strong>
                  <ol>
                    {sp.nextSteps.map((step, idx) => (
                      <li key={idx}>{step}</li>
                    ))}
                  </ol>
                </div>
              )}

              {sp.relatedDocs.length > 0 && (
                <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
                  <span
                    style={{
                      fontSize: "0.76rem",
                      fontWeight: 700,
                      letterSpacing: "0.045em",
                      textTransform: "uppercase",
                      color: "var(--ink-muted)",
                    }}
                  >
                    Related Workspace Documents
                  </span>
                  <div className="action-context-chips">
                    {sp.relatedDocs.map((doc) =>
                      doc.url ? (
                        <a
                          key={doc.title}
                          href={doc.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="preview-attachment-chip"
                        >
                          <FileText size={12} aria-hidden="true" />
                          <span>
                            {doc.title}
                            {doc.library ? ` (${doc.library})` : ""}
                          </span>
                          <ExternalLink size={11} aria-hidden="true" />
                        </a>
                      ) : (
                        <span key={doc.title}>
                          <FileText size={12} aria-hidden="true" />
                          <span>
                            {doc.title}
                            {doc.library ? ` (${doc.library})` : ""}
                          </span>
                        </span>
                      ),
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        );
      }
    }
  };

  const renderDraftEditor = () => {
    if (!isEditing || !editorState) return null;

    const currentEditableSlide =
      action.action_type === "pitch_deck" && editorState.deckSlides.length > 0
        ? editorState.deckSlides[
            Math.min(editorState.editingSlideIndex, editorState.deckSlides.length - 1)
          ]
        : null;

    const updateCurrentSlide = (patch: Partial<EditableSlide>) => {
      setEditorState((prev) => {
        if (!prev) return prev;
        const idx = Math.min(prev.editingSlideIndex, Math.max(0, prev.deckSlides.length - 1));
        const nextSlides = prev.deckSlides.map((slide, sIdx) =>
          sIdx === idx ? { ...slide, ...patch } : slide,
        );
        return { ...prev, deckSlides: nextSlides };
      });
    };

    return (
      <form
        id={editorPanelId}
        className="action-editor-panel"
        aria-label={`Edit draft for ${action.title}`}
        onSubmit={handleSubmitEdit}
      >
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "0.5rem",
          }}
        >
          <strong style={{ fontSize: "0.9rem", color: "var(--ink-primary)" }}>
            Edit Draft &amp; Regenerate {typeMeta.defaultExt} Artifact
          </strong>
          <span className="badge badge-neutral">Saves changes &amp; rebuilds downloadable file</span>
        </div>

        <div className="action-editor-field">
          <label htmlFor={`${uid}-edit-title`}>Action Title</label>
          <input
            id={`${uid}-edit-title`}
            type="text"
            className="action-editor-input"
            value={editorState.title}
            disabled={isLocked}
            onChange={(event) =>
              setEditorState((prev) => (prev ? { ...prev, title: event.target.value } : prev))
            }
          />
        </div>

        {action.action_type === "email_draft" && (
          <>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-email-subject`}>Email Subject</label>
              <input
                id={`${uid}-edit-email-subject`}
                type="text"
                className="action-editor-input"
                value={editorState.emailSubject}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, emailSubject: event.target.value } : prev,
                  )
                }
              />
            </div>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-email-body`}>Email Body</label>
              <textarea
                id={`${uid}-edit-email-body`}
                className="action-editor-textarea"
                value={editorState.emailBody}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, emailBody: event.target.value } : prev,
                  )
                }
              />
            </div>
          </>
        )}

        {action.action_type === "teams_message" && (
          <>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-teams-headline`}>Headline</label>
              <input
                id={`${uid}-edit-teams-headline`}
                type="text"
                className="action-editor-input"
                value={editorState.teamsHeadline}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, teamsHeadline: event.target.value } : prev,
                  )
                }
              />
            </div>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-teams-body`}>Message Body</label>
              <textarea
                id={`${uid}-edit-teams-body`}
                className="action-editor-textarea"
                value={editorState.teamsBody}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, teamsBody: event.target.value } : prev,
                  )
                }
              />
            </div>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-teams-bullets`}>Key Bullets (one per line)</label>
              <textarea
                id={`${uid}-edit-teams-bullets`}
                className="action-editor-textarea"
                style={{ minHeight: "5rem" }}
                value={editorState.teamsBulletsText}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, teamsBulletsText: event.target.value } : prev,
                  )
                }
              />
            </div>
          </>
        )}

        {action.action_type === "calendar_invite" && (
          <>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-cal-subject`}>Meeting Subject</label>
              <input
                id={`${uid}-edit-cal-subject`}
                type="text"
                className="action-editor-input"
                value={editorState.calendarSubject}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, calendarSubject: event.target.value } : prev,
                  )
                }
              />
            </div>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-cal-location`}>Location</label>
              <input
                id={`${uid}-edit-cal-location`}
                type="text"
                className="action-editor-input"
                value={editorState.calendarLocation}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, calendarLocation: event.target.value } : prev,
                  )
                }
              />
            </div>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-cal-agenda`}>Agenda Items (one per line)</label>
              <textarea
                id={`${uid}-edit-cal-agenda`}
                className="action-editor-textarea"
                value={editorState.calendarAgendaText}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, calendarAgendaText: event.target.value } : prev,
                  )
                }
              />
            </div>
          </>
        )}

        {action.action_type === "pitch_deck" && (
          <>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-deck-title`}>Deck Title</label>
              <input
                id={`${uid}-edit-deck-title`}
                type="text"
                className="action-editor-input"
                value={editorState.deckTitle}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, deckTitle: event.target.value } : prev,
                  )
                }
              />
            </div>

            {currentEditableSlide && (
              <>
                <div className="preview-slide-controls">
                  <strong style={{ color: "var(--ink-primary)" }}>
                    Editing Slide {editorState.editingSlideIndex + 1} of{" "}
                    {editorState.deckSlides.length}
                  </strong>
                  <div style={{ display: "inline-flex", gap: "0.4rem" }}>
                    <button
                      type="button"
                      className="btn btn-subtle btn-sm"
                      disabled={editorState.editingSlideIndex === 0 || isLocked}
                      onClick={() =>
                        setEditorState((prev) =>
                          prev
                            ? {
                                ...prev,
                                editingSlideIndex: Math.max(0, prev.editingSlideIndex - 1),
                              }
                            : prev,
                        )
                      }
                    >
                      <ChevronLeft size={13} aria-hidden="true" />
                      <span>Prev Slide</span>
                    </button>
                    <button
                      type="button"
                      className="btn btn-subtle btn-sm"
                      disabled={
                        editorState.editingSlideIndex >= editorState.deckSlides.length - 1 ||
                        isLocked
                      }
                      onClick={() =>
                        setEditorState((prev) =>
                          prev
                            ? {
                                ...prev,
                                editingSlideIndex: Math.min(
                                  prev.deckSlides.length - 1,
                                  prev.editingSlideIndex + 1,
                                ),
                              }
                            : prev,
                        )
                      }
                    >
                      <span>Next Slide</span>
                      <ChevronRight size={13} aria-hidden="true" />
                    </button>
                  </div>
                </div>

                <div className="action-editor-field">
                  <label htmlFor={`${uid}-edit-slide-title`}>
                    Slide {editorState.editingSlideIndex + 1} Title
                  </label>
                  <input
                    id={`${uid}-edit-slide-title`}
                    type="text"
                    className="action-editor-input"
                    value={currentEditableSlide.title}
                    disabled={isLocked}
                    onChange={(event) => updateCurrentSlide({ title: event.target.value })}
                  />
                </div>

                <div className="action-editor-field">
                  <label htmlFor={`${uid}-edit-slide-bullets`}>
                    Slide {editorState.editingSlideIndex + 1} Bullets (one per line)
                  </label>
                  <textarea
                    id={`${uid}-edit-slide-bullets`}
                    className="action-editor-textarea"
                    value={currentEditableSlide.bulletsText}
                    disabled={isLocked}
                    onChange={(event) => updateCurrentSlide({ bulletsText: event.target.value })}
                  />
                </div>

                <div className="action-editor-field">
                  <label htmlFor={`${uid}-edit-slide-notes`}>
                    Slide {editorState.editingSlideIndex + 1} Speaker Notes
                  </label>
                  <textarea
                    id={`${uid}-edit-slide-notes`}
                    className="action-editor-textarea"
                    style={{ minHeight: "5rem" }}
                    value={currentEditableSlide.speakerNotes}
                    disabled={isLocked}
                    onChange={(event) => updateCurrentSlide({ speakerNotes: event.target.value })}
                  />
                </div>
              </>
            )}
          </>
        )}

        {action.action_type === "proposal_doc" && (
          <>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-doc-title`}>Document Title</label>
              <input
                id={`${uid}-edit-doc-title`}
                type="text"
                className="action-editor-input"
                value={editorState.docTitle}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, docTitle: event.target.value } : prev,
                  )
                }
              />
            </div>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-doc-summary`}>Executive Summary</label>
              <textarea
                id={`${uid}-edit-doc-summary`}
                className="action-editor-textarea"
                value={editorState.executiveSummary}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, executiveSummary: event.target.value } : prev,
                  )
                }
              />
            </div>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-doc-steps`}>
                Recommended Next Steps (one per line)
              </label>
              <textarea
                id={`${uid}-edit-doc-steps`}
                className="action-editor-textarea"
                style={{ minHeight: "5.5rem" }}
                value={editorState.nextStepsText}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, nextStepsText: event.target.value } : prev,
                  )
                }
              />
            </div>
          </>
        )}

        {action.action_type === "sharepoint_brief" && (
          <>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-sp-title`}>Page Title</label>
              <input
                id={`${uid}-edit-sp-title`}
                type="text"
                className="action-editor-input"
                value={editorState.pageTitle}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, pageTitle: event.target.value } : prev,
                  )
                }
              />
            </div>
            <div className="action-editor-field">
              <label htmlFor={`${uid}-edit-sp-summary`}>Summary</label>
              <textarea
                id={`${uid}-edit-sp-summary`}
                className="action-editor-textarea"
                value={editorState.pageSummary}
                disabled={isLocked}
                onChange={(event) =>
                  setEditorState((prev) =>
                    prev ? { ...prev, pageSummary: event.target.value } : prev,
                  )
                }
              />
            </div>
          </>
        )}

        <div className="action-editor-actions">
          <button
            type="button"
            className="btn btn-subtle"
            disabled={isLocked}
            onClick={handleCancelEditor}
          >
            Cancel
          </button>
          <button type="submit" className="btn btn-primary" disabled={isLocked}>
            {pendingOp === "save" ? "Saving & Regenerating…" : "Save & Regenerate File"}
          </button>
        </div>
      </form>
    );
  };

  const visibleCitations = useMemo(() => {
    if (!activeCitationCode) return [];
    if (activeCitationCode === "all") return evidenceItems;
    const match = evidenceItems.find((item) => item.code === activeCitationCode);
    return match ? [match] : [];
  }, [activeCitationCode, evidenceItems]);

  const cardClasses = [
    "action-card",
    action.status === "approved" ? "action-card-approved" : "",
    action.status === "dismissed" ? "action-card-dismissed" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <article
      id={`action-${action.id}`}
      className={cardClasses}
      aria-labelledby={`${uid}-title`}
    >
      {/* Header */}
      <div className="action-card-header">
        <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem", flex: "1 1 280px" }}>
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.45rem" }}>
            <span
              className="action-type-badge action-type-icon-badge"
              role="img"
              aria-label={typeMeta.label}
              title={typeMeta.label}
              data-action-type={action.action_type}
              data-microsoft-service={typeMeta.service}
            >
              {typeMeta.renderIcon(22)}
            </span>

            <span className={statusMeta.badgeClass}>
              {statusMeta.renderIcon()}
              <span>{statusMeta.label}</span>
            </span>

            {evaluation && (
              <button
                type="button"
                className={`meta-verify-btn ${evaluation.passed ? "is-verified" : "is-review"}`}
                aria-expanded={showEvaluation}
                aria-controls={evalPanelId}
                title={evalTooltip}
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

          <h3 id={`${uid}-title`} className="action-card-title">
            {action.title}
          </h3>
        </div>

        <FeedbackToggleButton
          expanded={feedbackOpen}
          onToggle={() => setFeedbackOpen((prev) => !prev)}
          targetLabel={action.title}
          controlsId={feedbackPanelId}
        />
      </div>

      {/* Expandable Decision-1.1 Evaluator Checklist */}
      {showEvaluation && evaluation && (
        <div
          id={evalPanelId}
          className="evaluator-panel"
          aria-label="Decision-1.1 evaluation checklist"
        >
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

      {/* Source Intelligence Banner */}
      <div className="action-source-banner">
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.45rem 0.65rem" }}>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "0.38rem",
              fontWeight: 600,
              color: "var(--ink-primary)",
            }}
          >
            {action.source_type === "weekly_trend" ? (
              <>
                <Radio size={14} aria-hidden="true" />
                <span>Weekly Trends to Watch — {action.source_title}</span>
              </>
            ) : (
              <>
                <Newspaper size={14} aria-hidden="true" />
                <span>Triggered by: {action.source_title}</span>
              </>
            )}
          </span>

          {action.source_breadth_score > 0 && (
            <span className="badge badge-teal tabular-num">
              Breadth {formatScoreLabel(action.source_breadth_score)}
            </span>
          )}
          {action.source_novelty_score > 0 && (
            <span className="badge badge-amber tabular-num">
              Novelty {formatScoreLabel(action.source_novelty_score)}
            </span>
          )}
        </div>

        {onJumpToSource && (
          <button
            type="button"
            className="btn btn-subtle btn-sm"
            onClick={() => onJumpToSource(action.source_type, action.source_id)}
          >
            <BookOpen size={13} aria-hidden="true" />
            <span>
              {action.source_type === "weekly_trend" ? "View Weekly Podcast" : "View Source Story"}
            </span>
            <ArrowUpRight size={13} aria-hidden="true" />
          </button>
        )}
      </div>

      {/* Rationale */}
      <div className="action-rationale">
        <span
          style={{
            display: "block",
            fontSize: "0.73rem",
            fontWeight: 700,
            letterSpacing: "0.05em",
            textTransform: "uppercase",
            color: "var(--ink-muted)",
            marginBottom: "0.22rem",
          }}
        >
          Why the agent prepared this step
        </span>
        <span>{action.rationale}</span>
      </div>

      {/* Workspace Context Chips */}
      {action.workspace_context_used.length > 0 && (
        <div className="action-context-chips" aria-label="Workspace context referenced">
          {action.workspace_context_used.map((ctx) => (
            <span key={ctx}>
              {renderContextChipIcon(ctx)}
              <span>{ctx}</span>
            </span>
          ))}
        </div>
      )}

      {/* Clickable Citation Chips + Accessible Inline Citation Drawer */}
      {evidenceItems.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
          <div className="action-citations-row" aria-label="Verified evidence citations">
            <span style={{ display: "inline-flex", alignItems: "center", gap: "0.3rem", fontWeight: 600 }}>
              <Quote size={13} aria-hidden="true" />
              <span>Evidence:</span>
            </span>
            {evidenceItems.map((item) => {
              const isSelected = activeCitationCode === item.code || activeCitationCode === "all";
              const domain = item.ref.domain?.trim() || extractHostname(item.ref.url);
              return (
                <button
                  key={item.code}
                  type="button"
                  className={`badge ${isSelected ? "badge-teal" : "badge-neutral"} mono`}
                  aria-expanded={isSelected}
                  aria-controls={citationDrawerId}
                  title={
                    item.ref.title
                      ? `${item.code}: ${item.ref.title}${domain ? ` (${domain})` : ""}`
                      : `Inspect citation ${item.code}`
                  }
                  onClick={() => openCitation(item.code)}
                  style={{ cursor: "pointer" }}
                >
                  <span>{item.code}</span>
                  {domain && <span style={{ fontWeight: 500 }}>· {domain}</span>}
                </button>
              );
            })}
            {evidenceItems.length > 1 && (
              <button
                type="button"
                className="btn btn-subtle btn-sm"
                aria-expanded={activeCitationCode === "all"}
                aria-controls={citationDrawerId}
                onClick={() =>
                  setActiveCitationCode((prev) => (prev === "all" ? null : "all"))
                }
              >
                {activeCitationCode === "all" ? "Hide Citations" : `Show All (${evidenceItems.length})`}
              </button>
            )}
          </div>

          {visibleCitations.length > 0 && (
            <div
              id={citationDrawerId}
              role="region"
              aria-label="Citation provenance details"
              style={{ display: "flex", flexDirection: "column", gap: "0.55rem" }}
            >
              {visibleCitations.map((item) => {
                const ev = item.ref;
                const domain = ev.domain?.trim() || extractHostname(ev.url);
                const safeUrl = isSafeHttpUrl(ev.url) ? ev.url : null;
                const reportedDate = formatReportedPublishedAt(ev.reported_published_at);
                const provenanceLabel =
                  ev.quote_source_label?.trim() || "quoted by agent from source";

                return (
                  <div key={item.code} className="claim-citation-card">
                    <div className="claim-citation-header">
                      <span className="citation-index mono">{item.code}</span>
                      <p className="claim-citation-sentence">
                        {ev.claim?.trim() || ev.title?.trim() || domain || "Verified source"}
                      </p>
                      <button
                        type="button"
                        className="btn btn-subtle btn-sm"
                        aria-label={`Close citation ${item.code}`}
                        onClick={() => setActiveCitationCode(null)}
                      >
                        <X size={13} aria-hidden="true" />
                      </button>
                    </div>

                    {ev.quote?.trim() && (
                      <blockquote className="claim-quote-block">
                        <p className="claim-quote-text">&ldquo;{ev.quote.trim()}&rdquo;</p>
                        <footer className="claim-quote-footer">
                          <span className="quote-provenance-label">{provenanceLabel}</span>
                        </footer>
                      </blockquote>
                    )}

                    <div className="claim-source-meta">
                      {safeUrl ? (
                        <a
                          href={safeUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="citation-link"
                        >
                          <span>{ev.title?.trim() || domain || ev.url}</span>
                          <ExternalLink size={13} aria-hidden="true" />
                        </a>
                      ) : (
                        <span className="citation-link">
                          {ev.title?.trim() || domain || "Source reference"}
                        </span>
                      )}

                      <div className="citation-meta-row">
                        {domain && <span className="badge badge-neutral mono">{domain}</span>}
                        <span className="citation-date">
                          <Calendar size={12} aria-hidden="true" />
                          <span>{reportedDate}</span>
                        </span>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Rich Inline Artifact Preview (or Inline Draft Editor when editing) */}
      {isEditing ? renderDraftEditor() : renderPreview()}

      {/* Inline mutation error alert */}
      {mutationError && (
        <div className="feedback-result feedback-result-error" role="alert">
          <div className="feedback-result-header">
            <span className="badge badge-danger">
              <AlertCircle size={13} aria-hidden="true" />
              Action Update Failed
            </span>
          </div>
          <p className="feedback-assessment">{mutationError}</p>
        </div>
      )}

      {/* Optional inline dismiss-reason form */}
      {dismissOpen && action.status === "draft_ready" && (
        <form
          className="action-editor-panel"
          aria-label={`Dismiss ${action.title}`}
          onSubmit={handleConfirmDismiss}
        >
          <div className="action-editor-field">
            <label htmlFor={`${uid}-dismiss-reason`}>
              Dismiss Reason (optional)
            </label>
            <input
              id={`${uid}-dismiss-reason`}
              type="text"
              className="action-editor-input"
              value={dismissReason}
              disabled={isLocked}
              placeholder="Optional note (e.g., already addressed on renewal call)…"
              onChange={(event) => setDismissReason(event.target.value)}
            />
          </div>
          <div className="action-editor-actions">
            <button
              type="button"
              className="btn btn-subtle btn-sm"
              disabled={isLocked}
              onClick={() => {
                setDismissOpen(false);
                setDismissReason("");
              }}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="btn btn-danger-outline btn-sm"
              disabled={isLocked}
            >
              <XCircle size={14} aria-hidden="true" />
              <span>{pendingOp === "dismiss" ? "Dismissing…" : "Confirm Dismiss"}</span>
            </button>
          </div>
        </form>
      )}

      {/* User-in-Control Footer */}
      <div className="action-card-footer">
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.5rem" }}>
          {action.artifact && (
            <a
              href={apiClient.getActionArtifactUrl(action.id)}
              download={action.artifact.filename}
              className="btn btn-subtle btn-sm"
            >
              <Download size={14} aria-hidden="true" />
              <span>{getDownloadLabel(action.action_type, action.artifact.filename)}</span>
              {action.artifact.size_bytes > 0 && (
                <span className="mono tabular-num" style={{ opacity: 0.85 }}>
                  ({formatFileSize(action.artifact.size_bytes)})
                </span>
              )}
            </a>
          )}

          {action.status === "dismissed" && (
            <span style={{ fontSize: "0.82rem", color: "var(--ink-muted)" }}>
              {action.dismissed_at ? `Dismissed ${formatDateTime(action.dismissed_at)}` : "Dismissed"}
              {action.dismiss_reason ? ` · ${action.dismiss_reason}` : ""}
            </span>
          )}
        </div>

        <div className="action-card-controls">
          {action.status === "draft_ready" && (
            <>
              <button
                type="button"
                className="btn btn-primary"
                disabled={isLocked || isEditing}
                onClick={() => void handleApproveClick()}
              >
                <CheckCircle2 size={15} aria-hidden="true" />
                <span>
                  {pendingOp === "approve" ? "Committing…" : typeMeta.approveLabel}
                </span>
              </button>

              <button
                type="button"
                className="btn btn-subtle"
                disabled={isLocked}
                aria-expanded={isEditing}
                aria-controls={editorPanelId}
                onClick={isEditing ? handleCancelEditor : handleOpenEditor}
              >
                <Pencil size={14} aria-hidden="true" />
                <span>{isEditing ? "Close Editor" : "Edit Draft"}</span>
              </button>

              <button
                type="button"
                className="btn btn-danger-outline"
                disabled={isLocked}
                aria-expanded={dismissOpen}
                onClick={() => {
                  setMutationError(null);
                  setIsEditing(false);
                  setEditorState(null);
                  setDismissOpen((prev) => !prev);
                }}
              >
                <XCircle size={14} aria-hidden="true" />
                <span>Dismiss</span>
              </button>
            </>
          )}

          {action.status === "approved" && (
            <>
              <span className="badge badge-success">
                <CheckCircle2 size={13} aria-hidden="true" />
                <span>
                  Committed
                  {action.approved_at ? ` · ${formatDateShort(action.approved_at)}` : ""}
                </span>
              </span>

              {onViewInWorkspace && (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={isLocked}
                  onClick={() => onViewInWorkspace(action)}
                >
                  <span>View in Simulated M365 Workspace</span>
                  <ArrowUpRight size={14} aria-hidden="true" />
                </button>
              )}
            </>
          )}
        </div>
      </div>

      {/* Single-Turn FeedbackCard */}
      <FeedbackCard
        targetType="action"
        targetId={action.id}
        targetLabel={action.title}
        expanded={feedbackOpen}
        panelId={feedbackPanelId}
        placeholder={`Steer future ${typeMeta.label.toLowerCase()} drafts for ${action.persona_name}…`}
        onFeedbackRecorded={() => {
          onFeedbackSubmitted?.();
        }}
      />
    </article>
  );
}
