"""Scheduled Azure Container Apps Job runner for Outside-in Insights workflows.

Invokes internal API endpoints (`POST {OUTSIDE_IN_API_BASE_URL}/api/workflows/{workflow}/run`)
with a bounded timeout (<= 600s), emits structured single-line JSON logs, returns a
non-zero exit code on any configuration, HTTP, or workflow execution error, and
never logs credentials, bearer tokens, cookies, or environment secrets.

Usage:
    python -m outside_in_agents.helpers.job_runner --workflow news_scout
    python -m outside_in_agents.helpers.job_runner research_author
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from collections.abc import Sequence
from typing import Any, TextIO
from urllib.parse import urlparse

import httpx

from outside_in_agents.helpers.auth import sandbox_ssl_context
from outside_in_agents.helpers.models import utc_now_iso

VALID_WORKFLOWS: tuple[str, ...] = (
    "news_scout",
    "trusted_site_scout",
    "research_author",
    "feedback_provider",
    "podcast_producer",
)
MAX_TIMEOUT_SECONDS: float = 600.0
MAX_PODCAST_TIMEOUT_SECONDS: float = 900.0
DEFAULT_TIMEOUT_SECONDS: float = 600.0


def max_timeout_for_workflow(workflow: str) -> float:
    """Return the maximum permitted timeout for a workflow (900s for podcast_producer TTS)."""
    if workflow == "podcast_producer":
        return MAX_PODCAST_TIMEOUT_SECONDS
    return MAX_TIMEOUT_SECONDS


_SENSITIVE_PATTERN = re.compile(
    r"(?:bearer\s+[A-Za-z0-9._\-+/=]+|(?:api[_-]?key|token|secret|password|sig|sv|authorization)\s*[=:]\s*[^\s,;\"']+)",
    re.IGNORECASE,
)


def _sanitize_origin(base_url: str) -> str:
    """Return scheme://host[:port] without userinfo, query strings, or fragments."""
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("OUTSIDE_IN_API_BASE_URL must be a valid http(s):// URL with a hostname.")
    port_suffix = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{parsed.hostname}{port_suffix}"


def _build_request_base(base_url: str) -> str:
    """Validate and normalize the internal API base URL (stripping userinfo/query/fragment)."""
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("OUTSIDE_IN_API_BASE_URL must be a valid http(s):// URL with a hostname.")
    if parsed.username or parsed.password:
        raise ValueError("OUTSIDE_IN_API_BASE_URL must not contain embedded credentials.")
    port_suffix = f":{parsed.port}" if parsed.port else ""
    clean_path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{parsed.hostname}{port_suffix}{clean_path}"


def _sanitize_text(text: str, *, max_len: int = 300) -> str:
    collapsed = re.sub(r"\s+", " ", (text or "")).strip()
    redacted = _SENSITIVE_PATTERN.sub("[REDACTED]", collapsed)
    return redacted[:max_len]


def _resolve_timeout(
    cli_timeout: float | None,
    environ: dict[str, str],
    *,
    workflow: str = "",
) -> float:
    raw = cli_timeout
    if raw is None:
        env_val = (
            environ.get("OUTSIDE_IN_JOB_TIMEOUT_S") or environ.get("OUTSIDE_IN_JOB_TIMEOUT_SECONDS") or ""
        ).strip()
        raw = float(env_val) if env_val else DEFAULT_TIMEOUT_SECONDS
    limit = max_timeout_for_workflow(workflow)
    if raw <= 0 or raw > limit:
        raise ValueError(f"Timeout must be > 0 and <= {int(limit)} seconds (got {raw}).")
    return float(raw)


def _emit_log(payload: dict[str, Any], *, stream: TextIO) -> None:
    record = {"timestamp": utc_now_iso(), **payload}
    stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    stream.flush()


async def trigger_workflow(
    *,
    api_base_url: str,
    workflow: str,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    site_ids: list[str] | None = None,
    allow_needs_review: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Trigger one Outside-in Insights workflow via internal HTTP and return an exit code."""
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr

    if workflow not in VALID_WORKFLOWS:
        _emit_log(
            {
                "level": "error",
                "event": "job_invalid_workflow",
                "workflow": workflow,
                "allowed_workflows": list(VALID_WORKFLOWS),
            },
            stream=err,
        )
        return 2

    try:
        request_base = _build_request_base(api_base_url)
        origin = _sanitize_origin(api_base_url)
        limit = max_timeout_for_workflow(workflow)
        if timeout_seconds <= 0 or timeout_seconds > limit:
            raise ValueError(f"Timeout must be > 0 and <= {int(limit)} seconds (got {timeout_seconds}).")
    except ValueError as exc:
        _emit_log(
            {
                "level": "error",
                "event": "job_invalid_config",
                "workflow": workflow,
                "error": _sanitize_text(str(exc)),
            },
            stream=err,
        )
        return 2

    endpoint_path = f"/api/workflows/{workflow}/run"
    url = f"{request_base}{endpoint_path}"
    body: dict[str, Any] = {}
    if site_ids:
        body["site_ids"] = list(site_ids)

    _emit_log(
        {
            "level": "info",
            "event": "workflow_trigger_started",
            "workflow": workflow,
            "api_origin": origin,
            "path": endpoint_path,
            "timeout_seconds": timeout_seconds,
        },
        stream=out,
    )

    started = time.monotonic()
    client_kwargs: dict[str, Any] = {
        "trust_env": False,
        "verify": sandbox_ssl_context(),
        "timeout": httpx.Timeout(timeout_seconds),
        "headers": {
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            response = await client.post(url, json=body)
    except httpx.HTTPError as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        _emit_log(
            {
                "level": "error",
                "event": "workflow_request_failed",
                "workflow": workflow,
                "api_origin": origin,
                "path": endpoint_path,
                "duration_ms": duration_ms,
                "error_type": type(exc).__name__,
                "error": _sanitize_text(str(exc)),
            },
            stream=err,
        )
        return 1

    duration_ms = int((time.monotonic() - started) * 1000)

    if response.status_code < 200 or response.status_code >= 300:
        _emit_log(
            {
                "level": "error",
                "event": "workflow_http_error",
                "workflow": workflow,
                "api_origin": origin,
                "path": endpoint_path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
                "error": _sanitize_text(response.text, max_len=240),
            },
            stream=err,
        )
        return 1

    try:
        payload = response.json()
    except ValueError as exc:
        _emit_log(
            {
                "level": "error",
                "event": "workflow_invalid_json_response",
                "workflow": workflow,
                "api_origin": origin,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
                "error": _sanitize_text(str(exc)),
            },
            stream=err,
        )
        return 1

    if not isinstance(payload, dict):
        _emit_log(
            {
                "level": "error",
                "event": "workflow_unexpected_response_type",
                "workflow": workflow,
                "api_origin": origin,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
            stream=err,
        )
        return 1

    wf_status = str(payload.get("status") or "").strip().lower()
    evaluation = payload.get("evaluation")
    evaluation_passed = evaluation.get("passed") if isinstance(evaluation, dict) else None

    result_log: dict[str, Any] = {
        "workflow": str(payload.get("workflow") or workflow),
        "api_origin": origin,
        "status_code": response.status_code,
        "duration_ms": duration_ms,
        "run_id": payload.get("id"),
        "workflow_status": wf_status or "unknown",
        "artifacts_created": payload.get("artifacts_created", 0),
        "revisions": payload.get("revisions", 0),
        "evaluation_passed": evaluation_passed,
        "summary": _sanitize_text(str(payload.get("summary") or ""), max_len=320),
    }

    accepted_statuses = {"succeeded"}
    if allow_needs_review:
        accepted_statuses.add("needs_review")

    if wf_status in accepted_statuses:
        _emit_log({"level": "info", "event": "workflow_completed", **result_log}, stream=out)
        return 0

    _emit_log({"level": "error", "event": "workflow_failed", **result_log}, stream=err)
    return 1


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="outside_in_agents.helpers.job_runner",
        description="Trigger an Outside-in Insights workflow via internal API HTTP.",
    )
    parser.add_argument(
        "positional_workflow",
        nargs="?",
        default=None,
        help="Optional positional workflow name (alternative to --workflow).",
    )
    parser.add_argument(
        "--workflow",
        dest="workflow",
        default=None,
        help="Workflow name to execute (news_scout, research_author, trusted_site_scout).",
    )
    parser.add_argument(
        "--api-base-url",
        dest="api_base_url",
        default=None,
        help="Internal API base URL (defaults to OUTSIDE_IN_API_BASE_URL).",
    )
    parser.add_argument(
        "--timeout",
        dest="timeout",
        type=float,
        default=None,
        help="HTTP request timeout in seconds (bounded to <= 600s; defaults to OUTSIDE_IN_JOB_TIMEOUT_S or 600).",
    )
    parser.add_argument(
        "--site-id",
        dest="site_ids",
        action="append",
        default=None,
        help="Optional site ID filter for news_scout (repeatable).",
    )
    parser.add_argument(
        "--allow-needs-review",
        action="store_true",
        help="Treat workflow status 'needs_review' as exit code 0 instead of failure.",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: dict[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """CLI entrypoint for scheduled Azure Container Apps Jobs."""
    env = dict(os.environ) if environ is None else environ
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr

    parser = _build_arg_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    workflow = (args.workflow or args.positional_workflow or env.get("OUTSIDE_IN_WORKFLOW") or "").strip()
    api_base_url = (args.api_base_url or env.get("OUTSIDE_IN_API_BASE_URL") or "").strip()

    if not workflow:
        _emit_log(
            {
                "level": "error",
                "event": "job_invalid_config",
                "error": "Workflow name is required via --workflow, positional argument, or OUTSIDE_IN_WORKFLOW.",
            },
            stream=err,
        )
        return 2

    if not api_base_url:
        _emit_log(
            {
                "level": "error",
                "event": "job_invalid_config",
                "workflow": workflow,
                "error": "OUTSIDE_IN_API_BASE_URL (or --api-base-url) is required.",
            },
            stream=err,
        )
        return 2

    try:
        timeout_seconds = _resolve_timeout(args.timeout, env, workflow=workflow)
    except ValueError as exc:
        _emit_log(
            {
                "level": "error",
                "event": "job_invalid_config",
                "workflow": workflow,
                "error": _sanitize_text(str(exc)),
            },
            stream=err,
        )
        return 2

    return asyncio.run(
        trigger_workflow(
            api_base_url=api_base_url,
            workflow=workflow,
            timeout_seconds=timeout_seconds,
            site_ids=args.site_ids,
            allow_needs_review=bool(args.allow_needs_review),
            transport=transport,
            stdout=out,
            stderr=err,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
