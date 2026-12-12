"""Safe public web crawler with SSRF protection and Decision-1.1 / fallback quality assessment.

Used exclusively by News Scout and Trusted Site Scout — never imported or called
by Research Author, which operates strictly offline over Azure Storage + Foundry IQ.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass, field
from typing import Any, cast
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from outside_in_agents.helpers.auth import create_http_client
from outside_in_agents.helpers.models import GoalConfig, RiskLevel
from outside_in_agents.helpers.systemone_client import SystemOneDecisionClient

_BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
        "instance-data",
    }
)
_BLOCKED_SUFFIXES: tuple[str, ...] = (".local", ".internal", ".localhost", ".lan", ".home", ".arpa")

_AI_SLOP_PHRASES: tuple[str, ...] = (
    "in today's fast-paced world",
    "in today's rapidly evolving landscape",
    "in conclusion, it is clear that",
    "delve into the realm of",
    "unlock the full potential",
    "game-changer for businesses everywhere",
    "harness the power of synergy",
    "revolutionize the landscape",
    "as an ai language model",
    "tapestry of innovation",
    "seamlessly leverage cutting-edge",
    "navigate the complexities of the modern",
    "testament to the transformative",
)

_MAX_RESPONSE_BYTES = 512 * 1024
_MAX_REDIRECT_HOPS = 4


class UnsafeUrlError(ValueError):
    """Raised when a URL fails SSRF / public-host validation."""


def _is_public_ip(ip_str: str) -> bool:
    addr = ipaddress.ip_address(ip_str)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return addr.is_global and not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_public_url(url: str, *, resolve_dns: bool = False) -> str:
    """Validate that a URL uses http(s) and points strictly to a public host."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise UnsafeUrlError(f"Unsupported URL scheme {parsed.scheme!r}; only http and https are allowed.")
    if parsed.username or parsed.password:
        raise UnsafeUrlError("URLs with embedded credentials are not allowed.")
    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise UnsafeUrlError("URL must include a valid hostname.")
    if hostname in _BLOCKED_HOSTNAMES or any(hostname.endswith(sfx) for sfx in _BLOCKED_SUFFIXES):
        raise UnsafeUrlError(f"Host {hostname!r} is not a public internet host.")

    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        is_ip_literal = False
    else:
        is_ip_literal = True

    if is_ip_literal:
        if not _is_public_ip(hostname):
            raise UnsafeUrlError(f"IP address {hostname!r} is private, loopback, or non-routable.")
        return cleaned

    if "." not in hostname:
        raise UnsafeUrlError(f"Hostname {hostname!r} is not a fully qualified public domain.")

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        except OSError as exc:
            raise UnsafeUrlError(f"DNS lookup failed for {hostname!r}: {exc}") from exc
        resolved_ips = {info[4][0] for info in infos if info[4]}
        if not resolved_ips:
            raise UnsafeUrlError(f"No IP addresses resolved for {hostname!r}.")
        for ip_str in resolved_ips:
            if not _is_public_ip(ip_str):
                raise UnsafeUrlError(f"Hostname {hostname!r} resolved to non-public address {ip_str!r}.")

    return cleaned


@dataclass(slots=True)
class FetchedPage:
    """Extracted HTML content and outbound links from a public web page."""

    url: str
    final_url: str
    status_code: int
    title: str
    summary: str
    text: str
    published_at: str | None = None
    outbound_links: list[str] = field(default_factory=list)


@dataclass(slots=True)
class QualityAssessment:
    """Assessment of a candidate website's relevance, AI-slop, and plagiarism risk."""

    goal_relevance_score: int
    ai_slop_risk: RiskLevel
    plagiarism_risk: RiskLevel
    slop_signals: list[str] = field(default_factory=list)
    max_overlap_ratio: float = 0.0
    rationale: str = ""


CANDIDATE_QUALITY_QUESTIONS: dict[str, dict[str, Any]] = {
    "goal_relevant": {
        "type": "choice",
        "instructions": (
            "Does `candidate_page` provide substantive, institutional-grade industry intelligence "
            "directly aligned with the owner's stated `industry_focus` and `goals`?"
        ),
        "criteria": {
            "yes": (
                "Substantive institutional-grade industry intelligence, regulatory release, "
                "empirical research, or authoritative trade reporting aligned with owner goals."
            ),
            "no": (
                "Consumer affiliate tips, vendor advertorials, beginner 101 glossary filler, "
                "clickbait rumors, or off-topic content."
            ),
        },
    },
    "ai_slop_risk": {
        "type": "choice",
        "instructions": (
            "What is the AI-slop or low-authenticity editorial risk of `candidate_page`? Evaluate "
            "substance, named accountable entities, and verifiable primary facts — not merely the "
            "presence of obvious cliché phrases."
        ),
        "criteria": {
            "low": (
                "Authentic original journalism, official regulatory release, or expert research "
                "with named accountable entities and verifiable facts."
            ),
            "medium": (
                "Thin summary, secondary trade recap, or light commentary with limited original "
                "reporting or sparse primary sourcing."
            ),
            "high": (
                "Hollow cliché-free AI-slop SEO filler, affiliate lead-gen, vendor advertorial "
                "hype, beginner 101 keyword-stuffed glossary filler, or unsubstantiated rumor "
                "clickbait."
            ),
        },
    },
    "plagiarism_risk": {
        "type": "choice",
        "instructions": (
            "What is the plagiarism or unoriginal-copying risk of `candidate_page` relative to "
            "`existing_corpus_excerpts` (and `deterministic_overlap_ratio`) or another specific "
            "report? Keep this strictly orthogonal from `ai_slop_risk`: never flag original "
            "marketing, affiliate, clickbait, or SEO slop as high plagiarism unless it copies or "
            "spins a specific source."
        ),
        "criteria": {
            "low": (
                "Original reporting, analysis, or original copy (including original marketing, "
                "affiliate, clickbait, or SEO slop) that does not copy, closely paraphrase, or "
                "spin `existing_corpus_excerpts` or scrape another specific report."
            ),
            "medium": (
                "Partial unattributed reuse, heavy structural echoing of "
                "`existing_corpus_excerpts`, or lightly reworded aggregation."
            ),
            "high": (
                "Verbatim copy, close paraphrase, or spun/rewritten version of "
                "`existing_corpus_excerpts`, or unattributed scraped copy of another specific "
                "report — explicitly NOT original marketing, affiliate, clickbait, or SEO slop."
            ),
        },
    },
}


def _shingles(text: str, k: int = 5) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    if len(words) < k:
        return set()
    return {tuple(words[i : i + k]) for i in range(len(words) - k + 1)}


def _max_shingle_overlap(
    cleaned_text: str,
    existing_corpus_texts: list[str],
    *,
    k: int = 5,
) -> float:
    """Compute maximum k-gram shingle containment overlap against existing corpus texts."""
    cand_shingles = _shingles(cleaned_text, k=k)
    if not cand_shingles:
        return 0.0
    max_overlap = 0.0
    for corpus_text in existing_corpus_texts:
        ref_shingles = _shingles(corpus_text, k=k)
        if not ref_shingles:
            continue
        shared = len(cand_shingles & ref_shingles)
        containment = shared / min(len(cand_shingles), len(ref_shingles))
        if containment > max_overlap:
            max_overlap = containment
    return max_overlap


def _top_corpus_excerpts(
    cleaned_text: str,
    existing_corpus_texts: list[str],
    *,
    top_k: int = 3,
    max_excerpt_chars: int = 1200,
) -> list[str]:
    """Select up to `top_k` corpus excerpts with 4+-char word Jaccard similarity >= 0.08."""
    cand_words = set(re.findall(r"[a-z]{4,}", cleaned_text.lower()))
    if not cand_words or not existing_corpus_texts or top_k <= 0:
        return []

    scored: list[tuple[float, int, str]] = []
    for idx, corpus_text in enumerate(existing_corpus_texts):
        cleaned_ref = re.sub(r"\s+", " ", corpus_text or "").strip()
        if not cleaned_ref:
            continue
        ref_words = set(re.findall(r"[a-z]{4,}", cleaned_ref.lower()))
        if not ref_words:
            continue
        union_size = len(cand_words | ref_words)
        if union_size == 0:
            continue
        jaccard = len(cand_words & ref_words) / union_size
        if jaccard >= 0.08:
            scored.append((jaccard, idx, cleaned_ref[:max_excerpt_chars]))

    scored.sort(key=lambda item: (-item[0], item[1]))
    excerpts: list[str] = []
    seen: set[str] = set()
    for _, _, excerpt in scored:
        if excerpt in seen:
            continue
        seen.add(excerpt)
        excerpts.append(excerpt)
        if len(excerpts) >= top_k:
            break
    return excerpts


def assess_candidate_quality(
    text: str,
    existing_corpus_texts: list[str],
    goals: GoalConfig | None = None,
) -> QualityAssessment:
    """Deterministic fallback assessment of candidate page text when Decision-1.1 is not supplied."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    lowered = cleaned.lower()
    words = re.findall(r"[a-z]{3,}", lowered)
    word_count = len(words)

    slop_signals: list[str] = []
    phrase_hits = [p for p in _AI_SLOP_PHRASES if p in lowered]
    if phrase_hits:
        slop_signals.append(f"Matched {len(phrase_hits)} synthetic cliché phrase(s)")

    window = words[:250]
    ttr = len(set(window)) / max(len(window), 1)
    if word_count >= 60 and ttr < 0.34:
        slop_signals.append(f"Low lexical diversity (TTR={ttr:.2f})")

    sentences = [s.strip().lower() for s in re.split(r"[.!?]+", cleaned) if len(s.strip().split()) >= 5]
    if len(sentences) >= 5:
        starts = [" ".join(s.split()[:3]) for s in sentences]
        unique_ratio = len(set(starts)) / len(starts)
        if unique_ratio < 0.55:
            slop_signals.append("High sentence-template repetition")

    has_numbers_or_dates = bool(re.search(r"\b(?:19|20)\d{2}\b|\b\d+(?:\.\d+)?%|\$\d+", cleaned))
    if (
        len(phrase_hits) >= 3
        or (len(phrase_hits) >= 2 and not has_numbers_or_dates)
        or len(slop_signals) >= 2
    ):
        ai_slop_risk: RiskLevel = "high"
    elif len(phrase_hits) == 1 or len(slop_signals) == 1:
        ai_slop_risk = "medium"
    else:
        ai_slop_risk = "low"

    max_overlap = _max_shingle_overlap(cleaned, existing_corpus_texts, k=5)

    if max_overlap >= 0.45:
        plagiarism_risk: RiskLevel = "high"
    elif max_overlap >= 0.22:
        plagiarism_risk = "medium"
    else:
        plagiarism_risk = "low"

    domain_keywords = {
        "insurance",
        "insurer",
        "underwriting",
        "actuarial",
        "reinsurance",
        "catastrophe",
        "claims",
        "policyholder",
        "naic",
        "premium",
        "carrier",
        "wildfire",
        "parametric",
        "liability",
        "cyber",
        "reserving",
        "ratemaking",
        "solvency",
        "hail",
        "flood",
        "litigation",
        "telematics",
    }
    if goals is not None:
        for tok in re.findall(r"[a-z]{4,}", f"{goals.industry_focus} {' '.join(goals.goals)}".lower()):
            domain_keywords.add(tok)

    matched_keywords = {w for w in words if w in domain_keywords}
    raw_score = min(96, 20 + len(matched_keywords) * 9 + (8 if has_numbers_or_dates else 0))
    if ai_slop_risk == "high":
        raw_score = min(raw_score, 35)
    if plagiarism_risk == "high":
        raw_score = min(raw_score, 30)
    if word_count < 20:
        raw_score = min(raw_score, 25)
    goal_relevance_score = max(0, min(100, raw_score))

    reasons: list[str] = [
        f"Matched {len(matched_keywords)} goal-relevant insurance terms",
        f"AI-slop risk={ai_slop_risk}",
        f"Plagiarism overlap={max_overlap:.0%} ({plagiarism_risk})",
    ]
    if slop_signals:
        reasons.extend(slop_signals)

    return QualityAssessment(
        goal_relevance_score=goal_relevance_score,
        ai_slop_risk=ai_slop_risk,
        plagiarism_risk=plagiarism_risk,
        slop_signals=slop_signals,
        max_overlap_ratio=round(max_overlap, 4),
        rationale="; ".join(reasons) + ".",
    )


async def assess_candidate_quality_with_decision(
    text: str,
    existing_corpus_texts: list[str],
    *,
    decision_client: SystemOneDecisionClient,
    goals: GoalConfig | None = None,
    title: str = "",
    summary: str = "",
    published_at: str | None = None,
) -> QualityAssessment:
    """Assess candidate page quality using Microsoft Decision-1.1 with a deterministic verbatim floor."""
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    words = re.findall(r"[a-z]{3,}", cleaned.lower())
    word_count = len(words)
    max_overlap = _max_shingle_overlap(cleaned, existing_corpus_texts, k=5)

    if word_count < 10:
        short_plag_risk: RiskLevel = (
            "high" if max_overlap >= 0.45 else ("medium" if max_overlap >= 0.22 else "low")
        )
        return QualityAssessment(
            goal_relevance_score=0,
            ai_slop_risk="high",
            plagiarism_risk=short_plag_risk,
            slop_signals=[f"Insufficient candidate page text ({word_count} words)"],
            max_overlap_ratio=round(max_overlap, 4),
            rationale=(
                f"Decision-1.1 skipped (insufficient text: {word_count} words); "
                f"p_relevant=0.00; ai_slop_risk=high; plagiarism_risk={short_plag_risk}; "
                f"max_overlap={max_overlap:.0%}."
            ),
        )

    corpus_excerpts = _top_corpus_excerpts(cleaned, existing_corpus_texts)
    state: dict[str, Any] = {
        "candidate_page": {
            "title": title.strip()[:300],
            "summary": summary.strip()[:600],
            "published_at": published_at,
            "word_count": word_count,
            "text": cleaned[:8000],
        },
        "deterministic_overlap_ratio": round(max_overlap, 4),
        "existing_corpus_excerpts": corpus_excerpts,
    }
    if goals is not None:
        state["owner_name"] = goals.owner_name
        state["industry_focus"] = goals.industry_focus
        state["goals"] = list(goals.goals)
        state["language"] = goals.language

    decision = await decision_client.ask_choices(
        state=state,
        questions=CANDIDATE_QUALITY_QUESTIONS,
    )
    rel_ans = decision.answers["goal_relevant"]
    slop_ans = decision.answers["ai_slop_risk"]
    plag_ans = decision.answers["plagiarism_risk"]

    p_rel = rel_ans.probabilities["yes"]
    ai_slop_risk = cast(RiskLevel, slop_ans.choice)
    plagiarism_risk = cast(RiskLevel, plag_ans.choice)

    # Deterministic verbatim-plagiarism safety floor cannot be waived by the classifier.
    verbatim_floor_applied = False
    if max_overlap >= 0.45:
        if plagiarism_risk != "high":
            verbatim_floor_applied = True
        plagiarism_risk = "high"
    elif max_overlap >= 0.22 and plagiarism_risk == "low":
        verbatim_floor_applied = True
        plagiarism_risk = "medium"

    raw_score = int(round(p_rel * 100))
    if ai_slop_risk == "high":
        raw_score = min(raw_score, 35)
    if plagiarism_risk == "high":
        raw_score = min(raw_score, 30)
    if word_count < 20:
        raw_score = min(raw_score, 25)
    goal_relevance_score = max(0, min(100, raw_score))

    slop_signals: list[str] = []
    if ai_slop_risk in {"high", "medium"}:
        slop_signals.append(
            f"Decision-1.1 flagged {ai_slop_risk} AI-slop risk (conf={slop_ans.confidence:.2f})"
        )
    if verbatim_floor_applied:
        slop_signals.append(
            f"Deterministic 5-gram overlap floor enforced plagiarism_risk={plagiarism_risk} "
            f"(max_overlap={max_overlap:.0%})"
        )
    elif max_overlap >= 0.45:
        slop_signals.append(f"High verbatim 5-gram overlap ({max_overlap:.0%})")
    elif max_overlap >= 0.22:
        slop_signals.append(f"Moderate verbatim 5-gram overlap ({max_overlap:.0%})")

    rationale_parts = [
        f"Decision-1.1 assessment: p_relevant={p_rel:.2f}",
        f"ai_slop_risk={ai_slop_risk} (conf={slop_ans.confidence:.2f})",
        f"plagiarism_risk={plagiarism_risk} (conf={plag_ans.confidence:.2f})",
        f"max_overlap={max_overlap:.0%}",
    ]
    if verbatim_floor_applied:
        rationale_parts.append("deterministic verbatim floor applied")

    return QualityAssessment(
        goal_relevance_score=goal_relevance_score,
        ai_slop_risk=ai_slop_risk,
        plagiarism_risk=plagiarism_risk,
        slop_signals=slop_signals,
        max_overlap_ratio=round(max_overlap, 4),
        rationale="; ".join(rationale_parts) + ".",
    )


class WebCrawler:
    """Async public web page fetcher with strict SSRF and size guardrails."""

    def __init__(self, *, timeout: float = 15.0, resolve_dns: bool = True) -> None:
        self._timeout = timeout
        self._resolve_dns = resolve_dns

    async def fetch_page(self, url: str) -> FetchedPage:
        """Fetch and parse a public HTML page safely, validating every redirect hop."""
        current_url = await asyncio.to_thread(
            validate_public_url,
            url,
            resolve_dns=self._resolve_dns,
        )

        headers = {
            "User-Agent": "OutsideInInsightsBot/0.1 (+https://github.com/hoopdad/outside-in-insights)",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        async with create_http_client(
            timeout=self._timeout,
            follow_redirects=False,
            headers=headers,
        ) as client:
            response: Any = None
            for _ in range(_MAX_REDIRECT_HOPS + 1):
                response = await client.get(current_url)
                if response.status_code in {301, 302, 303, 307, 308} and response.headers.get("location"):
                    next_url = urljoin(current_url, response.headers["location"])
                    current_url = await asyncio.to_thread(
                        validate_public_url,
                        next_url,
                        resolve_dns=self._resolve_dns,
                    )
                    continue
                break

            assert response is not None
            response.raise_for_status()
            raw_bytes = response.content[:_MAX_RESPONSE_BYTES]
            html = raw_bytes.decode(response.encoding or "utf-8", errors="replace")

        return self.parse_html(url=url, final_url=current_url, status_code=response.status_code, html=html)

    @staticmethod
    def parse_html(*, url: str, final_url: str, status_code: int, html: str) -> FetchedPage:
        """Extract title, clean body text, publication metadata, and safe public outbound links."""
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
            tag.decompose()

        title_tag = soup.find("title")
        h1_tag = soup.find("h1")
        title = (
            (h1_tag.get_text(" ", strip=True) if h1_tag else "")
            or (title_tag.get_text(" ", strip=True) if title_tag else "")
            or urlparse(final_url).hostname
            or final_url
        ).strip()

        published_at: str | None = None
        for meta_attr in (
            {"property": "article:published_time"},
            {"name": "publish-date"},
            {"name": "date"},
            {"itemprop": "datePublished"},
        ):
            meta = soup.find("meta", attrs=meta_attr)
            if meta and meta.get("content"):
                published_at = str(meta["content"]).strip()
                break

        meta_desc = soup.find("meta", attrs={"name": "description"})
        paragraphs = [
            p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 30
        ]
        full_text = "\n\n".join(paragraphs) if paragraphs else soup.get_text(" ", strip=True)
        full_text = re.sub(r"[ \t]+", " ", full_text).strip()[:12000]

        summary = (
            str(meta_desc["content"]).strip()
            if meta_desc and meta_desc.get("content")
            else (paragraphs[0][:400] if paragraphs else full_text[:400])
        )

        outbound_links: list[str] = []
        seen_links: set[str] = set()
        for anchor in soup.find_all("a", href=True):
            href = urljoin(final_url, str(anchor["href"]).strip())
            if href in seen_links:
                continue
            try:
                safe_href = validate_public_url(href, resolve_dns=False)
            except UnsafeUrlError:
                continue
            seen_links.add(safe_href)
            outbound_links.append(safe_href)
            if len(outbound_links) >= 40:
                break

        return FetchedPage(
            url=url,
            final_url=final_url,
            status_code=status_code,
            title=title[:300],
            summary=summary[:600],
            text=full_text,
            published_at=published_at,
            outbound_links=outbound_links,
        )
