"""Idempotent Microsoft Foundry Routines data-plane provisioner (`api-version=v1`).

Provisions, verifies, lists, dispatches, inspects runs, and deletes scheduled
Microsoft Foundry Routines for Outside-in Insights dual-protocol Hosted Agents
(`invoke_agent_responses_api` running in Responses background mode).

Uses Entra ID bearer tokens scoped to `https://ai.azure.com/.default`
(`AzureCliCredential` for local-cli or `ManagedIdentityCredential`).
Never embeds secrets, subscription IDs, tenant IDs, or private environment names.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import ssl
import sys
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Self
from urllib.parse import quote, urlsplit

import certifi
import httpx

DEFAULT_API_VERSION = "v1"
FOUNDRY_TOKEN_SCOPE = "https://ai.azure.com/.default"
MIN_SCHEDULE_INTERVAL_MINUTES = 5
TERMINAL_RUN_PHASES: frozenset[str] = frozenset(
    {"completed", "failed", "cancelled", "canceled"}
)

_PROJECT_PATH_RE = re.compile(r"^/api/projects/[A-Za-z0-9._-]+$")
_ALLOWED_PROXY_SCHEMES: frozenset[str] = frozenset(
    {"socks5", "socks5h", "http", "https"}
)


@dataclass(frozen=True)
class RoutineSpec:
    """Declarative specification for one Outside-in Insights Foundry Routine."""

    workflow_key: str
    name: str
    description: str
    agent_name: str
    trigger_name: str
    cron_expression: str
    time_zone: str
    action_type: str
    input_value: str

    def to_put_payload(self, *, enabled: bool = True) -> dict[str, Any]:
        return {
            "description": self.description,
            "enabled": enabled,
            "triggers": {
                self.trigger_name: {
                    "type": "schedule",
                    "cron_expression": self.cron_expression,
                    "time_zone": self.time_zone,
                }
            },
            "action": {
                "type": self.action_type,
                "agent_name": self.agent_name,
                "input": self.input_value,
            },
        }


DEFAULT_ROUTINES: tuple[RoutineSpec, ...] = (
    RoutineSpec(
        workflow_key="news_scout",
        name="outside-in-news-scout-routine",
        description="Scheduled Outside-in Insights News Scout sweep (max 1 due goal facet per run).",
        agent_name="outside-in-news-scout",
        trigger_name="schedule",
        cron_expression="*/5 * * * *",
        time_zone="UTC",
        action_type="invoke_agent_responses_api",
        input_value='{"max_items": 1}',
    ),
    RoutineSpec(
        workflow_key="research_author",
        name="outside-in-research-author-routine",
        description="Scheduled Outside-in Insights Research Author offline clustering and drafting (max 1 item per run).",
        agent_name="outside-in-research-author",
        trigger_name="schedule",
        cron_expression="*/5 * * * *",
        time_zone="UTC",
        action_type="invoke_agent_responses_api",
        input_value='{"max_items": 1}',
    ),
    RoutineSpec(
        workflow_key="trusted_site_scout",
        name="outside-in-trusted-site-scout-routine",
        description="Scheduled Outside-in Insights Trusted Source Scout domain vetting (max 1 candidate per run).",
        agent_name="outside-in-trusted-site-scout",
        trigger_name="schedule",
        cron_expression="*/5 * * * *",
        time_zone="UTC",
        action_type="invoke_agent_responses_api",
        input_value='{"max_items": 1}',
    ),
    RoutineSpec(
        workflow_key="podcast_producer",
        name="outside-in-podcast-producer-routine",
        description="Scheduled Outside-in Insights Weekly Podcast Producer (Sundays 08:00 UTC).",
        agent_name="outside-in-podcast-producer",
        trigger_name="schedule",
        cron_expression="0 8 * * 0",
        time_zone="UTC",
        action_type="invoke_agent_responses_api",
        input_value="{}",
    ),
    RoutineSpec(
        workflow_key="action_agent",
        name="outside-in-action-agent-routine",
        description="Scheduled Outside-in Insights Persona Action Agent review and offline artifact generation (max 1 persona/source pair per run).",
        agent_name="outside-in-action-agent",
        trigger_name="schedule",
        cron_expression="*/5 * * * *",
        time_zone="UTC",
        action_type="invoke_agent_responses_api",
        input_value='{"max_items": 1}',
    ),
)


class FoundryRoutinesError(RuntimeError):
    """Raised when a Foundry Routines REST API operation fails."""

    def __init__(
        self, message: str, *, status_code: int | None = None, detail: str = ""
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


def validate_project_endpoint(endpoint: str) -> str:
    """Validate and normalize a Microsoft Foundry project endpoint URL."""
    cleaned = (endpoint or "").strip().rstrip("/")
    if not cleaned:
        raise ValueError(
            "Foundry project endpoint is required "
            "(expected https://<account>.services.ai.azure.com/api/projects/<project>)."
        )
    parts = urlsplit(cleaned)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError(
            f"Invalid Foundry project endpoint {cleaned!r}: must use https:// with a valid hostname."
        )
    if parts.username or parts.password:
        raise ValueError(
            "Foundry project endpoint must not contain embedded credentials."
        )
    if parts.query or parts.fragment:
        raise ValueError(
            f"Invalid Foundry project endpoint {cleaned!r}: query strings and fragments are not allowed."
        )
    if not _PROJECT_PATH_RE.match(parts.path):
        raise ValueError(
            f"Invalid Foundry project endpoint {cleaned!r}: "
            "path must match /api/projects/<project>."
        )
    return cleaned


def _validate_proxy_url(proxy: str) -> str:
    cleaned = proxy.strip()
    parts = urlsplit(cleaned)
    if parts.scheme.lower() not in _ALLOWED_PROXY_SCHEMES or not parts.hostname:
        raise ValueError(
            "Invalid --socks-proxy URL: expected scheme in "
            f"{sorted(_ALLOWED_PROXY_SCHEMES)} with a hostname."
        )
    return cleaned


def _expand_cron_field(field: str, minimum: int, maximum: int, label: str) -> set[int]:
    """Expand one numeric 5-field cron component into its matched integer set."""
    if not field:
        raise ValueError(f"Empty cron {label} field.")
    values: set[int] = set()
    for part in field.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"Invalid empty segment in cron {label} field {field!r}.")
        if "/" in part:
            pieces = part.split("/")
            if len(pieces) != 2 or not pieces[1].isdigit():
                raise ValueError(
                    f"Invalid step syntax in cron {label} field {field!r}."
                )
            base, step_str = pieces
            step = int(step_str)
            if step <= 0:
                raise ValueError(f"Cron {label} step must be >= 1 in {field!r}.")
        else:
            base = part
            step = 1

        if base == "*":
            start, end = minimum, maximum
        elif "-" in base:
            bounds = base.split("-")
            if len(bounds) != 2 or not bounds[0].isdigit() or not bounds[1].isdigit():
                raise ValueError(
                    f"Invalid range syntax in cron {label} field {field!r}."
                )
            start, end = int(bounds[0]), int(bounds[1])
            if start > end or start < minimum or end > maximum:
                raise ValueError(
                    f"Cron {label} range {start}-{end} out of bounds [{minimum}, {maximum}]."
                )
        elif base.isdigit():
            val = int(base)
            if val < minimum or val > maximum:
                raise ValueError(
                    f"Cron {label} value {val} out of bounds [{minimum}, {maximum}]."
                )
            if "/" in part:
                start, end = val, maximum
            else:
                values.add(val)
                continue
        else:
            raise ValueError(
                f"Unsupported token {part!r} in cron {label} field {field!r}."
            )

        for candidate in range(start, end + 1, step):
            values.add(candidate)

    if not values:
        raise ValueError(f"Cron {label} field {field!r} matches no values.")
    return values


def validate_cron_expression(cron: str) -> None:
    """Validate a 5-field cron expression and enforce Foundry's >= 5-minute minimum interval."""
    fields = (cron or "").strip().split()
    if len(fields) != 5:
        raise ValueError(
            f"Invalid cron expression {cron!r}: expected exactly 5 fields "
            "(minute hour day-of-month month day-of-week)."
        )
    minutes = sorted(_expand_cron_field(fields[0], 0, 59, "minute"))
    hours = sorted(_expand_cron_field(fields[1], 0, 23, "hour"))
    _expand_cron_field(fields[2], 1, 31, "day-of-month")
    _expand_cron_field(fields[3], 1, 12, "month")
    _expand_cron_field(fields[4], 0, 7, "day-of-week")

    if len(minutes) > 1:
        min_intra_gap = min(
            minutes[i + 1] - minutes[i] for i in range(len(minutes) - 1)
        )
        if min_intra_gap < MIN_SCHEDULE_INTERVAL_MINUTES:
            raise ValueError(
                f"Cron expression {cron!r} fires every {min_intra_gap} minute(s); "
                f"Foundry Routines requires a minimum interval of {MIN_SCHEDULE_INTERVAL_MINUTES} minutes."
            )
        hour_set = set(hours)
        has_adjacent_hours = any(((h + 1) % 24) in hour_set for h in hours)
        wrap_gap = (minutes[0] + 60) - minutes[-1]
        if has_adjacent_hours and wrap_gap < MIN_SCHEDULE_INTERVAL_MINUTES:
            raise ValueError(
                f"Cron expression {cron!r} has a {wrap_gap}-minute interval across hour boundaries; "
                f"Foundry Routines requires a minimum interval of {MIN_SCHEDULE_INTERVAL_MINUTES} minutes."
            )


def _build_ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.load_verify_locations(cafile=certifi.where())
    return ctx


async def _default_get_foundry_token(auth_mode: str, client_id: str | None) -> str:
    if auth_mode == "managed-identity":
        from azure.identity.aio import ManagedIdentityCredential

        cred: Any = (
            ManagedIdentityCredential(client_id=client_id)
            if client_id
            else ManagedIdentityCredential()
        )
    else:
        from azure.identity.aio import AzureCliCredential

        cred = AzureCliCredential()
    try:
        token = await cred.get_token(FOUNDRY_TOKEN_SCOPE)
        return token.token
    finally:
        await cred.close()


def resolve_routine_specs(
    routine_filter: str | None = None,
    *,
    specs: Sequence[RoutineSpec] = DEFAULT_ROUTINES,
) -> list[RoutineSpec]:
    """Select all default routines or one routine matched by name, workflow key, or agent name."""
    if not routine_filter:
        return list(specs)
    target = routine_filter.strip()
    matches = [
        spec
        for spec in specs
        if target in {spec.name, spec.workflow_key, spec.agent_name}
    ]
    if not matches:
        valid = ", ".join(f"{s.name} ({s.workflow_key})" for s in specs)
        raise ValueError(f"Unknown routine {target!r}. Expected one of: {valid}")
    return matches


def resolve_routine_name(
    routine_filter: str,
    *,
    specs: Sequence[RoutineSpec] = DEFAULT_ROUTINES,
) -> tuple[str, RoutineSpec | None]:
    """Resolve a workflow key/agent name to its default routine name, or pass through a custom name."""
    target = routine_filter.strip()
    for spec in specs:
        if target in {spec.name, spec.workflow_key, spec.agent_name}:
            return spec.name, spec
    return target, None


def _extract_schedule_trigger(
    routine: dict[str, Any],
) -> tuple[str | None, dict[str, Any] | None]:
    triggers = routine.get("triggers")
    if not isinstance(triggers, dict):
        return None, None
    for key, trigger in triggers.items():
        if isinstance(trigger, dict) and trigger.get("type") == "schedule":
            return str(key), trigger
    return None, None


class FoundryRoutinesClient:
    """Async REST client for Microsoft Foundry Routines (`api-version=v1`)."""

    def __init__(
        self,
        project_endpoint: str,
        *,
        api_version: str = DEFAULT_API_VERSION,
        socks_proxy: str | None = None,
        auth_mode: str = "local-cli",
        client_id: str | None = None,
        timeout_seconds: float = 45.0,
        transport: httpx.AsyncBaseTransport | None = None,
        token_provider: Callable[[], Awaitable[str]] | None = None,
    ) -> None:
        self.project_endpoint = validate_project_endpoint(project_endpoint)
        self.api_version = (api_version or DEFAULT_API_VERSION).strip()
        self._auth_mode = auth_mode
        self._client_id = client_id
        self._token_provider = token_provider
        self._cached_token: str | None = None

        origin = urlsplit(self.project_endpoint)
        self._allowed_origin = (origin.scheme, origin.netloc)

        client_kwargs: dict[str, Any] = {
            "timeout": timeout_seconds,
            "follow_redirects": False,
            "trust_env": False,
        }
        if transport is not None:
            client_kwargs["transport"] = transport
        else:
            client_kwargs["verify"] = _build_ssl_context()
            if socks_proxy:
                client_kwargs["proxy"] = _validate_proxy_url(socks_proxy)

        self._client = httpx.AsyncClient(**client_kwargs)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get_headers(self, *, json_body: bool = False) -> dict[str, str]:
        if self._cached_token is None:
            if self._token_provider is not None:
                self._cached_token = await self._token_provider()
            else:
                self._cached_token = await _default_get_foundry_token(
                    self._auth_mode, self._client_id
                )
        headers = {
            "Authorization": f"Bearer {self._cached_token}",
            "Accept": "application/json",
        }
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    def _routine_url(self, name: str, suffix: str = "") -> str:
        encoded = quote(name, safe="")
        return f"{self.project_endpoint}/routines/{encoded}{suffix}?api-version={self.api_version}"

    async def put_routine(
        self, spec: RoutineSpec, *, enabled: bool = True
    ) -> dict[str, Any]:
        validate_cron_expression(spec.cron_expression)
        url = self._routine_url(spec.name)
        resp = await self._client.put(
            url,
            headers=await self._get_headers(json_body=True),
            json=spec.to_put_payload(enabled=enabled),
        )
        if resp.status_code not in (200, 201):
            raise FoundryRoutinesError(
                f"PUT routine '{spec.name}' failed with HTTP {resp.status_code}.",
                status_code=resp.status_code,
                detail=resp.text[:500],
            )
        return resp.json()

    async def get_routine(self, name: str) -> dict[str, Any] | None:
        url = self._routine_url(name)
        resp = await self._client.get(url, headers=await self._get_headers())
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise FoundryRoutinesError(
                f"GET routine '{name}' failed with HTTP {resp.status_code}.",
                status_code=resp.status_code,
                detail=resp.text[:500],
            )
        return resp.json()

    async def list_routines(self, *, limit: int = 100) -> list[dict[str, Any]]:
        url: str | None = (
            f"{self.project_endpoint}/routines?api-version={self.api_version}&limit={limit}"
        )
        routines: list[dict[str, Any]] = []
        pages = 0
        while url and pages < 20:
            pages += 1
            parts = urlsplit(url)
            if (parts.scheme, parts.netloc) != self._allowed_origin:
                raise FoundryRoutinesError(
                    "Refusing to follow cross-origin pagination next_link from routines list."
                )
            resp = await self._client.get(url, headers=await self._get_headers())
            if resp.status_code != 200:
                raise FoundryRoutinesError(
                    f"GET routines list failed with HTTP {resp.status_code}.",
                    status_code=resp.status_code,
                    detail=resp.text[:500],
                )
            body = resp.json()
            data = body.get("data")
            if isinstance(data, list):
                routines.extend(item for item in data if isinstance(item, dict))
            next_link = body.get("next_link")
            url = (
                str(next_link).strip()
                if isinstance(next_link, str) and next_link.strip()
                else None
            )
        return routines

    async def delete_routine(self, name: str) -> bool:
        url = self._routine_url(name)
        resp = await self._client.delete(url, headers=await self._get_headers())
        if resp.status_code == 404:
            return False
        if resp.status_code not in (200, 202, 204):
            raise FoundryRoutinesError(
                f"DELETE routine '{name}' failed with HTTP {resp.status_code}.",
                status_code=resp.status_code,
                detail=resp.text[:500],
            )
        return True

    async def dispatch_routine(
        self,
        name: str,
        *,
        input_override: Any | None = None,
        action_type: str = "invoke_agent_responses_api",
    ) -> dict[str, Any]:
        url = self._routine_url(name, suffix=":dispatch_async")
        body: dict[str, Any] = {}
        if input_override is not None:
            body["payload"] = {
                "type": action_type,
                "input": input_override,
            }
        resp = await self._client.post(
            url,
            headers=await self._get_headers(json_body=True),
            json=body,
        )
        if resp.status_code not in (200, 201, 202):
            raise FoundryRoutinesError(
                f"POST dispatch_async for routine '{name}' failed with HTTP {resp.status_code}.",
                status_code=resp.status_code,
                detail=resp.text[:500],
            )
        return resp.json()

    async def list_runs(
        self,
        name: str,
        *,
        limit: int = 20,
        order: str = "desc",
    ) -> list[dict[str, Any]]:
        url = (
            f"{self.project_endpoint}/routines/{quote(name, safe='')}/runs"
            f"?api-version={self.api_version}&limit={limit}&order={order}"
        )
        resp = await self._client.get(url, headers=await self._get_headers())
        if resp.status_code != 200:
            raise FoundryRoutinesError(
                f"GET runs for routine '{name}' failed with HTTP {resp.status_code}.",
                status_code=resp.status_code,
                detail=resp.text[:500],
            )
        body = resp.json()
        data = body.get("data")
        return (
            [item for item in data if isinstance(item, dict)]
            if isinstance(data, list)
            else []
        )

    async def wait_for_dispatch(
        self,
        name: str,
        dispatch_id: str,
        *,
        wait_seconds: float,
        poll_interval: float = 2.0,
    ) -> dict[str, Any] | None:
        deadline = time.monotonic() + max(wait_seconds, 0.0)
        latest_match: dict[str, Any] | None = None
        while True:
            runs = await self.list_runs(name, limit=20, order="desc")
            for run in runs:
                if (
                    run.get("dispatch_id") == dispatch_id
                    or run.get("id") == dispatch_id
                ):
                    latest_match = run
                    phase = str(run.get("phase") or "").strip().lower()
                    if phase in TERMINAL_RUN_PHASES:
                        return run
                    break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return latest_match
            await asyncio.sleep(min(poll_interval, remaining))

    async def apply_routines(
        self,
        specs: Sequence[RoutineSpec] = DEFAULT_ROUTINES,
        *,
        enabled: bool = True,
    ) -> dict[str, Any]:
        for spec in specs:
            validate_cron_expression(spec.cron_expression)

        applied: list[dict[str, Any]] = []
        for spec in specs:
            body = await self.put_routine(spec, enabled=enabled)
            _trig_key, trig = _extract_schedule_trigger(body)
            action = body.get("action") if isinstance(body.get("action"), dict) else {}
            applied.append(
                {
                    "workflow_key": spec.workflow_key,
                    "name": body.get("name") or spec.name,
                    "enabled": bool(body.get("enabled", enabled)),
                    "cron": (trig or {}).get("cron_expression", spec.cron_expression),
                    "time_zone": (trig or {}).get("time_zone", spec.time_zone),
                    "agent_name": action.get("agent_name", spec.agent_name),
                    "action_type": action.get("type", spec.action_type),
                    "input": action.get("input", spec.input_value),
                    "updated_at": body.get("updated_at"),
                }
            )

        return {
            "ok": True,
            "mode": "apply",
            "api_version": self.api_version,
            "project_endpoint": self.project_endpoint,
            "names": [item["name"] for item in applied],
            "enabled": {item["name"]: item["enabled"] for item in applied},
            "crons": {item["name"]: item["cron"] for item in applied},
            "agent_names": {item["name"]: item["agent_name"] for item in applied},
            "action_types": {item["name"]: item["action_type"] for item in applied},
            "routines": applied,
        }

    async def verify_routines(
        self,
        specs: Sequence[RoutineSpec] = DEFAULT_ROUTINES,
        *,
        expected_enabled: bool = True,
    ) -> dict[str, Any]:
        verified_items: list[dict[str, Any]] = []
        all_drifts: list[str] = []

        for spec in specs:
            validate_cron_expression(spec.cron_expression)
            remote = await self.get_routine(spec.name)
            item_drifts: list[str] = []

            if remote is None:
                item_drifts.append(f"Routine '{spec.name}' does not exist.")
                verified_items.append(
                    {
                        "workflow_key": spec.workflow_key,
                        "name": spec.name,
                        "exists": False,
                        "verified": False,
                        "enabled": None,
                        "cron": None,
                        "time_zone": None,
                        "agent_name": None,
                        "action_type": None,
                        "input": None,
                        "drifts": item_drifts,
                    }
                )
                all_drifts.extend(item_drifts)
                continue

            remote_enabled = remote.get("enabled")
            if bool(remote_enabled) is not expected_enabled:
                item_drifts.append(
                    f"Routine '{spec.name}' enabled={remote_enabled!r} (expected {expected_enabled!r})."
                )

            triggers = remote.get("triggers")
            _trig_key, trig = _extract_schedule_trigger(remote)
            if not isinstance(triggers, dict) or len(triggers) != 1 or trig is None:
                item_drifts.append(
                    f"Routine '{spec.name}' missing expected single schedule trigger."
                )
                remote_cron = None
                remote_tz = None
            else:
                remote_cron = trig.get("cron_expression")
                remote_tz = trig.get("time_zone")
                if remote_cron != spec.cron_expression:
                    item_drifts.append(
                        f"Routine '{spec.name}' cron={remote_cron!r} (expected {spec.cron_expression!r})."
                    )
                if remote_tz != spec.time_zone:
                    item_drifts.append(
                        f"Routine '{spec.name}' time_zone={remote_tz!r} (expected {spec.time_zone!r})."
                    )

            action = (
                remote.get("action") if isinstance(remote.get("action"), dict) else {}
            )
            remote_action_type = action.get("type")
            remote_agent_name = action.get("agent_name")
            remote_input = action.get("input")

            if remote_action_type != spec.action_type:
                item_drifts.append(
                    f"Routine '{spec.name}' action.type={remote_action_type!r} "
                    f"(expected {spec.action_type!r})."
                )
            if remote_agent_name != spec.agent_name:
                item_drifts.append(
                    f"Routine '{spec.name}' action.agent_name={remote_agent_name!r} "
                    f"(expected {spec.agent_name!r})."
                )
            if remote_input != spec.input_value:
                item_drifts.append(
                    f"Routine '{spec.name}' action.input={remote_input!r} "
                    f"(expected {spec.input_value!r})."
                )

            verified_items.append(
                {
                    "workflow_key": spec.workflow_key,
                    "name": remote.get("name") or spec.name,
                    "exists": True,
                    "verified": len(item_drifts) == 0,
                    "enabled": bool(remote_enabled),
                    "cron": remote_cron,
                    "time_zone": remote_tz,
                    "agent_name": remote_agent_name,
                    "action_type": remote_action_type,
                    "input": remote_input,
                    "drifts": item_drifts,
                }
            )
            all_drifts.extend(item_drifts)

        all_verified = len(all_drifts) == 0
        return {
            "ok": all_verified,
            "verified": all_verified,
            "mode": "verify",
            "api_version": self.api_version,
            "project_endpoint": self.project_endpoint,
            "names": [item["name"] for item in verified_items],
            "enabled": {item["name"]: item["enabled"] for item in verified_items},
            "crons": {item["name"]: item["cron"] for item in verified_items},
            "agent_names": {
                item["name"]: item["agent_name"] for item in verified_items
            },
            "action_types": {
                item["name"]: item["action_type"] for item in verified_items
            },
            "routines": verified_items,
            "drifts": all_drifts,
        }


def _emit_output(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2))
        return
    mode = payload.get("mode", "")
    if mode in {"apply", "verify"}:
        status = "OK" if payload.get("ok") else "DRIFT"
        print(
            f"[{status}] Foundry Routines ({mode}) — {payload.get('project_endpoint')}"
        )
        for item in payload.get("routines", []):
            print(
                f"  - {item['name']}: agent={item.get('agent_name')} "
                f"cron={item.get('cron')!r} tz={item.get('time_zone')} "
                f"enabled={item.get('enabled')} action={item.get('action_type')}"
            )
            for drift in item.get("drifts", []):
                print(f"      DRIFT: {drift}")
    elif mode == "list":
        print(
            f"Foundry Routines ({len(payload.get('routines', []))}) — {payload.get('project_endpoint')}"
        )
        for r in payload.get("routines", []):
            _k, trig = _extract_schedule_trigger(r)
            action = r.get("action") if isinstance(r.get("action"), dict) else {}
            print(
                f"  - {r.get('name')}: enabled={r.get('enabled')} "
                f"cron={(trig or {}).get('cron_expression')!r} "
                f"agent={action.get('agent_name')} action={action.get('type')}"
            )
    elif mode == "dispatch":
        disp = payload.get("dispatch") or {}
        print(
            f"Dispatched {payload.get('routine')}: "
            f"dispatch_id={disp.get('dispatch_id')} task_id={disp.get('task_id')}"
        )
        run = payload.get("run")
        if isinstance(run, dict):
            print(
                f"  run id={run.get('id')} phase={run.get('phase')} "
                f"status={run.get('status')} response_id={run.get('response_id')}"
            )
    elif mode == "runs":
        print(f"Runs for {payload.get('routine')} ({len(payload.get('runs', []))}):")
        for run in payload.get("runs", []):
            print(
                f"  - {run.get('id')}: phase={run.get('phase')} status={run.get('status')} "
                f"dispatch_id={run.get('dispatch_id')} response_id={run.get('response_id')} "
                f"started={run.get('started_at')} ended={run.get('ended_at')}"
            )
    elif mode == "delete":
        for item in payload.get("deleted", []):
            print(f"  - {item['name']}: deleted={item['deleted']}")
    else:
        print(json.dumps(payload, indent=2))


async def run_cli(args: argparse.Namespace) -> int:
    endpoint_raw = (
        args.project_endpoint
        or os.environ.get("OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT", "")
        or os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "")
    )
    try:
        endpoint = validate_project_endpoint(endpoint_raw)
    except ValueError as exc:
        err = {"ok": False, "error": str(exc)}
        print(json.dumps(err) if args.json else f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.mode in {"dispatch", "runs"} and not args.routine:
        msg = f"--routine is required for --mode {args.mode}."
        print(
            json.dumps({"ok": False, "error": msg}) if args.json else f"ERROR: {msg}",
            file=sys.stderr,
        )
        return 2

    enabled = not args.disabled

    try:
        async with FoundryRoutinesClient(
            endpoint,
            api_version=args.api_version,
            socks_proxy=args.socks_proxy or None,
            auth_mode=args.auth_mode,
            client_id=os.environ.get("AZURE_CLIENT_ID") or None,
        ) as client:
            if args.mode == "apply":
                specs = resolve_routine_specs(args.routine)
                result = await client.apply_routines(specs, enabled=enabled)
                _emit_output(result, as_json=args.json)
                return 0 if result["ok"] else 1

            if args.mode == "verify":
                specs = resolve_routine_specs(args.routine)
                result = await client.verify_routines(specs, expected_enabled=enabled)
                _emit_output(result, as_json=args.json)
                return 0 if result["verified"] else 1

            if args.mode == "list":
                routines = await client.list_routines()
                if args.routine:
                    routine_name, _spec = resolve_routine_name(args.routine)
                    routines = [r for r in routines if r.get("name") == routine_name]
                result = {
                    "ok": True,
                    "mode": "list",
                    "api_version": args.api_version,
                    "project_endpoint": endpoint,
                    "routines": routines,
                }
                _emit_output(result, as_json=args.json)
                return 0

            if args.mode == "dispatch":
                routine_name, spec = resolve_routine_name(args.routine)
                action_type = spec.action_type if spec else "invoke_agent_responses_api"
                input_override: Any | None = (
                    args.input if args.input is not None else None
                )
                dispatch_body = await client.dispatch_routine(
                    routine_name,
                    input_override=input_override,
                    action_type=action_type,
                )
                run_record: dict[str, Any] | None = None
                ok = True
                if args.wait_seconds and args.wait_seconds > 0:
                    dispatch_id = str(dispatch_body.get("dispatch_id") or "")
                    if dispatch_id:
                        run_record = await client.wait_for_dispatch(
                            routine_name,
                            dispatch_id,
                            wait_seconds=args.wait_seconds,
                        )
                        phase = (
                            str((run_record or {}).get("phase") or "").strip().lower()
                        )
                        ok = phase == "completed"
                result = {
                    "ok": ok,
                    "mode": "dispatch",
                    "api_version": args.api_version,
                    "project_endpoint": endpoint,
                    "routine": routine_name,
                    "dispatch": dispatch_body,
                    "run": run_record,
                }
                _emit_output(result, as_json=args.json)
                return 0 if ok else 1

            if args.mode == "runs":
                routine_name, _spec = resolve_routine_name(args.routine)
                runs = await client.list_runs(routine_name)
                result = {
                    "ok": True,
                    "mode": "runs",
                    "api_version": args.api_version,
                    "project_endpoint": endpoint,
                    "routine": routine_name,
                    "runs": runs,
                }
                _emit_output(result, as_json=args.json)
                return 0

            if args.mode == "delete":
                if args.routine:
                    routine_name, _spec = resolve_routine_name(args.routine)
                    target_names = [routine_name]
                else:
                    target_names = [spec.name for spec in DEFAULT_ROUTINES]
                deleted_items = []
                for name in target_names:
                    was_deleted = await client.delete_routine(name)
                    deleted_items.append({"name": name, "deleted": was_deleted})
                result = {
                    "ok": True,
                    "mode": "delete",
                    "api_version": args.api_version,
                    "project_endpoint": endpoint,
                    "deleted": deleted_items,
                }
                _emit_output(result, as_json=args.json)
                return 0

    except ValueError as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)})
            if args.json
            else f"ERROR: {exc}",
            file=sys.stderr,
        )
        return 2
    except FoundryRoutinesError as exc:
        err_payload = {
            "ok": False,
            "error": str(exc),
            "status_code": exc.status_code,
            "detail": exc.detail,
        }
        print(
            json.dumps(err_payload)
            if args.json
            else f"ERROR: {exc} {exc.detail}".strip(),
            file=sys.stderr,
        )
        return 1

    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Idempotently provision, verify, dispatch, and inspect Microsoft Foundry Routines "
            "(REST api-version=v1) for Outside-in Insights Hosted Agents."
        )
    )
    parser.add_argument(
        "--project-endpoint",
        default="",
        help=(
            "Microsoft Foundry project endpoint URL "
            "(https://<account>.services.ai.azure.com/api/projects/<project>). "
            "Defaults to OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT or FOUNDRY_PROJECT_ENDPOINT."
        ),
    )
    parser.add_argument(
        "--api-version",
        default=DEFAULT_API_VERSION,
        help="Foundry Routines REST API version (default: v1).",
    )
    parser.add_argument(
        "--socks-proxy",
        default="",
        help="Optional SOCKS5/HTTP proxy for private Foundry endpoints (e.g. socks5h://127.0.0.1:11082).",
    )
    parser.add_argument(
        "--auth-mode",
        choices=["local-cli", "managed-identity"],
        default="local-cli",
        help="Entra ID credential mode for https://ai.azure.com/.default (default: local-cli).",
    )
    parser.add_argument(
        "--mode",
        choices=["apply", "verify", "list", "dispatch", "runs", "delete"],
        default="apply",
        help="Operation mode (default: apply).",
    )
    parser.add_argument(
        "--routine",
        default="",
        help=(
            "Optional routine name or workflow key filter "
            "(e.g. outside-in-news-scout-routine or news_scout). "
            "Required for dispatch and runs."
        ),
    )
    parser.add_argument(
        "--input",
        default=None,
        help=(
            "Optional string/JSON input override for --mode dispatch "
            "(passed as Responses API input string, e.g. '{\"max_items\": 1}')."
        ),
    )
    parser.add_argument(
        "--wait-seconds",
        type=float,
        default=0.0,
        help="Optional polling timeout in seconds for --mode dispatch to reach a terminal run phase.",
    )
    state_group = parser.add_mutually_exclusive_group()
    state_group.add_argument(
        "--enabled",
        action="store_true",
        help="Ensure routines are enabled during apply/verify (default).",
    )
    state_group.add_argument(
        "--disabled",
        action="store_true",
        help="Ensure routines are disabled during apply/verify.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output to stdout.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return asyncio.run(run_cli(args))


if __name__ == "__main__":
    raise SystemExit(main())
