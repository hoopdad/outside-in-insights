"""Deterministic pre-eval validator for Persona Action Agent drafts.

Zero network, HTTP, OpenAI, or crawler imports — safe to import from the strictly
offline Persona Action Agent workflow. Runs BEFORE Microsoft Decision 1.1 inside
``EvalAgent`` so structural, citation, M365 workspace-target, calendar free/busy,
and anti-meta-leakage errors are caught deterministically and repaired on the next
bounded MAF revision cycle.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr
from typing import Any

from outside_in_agents.helpers.models import EvaluationCheck, EvaluationResult

VALID_ACTION_TYPES: frozenset[str] = frozenset(
    {
        "pitch_deck",
        "proposal_doc",
        "calendar_invite",
        "email_draft",
        "teams_message",
        "sharepoint_brief",
    }
)

FORBIDDEN_META_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bhypothetical\b", re.IGNORECASE),
    re.compile(r"\bsimulated\b", re.IGNORECASE),
    re.compile(r"\bfictional\b", re.IGNORECASE),
    re.compile(r"\bdemo\s+placeholder\b", re.IGNORECASE),
    re.compile(r"\bpretend\b", re.IGNORECASE),
    re.compile(r"\bfake\s+company\b", re.IGNORECASE),
)

_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")

_MIN_ACTIONS = 1
_MAX_ACTIONS = 4
_MIN_NO_ACTION_RATIONALE_LEN = 15
_MIN_EMAIL_BODY_LEN = 30
_MIN_TEAMS_BODY_LEN = 20
_MIN_PROPOSAL_SUMMARY_LEN = 30
_MIN_SHAREPOINT_SUMMARY_LEN = 20
_MIN_PITCH_SLIDES = 3
_MAX_PITCH_SLIDES = 10
_MIN_PROPOSAL_SECTIONS = 2
_MIN_SHAREPOINT_SECTIONS = 1
_MIN_MEETING_MINUTES = 15
_MAX_MEETING_MINUTES = 180
_BUSINESS_START_HOUR_UTC = 8
_BUSINESS_END_HOUR_UTC = 18
_PAST_TOLERANCE_MINUTES = 5
_MAX_FEEDBACK_ERRORS = 15

_CHECK_CATEGORIES: tuple[str, ...] = (
    "action_schema",
    "citation_grounding",
    "no_meta_leakage",
    "workspace_targets",
)


@dataclass(frozen=True, slots=True)
class _BusyEvent:
    subject: str
    start_dt: datetime
    end_dt: datetime


@dataclass(frozen=True, slots=True)
class _WorkspaceTargets:
    known_emails: frozenset[str]
    known_channels: frozenset[str]
    known_libraries: frozenset[str]
    calendar_events: tuple[_BusyEvent, ...]


def _as_dict(value: Any) -> dict[str, Any] | None:
    """Normalize a plain dict or Pydantic model (with ``model_dump``) to ``dict``."""
    if isinstance(value, dict):
        return value
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        try:
            dumped = model_dump(mode="json")
        except TypeError:
            dumped = model_dump()
        if isinstance(dumped, dict):
            return dumped
    return None


def _extract_email(value: Any) -> str | None:
    """Extract and lowercase a valid email address from a string or contact dict/model."""
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        candidate = parseaddr(cleaned)[1].strip() if ("<" in cleaned and ">" in cleaned) else cleaned
        if _EMAIL_RE.match(candidate):
            return candidate.lower()
        return None
    mapping = _as_dict(value)
    if mapping is not None:
        for key in ("email", "address", "email_address"):
            raw = mapping.get(key)
            if isinstance(raw, str) and raw.strip():
                return _extract_email(raw)
    return None


def _collect_emails_from_field(value: Any, target: set[str]) -> None:
    """Add all valid emails from a single string/dict or sequence of strings/dicts."""
    if value is None:
        return
    if isinstance(value, (list, tuple, set)):
        for item in value:
            email = _extract_email(item)
            if email:
                target.add(email)
        return
    email = _extract_email(value)
    if email:
        target.add(email)


def _normalize_channel_keys(value: Any) -> set[str]:
    """Return normalized lowercase lookup keys for a Teams channel id or name."""
    if not isinstance(value, str):
        return set()
    cleaned = value.strip().lower()
    if not cleaned:
        return set()
    stripped_hash = cleaned.lstrip("#").strip()
    if not stripped_hash:
        return set()
    return {cleaned, stripped_hash}


def _parse_iso_utc(value: Any) -> datetime | None:
    """Parse an ISO-8601 datetime string (with time component) or datetime into UTC."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw or ("T" not in raw and "t" not in raw and " " not in raw):
        return None
    normalized = f"{raw[:-1]}+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _is_within_business_hours_utc(start_dt: datetime, end_dt: datetime) -> bool:
    if start_dt.date() != end_dt.date():
        return False
    if start_dt.hour < _BUSINESS_START_HOUR_UTC:
        return False
    return end_dt.hour < _BUSINESS_END_HOUR_UTC or (
        end_dt.hour == _BUSINESS_END_HOUR_UTC
        and end_dt.minute == 0
        and end_dt.second == 0
        and end_dt.microsecond == 0
    )


def _iter_strings(value: Any, path: str) -> Iterator[tuple[str, str]]:
    """Recursively yield ``(field_path, text)`` pairs for all strings in a nested structure."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _iter_strings(item, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            yield from _iter_strings(item, f"{path}[{idx}]")
    else:
        dumped = _as_dict(value)
        if dumped is not None:
            yield from _iter_strings(dumped, path)


def extract_valid_evidence_ids(evidence_refs: Iterable[Any] | None) -> set[str]:
    """Extract normalized non-empty evidence IDs from strings, dicts, or Pydantic models."""
    ids: set[str] = set()
    if evidence_refs is None:
        return ids
    for item in evidence_refs:
        if isinstance(item, str):
            cleaned = item.strip()
            if cleaned:
                ids.add(cleaned)
            continue
        mapping = _as_dict(item)
        if mapping is not None:
            raw_id = mapping.get("id") or mapping.get("evidence_id")
            if isinstance(raw_id, str) and raw_id.strip():
                ids.add(raw_id.strip())
            continue
        attr_id = getattr(item, "id", None)
        if isinstance(attr_id, str) and attr_id.strip():
            ids.add(attr_id.strip())
    return ids


def _extract_workspace_targets(workspace: dict[str, Any]) -> _WorkspaceTargets:
    """Collect known M365 contact emails, Teams channels, SharePoint libraries, and busy events."""
    emails: set[str] = set()
    channels: set[str] = set()
    libraries: set[str] = set()
    events: list[_BusyEvent] = []

    raw_contacts = workspace.get("contacts")
    if isinstance(raw_contacts, list):
        _collect_emails_from_field(raw_contacts, emails)

    raw_emails = workspace.get("outlook_emails")
    if isinstance(raw_emails, list):
        for item in raw_emails:
            msg = _as_dict(item)
            if msg is None:
                continue
            _collect_emails_from_field(msg.get("from_email"), emails)
            _collect_emails_from_field(msg.get("to"), emails)
            _collect_emails_from_field(msg.get("cc"), emails)

    raw_channels = workspace.get("teams_channels")
    if isinstance(raw_channels, list):
        for item in raw_channels:
            ch = _as_dict(item)
            if ch is None:
                continue
            channels.update(_normalize_channel_keys(ch.get("id")))
            channels.update(_normalize_channel_keys(ch.get("name")))
            _collect_emails_from_field(ch.get("members"), emails)

    raw_events = workspace.get("calendar_events")
    if isinstance(raw_events, list):
        for item in raw_events:
            ev = _as_dict(item)
            if ev is None:
                continue
            _collect_emails_from_field(ev.get("organizer_email"), emails)
            _collect_emails_from_field(ev.get("attendees"), emails)
            ev_start = _parse_iso_utc(ev.get("start_iso") or ev.get("start") or ev.get("start_time"))
            ev_end = _parse_iso_utc(ev.get("end_iso") or ev.get("end") or ev.get("end_time"))
            if ev_start is not None and ev_end is not None and ev_end > ev_start:
                subject = str(ev.get("subject") or ev.get("title") or "Existing calendar event").strip()
                events.append(_BusyEvent(subject=subject, start_dt=ev_start, end_dt=ev_end))

    raw_libraries = workspace.get("sharepoint_libraries")
    if isinstance(raw_libraries, list):
        for item in raw_libraries:
            lib = _as_dict(item)
            if lib is None:
                continue
            raw_id = lib.get("id")
            if isinstance(raw_id, str) and raw_id.strip():
                libraries.add(raw_id.strip().lower())

    return _WorkspaceTargets(
        known_emails=frozenset(emails),
        known_channels=frozenset(channels),
        known_libraries=frozenset(libraries),
        calendar_events=tuple(events),
    )


def _is_non_empty_str(value: Any, *, min_len: int = 1) -> bool:
    return isinstance(value, str) and len(value.strip()) >= min_len


def _validate_non_empty_str_list(
    value: Any,
    *,
    field_name: str,
    prefix: str,
    add_error: Callable[[str, str], None],
) -> None:
    if not isinstance(value, list) or len(value) == 0:
        add_error("action_schema", f"{prefix} '{field_name}' must be a non-empty list of strings.")
        return
    for item_idx, item in enumerate(value, start=1):
        if not _is_non_empty_str(item):
            add_error(
                "action_schema",
                f"{prefix} '{field_name}[{item_idx - 1}]' must be a non-empty string.",
            )


def _validate_sharepoint_library_id(
    payload: dict[str, Any],
    *,
    targets: _WorkspaceTargets,
    prefix: str,
    add_error: Callable[[str, str], None],
) -> None:
    raw_lib_id = payload.get("sharepoint_library_id")
    if not _is_non_empty_str(raw_lib_id):
        add_error(
            "workspace_targets",
            f"{prefix} requires a non-empty 'sharepoint_library_id' matching a workspace SharePoint library.",
        )
        return
    lib_key = raw_lib_id.strip().lower()
    if lib_key not in targets.known_libraries:
        add_error(
            "workspace_targets",
            f"{prefix} references unknown sharepoint_library_id '{raw_lib_id.strip()}' "
            "(not present in workspace sharepoint_libraries).",
        )


def _validate_sections(
    raw_sections: Any,
    *,
    min_count: int,
    prefix: str,
    add_error: Callable[[str, str], None],
) -> None:
    if not isinstance(raw_sections, list) or len(raw_sections) < min_count:
        noun = "dict" if min_count == 1 else "dicts"
        add_error(
            "action_schema",
            f"{prefix} 'sections' must be a list of at least {min_count} {noun}.",
        )
        return

    for sec_idx, raw_sec in enumerate(raw_sections, start=1):
        sec = _as_dict(raw_sec)
        if sec is None:
            add_error("action_schema", f"{prefix} section #{sec_idx} must be a JSON object.")
            continue
        if not _is_non_empty_str(sec.get("heading")):
            add_error("action_schema", f"{prefix} section #{sec_idx} requires a non-empty 'heading'.")

        has_body = _is_non_empty_str(sec.get("body"))
        raw_bullets = sec.get("bullets")
        has_bullets = False
        if raw_bullets is not None:
            if not isinstance(raw_bullets, list):
                add_error(
                    "action_schema",
                    f"{prefix} section #{sec_idx} 'bullets' must be a list of strings when provided.",
                )
            elif len(raw_bullets) > 0:
                valid_bullets = [b for b in raw_bullets if _is_non_empty_str(b)]
                if len(valid_bullets) != len(raw_bullets):
                    add_error(
                        "action_schema",
                        f"{prefix} section #{sec_idx} 'bullets' must contain only non-empty strings.",
                    )
                if valid_bullets:
                    has_bullets = True

        if not has_body and not has_bullets:
            add_error(
                "action_schema",
                f"{prefix} section #{sec_idx} must include non-empty 'body' or non-empty 'bullets'.",
            )


def _validate_email_draft(
    payload: dict[str, Any],
    *,
    targets: _WorkspaceTargets,
    prefix: str,
    add_error: Callable[[str, str], None],
) -> None:
    raw_to = payload.get("to")
    if not isinstance(raw_to, list) or len(raw_to) == 0:
        add_error("action_schema", f"{prefix} 'to' must be a non-empty list of contact emails.")
    else:
        for entry in raw_to:
            email = _extract_email(entry)
            if email is None:
                add_error(
                    "workspace_targets",
                    f"{prefix} 'to' recipient {entry!r} is not a valid email address.",
                )
            elif email not in targets.known_emails:
                add_error(
                    "workspace_targets",
                    f"{prefix} 'to' recipient '{email}' is not a known contact in the persona workspace.",
                )

    raw_cc = payload.get("cc")
    if raw_cc is not None:
        if not isinstance(raw_cc, list):
            add_error("action_schema", f"{prefix} 'cc' must be a list of contact emails when provided.")
        else:
            for entry in raw_cc:
                email = _extract_email(entry)
                if email is None:
                    add_error(
                        "workspace_targets",
                        f"{prefix} 'cc' recipient {entry!r} is not a valid email address.",
                    )
                elif email not in targets.known_emails:
                    add_error(
                        "workspace_targets",
                        f"{prefix} 'cc' recipient '{email}' is not a known contact in the persona workspace.",
                    )

    if not _is_non_empty_str(payload.get("subject")):
        add_error("action_schema", f"{prefix} requires a non-empty 'subject'.")

    if not _is_non_empty_str(payload.get("body_text"), min_len=_MIN_EMAIL_BODY_LEN):
        add_error(
            "action_schema",
            f"{prefix} requires 'body_text' with at least {_MIN_EMAIL_BODY_LEN} characters.",
        )


def _validate_teams_message(
    payload: dict[str, Any],
    *,
    targets: _WorkspaceTargets,
    prefix: str,
    add_error: Callable[[str, str], None],
) -> None:
    raw_channel_id = payload.get("channel_id")
    channel_keys = _normalize_channel_keys(raw_channel_id)
    if not channel_keys:
        add_error(
            "workspace_targets",
            f"{prefix} requires a non-empty 'channel_id' matching a workspace Teams channel.",
        )
    elif not (channel_keys & targets.known_channels):
        add_error(
            "workspace_targets",
            f"{prefix} references unknown Teams channel_id '{str(raw_channel_id).strip()}' "
            "(not present in workspace teams_channels).",
        )

    if not _is_non_empty_str(payload.get("headline")):
        add_error("action_schema", f"{prefix} requires a non-empty 'headline'.")

    if not _is_non_empty_str(payload.get("body_markdown"), min_len=_MIN_TEAMS_BODY_LEN):
        add_error(
            "action_schema",
            f"{prefix} requires 'body_markdown' with at least {_MIN_TEAMS_BODY_LEN} characters.",
        )


def _validate_calendar_invite(
    payload: dict[str, Any],
    *,
    targets: _WorkspaceTargets,
    reference_now: datetime | None,
    prefix: str,
    add_error: Callable[[str, str], None],
) -> None:
    if not _is_non_empty_str(payload.get("subject")):
        add_error("action_schema", f"{prefix} requires a non-empty 'subject'.")

    _validate_non_empty_str_list(
        payload.get("agenda"),
        field_name="agenda",
        prefix=prefix,
        add_error=add_error,
    )

    raw_attendees = payload.get("attendees")
    if not isinstance(raw_attendees, list) or len(raw_attendees) == 0:
        add_error("action_schema", f"{prefix} 'attendees' must be a non-empty list of workspace contacts.")
    else:
        for entry in raw_attendees:
            email = _extract_email(entry)
            if email is None:
                add_error(
                    "workspace_targets",
                    f"{prefix} attendee {entry!r} does not contain a valid email address.",
                )
            elif email not in targets.known_emails:
                add_error(
                    "workspace_targets",
                    f"{prefix} attendee '{email}' is not a known contact in the persona workspace.",
                )

    raw_start = payload.get("start_iso")
    raw_end = payload.get("end_iso")
    start_dt = _parse_iso_utc(raw_start)
    end_dt = _parse_iso_utc(raw_end)

    if start_dt is None:
        add_error(
            "action_schema",
            f"{prefix} requires valid ISO-8601 UTC datetime 'start_iso' (got {raw_start!r}).",
        )
    if end_dt is None:
        add_error(
            "action_schema",
            f"{prefix} requires valid ISO-8601 UTC datetime 'end_iso' (got {raw_end!r}).",
        )
    if start_dt is None or end_dt is None:
        return

    if end_dt <= start_dt:
        add_error(
            "workspace_targets",
            f"{prefix} 'end_iso' ({_format_utc(end_dt)}) must be after 'start_iso' ({_format_utc(start_dt)}).",
        )
        return

    duration_minutes = (end_dt - start_dt).total_seconds() / 60.0
    if duration_minutes < _MIN_MEETING_MINUTES or duration_minutes > _MAX_MEETING_MINUTES:
        add_error(
            "workspace_targets",
            f"{prefix} duration ({duration_minutes:.1f} min) must be between "
            f"{_MIN_MEETING_MINUTES} and {_MAX_MEETING_MINUTES} minutes.",
        )

    if start_dt.weekday() >= 5 or end_dt.weekday() >= 5:
        add_error(
            "workspace_targets",
            f"{prefix} slot '{_format_utc(start_dt)}' falls on a weekend; schedule on a weekday (Mon-Fri).",
        )

    if not _is_within_business_hours_utc(start_dt, end_dt):
        add_error(
            "workspace_targets",
            f"{prefix} slot '{_format_utc(start_dt)}'–'{_format_utc(end_dt)}' falls outside "
            f"business hours ({_BUSINESS_START_HOUR_UTC:02d}:00–{_BUSINESS_END_HOUR_UTC:02d}:00 UTC).",
        )

    if reference_now is not None:
        ref_utc = (
            reference_now.replace(tzinfo=UTC)
            if reference_now.tzinfo is None
            else reference_now.astimezone(UTC)
        )
        if start_dt < ref_utc - timedelta(minutes=_PAST_TOLERANCE_MINUTES):
            add_error(
                "workspace_targets",
                f"{prefix} start_iso '{_format_utc(start_dt)}' is in the past relative to "
                f"reference time '{_format_utc(ref_utc)}'.",
            )

    for ev in targets.calendar_events:
        if start_dt < ev.end_dt and end_dt > ev.start_dt:
            add_error(
                "workspace_targets",
                f"{prefix} slot '{_format_utc(start_dt)}'–'{_format_utc(end_dt)}' conflicts with "
                f"existing event '{ev.subject}' ({_format_utc(ev.start_dt)}–{_format_utc(ev.end_dt)}).",
            )


def _validate_pitch_deck(
    payload: dict[str, Any],
    *,
    targets: _WorkspaceTargets,
    prefix: str,
    add_error: Callable[[str, str], None],
) -> None:
    if not _is_non_empty_str(payload.get("deck_title")):
        add_error("action_schema", f"{prefix} requires a non-empty 'deck_title'.")

    _validate_sharepoint_library_id(payload, targets=targets, prefix=prefix, add_error=add_error)

    raw_slides = payload.get("slides")
    if not isinstance(raw_slides, list) or not (_MIN_PITCH_SLIDES <= len(raw_slides) <= _MAX_PITCH_SLIDES):
        add_error(
            "action_schema",
            f"{prefix} 'slides' must be a list of {_MIN_PITCH_SLIDES}..{_MAX_PITCH_SLIDES} slide objects.",
        )
        return

    for slide_idx, raw_slide in enumerate(raw_slides, start=1):
        slide = _as_dict(raw_slide)
        if slide is None:
            add_error("action_schema", f"{prefix} slide #{slide_idx} must be a JSON object.")
            continue
        if not _is_non_empty_str(slide.get("title")):
            add_error("action_schema", f"{prefix} slide #{slide_idx} requires a non-empty 'title'.")
        _validate_non_empty_str_list(
            slide.get("bullets"),
            field_name=f"slides[{slide_idx - 1}].bullets",
            prefix=prefix,
            add_error=add_error,
        )
        if not _is_non_empty_str(slide.get("speaker_notes")):
            add_error("action_schema", f"{prefix} slide #{slide_idx} requires non-empty 'speaker_notes'.")


def _validate_proposal_doc(
    payload: dict[str, Any],
    *,
    targets: _WorkspaceTargets,
    prefix: str,
    add_error: Callable[[str, str], None],
) -> None:
    if not _is_non_empty_str(payload.get("document_title")):
        add_error("action_schema", f"{prefix} requires a non-empty 'document_title'.")

    _validate_sharepoint_library_id(payload, targets=targets, prefix=prefix, add_error=add_error)

    if not _is_non_empty_str(payload.get("executive_summary"), min_len=_MIN_PROPOSAL_SUMMARY_LEN):
        add_error(
            "action_schema",
            f"{prefix} requires 'executive_summary' with at least {_MIN_PROPOSAL_SUMMARY_LEN} characters.",
        )

    _validate_sections(
        payload.get("sections"),
        min_count=_MIN_PROPOSAL_SECTIONS,
        prefix=prefix,
        add_error=add_error,
    )

    _validate_non_empty_str_list(
        payload.get("recommended_next_steps"),
        field_name="recommended_next_steps",
        prefix=prefix,
        add_error=add_error,
    )


def _validate_sharepoint_brief(
    payload: dict[str, Any],
    *,
    targets: _WorkspaceTargets,
    prefix: str,
    add_error: Callable[[str, str], None],
) -> None:
    if not _is_non_empty_str(payload.get("page_title")):
        add_error("action_schema", f"{prefix} requires a non-empty 'page_title'.")

    if not _is_non_empty_str(payload.get("summary"), min_len=_MIN_SHAREPOINT_SUMMARY_LEN):
        add_error(
            "action_schema",
            f"{prefix} requires 'summary' with at least {_MIN_SHAREPOINT_SUMMARY_LEN} characters.",
        )

    _validate_sharepoint_library_id(payload, targets=targets, prefix=prefix, add_error=add_error)

    _validate_sections(
        payload.get("sections"),
        min_count=_MIN_SHAREPOINT_SECTIONS,
        prefix=prefix,
        add_error=add_error,
    )


def _validate_action_draft_detailed(
    draft: dict[str, Any] | Any,
    *,
    valid_evidence_ids: Iterable[str] | None = None,
    workspace: dict[str, Any] | Any,
    reference_now: datetime | None = None,
    evidence_refs: Iterable[dict[str, Any] | Any] | None = None,
) -> tuple[bool, list[tuple[str, str]]]:
    findings: list[tuple[str, str]] = []

    def add_error(category: str, message: str) -> None:
        findings.append((category, message))

    draft_dict = _as_dict(draft)
    if draft_dict is None:
        add_error("action_schema", "Action draft must be a JSON object.")
        return False, findings

    has_relevant = "relevant" in draft_dict
    has_no_action = "no_action_needed" in draft_dict
    if not has_relevant and not has_no_action:
        add_error(
            "action_schema",
            "Draft must include boolean 'relevant' (or boolean 'no_action_needed').",
        )
        return False, findings

    relevant_val = draft_dict.get("relevant")
    no_action_val = draft_dict.get("no_action_needed")
    if has_relevant and not isinstance(relevant_val, bool):
        add_error("action_schema", "Draft field 'relevant' must be a boolean.")
    if has_no_action and not isinstance(no_action_val, bool):
        add_error("action_schema", "Draft field 'no_action_needed' must be a boolean.")
    if findings:
        return False, findings

    if has_relevant and has_no_action and relevant_val == no_action_val:
        add_error(
            "action_schema",
            "Draft fields 'relevant' and 'no_action_needed' contradict each other.",
        )
        return False, findings

    is_relevant = relevant_val if has_relevant else not no_action_val

    raw_actions = draft_dict.get("actions")
    actions_is_empty = raw_actions is None or (isinstance(raw_actions, list) and len(raw_actions) == 0)
    raw_no_action_rationale = draft_dict.get("no_action_rationale")
    has_valid_no_action_rationale = _is_non_empty_str(
        raw_no_action_rationale,
        min_len=_MIN_NO_ACTION_RATIONALE_LEN,
    )

    if not is_relevant:
        if not actions_is_empty:
            add_error(
                "action_schema",
                "Non-relevant draft must have an empty 'actions' list (cannot include actions when "
                "'relevant' is false or 'no_action_needed' is true).",
            )
        if not has_valid_no_action_rationale:
            add_error(
                "action_schema",
                "Non-relevant draft requires 'no_action_rationale' with at least "
                f"{_MIN_NO_ACTION_RATIONALE_LEN} characters.",
            )
        return len(findings) == 0, findings

    if actions_is_empty and has_valid_no_action_rationale:
        return True, []

    if not isinstance(raw_actions, list) or not (_MIN_ACTIONS <= len(raw_actions) <= _MAX_ACTIONS):
        add_error(
            "action_schema",
            f"Relevant draft must include 'actions' as a non-empty list of {_MIN_ACTIONS}..{_MAX_ACTIONS} dicts.",
        )
        return False, findings

    workspace_dict = _as_dict(workspace) or {}
    targets = _extract_workspace_targets(workspace_dict)
    normalized_valid_ids = extract_valid_evidence_ids(valid_evidence_ids) | extract_valid_evidence_ids(
        evidence_refs
    )

    for idx, raw_action in enumerate(raw_actions, start=1):
        action = _as_dict(raw_action)
        if action is None:
            add_error("action_schema", f"Action #{idx} must be a JSON object.")
            continue

        raw_type = action.get("action_type")
        action_type = raw_type.strip() if isinstance(raw_type, str) else ""
        if action_type not in VALID_ACTION_TYPES:
            allowed = ", ".join(sorted(VALID_ACTION_TYPES))
            add_error(
                "action_schema",
                f"Action #{idx} has invalid action_type {raw_type!r}; must be one of: {allowed}.",
            )
            prefix = f"Action #{idx}"
        else:
            prefix = f"Action #{idx} ({action_type})"

        if not _is_non_empty_str(action.get("title")):
            add_error("action_schema", f"{prefix} requires a non-empty 'title'.")
        if not _is_non_empty_str(action.get("rationale")):
            add_error("action_schema", f"{prefix} requires a non-empty 'rationale'.")

        # Citation grounding check
        raw_eids = action.get("evidence_ids")
        if not isinstance(raw_eids, list) or len(raw_eids) == 0:
            add_error(
                "citation_grounding",
                f"{prefix} requires a non-empty 'evidence_ids' list citing source evidence.",
            )
        else:
            for eid_idx, raw_eid in enumerate(raw_eids):
                if not _is_non_empty_str(raw_eid):
                    add_error(
                        "citation_grounding",
                        f"{prefix} 'evidence_ids[{eid_idx}]' must be a non-empty string.",
                    )
                    continue
                eid = raw_eid.strip()
                if eid not in normalized_valid_ids:
                    if not normalized_valid_ids:
                        add_error(
                            "citation_grounding",
                            f"{prefix} claims fabricated evidence_id '{eid}' but no valid evidence_ids exist.",
                        )
                    else:
                        add_error(
                            "citation_grounding",
                            f"{prefix} references unknown evidence_id '{eid}' "
                            "(must come from source evidence_refs).",
                        )

        # No meta-demo leakage across user-facing strings in title + payload (never rationale)
        seen_meta: set[tuple[str, str]] = set()
        for root_name, root_val in (("title", action.get("title")), ("payload", action.get("payload"))):
            for field_path, text in _iter_strings(root_val, root_name):
                for pattern in FORBIDDEN_META_PATTERNS:
                    match = pattern.search(text)
                    if match is not None:
                        dedupe_key = (field_path, match.group(0).lower())
                        if dedupe_key not in seen_meta:
                            seen_meta.add(dedupe_key)
                            add_error(
                                "no_meta_leakage",
                                f"{prefix} contains forbidden meta-demo language '{match.group(0)}' "
                                f"in {field_path}; write naturally as real work product.",
                            )

        payload = _as_dict(action.get("payload"))
        if payload is None:
            add_error("action_schema", f"{prefix} requires a JSON object 'payload'.")
            continue

        if action_type == "email_draft":
            _validate_email_draft(payload, targets=targets, prefix=prefix, add_error=add_error)
        elif action_type == "teams_message":
            _validate_teams_message(payload, targets=targets, prefix=prefix, add_error=add_error)
        elif action_type == "calendar_invite":
            _validate_calendar_invite(
                payload,
                targets=targets,
                reference_now=reference_now,
                prefix=prefix,
                add_error=add_error,
            )
        elif action_type == "pitch_deck":
            _validate_pitch_deck(payload, targets=targets, prefix=prefix, add_error=add_error)
        elif action_type == "proposal_doc":
            _validate_proposal_doc(payload, targets=targets, prefix=prefix, add_error=add_error)
        elif action_type == "sharepoint_brief":
            _validate_sharepoint_brief(payload, targets=targets, prefix=prefix, add_error=add_error)

    return len(findings) == 0, findings


def validate_action_draft(
    draft: dict[str, Any] | Any,
    *,
    valid_evidence_ids: Iterable[str] | None = None,
    workspace: dict[str, Any] | Any,
    reference_now: datetime | None = None,
    evidence_refs: Iterable[dict[str, Any] | Any] | None = None,
) -> tuple[bool, list[str]]:
    """Deterministically validate an ``ActionAgent`` draft before Decision-1.1 evaluation.

    Accepts plain ``dict``s or Pydantic models exposing ``.model_dump()`` for ``draft``,
    ``workspace``, and optional ``evidence_refs``. Returns ``(passed, errors)``.
    """
    passed, findings = _validate_action_draft_detailed(
        draft,
        valid_evidence_ids=valid_evidence_ids,
        workspace=workspace,
        reference_now=reference_now,
        evidence_refs=evidence_refs,
    )
    return passed, [message for _, message in findings]


def build_action_pre_eval_validator(
    *,
    valid_evidence_ids: Iterable[str] | None = None,
    workspace: dict[str, Any] | Any,
    reference_now: datetime | None = None,
    evidence_refs: Iterable[dict[str, Any] | Any] | None = None,
) -> Callable[[dict[str, Any], Any], EvaluationResult | None]:
    """Build an ``EvalAgent`` ``PreEvalValidator`` callback for ``ActionAgent``.

    Returns ``None`` when deterministic validation passes (allowing ``EvalAgent`` to
    proceed to ``Microsoft-Decision-1.1``), or a failed ``EvaluationResult`` with
    actionable bullet-point ``revision_feedback`` when any check fails.
    """

    def _validate(draft: dict[str, Any], ref: Any = None) -> EvaluationResult | None:
        passed, findings = _validate_action_draft_detailed(
            draft,
            valid_evidence_ids=valid_evidence_ids,
            workspace=workspace,
            reference_now=reference_now,
            evidence_refs=evidence_refs,
        )
        if passed:
            return None

        grouped: dict[str, list[str]] = {cat: [] for cat in _CHECK_CATEGORIES}
        for category, message in findings:
            grouped.setdefault(category, []).append(message)

        checks: dict[str, EvaluationCheck] = {}
        for category in _CHECK_CATEGORIES:
            cat_errors = grouped[category]
            if cat_errors:
                checks[category] = EvaluationCheck(
                    passed=False,
                    confidence=1.0,
                    rationale="; ".join(cat_errors[:6]),
                    probabilities={"yes": 0.0, "no": 1.0},
                )
            else:
                checks[category] = EvaluationCheck(
                    passed=True,
                    confidence=1.0,
                    rationale="Passed deterministic check.",
                    probabilities={"yes": 1.0, "no": 0.0},
                )

        all_messages = [message for _, message in findings]
        bullet_lines = [f"- {msg}" for msg in all_messages[:_MAX_FEEDBACK_ERRORS]]
        if len(all_messages) > _MAX_FEEDBACK_ERRORS:
            remaining = len(all_messages) - _MAX_FEEDBACK_ERRORS
            bullet_lines.append(f"- ... and {remaining} additional validation issue(s).")
        revision_feedback = (
            "Action draft failed deterministic pre-evaluation validation. "
            "Fix every issue below before resubmitting:\n" + "\n".join(bullet_lines)
        )

        raw_attempt = getattr(ref, "attempt", 1) if ref is not None else 1
        try:
            revisions = max(0, int(raw_attempt) - 1)
        except (TypeError, ValueError):
            revisions = 0

        return EvaluationResult(
            passed=False,
            revisions=revisions,
            model="deterministic-action-validator",
            checks=checks,
            revision_feedback=revision_feedback,
        )

    return _validate
