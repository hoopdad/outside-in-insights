"""Deterministic claim-level citation validator and pure offline URL/domain helpers.

Zero network, HTTP, OpenAI, or crawler imports — safe to import from the strictly
offline Research Author and Podcast Producer workflows.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, Field, ValidationError

from outside_in_agents.helpers.models import (
    ClaimCitation,
    EvidenceRecord,
    EvidenceSummaryRef,
)

_DOT_SENTINEL = "\u0000"

# Abbreviations whose trailing period should NOT split a sentence.
_COMMON_ABBREVS: tuple[str, ...] = (
    "Inc",
    "Corp",
    "Ltd",
    "Co",
    "LLC",
    "Rep",
    "Sen",
    "Gov",
    "Dr",
    "Mr",
    "Mrs",
    "Ms",
    "Prof",
    "St",
    "Jr",
    "Sr",
    "vs",
    "No",
    "Nos",
    "Sec",
    "Art",
    "Vol",
    "Ch",
    "Fig",
    "Est",
    "Approx",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Sept",
    "Oct",
    "Nov",
    "Dec",
)

_COMMON_ABBREV_RE = re.compile(
    r"\b(" + "|".join(_COMMON_ABBREVS) + r")\.",
    flags=re.IGNORECASE,
)
_MULTI_DOT_ABBREV_RE = re.compile(r"\b(?:[A-Za-z]\.){2,}")
_SENATE_BILL_RE = re.compile(r"\bS\.(?=\s+\d)")
_DECIMAL_RE = re.compile(r"(?<=\d)\.(?=\d)")
_SENTENCE_SPLIT_RE = re.compile(r'(?<=[.!?])(?:["\')\]\u201d\u2019]*)\s+')

_MD_HEADING_RE = re.compile(r"^\s*#{1,6}\s+.*$")
_MD_DIVIDER_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
_MD_LIST_PREFIX_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_EMPHASIS_RE = re.compile(r"[*_`~]+")
_NON_ALNUM_SPACE_RE = re.compile(r"[^a-z0-9\s]+")
_ALLOWED_URL_SCHEMES: frozenset[str] = frozenset({"http", "https"})


def canonicalize_host(url_or_domain: str) -> str:
    """Return lowercase hostname without trailing dot or port, or empty string if invalid.

    Rejects malformed URLs (bad ports, invalid IPv6 brackets, embedded credentials) and
    any explicit scheme outside ``http`` / ``https``.
    """
    raw = (url_or_domain or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw:
        try:
            parsed = urlsplit(raw)
            if parsed.scheme not in _ALLOWED_URL_SCHEMES:
                return ""
            if parsed.username is not None or parsed.password is not None:
                return ""
            _ = parsed.port
            host = parsed.hostname or ""
        except ValueError:
            return ""
    else:
        host_part = raw.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        if not host_part or "@" in host_part:
            return ""
        try:
            parsed = urlsplit(f"https://{host_part}")
            _ = parsed.port
            host = parsed.hostname or ""
        except ValueError:
            return ""
    return host.strip().rstrip(".")


def strip_www(host: str) -> str:
    """Strip a single leading ``www.`` prefix from a hostname."""
    cleaned = (host or "").strip().lower().rstrip(".")
    return cleaned[4:] if cleaned.startswith("www.") else cleaned


def normalize_domain_name(value: str) -> str:
    """Return canonical apex/subdomain hostname with any leading ``www.`` removed."""
    return strip_www(canonicalize_host(value))


def is_domain_trusted(
    url_or_domain: str,
    trusted_domains: Sequence[str],
) -> tuple[bool, str | None]:
    """Subdomain-aware trusted-domain check.

    Matches when ``host == base`` or ``host.endswith('.' + base)`` where
    ``base = strip_www(canonicalize_host(trusted_domain))``. Rejects lookalikes
    such as ``not-naic.org`` and ``naic.org.evil.com``, malformed URLs, and
    any explicit non-HTTP(S) URL scheme (e.g. ``javascript://``). Prefers the
    most specific matching trusted domain (longest ``base``).
    """
    raw = (url_or_domain or "").strip()
    if not raw:
        return False, None
    if "://" in raw:
        try:
            parsed = urlsplit(raw)
            if parsed.scheme.lower() not in _ALLOWED_URL_SCHEMES:
                return False, None
            _ = parsed.port
        except ValueError:
            return False, None
    host = canonicalize_host(raw)
    if not host:
        return False, None

    best_match: str | None = None
    best_base_len = -1
    for td in trusted_domains:
        base = strip_www(canonicalize_host(td))
        if not base:
            continue
        if (host == base or host.endswith(f".{base}")) and len(base) > best_base_len:
            best_match = td
            best_base_len = len(base)

    if best_match is not None:
        return True, best_match
    return False, None


def normalize_url_for_citation_match(url: str, *, strip_utm: bool = False) -> str:
    """Normalize an HTTP(S) URL for deterministic citation and deduplication matching.

    Lowercases scheme and host, removes default ports (``:80``/``:443``), drops
    ``#fragment``, strips trailing ``/`` from path, and normalizes query params.
    Returns ``""`` on malformed URLs (bad port, invalid IPv6 brackets, etc.) or
    any scheme outside ``http`` / ``https``. When ``strip_utm=True``, drops
    ``utm_*`` tracking parameters (used for deduplication and as a secondary
    fallback for citation matching when search providers append
    ``?utm_source=openai``).
    """
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    try:
        parsed = urlsplit(cleaned)
        scheme = parsed.scheme.lower()
        if "://" in cleaned and scheme not in _ALLOWED_URL_SCHEMES:
            return ""
        if scheme not in _ALLOWED_URL_SCHEMES:
            return ""
        if parsed.username is not None or parsed.password is not None:
            return ""
        host = (parsed.hostname or "").lower().rstrip(".")
        if not host:
            return ""
        port = parsed.port
    except ValueError:
        return ""

    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    formatted_host = f"[{host}]" if ":" in host else host
    netloc = f"{formatted_host}:{port}" if port is not None else formatted_host

    path = parsed.path.rstrip("/")
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    if strip_utm:
        query_pairs = [(k, v) for k, v in query_pairs if not k.lower().startswith("utm_")]
    query_pairs.sort()
    query = urlencode(query_pairs, doseq=True)

    return urlunsplit((scheme, netloc, path, query, ""))


def compute_evidence_dedupe_key(url: str, claim: str) -> str:
    """Compute SHA-256 deduplication key from UTM-stripped normalized URL and folded claim."""
    normalized_url = normalize_url_for_citation_match(url, strip_utm=True) or (url or "").strip().lower()
    normalized_claim = " ".join((claim or "").lower().split())
    return hashlib.sha256(f"{normalized_url}|{normalized_claim}".encode()).hexdigest()


class CitationValidationResult(BaseModel):
    """Deterministic pre-eval verification result for claim-level provenance."""

    passed: bool
    issues: list[str] = Field(default_factory=list)
    checked_sentences: int = 0
    referenced_evidence_ids: list[str] = Field(default_factory=list)
    orphaned_evidence_ids: list[str] = Field(default_factory=list)


def _protect_non_sentence_periods(text: str) -> str:
    protected = _DECIMAL_RE.sub(_DOT_SENTINEL, text)
    protected = _MULTI_DOT_ABBREV_RE.sub(lambda m: m.group(0).replace(".", _DOT_SENTINEL), protected)
    protected = _COMMON_ABBREV_RE.sub(lambda m: f"{m.group(1)}{_DOT_SENTINEL}", protected)
    protected = _SENATE_BILL_RE.sub(f"S{_DOT_SENTINEL}", protected)
    return protected


def split_sentences(text: str) -> list[str]:
    """Deterministically split prose/markdown into factual sentences.

    Ignores blank lines, horizontal rules, and pure markdown headings (``# ...``).
    Preserves abbreviations (``U.S.``, ``Inc.``, ``H.R.``, ``S. 123``, etc.) and
    decimals (``$100.5M``, ``1.5%``).
    """
    if not text or not text.strip():
        return []

    blocks: list[str] = []
    paragraph_lines: list[str] = []

    def _flush_paragraph() -> None:
        if paragraph_lines:
            joined = " ".join(paragraph_lines).strip()
            if joined:
                blocks.append(joined)
            paragraph_lines.clear()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or _MD_DIVIDER_RE.match(line) or _MD_HEADING_RE.match(line):
            _flush_paragraph()
            continue
        if _MD_LIST_PREFIX_RE.match(line):
            _flush_paragraph()
            item_text = _MD_LIST_PREFIX_RE.sub("", line, count=1).strip()
            if item_text:
                blocks.append(item_text)
            continue
        paragraph_lines.append(line)
    _flush_paragraph()

    sentences: list[str] = []
    for block in blocks:
        protected = _protect_non_sentence_periods(block)
        for piece in _SENTENCE_SPLIT_RE.split(protected):
            restored = piece.replace(_DOT_SENTINEL, ".").strip()
            if restored and re.search(r"[A-Za-z0-9]", restored):
                sentences.append(restored)
    return sentences


def _normalize_for_match(text: str) -> str:
    """Normalize text for deterministic claim-to-sentence matching (strips markdown formatting)."""
    cleaned = _MD_LIST_PREFIX_RE.sub("", text or "")
    cleaned = _MD_LINK_RE.sub(r"\1", cleaned)
    cleaned = _MD_EMPHASIS_RE.sub("", cleaned)
    cleaned = cleaned.lower()
    cleaned = _NON_ALNUM_SPACE_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())


def _is_sentence_covered(sentence: str, normalized_claim_texts: Sequence[str]) -> bool:
    """Return True when ``sentence`` maps to one or more valid ClaimCitation sentences."""
    norm_sentence = _normalize_for_match(sentence)
    if not norm_sentence:
        return True

    for norm_claim in normalized_claim_texts:
        if not norm_claim:
            continue
        if norm_sentence == norm_claim:
            return True
        if len(norm_sentence) >= 3 and re.search(
            r"(?<!\w)" + re.escape(norm_sentence) + r"(?!\w)", norm_claim
        ):
            return True

    # Residual coverage check: handles cases where a single split sentence spans multiple
    # individually cited claims (e.g., an ambiguous abbreviation boundary).
    residual = norm_sentence
    matched_any = False
    for norm_claim in sorted(normalized_claim_texts, key=len, reverse=True):
        if len(norm_claim) < 3:
            continue
        pattern = r"(?<!\w)" + re.escape(norm_claim) + r"(?!\w)"
        if re.search(pattern, residual):
            residual = re.sub(pattern, " ", residual)
            matched_any = True
    return matched_any and not re.search(r"[a-z0-9]", residual)


def _extract_ref_id(item: EvidenceSummaryRef | dict[str, Any] | str) -> str:
    if isinstance(item, EvidenceSummaryRef):
        return item.id.strip()
    if isinstance(item, dict):
        return str(item.get("id") or "").strip()
    return str(item).strip()


def _coerce_claims(
    claims: Sequence[ClaimCitation | dict[str, Any]],
    issues: list[str],
) -> list[ClaimCitation]:
    parsed: list[ClaimCitation] = []
    for idx, entry in enumerate(claims):
        if isinstance(entry, ClaimCitation):
            parsed.append(entry)
        elif isinstance(entry, dict):
            try:
                parsed.append(ClaimCitation.model_validate(entry))
            except ValidationError as exc:
                issues.append(f"Claim entry #{idx + 1} failed schema validation: {exc.errors()[0]['msg']}.")
        else:
            issues.append(f"Claim entry #{idx + 1} has unsupported type {type(entry).__name__}.")
    return parsed


def _validate_sections_and_claims(
    *,
    sections: Sequence[tuple[str, str]],
    claims: Sequence[ClaimCitation | dict[str, Any]],
    evidence_by_id: dict[str, EvidenceRecord],
    trusted_domains: Sequence[str],
    evidence_refs: Sequence[EvidenceSummaryRef | dict[str, Any] | str] | None = None,
    references: Sequence[EvidenceSummaryRef | dict[str, Any] | str] | None = None,
    require_all_evidence_used: bool = False,
    subject_label: str = "Article",
) -> CitationValidationResult:
    issues: list[str] = []
    parsed_claims = _coerce_claims(claims, issues)

    if not parsed_claims:
        issues.append(f"{subject_label} must include at least one ClaimCitation.")

    referenced_ids: list[str] = []
    referenced_id_set: set[str] = set()
    orphaned_ids: list[str] = []
    orphaned_id_set: set[str] = set()
    checked_untrusted: set[str] = set()

    def _record_orphan(ev_id: str) -> None:
        if ev_id and ev_id not in orphaned_id_set:
            orphaned_id_set.add(ev_id)
            orphaned_ids.append(ev_id)

    valid_claim_texts_by_section: dict[str, list[str]] = {}
    all_valid_claim_texts: list[str] = []

    for idx, claim in enumerate(parsed_claims):
        sentence_text = claim.sentence.strip()
        if not sentence_text:
            issues.append(f"Claim #{idx + 1} has an empty sentence.")
            continue

        cleaned_ids = [ev_id.strip() for ev_id in claim.evidence_ids if ev_id and ev_id.strip()]
        if not cleaned_ids:
            issues.append(f"Claim #{idx + 1} ('{sentence_text[:80]}') has no evidence_ids.")
            continue

        claim_has_known_evidence = False
        for ev_id in cleaned_ids:
            if ev_id not in referenced_id_set:
                referenced_id_set.add(ev_id)
                referenced_ids.append(ev_id)
            ev = evidence_by_id.get(ev_id)
            if ev is None:
                _record_orphan(ev_id)
                issues.append(f"Claim #{idx + 1} references unknown evidence_id '{ev_id}'.")
                continue

            claim_has_known_evidence = True
            url = (ev.url or "").strip()
            trusted, _matched = is_domain_trusted(url, trusted_domains) if url else (False, None)
            if (not url or not trusted) and ev_id not in checked_untrusted:
                checked_untrusted.add(ev_id)
                issues.append(
                    f"Evidence '{ev_id}' resolves to untrusted or missing URL '{url or '<empty>'}'."
                )

        if claim_has_known_evidence:
            norm_claim = _normalize_for_match(sentence_text)
            if norm_claim:
                valid_claim_texts_by_section.setdefault(claim.section, []).append(norm_claim)
                all_valid_claim_texts.append(norm_claim)

    checked_sentences = 0
    for section_name, section_text in sections:
        sentences = split_sentences(section_text)
        section_claims = valid_claim_texts_by_section.get(section_name, [])
        for sentence in sentences:
            checked_sentences += 1
            covered = _is_sentence_covered(sentence, section_claims) or _is_sentence_covered(
                sentence, all_valid_claim_texts
            )
            if not covered:
                issues.append(f"Uncited factual sentence in '{section_name}': '{sentence[:120]}'.")

    if checked_sentences == 0:
        issues.append(f"{subject_label} contains no factual sentences to validate.")

    combined_refs: list[EvidenceSummaryRef | dict[str, Any] | str] = []
    if evidence_refs is not None:
        combined_refs.extend(evidence_refs)
    if references is not None:
        combined_refs.extend(references)

    for ref in combined_refs:
        ref_id = _extract_ref_id(ref)
        if not ref_id:
            issues.append(f"{subject_label} contains an evidence reference with an empty id.")
            continue
        if ref_id not in evidence_by_id:
            _record_orphan(ref_id)
            issues.append(f"Reference '{ref_id}' does not exist in the Evidence Ledger.")
        elif ref_id not in referenced_id_set:
            _record_orphan(ref_id)
            issues.append(f"Orphaned reference '{ref_id}' is not cited by any claim.")

    if require_all_evidence_used:
        for ev_id in evidence_by_id:
            if ev_id not in referenced_id_set:
                _record_orphan(ev_id)
                issues.append(f"Unused evidence '{ev_id}' was not cited by any claim.")

    return CitationValidationResult(
        passed=len(issues) == 0,
        issues=issues,
        checked_sentences=checked_sentences,
        referenced_evidence_ids=referenced_ids,
        orphaned_evidence_ids=orphaned_ids,
    )


def validate_article_citations(
    *,
    two_sentences: str,
    two_paragraphs: str,
    two_pages: str,
    claims: Sequence[ClaimCitation | dict[str, Any]],
    evidence_by_id: dict[str, EvidenceRecord],
    trusted_domains: Sequence[str],
    evidence_refs: Sequence[EvidenceSummaryRef | dict[str, Any] | str] | None = None,
    references: Sequence[EvidenceSummaryRef | dict[str, Any] | str] | None = None,
    require_all_evidence_used: bool = False,
) -> CitationValidationResult:
    """Deterministically verify claim-level provenance across all three brief tabs."""
    return _validate_sections_and_claims(
        sections=(
            ("two_sentences", two_sentences),
            ("two_paragraphs", two_paragraphs),
            ("two_pages", two_pages),
        ),
        claims=claims,
        evidence_by_id=evidence_by_id,
        trusted_domains=trusted_domains,
        evidence_refs=evidence_refs,
        references=references,
        require_all_evidence_used=require_all_evidence_used,
        subject_label="Article",
    )


def validate_trends_citations(
    *,
    spoken_script: str,
    claims: Sequence[ClaimCitation | dict[str, Any]],
    evidence_by_id: dict[str, EvidenceRecord],
    trusted_domains: Sequence[str],
    evidence_refs: Sequence[EvidenceSummaryRef | dict[str, Any] | str] | None = None,
    references: Sequence[EvidenceSummaryRef | dict[str, Any] | str] | None = None,
) -> CitationValidationResult:
    """Deterministically verify claim-level provenance for the Podcast Trends to Watch segment."""
    return _validate_sections_and_claims(
        sections=(("trends_to_watch", spoken_script),),
        claims=claims,
        evidence_by_id=evidence_by_id,
        trusted_domains=trusted_domains,
        evidence_refs=evidence_refs,
        references=references,
        require_all_evidence_used=False,
        subject_label="Trends to Watch segment",
    )
