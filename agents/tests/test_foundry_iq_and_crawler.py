"""Tests for Foundry IQ / Web IQ payload serialization and SSRF URL guardrails."""

from __future__ import annotations

import pytest

from outside_in_agents.config import Settings
from outside_in_agents.foundry_iq import FoundryIQClient
from outside_in_agents.storage import LocalFileStorageRepository
from outside_in_agents.web_crawler import UnsafeUrlError, validate_public_url


@pytest.mark.asyncio
async def test_web_iq_payload_serialization_and_local_sync(
    stub_settings: Settings,
    seeded_storage: LocalFileStorageRepository,
) -> None:
    client = FoundryIQClient(stub_settings, storage=seeded_storage)
    try:
        payload = client.build_web_iq_payload(
            allowed_domains=[
                "https://www.iii.org/news",
                "content.naic.org",
                "WWW.III.ORG",
                "blocked-farm.example.com",
            ],
            blocked_domains=["https://blocked-farm.example.com/spam"],
        )
        assert payload["name"] == "outside-in-web-iq"
        assert payload["kind"] == "web"
        domains = payload["webParameters"]["domains"]
        allowed_addrs = [d["address"] for d in domains["allowedDomains"]]
        blocked_addrs = [d["address"] for d in domains["blockedDomains"]]

        assert allowed_addrs == ["content.naic.org", "www.iii.org"]
        assert blocked_addrs == ["blocked-farm.example.com"]
        assert all(d["includeSubpages"] is True for d in domains["allowedDomains"])

        sync_result = await client.sync_web_iq_domains(
            allowed_domains=["www.iii.org", "content.naic.org"],
            blocked_domains=["blocked-farm.example.com"],
        )
        assert sync_result["mode"] == "local_registry"
        assert sync_result["synced"] is True

        health = await client.health_check()
        assert health["status"] == "ready"
        assert health["research_kb"] == "outside-in-research-kb"
    finally:
        await client.close()


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "http://127.0.0.1/admin",
        "http://localhost:8080/health",
        "http://169.254.169.254/metadata/instance",
        "http://10.0.0.5/internal",
        "http://192.168.1.10/router",
        "http://172.16.5.4/private",
        "http://[::1]/loopback",
        "https://service.internal/api",
        "https://user:pass@www.iii.org/secret",
        "file:///etc/passwd",
        "ftp://www.iii.org/pub",
        "https://intranet/dashboard",
    ],
)
def test_ssrf_guard_blocks_private_and_invalid_urls(unsafe_url: str) -> None:
    with pytest.raises(UnsafeUrlError):
        validate_public_url(unsafe_url, resolve_dns=False)


def test_ssrf_guard_allows_clean_public_https_urls() -> None:
    assert (
        validate_public_url("https://www.iii.org/news-and-events", resolve_dns=False)
        == "https://www.iii.org/news-and-events"
    )
    assert (
        validate_public_url("https://content.naic.org/newsroom", resolve_dns=False)
        == "https://content.naic.org/newsroom"
    )
