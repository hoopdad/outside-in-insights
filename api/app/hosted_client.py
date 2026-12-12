"""Client for invoking Foundry Hosted Agents over Private Link.

Calls the Foundry Hosted Agents Invocations protocol endpoint:
  POST {project_endpoint}/agents/{agent_name}/endpoint/protocols/invocations?api-version=v1

Authentication uses Microsoft Entra ID bearer tokens exclusively (never API keys),
TLS verification uses `_sandbox_ssl_context()`, and outbound HTTP uses `trust_env=False`
and `follow_redirects=False`.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

import httpx
from azure.core.credentials_async import AsyncTokenCredential
from outside_in_agents.helpers.auth import AI_FOUNDRY_SCOPE, get_entra_credential
from outside_in_agents.helpers.config import Settings

from .security import _sandbox_ssl_context

logger = logging.getLogger(__name__)

INVOCATIONS_API_VERSION = "v1"
MAX_RESPONSE_BYTES = 4 * 1024 * 1024

_AGENT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_PROJECT_ENDPOINT_RE = re.compile(
    r"^https://[a-z0-9-]+\.services\.ai\.azure\.com/api/projects/[A-Za-z0-9._-]{1,128}$"
)


class HostedAgentError(RuntimeError):
    """Structured error raised when invoking a Foundry Hosted Agent fails.

    Never embeds bearer tokens, raw authorization headers, or internal stack traces.
    """

    def __init__(
        self,
        message: str,
        *,
        agent_name: str = "",
        status_code: int | None = None,
        code: str = "hosted_agent_error",
    ) -> None:
        super().__init__(message)
        self.agent_name = agent_name
        self.status_code = status_code
        self.code = code


TokenProvider = Callable[[str], Awaitable[str]]


class HostedAgentClient:
    """Async HTTP client for Microsoft Foundry Hosted Agent invocations."""

    def __init__(
        self,
        settings: Settings,
        *,
        timeout: httpx.Timeout | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        token_provider: TokenProvider | None = None,
    ) -> None:
        self._settings = settings
        self._timeout = timeout or httpx.Timeout(
            connect=10.0, read=300.0, write=15.0, pool=10.0
        )
        self._transport = transport
        self._token_provider = token_provider
        self._credential: AsyncTokenCredential | None = None
        self._client: httpx.AsyncClient | None = None

    @property
    def configured(self) -> bool:
        endpoint = (self._settings.foundry_project_endpoint or "").strip().rstrip("/")
        return bool(_PROJECT_ENDPOINT_RE.fullmatch(endpoint))

    def build_invocations_url(self, agent_name: str) -> str:
        endpoint = (self._settings.foundry_project_endpoint or "").strip().rstrip("/")
        if not endpoint:
            raise HostedAgentError(
                "OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT is not configured for hosted workflow execution.",
                agent_name=agent_name,
                code="hosted_config_missing",
            )
        if not _PROJECT_ENDPOINT_RE.fullmatch(endpoint):
            raise HostedAgentError(
                "OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT must match https://<account>.services.ai.azure.com/api/projects/<project>.",
                agent_name=agent_name,
                code="hosted_config_invalid",
            )
        if not _AGENT_NAME_RE.fullmatch(agent_name or ""):
            raise HostedAgentError(
                "Invalid hosted agent name.",
                agent_name=agent_name,
                code="hosted_agent_name_invalid",
            )
        encoded_name = quote(agent_name, safe="")
        return f"{endpoint}/agents/{encoded_name}/endpoint/protocols/invocations?api-version={INVOCATIONS_API_VERSION}"

    async def _get_token(self) -> str:
        if self._token_provider is not None:
            token = await self._token_provider(AI_FOUNDRY_SCOPE)
            if not token:
                raise HostedAgentError(
                    "Failed to acquire Entra ID bearer token.", code="token_unavailable"
                )
            return token

        if self._credential is None:
            try:
                self._credential = get_entra_credential(self._settings)
            except Exception as exc:  # noqa: BLE001 — wrap credential errors without leaking details
                logger.warning(
                    "Entra ID credential initialization failed: %s", type(exc).__name__
                )
                raise HostedAgentError(
                    "Unable to initialize Entra ID credential for Foundry Hosted Agent.",
                    code="credential_error",
                ) from None
        try:
            access_token = await self._credential.get_token(AI_FOUNDRY_SCOPE)
        except Exception as exc:  # noqa: BLE001 — wrap token errors without leaking credentials
            logger.warning(
                "Entra ID token acquisition failed for hosted agent invocation: %s",
                type(exc).__name__,
            )
            raise HostedAgentError(
                "Unable to acquire Entra ID bearer token for Foundry Hosted Agent.",
                code="token_error",
            ) from None
        return access_token.token

    async def _get_http_client(self) -> httpx.AsyncClient:
        if self._client is None:
            kwargs: dict[str, Any] = {
                "timeout": self._timeout,
                "follow_redirects": False,
                "trust_env": False,
                "verify": _sandbox_ssl_context(),
            }
            if self._transport is not None:
                kwargs["transport"] = self._transport
            self._client = httpx.AsyncClient(**kwargs)
        return self._client

    async def invoke(
        self,
        agent_name: str,
        payload: dict[str, Any],
        *,
        max_items: int | None = None,
        facets: list[str] | None = None,
        force: bool | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        """Invoke a deployed Foundry Hosted Agent and return the decoded JSON payload."""
        url = self.build_invocations_url(agent_name)
        token = await self._get_token()
        client = await self._get_http_client()
        request_id = correlation_id or str(uuid.uuid4())
        outbound_payload = dict(payload)
        if max_items is not None:
            outbound_payload["max_items"] = max_items
        if facets is not None:
            outbound_payload["facets"] = facets
        if force is not None:
            outbound_payload["force"] = force
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, application/x-ndjson",
            "x-ms-client-request-id": request_id,
        }
        try:
            from opentelemetry.propagate import inject as otel_inject

            otel_inject(headers)
        except Exception as exc:  # noqa: BLE001 — tracing propagation must never block invocation
            logger.debug("Trace context propagation skipped (%s)", type(exc).__name__)

        try:
            response = await client.post(url, json=outbound_payload, headers=headers)
        except httpx.TimeoutException:
            raise HostedAgentError(
                f"Hosted agent '{agent_name}' timed out while processing request.",
                agent_name=agent_name,
                status_code=504,
                code="hosted_timeout",
            ) from None
        except httpx.HTTPError as exc:
            logger.warning(
                "Hosted agent '%s' transport failure (%s)",
                agent_name,
                type(exc).__name__,
            )
            raise HostedAgentError(
                f"Network error contacting hosted agent '{agent_name}'.",
                agent_name=agent_name,
                status_code=502,
                code="hosted_transport_error",
            ) from None

        if response.status_code >= 400:
            logger.warning(
                "Hosted agent '%s' returned HTTP %s (request_id=%s)",
                agent_name,
                response.status_code,
                request_id,
            )
            raise HostedAgentError(
                f"Hosted agent '{agent_name}' returned HTTP {response.status_code}.",
                agent_name=agent_name,
                status_code=response.status_code,
                code="hosted_http_error",
            )

        raw = response.content
        if len(raw) > MAX_RESPONSE_BYTES:
            raise HostedAgentError(
                f"Hosted agent '{agent_name}' response exceeded maximum allowed size.",
                agent_name=agent_name,
                status_code=502,
                code="hosted_response_too_large",
            )

        content_type = (
            (response.headers.get("content-type") or "")
            .split(";", 1)[0]
            .strip()
            .lower()
        )
        return self._decode_response(agent_name, raw, content_type)

    @staticmethod
    def _decode_response(
        agent_name: str, raw: bytes, content_type: str
    ) -> dict[str, Any]:
        text = raw.decode("utf-8", errors="replace").strip()
        if not text:
            raise HostedAgentError(
                f"Hosted agent '{agent_name}' returned an empty response.",
                agent_name=agent_name,
                status_code=502,
                code="hosted_empty_response",
            )

        if (
            content_type in {"application/x-ndjson", "application/jsonl", "text/plain"}
            and "\n" in text
        ):
            last_data: dict[str, Any] | None = None
            for line in text.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    frame = json.loads(stripped)
                except json.JSONDecodeError:
                    continue
                if not isinstance(frame, dict):
                    continue
                event_name = frame.get("event")
                data = frame.get("data")
                if event_name == "error":
                    detail = (
                        data.get("message")
                        if isinstance(data, dict)
                        else "Hosted agent reported an error."
                    )
                    raise HostedAgentError(
                        str(detail or "Hosted agent reported an error."),
                        agent_name=agent_name,
                        status_code=502,
                        code="hosted_stream_error",
                    )
                if isinstance(data, dict):
                    last_data = data
                else:
                    last_data = frame
            if last_data is not None:
                return last_data
            raise HostedAgentError(
                f"Hosted agent '{agent_name}' stream contained no decodable JSON frames.",
                agent_name=agent_name,
                status_code=502,
                code="hosted_invalid_stream",
            )

        try:
            decoded = json.loads(text)
        except json.JSONDecodeError:
            raise HostedAgentError(
                f"Hosted agent '{agent_name}' returned non-JSON content.",
                agent_name=agent_name,
                status_code=502,
                code="hosted_invalid_json",
            ) from None

        if not isinstance(decoded, dict):
            return {"result": decoded}
        return decoded

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        if self._credential is not None:
            await self._credential.close()
            self._credential = None
