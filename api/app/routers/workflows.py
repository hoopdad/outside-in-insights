"""Workflows router: trigger MAF / Foundry Hosted Agent workflows and inspect run history."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Body, HTTPException, Query
from outside_in_agents.helpers.models import FeedbackRequest, PersonaId, WorkflowRun
from pydantic import BaseModel, Field

from ..deps import CANONICAL_WORKFLOWS, ContainerDep

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


class WorkflowRunPayload(BaseModel):
    site_ids: list[str] | None = None
    facets: list[str] | None = None
    force: bool = False
    max_items: int | None = Field(default=None, ge=1, le=50)
    persona_id: PersonaId | Literal["all"] | None = None
    source_type: Literal["article", "weekly_trend"] | None = None
    source_id: str | None = Field(default=None, max_length=200)
    message: str | None = Field(default=None, max_length=2000)
    target_type: Literal["article", "site", "adhoc", "action"] = "adhoc"
    target_id: str | None = Field(default=None, max_length=200)
    target_label: str | None = Field(default=None, max_length=300)


WorkflowRunRequest = WorkflowRunPayload


class WorkflowRunsListResponse(BaseModel):
    items: list[WorkflowRun]
    total: int


@router.post("/{workflow_name}/run", response_model=WorkflowRun)
async def run_workflow(
    workflow_name: str,
    container: ContainerDep,
    payload: Annotated[WorkflowRunPayload | None, Body()] = None,
) -> WorkflowRun:
    if workflow_name not in CANONICAL_WORKFLOWS:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown workflow '{workflow_name}'. Valid workflows: {', '.join(CANONICAL_WORKFLOWS)}.",
        )

    feedback_req: FeedbackRequest | None = None
    site_ids: list[str] | None = payload.site_ids if payload else None
    facets: list[str] | None = (
        [f.strip() for f in payload.facets if isinstance(f, str) and f.strip()]
        if payload and payload.facets is not None
        else None
    )
    force: bool = bool(payload.force) if payload else False
    max_items: int | None = payload.max_items if payload else None
    persona_id: PersonaId | None = (
        None
        if not payload or payload.persona_id is None or payload.persona_id == "all"
        else payload.persona_id
    )
    source_type: Literal["article", "weekly_trend"] | None = (
        payload.source_type if payload else None
    )
    source_id: str | None = (
        payload.source_id.strip()
        if payload and payload.source_id and payload.source_id.strip()
        else None
    )

    if workflow_name == "feedback_provider":
        raw_message = (payload.message or "").strip() if payload else ""
        if not raw_message:
            raise HTTPException(
                status_code=422,
                detail="Running 'feedback_provider' requires a non-empty 'message' field in the request body.",
            )
        feedback_req = FeedbackRequest(
            message=raw_message,
            target_type=payload.target_type if payload else "adhoc",
            target_id=payload.target_id if payload else None,
            target_label=payload.target_label if payload else None,
        )

    return await container.run_workflow(
        workflow_name,
        site_ids=site_ids,
        facets=facets,
        force=force,
        feedback_request=feedback_req,
        max_items=max_items,
        persona_id=persona_id,
        source_type=source_type,
        source_id=source_id,
    )


@router.get("/runs", response_model=WorkflowRunsListResponse)
async def list_workflow_runs(
    container: ContainerDep,
    limit: int = Query(default=30, ge=1, le=200),
) -> WorkflowRunsListResponse:
    runs = await container.storage.list_workflow_runs(limit=limit)
    return WorkflowRunsListResponse(items=runs, total=len(runs))
