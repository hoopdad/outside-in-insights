"""Configuration management for Outside-in Insights agents."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

AgentMode = Literal["stub", "real"]
StorageMode = Literal["local", "azure_blob"]
WorkflowBackend = Literal["local", "hosted"]
AuthMode = Literal["managed-identity", "local-cli"]

VALID_AGENT_MODES: frozenset[str] = frozenset({"stub", "real"})
VALID_STORAGE_MODES: frozenset[str] = frozenset({"local", "azure_blob"})
VALID_WORKFLOW_BACKENDS: frozenset[str] = frozenset({"local", "hosted"})
VALID_AUTH_MODES: frozenset[str] = frozenset({"managed-identity", "local-cli"})


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int, *, minimum: int = 1) -> int:
    if value is None or value.strip() == "":
        return default
    parsed = int(value.strip())
    if parsed < minimum:
        raise ValueError(f"Expected integer >= {minimum}, got {parsed}")
    return parsed


@dataclass(slots=True)
class Settings:
    """Runtime settings loaded from OUTSIDE_IN_* environment variables."""

    agent_mode: AgentMode = "real"
    storage_mode: StorageMode = "local"
    local_data_dir: str = ".local-data"
    workflow_backend: WorkflowBackend = "local"
    auth_mode: AuthMode = "local-cli"

    # Microsoft Foundry endpoints and deployments (Entra ID auth only)
    foundry_openai_endpoint: str = ""
    foundry_services_endpoint: str = ""
    foundry_project_endpoint: str = ""
    gpt_deployment: str = "gpt-6.2-sol"
    decision_deployment: str = "Decision-1.1"
    decision_model_name: str = "Microsoft-Decision-1.1"
    embedding_deployment: str = "text-embedding-3-large"

    # Foundry Hosted Agent names (used when workflow_backend == "hosted")
    hosted_news_scout: str = "outside-in-news-scout"
    hosted_trusted_site_scout: str = "outside-in-trusted-site-scout"
    hosted_research_author: str = "outside-in-research-author"
    hosted_feedback_provider: str = "outside-in-feedback-provider"

    # Azure Storage (Entra ID RBAC)
    storage_account_url: str = ""
    storage_container: str = "outside-in-insights"
    storage_resource_id: str = ""

    # Foundry IQ (Azure AI Search) & Web IQ
    search_endpoint: str = ""
    foundry_iq_api_version: str = "2025-11-01-preview"
    foundry_iq_blob_ks: str = "outside-in-blob-ks"
    foundry_iq_web_ks: str = "outside-in-web-iq"
    foundry_iq_research_kb: str = "outside-in-research-kb"
    foundry_iq_web_kb: str = "outside-in-web-kb"

    # Optional User-Assigned Managed Identity client ID
    azure_client_id: str | None = None

    # Workflow guardrails
    max_revisions: int = 3
    unreachable_pause_days: int = 3
    allow_direct_internet: bool = True

    def __post_init__(self) -> None:
        if self.agent_mode not in VALID_AGENT_MODES:
            raise ValueError(
                f"Invalid OUTSIDE_IN_AGENT_MODE={self.agent_mode!r}; expected one of {sorted(VALID_AGENT_MODES)}"
            )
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
        if self.max_revisions < 1:
            raise ValueError(f"max_revisions must be >= 1, got {self.max_revisions}")
        if self.unreachable_pause_days < 1:
            raise ValueError(f"unreachable_pause_days must be >= 1, got {self.unreachable_pause_days}")

        self.foundry_openai_endpoint = self.foundry_openai_endpoint.rstrip("/")
        self.foundry_services_endpoint = self.foundry_services_endpoint.rstrip("/")
        self.foundry_project_endpoint = self.foundry_project_endpoint.rstrip("/")
        self.storage_account_url = self.storage_account_url.rstrip("/")
        self.search_endpoint = self.search_endpoint.rstrip("/")
        if self.azure_client_id is not None and not self.azure_client_id.strip():
            self.azure_client_id = None

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> Settings:
        """Load validated settings from environment variables."""
        env = os.environ if environ is None else environ
        client_id = env.get("AZURE_CLIENT_ID", "").strip() or None
        return cls(
            agent_mode=env.get("OUTSIDE_IN_AGENT_MODE", "real").strip().lower(),  # type: ignore[arg-type]
            storage_mode=env.get("OUTSIDE_IN_STORAGE_MODE", "local").strip().lower(),  # type: ignore[arg-type]
            local_data_dir=env.get("OUTSIDE_IN_LOCAL_DATA_DIR", ".local-data").strip() or ".local-data",
            workflow_backend=env.get("OUTSIDE_IN_WORKFLOW_BACKEND", "local").strip().lower(),  # type: ignore[arg-type]
            auth_mode=env.get("OUTSIDE_IN_AUTH_MODE", "local-cli").strip().lower(),  # type: ignore[arg-type]
            foundry_openai_endpoint=env.get("OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT", "").strip(),
            foundry_services_endpoint=env.get("OUTSIDE_IN_FOUNDRY_SERVICES_ENDPOINT", "").strip(),
            foundry_project_endpoint=env.get("OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT", "").strip(),
            gpt_deployment=env.get("OUTSIDE_IN_GPT_DEPLOYMENT", "gpt-6.2-sol").strip() or "gpt-6.2-sol",
            decision_deployment=env.get("OUTSIDE_IN_DECISION_DEPLOYMENT", "Decision-1.1").strip()
            or "Decision-1.1",
            decision_model_name=env.get("OUTSIDE_IN_DECISION_MODEL_NAME", "Microsoft-Decision-1.1").strip()
            or "Microsoft-Decision-1.1",
            embedding_deployment=env.get("OUTSIDE_IN_EMBEDDING_DEPLOYMENT", "text-embedding-3-large").strip()
            or "text-embedding-3-large",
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
            storage_account_url=env.get("OUTSIDE_IN_STORAGE_ACCOUNT_URL", "").strip(),
            storage_container=env.get("OUTSIDE_IN_STORAGE_CONTAINER", "outside-in-insights").strip()
            or "outside-in-insights",
            storage_resource_id=env.get("OUTSIDE_IN_STORAGE_RESOURCE_ID", "").strip(),
            search_endpoint=env.get("OUTSIDE_IN_SEARCH_ENDPOINT", "").strip(),
            foundry_iq_api_version=env.get("OUTSIDE_IN_FOUNDRY_IQ_API_VERSION", "2025-11-01-preview").strip()
            or "2025-11-01-preview",
            foundry_iq_blob_ks=env.get("OUTSIDE_IN_FOUNDRY_IQ_BLOB_KS", "outside-in-blob-ks").strip()
            or "outside-in-blob-ks",
            foundry_iq_web_ks=env.get("OUTSIDE_IN_FOUNDRY_IQ_WEB_KS", "outside-in-web-iq").strip()
            or "outside-in-web-iq",
            foundry_iq_research_kb=env.get(
                "OUTSIDE_IN_FOUNDRY_IQ_RESEARCH_KB", "outside-in-research-kb"
            ).strip()
            or "outside-in-research-kb",
            foundry_iq_web_kb=env.get("OUTSIDE_IN_FOUNDRY_IQ_WEB_KB", "outside-in-web-kb").strip()
            or "outside-in-web-kb",
            azure_client_id=client_id,
            max_revisions=_parse_int(env.get("OUTSIDE_IN_MAX_REVISIONS"), 3, minimum=1),
            unreachable_pause_days=_parse_int(env.get("OUTSIDE_IN_UNREACHABLE_PAUSE_DAYS"), 3, minimum=1),
            allow_direct_internet=_parse_bool(env.get("OUTSIDE_IN_ALLOW_DIRECT_INTERNET"), True),
        )

    def validate_live_llm_config(self) -> None:
        """Ensure Microsoft Foundry LLM endpoints are configured for live execution."""
        if self.agent_mode != "real":
            return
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
        }
        if workflow not in mapping:
            raise ValueError(f"Unknown workflow {workflow!r}; expected one of {sorted(mapping)}")
        return mapping[workflow]
