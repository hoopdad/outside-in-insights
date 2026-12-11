"""Sites & unreachable notifications router: Trusted Sites, Web IQ sync, and alert actions."""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException, status
from outside_in_agents.helpers.models import SiteRecord, UnreachableAlert
from pydantic import BaseModel, Field, field_validator

from ..deps import (
    AppContainer,
    ContainerDep,
    compute_domain_lists,
    compute_unreachable_alerts,
    utc_now_iso,
)
from ..security import UnsafeURLError, validate_public_url

router = APIRouter(tags=["sites"])


class WebIQSyncStatus(BaseModel):
    synced: bool
    mode: str
    knowledge_source: str
    allowed_domains: list[str]
    blocked_domains: list[str]
    last_synced_at: str | None
    detail: str


class SitesListResponse(BaseModel):
    trusted: list[SiteRecord]
    suggested: list[SiteRecord]
    excluded: list[SiteRecord]
    unreachable_alerts: list[UnreachableAlert]
    web_iq_sync_status: WebIQSyncStatus


class SiteCreatePayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    url: str = Field(..., min_length=1, max_length=2048)
    description: str = Field(default="", max_length=1000)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Site name must not be empty.")
        return cleaned

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        try:
            normalized_url, _domain = validate_public_url(value)
        except UnsafeURLError as exc:
            raise ValueError(str(exc)) from exc
        return normalized_url

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str) -> str:
        return value.strip()


class SiteDecisionPayload(BaseModel):
    action: Literal["include", "exclude"]
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class OptionalReasonPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class SiteMutationResponse(BaseModel):
    site: SiteRecord
    web_iq_synced: bool
    web_iq_detail: dict[str, Any]


class NotificationActionPayload(BaseModel):
    action: Literal["retry_now", "keep_paused", "exclude"]


class NotificationActionResponse(BaseModel):
    site: SiteRecord
    action: Literal["retry_now", "keep_paused", "exclude"]
    acknowledged: bool
    message: str
    web_iq_synced: bool
    web_iq_detail: dict[str, Any] | None = None
    unreachable_alerts: list[UnreachableAlert]


def _make_site_id(domain: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", domain.lower()).strip("-")[:40] or "site"
    return f"site-{slug}-{uuid.uuid4().hex[:6]}"


@router.get("/api/sites", response_model=SitesListResponse)
async def list_sites(
    container: ContainerDep,
) -> SitesListResponse:
    sites = await container.storage.list_sites()
    trusted = [s for s in sites if s.status == "trusted"]
    suggested = [s for s in sites if s.status == "suggested"]
    excluded = [s for s in sites if s.status == "excluded"]
    alerts = compute_unreachable_alerts(
        sites, container.settings.unreachable_pause_days
    )
    allowed, blocked = compute_domain_lists(sites)

    sync_state = dict(container.last_web_iq_sync)
    sync_state["allowed_domains"] = allowed
    sync_state["blocked_domains"] = blocked

    return SitesListResponse(
        trusted=trusted,
        suggested=suggested,
        excluded=excluded,
        unreachable_alerts=alerts,
        web_iq_sync_status=WebIQSyncStatus(**sync_state),
    )


@router.post(
    "/api/sites",
    response_model=SiteMutationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_site(
    payload: SiteCreatePayload,
    container: ContainerDep,
) -> SiteMutationResponse:
    normalized_url, domain = validate_public_url(payload.url)
    existing_sites = await container.storage.list_sites()
    matching = next(
        (s for s in existing_sites if s.domain.lower() == domain.lower()), None
    )

    if matching is not None:
        if matching.status == "trusted":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Domain '{domain}' is already registered in Trusted Sites.",
            )
        site = matching.model_copy(
            update={
                "name": payload.name,
                "url": normalized_url,
                "description": payload.description or matching.description,
                "status": "trusted",
                "in_web_iq": True,
                "paused": False,
                "consecutive_error_days": 0,
                "first_failed_at": None,
                "last_error": None,
                "notes": f"Included by owner on {utc_now_iso()}.",
            }
        )
    else:
        site = SiteRecord(
            id=_make_site_id(domain),
            name=payload.name,
            domain=domain,
            url=normalized_url,
            status="trusted",
            in_web_iq=True,
            description=payload.description,
            goal_relevance_score=80,
            ai_slop_risk="low",
            plagiarism_risk="low",
            notes=f"Manually added by owner on {utc_now_iso()}.",
        )

    saved = await container.storage.save_site(site)
    all_sites = await container.storage.list_sites()
    synced, detail = await container.sync_web_iq_for_sites(all_sites)
    return SiteMutationResponse(site=saved, web_iq_synced=synced, web_iq_detail=detail)


async def _apply_site_decision(
    site_id: str,
    action: Literal["include", "exclude"],
    reason: str | None,
    container: AppContainer,
) -> SiteMutationResponse:
    site = await container.storage.get_site(site_id)
    if site is None:
        raise HTTPException(status_code=404, detail=f"Site '{site_id}' not found.")

    timestamp = utc_now_iso()
    note_suffix = f" Reason: {reason}" if reason else ""

    if action == "include":
        updated = site.model_copy(
            update={
                "status": "trusted",
                "in_web_iq": True,
                "paused": False,
                "consecutive_error_days": 0,
                "first_failed_at": None,
                "last_error": None,
                "notes": f"Included in Trusted Sites on {timestamp}.{note_suffix}",
            }
        )
    else:
        updated = site.model_copy(
            update={
                "status": "excluded",
                "in_web_iq": False,
                "paused": False,
                "consecutive_error_days": 0,
                "first_failed_at": None,
                "notes": f"Excluded by owner on {timestamp}.{note_suffix}",
            }
        )

    saved = await container.storage.save_site(updated)
    all_sites = await container.storage.list_sites()
    synced, detail = await container.sync_web_iq_for_sites(all_sites)
    return SiteMutationResponse(site=saved, web_iq_synced=synced, web_iq_detail=detail)


@router.post("/api/sites/{site_id}/decision", response_model=SiteMutationResponse)
async def decide_site(
    site_id: str,
    payload: SiteDecisionPayload,
    container: ContainerDep,
) -> SiteMutationResponse:
    return await _apply_site_decision(
        site_id, payload.action, payload.reason, container
    )


@router.post("/api/sites/{site_id}/include", response_model=SiteMutationResponse)
async def include_site_alias(
    site_id: str,
    container: ContainerDep,
    payload: Annotated[OptionalReasonPayload | None, Body()] = None,
) -> SiteMutationResponse:
    return await _apply_site_decision(
        site_id, "include", payload.reason if payload else None, container
    )


@router.post("/api/sites/{site_id}/exclude", response_model=SiteMutationResponse)
async def exclude_site_alias(
    site_id: str,
    container: ContainerDep,
    payload: Annotated[OptionalReasonPayload | None, Body()] = None,
) -> SiteMutationResponse:
    return await _apply_site_decision(
        site_id, "exclude", payload.reason if payload else None, container
    )


@router.post(
    "/api/notifications/{site_id}/action", response_model=NotificationActionResponse
)
async def handle_notification_action(
    site_id: str,
    payload: NotificationActionPayload,
    container: ContainerDep,
) -> NotificationActionResponse:
    site = await container.storage.get_site(site_id)
    if site is None:
        raise HTTPException(status_code=404, detail=f"Site '{site_id}' not found.")

    now = utc_now_iso()
    web_iq_synced = False
    web_iq_detail: dict[str, Any] | None = None

    if payload.action == "retry_now":
        updated = site.model_copy(
            update={
                "consecutive_error_days": 0,
                "paused": False,
                "first_failed_at": None,
                "last_error": None,
                "last_attempted_at": now,
                "notes": f"Owner requested immediate retry on {now}; pause cleared.",
            }
        )
        saved = await container.storage.save_site(updated)
        message = f"Reset error counters and resumed crawling for '{saved.name}'."
    elif payload.action == "keep_paused":
        updated = site.model_copy(
            update={
                "paused": True,
                "notes": f"Owner acknowledged unreachable alert and kept '{site.name}' paused on {now}.",
            }
        )
        saved = await container.storage.save_site(updated)
        message = f"Kept '{saved.name}' paused and acknowledged the connectivity alert."
    else:
        updated = site.model_copy(
            update={
                "status": "excluded",
                "in_web_iq": False,
                "paused": False,
                "consecutive_error_days": 0,
                "first_failed_at": None,
                "notes": f"Excluded from Trusted Sites via unreachable alert on {now}.",
            }
        )
        saved = await container.storage.save_site(updated)
        all_sites = await container.storage.list_sites()
        web_iq_synced, web_iq_detail = await container.sync_web_iq_for_sites(all_sites)
        message = (
            f"Excluded '{saved.name}', removed it from Web IQ, and cleared the alert."
        )
        alerts = compute_unreachable_alerts(
            all_sites, container.settings.unreachable_pause_days
        )
        return NotificationActionResponse(
            site=saved,
            action=payload.action,
            acknowledged=True,
            message=message,
            web_iq_synced=web_iq_synced,
            web_iq_detail=web_iq_detail,
            unreachable_alerts=alerts,
        )

    all_sites = await container.storage.list_sites()
    alerts = compute_unreachable_alerts(
        all_sites, container.settings.unreachable_pause_days
    )
    return NotificationActionResponse(
        site=saved,
        action=payload.action,
        acknowledged=True,
        message=message,
        web_iq_synced=web_iq_synced,
        web_iq_detail=web_iq_detail,
        unreachable_alerts=alerts,
    )
