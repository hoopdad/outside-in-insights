"""Feedback router: single-turn feedback submission and feedback history."""

from __future__ import annotations

import logging
import uuid
from typing import Literal

from fastapi import APIRouter, Query
from outside_in_agents.helpers.models import FeedbackRecord, FeedbackRequest
from pydantic import BaseModel, Field, field_validator

from ..deps import ContainerDep, utc_now_iso

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


class FeedbackSubmitPayload(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    target_type: Literal["article", "site", "adhoc"] = "adhoc"
    target_id: str | None = Field(default=None, max_length=200)
    target_label: str | None = Field(default=None, max_length=300)

    @field_validator("message")
    @classmethod
    def _validate_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Feedback message must not be empty.")
        if len(cleaned) > 2000:
            raise ValueError("Feedback message must be 2000 characters or fewer.")
        return cleaned

    @field_validator("target_id", "target_label")
    @classmethod
    def _clean_optional_str(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class FeedbackHistoryResponse(BaseModel):
    items: list[FeedbackRecord]
    total: int


@router.post("", response_model=FeedbackRecord)
async def submit_feedback(
    payload: FeedbackSubmitPayload,
    container: ContainerDep,
) -> FeedbackRecord:
    """Process a single-turn feedback submission through the Feedback Provider Workflow.

    Always returns HTTP 200 with a structured ``FeedbackRecord`` whether feedback is
    included or gracefully rejected (conflict, redundancy, goal deviation, or runtime error).
    Invalid inputs are rejected with HTTP 422.
    """
    feedback_req = FeedbackRequest(
        message=payload.message,
        target_type=payload.target_type,
        target_id=payload.target_id,
        target_label=payload.target_label,
    )
    try:
        record, _run = await container.dispatcher.run_feedback_provider(feedback_req)
        return record
    except Exception as exc:  # noqa: BLE001 — single-turn contract returns structured 200 record
        logger.warning("Feedback workflow execution failed (%s)", type(exc).__name__)
        fallback = FeedbackRecord(
            id=f"fb-{uuid.uuid4().hex[:12]}",
            message=feedback_req.message,
            target_type=feedback_req.target_type,
            target_id=feedback_req.target_id,
            target_label=feedback_req.target_label,
            included=False,
            status="error",
            routed_agents=[],
            assessment_paragraph=(
                "The Feedback Provider encountered an unexpected error while evaluating this "
                "message, so no agent instructions were changed. Existing addendum rules remain "
                "intact and you may resubmit your feedback shortly."
            ),
            addendum_summary=None,
            error_message="Feedback processing could not be completed at this time.",
            evaluation=None,
            created_at=utc_now_iso(),
        )
        try:
            await container.storage.save_feedback(fallback)
        except Exception:  # noqa: BLE001 — fallback persistence is best-effort
            logger.warning("Failed to persist fallback feedback record.")
        return fallback


@router.get("", response_model=FeedbackHistoryResponse)
async def list_feedback(
    container: ContainerDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> FeedbackHistoryResponse:
    records = await container.storage.list_feedback(limit=limit)
    return FeedbackHistoryResponse(items=records, total=len(records))
