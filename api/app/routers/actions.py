"""Personas & Actions router: Persona M365 workspaces, action drafts, artifact downloads, and approvals."""

from __future__ import annotations

import email.utils
import hashlib
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException, Query, Response
from fastapi import status as http_status
from outside_in_agents.helpers.action_artifacts import (
    CONTENT_TYPE_DOCX,
    CONTENT_TYPE_EML,
    CONTENT_TYPE_ICS,
    CONTENT_TYPE_PPTX,
    CONTENT_TYPE_SHAREPOINT_HTML,
    CONTENT_TYPE_TEAMS_MD,
    GeneratedArtifact,
    materialize_action_artifact,
    sanitize_filename,
)
from outside_in_agents.helpers.models import (
    ActionItem,
    ActionReviewRecord,
    ActionSourceType,
    ActionStatus,
    ActionType,
    ArtifactRef,
    PersonaId,
    PersonaProfile,
    PersonaWorkspace,
    SimulatedCalendarEvent,
    SimulatedEmail,
    SimulatedSharePointItem,
    SimulatedTeamsChannel,
    SimulatedTeamsMessage,
    WorkflowRun,
)
from outside_in_agents.helpers.storage import StorageRepository
from pydantic import BaseModel, Field, field_validator

from ..deps import ContainerDep, utc_now_iso

personas_router = APIRouter(prefix="/api/personas", tags=["personas"])
router = APIRouter(prefix="/api/actions", tags=["actions"])

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")

_ALLOWED_ARTIFACT_MIME_TYPES: dict[str, str] = {
    CONTENT_TYPE_PPTX: CONTENT_TYPE_PPTX,
    CONTENT_TYPE_DOCX: CONTENT_TYPE_DOCX,
    "text/calendar": CONTENT_TYPE_ICS,
    CONTENT_TYPE_EML: CONTENT_TYPE_EML,
    "text/markdown": CONTENT_TYPE_TEAMS_MD,
    "text/html": CONTENT_TYPE_SHAREPOINT_HTML,
}

_DEFAULT_SHAREPOINT_EXTENSION: dict[str, str] = {
    "pitch_deck": "pptx",
    "proposal_doc": "docx",
    "sharepoint_brief": "html",
}

_DEFAULT_SHAREPOINT_CATEGORY: dict[str, str] = {
    "pitch_deck": "Briefing Deck",
    "proposal_doc": "Advisory Document",
    "sharepoint_brief": "Market Advisory",
}


class PersonaWorkspaceCounts(BaseModel):
    emails: int = 0
    teams_messages: int = 0
    calendar_events: int = 0
    sharepoint_items: int = 0


class PersonaSummary(PersonaProfile):
    profile: PersonaProfile
    draft_ready_count: int = 0
    approved_count: int = 0
    dismissed_count: int = 0
    workspace_counts: PersonaWorkspaceCounts


class PersonasResponse(BaseModel):
    items: list[PersonaSummary]
    total: int


class PersonaWorkspaceResetResponse(BaseModel):
    persona_id: PersonaId
    workspace: PersonaWorkspace
    message: str


class ActionsListResponse(BaseModel):
    items: list[ActionItem]
    total: int
    reviews: list[ActionReviewRecord]
    counts_by_source: dict[str, int]
    counts_by_persona: dict[str, dict[str, int]]


class ActionUpdatePayload(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    payload: dict[str, Any]

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title must not be empty when provided.")
        return cleaned


class ActionDismissPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ActionMutationResponse(BaseModel):
    action: ActionItem
    message: str


class ActionApproveResponse(BaseModel):
    action: ActionItem
    workspace: PersonaWorkspace
    message: str


class ActionReviewTriggerPayload(BaseModel):
    persona_id: PersonaId | Literal["all"] | None = None
    source_type: ActionSourceType | None = None
    source_id: str | None = Field(default=None, max_length=200)
    force: bool = True
    max_items: int | None = Field(default=1, ge=1, le=9)

    @field_validator("source_id")
    @classmethod
    def _clean_source_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ActionReviewRequeueResponse(BaseModel):
    review: ActionReviewRecord
    message: str


async def _get_persona_or_404(
    storage: StorageRepository,
    persona_id: str,
) -> PersonaProfile:
    persona = await storage.get_persona(persona_id)
    if persona is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Persona '{persona_id}' not found.",
        )
    return persona


async def _get_action_or_404(
    storage: StorageRepository,
    action_id: str,
) -> ActionItem:
    try:
        action = await storage.get_action_item(action_id)
    except ValueError:
        action = None
    if action is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Action '{action_id}' not found.",
        )
    return action


def _first_str(payload: dict[str, Any], *keys: str) -> str:
    for key in keys:
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _extract_email_addresses(raw: Any) -> list[str]:
    if raw is None:
        return []
    entries: list[Any]
    if isinstance(raw, str):
        entries = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, dict):
        entries = [raw]
    elif isinstance(raw, list):
        entries = raw
    else:
        return []

    addresses: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        addr = ""
        if isinstance(entry, dict):
            raw_addr = (
                entry.get("email") or entry.get("address") or entry.get("mailto") or ""
            )
            addr = str(raw_addr).strip()
            if addr.lower().startswith("mailto:"):
                addr = addr[7:].strip()
        elif isinstance(entry, str):
            text = entry.strip()
            _name, parsed = email.utils.parseaddr(text)
            addr = parsed.strip() if parsed else text
        if addr and addr.lower() not in seen:
            seen.add(addr.lower())
            addresses.append(addr)
    return addresses


def _extract_email_body(payload: dict[str, Any]) -> str:
    sections: list[str] = []

    greeting = _first_str(payload, "greeting", "salutation")
    if greeting:
        sections.append(greeting)

    body_text = ""
    for key in ("body_text", "body", "message", "paragraphs"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            body_text = val.strip()
            break
        if isinstance(val, list):
            parts = [str(item).strip() for item in val if str(item).strip()]
            if parts:
                body_text = "\n\n".join(parts)
                break
    if body_text:
        sections.append(body_text)

    bullets: list[str] = []
    for key in ("key_points", "bullets", "highlights"):
        bullets = _extract_str_list(payload.get(key))
        if bullets:
            break
    if bullets:
        sections.append("\n".join(f"- {bullet}" for bullet in bullets))

    closing = _first_str(payload, "call_to_action", "closing", "next_step")
    if closing:
        sections.append(closing)

    return "\n\n".join(sections)


def _extract_teams_body(payload: dict[str, Any]) -> str:
    raw_body = _first_str(payload, "body_markdown", "body", "summary", "message")
    raw_body_cf = raw_body.casefold()
    sections: list[str] = [raw_body] if raw_body else []

    bullets: list[str] = []
    for key in ("bullets", "key_points", "highlights", "action_items"):
        bullets = _extract_str_list(payload.get(key))
        if bullets:
            break
    missing_bullets = [b for b in bullets if b.casefold() not in raw_body_cf]
    if missing_bullets:
        sections.append("\n".join(f"- {bullet}" for bullet in missing_bullets))

    cta = _first_str(payload, "call_to_action", "next_step", "ask")
    if cta and cta.casefold() not in raw_body_cf:
        sections.append(f"**Recommended Next Step:** {cta}")

    return "\n\n".join(sections)


def _extract_str_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [line.strip() for line in raw.splitlines() if line.strip()]
    if isinstance(raw, list):
        items: list[str] = []
        for entry in raw:
            if isinstance(entry, dict):
                text = str(
                    entry.get("text")
                    or entry.get("name")
                    or entry.get("title")
                    or entry.get("email")
                    or ""
                ).strip()
            else:
                text = str(entry).strip()
            if text:
                items.append(text)
        return items
    return []


def _normalize_calendar_attendees(
    raw: Any,
    contacts: list[dict[str, str]],
) -> list[dict[str, str]]:
    contact_names: dict[str, str] = {}
    for contact in contacts:
        c_email = str(contact.get("email") or "").strip().lower()
        c_name = str(contact.get("name") or "").strip()
        if c_email and c_name:
            contact_names[c_email] = c_name

    if raw is None:
        return []
    if isinstance(raw, str):
        entries: list[Any] = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, dict):
        entries = [raw]
    elif isinstance(raw, list):
        entries = raw
    else:
        return []

    attendees: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in entries:
        name = ""
        addr = ""
        if isinstance(entry, dict):
            name = str(entry.get("name") or entry.get("display_name") or "").strip()
            addr = str(
                entry.get("email") or entry.get("address") or entry.get("mailto") or ""
            ).strip()
            if addr.lower().startswith("mailto:"):
                addr = addr[7:].strip()
        elif isinstance(entry, str):
            text = entry.strip()
            parsed_name, parsed_addr = email.utils.parseaddr(text)
            if parsed_addr:
                name = parsed_name.strip()
                addr = parsed_addr.strip()
            elif "@" in text:
                addr = text
        if not addr or addr.lower() in seen:
            continue
        seen.add(addr.lower())
        resolved_name = name or contact_names.get(addr.lower()) or addr.split("@", 1)[0]
        attendees.append({"name": resolved_name, "email": addr})
    return attendees


def _compute_fallback_end_iso(start_iso: str, duration_raw: Any) -> str:
    try:
        duration_minutes = max(15, int(duration_raw or 45))
    except (TypeError, ValueError):
        duration_minutes = 45
    normalized = (
        f"{start_iso[:-1]}+00:00" if start_iso.endswith(("Z", "z")) else start_iso
    )
    try:
        start_dt = datetime.fromisoformat(normalized)
        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=UTC)
        end_dt = start_dt.astimezone(UTC) + timedelta(minutes=duration_minutes)
        return end_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except ValueError:
        return start_iso


def _find_matching_channel_index(
    channels: list[SimulatedTeamsChannel],
    payload: dict[str, Any],
) -> int:
    if not channels:
        return -1
    raw_target = _first_str(payload, "channel_id", "channel_name", "channel")
    if not raw_target:
        return 0
    target_lower = raw_target.lower()
    target_stripped = target_lower.lstrip("#").strip()
    for idx, ch in enumerate(channels):
        ch_id = ch.id.strip().lower()
        ch_name = ch.name.strip().lower()
        if (
            ch_id == target_lower
            or ch_name == target_lower
            or ch_id.lstrip("#") == target_stripped
            or ch_name.lstrip("#") == target_stripped
        ):
            return idx
    return 0


def _resolve_sharepoint_library(
    workspace: PersonaWorkspace,
    payload: dict[str, Any],
) -> tuple[str, str]:
    raw_lib = _first_str(
        payload,
        "sharepoint_library_id",
        "library_id",
        "target_library_id",
        "library_name",
        "target_library_name",
    )
    if raw_lib:
        key = raw_lib.lower()
        for lib in workspace.sharepoint_libraries:
            lib_id = str(lib.get("id") or "").strip()
            lib_name = str(lib.get("name") or "").strip()
            if lib_id.lower() == key or lib_name.lower() == key:
                return lib_id, lib_name or lib_id
    if workspace.sharepoint_libraries:
        first = workspace.sharepoint_libraries[0]
        lib_id = str(first.get("id") or "lib-general").strip()
        lib_name = str(first.get("name") or workspace.sharepoint_site_name).strip()
        return lib_id, lib_name
    return "lib-general", workspace.sharepoint_site_name


async def _load_companion_artifacts(
    storage: StorageRepository,
    action: ActionItem,
) -> list[GeneratedArtifact]:
    if action.action_type != "email_draft" or action.artifact is None:
        return []
    companion_ids = list(action.artifact.attached_artifact_ids or [])
    if not companion_ids:
        return []

    loaded: list[GeneratedArtifact] = []
    for companion_id in companion_ids:
        try:
            companion = await storage.get_action_item(companion_id)
        except ValueError:
            continue
        if companion is None or companion.artifact is None:
            continue
        try:
            raw_bytes = await storage.read_action_artifact_bytes(
                companion.artifact.storage_key
            )
        except ValueError:
            continue
        if raw_bytes is None:
            continue
        loaded.append(
            GeneratedArtifact(
                filename=companion.artifact.filename,
                content_type=companion.artifact.content_type,
                data=raw_bytes,
                size_bytes=len(raw_bytes),
                sha256=companion.artifact.sha256
                or hashlib.sha256(raw_bytes).hexdigest(),
            )
        )
    return loaded


async def _build_email_attachments_metadata(
    storage: StorageRepository,
    action: ActionItem,
) -> list[dict[str, str]]:
    attachments: list[dict[str, str]] = []
    seen_names: set[str] = set()

    if action.artifact is not None:
        for companion_id in action.artifact.attached_artifact_ids or []:
            try:
                companion = await storage.get_action_item(companion_id)
            except ValueError:
                continue
            if companion is None or companion.artifact is None:
                continue
            fname = companion.artifact.filename.strip()
            if not fname or fname.lower() in seen_names:
                continue
            seen_names.add(fname.lower())
            attachments.append(
                {
                    "filename": fname,
                    "content_type": companion.artifact.content_type,
                    "download_url": f"/api/actions/{companion.id}/artifact",
                }
            )

    raw_payload_attachments = action.payload.get("attachments")
    if isinstance(raw_payload_attachments, list):
        for entry in raw_payload_attachments:
            if isinstance(entry, dict):
                fname = str(entry.get("filename") or entry.get("name") or "").strip()
                if not fname or fname.lower() in seen_names:
                    continue
                seen_names.add(fname.lower())
                item: dict[str, str] = {
                    "filename": fname,
                    "content_type": str(
                        entry.get("content_type") or "application/octet-stream"
                    ),
                }
                dl_url = str(entry.get("download_url") or "").strip()
                if dl_url:
                    item["download_url"] = dl_url
                attachments.append(item)
            elif isinstance(entry, str) and entry.strip():
                fname = entry.strip()
                if fname.lower() in seen_names:
                    continue
                seen_names.add(fname.lower())
                attachments.append(
                    {
                        "filename": fname,
                        "content_type": "application/octet-stream",
                    }
                )
    return attachments


async def _refresh_companion_email_drafts(
    storage: StorageRepository,
    updated_companion: ActionItem,
    persona_dict: dict[str, Any],
) -> None:
    if updated_companion.action_type not in ("pitch_deck", "proposal_doc"):
        return

    email_drafts = await storage.list_action_items(
        persona_id=updated_companion.persona_id,
        status="draft_ready",
        action_type="email_draft",
        limit=500,
    )
    for email_action in email_drafts:
        if email_action.artifact is None or updated_companion.id not in (
            email_action.artifact.attached_artifact_ids or []
        ):
            continue

        companion_attachments = await _load_companion_artifacts(storage, email_action)
        email_source_dict: dict[str, Any] = {
            "id": email_action.source_id,
            "title": email_action.source_title,
            "source_type": email_action.source_type,
            "published_at": email_action.source_published_at,
        }
        email_evidence_dicts = [
            ref.model_dump(mode="json") for ref in email_action.evidence_refs
        ]
        regenerated = materialize_action_artifact(
            action_type="email_draft",
            title=email_action.title,
            payload=dict(email_action.payload),
            persona=persona_dict,
            source=email_source_dict,
            evidence_refs=email_evidence_dicts,
            companion_attachments=companion_attachments or None,
        )

        old_eml_key = email_action.artifact.storage_key
        new_eml_key = await storage.save_action_artifact_bytes(
            email_action.id,
            regenerated.filename,
            regenerated.data,
            regenerated.content_type,
        )
        refresh_now_iso = utc_now_iso()
        skipped_update: list[bool] = [False]

        def _apply_eml_refresh(
            current: ActionItem,
            *,
            _regenerated: GeneratedArtifact = regenerated,
            _new_key: str = new_eml_key,
            _now_iso: str = refresh_now_iso,
            _skipped: list[bool] = skipped_update,
        ) -> ActionItem:
            _skipped[0] = False
            if (
                current.status != "draft_ready"
                or current.artifact is None
                or updated_companion.id
                not in (current.artifact.attached_artifact_ids or [])
            ):
                _skipped[0] = True
                return current
            refreshed_ref = ArtifactRef(
                filename=_regenerated.filename,
                content_type=_regenerated.content_type,
                size_bytes=_regenerated.size_bytes,
                storage_key=_new_key,
                sha256=_regenerated.sha256,
                download_url=f"/api/actions/{current.id}/artifact",
                attached_artifact_ids=list(current.artifact.attached_artifact_ids),
            )
            return current.model_copy(
                update={
                    "artifact": refreshed_ref,
                    "updated_at": _now_iso,
                }
            )

        refreshed = await storage.update_action_item(
            email_action.id,
            _apply_eml_refresh,
        )
        if skipped_update[0] or refreshed is None:
            if new_eml_key != old_eml_key:
                await storage.delete_blob(new_eml_key)
            continue
        if (
            old_eml_key
            and old_eml_key != new_eml_key
            and old_eml_key.startswith("actions/artifacts/")
        ):
            await storage.delete_blob(old_eml_key)


def _sanitize_download_filename(filename: str) -> str:
    cleaned = _SAFE_FILENAME_RE.sub("_", (filename or "").strip()).lstrip(".")
    while ".." in cleaned:
        cleaned = cleaned.replace("..", "_")
    return cleaned or "artifact"


# ---------------------------------------------------------------------------
# Persona Profile & Simulated M365 Workspace Endpoints
# ---------------------------------------------------------------------------


@personas_router.get("", response_model=PersonasResponse)
async def list_personas(container: ContainerDep) -> PersonasResponse:
    personas = await container.storage.list_personas()
    counts_by_persona = await container.storage.get_action_counts_by_persona()

    items: list[PersonaSummary] = []
    for persona in personas:
        ws = await container.storage.get_persona_workspace(persona.id)
        counts = counts_by_persona.get(persona.id, {})
        workspace_counts = PersonaWorkspaceCounts(
            emails=len(ws.outlook_emails),
            teams_messages=sum(len(ch.messages) for ch in ws.teams_channels),
            calendar_events=len(ws.calendar_events),
            sharepoint_items=len(ws.sharepoint_items),
        )
        items.append(
            PersonaSummary(
                **persona.model_dump(),
                profile=persona,
                draft_ready_count=int(counts.get("draft_ready", 0)),
                approved_count=int(counts.get("approved", 0)),
                dismissed_count=int(counts.get("dismissed", 0)),
                workspace_counts=workspace_counts,
            )
        )
    return PersonasResponse(items=items, total=len(items))


@personas_router.get("/{persona_id}/workspace", response_model=PersonaWorkspace)
async def get_persona_workspace(
    persona_id: str,
    container: ContainerDep,
) -> PersonaWorkspace:
    persona = await _get_persona_or_404(container.storage, persona_id)
    return await container.storage.get_persona_workspace(persona.id)


@personas_router.post(
    "/{persona_id}/workspace/reset",
    response_model=PersonaWorkspaceResetResponse,
)
async def reset_persona_workspace(
    persona_id: str,
    container: ContainerDep,
) -> PersonaWorkspaceResetResponse:
    persona = await _get_persona_or_404(container.storage, persona_id)
    workspace = await container.storage.reset_persona_workspace(persona.id)
    return PersonaWorkspaceResetResponse(
        persona_id=persona.id,
        workspace=workspace,
        message=f"Reset {persona.name}'s M365 workspace to clean seeded state.",
    )


# ---------------------------------------------------------------------------
# Action Items, Reviews, Artifact Downloads & Human-in-the-Loop Controls
# ---------------------------------------------------------------------------


@router.get("", response_model=ActionsListResponse)
async def list_actions(
    container: ContainerDep,
    persona_id: Annotated[PersonaId | None, Query()] = None,
    source_type: Annotated[ActionSourceType | None, Query()] = None,
    source_id: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[ActionStatus | None, Query()] = None,
    action_type: Annotated[ActionType | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> ActionsListResponse:
    cleaned_source_id = (
        source_id.strip() if isinstance(source_id, str) and source_id.strip() else None
    )
    items = await container.storage.list_action_items(
        persona_id=persona_id,
        source_type=source_type,
        source_id=cleaned_source_id,
        status=status,
        action_type=action_type,
        limit=limit,
    )
    reviews = await container.storage.list_action_reviews(persona_id=persona_id)
    if source_type is not None:
        reviews = [r for r in reviews if r.source_type == source_type]
    if cleaned_source_id is not None:
        reviews = [r for r in reviews if r.source_id == cleaned_source_id]

    counts_by_source = await container.storage.get_action_counts_by_source()
    counts_by_persona = await container.storage.get_action_counts_by_persona()
    return ActionsListResponse(
        items=items,
        total=len(items),
        reviews=reviews,
        counts_by_source=counts_by_source,
        counts_by_persona=counts_by_persona,
    )


@router.post("/review", response_model=WorkflowRun)
async def trigger_action_review(
    container: ContainerDep,
    payload: Annotated[ActionReviewTriggerPayload | None, Body()] = None,
) -> WorkflowRun:
    req = payload or ActionReviewTriggerPayload()
    effective_persona_id = (
        None if req.persona_id is None or req.persona_id == "all" else req.persona_id
    )
    return await container.run_workflow(
        "action_agent",
        persona_id=effective_persona_id,
        source_type=req.source_type,
        source_id=req.source_id,
        force=req.force,
        max_items=req.max_items,
    )


@router.post(
    "/reviews/{review_id}/requeue",
    response_model=ActionReviewRequeueResponse,
)
async def requeue_action_review(
    review_id: str,
    container: ContainerDep,
) -> ActionReviewRequeueResponse:
    try:
        requeued = await container.storage.requeue_action_review(review_id)
    except ValueError:
        requeued = None
    if requeued is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Action review '{review_id}' not found.",
        )

    unacknowledged = await container.storage.list_notifications(
        include_acknowledged=False
    )
    for notif in unacknowledged:
        if notif.kind != "action_review_quarantined":
            continue
        details_review_id = (
            notif.details.get("action_review_id") or notif.details.get("review_id")
            if isinstance(notif.details, dict)
            else None
        )
        if notif.action_review_id == review_id or details_review_id == review_id:
            await container.storage.acknowledge_notification(notif.id)

    return ActionReviewRequeueResponse(
        review=requeued,
        message="Action review requeued for persona action drafting.",
    )


@router.get("/{action_id}", response_model=ActionItem)
async def get_action(
    action_id: str,
    container: ContainerDep,
) -> ActionItem:
    return await _get_action_or_404(container.storage, action_id)


@router.patch("/{action_id}", response_model=ActionMutationResponse)
async def update_action(
    action_id: str,
    body: ActionUpdatePayload,
    container: ContainerDep,
) -> ActionMutationResponse:
    existing = await _get_action_or_404(container.storage, action_id)
    if existing.status != "draft_ready":
        raise HTTPException(
            status_code=http_status.HTTP_409_CONFLICT,
            detail=(
                f"Action '{action_id}' has status '{existing.status}' and cannot be edited. "
                "Only 'draft_ready' actions can be modified."
            ),
        )

    persona = await container.storage.get_persona(existing.persona_id)
    persona_dict: dict[str, Any] = (
        persona.model_dump(mode="json")
        if persona is not None
        else {
            "id": existing.persona_id,
            "name": existing.persona_name,
            "role_title": existing.persona_role,
        }
    )
    source_dict: dict[str, Any] = {
        "id": existing.source_id,
        "title": existing.source_title,
        "source_type": existing.source_type,
        "published_at": existing.source_published_at,
    }
    evidence_dicts = [ref.model_dump(mode="json") for ref in existing.evidence_refs]
    companion_attachments = await _load_companion_artifacts(container.storage, existing)

    new_title = body.title if body.title is not None else existing.title
    new_payload = dict(body.payload)

    try:
        generated = materialize_action_artifact(
            action_type=existing.action_type,
            title=new_title,
            payload=new_payload,
            persona=persona_dict,
            source=source_dict,
            evidence_refs=evidence_dicts,
            companion_attachments=companion_attachments or None,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    old_storage_key = (
        existing.artifact.storage_key if existing.artifact is not None else None
    )
    new_storage_key = await container.storage.save_action_artifact_bytes(
        existing.id,
        generated.filename,
        generated.data,
        generated.content_type,
    )
    new_artifact = ArtifactRef(
        filename=generated.filename,
        content_type=generated.content_type,
        size_bytes=generated.size_bytes,
        storage_key=new_storage_key,
        sha256=generated.sha256,
        download_url=f"/api/actions/{existing.id}/artifact",
        attached_artifact_ids=(
            list(existing.artifact.attached_artifact_ids)
            if existing.artifact is not None
            else []
        ),
    )

    now_iso = utc_now_iso()
    conflict_status: list[str] = []

    def _apply_update(current: ActionItem) -> ActionItem:
        conflict_status.clear()
        if current.status != "draft_ready":
            conflict_status.append(current.status)
            return current
        return current.model_copy(
            update={
                "title": new_title,
                "payload": new_payload,
                "artifact": new_artifact,
                "updated_at": now_iso,
            }
        )

    updated = await container.storage.update_action_item(existing.id, _apply_update)
    if conflict_status:
        if new_storage_key != old_storage_key:
            await container.storage.delete_blob(new_storage_key)
        raise HTTPException(
            status_code=http_status.HTTP_409_CONFLICT,
            detail=(
                f"Action '{action_id}' has status '{conflict_status[0]}' and cannot be edited."
            ),
        )
    if updated is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Action '{action_id}' not found.",
        )

    if (
        old_storage_key
        and old_storage_key != new_storage_key
        and old_storage_key.startswith("actions/artifacts/")
    ):
        await container.storage.delete_blob(old_storage_key)

    await _refresh_companion_email_drafts(container.storage, updated, persona_dict)

    return ActionMutationResponse(
        action=updated,
        message=f"Updated draft '{updated.title}' and regenerated {new_artifact.filename}.",
    )


@router.post("/{action_id}/approve", response_model=ActionApproveResponse)
async def approve_action(
    action_id: str,
    container: ContainerDep,
) -> ActionApproveResponse:
    existing = await _get_action_or_404(container.storage, action_id)
    if existing.status == "dismissed":
        raise HTTPException(
            status_code=http_status.HTTP_409_CONFLICT,
            detail=f"Action '{action_id}' was dismissed and cannot be approved.",
        )
    if existing.status == "approved":
        workspace = await container.storage.get_persona_workspace(existing.persona_id)
        return ActionApproveResponse(
            action=existing,
            workspace=workspace,
            message=f"Action '{existing.title}' is already approved.",
        )

    persona = await _get_persona_or_404(container.storage, existing.persona_id)
    now_iso = utc_now_iso()
    claim_outcome: list[
        Literal["claimed", "already_approved", "dismissed", "conflict"]
    ] = []

    def _claim_approval(current: ActionItem) -> ActionItem:
        claim_outcome.clear()
        if current.status == "dismissed":
            claim_outcome.append("dismissed")
            return current
        if current.status == "approved":
            claim_outcome.append("already_approved")
            return current
        if current.status != "draft_ready":
            claim_outcome.append("conflict")
            return current
        claim_outcome.append("claimed")
        return current.model_copy(
            update={
                "status": "approved",
                "approved_at": current.approved_at or now_iso,
                "dismissed_at": None,
                "dismiss_reason": None,
                "updated_at": now_iso,
            }
        )

    claimed = await container.storage.update_action_item(existing.id, _claim_approval)
    if claimed is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Action '{action_id}' not found.",
        )

    outcome = claim_outcome[0] if claim_outcome else None
    if outcome == "dismissed" or claimed.status == "dismissed":
        raise HTTPException(
            status_code=http_status.HTTP_409_CONFLICT,
            detail=f"Action '{action_id}' was dismissed and cannot be approved.",
        )
    if outcome == "already_approved":
        workspace = await container.storage.get_persona_workspace(claimed.persona_id)
        return ActionApproveResponse(
            action=claimed,
            workspace=workspace,
            message=f"Action '{claimed.title}' is already approved.",
        )
    if outcome != "claimed":
        raise HTTPException(
            status_code=http_status.HTTP_409_CONFLICT,
            detail=(
                f"Action '{action_id}' has status '{claimed.status}' and cannot be approved."
            ),
        )

    email_attachments = (
        await _build_email_attachments_metadata(container.storage, claimed)
        if claimed.action_type == "email_draft"
        else []
    )

    committed_ref_box: list[str] = []

    def _commit_to_workspace(ws: PersonaWorkspace) -> PersonaWorkspace:
        committed_ref_box.clear()
        payload = claimed.payload

        if claimed.action_type == "email_draft":
            for mail in ws.outlook_emails:
                if mail.source_action_id == claimed.id:
                    committed_ref_box.append(mail.id)
                    return ws
            new_id = f"mail-act-{uuid.uuid4().hex[:10]}"
            new_email = SimulatedEmail(
                id=new_id,
                folder="sent",
                from_name=persona.name,
                from_email=persona.email,
                to=_extract_email_addresses(
                    payload.get("to")
                    or payload.get("recipients")
                    or payload.get("to_recipients")
                ),
                cc=_extract_email_addresses(
                    payload.get("cc") or payload.get("cc_recipients")
                ),
                subject=_first_str(payload, "subject", "title") or claimed.title,
                body=_extract_email_body(payload),
                received_at=now_iso,
                unread=False,
                attachments=email_attachments,
                source_action_id=claimed.id,
            )
            committed_ref_box.append(new_id)
            return ws.model_copy(
                update={
                    "outlook_emails": [*ws.outlook_emails, new_email],
                    "updated_at": now_iso,
                }
            )

        if claimed.action_type == "teams_message":
            for ch in ws.teams_channels:
                for msg in ch.messages:
                    if msg.source_action_id == claimed.id:
                        committed_ref_box.append(msg.id)
                        return ws
            new_id = f"tm-act-{uuid.uuid4().hex[:10]}"
            raw_body = _extract_teams_body(payload)
            mentions = [
                m.lstrip("@").strip()
                for m in _extract_str_list(
                    payload.get("mentions") or payload.get("at_mentions")
                )
                if m.lstrip("@").strip()
            ]
            new_msg = SimulatedTeamsMessage(
                id=new_id,
                author_name=persona.name,
                author_role=persona.role_title,
                posted_at=now_iso,
                headline=_first_str(payload, "headline", "title") or claimed.title,
                body_markdown=raw_body,
                mentions=mentions,
                source_action_id=claimed.id,
            )
            committed_ref_box.append(new_id)
            channels = list(ws.teams_channels)
            ch_idx = _find_matching_channel_index(channels, payload)
            if ch_idx >= 0:
                target_ch = channels[ch_idx]
                channels[ch_idx] = target_ch.model_copy(
                    update={"messages": [*target_ch.messages, new_msg]}
                )
            else:
                channels.append(
                    SimulatedTeamsChannel(
                        id="ch-general",
                        name="#general",
                        description="Team channel",
                        messages=[new_msg],
                    )
                )
            return ws.model_copy(
                update={"teams_channels": channels, "updated_at": now_iso}
            )

        if claimed.action_type == "calendar_invite":
            for ev in ws.calendar_events:
                if ev.source_action_id == claimed.id:
                    committed_ref_box.append(ev.id)
                    return ws
            new_id = f"cal-act-{uuid.uuid4().hex[:10]}"
            start_iso = (
                _first_str(payload, "start_iso", "start_at", "start_time", "start")
                or now_iso
            )
            end_iso = _first_str(
                payload, "end_iso", "end_at", "end_time", "end"
            ) or _compute_fallback_end_iso(start_iso, payload.get("duration_minutes"))
            agenda_items = _extract_str_list(
                payload.get("agenda")
                or payload.get("agenda_items")
                or payload.get("bullets")
            )
            new_event = SimulatedCalendarEvent(
                id=new_id,
                subject=_first_str(payload, "subject", "summary", "title")
                or claimed.title,
                start_iso=start_iso,
                end_iso=end_iso,
                organizer_name=persona.name,
                organizer_email=persona.email,
                attendees=_normalize_calendar_attendees(
                    payload.get("attendees") or payload.get("participants"),
                    ws.contacts,
                ),
                location=_first_str(payload, "location") or "Microsoft Teams",
                agenda=agenda_items,
                status="confirmed",
                source_action_id=claimed.id,
            )
            committed_ref_box.append(new_id)
            return ws.model_copy(
                update={
                    "calendar_events": [*ws.calendar_events, new_event],
                    "updated_at": now_iso,
                }
            )

        # pitch_deck | proposal_doc | sharepoint_brief -> SharePoint item
        for item in ws.sharepoint_items:
            if item.source_action_id == claimed.id:
                committed_ref_box.append(item.id)
                return ws
        new_id = f"sp-act-{uuid.uuid4().hex[:10]}"
        library_id, library_name = _resolve_sharepoint_library(ws, payload)
        default_ext = _DEFAULT_SHAREPOINT_EXTENSION.get(claimed.action_type, "docx")
        filename = (
            claimed.artifact.filename
            if claimed.artifact is not None and claimed.artifact.filename
            else sanitize_filename(claimed.title, default_ext)
        )
        default_category = _DEFAULT_SHAREPOINT_CATEGORY.get(
            claimed.action_type, "Advisory Document"
        )
        new_sp_item = SimulatedSharePointItem(
            id=new_id,
            library_id=library_id,
            library_name=library_name,
            item_type="page"
            if claimed.action_type == "sharepoint_brief"
            else "document",
            title=claimed.title,
            filename=filename,
            category=_first_str(payload, "category", "document_kind", "page_kind")
            or default_category,
            summary=_first_str(payload, "summary", "executive_summary", "subtitle")
            or claimed.rationale,
            updated_at=now_iso,
            author=persona.name,
            download_url=f"/api/actions/{claimed.id}/artifact",
            source_action_id=claimed.id,
        )
        committed_ref_box.append(new_id)
        return ws.model_copy(
            update={
                "sharepoint_items": [*ws.sharepoint_items, new_sp_item],
                "updated_at": now_iso,
            }
        )

    workspace = await container.storage.update_persona_workspace(
        claimed.persona_id,
        _commit_to_workspace,
    )
    committed_ref = committed_ref_box[0] if committed_ref_box else None

    updated = claimed
    if committed_ref and committed_ref != claimed.committed_workspace_ref:

        def _attach_workspace_ref(current: ActionItem) -> ActionItem:
            if current.status != "approved":
                return current
            return current.model_copy(
                update={
                    "committed_workspace_ref": committed_ref
                    or current.committed_workspace_ref,
                    "updated_at": now_iso,
                }
            )

        ref_updated = await container.storage.update_action_item(
            claimed.id,
            _attach_workspace_ref,
        )
        if ref_updated is None:
            raise HTTPException(
                status_code=http_status.HTTP_404_NOT_FOUND,
                detail=f"Action '{action_id}' not found.",
            )
        updated = ref_updated

    return ActionApproveResponse(
        action=updated,
        workspace=workspace,
        message=f"Approved '{updated.title}' and committed to {persona.name}'s M365 workspace.",
    )


@router.post("/{action_id}/dismiss", response_model=ActionMutationResponse)
async def dismiss_action(
    action_id: str,
    container: ContainerDep,
    payload: Annotated[ActionDismissPayload | None, Body()] = None,
) -> ActionMutationResponse:
    existing = await _get_action_or_404(container.storage, action_id)
    if existing.status == "approved":
        raise HTTPException(
            status_code=http_status.HTTP_409_CONFLICT,
            detail=f"Action '{action_id}' is already approved and cannot be dismissed.",
        )

    reason = payload.reason if payload is not None else None
    if existing.status == "dismissed":
        if reason is not None and reason != existing.dismiss_reason:
            now_iso = utc_now_iso()
            updated = await container.storage.update_action_item(
                existing.id,
                lambda current: current.model_copy(
                    update={"dismiss_reason": reason, "updated_at": now_iso}
                ),
            )
            if updated is not None:
                return ActionMutationResponse(
                    action=updated,
                    message=f"Action '{updated.title}' is dismissed.",
                )
        return ActionMutationResponse(
            action=existing,
            message=f"Action '{existing.title}' is already dismissed.",
        )

    now_iso = utc_now_iso()
    conflict_approved: list[bool] = []

    def _apply_dismiss(current: ActionItem) -> ActionItem:
        conflict_approved.clear()
        if current.status == "approved":
            conflict_approved.append(True)
            return current
        return current.model_copy(
            update={
                "status": "dismissed",
                "dismissed_at": current.dismissed_at or now_iso,
                "dismiss_reason": reason,
                "updated_at": now_iso,
            }
        )

    updated = await container.storage.update_action_item(existing.id, _apply_dismiss)
    if conflict_approved:
        raise HTTPException(
            status_code=http_status.HTTP_409_CONFLICT,
            detail=f"Action '{action_id}' is already approved and cannot be dismissed.",
        )
    if updated is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Action '{action_id}' not found.",
        )

    return ActionMutationResponse(
        action=updated,
        message=f"Dismissed draft '{updated.title}'.",
    )


@router.get("/{action_id}/artifact")
async def download_action_artifact(
    action_id: str,
    container: ContainerDep,
) -> Response:
    action = await _get_action_or_404(container.storage, action_id)
    if action.artifact is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Action '{action_id}' has no generated artifact.",
        )

    try:
        data = await container.storage.read_action_artifact_bytes(
            action.artifact.storage_key
        )
    except ValueError:
        data = None
    if data is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail=f"Artifact file for action '{action_id}' not found.",
        )

    base_mime = (action.artifact.content_type or "").split(";", 1)[0].strip().lower()
    media_type = _ALLOWED_ARTIFACT_MIME_TYPES.get(base_mime, "application/octet-stream")
    safe_filename = _sanitize_download_filename(action.artifact.filename)

    headers: dict[str, str] = {
        "Content-Disposition": f'attachment; filename="{safe_filename}"',
        "X-Content-Type-Options": "nosniff",
    }
    if base_mime == "text/html":
        headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; sandbox"
        )

    return Response(content=data, media_type=media_type, headers=headers)
