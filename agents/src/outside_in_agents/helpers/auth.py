"""Entra ID authentication and strict sandbox TLS helpers for Outside-in Insights.

All Azure service calls use Microsoft Entra ID tokens (Managed Identity in Azure,
Azure CLI in local development). API keys are intentionally unsupported.
"""

from __future__ import annotations

import os
import ssl
from collections.abc import Awaitable, Callable

import certifi
import httpx
from azure.core.credentials_async import AsyncTokenCredential
from azure.identity.aio import AzureCliCredential, ManagedIdentityCredential

from outside_in_agents.helpers.config import Settings

COGNITIVE_SERVICES_SCOPE = "https://cognitiveservices.azure.com/.default"
AI_FOUNDRY_SCOPE = "https://ai.azure.com/.default"
SEARCH_SCOPE = "https://search.azure.com/.default"
STORAGE_SCOPE = "https://storage.azure.com/.default"

_CLOUD_ENV_MARKERS: tuple[str, ...] = (
    "CONTAINER_APP_NAME",
    "FOUNDRY_AGENT_NAME",
    "WEBSITE_INSTANCE_ID",
    "MSI_ENDPOINT",
    "IDENTITY_ENDPOINT",
    "KUBERNETES_SERVICE_HOST",
)


def detect_cloud_runtime_markers(environ: dict[str, str] | None = None) -> list[str]:
    """Return any active cloud hosting markers detected in the environment."""
    env = os.environ if environ is None else environ
    return [marker for marker in _CLOUD_ENV_MARKERS if env.get(marker, "").strip()]


def sandbox_ssl_context() -> ssl.SSLContext:
    """Build a strict TLS context combining platform CA roots and certifi.

    Foundry Hosted Agent sandboxes inject platform CA certificates via SSL_CERT_FILE
    or SSL_CERT_DIR. Loading certifi on top of ssl.create_default_context() preserves
    sandbox CAs while ensuring public Azure/web roots verify cleanly.
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    ca_bundle = certifi.where()
    if ca_bundle and os.path.isfile(ca_bundle):
        ctx.load_verify_locations(cafile=ca_bundle)
    return ctx


def create_http_client(
    *,
    timeout: float = 30.0,
    follow_redirects: bool = True,
    headers: dict[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """Build an httpx.AsyncClient with trust_env=False and strict sandbox TLS."""
    kwargs: dict[str, object] = {
        "trust_env": False,
        "verify": sandbox_ssl_context(),
        "timeout": httpx.Timeout(timeout),
        "follow_redirects": follow_redirects,
        "headers": headers,
    }
    if transport is not None:
        kwargs["transport"] = transport
    return httpx.AsyncClient(**kwargs)  # type: ignore[arg-type]


def get_entra_credential(
    settings: Settings,
    *,
    environ: dict[str, str] | None = None,
) -> AsyncTokenCredential:
    """Construct the Entra ID async credential for the configured auth_mode.

    In ``local-cli`` mode, fails closed if cloud hosting environment markers are detected
    so local developer credentials can never be requested inside Azure runtimes.
    """
    if settings.auth_mode == "managed-identity":
        if settings.azure_client_id:
            return ManagedIdentityCredential(client_id=settings.azure_client_id)
        return ManagedIdentityCredential()

    if settings.auth_mode == "local-cli":
        markers = detect_cloud_runtime_markers(environ)
        if markers:
            raise RuntimeError(
                "Refusing OUTSIDE_IN_AUTH_MODE=local-cli inside a cloud runtime "
                f"(detected markers: {', '.join(markers)}). Configure OUTSIDE_IN_AUTH_MODE=managed-identity."
            )
        return AzureCliCredential()

    raise ValueError(f"Unsupported auth_mode: {settings.auth_mode!r}")


async def get_bearer_token(
    settings: Settings,
    scope: str,
    *,
    credential: AsyncTokenCredential | None = None,
) -> str:
    """Acquire an Entra ID access token for the requested Azure resource scope."""
    owns_credential = credential is None
    cred = credential if credential is not None else get_entra_credential(settings)
    try:
        token = await cred.get_token(scope)
        return token.token
    finally:
        if owns_credential and hasattr(cred, "close"):
            await cred.close()


def make_async_token_provider(
    settings: Settings,
    scope: str = COGNITIVE_SERVICES_SCOPE,
    *,
    credential: AsyncTokenCredential | None = None,
) -> tuple[Callable[[], Awaitable[str]], AsyncTokenCredential]:
    """Return an async token provider callable suitable for AsyncAzureOpenAI."""
    cred = credential if credential is not None else get_entra_credential(settings)

    async def _provider() -> str:
        access = await cred.get_token(scope)
        return access.token

    return _provider, cred
