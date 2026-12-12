"""Microsoft Foundry Responses API `web_search` client (powered by Microsoft Web IQ).

Executes trusted-domain facet sweeps (`filters.allowed_domains`, chunked at <= 100
domains), open companion searches for Trusted Source Scout candidate discovery, and
scoped candidate-domain inspections over the Foundry private endpoint (`/openai/v1/`,
Entra ID bearer token, zero API keys).

All provenance guardrails (`url_citation` annotation membership + subdomain-aware
trusted-domain verification) are enforced deterministically in Python code.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from outside_in_agents.helpers.auth import (
    COGNITIVE_SERVICES_SCOPE,
    create_http_client,
    make_async_token_provider,
)
from outside_in_agents.helpers.citation_validator import (
    canonicalize_host,
    compute_evidence_dedupe_key,
    is_domain_trusted,
    normalize_domain_name,
    normalize_url_for_citation_match,
    strip_www,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_llm import extract_json_object
from outside_in_agents.helpers.models import CompanionCandidateRecord, EvidenceRecord
from outside_in_agents.helpers.observability import set_span_attributes, start_genai_span
from outside_in_agents.helpers.web_crawler import UnsafeUrlError, validate_public_url

logger = logging.getLogger(__name__)

# Hard platform limit verified in Phase 0: 101 domains returns HTTP 400.
MAX_WEB_SEARCH_ALLOWED_DOMAINS = 100

__all__ = [
    "MAX_WEB_SEARCH_ALLOWED_DOMAINS",
    "CompanionSearchResult",
    "EvidenceFilterResult",
    "FacetSweepResult",
    "ParsedWebSearchResponse",
    "WebSearchClient",
    "canonicalize_host",
    "chunk_domains",
    "compute_evidence_dedupe_key",
    "filter_and_build_evidence",
    "is_domain_trusted",
    "normalize_domain_name",
    "normalize_url_for_citation_match",
    "parse_responses_payload",
    "strip_www",
]


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _format_iso_utc(dt: datetime) -> str:
    return _as_utc(dt).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def chunk_domains(domains: Sequence[str], max_chunk_size: int = 100) -> list[list[str]]:
    """Deduplicate, normalize (strip leading ``www.``), and chunk domains to ``<= 100`` each."""
    cap = max(1, min(MAX_WEB_SEARCH_ALLOWED_DOMAINS, int(max_chunk_size)))
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in domains:
        dom = strip_www(canonicalize_host(raw))
        if not dom or dom in seen:
            continue
        seen.add(dom)
        normalized.append(dom)

    if not normalized:
        return []
    return [normalized[idx : idx + cap] for idx in range(0, len(normalized), cap)]


@dataclass(slots=True)
class ParsedWebSearchResponse:
    """Normalized fields extracted from a Foundry Responses API `web_search` payload."""

    output_text: str = ""
    url_citations: list[dict[str, str]] = field(default_factory=list)
    consulted_sources: list[str] = field(default_factory=list)
    search_queries: list[str] = field(default_factory=list)
    web_search_requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0


@dataclass(slots=True)
class EvidenceFilterResult:
    """Outcome of deterministic code-side citation and trusted-domain guardrails."""

    evidence: list[EvidenceRecord] = field(default_factory=list)
    dropped_uncited_count: int = 0
    dropped_untrusted_count: int = 0
    dropped_invalid_count: int = 0


@dataclass(slots=True)
class FacetSweepResult:
    """Aggregated result of sweeping one owner goal facet across trusted domain chunks."""

    evidence: list[EvidenceRecord] = field(default_factory=list)
    dropped_uncited_count: int = 0
    dropped_untrusted_count: int = 0
    web_search_requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    domain_chunks: int = 0
    search_queries: list[str] = field(default_factory=list)
    consulted_sources: list[str] = field(default_factory=list)
    development_hints: list[str] = field(default_factory=list)
    raw_citations: list[dict[str, str]] = field(default_factory=list)
    allowed_domains: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CompanionSearchResult:
    """Result of one unrestricted companion search routing non-trusted domains to Site Scout."""

    candidates: list[CompanionCandidateRecord] = field(default_factory=list)
    web_search_requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    search_queries: list[str] = field(default_factory=list)
    consulted_sources: list[str] = field(default_factory=list)
    raw_citations: list[dict[str, str]] = field(default_factory=list)


def _to_raw_dict(response: Any) -> dict[str, Any]:
    if isinstance(response, dict):
        return response
    if hasattr(response, "model_dump"):
        dumped = response.model_dump(mode="json")
        if isinstance(dumped, dict):
            return dumped
    raise TypeError(f"Expected dict or Pydantic response object, got {type(response).__name__}")


def parse_responses_payload(raw: dict[str, Any] | Any) -> ParsedWebSearchResponse:
    """Parse text, ``url_citation`` annotations, consulted sources, queries, and usage telemetry."""
    payload = _to_raw_dict(raw)
    output_items = payload.get("output") if isinstance(payload.get("output"), list) else []

    text_parts: list[str] = []
    url_citations: list[dict[str, str]] = []
    seen_citations: set[tuple[str, str]] = set()
    consulted_sources: list[str] = []
    seen_sources: set[str] = set()
    search_queries: list[str] = []
    seen_queries: set[str] = set()
    web_search_call_count = 0

    for item in output_items:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")

        if item_type == "web_search_call":
            web_search_call_count += 1
            action = item.get("action")
            if isinstance(action, dict):
                raw_queries = action.get("queries")
                if isinstance(raw_queries, list):
                    for q in raw_queries:
                        q_str = str(q or "").strip()
                        if q_str and q_str not in seen_queries:
                            seen_queries.add(q_str)
                            search_queries.append(q_str)
                single_query = str(action.get("query") or "").strip()
                if single_query and single_query not in seen_queries:
                    seen_queries.add(single_query)
                    search_queries.append(single_query)

                raw_sources = action.get("sources")
                if isinstance(raw_sources, list):
                    for src in raw_sources:
                        if isinstance(src, dict):
                            src_url = str(src.get("url") or "").strip()
                        elif isinstance(src, str):
                            src_url = src.strip()
                        else:
                            src_url = ""
                        if src_url and src_url not in seen_sources:
                            seen_sources.add(src_url)
                            consulted_sources.append(src_url)

        elif item_type == "message":
            content_list = item.get("content") if isinstance(item.get("content"), list) else []
            for part in content_list:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "output_text":
                    part_text = str(part.get("text") or "")
                    if part_text:
                        text_parts.append(part_text)
                annotations = part.get("annotations")
                if isinstance(annotations, list):
                    for ann in annotations:
                        if not isinstance(ann, dict) or ann.get("type") != "url_citation":
                            continue
                        nested = ann.get("url_citation") if isinstance(ann.get("url_citation"), dict) else {}
                        cit_url = str(ann.get("url") or nested.get("url") or "").strip()
                        cit_title = str(ann.get("title") or nested.get("title") or "").strip()
                        if not cit_url:
                            continue
                        norm_cit_url = normalize_url_for_citation_match(cit_url)
                        if not norm_cit_url:
                            continue
                        sig = (norm_cit_url, cit_title)
                        if sig not in seen_citations:
                            seen_citations.add(sig)
                            url_citations.append({"url": cit_url, "title": cit_title})

    top_output_text = payload.get("output_text")
    output_text = (
        top_output_text
        if isinstance(top_output_text, str) and top_output_text.strip()
        else "\n".join(text_parts)
    )

    tool_usage = payload.get("tool_usage") if isinstance(payload.get("tool_usage"), dict) else {}
    ws_usage = tool_usage.get("web_search") if isinstance(tool_usage.get("web_search"), dict) else {}
    raw_num_requests = ws_usage.get("num_requests")
    if isinstance(raw_num_requests, int) and raw_num_requests >= 0:
        web_search_requests = raw_num_requests
    else:
        web_search_requests = web_search_call_count

    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    input_tokens = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
    output_details = (
        usage.get("output_tokens_details") if isinstance(usage.get("output_tokens_details"), dict) else {}
    )
    reasoning_tokens = int(output_details.get("reasoning_tokens") or 0)

    return ParsedWebSearchResponse(
        output_text=output_text,
        url_citations=url_citations,
        consulted_sources=consulted_sources,
        search_queries=search_queries,
        web_search_requests=web_search_requests,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        reasoning_tokens=reasoning_tokens,
    )


def filter_and_build_evidence(
    *,
    candidates: Sequence[dict[str, Any]],
    url_citations: Sequence[dict[str, str]],
    trusted_domains: Sequence[str],
    facet: str,
    sweep_run_id: str,
    domain_to_site_id: dict[str, str] | None = None,
    search_queries: Sequence[str] = (),
    now: datetime | None = None,
) -> EvidenceFilterResult:
    """Apply deterministic code guardrails to candidate evidence entries.

    Keeps a candidate ONLY when:
    1. Its URL appears in ``url_citations`` (exact normalized match, with ``utm_*``-stripped fallback),
    2. Its domain matches ``trusted_domains`` via subdomain-aware verification, and
    3. Both ``claim`` and ``quote`` are non-empty strings.
    """
    now_utc = _as_utc(now)

    exact_cited_titles: dict[str, str] = {}
    utm_cited_titles: dict[str, str] = {}
    for citation in url_citations:
        cit_url = str(citation.get("url") or "").strip()
        cit_title = str(citation.get("title") or "").strip()
        if not cit_url:
            continue
        exact_key = normalize_url_for_citation_match(cit_url, strip_utm=False)
        utm_key = normalize_url_for_citation_match(cit_url, strip_utm=True)
        if exact_key and exact_key not in exact_cited_titles:
            exact_cited_titles[exact_key] = cit_title
        if utm_key and utm_key not in utm_cited_titles:
            utm_cited_titles[utm_key] = cit_title

    site_id_lookup: dict[str, str] = {}
    for raw_dom, sid in (domain_to_site_id or {}).items():
        if not sid:
            continue
        site_id_lookup[raw_dom] = sid
        host_key = canonicalize_host(raw_dom)
        if host_key:
            site_id_lookup[host_key] = sid
            site_id_lookup[strip_www(host_key)] = sid

    kept: list[EvidenceRecord] = []
    seen_dedupe_keys: set[str] = set()
    dropped_uncited = 0
    dropped_untrusted = 0
    dropped_invalid = 0
    queries_list = list(dict.fromkeys(q.strip() for q in search_queries if q and q.strip()))

    for cand in candidates:
        if not isinstance(cand, dict):
            dropped_invalid += 1
            continue

        url = str(cand.get("url") or "").strip()
        claim = " ".join(str(cand.get("claim") or "").split())
        quote = " ".join(str(cand.get("quote") or "").split())

        if not url:
            dropped_uncited += 1
            continue

        exact_norm = normalize_url_for_citation_match(url, strip_utm=False)
        utm_norm = normalize_url_for_citation_match(url, strip_utm=True)
        if not exact_norm:
            dropped_invalid += 1
            continue
        if exact_norm in exact_cited_titles:
            citation_title = exact_cited_titles[exact_norm]
        elif utm_norm in utm_cited_titles:
            citation_title = utm_cited_titles[utm_norm]
        else:
            dropped_uncited += 1
            continue

        trusted, matched_trusted = is_domain_trusted(url, trusted_domains)
        if not trusted:
            dropped_untrusted += 1
            continue

        if not claim or not quote:
            dropped_invalid += 1
            continue

        host = canonicalize_host(url)
        if not host:
            dropped_invalid += 1
            continue
        site_id = (
            site_id_lookup.get(matched_trusted or "")
            or site_id_lookup.get(host)
            or site_id_lookup.get(strip_www(host))
            or (
                site_id_lookup.get(strip_www(canonicalize_host(matched_trusted))) if matched_trusted else None
            )
        )
        title = " ".join(str(cand.get("title") or "").split()) or citation_title or host
        reported_published_at = str(cand.get("reported_published_at") or "").strip() or "unknown"
        development_hint = " ".join(str(cand.get("development_hint") or "").split())

        dedupe_key = compute_evidence_dedupe_key(url, claim)
        if dedupe_key in seen_dedupe_keys:
            continue
        seen_dedupe_keys.add(dedupe_key)

        kept.append(
            EvidenceRecord(
                id=f"ev-{dedupe_key[:16]}",
                facet=facet,
                claim=claim,
                quote=quote,
                quote_source_label="quoted by agent from source",
                url=url,
                title=title,
                domain=host,
                site_id=site_id,
                reported_published_at=reported_published_at,
                first_seen_at=now_utc,
                sweep_run_id=sweep_run_id,
                development_hint=development_hint,
                search_queries=list(queries_list),
                dedupe_key=dedupe_key,
            )
        )

    return EvidenceFilterResult(
        evidence=kept,
        dropped_uncited_count=dropped_uncited,
        dropped_untrusted_count=dropped_untrusted,
        dropped_invalid_count=dropped_invalid,
    )


class WebSearchClient:
    """Async client calling Foundry Responses API ``web_search`` (Microsoft Web IQ)."""

    def __init__(
        self,
        settings: Settings,
        *,
        responses_client: Any | None = None,
    ) -> None:
        self._settings = settings
        self._injected_client = responses_client is not None
        self._responses_client: Any | None = responses_client
        self._http_client: Any | None = None
        self._credential: Any | None = None

    def _get_client(self) -> Any:
        if self._responses_client is not None:
            return self._responses_client

        endpoint = self._settings.foundry_openai_endpoint
        if not endpoint:
            raise ValueError(
                "OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT is required to call Foundry Responses API web_search."
            )

        from openai import AsyncOpenAI

        token_provider, credential = make_async_token_provider(
            self._settings,
            scope=COGNITIVE_SERVICES_SCOPE,
        )
        http_client = create_http_client(timeout=240.0)
        openai_client = AsyncOpenAI(
            base_url=f"{endpoint.rstrip('/')}/openai/v1/",
            api_key=token_provider,
            http_client=http_client,
            max_retries=0,
        )
        self._credential = credential
        self._http_client = http_client
        self._responses_client = openai_client
        return openai_client

    async def _create_response(self, **kwargs: Any) -> dict[str, Any]:
        client = self._get_client()
        responses_api = client.responses if hasattr(client, "responses") else client
        response = await responses_api.create(**kwargs)
        return _to_raw_dict(response)

    @staticmethod
    def _build_facet_sweep_prompt(
        *,
        facet: str,
        owner_context: str,
        language: str,
        window_start_iso: str,
        addendums: Sequence[str],
        revision_feedback: str | None,
    ) -> str:
        addendum_section = ""
        cleaned_addendums = [rule.strip() for rule in addendums if rule and rule.strip()]
        if cleaned_addendums:
            bullets = "\n".join(f"- {rule}" for rule in cleaned_addendums)
            addendum_section = f"\nActive owner instruction addendums:\n{bullets}\n"

        revision_section = ""
        if revision_feedback and revision_feedback.strip():
            revision_section = f"\nRevision feedback from previous evaluation:\n{revision_feedback.strip()}\n"

        return (
            "You are News Scout running a daily trusted-source sweep using web_search.\n"
            f"Owner context: {owner_context}\n"
            f"Target goal facet: {facet}\n"
            f"Target language: {language}\n"
            f"Time window: Find the most important developments published or materially updated since {window_start_iso} (UTC).\n"
            f"{addendum_section}"
            f"{revision_section}\n"
            "OUTPUT FORMAT (follow BOTH steps in order so citations are preserved):\n"
            "1. FIRST, write concise bullet points summarizing each verified development with inline web citations "
            "pointing to the exact trusted source pages you found.\n"
            "2. THEN, append a single fenced ```json block with this exact schema:\n"
            "```json\n"
            "{\n"
            '  "evidence": [\n'
            "    {\n"
            '      "claim": "One concise factual claim grounded in the source page.",\n'
            '      "quote": "Short verbatim excerpt copied from the source page supporting the claim.",\n'
            '      "url": "https://exact-cited-url-from-above",\n'
            '      "title": "Exact page title",\n'
            '      "reported_published_at": "YYYY-MM-DD or unknown",\n'
            '      "development_hint": "short 3-8 word topic label"\n'
            "    }\n"
            "  ]\n"
            "}\n"
            "```\n"
            "STRICT RULES:\n"
            "- Every `url` in `evidence[]` MUST be an exact URL you cited in step 1.\n"
            '- Never fabricate URLs, publication dates, or quotes. If no date is shown, use "unknown".\n'
            '- If no relevant new developments appeared since the window start, write one brief sentence and return `{"evidence": []}`.'
        )

    async def sweep_facet(
        self,
        *,
        facet: str,
        owner_context: str,
        language: str,
        trusted_domains: Sequence[str],
        domain_to_site_id: dict[str, str],
        window_start: datetime,
        sweep_run_id: str,
        addendums: Sequence[str] = (),
        revision_feedback: str | None = None,
        now: datetime | None = None,
    ) -> FacetSweepResult:
        """Sweep one owner goal facet across all trusted domains (chunked at ``<= 100``)."""
        now_utc = _as_utc(now)
        window_start_iso = _format_iso_utc(window_start)
        chunks = chunk_domains(
            trusted_domains,
            max_chunk_size=self._settings.web_search_max_allowed_domains,
        )
        if not chunks:
            return FacetSweepResult(domain_chunks=0)

        prompt = self._build_facet_sweep_prompt(
            facet=facet,
            owner_context=owner_context,
            language=language,
            window_start_iso=window_start_iso,
            addendums=addendums,
            revision_feedback=revision_feedback,
        )

        all_evidence: list[EvidenceRecord] = []
        seen_dedupe_keys: set[str] = set()
        total_dropped_uncited = 0
        total_dropped_untrusted = 0
        total_ws_requests = 0
        total_input_tokens = 0
        total_output_tokens = 0
        total_reasoning_tokens = 0
        all_queries: list[str] = []
        seen_queries: set[str] = set()
        all_sources: list[str] = []
        seen_sources: set[str] = set()
        all_citations: list[dict[str, str]] = []
        seen_citations: set[tuple[str, str]] = set()
        all_hints: list[str] = []
        seen_hints: set[str] = set()

        for chunk_idx, chunk in enumerate(chunks, start=1):
            model_name = self._settings.gpt_deployment
            with start_genai_span(
                f"chat {model_name}",
                operation_name="chat",
                system="az.ai.openai",
                model=model_name,
                **{
                    "outside_in.facet": facet,
                    "outside_in.sweep_run_id": sweep_run_id,
                    "outside_in.web_search.mode": "facet_sweep",
                    "outside_in.web_search.chunk_index": chunk_idx,
                    "outside_in.web_search.chunk_total": len(chunks),
                    "outside_in.web_search.allowed_domains_count": len(chunk),
                    "outside_in.web_search.reasoning_effort": self._settings.web_search_reasoning_effort,
                },
            ) as span:
                raw_payload = await self._create_response(
                    model=model_name,
                    reasoning={"effort": self._settings.web_search_reasoning_effort},
                    tools=[{"type": "web_search", "filters": {"allowed_domains": chunk}}],
                    include=["web_search_call.action.sources"],
                    input=prompt,
                )
                parsed = parse_responses_payload(raw_payload)
                total_ws_requests += parsed.web_search_requests
                total_input_tokens += parsed.input_tokens
                total_output_tokens += parsed.output_tokens
                total_reasoning_tokens += parsed.reasoning_tokens

                for q in parsed.search_queries:
                    if q not in seen_queries:
                        seen_queries.add(q)
                        all_queries.append(q)
                for src in parsed.consulted_sources:
                    if src not in seen_sources:
                        seen_sources.add(src)
                        all_sources.append(src)
                for cit in parsed.url_citations:
                    norm_cit = normalize_url_for_citation_match(cit["url"])
                    if not norm_cit:
                        continue
                    sig = (norm_cit, cit.get("title", ""))
                    if sig not in seen_citations:
                        seen_citations.add(sig)
                        all_citations.append(cit)

                raw_candidates: list[dict[str, Any]] = []
                try:
                    extracted = extract_json_object(parsed.output_text)
                    ev_list = extracted.get("evidence")
                    if isinstance(ev_list, list):
                        raw_candidates = [entry for entry in ev_list if isinstance(entry, dict)]
                except (ValueError, json.JSONDecodeError) as exc:
                    logger.warning("Facet sweep chunk returned non-JSON output: %s", exc)

                filtered = filter_and_build_evidence(
                    candidates=raw_candidates,
                    url_citations=parsed.url_citations,
                    trusted_domains=trusted_domains,
                    facet=facet,
                    sweep_run_id=sweep_run_id,
                    domain_to_site_id=domain_to_site_id,
                    search_queries=parsed.search_queries,
                    now=now_utc,
                )
                total_dropped_uncited += filtered.dropped_uncited_count
                total_dropped_untrusted += filtered.dropped_untrusted_count

                span_attrs: dict[str, Any] = {
                    "gen_ai.usage.input_tokens": parsed.input_tokens,
                    "gen_ai.usage.output_tokens": parsed.output_tokens,
                    "outside_in.web_search.reasoning_tokens": parsed.reasoning_tokens,
                    "outside_in.web_search.num_requests": parsed.web_search_requests,
                    "outside_in.web_search.consulted_sources_count": len(parsed.consulted_sources),
                    "outside_in.web_search.citations_count": len(parsed.url_citations),
                    "outside_in.web_search.evidence_kept": len(filtered.evidence),
                    "outside_in.web_search.dropped_uncited": filtered.dropped_uncited_count,
                    "outside_in.web_search.dropped_untrusted": filtered.dropped_untrusted_count,
                }
                if self._settings.enable_tracing_content:
                    span_attrs["outside_in.web_search.prompt_preview"] = prompt[:1500]
                    span_attrs["outside_in.web_search.output_preview"] = parsed.output_text[:1500]
                    if parsed.search_queries:
                        span_attrs["outside_in.web_search.queries"] = "; ".join(parsed.search_queries[:8])
                set_span_attributes(span, span_attrs)

                for record in filtered.evidence:
                    if record.dedupe_key in seen_dedupe_keys:
                        continue
                    seen_dedupe_keys.add(record.dedupe_key)
                    all_evidence.append(record)
                    hint = record.development_hint.strip()
                    if hint and hint.lower() not in seen_hints:
                        seen_hints.add(hint.lower())
                        all_hints.append(hint)

        flat_allowed = [dom for chunk in chunks for dom in chunk]
        return FacetSweepResult(
            evidence=all_evidence,
            dropped_uncited_count=total_dropped_uncited,
            dropped_untrusted_count=total_dropped_untrusted,
            web_search_requests=total_ws_requests,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            reasoning_tokens=total_reasoning_tokens,
            domain_chunks=len(chunks),
            search_queries=all_queries,
            consulted_sources=all_sources,
            development_hints=all_hints,
            raw_citations=all_citations,
            allowed_domains=flat_allowed,
        )

    async def run_open_companion_search(
        self,
        *,
        facet: str,
        development_hints: Sequence[str],
        owner_context: str,
        trusted_domains: Sequence[str],
        excluded_domains: Sequence[str],
        window_start: datetime,
        sweep_run_id: str,
        now: datetime | None = None,
    ) -> CompanionSearchResult:
        """Run one unrestricted ``web_search`` to discover candidate domains for Trusted Source Scout.

        Inspects ``url_citation`` annotations ONLY. Non-trusted, non-excluded domains
        become ``CompanionCandidateRecord`` items and are NEVER added to the Evidence Ledger.
        """
        now_utc = _as_utc(now)
        window_start_iso = _format_iso_utc(window_start)
        hints_clean = [h.strip() for h in development_hints if h and h.strip()][:8]
        hints_block = (
            "\nTop developments from this facet sweep:\n" + "\n".join(f"- {h}" for h in hints_clean)
            if hints_clean
            else ""
        )
        prompt = (
            "Search the open web for authoritative primary publications, regulatory bodies, "
            "research institutes, and original trade journalism covering this facet since "
            f"{window_start_iso} (UTC).\n"
            f"Owner context: {owner_context}\n"
            f"Facet: {facet}\n"
            f"{hints_block}\n\n"
            "Write concise bullet points naming the most credible primary sources and cite each source inline."
        )

        model_name = self._settings.gpt_deployment
        with start_genai_span(
            f"chat {model_name}",
            operation_name="chat",
            system="az.ai.openai",
            model=model_name,
            **{
                "outside_in.facet": facet,
                "outside_in.sweep_run_id": sweep_run_id,
                "outside_in.web_search.mode": "open_companion",
                "outside_in.web_search.allowed_domains_count": 0,
                "outside_in.web_search.reasoning_effort": (
                    self._settings.web_search_companion_reasoning_effort
                ),
            },
        ) as span:
            raw_payload = await self._create_response(
                model=model_name,
                reasoning={"effort": self._settings.web_search_companion_reasoning_effort},
                tools=[{"type": "web_search"}],
                include=["web_search_call.action.sources"],
                input=prompt,
            )
            parsed = parse_responses_payload(raw_payload)

            candidates: list[CompanionCandidateRecord] = []
            seen_bare_domains: set[str] = set()

            for citation in parsed.url_citations:
                raw_url = str(citation.get("url") or "").strip()
                if not raw_url or not normalize_url_for_citation_match(raw_url):
                    continue
                try:
                    safe_url = validate_public_url(raw_url, resolve_dns=False)
                except (UnsafeUrlError, ValueError):
                    continue

                if is_domain_trusted(safe_url, trusted_domains)[0]:
                    continue
                if is_domain_trusted(safe_url, excluded_domains)[0]:
                    continue

                host = canonicalize_host(safe_url)
                bare = strip_www(host)
                if not bare or bare in seen_bare_domains:
                    continue
                seen_bare_domains.add(bare)

                candidates.append(
                    CompanionCandidateRecord(
                        domain=host,
                        url=safe_url,
                        title=str(citation.get("title") or "").strip(),
                        facet=facet,
                        sweep_run_id=sweep_run_id,
                        discovered_at=now_utc,
                    )
                )

            span_attrs: dict[str, Any] = {
                "gen_ai.usage.input_tokens": parsed.input_tokens,
                "gen_ai.usage.output_tokens": parsed.output_tokens,
                "outside_in.web_search.reasoning_tokens": parsed.reasoning_tokens,
                "outside_in.web_search.num_requests": parsed.web_search_requests,
                "outside_in.web_search.consulted_sources_count": len(parsed.consulted_sources),
                "outside_in.web_search.citations_count": len(parsed.url_citations),
                "outside_in.web_search.candidates_found": len(candidates),
            }
            if self._settings.enable_tracing_content:
                span_attrs["outside_in.web_search.prompt_preview"] = prompt[:1500]
                span_attrs["outside_in.web_search.output_preview"] = parsed.output_text[:1500]
                if parsed.search_queries:
                    span_attrs["outside_in.web_search.queries"] = "; ".join(parsed.search_queries[:8])
            set_span_attributes(span, span_attrs)

        return CompanionSearchResult(
            candidates=candidates,
            web_search_requests=parsed.web_search_requests,
            input_tokens=parsed.input_tokens,
            output_tokens=parsed.output_tokens,
            reasoning_tokens=parsed.reasoning_tokens,
            search_queries=parsed.search_queries,
            consulted_sources=parsed.consulted_sources,
            raw_citations=parsed.url_citations,
        )

    async def inspect_candidate_domain(
        self,
        *,
        domain: str,
        owner_context: str,
        language: str,
    ) -> dict[str, Any]:
        """Inspect one candidate domain via domain-scoped ``web_search`` for Trusted Source Scout."""
        norm_domain = strip_www(canonicalize_host(domain))
        if not norm_domain:
            raise ValueError(f"Invalid candidate domain: {domain!r}")

        prompt = (
            f"Inspect recent publications and editorial standards on `{norm_domain}` for relevance to:\n"
            f"Owner context: {owner_context}\n"
            f"Language: {language}\n\n"
            "1. FIRST, write concise inline-cited bullet points summarizing representative recent pages on this domain.\n"
            "2. THEN, append a single fenced ```json block with keys: "
            '`"title"` (publication name), `"summary"` (1-2 sentence overview), '
            '`"sample_excerpt"` (short representative text from cited pages), '
            'and `"editorial_assessment"` (notes on originality and authority).'
        )

        model_name = self._settings.gpt_deployment
        with start_genai_span(
            f"chat {model_name}",
            operation_name="chat",
            system="az.ai.openai",
            model=model_name,
            **{
                "outside_in.web_search.mode": "inspect_candidate_domain",
                "outside_in.web_search.candidate_domain": norm_domain,
                "outside_in.web_search.allowed_domains_count": 1,
                "outside_in.web_search.reasoning_effort": (
                    self._settings.web_search_companion_reasoning_effort
                ),
            },
        ) as span:
            raw_payload = await self._create_response(
                model=model_name,
                reasoning={"effort": self._settings.web_search_companion_reasoning_effort},
                tools=[{"type": "web_search", "filters": {"allowed_domains": [norm_domain]}}],
                include=["web_search_call.action.sources"],
                input=prompt,
            )
            parsed = parse_responses_payload(raw_payload)
            domain_citations = [
                cit for cit in parsed.url_citations if is_domain_trusted(cit["url"], [norm_domain])[0]
            ]

            parsed_json: dict[str, Any] = {}
            try:
                parsed_json = extract_json_object(parsed.output_text)
            except (ValueError, json.JSONDecodeError):
                parsed_json = {}

            title = str(parsed_json.get("title") or "").strip()
            if not title and domain_citations:
                title = str(domain_citations[0].get("title") or "").strip()
            title = title or norm_domain

            summary = str(parsed_json.get("summary") or parsed_json.get("editorial_assessment") or "").strip()
            excerpt = str(parsed_json.get("sample_excerpt") or parsed.output_text or "").strip()
            ok = bool(domain_citations or parsed.output_text.strip())

            span_attrs: dict[str, Any] = {
                "gen_ai.usage.input_tokens": parsed.input_tokens,
                "gen_ai.usage.output_tokens": parsed.output_tokens,
                "outside_in.web_search.reasoning_tokens": parsed.reasoning_tokens,
                "outside_in.web_search.num_requests": parsed.web_search_requests,
                "outside_in.web_search.consulted_sources_count": len(parsed.consulted_sources),
                "outside_in.web_search.citations_count": len(parsed.url_citations),
                "outside_in.web_search.ok": ok,
            }
            if self._settings.enable_tracing_content:
                span_attrs["outside_in.web_search.prompt_preview"] = prompt[:1500]
                span_attrs["outside_in.web_search.output_preview"] = parsed.output_text[:1500]
                if parsed.search_queries:
                    span_attrs["outside_in.web_search.queries"] = "; ".join(parsed.search_queries[:8])
            set_span_attributes(span, span_attrs)

        return {
            "ok": ok,
            "domain": norm_domain,
            "title": title[:140],
            "summary": summary[:600],
            "excerpt": excerpt[:2500],
            "editorial_assessment": str(parsed_json.get("editorial_assessment") or "").strip()[:600],
            "output_text": parsed.output_text,
            "cited_urls": domain_citations,
            "consulted_sources": parsed.consulted_sources,
            "search_queries": parsed.search_queries,
            "web_search_requests": parsed.web_search_requests,
            "input_tokens": parsed.input_tokens,
            "output_tokens": parsed.output_tokens,
            "reasoning_tokens": parsed.reasoning_tokens,
        }

    async def close(self) -> None:
        if not self._injected_client:
            if self._responses_client is not None and hasattr(self._responses_client, "close"):
                await self._responses_client.close()
            if self._http_client is not None:
                await self._http_client.aclose()
            if self._credential is not None and hasattr(self._credential, "close"):
                await self._credential.close()
            self._responses_client = None
        self._http_client = None
        self._credential = None
