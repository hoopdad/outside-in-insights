"""Sites & unreachable notifications router: Trusted Sites, Foundry web_search allowed_domains, and alert actions."""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException, status
from outside_in_agents.helpers.citation_validator import normalize_domain_name
from outside_in_agents.helpers.models import SiteRecord, UnreachableAlert
from pydantic import BaseModel, Field, field_validator

from ..deps import (
    AppContainer,
    ContainerDep,
    build_allowed_domains_status,
    compute_domain_lists,
    compute_unreachable_alerts,
    utc_now,
    utc_now_iso,
)
from ..security import UnsafeURLError, validate_public_url

router = APIRouter(tags=["sites"])


class WebIQSyncStatus(BaseModel):
    synced: bool = True
    mode: str = "allowed_domains"
    active_domains_count: int = 0
    active_domains: list[str] = Field(default_factory=list)
    allowed_domains: list[str] = Field(default_factory=list)
    excluded_domains_count: int = 0
    blocked_domains: list[str] = Field(default_factory=list)
    last_synced_at: str | None = None
    message: str = "Trusted sites updated for Foundry web_search allowed_domains."
    detail: str = "Trusted sites updated for Foundry web_search allowed_domains."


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
    web_iq_sync_status: WebIQSyncStatus


class SiteTrustLinksPayload(BaseModel):
    trust_linked_sites: bool


class SiteTrustLinksResponse(BaseModel):
    site: SiteRecord
    auto_trusted_children: list[SiteRecord]
    web_iq_synced: bool
    web_iq_sync_status: WebIQSyncStatus
    message: str
    capped_count: int = 0
    max_linked_sites_per_parent: int | None = None


class NotificationActionPayload(BaseModel):
    action: Literal["retry_now", "retry", "keep_paused", "exclude"]


class NotificationActionResponse(BaseModel):
    site: SiteRecord
    action: Literal["retry_now", "retry", "keep_paused", "exclude"]
    acknowledged: bool
    message: str
    web_iq_synced: bool
    web_iq_detail: dict[str, Any] | None = None
    web_iq_sync_status: WebIQSyncStatus
    unreachable_alerts: list[UnreachableAlert]


def _make_site_id(domain: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", domain.lower()).strip("-")[:40] or "site"
    return f"site-{slug}-{uuid.uuid4().hex[:6]}"


def _current_sync_status(
    container: AppContainer, sites: list[SiteRecord]
) -> WebIQSyncStatus:
    allowed, excluded = compute_domain_lists(sites)
    last_state = dict(container.last_allowed_domains_sync)
    message = str(
        last_state.get("message")
        or last_state.get("detail")
        or "Trusted sites loaded for Foundry web_search allowed_domains."
    )
    payload = build_allowed_domains_status(
        allowed,
        excluded,
        last_synced_at=last_state.get("last_synced_at"),
        message=message,
    )
    return WebIQSyncStatus(**payload)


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
    sync_status = _current_sync_status(container, sites)

    return SitesListResponse(
        trusted=trusted,
        suggested=suggested,
        excluded=excluded,
        unreachable_alerts=alerts,
        web_iq_sync_status=sync_status,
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
    norm_domain = normalize_domain_name(domain)
    existing_sites = await container.storage.list_sites()
    matching = next(
        (
            s
            for s in existing_sites
            if normalize_domain_name(s.domain or s.url) == norm_domain
        ),
        None,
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
                "alert_acknowledged": False,
                "alert_acknowledged_at": None,
                "consecutive_error_days": 0,
                "first_failed_at": None,
                "last_error": None,
                "notes": (
                    f"Included in Foundry web_search allowed_domains by owner on {utc_now_iso()}."
                ),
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
            notes=(
                f"Manually added to Foundry web_search allowed_domains by owner on {utc_now_iso()}."
            ),
        )

    saved = await container.storage.save_site(site)
    all_sites = await container.storage.list_sites()
    synced, detail = await container.sync_web_iq_for_sites(all_sites)
    return SiteMutationResponse(
        site=saved,
        web_iq_synced=synced,
        web_iq_detail=detail,
        web_iq_sync_status=WebIQSyncStatus(**detail),
    )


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
                "alert_acknowledged": False,
                "alert_acknowledged_at": None,
                "consecutive_error_days": 0,
                "first_failed_at": None,
                "last_error": None,
                "notes": (
                    f"Included in Foundry web_search allowed_domains on {timestamp}.{note_suffix}"
                ),
            }
        )
    else:
        updated = site.model_copy(
            update={
                "status": "excluded",
                "in_web_iq": False,
                "paused": False,
                "alert_acknowledged": False,
                "alert_acknowledged_at": None,
                "consecutive_error_days": 0,
                "first_failed_at": None,
                "notes": (
                    f"Excluded from Foundry web_search allowed_domains by owner on {timestamp}.{note_suffix}"
                ),
            }
        )

    saved = await container.storage.save_site(updated)
    all_sites = await container.storage.list_sites()
    synced, detail = await container.sync_web_iq_for_sites(all_sites)
    return SiteMutationResponse(
        site=saved,
        web_iq_synced=synced,
        web_iq_detail=detail,
        web_iq_sync_status=WebIQSyncStatus(**detail),
    )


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


@router.patch("/api/sites/{site_id}/trust-links", response_model=SiteTrustLinksResponse)
async def update_site_trust_links(
    site_id: str,
    payload: SiteTrustLinksPayload,
    container: ContainerDep,
) -> SiteTrustLinksResponse:
    """Toggle `trust_linked_sites` and promote valid linked public HTTPS sites into Foundry web_search allowed_domains."""
    site = await container.storage.get_site(site_id)
    if site is None:
        raise HTTPException(status_code=404, detail=f"Site '{site_id}' not found.")

    max_depth = container.settings.max_trust_propagation_depth
    if payload.trust_linked_sites and site.trust_depth >= max_depth:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cannot enable 'Trust sites linked by this site' on '{site.name}' "
                f"(trust_depth={site.trust_depth}): trust propagation is bounded to "
                f"depth {max_depth} to prevent runaway reinforcing loops."
            ),
        )

    timestamp = utc_now_iso()
    updated_parent = site.model_copy(
        update={
            "trust_linked_sites": payload.trust_linked_sites,
            "notes": (
                f"Enabled 'Trust sites linked by this site' on {timestamp}."
                if payload.trust_linked_sites
                else f"Disabled 'Trust sites linked by this site' on {timestamp}."
            ),
        }
    )
    saved_parent = await container.storage.save_site(updated_parent)

    auto_trusted_children: list[SiteRecord] = []
    web_iq_synced = False
    cap = container.settings.max_linked_sites_per_parent
    capped_count = 0

    if payload.trust_linked_sites and saved_parent.status == "trusted":
        all_sites = await container.storage.list_sites()
        parent_crawls = await container.storage.list_crawl_items(
            site_id=saved_parent.id
        )

        # Count sites already promoted via this parent so total promotions stay within cap.
        existing_promoted_count = sum(
            1
            for existing in all_sites
            if existing.status == "trusted"
            and existing.trusted_via_parent_site_id == saved_parent.id
        )
        remaining_slots = max(0, cap - existing_promoted_count)
        child_depth = saved_parent.trust_depth + 1

        # Collect public HTTPS outbound links tracked from this parent site's crawled pages.
        outbound_by_domain: dict[str, str] = {}
        for item in parent_crawls:
            for link in item.outbound_links:
                try:
                    norm_url, norm_domain = validate_public_url(link)
                except UnsafeURLError:
                    continue
                if not norm_url.startswith("https://"):
                    continue
                if norm_domain not in outbound_by_domain:
                    outbound_by_domain[norm_domain] = norm_url

        parent_domain_bare = saved_parent.domain.lower().removeprefix("www.")
        known_trusted_or_excluded: set[str] = {parent_domain_bare}
        for existing in all_sites:
            if existing.status in {"trusted", "excluded"}:
                known_trusted_or_excluded.add(
                    existing.domain.lower().removeprefix("www.")
                )

        promoted_domains: set[str] = set()
        capped_domains: set[str] = set()

        # 1. Promote matching existing "suggested" sites discovered from this parent.
        for candidate in all_sites:
            if candidate.status != "suggested":
                continue
            cand_bare = candidate.domain.lower().removeprefix("www.")
            if (
                cand_bare in known_trusted_or_excluded
                or cand_bare in promoted_domains
                or cand_bare in capped_domains
            ):
                continue

            matches_parent = (
                candidate.discovered_from_site_id == saved_parent.id
                or (
                    candidate.discovered_from is not None
                    and candidate.discovered_from.strip().lower()
                    == saved_parent.name.strip().lower()
                )
                or cand_bare in outbound_by_domain
            )
            if not matches_parent:
                continue
            if candidate.ai_slop_risk == "high" or candidate.plagiarism_risk == "high":
                continue

            try:
                norm_url, _norm_dom = validate_public_url(candidate.url)
            except UnsafeURLError:
                continue
            if not norm_url.startswith("https://"):
                continue

            if len(auto_trusted_children) >= remaining_slots:
                capped_domains.add(cand_bare)
                capped_count += 1
                continue

            promoted = candidate.model_copy(
                update={
                    "status": "trusted",
                    "in_web_iq": True,
                    "health_status": "healthy",
                    "paused": False,
                    "alert_acknowledged": False,
                    "alert_acknowledged_at": None,
                    "consecutive_error_days": 0,
                    "first_failed_at": None,
                    "last_error": None,
                    "trust_linked_sites": False,
                    "trust_depth": child_depth,
                    "auto_approved": True,
                    "auto_approval_rule": "linked_from_trusted_parent",
                    "auto_approval_reason": (
                        f"Auto-approved because trusted parent '{saved_parent.name}' "
                        "has 'Trust sites linked by this site' enabled."
                    ),
                    "trusted_via_parent_site_id": saved_parent.id,
                    "trusted_via_parent_name": saved_parent.name,
                    "notes": f"Auto-trusted via parent '{saved_parent.name}' on {timestamp}.",
                }
            )
            saved_child = await container.storage.save_site(promoted)
            auto_trusted_children.append(saved_child)
            promoted_domains.add(cand_bare)

        # 2. Promote any remaining valid public HTTPS outbound links tracked on this parent's crawls.
        for out_domain, out_url in outbound_by_domain.items():
            if (
                out_domain in known_trusted_or_excluded
                or out_domain in promoted_domains
                or out_domain in capped_domains
            ):
                continue
            if len(auto_trusted_children) >= remaining_slots:
                capped_domains.add(out_domain)
                capped_count += 1
                continue
            new_child = SiteRecord(
                id=_make_site_id(out_domain),
                name=out_domain,
                domain=out_domain,
                url=out_url,
                status="trusted",
                in_web_iq=True,
                health_status="healthy",
                description=(
                    f"Auto-trusted outbound domain linked from {saved_parent.name}."
                ),
                goal_relevance_score=80,
                ai_slop_risk="low",
                plagiarism_risk="low",
                discovered_from=saved_parent.name,
                discovered_from_site_id=saved_parent.id,
                trust_linked_sites=False,
                trust_depth=child_depth,
                auto_approved=True,
                auto_approval_rule="linked_from_trusted_parent",
                auto_approval_reason=(
                    f"Auto-approved because trusted parent '{saved_parent.name}' "
                    "has 'Trust sites linked by this site' enabled."
                ),
                trusted_via_parent_site_id=saved_parent.id,
                trusted_via_parent_name=saved_parent.name,
                notes=f"Auto-trusted from outbound link on '{saved_parent.name}' on {timestamp}.",
            )
            saved_child = await container.storage.save_site(new_child)
            auto_trusted_children.append(saved_child)
            promoted_domains.add(out_domain)

        sync_detail: dict[str, Any] | None = None
        if auto_trusted_children:
            refreshed_sites = await container.storage.list_sites()
            web_iq_synced, sync_detail = await container.sync_web_iq_for_sites(
                refreshed_sites
            )
    else:
        sync_detail = None

    if sync_detail is not None:
        sync_status = WebIQSyncStatus(**sync_detail)
    else:
        sync_status = _current_sync_status(
            container, await container.storage.list_sites()
        )

    if payload.trust_linked_sites:
        if auto_trusted_children and capped_count > 0:
            message = (
                f"Enabled 'Trust sites linked by this site' for '{saved_parent.name}', "
                f"auto-trusted {len(auto_trusted_children)} linked site(s) into Foundry "
                f"web_search allowed_domains, and skipped {capped_count} additional "
                f"domain(s) due to the per-parent cap of {cap}."
            )
        elif auto_trusted_children:
            message = (
                f"Enabled 'Trust sites linked by this site' for '{saved_parent.name}', "
                f"auto-trusted {len(auto_trusted_children)} linked site(s), and updated "
                "Foundry web_search allowed_domains."
            )
        elif capped_count > 0:
            message = (
                f"Enabled 'Trust sites linked by this site' for '{saved_parent.name}', "
                f"but skipped {capped_count} linked domain(s) because the per-parent cap of {cap} "
                "linked sites is already reached."
            )
        else:
            message = (
                f"Enabled 'Trust sites linked by this site' for '{saved_parent.name}'. "
                "Future public HTTPS links discovered from this site will be auto-approved "
                "into Foundry web_search allowed_domains."
            )
    else:
        message = (
            f"Disabled 'Trust sites linked by this site' for '{saved_parent.name}'."
        )

    return SiteTrustLinksResponse(
        site=saved_parent,
        auto_trusted_children=auto_trusted_children,
        web_iq_synced=web_iq_synced,
        web_iq_sync_status=sync_status,
        message=message,
        capped_count=capped_count,
        max_linked_sites_per_parent=cap,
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

    now_dt = utc_now()
    now = utc_now_iso()
    web_iq_synced = False
    web_iq_detail: dict[str, Any] | None = None

    if payload.action in {"retry_now", "retry"}:
        updated = site.model_copy(
            update={
                "consecutive_error_days": 0,
                "paused": False,
                "alert_acknowledged": False,
                "alert_acknowledged_at": None,
                "health_status": "healthy",
                "first_failed_at": None,
                "last_error": None,
                "last_attempted_at": now,
                "notes": f"Owner requested immediate retry on {now}; pause cleared.",
            }
        )
        saved = await container.storage.save_site(updated)
        message = f"Reset error counters and resumed Foundry web_search sweeps for '{saved.name}'."
    elif payload.action == "keep_paused":
        updated = site.model_copy(
            update={
                "paused": True,
                "alert_acknowledged": True,
                "alert_acknowledged_at": now_dt,
                "health_status": "paused",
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
                "alert_acknowledged": False,
                "alert_acknowledged_at": None,
                "consecutive_error_days": 0,
                "first_failed_at": None,
                "notes": (
                    f"Excluded from Foundry web_search allowed_domains via unreachable alert on {now}."
                ),
            }
        )
        saved = await container.storage.save_site(updated)
        all_sites = await container.storage.list_sites()
        web_iq_synced, web_iq_detail = await container.sync_web_iq_for_sites(all_sites)
        message = (
            f"Excluded '{saved.name}', removed it from Foundry web_search "
            "allowed_domains, and cleared the alert."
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
            web_iq_sync_status=WebIQSyncStatus(**web_iq_detail),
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
        web_iq_sync_status=_current_sync_status(container, all_sites),
        unreachable_alerts=alerts,
    )
