"""Podcasts router: Weekly Podcast listing, weekly Top-7 Stock state, and HTTP Range MP3 streaming."""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from outside_in_agents.helpers.foundry_tts import peek_next_voice
from outside_in_agents.helpers.models import (
    PodcastEpisode,
    TopStoryStock,
    VoiceProfile,
)
from outside_in_agents.helpers.podcast_stock import select_weekly_top_developments
from pydantic import BaseModel

from ..deps import ContainerDep

router = APIRouter(prefix="/api/podcasts", tags=["podcasts"])

PODCAST_RETENTION_LIMIT = 4
_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


class PodcastsResponse(BaseModel):
    episodes: list[PodcastEpisode]
    stock: TopStoryStock
    top_story_stock: TopStoryStock
    next_voice: VoiceProfile
    last_listener_name: str
    current_listener: str
    selection_mode: str = "weekly_rerank"
    retention_limit: int = PODCAST_RETENTION_LIMIT


def _parse_single_byte_range(
    range_header: str, total_size: int
) -> tuple[int, int] | None:
    """Parse an RFC 9110 single HTTP byte range header against `total_size`, or return None if invalid."""
    cleaned = (range_header or "").strip()
    if "," in cleaned:
        return None
    match = _RANGE_RE.fullmatch(cleaned)
    if not match or total_size <= 0:
        return None

    start_str, end_str = match.group(1), match.group(2)
    if not start_str and not end_str:
        return None

    if not start_str:
        # Suffix range: bytes=-N (last N bytes)
        suffix_len = int(end_str)
        if suffix_len <= 0:
            return None
        start = max(0, total_size - suffix_len)
        end = total_size - 1
        return start, end

    start = int(start_str)
    if start >= total_size:
        return None

    if not end_str:
        end = total_size - 1
    else:
        end = min(int(end_str), total_size - 1)

    if end < start:
        return None
    return start, end


@router.get("", response_model=PodcastsResponse)
async def list_podcasts(container: ContainerDep) -> PodcastsResponse:
    episodes = await container.storage.list_podcast_episodes(
        limit=PODCAST_RETENTION_LIMIT
    )
    persisted_stock = await container.storage.get_top_story_stock()
    if persisted_stock.entries:
        stock = persisted_stock
    else:
        developments = await container.storage.list_developments(status="drafted")
        articles = await container.storage.list_articles()
        weekly_preview = (
            select_weekly_top_developments(
                developments,
                articles,
                limit=persisted_stock.max_size,
            )
            if (developments or articles)
            else []
        )
        latest_episode_article_ids = (
            {seg.article_id for seg in episodes[0].stories if seg.article_id}
            if episodes
            else set()
        )
        latest_episode_dev_ids = (
            {seg.development_id for seg in episodes[0].stories if seg.development_id}
            if episodes
            else set()
        )
        has_unbroadcast_candidates = any(
            ref.article_id not in latest_episode_article_ids
            and (
                ref.development_id is None
                or ref.development_id not in latest_episode_dev_ids
            )
            for ref in weekly_preview
        )
        if weekly_preview and has_unbroadcast_candidates:
            stock = persisted_stock.model_copy(update={"entries": weekly_preview})
        else:
            stock = persisted_stock
    rotation = await container.storage.get_voice_rotation()
    next_voice = peek_next_voice(rotation)
    last_user = await container.storage.get_last_user()
    listener_name = (
        last_user.first_name.strip()
        if last_user is not None and last_user.first_name.strip()
        else "friend"
    )
    return PodcastsResponse(
        episodes=episodes,
        stock=stock,
        top_story_stock=stock,
        next_voice=next_voice,
        last_listener_name=listener_name,
        current_listener=listener_name,
        selection_mode="weekly_rerank",
        retention_limit=PODCAST_RETENTION_LIMIT,
    )


@router.get("/{episode_id}/audio")
async def stream_podcast_audio(
    episode_id: str,
    request: Request,
    container: ContainerDep,
) -> Response:
    episode = await container.storage.get_podcast_episode(episode_id)
    if episode is None:
        raise HTTPException(
            status_code=404, detail=f"Podcast episode '{episode_id}' not found."
        )

    blob_path = episode.audio_blob_path or f"podcasts/audio/{episode.id}.mp3"
    meta = await container.storage.get_binary_metadata(blob_path)
    if meta is None:
        raise HTTPException(
            status_code=404,
            detail=f"Audio for podcast episode '{episode_id}' not found.",
        )

    file_size, _stored_ctype = meta
    if file_size <= 0:
        raise HTTPException(
            status_code=404,
            detail=f"Audio for podcast episode '{episode_id}' is empty.",
        )

    range_header = request.headers.get("range")
    if range_header:
        parsed = _parse_single_byte_range(range_header, file_size)
        if parsed is None:
            return Response(
                status_code=416,
                headers={
                    "Accept-Ranges": "bytes",
                    "Content-Range": f"bytes */{file_size}",
                    "Cache-Control": "private, max-age=300",
                },
            )
        start, end = parsed
        content_length = end - start + 1
        return StreamingResponse(
            container.storage.iter_binary_range(blob_path, start, end),
            status_code=206,
            media_type="audio/mpeg",
            headers={
                "Accept-Ranges": "bytes",
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Content-Length": str(content_length),
                "Cache-Control": "private, max-age=300",
            },
        )

    return StreamingResponse(
        container.storage.iter_binary_range(blob_path, 0, file_size - 1),
        status_code=200,
        media_type="audio/mpeg",
        headers={
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
            "Cache-Control": "private, max-age=300",
        },
    )
