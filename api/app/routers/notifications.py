"""Notifications, eval-trend visibility, and quarantined crawl/development requeue router."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from outside_in_agents.helpers.eval_trends import build_agent_trend_summaries
from outside_in_agents.helpers.models import (
    AddendumRule,
    AgentEvalTrendSummary,
    CrawlItem,
    Development,
    UserNotification,
)
from pydantic import BaseModel

from ..deps import ContainerDep

router = APIRouter(tags=["notifications"])


class NotificationsListResponse(BaseModel):
    notifications: list[UserNotification]
    unacknowledged_count: int
    eval_trends: list[AgentEvalTrendSummary]


class RevertNotificationResponse(BaseModel):
    notification: UserNotification
    reverted_rule: AddendumRule | None


class DevelopmentRequeueResponse(BaseModel):
    development: Development
    message: str


@router.get("/api/notifications", response_model=NotificationsListResponse)
async def list_notifications(
    container: ContainerDep,
    include_acknowledged: bool = Query(default=False),
) -> NotificationsListResponse:
    notifications = await container.storage.list_notifications(
        include_acknowledged=include_acknowledged
    )
    unacknowledged_count = (
        sum(1 for item in notifications if not item.acknowledged)
        if include_acknowledged
        else len(notifications)
    )
    eval_trends = await build_agent_trend_summaries(
        container.storage, container.settings
    )
    return NotificationsListResponse(
        notifications=notifications,
        unacknowledged_count=unacknowledged_count,
        eval_trends=eval_trends,
    )


@router.post(
    "/api/notifications/{notification_id}/acknowledge",
    response_model=UserNotification,
)
async def acknowledge_notification(
    notification_id: str,
    container: ContainerDep,
) -> UserNotification:
    updated = await container.storage.acknowledge_notification(notification_id)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification '{notification_id}' not found.",
        )
    return updated


@router.post(
    "/api/notifications/{notification_id}/revert",
    response_model=RevertNotificationResponse,
)
async def revert_instruction_notification(
    notification_id: str,
    container: ContainerDep,
) -> RevertNotificationResponse:
    all_notifications = await container.storage.list_notifications(
        include_acknowledged=True
    )
    existing = next(
        (item for item in all_notifications if item.id == notification_id), None
    )
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification '{notification_id}' not found.",
        )
    if existing.kind != "instruction_updated" or not existing.addendum_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Only 'instruction_updated' notifications with an associated "
                "addendum_id can be reverted."
            ),
        )

    (
        updated_notif,
        reverted_rule,
    ) = await container.storage.revert_instruction_notification(notification_id)
    if updated_notif is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Notification '{notification_id}' not found.",
        )
    return RevertNotificationResponse(
        notification=updated_notif,
        reverted_rule=reverted_rule,
    )


@router.post("/api/crawls/{item_id}/requeue", response_model=CrawlItem)
async def requeue_crawl_item(
    item_id: str,
    container: ContainerDep,
) -> CrawlItem:
    items = await container.storage.list_crawl_items()
    existing = next((item for item in items if item.id == item_id), None)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Crawl item '{item_id}' not found.",
        )

    requeued = existing.model_copy(
        update={
            "quarantined": False,
            "quarantine_reason": None,
            "processing_attempts": 0,
            "next_retry_at": None,
            "last_error": None,
        }
    )
    return await container.storage.save_crawl_item(requeued)


@router.post(
    "/api/developments/{development_id}/requeue",
    response_model=DevelopmentRequeueResponse,
)
async def requeue_development(
    development_id: str,
    container: ContainerDep,
) -> DevelopmentRequeueResponse:
    requeued = await container.storage.requeue_development(development_id)
    if requeued is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Development '{development_id}' not found.",
        )

    unacknowledged = await container.storage.list_notifications(
        include_acknowledged=False
    )
    for notif in unacknowledged:
        if notif.kind != "development_quarantined":
            continue
        details_dev_id = (
            notif.details.get("development_id")
            if isinstance(notif.details, dict)
            else None
        )
        if notif.development_id == development_id or details_dev_id == development_id:
            await container.storage.acknowledge_notification(notif.id)

    return DevelopmentRequeueResponse(
        development=requeued,
        message="Development requeued for drafting.",
    )
