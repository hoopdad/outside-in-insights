"""Scheduled Azure Container Apps Job runner for Outside-in Insights workflows.

Invokes internal API endpoints (`POST {OUTSIDE_IN_API_BASE_URL}/api/workflows/{workflow}/run`)
for continuous single-unit ticks (`news_scout` daily per-facet Web IQ sweep, `research_author`
offline clustering/drafting, `trusted_site_scout` single-candidate vetting, and weekly
`podcast_producer` top-7 re-ranking) with a bounded timeout (<= 600s for standard workflows,
<= 900s for `podcast_producer`), forwards optional `OUTSIDE_IN_JOB_MAX_ITEMS` / `--max-items`
single-item flow caps, emits structured single-line JSON logs, treats idle / nothing-to-do /
single-flight lease-skipped runs as clean exit code 0, returns a non-zero exit code on any
configuration, HTTP, or workflow execution error, and never logs credentials, bearer tokens,
cookies, or secrets.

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

_IDLE_STATUSES: frozenset[str] = frozenset({"idle", "noop", "no_op", "nothing_to_do"})
_SKIPPED_STATUSES: frozenset[str] = frozenset({"skipped", "lease_skipped"})
_ACCEPTED_SUCCESS_STATUSES: frozenset[str] = frozenset({"succeeded", *_IDLE_STATUSES, *_SKIPPED_STATUSES})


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


def _resolve_max_items(cli_max_items: int | None, environ: dict[str, str]) -> int | None:
    if cli_max_items is not None:
        if cli_max_items < 1:
            raise ValueError(f"max_items must be an integer >= 1 (got {cli_max_items}).")
        return cli_max_items
    env_val = (environ.get("OUTSIDE_IN_JOB_MAX_ITEMS") or "").strip()
    if not env_val:
        return None
    try:
        parsed = int(env_val)
    except ValueError as exc:
        raise ValueError(f"OUTSIDE_IN_JOB_MAX_ITEMS must be an integer >= 1 (got {env_val!r}).") from exc
    if parsed < 1:
        raise ValueError(f"OUTSIDE_IN_JOB_MAX_ITEMS must be an integer >= 1 (got {parsed}).")
    return parsed


def _flag_truthy(value: Any) -> tuple[bool, str | None]:
    if value is True:
        return True, None
    if isinstance(value, str):
        cleaned = value.strip()
        lowered = cleaned.lower()
        if cleaned and lowered not in {"false", "0", "no", "none"}:
            if lowered in {"true", "1", "yes"}:
                return True, None
            return True, cleaned
    return False, None


def _detect_noop_outcome(payload: dict[str, Any], wf_status: str) -> tuple[str, dict[str, Any]]:
    """Classify idle / nothing-to-do / lease-skipped runs for clean single-line logging."""
    raw_details = payload.get("details")
    details: dict[str, Any] = raw_details if isinstance(raw_details, dict) else {}

    def _first_str(*keys: str) -> str | None:
        for source in (details, payload):
            for key in keys:
                val = source.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
        return None

    outcome_token = (_first_str("outcome") or "").lower()

    skipped = wf_status in _SKIPPED_STATUSES or outcome_token in _SKIPPED_STATUSES
    skipped_inline_reason: str | None = None
    for source in (details, payload):
        if source.get("lease_acquired") is False:
            skipped = True
        for key in ("skipped", "lease_skipped", "lease_busy", "lease_held"):
            flagged, inline_reason = _flag_truthy(source.get(key))
            if flagged:
                skipped = True
                if inline_reason and not skipped_inline_reason:
                    skipped_inline_reason = inline_reason

    explicit_skip_reason = _first_str("skip_reason", "skipped_reason", "lease_reason")
    if explicit_skip_reason:
        skipped = True

    idle = wf_status in _IDLE_STATUSES or outcome_token in _IDLE_STATUSES
    nothing_to_do = wf_status == "nothing_to_do" or outcome_token == "nothing_to_do"
    idle_inline_reason: str | None = None
    for source in (details, payload):
        for key in ("idle", "noop", "no_op"):
            flagged, inline_reason = _flag_truthy(source.get(key))
            if flagged:
                idle = True
                if inline_reason and not idle_inline_reason:
                    idle_inline_reason = inline_reason
        for key in ("nothing_to_do", "no_new_items"):
            flagged, inline_reason = _flag_truthy(source.get(key))
            if flagged:
                idle = True
                nothing_to_do = True
                if inline_reason and not idle_inline_reason:
                    idle_inline_reason = inline_reason

    explicit_idle_reason = _first_str("idle_reason")
    if explicit_idle_reason:
        idle = True

    if skipped:
        reason = explicit_skip_reason or skipped_inline_reason or _first_str("reason") or "lease_held"
        extra: dict[str, Any] = {
            "skipped": True,
            "reason": _sanitize_text(reason, max_len=160),
        }
        if idle:
            extra["idle"] = True
        if nothing_to_do:
            extra["nothing_to_do"] = True
        return "workflow_skipped", extra

    if idle:
        reason = explicit_idle_reason or idle_inline_reason or _first_str("reason") or "nothing_to_do"
        extra = {
            "idle": True,
            "reason": _sanitize_text(reason, max_len=160),
        }
        if nothing_to_do:
            extra["nothing_to_do"] = True
        return "workflow_idle", extra

    return "workflow_completed", {}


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
    max_items: int | None = None,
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
        if max_items is not None and max_items < 1:
            raise ValueError(f"max_items must be an integer >= 1 (got {max_items}).")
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
    if max_items is not None:
        body["max_items"] = max_items

    start_log: dict[str, Any] = {
        "level": "info",
        "event": "workflow_trigger_started",
        "workflow": workflow,
        "api_origin": origin,
        "path": endpoint_path,
        "timeout_seconds": timeout_seconds,
    }
    if max_items is not None:
        start_log["max_items"] = max_items
    _emit_log(start_log, stream=out)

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
    artifacts_created = payload.get("artifacts_created")
    revisions = payload.get("revisions")

    result_log: dict[str, Any] = {
        "workflow": str(payload.get("workflow") or workflow),
        "api_origin": origin,
        "status_code": response.status_code,
        "duration_ms": duration_ms,
        "run_id": payload.get("id"),
        "workflow_status": wf_status or "unknown",
        "artifacts_created": 0 if artifacts_created is None else artifacts_created,
        "revisions": 0 if revisions is None else revisions,
        "evaluation_passed": evaluation_passed,
        "summary": _sanitize_text(str(payload.get("summary") or ""), max_len=320),
    }

    accepted_statuses = set(_ACCEPTED_SUCCESS_STATUSES)
    if allow_needs_review:
        accepted_statuses.add("needs_review")

    if wf_status in accepted_statuses:
        event_name, noop_meta = _detect_noop_outcome(payload, wf_status)
        if not result_log["summary"]:
            if event_name == "workflow_skipped":
                result_log["summary"] = "Workflow skipped (single-flight lease active)."
            elif event_name == "workflow_idle":
                result_log["summary"] = "Workflow idle (nothing to work on)."
        _emit_log({"level": "info", "event": event_name, **result_log, **noop_meta}, stream=out)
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
        help="Workflow name to execute (news_scout, research_author, trusted_site_scout, podcast_producer).",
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
        help="HTTP request timeout in seconds (bounded to <= 600s, or <= 900s for podcast_producer; defaults to OUTSIDE_IN_JOB_TIMEOUT_S or 600).",
    )
    parser.add_argument(
        "--max-items",
        dest="max_items",
        type=int,
        default=None,
        help="Optional maximum items to process per run (defaults to OUTSIDE_IN_JOB_MAX_ITEMS if set).",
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
        max_items = _resolve_max_items(args.max_items, env)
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
            max_items=max_items,
            allow_needs_review=bool(args.allow_needs_review),
            transport=transport,
            stdout=out,
            stderr=err,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
