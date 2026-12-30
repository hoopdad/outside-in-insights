import { Fragment, useEffect, useId, useMemo, useRef, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";
import {
  BookOpen,
  Calendar,
  CheckCircle2,
  Clock,
  Download,
  FileText,
  FolderOpen,
  Inbox,
  Mail,
  MapPin,
  MessageSquare,
  Paperclip,
  Presentation,
  Send,
  Sparkles,
  Users,
} from "lucide-react";
import { apiClient } from "../api/client";
import type {
  PersonaProfile,
  PersonaWorkspace,
  SimulatedCalendarEvent,
  SimulatedEmail,
  SimulatedSharePointItem,
  SimulatedTeamsChannel,
  SimulatedTeamsMessage,
} from "../types/api";
import {
  formatDateShort,
  formatDateTime,
  isSafeMediaUrl,
  parseRichBlocks,
} from "../utils/format";
import { MicrosoftServiceIcon } from "./MicrosoftServiceIcon";

export type M365AppTab = "outlook" | "teams" | "calendar" | "sharepoint";

export interface M365WorkspaceViewerProps {
  workspace: PersonaWorkspace;
  persona: PersonaProfile;
  initialAppTab?: M365AppTab;
  highlightActionId?: string | null;
}

type MailFolder = "inbox" | "sent";
type UnknownRecord = Record<string, unknown>;

interface NormalizedAttachment {
  filename: string;
  contentType: string | null;
  downloadUrl: string | null;
}

interface NormalizedEmail {
  id: string;
  folder: MailFolder;
  fromName: string;
  fromEmail: string;
  to: string[];
  cc: string[];
  subject: string;
  body: string;
  timestamp: string;
  unread: boolean;
  attachments: NormalizedAttachment[];
  sourceActionId: string | null;
  artifactDownloadUrl: string | null;
}

interface NormalizedTeamsMessage {
  id: string;
  authorName: string;
  authorRole: string;
  postedAt: string;
  headline: string;
  bodyText: string;
  bullets: string[];
  mentions: string[];
  sourceActionId: string | null;
}

interface NormalizedTeamsChannel {
  id: string;
  name: string;
  description: string;
  memberCount: number;
  memberNames: string[];
  messages: NormalizedTeamsMessage[];
}

interface NormalizedAttendee {
  name: string;
  email: string;
}

interface NormalizedCalendarEvent {
  id: string;
  subject: string;
  startIso: string;
  endIso: string;
  organizerName: string;
  organizerEmail: string;
  attendees: NormalizedAttendee[];
  location: string;
  agendaItems: string[];
  status: string;
  sourceActionId: string | null;
  artifactDownloadUrl: string | null;
}

interface NormalizedSharePointItem {
  id: string;
  libraryId: string;
  libraryName: string;
  itemType: string;
  title: string;
  filename: string;
  category: string;
  summary: string;
  author: string;
  updatedAt: string;
  tags: string[];
  downloadUrl: string | null;
  sourceActionId: string | null;
}

interface CalendarDayGroup {
  dateKey: string;
  label: string;
  events: NormalizedCalendarEvent[];
}

interface HighlightTarget {
  tab: M365AppTab;
  itemId: string;
  folder?: MailFolder;
  channelId?: string;
}

const APP_TAB_ORDER: M365AppTab[] = ["outlook", "teams", "calendar", "sharepoint"];

function asRecord(value: unknown): UnknownRecord {
  return value && typeof value === "object" ? (value as UnknownRecord) : {};
}

function readString(record: UnknownRecord, ...keys: string[]): string {
  for (const key of keys) {
    const val = record[key];
    if (typeof val === "string" && val.trim().length > 0) {
      return val.trim();
    }
  }
  return "";
}

function readStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .filter((entry): entry is string => typeof entry === "string" && entry.trim().length > 0)
    .map((entry) => entry.trim());
}

function readActionId(record: UnknownRecord): string | null {
  const id = readString(record, "source_action_id", "committed_from_action_id");
  return id || null;
}

function parseTimestampMs(iso: string): number {
  if (!iso) return 0;
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? 0 : ms;
}

function normalizeEmail(rawEmail: SimulatedEmail): NormalizedEmail {
  const rec = asRecord(rawEmail);
  const rawFolder = (rawEmail.folder || "inbox").toLowerCase();
  const folder: MailFolder = rawFolder === "sent" ? "sent" : "inbox";
  const timestamp = readString(rec, "received_at", "sent_at");

  const unread =
    typeof rec.unread === "boolean"
      ? rec.unread
      : typeof rec.is_read === "boolean"
        ? !rec.is_read
        : false;

  const rawAttachments = Array.isArray(rec.attachments) ? rec.attachments : [];
  const attachments: NormalizedAttachment[] = [];
  for (const entry of rawAttachments) {
    if (typeof entry === "string" && entry.trim()) {
      attachments.push({
        filename: entry.trim(),
        contentType: null,
        downloadUrl: null,
      });
    } else if (entry && typeof entry === "object") {
      const attRec = asRecord(entry);
      const filename = readString(attRec, "filename", "name");
      if (filename) {
        const contentType = readString(attRec, "content_type", "contentType") || null;
        const downloadUrl = readString(attRec, "download_url", "downloadUrl") || null;
        attachments.push({ filename, contentType, downloadUrl });
      }
    }
  }

  return {
    id: rawEmail.id,
    folder,
    fromName: rawEmail.from_name || rawEmail.from_email || "Unknown sender",
    fromEmail: rawEmail.from_email || "",
    to: readStringArray(rawEmail.to),
    cc: readStringArray(rawEmail.cc),
    subject: rawEmail.subject || "(No subject)",
    body: rawEmail.body || "",
    timestamp,
    unread,
    attachments,
    sourceActionId: readActionId(rec),
    artifactDownloadUrl: readString(rec, "artifact_download_url") || null,
  };
}

function getWorkspaceEmails(workspace: PersonaWorkspace): NormalizedEmail[] {
  const rec = asRecord(workspace);
  const primary = Array.isArray(workspace.emails) ? workspace.emails : null;
  const alternate = Array.isArray(rec.outlook_emails)
    ? (rec.outlook_emails as SimulatedEmail[])
    : null;
  const rawList =
    primary && primary.length > 0 ? primary : alternate ?? primary ?? [];
  return rawList.map(normalizeEmail);
}

function normalizeTeamsMessage(rawMsg: SimulatedTeamsMessage): NormalizedTeamsMessage {
  const rec = asRecord(rawMsg);
  return {
    id: rawMsg.id,
    authorName: rawMsg.author_name || "Team member",
    authorRole: readString(rec, "author_role"),
    postedAt: rawMsg.posted_at || "",
    headline: readString(rec, "headline"),
    bodyText: readString(rec, "body_markdown", "body"),
    bullets: readStringArray(rec.bullets),
    mentions: readStringArray(rec.mentions),
    sourceActionId: readActionId(rec),
  };
}

function normalizeTeamsChannel(rawChannel: SimulatedTeamsChannel): NormalizedTeamsChannel {
  const rec = asRecord(rawChannel);
  const rawMembers = Array.isArray(rec.members) ? rec.members : [];
  const memberNames: string[] = [];
  for (const member of rawMembers) {
    if (typeof member === "string" && member.trim()) {
      memberNames.push(member.trim());
    } else if (member && typeof member === "object") {
      const mRec = asRecord(member);
      const label = readString(mRec, "name", "email");
      if (label) memberNames.push(label);
    }
  }

  const messages = (rawChannel.messages ?? [])
    .map(normalizeTeamsMessage)
    .sort((a, b) => parseTimestampMs(a.postedAt) - parseTimestampMs(b.postedAt));

  return {
    id: rawChannel.id,
    name: rawChannel.name || rawChannel.id,
    description: readString(rec, "description"),
    memberCount: rawMembers.length,
    memberNames,
    messages,
  };
}

function normalizeCalendarEvent(rawEvent: SimulatedCalendarEvent): NormalizedCalendarEvent {
  const rec = asRecord(rawEvent);
  const rawAttendees = Array.isArray(rec.attendees) ? rec.attendees : [];
  const attendees: NormalizedAttendee[] = [];
  for (const entry of rawAttendees) {
    if (typeof entry === "string" && entry.trim()) {
      attendees.push({ name: entry.trim(), email: entry.trim() });
    } else if (entry && typeof entry === "object") {
      const aRec = asRecord(entry);
      const name = readString(aRec, "name", "email");
      const email = readString(aRec, "email", "name");
      if (name || email) {
        attendees.push({ name: name || email, email: email || name });
      }
    }
  }

  let agendaItems: string[] = [];
  if (Array.isArray(rec.agenda)) {
    agendaItems = readStringArray(rec.agenda);
  } else if (typeof rec.agenda === "string" && rec.agenda.trim()) {
    agendaItems = rec.agenda
      .replace(/\r\n/g, "\n")
      .split("\n")
      .map((line) => line.trim().replace(/^[-*•]\s+|^\d+[.)]\s+/, ""))
      .filter(Boolean);
  }

  return {
    id: rawEvent.id,
    subject: readString(rec, "subject", "title") || "Untitled meeting",
    startIso: readString(rec, "start_iso", "start_at"),
    endIso: readString(rec, "end_iso", "end_at"),
    organizerName: readString(rec, "organizer_name"),
    organizerEmail: readString(rec, "organizer_email"),
    attendees,
    location: readString(rec, "location") || "Microsoft Teams",
    agendaItems,
    status: readString(rec, "status") || "busy",
    sourceActionId: readActionId(rec),
    artifactDownloadUrl: readString(rec, "artifact_download_url") || null,
  };
}

function normalizeSharePointItem(rawItem: SimulatedSharePointItem): NormalizedSharePointItem {
  const rec = asRecord(rawItem);
  return {
    id: rawItem.id,
    libraryId: rawItem.library_id || "general",
    libraryName: rawItem.library_name || "Documents",
    itemType: (rawItem.item_type || "document").toLowerCase(),
    title: rawItem.title || "Untitled item",
    filename: readString(rec, "filename"),
    category: readString(rec, "category"),
    summary: rawItem.summary || "",
    author: readString(rec, "author", "author_name"),
    updatedAt: rawItem.updated_at || "",
    tags: readStringArray(rec.tags),
    downloadUrl: readString(rec, "download_url") || null,
    sourceActionId: readActionId(rec),
  };
}

function getUtcDateKey(iso: string): string | null {
  if (!iso) return null;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toISOString().slice(0, 10);
}

function formatUtcTime(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso || "--:--";
  const hh = String(parsed.getUTCHours()).padStart(2, "0");
  const mm = String(parsed.getUTCMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

function formatUtcTimeWindow(startIso: string, endIso: string): string {
  const start = formatUtcTime(startIso);
  const end = endIso ? formatUtcTime(endIso) : "";
  return end ? `${start}–${end} UTC` : `${start} UTC`;
}

function formatUtcDayHeader(dateKey: string): string {
  const parsed = new Date(`${dateKey}T12:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return dateKey;
  return new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  }).format(parsed);
}

function buildRollingBusinessDayKeys(anchorDateKey: string, count = 5): string[] {
  const cursor = new Date(`${anchorDateKey}T12:00:00Z`);
  if (Number.isNaN(cursor.getTime())) return [];
  const keys: string[] = [];
  while (keys.length < count) {
    const dow = cursor.getUTCDay();
    if (dow !== 0 && dow !== 6) {
      keys.push(cursor.toISOString().slice(0, 10));
    }
    cursor.setUTCDate(cursor.getUTCDate() + 1);
  }
  return keys;
}

function groupCalendarEventsByBusinessDay(
  events: NormalizedCalendarEvent[],
  fallbackIso: string,
): CalendarDayGroup[] {
  const eventsByDate = new Map<string, NormalizedCalendarEvent[]>();
  for (const ev of events) {
    const key = getUtcDateKey(ev.startIso);
    if (!key) continue;
    const list = eventsByDate.get(key) ?? [];
    list.push(ev);
    eventsByDate.set(key, list);
  }

  for (const list of eventsByDate.values()) {
    list.sort((a, b) => parseTimestampMs(a.startIso) - parseTimestampMs(b.startIso));
  }

  const eventDateKeys = Array.from(eventsByDate.keys()).sort();
  let anchorKey = eventDateKeys[0];
  if (!anchorKey) {
    const base = new Date(fallbackIso || Date.now());
    const validBase = Number.isNaN(base.getTime()) ? new Date() : base;
    const nextDay = new Date(
      Date.UTC(validBase.getUTCFullYear(), validBase.getUTCMonth(), validBase.getUTCDate() + 1, 12),
    );
    anchorKey = nextDay.toISOString().slice(0, 10);
  }

  const rollingKeys = buildRollingBusinessDayKeys(anchorKey, 5);
  const allKeysSet = new Set<string>(rollingKeys);
  for (const key of eventDateKeys) {
    allKeysSet.add(key);
  }

  return Array.from(allKeysSet)
    .sort()
    .map((dateKey) => ({
      dateKey,
      label: formatUtcDayHeader(dateKey),
      events: eventsByDate.get(dateKey) ?? [],
    }));
}

function getInitials(name: string): string {
  const parts = name
    .replace(/,.*$/, "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function getEmailSnippet(body: string): string {
  const compact = body.replace(/\s+/g, " ").trim();
  if (compact.length <= 92) return compact;
  return `${compact.slice(0, 91).trimEnd()}…`;
}

function formatMentionLabel(mention: string): string {
  const trimmed = mention.trim();
  return trimmed.startsWith("@") ? trimmed : `@${trimmed}`;
}

function formatChannelName(name: string): string {
  const cleaned = name.trim().replace(/^#+/, "");
  return cleaned ? `#${cleaned}` : "#channel";
}

function renderInlineBold(text: string): ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

function renderEmailParagraphs(body: string): ReactNode {
  const paragraphs = body
    .replace(/\r\n/g, "\n")
    .split(/\n{2,}/)
    .map((chunk) => chunk.trim())
    .filter(Boolean);

  if (paragraphs.length === 0) {
    return <p style={{ margin: 0, color: "var(--ink-muted)" }}>(No message body)</p>;
  }

  return paragraphs.map((paragraph, pIdx) => {
    const lines = paragraph.split("\n");
    return (
      <p
        key={pIdx}
        style={{
          margin: pIdx === 0 ? 0 : "0.75rem 0 0",
        }}
      >
        {lines.map((line, lIdx) => (
          <Fragment key={lIdx}>
            {lIdx > 0 && <br />}
            {line}
          </Fragment>
        ))}
      </p>
    );
  });
}

function renderTeamsBody(bodyText: string): ReactNode {
  const blocks = parseRichBlocks(bodyText);
  if (blocks.length === 0) return null;
  return blocks.map((block, idx) => {
    if (block.type === "heading") {
      return (
        <h5
          key={idx}
          style={{
            margin: idx === 0 ? 0 : "0.45rem 0 0",
            fontFamily: "var(--font-display)",
            fontSize: "0.94rem",
            color: "var(--ink-primary)",
          }}
        >
          {renderInlineBold(block.text)}
        </h5>
      );
    }
    if (block.type === "list") {
      return (
        <ul key={idx} className="preview-teams-bullets">
          {block.items.map((item, iIdx) => (
            <li key={iIdx}>{renderInlineBold(item)}</li>
          ))}
        </ul>
      );
    }
    return (
      <p
        key={idx}
        style={{
          margin: idx === 0 ? 0 : "0.45rem 0 0",
          fontSize: "0.91rem",
          lineHeight: 1.58,
          color: "var(--ink-primary)",
          maxWidth: "var(--prose-max)",
        }}
      >
        {renderInlineBold(block.text)}
      </p>
    );
  });
}

function resolveAttachmentHref(
  attachment: NormalizedAttachment,
  email: NormalizedEmail,
): string | null {
  if (attachment.downloadUrl && isSafeMediaUrl(attachment.downloadUrl)) {
    return attachment.downloadUrl;
  }
  if (email.artifactDownloadUrl && isSafeMediaUrl(email.artifactDownloadUrl)) {
    return email.artifactDownloadUrl;
  }
  if (email.sourceActionId) {
    return apiClient.getActionArtifactUrl(email.sourceActionId);
  }
  return null;
}

function getSharePointIcon(item: NormalizedSharePointItem): ReactNode {
  const lowerFilename = item.filename.toLowerCase();
  if (item.itemType === "page") {
    return <BookOpen size={16} aria-hidden="true" />;
  }
  if (item.itemType === "deck" || lowerFilename.endsWith(".pptx") || lowerFilename.endsWith(".ppt")) {
    return <Presentation size={16} aria-hidden="true" />;
  }
  return <FileText size={16} aria-hidden="true" />;
}

function findHighlightTarget(
  emails: NormalizedEmail[],
  channels: NormalizedTeamsChannel[],
  calendarEvents: NormalizedCalendarEvent[],
  sharepointItems: NormalizedSharePointItem[],
  highlightActionId?: string | null,
): HighlightTarget | null {
  const targetId = (highlightActionId ?? "").trim();
  if (!targetId) return null;

  const matchedEmail = emails.find((email) => email.sourceActionId === targetId);
  if (matchedEmail) {
    return {
      tab: "outlook",
      folder: matchedEmail.folder,
      itemId: matchedEmail.id,
    };
  }

  for (const channel of channels) {
    const matchedMsg = channel.messages.find((msg) => msg.sourceActionId === targetId);
    if (matchedMsg) {
      return {
        tab: "teams",
        channelId: channel.id,
        itemId: matchedMsg.id,
      };
    }
  }

  const matchedEvent = calendarEvents.find((event) => event.sourceActionId === targetId);
  if (matchedEvent) {
    return {
      tab: "calendar",
      itemId: matchedEvent.id,
    };
  }

  const matchedItem = sharepointItems.find((item) => item.sourceActionId === targetId);
  if (matchedItem) {
    return {
      tab: "sharepoint",
      itemId: matchedItem.id,
    };
  }

  return null;
}

export function M365WorkspaceViewer({
  workspace,
  persona,
  initialAppTab,
  highlightActionId,
}: M365WorkspaceViewerProps) {
  const uid = useId();
  const appTabRefs = useRef<Partial<Record<M365AppTab, HTMLButtonElement | null>>>({});
  const folderTabRefs = useRef<Partial<Record<MailFolder, HTMLButtonElement | null>>>({});
  const libraryTabRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  const normalizedEmails = useMemo(() => getWorkspaceEmails(workspace), [workspace]);

  const inboxEmails = useMemo(
    () =>
      normalizedEmails
        .filter((email) => email.folder === "inbox")
        .sort((a, b) => parseTimestampMs(b.timestamp) - parseTimestampMs(a.timestamp)),
    [normalizedEmails],
  );

  const sentEmails = useMemo(
    () =>
      normalizedEmails
        .filter((email) => email.folder === "sent")
        .sort((a, b) => parseTimestampMs(b.timestamp) - parseTimestampMs(a.timestamp)),
    [normalizedEmails],
  );

  const normalizedChannels = useMemo(
    () => (workspace.teams_channels ?? []).map(normalizeTeamsChannel),
    [workspace.teams_channels],
  );

  const totalTeamsMessages = useMemo(
    () => normalizedChannels.reduce((sum, channel) => sum + channel.messages.length, 0),
    [normalizedChannels],
  );

  const normalizedCalendarEvents = useMemo(
    () => (workspace.calendar_events ?? []).map(normalizeCalendarEvent),
    [workspace.calendar_events],
  );

  const calendarDayGroups = useMemo(
    () => groupCalendarEventsByBusinessDay(normalizedCalendarEvents, workspace.updated_at),
    [normalizedCalendarEvents, workspace.updated_at],
  );

  const bookedEventsCount = useMemo(
    () => normalizedCalendarEvents.filter((ev) => Boolean(ev.sourceActionId)).length,
    [normalizedCalendarEvents],
  );

  const normalizedSharePointItems = useMemo(
    () =>
      (workspace.sharepoint_items ?? [])
        .map(normalizeSharePointItem)
        .sort((a, b) => parseTimestampMs(b.updatedAt) - parseTimestampMs(a.updatedAt)),
    [workspace.sharepoint_items],
  );

  const sharePointLibraries = useMemo(() => {
    const seen = new Map<string, string>();
    for (const lib of workspace.sharepoint_libraries ?? []) {
      if (lib.id) {
        seen.set(lib.id, lib.name || lib.id);
      }
    }
    for (const item of normalizedSharePointItems) {
      if (item.libraryId && !seen.has(item.libraryId)) {
        seen.set(item.libraryId, item.libraryName || item.libraryId);
      }
    }
    return Array.from(seen.entries()).map(([id, name]) => ({ id, name }));
  }, [workspace.sharepoint_libraries, normalizedSharePointItems]);

  const highlightTarget = useMemo(
    () =>
      findHighlightTarget(
        normalizedEmails,
        normalizedChannels,
        normalizedCalendarEvents,
        normalizedSharePointItems,
        highlightActionId,
      ),
    [
      normalizedEmails,
      normalizedChannels,
      normalizedCalendarEvents,
      normalizedSharePointItems,
      highlightActionId,
    ],
  );

  const [activeTab, setActiveTab] = useState<M365AppTab>(
    () => highlightTarget?.tab ?? initialAppTab ?? "outlook",
  );
  const [mailFolder, setMailFolder] = useState<MailFolder>(
    () => (highlightTarget?.tab === "outlook" && highlightTarget.folder ? highlightTarget.folder : "inbox"),
  );
  const [selectedEmailId, setSelectedEmailId] = useState<string | null>(
    () => (highlightTarget?.tab === "outlook" ? highlightTarget.itemId : null),
  );
  const [selectedChannelId, setSelectedChannelId] = useState<string | null>(
    () => (highlightTarget?.tab === "teams" ? highlightTarget.channelId ?? null : null),
  );
  const [selectedLibraryId, setSelectedLibraryId] = useState<string>("all");
  const prevPersonaIdRef = useRef(workspace.persona_id);

  // Reset persona-scoped selections cleanly when switching persona workspaces.
  useEffect(() => {
    if (prevPersonaIdRef.current !== workspace.persona_id) {
      prevPersonaIdRef.current = workspace.persona_id;
      setSelectedEmailId(null);
      setSelectedChannelId(null);
      setSelectedLibraryId("all");
      setMailFolder("inbox");
    }
  }, [workspace.persona_id]);

  // Sync active app tab when caller updates initialAppTab.
  useEffect(() => {
    if (initialAppTab) {
      setActiveTab(initialAppTab);
    }
  }, [initialAppTab]);

  // Auto-select tab, folder, message, or channel when highlightActionId changes or lands in workspace.
  const hlTab = highlightTarget?.tab ?? null;
  const hlFolder = highlightTarget?.folder ?? null;
  const hlChannelId = highlightTarget?.channelId ?? null;
  const hlItemId = highlightTarget?.itemId ?? null;

  useEffect(() => {
    if (!hlTab || !hlItemId) return;
    setActiveTab(hlTab);
    if (hlTab === "outlook") {
      setMailFolder(hlFolder ?? "sent");
      setSelectedEmailId(hlItemId);
    } else if (hlTab === "teams" && hlChannelId) {
      setSelectedChannelId(hlChannelId);
    } else if (hlTab === "sharepoint") {
      setSelectedLibraryId("all");
    }
  }, [highlightActionId, hlTab, hlFolder, hlChannelId, hlItemId]);

  const activeFolderEmails = mailFolder === "sent" ? sentEmails : inboxEmails;
  const activeEmail =
    activeFolderEmails.find((email) => email.id === selectedEmailId) ??
    activeFolderEmails[0] ??
    null;

  const activeChannel =
    normalizedChannels.find((channel) => channel.id === selectedChannelId) ??
    normalizedChannels[0] ??
    null;

  const filteredSharePointItems = useMemo(() => {
    if (selectedLibraryId === "all") return normalizedSharePointItems;
    return normalizedSharePointItems.filter((item) => item.libraryId === selectedLibraryId);
  }, [normalizedSharePointItems, selectedLibraryId]);

  const handleAppTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, currentIndex: number) => {
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") {
      nextIndex = (currentIndex + 1) % APP_TAB_ORDER.length;
    } else if (event.key === "ArrowLeft") {
      nextIndex = (currentIndex - 1 + APP_TAB_ORDER.length) % APP_TAB_ORDER.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = APP_TAB_ORDER.length - 1;
    }
    if (nextIndex !== null) {
      event.preventDefault();
      const nextTab = APP_TAB_ORDER[nextIndex];
      setActiveTab(nextTab);
      appTabRefs.current[nextTab]?.focus();
    }
  };

  const handleFolderTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, current: MailFolder) => {
    if (
      event.key === "ArrowRight" ||
      event.key === "ArrowLeft" ||
      event.key === "Home" ||
      event.key === "End"
    ) {
      event.preventDefault();
      const next: MailFolder =
        event.key === "Home" ? "inbox" : event.key === "End" ? "sent" : current === "inbox" ? "sent" : "inbox";
      setMailFolder(next);
      setSelectedEmailId(null);
      folderTabRefs.current[next]?.focus();
    }
  };

  const libraryTabIds = useMemo(
    () => ["all", ...sharePointLibraries.map((lib) => lib.id)],
    [sharePointLibraries],
  );

  const handleLibraryTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, currentIndex: number) => {
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") {
      nextIndex = (currentIndex + 1) % libraryTabIds.length;
    } else if (event.key === "ArrowLeft") {
      nextIndex = (currentIndex - 1 + libraryTabIds.length) % libraryTabIds.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = libraryTabIds.length - 1;
    }
    if (nextIndex !== null) {
      event.preventDefault();
      const nextId = libraryTabIds[nextIndex];
      setSelectedLibraryId(nextId);
      libraryTabRefs.current[nextId]?.focus();
    }
  };

  const appTabs: Array<{ id: M365AppTab; label: string; count: number; icon: ReactNode }> = [
    {
      id: "outlook",
      label: "Outlook Mail",
      count: normalizedEmails.length,
      icon: <MicrosoftServiceIcon service="outlook" size={16} decorative />,
    },
    {
      id: "teams",
      label: "Teams Chat",
      count: totalTeamsMessages,
      icon: <MicrosoftServiceIcon service="teams" size={16} decorative />,
    },
    {
      id: "calendar",
      label: "Outlook Calendar",
      count: normalizedCalendarEvents.length,
      icon: <MicrosoftServiceIcon service="calendar" size={16} decorative />,
    },
    {
      id: "sharepoint",
      label: "SharePoint",
      count: normalizedSharePointItems.length,
      icon: <MicrosoftServiceIcon service="sharepoint" size={16} decorative />,
    },
  ];

  const sharePointSiteTitle =
    workspace.sharepoint_site_name || persona.sharepoint_site_name || "SharePoint Portal";

  const highlightCardStyle = {
    borderColor: "var(--accent-primary)",
    boxShadow: "0 0 0 2px var(--accent-primary-border)",
  };

  return (
    <section
      className="m365-shell"
      aria-label={`${persona.name}'s Microsoft 365 workspace`}
    >
      {/* Top App Tabs */}
      <div
        className="m365-app-tabs"
        role="tablist"
        aria-label={`${persona.name}'s Microsoft 365 apps`}
      >
        {appTabs.map((tab, index) => {
          const isSelected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                appTabRefs.current[tab.id] = el;
              }}
              type="button"
              role="tab"
              id={`${uid}-tab-${tab.id}`}
              aria-selected={isSelected}
              aria-controls={`${uid}-panel-${tab.id}`}
              tabIndex={isSelected ? 0 : -1}
              className="m365-app-tab"
              onClick={() => setActiveTab(tab.id)}
              onKeyDown={(e) => handleAppTabKeyDown(e, index)}
            >
              {tab.icon}
              <span>{tab.label}</span>
              <span
                className="nav-count-pill"
                aria-label={`${tab.count} ${tab.count === 1 ? "item" : "items"}`}
              >
                {tab.count}
              </span>
            </button>
          );
        })}
      </div>

      {/* 1. Outlook Mail */}
      {activeTab === "outlook" && (
        <div
          role="tabpanel"
          id={`${uid}-panel-outlook`}
          aria-labelledby={`${uid}-tab-outlook`}
        >
          <div
            className="m365-folder-tabs"
            style={{ justifyContent: "space-between" }}
          >
            <div
              role="tablist"
              aria-label="Outlook Mail folders"
              style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.35rem" }}
            >
              <button
                ref={(el) => {
                  folderTabRefs.current.inbox = el;
                }}
                type="button"
                role="tab"
                id={`${uid}-mail-inbox`}
                aria-selected={mailFolder === "inbox"}
                aria-controls={`${uid}-mail-pane`}
                tabIndex={mailFolder === "inbox" ? 0 : -1}
                className="m365-app-tab"
                onClick={() => {
                  setMailFolder("inbox");
                  setSelectedEmailId(null);
                }}
                onKeyDown={(e) => handleFolderTabKeyDown(e, "inbox")}
              >
                <Inbox size={14} aria-hidden="true" />
                <span>Inbox</span>
                <span className="nav-count-pill">{inboxEmails.length}</span>
              </button>

              <button
                ref={(el) => {
                  folderTabRefs.current.sent = el;
                }}
                type="button"
                role="tab"
                id={`${uid}-mail-sent`}
                aria-selected={mailFolder === "sent"}
                aria-controls={`${uid}-mail-pane`}
                tabIndex={mailFolder === "sent" ? 0 : -1}
                className="m365-app-tab"
                onClick={() => {
                  setMailFolder("sent");
                  setSelectedEmailId(null);
                }}
                onKeyDown={(e) => handleFolderTabKeyDown(e, "sent")}
              >
                <Send size={14} aria-hidden="true" />
                <span>Sent</span>
                <span className="nav-count-pill">{sentEmails.length}</span>
              </button>
            </div>

            <span
              style={{
                fontSize: "0.78rem",
                color: "var(--ink-muted)",
                fontFamily: "var(--font-mono)",
              }}
            >
              {persona.email}
            </span>
          </div>

          <div
            id={`${uid}-mail-pane`}
            role="tabpanel"
            aria-labelledby={`${uid}-mail-${mailFolder}`}
            className="m365-split-pane"
          >
            {/* Message List */}
            <div
              className="m365-list"
              role="region"
              aria-label={mailFolder === "sent" ? "Sent messages" : "Inbox messages"}
            >
              {activeFolderEmails.length === 0 ? (
                <div
                  style={{
                    padding: "1.65rem 1.15rem",
                    display: "flex",
                    flexDirection: "column",
                    gap: "0.45rem",
                    color: "var(--ink-muted)",
                    fontSize: "0.86rem",
                  }}
                >
                  <strong style={{ color: "var(--ink-primary)", fontSize: "0.9rem" }}>
                    {mailFolder === "sent" ? "No sent emails yet" : "Inbox is empty"}
                  </strong>
                  <span>
                    {mailFolder === "sent"
                      ? `Approve an email draft in the Action Queue to send it live into ${persona.name}'s Sent folder.`
                      : "Seeded customer, broker, and internal threads appear here."}
                  </span>
                </div>
              ) : (
                activeFolderEmails.map((email) => {
                  const isActive = activeEmail?.id === email.id;
                  const isHighlighted =
                    Boolean(highlightActionId) && email.sourceActionId === highlightActionId;
                  const counterparty =
                    mailFolder === "sent"
                      ? `To: ${email.to.join(", ") || "Recipient"}`
                      : email.fromName;

                  return (
                    <button
                      key={email.id}
                      type="button"
                      className={`m365-list-item${isActive ? " m365-list-item-active" : ""}`}
                      aria-current={isActive ? "true" : undefined}
                      data-highlighted={isHighlighted ? "true" : undefined}
                      style={
                        isHighlighted
                          ? {
                              background: "var(--accent-success-soft)",
                              borderLeftColor: "var(--accent-success)",
                            }
                          : undefined
                      }
                      onClick={() => setSelectedEmailId(email.id)}
                    >
                      <div
                        style={{
                          width: "100%",
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: "0.5rem",
                        }}
                      >
                        <span
                          style={{
                            display: "inline-flex",
                            alignItems: "center",
                            gap: "0.4rem",
                            fontSize: "0.81rem",
                            fontWeight: email.unread && mailFolder === "inbox" ? 700 : 600,
                            color: "var(--ink-secondary)",
                            minWidth: 0,
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {email.unread && mailFolder === "inbox" && (
                            <span
                              aria-label="Unread"
                              style={{
                                width: "0.48rem",
                                height: "0.48rem",
                                borderRadius: "var(--radius-pill)",
                                background: "var(--accent-primary)",
                                flexShrink: 0,
                              }}
                            />
                          )}
                          <span
                            style={{
                              overflow: "hidden",
                              textOverflow: "ellipsis",
                              whiteSpace: "nowrap",
                            }}
                          >
                            {counterparty}
                          </span>
                        </span>
                        {email.timestamp && (
                          <time
                            dateTime={email.timestamp}
                            style={{
                              fontSize: "0.73rem",
                              color: "var(--ink-muted)",
                              flexShrink: 0,
                            }}
                          >
                            {formatDateShort(email.timestamp)}
                          </time>
                        )}
                      </div>

                      <span
                        style={{
                          fontWeight: 700,
                          fontSize: "0.89rem",
                          lineHeight: 1.32,
                          color: "var(--ink-primary)",
                        }}
                      >
                        {email.subject}
                      </span>

                      <span
                        style={{
                          fontSize: "0.8rem",
                          lineHeight: 1.42,
                          color: "var(--ink-muted)",
                          display: "-webkit-box",
                          WebkitLineClamp: 2,
                          WebkitBoxOrient: "vertical",
                          overflow: "hidden",
                        }}
                      >
                        {getEmailSnippet(email.body)}
                      </span>

                      {(email.sourceActionId || email.attachments.length > 0) && (
                        <div
                          style={{
                            display: "flex",
                            flexWrap: "wrap",
                            alignItems: "center",
                            gap: "0.35rem",
                            marginTop: "0.18rem",
                          }}
                        >
                          {email.sourceActionId && (
                            <span className="m365-committed-pill">
                              <CheckCircle2 size={11} aria-hidden="true" />
                              <span>Sent via Outside-in</span>
                            </span>
                          )}
                          {email.attachments.length > 0 && (
                            <span className="badge badge-neutral">
                              <Paperclip size={11} aria-hidden="true" />
                              <span>{email.attachments.length}</span>
                            </span>
                          )}
                        </div>
                      )}
                    </button>
                  );
                })
              )}
            </div>

            {/* Message Reader */}
            <div className="m365-detail" role="region" aria-label="Selected email message">
              {!activeEmail ? (
                <div className="state-card" style={{ marginBlock: "auto" }}>
                  <div
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      width: "2.6rem",
                      height: "2.6rem",
                      borderRadius: "var(--radius-md)",
                      background: "var(--accent-primary-soft)",
                      color: "var(--accent-primary)",
                      border: "var(--border-width) solid var(--accent-primary-border)",
                      marginBottom: "0.65rem",
                    }}
                  >
                    {mailFolder === "sent" ? (
                      <Send size={18} aria-hidden="true" />
                    ) : (
                      <Mail size={18} aria-hidden="true" />
                    )}
                  </div>
                  <h4
                    style={{
                      margin: "0 0 0.35rem",
                      fontFamily: "var(--font-display)",
                      fontSize: "1.08rem",
                      color: "var(--ink-primary)",
                    }}
                  >
                    {mailFolder === "sent"
                      ? "Your Sent folder is waiting for its first approved email"
                      : "Select a message to read"}
                  </h4>
                  <p style={{ margin: 0, fontSize: "0.88rem", color: "var(--ink-secondary)" }}>
                    {mailFolder === "sent"
                      ? `When you click Approve & Send on an email draft for ${persona.name}, the sent message and its downloadable attachment appear here immediately.`
                      : "Choose any thread on the left to inspect headers, body copy, and attachments."}
                  </p>
                </div>
              ) : (
                <>
                  <div
                    style={{
                      display: "flex",
                      flexWrap: "wrap",
                      alignItems: "flex-start",
                      justifyContent: "space-between",
                      gap: "0.55rem 0.85rem",
                    }}
                  >
                    <h4
                      style={{
                        margin: 0,
                        fontFamily: "var(--font-display)",
                        fontOpticalSizing: "auto",
                        fontSize: "1.16rem",
                        fontWeight: 700,
                        letterSpacing: "var(--display-tracking)",
                        lineHeight: 1.28,
                        color: "var(--ink-primary)",
                      }}
                    >
                      {activeEmail.subject}
                    </h4>

                    <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem" }}>
                      {activeEmail.sourceActionId && (
                        <span className="m365-committed-pill">
                          <CheckCircle2 size={12} aria-hidden="true" />
                          <span>Sent via Outside-in</span>
                        </span>
                      )}
                      {Boolean(highlightActionId) &&
                        activeEmail.sourceActionId === highlightActionId && (
                          <span className="badge badge-teal">
                            <Sparkles size={11} aria-hidden="true" />
                            <span>Committed</span>
                          </span>
                        )}
                    </div>
                  </div>

                  <div className="preview-email-headers">
                    <div className="preview-email-row">
                      <span className="preview-email-label">From</span>
                      <span>
                        <strong>{activeEmail.fromName}</strong>
                        {activeEmail.fromEmail && activeEmail.fromEmail !== activeEmail.fromName
                          ? ` <${activeEmail.fromEmail}>`
                          : ""}
                      </span>
                    </div>

                    <div className="preview-email-row">
                      <span className="preview-email-label">To</span>
                      <span>{activeEmail.to.join(", ") || "—"}</span>
                    </div>

                    {activeEmail.cc.length > 0 && (
                      <div className="preview-email-row">
                        <span className="preview-email-label">Cc</span>
                        <span>{activeEmail.cc.join(", ")}</span>
                      </div>
                    )}

                    <div className="preview-email-row">
                      <span className="preview-email-label">Subject</span>
                      <span>{activeEmail.subject}</span>
                    </div>

                    {activeEmail.timestamp && (
                      <div className="preview-email-row">
                        <span className="preview-email-label">Date</span>
                        <time dateTime={activeEmail.timestamp}>
                          {formatDateTime(activeEmail.timestamp)}
                        </time>
                      </div>
                    )}
                  </div>

                  {(activeEmail.attachments.length > 0 || activeEmail.sourceActionId) && (
                    <div
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        alignItems: "center",
                        gap: "0.45rem",
                      }}
                      aria-label="Email attachments"
                    >
                      {activeEmail.attachments.map((att, idx) => {
                        const href = resolveAttachmentHref(att, activeEmail);
                        if (href) {
                          return (
                            <a
                              key={`${att.filename}-${idx}`}
                              className="preview-attachment-chip"
                              href={href}
                              download={att.filename}
                            >
                              <Paperclip size={13} aria-hidden="true" />
                              <span>{att.filename}</span>
                              <Download size={12} aria-hidden="true" />
                            </a>
                          );
                        }
                        return (
                          <span
                            key={`${att.filename}-${idx}`}
                            className="badge badge-neutral"
                            title="Workspace reference attachment"
                          >
                            <Paperclip size={12} aria-hidden="true" />
                            <span>{att.filename}</span>
                          </span>
                        );
                      })}

                      {activeEmail.sourceActionId && activeEmail.attachments.length === 0 && (
                        <a
                          className="preview-attachment-chip"
                          href={apiClient.getActionArtifactUrl(activeEmail.sourceActionId)}
                          download
                        >
                          <Paperclip size={13} aria-hidden="true" />
                          <span>Download .eml artifact</span>
                          <Download size={12} aria-hidden="true" />
                        </a>
                      )}
                    </div>
                  )}

                  <div className="preview-email-body">
                    {renderEmailParagraphs(activeEmail.body)}
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      )}

      {/* 2. Teams Chat */}
      {activeTab === "teams" && (
        <div
          role="tabpanel"
          id={`${uid}-panel-teams`}
          aria-labelledby={`${uid}-tab-teams`}
        >
          {normalizedChannels.length === 0 ? (
            <div style={{ padding: "1.25rem" }}>
              <div className="state-card">
                <MessageSquare
                  size={22}
                  aria-hidden="true"
                  style={{ color: "var(--accent-primary)", marginBottom: "0.5rem" }}
                />
                <h4
                  style={{
                    margin: "0 0 0.35rem",
                    fontFamily: "var(--font-display)",
                    color: "var(--ink-primary)",
                  }}
                >
                  No Teams channels configured
                </h4>
                <p style={{ margin: 0, fontSize: "0.88rem", color: "var(--ink-secondary)" }}>
                  Channels for {persona.name} will appear here once workspace fixtures are loaded.
                </p>
              </div>
            </div>
          ) : (
            <div className="m365-split-pane">
              {/* Channel Selector */}
              <div className="m365-list" role="region" aria-label="Teams channels">
                <div
                  style={{
                    padding: "0.65rem 0.95rem",
                    borderBottom: "var(--border-width) solid var(--border-subtle)",
                    fontSize: "0.74rem",
                    fontWeight: 700,
                    letterSpacing: "0.06em",
                    textTransform: "uppercase",
                    color: "var(--ink-muted)",
                  }}
                >
                  Channels ({normalizedChannels.length})
                </div>

                {normalizedChannels.map((channel) => {
                  const isActive = activeChannel?.id === channel.id;
                  const committedCount = channel.messages.filter((m) =>
                    Boolean(m.sourceActionId),
                  ).length;
                  const containsHighlight =
                    Boolean(highlightActionId) &&
                    channel.messages.some((m) => m.sourceActionId === highlightActionId);

                  return (
                    <button
                      key={channel.id}
                      type="button"
                      className={`m365-list-item${isActive ? " m365-list-item-active" : ""}`}
                      aria-current={isActive ? "true" : undefined}
                      onClick={() => setSelectedChannelId(channel.id)}
                    >
                      <div
                        style={{
                          width: "100%",
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: "0.45rem",
                        }}
                      >
                        <span
                          style={{
                            fontFamily: "var(--font-mono)",
                            fontWeight: 700,
                            fontSize: "0.84rem",
                            color: "var(--ink-primary)",
                          }}
                        >
                          {formatChannelName(channel.name)}
                        </span>
                        <span className="nav-count-pill">{channel.messages.length}</span>
                      </div>

                      {channel.description && (
                        <span
                          style={{
                            fontSize: "0.79rem",
                            lineHeight: 1.42,
                            color: "var(--ink-muted)",
                          }}
                        >
                          {channel.description}
                        </span>
                      )}

                      <div
                        style={{
                          display: "flex",
                          flexWrap: "wrap",
                          alignItems: "center",
                          gap: "0.35rem",
                          marginTop: "0.15rem",
                        }}
                      >
                        {channel.memberCount > 0 && (
                          <span className="badge badge-neutral">
                            <Users size={11} aria-hidden="true" />
                            <span>{channel.memberCount}</span>
                          </span>
                        )}
                        {committedCount > 0 && (
                          <span className="m365-committed-pill">
                            {containsHighlight ? "New post" : `${committedCount} via Outside-in`}
                          </span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>

              {/* Chronological Message Stream */}
              <div className="m365-detail" role="region" aria-label="Channel messages">
                {activeChannel && (
                  <>
                    <div
                      style={{
                        display: "flex",
                        flexDirection: "column",
                        gap: "0.42rem",
                        paddingBottom: "0.85rem",
                        borderBottom: "var(--border-width) solid var(--border-subtle)",
                      }}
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
                        <span className="preview-teams-channel">
                          <span>{formatChannelName(activeChannel.name)}</span>
                        </span>
                        {activeChannel.memberCount > 0 && (
                          <span
                            className="badge badge-neutral"
                            title={activeChannel.memberNames.join(", ")}
                          >
                            <Users size={12} aria-hidden="true" />
                            <span>
                              {activeChannel.memberCount}{" "}
                              {activeChannel.memberCount === 1 ? "member" : "members"}
                            </span>
                          </span>
                        )}
                      </div>

                      {activeChannel.description && (
                        <p
                          style={{
                            margin: 0,
                            fontSize: "0.84rem",
                            color: "var(--ink-muted)",
                          }}
                        >
                          {activeChannel.description}
                        </p>
                      )}
                    </div>

                    {activeChannel.messages.length === 0 ? (
                      <div className="state-card">
                        <p style={{ margin: 0, fontSize: "0.88rem" }}>
                          No messages posted in {formatChannelName(activeChannel.name)} yet.
                          Approve a Teams message draft to publish live here.
                        </p>
                      </div>
                    ) : (
                      <div
                        style={{
                          display: "flex",
                          flexDirection: "column",
                          gap: "0.85rem",
                        }}
                      >
                        {activeChannel.messages.map((msg) => {
                          const isCommitted = Boolean(msg.sourceActionId);
                          const isHighlighted =
                            Boolean(highlightActionId) &&
                            msg.sourceActionId === highlightActionId;

                          return (
                            <article
                              key={msg.id}
                              data-highlighted={isHighlighted ? "true" : undefined}
                              style={{
                                display: "flex",
                                flexDirection: "column",
                                gap: "0.52rem",
                                padding: "0.95rem 1.05rem",
                                borderRadius: "var(--radius-sm)",
                                border: "var(--border-width) solid var(--border-subtle)",
                                borderLeft: isCommitted
                                  ? "3.5px solid var(--accent-success)"
                                  : "3.5px solid var(--accent-cobalt)",
                                background: isCommitted
                                  ? "var(--accent-success-soft)"
                                  : "var(--bg-surface-subtle)",
                                ...(isHighlighted ? highlightCardStyle : undefined),
                              }}
                            >
                              <div
                                style={{
                                  display: "flex",
                                  flexWrap: "wrap",
                                  alignItems: "center",
                                  justifyContent: "space-between",
                                  gap: "0.45rem 0.75rem",
                                }}
                              >
                                <div
                                  style={{
                                    display: "flex",
                                    alignItems: "center",
                                    gap: "0.55rem",
                                    minWidth: 0,
                                  }}
                                >
                                  <span
                                    aria-hidden="true"
                                    style={{
                                      display: "inline-flex",
                                      alignItems: "center",
                                      justifyContent: "center",
                                      width: "1.95rem",
                                      height: "1.95rem",
                                      borderRadius: "var(--radius-sm)",
                                      border: "var(--border-width) solid var(--accent-cobalt-border)",
                                      background: "var(--accent-cobalt-soft)",
                                      color: "var(--accent-cobalt)",
                                      fontFamily: "var(--font-mono)",
                                      fontSize: "0.74rem",
                                      fontWeight: 700,
                                      flexShrink: 0,
                                    }}
                                  >
                                    {getInitials(msg.authorName)}
                                  </span>
                                  <div style={{ display: "flex", flexDirection: "column" }}>
                                    <span
                                      style={{
                                        fontWeight: 700,
                                        fontSize: "0.88rem",
                                        color: "var(--ink-primary)",
                                      }}
                                    >
                                      {msg.authorName}
                                    </span>
                                    {msg.authorRole && (
                                      <span
                                        style={{
                                          fontSize: "0.76rem",
                                          color: "var(--ink-muted)",
                                        }}
                                      >
                                        {msg.authorRole}
                                      </span>
                                    )}
                                  </div>
                                </div>

                                <div
                                  style={{
                                    display: "flex",
                                    flexWrap: "wrap",
                                    alignItems: "center",
                                    gap: "0.4rem",
                                  }}
                                >
                                  {isCommitted && (
                                    <span className="m365-committed-pill">
                                      <CheckCircle2 size={11} aria-hidden="true" />
                                      <span>Posted via Outside-in</span>
                                    </span>
                                  )}
                                  {msg.postedAt && (
                                    <time
                                      dateTime={msg.postedAt}
                                      style={{
                                        fontSize: "0.75rem",
                                        color: "var(--ink-muted)",
                                      }}
                                    >
                                      {formatDateTime(msg.postedAt)}
                                    </time>
                                  )}
                                </div>
                              </div>

                              {msg.mentions.length > 0 && (
                                <div className="preview-teams-mentions" aria-label="Mentioned teammates">
                                  {msg.mentions.map((mention, mIdx) => (
                                    <span
                                      key={`${mention}-${mIdx}`}
                                      className="badge badge-cobalt"
                                    >
                                      {formatMentionLabel(mention)}
                                    </span>
                                  ))}
                                </div>
                              )}

                              {msg.headline && (
                                <h4 className="preview-teams-headline">{msg.headline}</h4>
                              )}

                              {msg.bodyText && renderTeamsBody(msg.bodyText)}

                              {msg.bullets.length > 0 && (
                                <ul className="preview-teams-bullets">
                                  {msg.bullets.map((bullet, bIdx) => (
                                    <li key={bIdx}>{renderInlineBold(bullet)}</li>
                                  ))}
                                </ul>
                              )}
                            </article>
                          );
                        })}
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 3. Outlook Calendar */}
      {activeTab === "calendar" && (
        <div
          role="tabpanel"
          id={`${uid}-panel-calendar`}
          aria-labelledby={`${uid}-tab-calendar`}
        >
          <div
            className="m365-folder-tabs"
            style={{ justifyContent: "space-between" }}
          >
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.5rem" }}>
              <span
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.4rem",
                  fontWeight: 700,
                  fontSize: "0.87rem",
                  color: "var(--ink-primary)",
                }}
              >
                <Clock size={14} aria-hidden="true" />
                <span>Rolling 5-Business-Day Schedule (UTC)</span>
              </span>
              {bookedEventsCount > 0 && (
                <span className="m365-committed-pill">
                  <CheckCircle2 size={11} aria-hidden="true" />
                  <span>
                    {bookedEventsCount} booked via Outside-in
                  </span>
                </span>
              )}
            </div>

            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.4rem" }}>
              <span className="badge badge-cobalt">Existing meeting</span>
              <span className="badge badge-success">Booked via Outside-in</span>
            </div>
          </div>

          {normalizedCalendarEvents.length === 0 ? (
            <div style={{ padding: "1.25rem" }}>
              <div className="state-card">
                <Calendar
                  size={22}
                  aria-hidden="true"
                  style={{ color: "var(--accent-primary)", marginBottom: "0.5rem" }}
                />
                <h4
                  style={{
                    margin: "0 0 0.35rem",
                    fontFamily: "var(--font-display)",
                    color: "var(--ink-primary)",
                  }}
                >
                  No calendar events scheduled
                </h4>
                <p style={{ margin: 0, fontSize: "0.88rem", color: "var(--ink-secondary)" }}>
                  Approved calendar invites for {persona.name} will book directly into open
                  weekday slots here.
                </p>
              </div>
            </div>
          ) : (
            <div className="m365-calendar-grid">
              {calendarDayGroups.map((day) => (
                <section
                  key={day.dateKey}
                  className="m365-calendar-day"
                  aria-label={`${day.label} schedule`}
                >
                  <header
                    className="m365-calendar-day-header"
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: "0.35rem",
                    }}
                  >
                    <span>{day.label}</span>
                    <span
                      style={{
                        fontSize: "0.7rem",
                        color: "var(--ink-muted)",
                      }}
                    >
                      {day.events.length}
                    </span>
                  </header>

                  {day.events.length === 0 ? (
                    <div
                      style={{
                        marginBlock: "auto",
                        padding: "0.9rem 0.5rem",
                        textAlign: "center",
                        fontSize: "0.78rem",
                        color: "var(--ink-muted)",
                      }}
                    >
                      Open day — available for briefings
                    </div>
                  ) : (
                    day.events.map((ev) => {
                      const isBooked = Boolean(ev.sourceActionId);
                      const isHighlighted =
                        Boolean(highlightActionId) &&
                        ev.sourceActionId === highlightActionId;
                      const attendeeTooltip = ev.attendees
                        .map((a) => (a.email && a.email !== a.name ? `${a.name} (${a.email})` : a.name))
                        .join(", ");
                      const icsHref =
                        ev.artifactDownloadUrl && isSafeMediaUrl(ev.artifactDownloadUrl)
                          ? ev.artifactDownloadUrl
                          : ev.sourceActionId
                            ? apiClient.getActionArtifactUrl(ev.sourceActionId)
                            : null;

                      return (
                        <article
                          key={ev.id}
                          className={`m365-calendar-event${isBooked ? " m365-calendar-event-booked" : ""}`}
                          data-highlighted={isHighlighted ? "true" : undefined}
                          style={isHighlighted ? highlightCardStyle : undefined}
                        >
                          <div
                            style={{
                              display: "flex",
                              flexWrap: "wrap",
                              alignItems: "center",
                              justifyContent: "space-between",
                              gap: "0.25rem",
                            }}
                          >
                            <time
                              dateTime={ev.startIso}
                              style={{
                                fontFamily: "var(--font-mono)",
                                fontSize: "0.72rem",
                                fontWeight: 700,
                                color: isBooked ? "var(--accent-success)" : "var(--accent-cobalt)",
                              }}
                            >
                              {formatUtcTimeWindow(ev.startIso, ev.endIso)}
                            </time>
                            {!isBooked && ev.status && (
                              <span
                                style={{
                                  fontSize: "0.68rem",
                                  fontWeight: 700,
                                  letterSpacing: "0.04em",
                                  textTransform: "uppercase",
                                  color: "var(--ink-muted)",
                                }}
                              >
                                {ev.status}
                              </span>
                            )}
                          </div>

                          {isBooked && (
                            <div>
                              <span className="m365-committed-pill">
                                <CheckCircle2 size={10} aria-hidden="true" />
                                <span>Booked via Outside-in</span>
                              </span>
                            </div>
                          )}

                          <strong
                            style={{
                              fontSize: "0.83rem",
                              lineHeight: 1.32,
                              color: "var(--ink-primary)",
                            }}
                          >
                            {ev.subject}
                          </strong>

                          <div
                            style={{
                              display: "flex",
                              flexWrap: "wrap",
                              alignItems: "center",
                              gap: "0.35rem 0.6rem",
                              fontSize: "0.73rem",
                              color: "var(--ink-muted)",
                            }}
                          >
                            <span
                              style={{
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "0.22rem",
                              }}
                            >
                              <MapPin size={11} aria-hidden="true" />
                              <span>{ev.location}</span>
                            </span>
                            <span
                              title={attendeeTooltip || undefined}
                              style={{
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "0.22rem",
                              }}
                            >
                              <Users size={11} aria-hidden="true" />
                              <span className="tabular-num">
                                {ev.attendees.length}{" "}
                                {ev.attendees.length === 1 ? "attendee" : "attendees"}
                              </span>
                            </span>
                          </div>

                          {ev.agendaItems.length > 0 && (
                            <ul
                              style={{
                                margin: "0.25rem 0 0",
                                paddingLeft: "1rem",
                                display: "flex",
                                flexDirection: "column",
                                gap: "0.18rem",
                                fontSize: "0.74rem",
                                lineHeight: 1.38,
                                color: "var(--ink-secondary)",
                              }}
                            >
                              {ev.agendaItems.map((item, aIdx) => (
                                <li key={aIdx}>{item}</li>
                              ))}
                            </ul>
                          )}

                          {isBooked && icsHref && (
                            <div style={{ marginTop: "0.25rem" }}>
                              <a
                                href={icsHref}
                                download
                                style={{
                                  display: "inline-flex",
                                  alignItems: "center",
                                  gap: "0.25rem",
                                  fontSize: "0.73rem",
                                  fontWeight: 600,
                                }}
                              >
                                <Download size={11} aria-hidden="true" />
                                <span>Download .ics</span>
                              </a>
                            </div>
                          )}
                        </article>
                      );
                    })
                  )}
                </section>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 4. SharePoint */}
      {activeTab === "sharepoint" && (
        <div
          role="tabpanel"
          id={`${uid}-panel-sharepoint`}
          aria-labelledby={`${uid}-tab-sharepoint`}
        >
          <div
            className="m365-folder-tabs"
            style={{
              flexDirection: "column",
              alignItems: "stretch",
              gap: "0.65rem",
              padding: "0.85rem 1rem",
            }}
          >
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                alignItems: "baseline",
                justifyContent: "space-between",
                gap: "0.4rem 0.85rem",
              }}
            >
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: "0.5rem",
                }}
              >
                <FolderOpen
                  size={17}
                  aria-hidden="true"
                  style={{ color: "var(--accent-primary)", flexShrink: 0 }}
                />
                <h3
                  style={{
                    margin: 0,
                    fontFamily: "var(--font-display)",
                    fontOpticalSizing: "auto",
                    fontSize: "1.08rem",
                    fontWeight: 700,
                    letterSpacing: "var(--display-tracking)",
                    color: "var(--ink-primary)",
                  }}
                >
                  {sharePointSiteTitle}
                </h3>
              </div>

              <span style={{ fontSize: "0.79rem", color: "var(--ink-muted)" }}>
                {workspace.company_name || persona.company_name}
              </span>
            </div>

            <div
              role="tablist"
              aria-label="SharePoint libraries"
              style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.35rem" }}
            >
              <button
                ref={(el) => {
                  libraryTabRefs.current.all = el;
                }}
                type="button"
                role="tab"
                id={`${uid}-sp-lib-all`}
                aria-selected={selectedLibraryId === "all"}
                aria-controls={`${uid}-sp-grid`}
                tabIndex={selectedLibraryId === "all" ? 0 : -1}
                className="m365-app-tab"
                onClick={() => setSelectedLibraryId("all")}
                onKeyDown={(e) => handleLibraryTabKeyDown(e, 0)}
              >
                <span>All</span>
                <span className="nav-count-pill">{normalizedSharePointItems.length}</span>
              </button>

              {sharePointLibraries.map((lib, idx) => {
                const count = normalizedSharePointItems.filter(
                  (item) => item.libraryId === lib.id,
                ).length;
                const isSelected = selectedLibraryId === lib.id;
                return (
                  <button
                    key={lib.id}
                    ref={(el) => {
                      libraryTabRefs.current[lib.id] = el;
                    }}
                    type="button"
                    role="tab"
                    id={`${uid}-sp-lib-${lib.id}`}
                    aria-selected={isSelected}
                    aria-controls={`${uid}-sp-grid`}
                    tabIndex={isSelected ? 0 : -1}
                    className="m365-app-tab"
                    onClick={() => setSelectedLibraryId(lib.id)}
                    onKeyDown={(e) => handleLibraryTabKeyDown(e, idx + 1)}
                  >
                    <span>{lib.name}</span>
                    <span className="nav-count-pill">{count}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div
            id={`${uid}-sp-grid`}
            role="tabpanel"
            aria-labelledby={`${uid}-sp-lib-${selectedLibraryId}`}
          >
            {filteredSharePointItems.length === 0 ? (
              <div style={{ padding: "1.25rem" }}>
                <div className="state-card">
                  <FolderOpen
                    size={22}
                    aria-hidden="true"
                    style={{ color: "var(--accent-primary)", marginBottom: "0.5rem" }}
                  />
                  <h4
                    style={{
                      margin: "0 0 0.35rem",
                      fontFamily: "var(--font-display)",
                      color: "var(--ink-primary)",
                    }}
                  >
                    No documents or pages in this library yet
                  </h4>
                  <p style={{ margin: 0, fontSize: "0.88rem", color: "var(--ink-secondary)" }}>
                    Approve a Pitch Deck, Proposal Document, or SharePoint Brief in the Action
                    Queue to publish it live to {sharePointSiteTitle}.
                  </p>
                </div>
              </div>
            ) : (
              <div className="m365-sharepoint-grid">
                {filteredSharePointItems.map((item) => {
                  const isPublished = Boolean(item.sourceActionId);
                  const isHighlighted =
                    Boolean(highlightActionId) &&
                    item.sourceActionId === highlightActionId;
                  const canDownload = Boolean(item.downloadUrl && isSafeMediaUrl(item.downloadUrl));

                  return (
                    <article
                      key={item.id}
                      className="m365-sharepoint-card"
                      data-highlighted={isHighlighted ? "true" : undefined}
                      style={isHighlighted ? highlightCardStyle : undefined}
                    >
                      <div style={{ display: "flex", flexDirection: "column", gap: "0.52rem" }}>
                        <div
                          style={{
                            display: "flex",
                            flexWrap: "wrap",
                            alignItems: "center",
                            justifyContent: "space-between",
                            gap: "0.35rem",
                          }}
                        >
                          <div
                            style={{
                              display: "inline-flex",
                              alignItems: "center",
                              gap: "0.4rem",
                              color: "var(--accent-primary)",
                            }}
                          >
                            {getSharePointIcon(item)}
                            <span className="badge badge-teal">
                              {item.itemType === "page" ? "Page" : "Document"}
                            </span>
                            {item.category && (
                              <span className="badge badge-neutral">{item.category}</span>
                            )}
                          </div>

                          {isPublished && (
                            <span className="m365-committed-pill">
                              <CheckCircle2 size={11} aria-hidden="true" />
                              <span>Published via Outside-in</span>
                            </span>
                          )}
                        </div>

                        <h4
                          style={{
                            margin: 0,
                            fontFamily: "var(--font-display)",
                            fontOpticalSizing: "auto",
                            fontSize: "1.02rem",
                            fontWeight: 700,
                            letterSpacing: "var(--display-tracking)",
                            lineHeight: 1.3,
                            color: "var(--ink-primary)",
                          }}
                        >
                          {item.title}
                        </h4>

                        {item.filename && (
                          <div
                            style={{
                              fontFamily: "var(--font-mono)",
                              fontSize: "0.75rem",
                              color: "var(--ink-muted)",
                              wordBreak: "break-word",
                            }}
                          >
                            {item.filename}
                          </div>
                        )}

                        {item.summary && (
                          <p
                            style={{
                              margin: 0,
                              fontSize: "0.86rem",
                              lineHeight: 1.56,
                              color: "var(--ink-secondary)",
                            }}
                          >
                            {item.summary}
                          </p>
                        )}

                        {item.tags.length > 0 && (
                          <div
                            style={{
                              display: "flex",
                              flexWrap: "wrap",
                              gap: "0.3rem",
                            }}
                          >
                            {item.tags.map((tag, tIdx) => (
                              <span key={`${tag}-${tIdx}`} className="badge badge-neutral">
                                {tag}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>

                      <div
                        style={{
                          display: "flex",
                          flexWrap: "wrap",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: "0.5rem",
                          paddingTop: "0.65rem",
                          borderTop: "var(--border-width) solid var(--border-subtle)",
                          fontSize: "0.77rem",
                          color: "var(--ink-muted)",
                        }}
                      >
                        <div style={{ display: "flex", flexDirection: "column", gap: "0.1rem" }}>
                          {item.author && (
                            <span style={{ fontWeight: 600, color: "var(--ink-secondary)" }}>
                              {item.author}
                            </span>
                          )}
                          <span>
                            {selectedLibraryId === "all" && item.libraryName
                              ? `${item.libraryName} · `
                              : ""}
                            {item.updatedAt ? (
                              <time dateTime={item.updatedAt}>
                                {formatDateShort(item.updatedAt)}
                              </time>
                            ) : (
                              "Updated recently"
                            )}
                          </span>
                        </div>

                        {canDownload && item.downloadUrl && (
                          <a
                            className="btn btn-sm btn-primary"
                            href={item.downloadUrl}
                            download={item.filename || undefined}
                          >
                            <Download size={13} aria-hidden="true" />
                            <span>Download</span>
                          </a>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
