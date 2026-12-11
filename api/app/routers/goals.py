"""Goals & Addendums router: owner goals configuration and per-agent live addendums."""

from __future__ import annotations

import re

from fastapi import APIRouter, Query
from outside_in_agents.helpers.models import AddendumRule, GoalConfig
from pydantic import BaseModel, Field, field_validator

from ..deps import CANONICAL_WORKFLOWS, ContainerDep, utc_now_iso

router = APIRouter(tags=["goals"])

_LANGUAGE_CODE_RE = re.compile(r"^[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*$")


class GoalsUpdatePayload(BaseModel):
    owner_name: str | None = Field(default=None, max_length=200)
    industry_focus: str | None = Field(default=None, max_length=200)
    goals: list[str]
    language: str = Field(..., min_length=2, max_length=20)

    @field_validator("owner_name", "industry_focus")
    @classmethod
    def _clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank when provided.")
        return cleaned

    @field_validator("goals")
    @classmethod
    def _validate_goals(cls, value: list[str]) -> list[str]:
        cleaned = [
            item.strip() for item in value if isinstance(item, str) and item.strip()
        ]
        if not cleaned:
            raise ValueError("At least one non-empty goal is required.")
        if len(cleaned) > 50:
            raise ValueError("No more than 50 goals may be configured.")
        for item in cleaned:
            if len(item) > 500:
                raise ValueError("Each goal must be 500 characters or fewer.")
        return cleaned

    @field_validator("language")
    @classmethod
    def _validate_language(cls, value: str) -> str:
        cleaned = value.strip()
        if not _LANGUAGE_CODE_RE.fullmatch(cleaned):
            raise ValueError(
                "Language must be a valid ISO-639 / BCP-47 language code (e.g., 'en', 'en-US')."
            )
        parts = cleaned.split("-")
        normalized = [parts[0].lower()] + [
            p.upper() if len(p) == 2 else p for p in parts[1:]
        ]
        return "-".join(normalized)


class AddendumsResponse(BaseModel):
    agents: dict[str, list[AddendumRule]]


@router.get("/api/goals", response_model=GoalConfig)
async def get_goals(
    container: ContainerDep,
) -> GoalConfig:
    return await container.storage.get_goals()


@router.put("/api/goals", response_model=GoalConfig)
async def update_goals(
    payload: GoalsUpdatePayload,
    container: ContainerDep,
) -> GoalConfig:
    current = await container.storage.get_goals()
    updated = GoalConfig(
        owner_name=payload.owner_name
        if payload.owner_name is not None
        else current.owner_name,
        industry_focus=payload.industry_focus
        if payload.industry_focus is not None
        else current.industry_focus,
        goals=payload.goals,
        language=payload.language,
        updated_at=utc_now_iso(),
    )
    return await container.storage.save_goals(updated)


@router.get("/api/addendums", response_model=AddendumsResponse)
async def get_addendums(
    container: ContainerDep,
    active_only: bool = Query(default=False),
) -> AddendumsResponse:
    raw = await container.storage.get_all_addendums()

    def _select(rules: list[AddendumRule]) -> list[AddendumRule]:
        return [r for r in rules if r.active] if active_only else list(rules)

    agents: dict[str, list[AddendumRule]] = {
        name: _select(raw.get(name, [])) for name in CANONICAL_WORKFLOWS
    }
    for extra_key, extra_rules in raw.items():
        if extra_key not in agents:
            agents[extra_key] = _select(extra_rules)
    return AddendumsResponse(agents=agents)
