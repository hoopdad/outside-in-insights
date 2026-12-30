"""Security utilities: SSRF-safe public URL validation and TLS trust context."""

from __future__ import annotations

import functools
import ipaddress
import re
import socket
import ssl
from urllib.parse import urlparse

import certifi

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
        "instance-data",
    }
)

_BLOCKED_SUFFIXES = (
    ".local",
    ".localhost",
    ".internal",
    ".corp",
    ".lan",
    ".home",
    ".arpa",
    ".privatelink.blob.core.windows.net",
    ".privatelink.search.windows.net",
    ".privatelink.services.ai.azure.com",
    ".privatelink.openai.azure.com",
)

_HOSTNAME_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class UnsafeURLError(ValueError):
    """Raised when a supplied URL fails public HTTP(S) / SSRF safety validation."""


@functools.lru_cache(maxsize=1)
def _sandbox_ssl_context() -> ssl.SSLContext:
    """Build a TLS context combining OpenSSL defaults (proxy/platform CAs) and certifi CAs.

    Never disables certificate verification and never reads secret values.
    """
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


def _is_non_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


def validate_public_url(raw_url: str, *, resolve_dns: bool = False) -> tuple[str, str]:
    """Validate that *raw_url* is a safe public HTTP/HTTPS URL.

    Returns ``(normalized_url, normalized_domain)`` or raises ``UnsafeURLError``.
    Blocks non-HTTP(S) schemes, embedded credentials, IP literals (including private,
    loopback, link-local, metadata endpoints), localhost/internal hostnames, and
    optionally private DNS resolutions.
    """
    candidate = (raw_url or "").strip()
    if not candidate:
        raise UnsafeURLError("URL must not be empty.")
    if len(candidate) > 2048:
        raise UnsafeURLError("URL exceeds maximum allowed length (2048 characters).")
    if any(ch.isspace() or ord(ch) < 32 for ch in candidate):
        raise UnsafeURLError("URL must not contain whitespace or control characters.")

    parsed = urlparse(candidate)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise UnsafeURLError("URL must use http:// or https:// scheme.")
    if parsed.username or parsed.password:
        raise UnsafeURLError("URL must not contain embedded credentials.")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise UnsafeURLError("URL must include a valid public hostname.")

    # Reject any raw IP literal (IPv4, IPv6, decimal/hex/octal encoded IPv4, link-local, etc.)
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if _is_non_public_ip(ip):
            raise UnsafeURLError(
                "Private, loopback, link-local, or non-public IP addresses are not allowed."
            )
        raise UnsafeURLError(
            "Direct IP address URLs are not allowed; provide a public domain name."
        )

    # Also reject numeric-only dotted/integer IPv4 encodings like http://2130706433 or http://0x7f000001
    if re.fullmatch(
        r"(?:0x[0-9a-f]+|0[0-7]+|\d+)(?:\.(?:0x[0-9a-f]+|0[0-7]+|\d+)){0,3}", host
    ):
        raise UnsafeURLError("Numeric IP address encodings are not allowed.")

    if host in _BLOCKED_HOSTNAMES or any(
        host.endswith(suffix) for suffix in _BLOCKED_SUFFIXES
    ):
        raise UnsafeURLError("Local or internal hostnames are not allowed.")

    labels = host.split(".")
    if len(labels) < 2 or not all(
        _HOSTNAME_LABEL_RE.fullmatch(label) for label in labels
    ):
        raise UnsafeURLError("URL must contain a valid public domain name.")
    if labels[-1].isdigit():
        raise UnsafeURLError("Top-level domain must be alphabetic.")

    if parsed.port is not None and parsed.port not in {80, 443}:
        raise UnsafeURLError(
            "Only standard HTTP (80) and HTTPS (443) ports are allowed."
        )

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(
                host,
                parsed.port or (443 if scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror:
            infos = []
        for info in infos:
            addr_str = info[4][0]
            try:
                resolved_ip = ipaddress.ip_address(addr_str)
            except ValueError:
                continue
            if _is_non_public_ip(resolved_ip):
                raise UnsafeURLError("Hostname resolves to a non-public IP address.")

    domain = host[4:] if host.startswith("www.") and len(host) > 4 else host
    path = parsed.path or "/"
    normalized = f"{scheme}://{host}{f':{parsed.port}' if parsed.port else ''}{path}"
    if parsed.query:
        normalized = f"{normalized}?{parsed.query}"
    return normalized, domain
