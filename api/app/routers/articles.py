"""Articles & developments router: Today's News feed, blog pagination, search, top story, and detail views."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from outside_in_agents.helpers.models import (
    Development,
    DevelopmentStatus,
    ResearchArticle,
    UnreachableAlert,
)
from pydantic import BaseModel

from ..deps import ContainerDep, compute_unreachable_alerts

router = APIRouter(prefix="/api/articles", tags=["articles"])
developments_router = APIRouter(prefix="/api/developments", tags=["developments"])


class ArticlesListResponse(BaseModel):
    items: list[ResearchArticle]
    top_story: ResearchArticle | None
    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_next: bool
    has_prev: bool
    search: str
    unreachable_alerts: list[UnreachableAlert]


class DevelopmentsListResponse(BaseModel):
    items: list[Development]
    total: int


def _published_sort_key(article: ResearchArticle) -> tuple[float, str]:
    raw = (article.published_at or "").strip()
    if raw:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return (dt.timestamp(), article.id)
        except ValueError:
            pass
    return (0.0, raw or article.id)


def _matches_search(article: ResearchArticle, query_lower: str) -> bool:
    if not query_lower:
        return True
    if query_lower in (article.title or "").lower():
        return True
    if query_lower in (article.two_sentences or "").lower():
        return True
    if query_lower in (article.two_paragraphs or "").lower():
        return True
    if query_lower in (article.story_parent_title or "").lower():
        return True
    return any(query_lower in (topic or "").lower() for topic in article.topics)


def _select_top_story(articles: list[ResearchArticle]) -> ResearchArticle | None:
    if not articles:
        return None
    return max(
        articles,
        key=lambda a: (
            1 if a.is_top_story_of_day else 0,
            float(a.importance_score),
            _published_sort_key(a)[0],
        ),
    )


@router.get("", response_model=ArticlesListResponse)
async def list_articles(
    container: ContainerDep,
    page: int = Query(default=1, ge=1, description="1-based page number"),
    page_size: int = Query(default=5, ge=1, le=50, description="Items per page"),
    search: str = Query(
        default="", max_length=200, description="Case-insensitive filter"
    ),
) -> ArticlesListResponse:
    articles = await container.storage.list_articles()
    sites = await container.storage.list_sites()

    ordered = sorted(articles, key=_published_sort_key, reverse=True)
    cleaned_search = search.strip()
    query_lower = cleaned_search.lower()
    filtered = [a for a in ordered if _matches_search(a, query_lower)]

    top_story = _select_top_story(filtered)

    total_items = len(filtered)
    total_pages = math.ceil(total_items / page_size) if total_items > 0 else 0
    start = (page - 1) * page_size
    page_items = filtered[start : start + page_size]

    alerts = compute_unreachable_alerts(
        sites, container.settings.unreachable_pause_days
    )

    return ArticlesListResponse(
        items=page_items,
        top_story=top_story,
        page=page,
        page_size=page_size,
        total_items=total_items,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_prev=page > 1 and total_items > 0,
        search=cleaned_search,
        unreachable_alerts=alerts,
    )


@router.get("/{article_id}", response_model=ResearchArticle)
async def get_article(
    article_id: str,
    container: ContainerDep,
) -> ResearchArticle:
    article = await container.storage.get_article(article_id)
    if article is None:
        raise HTTPException(
            status_code=404, detail=f"Article '{article_id}' not found."
        )
    return article


@developments_router.get("", response_model=DevelopmentsListResponse)
async def list_developments(
    container: ContainerDep,
    status: Annotated[
        DevelopmentStatus | None,
        Query(description="Optional filter by development status"),
    ] = None,
    limit: Annotated[
        int | None,
        Query(
            ge=1,
            le=200,
            description="Optional maximum number of developments to return",
        ),
    ] = None,
) -> DevelopmentsListResponse:
    items = await container.storage.list_developments(status=status, limit=limit)
    return DevelopmentsListResponse(items=items, total=len(items))


@developments_router.get("/{development_id}", response_model=Development)
async def get_development(
    development_id: str,
    container: ContainerDep,
) -> Development:
    development = await container.storage.get_development(development_id)
    if development is None:
        raise HTTPException(
            status_code=404,
            detail=f"Development '{development_id}' not found.",
        )
    return development
