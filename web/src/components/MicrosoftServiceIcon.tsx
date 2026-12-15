import calendarIconUrl from "../assets/microsoft-icons/calendar.svg";
import outlookIconUrl from "../assets/microsoft-icons/outlook.svg";
import powerpointIconUrl from "../assets/microsoft-icons/powerpoint.svg";
import sharepointIconUrl from "../assets/microsoft-icons/sharepoint.svg";
import teamsIconUrl from "../assets/microsoft-icons/teams.svg";
import wordIconUrl from "../assets/microsoft-icons/word.svg";
import type { ActionType } from "../types/api";

export type MicrosoftServiceId =
  | "teams"
  | "outlook"
  | "calendar"
  | "sharepoint"
  | "powerpoint"
  | "word";

const ICON_SRC: Record<MicrosoftServiceId, string> = {
  teams: teamsIconUrl,
  outlook: outlookIconUrl,
  calendar: calendarIconUrl,
  sharepoint: sharepointIconUrl,
  powerpoint: powerpointIconUrl,
  word: wordIconUrl,
};

export const ACTION_TYPE_TO_MICROSOFT_SERVICE: Record<ActionType, MicrosoftServiceId> = {
  teams_message: "teams",
  email_draft: "outlook",
  calendar_invite: "calendar",
  sharepoint_brief: "sharepoint",
  pitch_deck: "powerpoint",
  proposal_doc: "word",
};

export const MICROSOFT_SERVICE_NAMES: Record<MicrosoftServiceId, string> = {
  teams: "Microsoft Teams",
  outlook: "Microsoft Outlook",
  calendar: "Microsoft Outlook Calendar",
  sharepoint: "Microsoft SharePoint",
  powerpoint: "Microsoft PowerPoint",
  word: "Microsoft Word",
};

export interface MicrosoftServiceIconProps {
  service: MicrosoftServiceId;
  size?: number;
  label?: string;
  decorative?: boolean;
  className?: string;
}

export function MicrosoftServiceIcon({
  service,
  size = 20,
  label,
  decorative = false,
  className,
}: MicrosoftServiceIconProps) {
  const classes = ["microsoft-service-icon", className].filter(Boolean).join(" ");

  return (
    <img
      src={ICON_SRC[service]}
      width={size}
      height={size}
      className={classes}
      alt={decorative ? "" : (label ?? MICROSOFT_SERVICE_NAMES[service])}
      aria-hidden={decorative ? "true" : undefined}
      draggable={false}
    />
  );
}
