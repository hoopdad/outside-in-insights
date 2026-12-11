"""Auto-approval verification engine for Trusted Site Scout.

Implements three deterministic trust-promotion rules while preserving SSRF and
anti-slop / anti-plagiarism guardrails:

1. **`.gov` Domain Verification (`is_verified_gov_domain`):**
   Strictly validates normalized ASCII registrable hostnames ending in `.gov`
   (rejecting spoofs like `mygov.com`, `sec.gov.attacker.com`, `gov.example.org`,
   IP literals, and punycode IDN spoofs).
2. **Fortune 500 TLS Certificate <-> `.gov` Corporate Filing Match (`verify_fortune500_ssl_against_gov_filing`):**
   Matches a curated Fortune 500 corporate domain registry against a strictly
   verified TLS peer certificate's Subject Organization (`O`) AND an official
   `.gov` corporate filing (e.g. SEC EDGAR via Web IQ).
3. **Trusted Parent `trust_linked_sites` Propagation (`evaluate_site_auto_approval`):**
   Automatically promotes public HTTPS candidates discovered via outbound links
   from a trusted parent site whose `trust_linked_sites` flag is enabled.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from outside_in_agents.helpers.auth import sandbox_ssl_context
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import AutoApprovalRule, SiteRecord
from outside_in_agents.helpers.web_crawler import UnsafeUrlError, validate_public_url

_DNS_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")

_CORPORATE_STOP_TOKENS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "of",
        "inc",
        "incorporated",
        "corp",
        "corporation",
        "co",
        "cos",
        "company",
        "companies",
        "llc",
        "llp",
        "lp",
        "ltd",
        "limited",
        "plc",
        "nv",
        "sa",
        "ag",
        "group",
        "holdings",
        "holding",
        "international",
        "global",
        "financial",
        "services",
        "insurance",
        "mutual",
        "national",
        "american",
        "us",
        "usa",
    }
)


@dataclass(frozen=True, slots=True)
class TLSCertificateInfo:
    """Parsed metadata from a verified peer TLS certificate."""

    hostname: str
    organization: str | None = None
    common_name: str | None = None
    san_dns_names: tuple[str, ...] = ()
    issuer_org: str | None = None
    verified: bool = True


@dataclass(frozen=True, slots=True)
class Fortune500Entry:
    """Curated Fortune 500 corporate identity and canonical domain record."""

    company_name: str
    domains: tuple[str, ...]
    legal_entity_tokens: frozenset[str]


@dataclass(frozen=True, slots=True)
class AutoApprovalCheck:
    """Structured outcome from evaluating a candidate site's auto-approval eligibility."""

    eligible: bool
    rule: AutoApprovalRule | None = None
    reason: str = ""
    ssl_cert_org: str | None = None
    gov_filing_reference: str | None = None
    trusted_via_parent_site_id: str | None = None
    trusted_via_parent_name: str | None = None
    trust_depth: int = 0


FORTUNE_500_COMPANIES: tuple[Fortune500Entry, ...] = (
    # Insurance, Reinsurance & Risk Advisory leaders
    Fortune500Entry(
        "Berkshire Hathaway Inc.", ("berkshirehathaway.com",), frozenset({"berkshire", "hathaway"})
    ),
    Fortune500Entry("Chubb Limited", ("chubb.com",), frozenset({"chubb"})),
    Fortune500Entry("The Travelers Companies, Inc.", ("travelers.com",), frozenset({"travelers"})),
    Fortune500Entry("The Progressive Corporation", ("progressive.com",), frozenset({"progressive"})),
    Fortune500Entry("The Allstate Corporation", ("allstate.com",), frozenset({"allstate"})),
    Fortune500Entry("MetLife, Inc.", ("metlife.com",), frozenset({"metlife"})),
    Fortune500Entry("Prudential Financial, Inc.", ("prudential.com",), frozenset({"prudential"})),
    Fortune500Entry(
        "American International Group, Inc.", ("aig.com",), frozenset({"aig", "american", "international"})
    ),
    Fortune500Entry(
        "The Hartford Financial Services Group, Inc.", ("thehartford.com",), frozenset({"hartford"})
    ),
    Fortune500Entry(
        "Liberty Mutual Holding Company Inc.",
        ("libertymutual.com", "libertymutualgroup.com"),
        frozenset({"liberty"}),
    ),
    Fortune500Entry(
        "Marsh & McLennan Companies, Inc.",
        ("marshmclennan.com", "marsh.com"),
        frozenset({"marsh", "mclennan"}),
    ),
    Fortune500Entry("Aon plc", ("aon.com",), frozenset({"aon"})),
    Fortune500Entry(
        "State Farm Mutual Automobile Insurance Company", ("statefarm.com",), frozenset({"state", "farm"})
    ),
    Fortune500Entry("USAA", ("usaa.com",), frozenset({"usaa"})),
    Fortune500Entry("Nationwide Mutual Insurance Company", ("nationwide.com",), frozenset({"nationwide"})),
    Fortune500Entry("Aflac Incorporated", ("aflac.com",), frozenset({"aflac"})),
    Fortune500Entry("Principal Financial Group, Inc.", ("principal.com",), frozenset({"principal"})),
    Fortune500Entry("Assurant, Inc.", ("assurant.com",), frozenset({"assurant"})),
    Fortune500Entry("W. R. Berkley Corporation", ("berkley.com", "wrberkley.com"), frozenset({"berkley"})),
    Fortune500Entry("Markel Group Inc.", ("markel.com",), frozenset({"markel"})),
    # Technology & Cloud
    Fortune500Entry("Microsoft Corporation", ("microsoft.com",), frozenset({"microsoft"})),
    Fortune500Entry("Apple Inc.", ("apple.com",), frozenset({"apple"})),
    Fortune500Entry("Alphabet Inc.", ("abc.xyz", "google.com"), frozenset({"alphabet", "google"})),
    Fortune500Entry("Amazon.com, Inc.", ("amazon.com", "aboutamazon.com"), frozenset({"amazon"})),
    Fortune500Entry("Meta Platforms, Inc.", ("meta.com",), frozenset({"meta", "platforms"})),
    Fortune500Entry("NVIDIA Corporation", ("nvidia.com",), frozenset({"nvidia"})),
    Fortune500Entry(
        "International Business Machines Corporation",
        ("ibm.com",),
        frozenset({"ibm", "business", "machines"}),
    ),
    Fortune500Entry("Cisco Systems, Inc.", ("cisco.com",), frozenset({"cisco"})),
    Fortune500Entry("Oracle Corporation", ("oracle.com",), frozenset({"oracle"})),
    Fortune500Entry("Salesforce, Inc.", ("salesforce.com",), frozenset({"salesforce"})),
    # Banking & Financial Services
    Fortune500Entry(
        "JPMorgan Chase & Co.", ("jpmorganchase.com", "jpmorgan.com"), frozenset({"jpmorgan", "chase"})
    ),
    Fortune500Entry("Bank of America Corporation", ("bankofamerica.com",), frozenset({"bank", "america"})),
    Fortune500Entry("Citigroup Inc.", ("citigroup.com", "citi.com"), frozenset({"citigroup", "citi"})),
    Fortune500Entry("Wells Fargo & Company", ("wellsfargo.com",), frozenset({"wells", "fargo"})),
    Fortune500Entry("The Goldman Sachs Group, Inc.", ("goldmansachs.com",), frozenset({"goldman", "sachs"})),
    Fortune500Entry("Morgan Stanley", ("morganstanley.com",), frozenset({"morgan", "stanley"})),
    # Healthcare & Life Sciences
    Fortune500Entry(
        "UnitedHealth Group Incorporated", ("unitedhealthgroup.com", "uhc.com"), frozenset({"unitedhealth"})
    ),
    Fortune500Entry("Elevance Health, Inc.", ("elevancehealth.com",), frozenset({"elevance"})),
    Fortune500Entry("The Cigna Group", ("thecignagroup.com", "cigna.com"), frozenset({"cigna"})),
    Fortune500Entry("CVS Health Corporation", ("cvshealth.com", "cvs.com"), frozenset({"cvs"})),
    # Retail, Energy & Industrials
    Fortune500Entry("Walmart Inc.", ("walmart.com", "corporate.walmart.com"), frozenset({"walmart"})),
    Fortune500Entry("Costco Wholesale Corporation", ("costco.com",), frozenset({"costco"})),
    Fortune500Entry(
        "Exxon Mobil Corporation", ("exxonmobil.com",), frozenset({"exxon", "mobil", "exxonmobil"})
    ),
    Fortune500Entry("Chevron Corporation", ("chevron.com",), frozenset({"chevron"})),
    Fortune500Entry("Ford Motor Company", ("ford.com",), frozenset({"ford"})),
    Fortune500Entry("General Motors Company", ("gm.com",), frozenset({"general", "motors"})),
    Fortune500Entry("The Boeing Company", ("boeing.com",), frozenset({"boeing"})),
    Fortune500Entry(
        "Lockheed Martin Corporation", ("lockheedmartin.com",), frozenset({"lockheed", "martin"})
    ),
    Fortune500Entry("Honeywell International Inc.", ("honeywell.com",), frozenset({"honeywell"})),
    Fortune500Entry("Caterpillar Inc.", ("caterpillar.com", "cat.com"), frozenset({"caterpillar"})),
    Fortune500Entry(
        "GE Aerospace", ("geaerospace.com", "ge.com"), frozenset({"ge", "aerospace", "electric"})
    ),
)


def extract_normalized_hostname(domain_or_url: str) -> str | None:
    """Extract a clean ASCII lowercase hostname from a domain or HTTP(S) URL, or None if invalid."""
    raw = (domain_or_url or "").strip()
    if not raw or any(ch.isspace() or ord(ch) < 32 for ch in raw):
        return None
    if not raw.isascii():
        return None

    if "://" in raw:
        parsed = urlparse(raw)
        if parsed.scheme.lower() not in {"http", "https"}:
            return None
        if parsed.username or parsed.password:
            return None
        host = (parsed.hostname or "").strip().lower().rstrip(".")
    else:
        if "@" in raw or "/" in raw or "\\" in raw or "?" in raw or "#" in raw:
            return None
        if ":" in raw:
            return None
        host = raw.lower().rstrip(".")

    if not host:
        return None

    # Reject raw IP literals.
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return None

    labels = host.split(".")
    if len(labels) < 2:
        return None
    for label in labels:
        # Reject punycode/IDN spoofs and malformed DNS labels.
        if label.startswith("xn--") or not _DNS_LABEL_RE.fullmatch(label):
            return None
    return host


def is_verified_gov_domain(domain_or_url: str) -> bool:
    """Strictly verify that a domain or URL belongs to an authentic `.gov` hostname.

    Accepts `sec.gov`, `www.fema.gov`, `ready.gov`, `treasury.gov`, `nist.gov`, `noaa.gov`.
    Rejects lookalikes such as `mygov.com`, `sec.gov.attacker.com`, `gov.example.org`,
    `xn--...gov`, bare `gov`, non-HTTP(S) schemes, credentials, and IP literals.
    """
    host = extract_normalized_hostname(domain_or_url)
    if not host:
        return False
    labels = host.split(".")
    return len(labels) >= 2 and labels[-1] == "gov"


def lookup_fortune500_company(domain_or_url: str) -> Fortune500Entry | None:
    """Match a normalized public hostname against the curated Fortune 500 corporate registry."""
    host = extract_normalized_hostname(domain_or_url)
    if not host:
        return None
    for entry in FORTUNE_500_COMPANIES:
        for canonical in entry.domains:
            if host == canonical or host.endswith(f".{canonical}"):
                return entry
    return None


def normalize_legal_org_tokens(name: str) -> set[str]:
    """Normalize a corporate legal entity name into lowercase root identifier tokens."""
    tokens = re.findall(r"[a-z0-9]{2,}", (name or "").lower())
    filtered = {tok for tok in tokens if tok not in _CORPORATE_STOP_TOKENS}
    return filtered or set(tokens)


def _hostname_matches_san(hostname: str, pattern: str) -> bool:
    host = hostname.lower().rstrip(".")
    pat = (pattern or "").strip().lower().rstrip(".")
    if not pat:
        return False
    if pat == host:
        return True
    if pat.startswith("*.") and len(pat) > 2:
        suffix = pat[2:]
        if host.endswith(f".{suffix}") and host.count(".") == suffix.count(".") + 1:
            return True
    return False


def cert_matches_company_and_domain(
    cert: TLSCertificateInfo,
    entry: Fortune500Entry,
    hostname: str,
) -> bool:
    """Verify TLS certificate validity, domain SAN/CN binding, and legal organization match."""
    if not cert.verified:
        return False

    # 1. Hostname must match certificate SAN DNS names (or CN when SANs absent).
    names_to_check = list(cert.san_dns_names)
    if not names_to_check and cert.common_name:
        names_to_check = [cert.common_name]
    if names_to_check and not any(_hostname_matches_san(hostname, pat) for pat in names_to_check):
        return False

    # 2. Organization-validated Subject `O=` must be present and match registered legal tokens.
    if not cert.organization or not cert.organization.strip():
        return False
    org_tokens = normalize_legal_org_tokens(cert.organization)
    expected_tokens = set(entry.legal_entity_tokens)
    if not org_tokens or not (org_tokens & expected_tokens):
        return False

    # Require multi-token entities with distinct core words (e.g. "bank"+"america", "wells"+"fargo",
    # "state"+"farm", "general"+"motors") not to falsely match on a single generic word.
    ambiguous_singletons = {"bank", "america", "general", "state", "electric", "business", "machines"}
    overlap = org_tokens & expected_tokens
    return not (overlap.issubset(ambiguous_singletons) and len(overlap) < 2)


def inspect_tls_certificate(
    hostname: str,
    *,
    port: int = 443,
    timeout_s: float = 5.0,
    allow_direct_internet: bool = True,
    resolve_dns: bool = True,
) -> TLSCertificateInfo | None:
    """Inspect a public HTTPS host's verified TLS peer certificate (strict CA & SSRF checks)."""
    if not allow_direct_internet:
        return None

    host = extract_normalized_hostname(hostname)
    if not host:
        return None
    try:
        validate_public_url(f"https://{host}", resolve_dns=resolve_dns)
    except UnsafeUrlError:
        return None

    ssl_ctx = sandbox_ssl_context()
    try:
        with (
            socket.create_connection((host, port), timeout=timeout_s) as raw_sock,
            ssl_ctx.wrap_socket(raw_sock, server_hostname=host) as tls_sock,
        ):
            peer_cert = tls_sock.getpeercert()
    except OSError:
        return None

    if not peer_cert:
        return None

    subject_map: dict[str, str] = {}
    for rdn in peer_cert.get("subject") or ():
        for key, value in rdn:
            subject_map[str(key)] = str(value)

    issuer_map: dict[str, str] = {}
    for rdn in peer_cert.get("issuer") or ():
        for key, value in rdn:
            issuer_map[str(key)] = str(value)

    san_dns = tuple(
        str(val) for kind, val in (peer_cert.get("subjectAltName") or ()) if str(kind).upper() == "DNS"
    )
    return TLSCertificateInfo(
        hostname=host,
        organization=subject_map.get("organizationName"),
        common_name=subject_map.get("commonName"),
        san_dns_names=san_dns,
        issuer_org=issuer_map.get("organizationName"),
        verified=True,
    )


async def verify_gov_corporate_filing(
    company_name: str,
    domain: str,
    *,
    web_tools: Any = None,
    filing_evidence: list[dict[str, Any]] | None = None,
) -> tuple[bool, str | None, set[str]]:
    """Verify corporate entity presence on an official `.gov` filing (e.g. SEC EDGAR)."""
    hits: list[dict[str, Any]] = list(filing_evidence or [])
    if not hits and web_tools is not None and hasattr(web_tools, "search_web_iq"):
        try:
            raw = await web_tools.search_web_iq(
                query=f'site:sec.gov "{company_name}" EDGAR 10-K "{domain}"',
                domain="sec.gov",
                top=3,
            )
            parsed = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(parsed, list):
                hits = [h for h in parsed if isinstance(h, dict)]
        except Exception:
            hits = []

    expected_tokens = normalize_legal_org_tokens(company_name)
    for hit in hits:
        filing_url = str(hit.get("url") or "").strip()
        if not filing_url or not is_verified_gov_domain(filing_url):
            continue
        filing_text = " ".join(
            str(hit.get(field) or "") for field in ("entity_name", "title", "snippet", "content")
        )
        filing_tokens = normalize_legal_org_tokens(filing_text)
        if expected_tokens and (filing_tokens & expected_tokens):
            return True, filing_url, filing_tokens

    return False, None, set()


async def verify_fortune500_ssl_against_gov_filing(
    domain_or_url: str,
    *,
    settings: Settings | None = None,
    web_tools: Any = None,
    cert_info: TLSCertificateInfo | None = None,
    filing_evidence: list[dict[str, Any]] | None = None,
) -> AutoApprovalCheck:
    """Verify a Fortune 500 domain via TLS Subject Organization matched against a `.gov` filing."""
    host = extract_normalized_hostname(domain_or_url)
    if not host:
        return AutoApprovalCheck(eligible=False, reason="Invalid or non-public hostname.")

    entry = lookup_fortune500_company(host)
    if entry is None:
        return AutoApprovalCheck(
            eligible=False,
            reason=f"Hostname '{host}' is not in the curated Fortune 500 corporate registry.",
        )

    cert = cert_info
    if cert is None:
        allow_direct = settings.allow_direct_internet if settings is not None else False
        cert = await asyncio.to_thread(
            inspect_tls_certificate,
            host,
            allow_direct_internet=allow_direct,
        )

    if cert is None:
        return AutoApprovalCheck(
            eligible=False,
            reason=(
                f"Fortune 500 domain '{host}' could not be TLS-verified "
                "(direct inspection disabled or handshake unavailable)."
            ),
        )

    if not cert_matches_company_and_domain(cert, entry, host):
        return AutoApprovalCheck(
            eligible=False,
            ssl_cert_org=cert.organization,
            reason=(
                f"TLS certificate organization '{cert.organization or 'missing'}' did not match "
                f"registered Fortune 500 entity '{entry.company_name}' for '{host}'."
            ),
        )

    filing_ok, filing_ref, filing_tokens = await verify_gov_corporate_filing(
        entry.company_name,
        host,
        web_tools=web_tools,
        filing_evidence=filing_evidence,
    )
    if not filing_ok or not filing_ref:
        return AutoApprovalCheck(
            eligible=False,
            ssl_cert_org=cert.organization,
            reason=(
                f"No matching .gov corporate filing confirmed '{entry.company_name}' "
                f"(TLS org '{cert.organization}')."
            ),
        )

    cert_tokens = normalize_legal_org_tokens(cert.organization or "")
    shared_cert_filing = cert_tokens & filing_tokens & set(entry.legal_entity_tokens)
    if not shared_cert_filing:
        return AutoApprovalCheck(
            eligible=False,
            ssl_cert_org=cert.organization,
            gov_filing_reference=filing_ref,
            reason=(
                f"TLS certificate organization '{cert.organization}' did not match the legal entity "
                f"in .gov corporate filing ({filing_ref})."
            ),
        )

    return AutoApprovalCheck(
        eligible=True,
        rule="fortune500_ssl_gov_filing",
        reason=(
            f"Fortune 500 company '{entry.company_name}' verified via TLS certificate org "
            f"'{cert.organization}' matching .gov corporate filing ({filing_ref})."
        ),
        ssl_cert_org=cert.organization,
        gov_filing_reference=filing_ref,
    )


def count_parent_linked_trusted_sites(
    parent_site_id: str,
    existing_sites: Iterable[SiteRecord] | None,
) -> int:
    """Count existing trusted sites that were auto-approved via `parent_site_id`."""
    if not parent_site_id or existing_sites is None:
        return 0
    return sum(
        1
        for site in existing_sites
        if site.status == "trusted" and site.trusted_via_parent_site_id == parent_site_id
    )


async def evaluate_site_auto_approval(
    url: str,
    *,
    parent_site: SiteRecord | None = None,
    settings: Settings | None = None,
    web_tools: Any = None,
    cert_info: TLSCertificateInfo | None = None,
    filing_evidence: list[dict[str, Any]] | None = None,
    existing_sites: list[SiteRecord] | None = None,
    max_trust_propagation_depth: int | None = None,
    max_linked_sites_per_parent: int | None = None,
) -> AutoApprovalCheck:
    """Evaluate all three auto-approval rules in priority order (.gov -> Fortune 500 -> Trusted Parent)."""
    try:
        safe_url = validate_public_url(url, resolve_dns=False)
    except UnsafeUrlError as exc:
        return AutoApprovalCheck(eligible=False, reason=f"Blocked by SSRF guard: {exc}")

    # Rule 1: Verified official U.S. government (.gov) domain.
    if is_verified_gov_domain(safe_url):
        host = extract_normalized_hostname(safe_url) or safe_url
        return AutoApprovalCheck(
            eligible=True,
            rule="gov_domain",
            reason=f"Verified official U.S. government (.gov) domain '{host}'.",
            trust_depth=0,
        )

    # Rule 2: Fortune 500 TLS certificate Organization matched against a `.gov` corporate filing.
    f500_check = await verify_fortune500_ssl_against_gov_filing(
        safe_url,
        settings=settings,
        web_tools=web_tools,
        cert_info=cert_info,
        filing_evidence=filing_evidence,
    )
    if f500_check.eligible:
        return f500_check

    # Rule 3: Outbound link discovered from a trusted parent with `trust_linked_sites=True`,
    # strictly bounded by trust propagation depth and per-parent fan-out cap.
    depth_limit = (
        max_trust_propagation_depth
        if max_trust_propagation_depth is not None
        else (settings.max_trust_propagation_depth if settings is not None else 1)
    )
    fanout_limit = (
        max_linked_sites_per_parent
        if max_linked_sites_per_parent is not None
        else (settings.max_linked_sites_per_parent if settings is not None else 10)
    )

    parent_downgrade_reason: str | None = None
    if parent_site is not None and parent_site.status == "trusted" and parent_site.trust_linked_sites:
        parsed = urlparse(safe_url)
        if parsed.scheme.lower() == "https":
            if parent_site.trust_depth >= depth_limit:
                parent_downgrade_reason = (
                    f"Parent '{parent_site.name}' is at trust depth {parent_site.trust_depth} "
                    f"(max_trust_propagation_depth={depth_limit}); "
                    "downgraded from auto-approval to owner review."
                )
            else:
                linked_count = count_parent_linked_trusted_sites(parent_site.id, existing_sites)
                if linked_count >= fanout_limit:
                    parent_downgrade_reason = (
                        f"Parent '{parent_site.name}' already has {linked_count} parent-linked trusted "
                        f"site(s) (max_linked_sites_per_parent={fanout_limit}); "
                        "downgraded from auto-approval to owner review."
                    )
                else:
                    return AutoApprovalCheck(
                        eligible=True,
                        rule="linked_from_trusted_parent",
                        reason=(
                            f"Auto-approved because trusted parent '{parent_site.name}' has "
                            "'Trust sites linked by this site' enabled "
                            f"(trust_depth={parent_site.trust_depth + 1})."
                        ),
                        trusted_via_parent_site_id=parent_site.id,
                        trusted_via_parent_name=parent_site.name,
                        trust_depth=parent_site.trust_depth + 1,
                    )

    return AutoApprovalCheck(
        eligible=False,
        ssl_cert_org=f500_check.ssl_cert_org,
        gov_filing_reference=f500_check.gov_filing_reference,
        reason=(
            parent_downgrade_reason
            or "Candidate does not match an automatic trust rule; surfaced for owner review."
        ),
    )
