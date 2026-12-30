"""Configuration management for Outside-in Insights agents.

Outside-in Insights always runs against live Microsoft Foundry models
(GPT Sol 6.2 + Microsoft Decision 1.1) and durable Storage (local JSON on disk
or Azure Blob Storage via Entra ID RBAC). There is no stub or mock runtime mode.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlparse

StorageMode = Literal["local", "azure_blob"]
WorkflowBackend = Literal["local", "hosted"]
AuthMode = Literal["managed-identity", "local-cli"]

VALID_STORAGE_MODES: frozenset[str] = frozenset({"local", "azure_blob"})
VALID_WORKFLOW_BACKENDS: frozenset[str] = frozenset({"local", "hosted"})
VALID_AUTH_MODES: frozenset[str] = frozenset({"managed-identity", "local-cli"})
VALID_REASONING_EFFORTS: frozenset[str] = frozenset({"low", "medium", "high"})


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(
    value: str | None,
    default: int,
    *,
    minimum: int = 1,
    maximum: int | None = None,
) -> int:
    if value is None or value.strip() == "":
        return default
    parsed = int(value.strip())
    if parsed < minimum:
        raise ValueError(f"Expected integer >= {minimum}, got {parsed}")
    if maximum is not None and parsed > maximum:
        raise ValueError(f"Expected integer <= {maximum}, got {parsed}")
    return parsed


def _parse_float(
    value: str | None,
    default: float,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    if value is None or value.strip() == "":
        return default
    parsed = float(value.strip())
    if not math.isfinite(parsed):
        raise ValueError(f"Expected finite float, got {parsed}")
    if minimum is not None and parsed < minimum:
        raise ValueError(f"Expected float >= {minimum}, got {parsed}")
    if maximum is not None and parsed > maximum:
        raise ValueError(f"Expected float <= {maximum}, got {parsed}")
    return parsed


def _derive_speech_endpoint(*candidate_endpoints: str) -> str:
    """Derive https://<account>.cognitiveservices.azure.com from a Foundry services/OpenAI endpoint."""
    for raw in candidate_endpoints:
        cleaned = (raw or "").strip().rstrip("/")
        if not cleaned:
            continue
        parsed = urlparse(cleaned)
        host = (parsed.hostname or "").strip().lower()
        if not host:
            continue
        if host.endswith(".cognitiveservices.azure.com"):
            return f"https://{host}"
        for suffix in (".services.ai.azure.com", ".openai.azure.com"):
            if host.endswith(suffix):
                account = host[: -len(suffix)].strip(".")
                if account and "." not in account:
                    return f"https://{account}.cognitiveservices.azure.com"
    return ""


@dataclass(slots=True)
class Settings:
    """Validated runtime settings loaded from OUTSIDE_IN_* environment variables."""

    storage_mode: StorageMode = "local"
    local_data_dir: str = ".local-data"
    workflow_backend: WorkflowBackend = "local"
    auth_mode: AuthMode = "local-cli"

    # Microsoft Foundry endpoints and deployments (Entra ID auth only)
    foundry_openai_endpoint: str = ""
    foundry_services_endpoint: str = ""
    foundry_project_endpoint: str = ""
    foundry_speech_endpoint: str = ""
    foundry_resource_id: str = ""
    gpt_deployment: str = "gpt-6.2-sol"
    decision_deployment: str = "Decision-1.1"
    decision_model_name: str = "Microsoft-Decision-1.1"
    embedding_deployment: str = "text-embedding-3-large"
    podcast_tts_output_format: str = "audio-24khz-160kbitrate-mono-mp3"

    # Foundry Hosted Agent names (used when workflow_backend == "hosted")
    hosted_news_scout: str = "outside-in-news-scout"
    hosted_trusted_site_scout: str = "outside-in-trusted-site-scout"
    hosted_research_author: str = "outside-in-research-author"
    hosted_feedback_provider: str = "outside-in-feedback-provider"
    hosted_podcast_producer_name: str = "outside-in-podcast-producer"
    hosted_action_agent: str = "outside-in-action-agent"

    # Azure Storage (Entra ID RBAC)
    storage_account_url: str = ""
    storage_container: str = "outside-in-insights"
    storage_resource_id: str = ""

    # Foundry IQ (Azure AI Search — offline Research Author blob KB)
    search_endpoint: str = ""
    foundry_iq_api_version: str = "2025-11-01-preview"
    foundry_iq_blob_ks: str = "outside-in-blob-ks"
    foundry_iq_research_kb: str = "outside-in-research-kb"
    # Deprecated: Web IQ now runs via Foundry Responses API `web_search` tool (`filters.allowed_domains`).
    # Kept optional for non-breaking compatibility with legacy `.env` files during migration.
    foundry_iq_web_ks: str = ""
    foundry_iq_web_kb: str = ""

    # Foundry Responses API Web IQ (`web_search`) discovery & development clustering controls
    web_search_reasoning_effort: str = "medium"
    web_search_companion_reasoning_effort: str = "low"
    web_search_max_allowed_domains: int = 100
    facet_sweep_cooldown_hours: int = 24
    facet_sweep_overlap_hours: int = 2
    development_merge_window_hours: int = 48

    # Optional User-Assigned Managed Identity client ID
    azure_client_id: str | None = None

    # Microsoft Foundry Tracing (OpenTelemetry -> Azure Monitor / Application Insights)
    enable_tracing: bool = False
    enable_tracing_content: bool = True
    applicationinsights_connection_string: str = field(default="", repr=False)
    otel_service_name: str = "outside-in-api"

    # Workflow guardrails: max_revisions=3 => 1 initial pass + up to 3 revisions = 4 total evals
    max_revisions: int = 3
    unreachable_pause_days: int = 3
    allow_direct_internet: bool = True

    # Systems Thinking controls: eval trends, leases, cooldowns, backoff/quarantine, and retention bounds
    eval_trend_window_size: int = 20
    eval_trend_threshold: int = 11
    eval_trend_cooldown_runs: int = 10
    max_active_addendums_per_agent: int = 20
    workflow_lease_ttl_seconds: int = 300
    news_scout_site_cooldown_minutes: int = 60
    site_scout_candidate_cooldown_hours: int = 24
    research_max_item_failures: int = 3
    research_retry_backoff_minutes: int = 15
    max_linked_sites_per_parent: int = 10
    max_trust_propagation_depth: int = 1
    max_workflow_runs_retained: int = 200
    max_crawled_items_retained: int = 500
    max_notifications_retained: int = 100

    # Persona Action Agent eligibility, retry/quarantine, and retention controls
    action_min_importance_score: float = 65.0
    action_min_novelty_score: int = 70
    action_min_breadth_score: int = 70
    action_max_review_failures: int = 3
    action_retry_backoff_minutes: int = 15
    max_actions_retained: int = 200

    def __post_init__(self) -> None:
        if self.storage_mode not in VALID_STORAGE_MODES:
            raise ValueError(
                f"Invalid OUTSIDE_IN_STORAGE_MODE={self.storage_mode!r}; expected one of {sorted(VALID_STORAGE_MODES)}"
            )
        if self.workflow_backend not in VALID_WORKFLOW_BACKENDS:
            raise ValueError(
                f"Invalid OUTSIDE_IN_WORKFLOW_BACKEND={self.workflow_backend!r}; "
                f"expected one of {sorted(VALID_WORKFLOW_BACKENDS)}"
            )
        if self.auth_mode not in VALID_AUTH_MODES:
            raise ValueError(
                f"Invalid OUTSIDE_IN_AUTH_MODE={self.auth_mode!r}; expected one of {sorted(VALID_AUTH_MODES)}"
            )
        if self.max_revisions < 0:
            raise ValueError(f"max_revisions must be >= 0, got {self.max_revisions}")
        if self.unreachable_pause_days < 1:
            raise ValueError(f"unreachable_pause_days must be >= 1, got {self.unreachable_pause_days}")
        self.web_search_reasoning_effort = self.web_search_reasoning_effort.strip().lower()
        if self.web_search_reasoning_effort not in VALID_REASONING_EFFORTS:
            raise ValueError(
                f"Invalid OUTSIDE_IN_WEB_SEARCH_REASONING_EFFORT={self.web_search_reasoning_effort!r}; "
                f"expected one of {sorted(VALID_REASONING_EFFORTS)}"
            )
        self.web_search_companion_reasoning_effort = (
            self.web_search_companion_reasoning_effort.strip().lower()
        )
        if self.web_search_companion_reasoning_effort not in VALID_REASONING_EFFORTS:
            raise ValueError(
                "Invalid OUTSIDE_IN_WEB_SEARCH_COMPANION_REASONING_EFFORT="
                f"{self.web_search_companion_reasoning_effort!r}; "
                f"expected one of {sorted(VALID_REASONING_EFFORTS)}"
            )
        self.web_search_max_allowed_domains = max(1, min(100, int(self.web_search_max_allowed_domains)))
        for attr, min_val in (
            ("facet_sweep_cooldown_hours", 0),
            ("facet_sweep_overlap_hours", 0),
            ("development_merge_window_hours", 1),
            ("eval_trend_window_size", 1),
            ("eval_trend_threshold", 1),
            ("eval_trend_cooldown_runs", 0),
            ("max_active_addendums_per_agent", 1),
            ("workflow_lease_ttl_seconds", 1),
            ("news_scout_site_cooldown_minutes", 0),
            ("site_scout_candidate_cooldown_hours", 0),
            ("research_max_item_failures", 1),
            ("research_retry_backoff_minutes", 0),
            ("max_linked_sites_per_parent", 1),
            ("max_trust_propagation_depth", 0),
            ("max_workflow_runs_retained", 1),
            ("max_crawled_items_retained", 1),
            ("max_notifications_retained", 1),
            ("action_max_review_failures", 1),
            ("action_retry_backoff_minutes", 0),
            ("max_actions_retained", 1),
        ):
            val = getattr(self, attr)
            if val < min_val:
                raise ValueError(f"{attr} must be >= {min_val}, got {val}")

        if not math.isfinite(self.action_min_importance_score) or not (
            0.0 <= self.action_min_importance_score <= 100.0
        ):
            raise ValueError(
                f"action_min_importance_score must be between 0 and 100, got {self.action_min_importance_score}"
            )
        for score_attr in ("action_min_novelty_score", "action_min_breadth_score"):
            score_val = getattr(self, score_attr)
            if not (0 <= score_val <= 100):
                raise ValueError(f"{score_attr} must be between 0 and 100, got {score_val}")

        self.foundry_openai_endpoint = self.foundry_openai_endpoint.rstrip("/")
        self.foundry_services_endpoint = self.foundry_services_endpoint.rstrip("/")
        self.foundry_project_endpoint = self.foundry_project_endpoint.rstrip("/")
        self.foundry_speech_endpoint = self.foundry_speech_endpoint.rstrip("/")
        self.foundry_resource_id = self.foundry_resource_id.strip()
        if not self.foundry_speech_endpoint:
            self.foundry_speech_endpoint = _derive_speech_endpoint(
                self.foundry_services_endpoint,
                self.foundry_openai_endpoint,
                self.foundry_project_endpoint,
            )
        self.storage_account_url = self.storage_account_url.rstrip("/")
        self.search_endpoint = self.search_endpoint.rstrip("/")
        self.applicationinsights_connection_string = self.applicationinsights_connection_string.strip()
        self.otel_service_name = (self.otel_service_name or "").strip() or "outside-in-api"
        if self.azure_client_id is not None and not self.azure_client_id.strip():
            self.azure_client_id = None

    @property
    def max_eval_attempts(self) -> int:
        """Total bounded agent -> eval cycles (1 initial + max_revisions; default 4)."""
        return self.max_revisions + 1

    @property
    def hosted_podcast_producer(self) -> str:
        """Alias matching sibling hosted_* attributes."""
        return self.hosted_podcast_producer_name

    def resolve_foundry_speech_endpoint(self) -> str:
        """Return configured or derived Azure AI Services Speech endpoint."""
        if self.foundry_speech_endpoint:
            return self.foundry_speech_endpoint.rstrip("/")
        return _derive_speech_endpoint(
            self.foundry_services_endpoint,
            self.foundry_openai_endpoint,
            self.foundry_project_endpoint,
        )

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> Settings:
        """Load validated settings from environment variables."""
        env = os.environ if environ is None else environ
        client_id = env.get("AZURE_CLIENT_ID", "").strip() or None
        foundry_project_endpoint = env.get("OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT", "").strip()

        otel_sdk_disabled = env.get("OTEL_SDK_DISABLED", "").strip().lower() in {"true", "1"}
        raw_enable_tracing = env.get("OUTSIDE_IN_ENABLE_TRACING", "").strip()
        raw_enable_instr = env.get("ENABLE_INSTRUMENTATION", "").strip()
        if otel_sdk_disabled:
            enable_tracing = False
        elif raw_enable_tracing:
            enable_tracing = _parse_bool(raw_enable_tracing, False)
        elif raw_enable_instr:
            enable_tracing = _parse_bool(raw_enable_instr, False)
        else:
            enable_tracing = bool(foundry_project_endpoint)

        raw_tracing_content = (
            env.get("OUTSIDE_IN_ENABLE_TRACING_CONTENT", "").strip()
            or env.get("ENABLE_SENSITIVE_DATA", "").strip()
            or env.get("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "").strip()
        )
        enable_tracing_content = _parse_bool(raw_tracing_content, True)
        appinsights_conn_str = env.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "").strip()
        otel_service_name = env.get("OTEL_SERVICE_NAME", "outside-in-api").strip() or "outside-in-api"

        return cls(
            storage_mode=env.get("OUTSIDE_IN_STORAGE_MODE", "local").strip().lower(),  # type: ignore[arg-type]
            local_data_dir=env.get("OUTSIDE_IN_LOCAL_DATA_DIR", ".local-data").strip() or ".local-data",
            workflow_backend=env.get("OUTSIDE_IN_WORKFLOW_BACKEND", "local").strip().lower(),  # type: ignore[arg-type]
            auth_mode=env.get("OUTSIDE_IN_AUTH_MODE", "local-cli").strip().lower(),  # type: ignore[arg-type]
            foundry_openai_endpoint=env.get("OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT", "").strip(),
            foundry_services_endpoint=env.get("OUTSIDE_IN_FOUNDRY_SERVICES_ENDPOINT", "").strip(),
            foundry_project_endpoint=foundry_project_endpoint,
            foundry_speech_endpoint=env.get("OUTSIDE_IN_FOUNDRY_SPEECH_ENDPOINT", "").strip(),
            foundry_resource_id=env.get("OUTSIDE_IN_FOUNDRY_RESOURCE_ID", "").strip(),
            gpt_deployment=env.get("OUTSIDE_IN_GPT_DEPLOYMENT", "gpt-6.2-sol").strip() or "gpt-6.2-sol",
            decision_deployment=env.get("OUTSIDE_IN_DECISION_DEPLOYMENT", "Decision-1.1").strip()
            or "Decision-1.1",
            decision_model_name=env.get("OUTSIDE_IN_DECISION_MODEL_NAME", "Microsoft-Decision-1.1").strip()
            or "Microsoft-Decision-1.1",
            embedding_deployment=env.get("OUTSIDE_IN_EMBEDDING_DEPLOYMENT", "text-embedding-3-large").strip()
            or "text-embedding-3-large",
            podcast_tts_output_format=env.get(
                "OUTSIDE_IN_PODCAST_TTS_FORMAT", "audio-24khz-160kbitrate-mono-mp3"
            ).strip()
            or "audio-24khz-160kbitrate-mono-mp3",
            hosted_news_scout=env.get("OUTSIDE_IN_HOSTED_NEWS_SCOUT", "outside-in-news-scout").strip()
            or "outside-in-news-scout",
            hosted_trusted_site_scout=env.get(
                "OUTSIDE_IN_HOSTED_TRUSTED_SITE_SCOUT", "outside-in-trusted-site-scout"
            ).strip()
            or "outside-in-trusted-site-scout",
            hosted_research_author=env.get(
                "OUTSIDE_IN_HOSTED_RESEARCH_AUTHOR", "outside-in-research-author"
            ).strip()
            or "outside-in-research-author",
            hosted_feedback_provider=env.get(
                "OUTSIDE_IN_HOSTED_FEEDBACK_PROVIDER", "outside-in-feedback-provider"
            ).strip()
            or "outside-in-feedback-provider",
            hosted_podcast_producer_name=env.get(
                "OUTSIDE_IN_HOSTED_PODCAST_PRODUCER", "outside-in-podcast-producer"
            ).strip()
            or "outside-in-podcast-producer",
            hosted_action_agent=env.get("OUTSIDE_IN_HOSTED_ACTION_AGENT", "outside-in-action-agent").strip()
            or "outside-in-action-agent",
            storage_account_url=env.get("OUTSIDE_IN_STORAGE_ACCOUNT_URL", "").strip(),
            storage_container=env.get("OUTSIDE_IN_STORAGE_CONTAINER", "outside-in-insights").strip()
            or "outside-in-insights",
            storage_resource_id=env.get("OUTSIDE_IN_STORAGE_RESOURCE_ID", "").strip(),
            search_endpoint=env.get("OUTSIDE_IN_SEARCH_ENDPOINT", "").strip(),
            foundry_iq_api_version=env.get("OUTSIDE_IN_FOUNDRY_IQ_API_VERSION", "2025-11-01-preview").strip()
            or "2025-11-01-preview",
            foundry_iq_blob_ks=env.get("OUTSIDE_IN_FOUNDRY_IQ_BLOB_KS", "outside-in-blob-ks").strip()
            or "outside-in-blob-ks",
            foundry_iq_web_ks=env.get("OUTSIDE_IN_FOUNDRY_IQ_WEB_KS", "").strip(),
            foundry_iq_research_kb=env.get(
                "OUTSIDE_IN_FOUNDRY_IQ_RESEARCH_KB", "outside-in-research-kb"
            ).strip()
            or "outside-in-research-kb",
            foundry_iq_web_kb=env.get("OUTSIDE_IN_FOUNDRY_IQ_WEB_KB", "").strip(),
            web_search_reasoning_effort=env.get("OUTSIDE_IN_WEB_SEARCH_REASONING_EFFORT", "medium").strip()
            or "medium",
            web_search_companion_reasoning_effort=env.get(
                "OUTSIDE_IN_WEB_SEARCH_COMPANION_REASONING_EFFORT", "low"
            ).strip()
            or "low",
            web_search_max_allowed_domains=max(
                1,
                min(
                    100,
                    _parse_int(env.get("OUTSIDE_IN_WEB_SEARCH_MAX_ALLOWED_DOMAINS"), 100, minimum=1),
                ),
            ),
            facet_sweep_cooldown_hours=_parse_int(
                env.get("OUTSIDE_IN_FACET_SWEEP_COOLDOWN_HOURS"), 24, minimum=0
            ),
            facet_sweep_overlap_hours=_parse_int(
                env.get("OUTSIDE_IN_FACET_SWEEP_OVERLAP_HOURS"), 2, minimum=0
            ),
            development_merge_window_hours=_parse_int(
                env.get("OUTSIDE_IN_DEVELOPMENT_MERGE_WINDOW_HOURS"), 48, minimum=1
            ),
            azure_client_id=client_id,
            enable_tracing=enable_tracing,
            enable_tracing_content=enable_tracing_content,
            applicationinsights_connection_string=appinsights_conn_str,
            otel_service_name=otel_service_name,
            max_revisions=_parse_int(env.get("OUTSIDE_IN_MAX_REVISIONS"), 3, minimum=0),
            unreachable_pause_days=_parse_int(env.get("OUTSIDE_IN_UNREACHABLE_PAUSE_DAYS"), 3, minimum=1),
            allow_direct_internet=_parse_bool(env.get("OUTSIDE_IN_ALLOW_DIRECT_INTERNET"), True),
            eval_trend_window_size=_parse_int(env.get("OUTSIDE_IN_EVAL_TREND_WINDOW_SIZE"), 20, minimum=1),
            eval_trend_threshold=_parse_int(env.get("OUTSIDE_IN_EVAL_TREND_THRESHOLD"), 11, minimum=1),
            eval_trend_cooldown_runs=_parse_int(
                env.get("OUTSIDE_IN_EVAL_TREND_COOLDOWN_RUNS"), 10, minimum=0
            ),
            max_active_addendums_per_agent=_parse_int(
                env.get("OUTSIDE_IN_MAX_ACTIVE_ADDENDUMS"), 20, minimum=1
            ),
            workflow_lease_ttl_seconds=_parse_int(
                env.get("OUTSIDE_IN_WORKFLOW_LEASE_TTL_SECONDS"), 300, minimum=1
            ),
            news_scout_site_cooldown_minutes=_parse_int(
                env.get("OUTSIDE_IN_NEWS_SCOUT_SITE_COOLDOWN_MINUTES"), 60, minimum=0
            ),
            site_scout_candidate_cooldown_hours=_parse_int(
                env.get("OUTSIDE_IN_SITE_SCOUT_CANDIDATE_COOLDOWN_HOURS"), 24, minimum=0
            ),
            research_max_item_failures=_parse_int(
                env.get("OUTSIDE_IN_RESEARCH_MAX_ITEM_FAILURES"), 3, minimum=1
            ),
            research_retry_backoff_minutes=_parse_int(
                env.get("OUTSIDE_IN_RESEARCH_RETRY_BACKOFF_MINUTES"), 15, minimum=0
            ),
            max_linked_sites_per_parent=_parse_int(
                env.get("OUTSIDE_IN_MAX_LINKED_SITES_PER_PARENT"), 10, minimum=1
            ),
            max_trust_propagation_depth=_parse_int(
                env.get("OUTSIDE_IN_MAX_TRUST_PROPAGATION_DEPTH"), 1, minimum=0
            ),
            max_workflow_runs_retained=_parse_int(
                env.get("OUTSIDE_IN_MAX_WORKFLOW_RUNS_RETAINED"), 200, minimum=1
            ),
            max_crawled_items_retained=_parse_int(
                env.get("OUTSIDE_IN_MAX_CRAWLED_ITEMS_RETAINED"), 500, minimum=1
            ),
            max_notifications_retained=_parse_int(
                env.get("OUTSIDE_IN_MAX_NOTIFICATIONS_RETAINED"), 100, minimum=1
            ),
            action_min_importance_score=_parse_float(
                env.get("OUTSIDE_IN_ACTION_MIN_IMPORTANCE"), 65.0, minimum=0.0, maximum=100.0
            ),
            action_min_novelty_score=_parse_int(
                env.get("OUTSIDE_IN_ACTION_MIN_NOVELTY"), 70, minimum=0, maximum=100
            ),
            action_min_breadth_score=_parse_int(
                env.get("OUTSIDE_IN_ACTION_MIN_BREADTH"), 70, minimum=0, maximum=100
            ),
            action_max_review_failures=_parse_int(
                env.get("OUTSIDE_IN_ACTION_MAX_REVIEW_FAILURES"), 3, minimum=1
            ),
            action_retry_backoff_minutes=_parse_int(
                env.get("OUTSIDE_IN_ACTION_RETRY_BACKOFF_MINUTES"), 15, minimum=0
            ),
            max_actions_retained=_parse_int(env.get("OUTSIDE_IN_MAX_ACTIONS_RETAINED"), 200, minimum=1),
        )

    def validate_live_llm_config(self) -> None:
        """Ensure Microsoft Foundry LLM and Decision endpoints are configured."""
        missing: list[str] = []
        if not self.foundry_openai_endpoint or "<" in self.foundry_openai_endpoint:
            missing.append("OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT")
        if not self.foundry_services_endpoint or "<" in self.foundry_services_endpoint:
            missing.append("OUTSIDE_IN_FOUNDRY_SERVICES_ENDPOINT")
        if self.workflow_backend == "hosted" and (
            not self.foundry_project_endpoint or "<" in self.foundry_project_endpoint
        ):
            missing.append("OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT")
        if missing:
            joined = ", ".join(missing)
            raise ValueError(
                "Outside-in Insights requires a configured Microsoft Foundry LLM to run. "
                f"Set {joined} in `.env` (see `.env.example` and `QUICKSTART.md`) and "
                "authenticate via `az login` (local-cli) or Managed Identity."
            )

    def hosted_agent_name(self, workflow: str) -> str:
        """Return the configured Foundry Hosted Agent name for a workflow identifier."""
        mapping = {
            "news_scout": self.hosted_news_scout,
            "trusted_site_scout": self.hosted_trusted_site_scout,
            "research_author": self.hosted_research_author,
            "feedback_provider": self.hosted_feedback_provider,
            "podcast_producer": self.hosted_podcast_producer_name,
            "action_agent": self.hosted_action_agent,
        }
        if workflow not in mapping:
            raise ValueError(f"Unknown workflow {workflow!r}; expected one of {sorted(mapping)}")
        return mapping[workflow]
