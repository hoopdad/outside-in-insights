"""Outside-in Insights multi-agent package."""

from outside_in_agents.auth import (
    AI_FOUNDRY_SCOPE,
    COGNITIVE_SERVICES_SCOPE,
    SEARCH_SCOPE,
    STORAGE_SCOPE,
    create_http_client,
    get_bearer_token,
    get_entra_credential,
    sandbox_ssl_context,
)
from outside_in_agents.config import Settings
from outside_in_agents.decision_evaluator import DecisionEvaluator
from outside_in_agents.foundry_iq import FoundryIQClient
from outside_in_agents.foundry_llm import FoundryLLMClient
from outside_in_agents.models import (
    AddendumRule,
    CrawlItem,
    EvaluationCheck,
    EvaluationResult,
    FeedbackRecord,
    FeedbackRequest,
    GoalConfig,
    RelatedArticleRef,
    ResearchArticle,
    SiteRecord,
    SiteStatus,
    SourceRef,
    UnreachableAlert,
    WorkflowRun,
)
from outside_in_agents.storage import (
    AzureBlobStorageRepository,
    LocalFileStorageRepository,
    StorageRepository,
    create_storage_repository,
)
from outside_in_agents.workflows import (
    WorkflowExecutionOutcome,
    run_evaluated_workflow,
    run_feedback_provider_workflow,
    run_news_scout_workflow,
    run_research_author_workflow,
    run_trusted_site_scout_workflow,
)

__all__ = [
    "AI_FOUNDRY_SCOPE",
    "COGNITIVE_SERVICES_SCOPE",
    "SEARCH_SCOPE",
    "STORAGE_SCOPE",
    "AddendumRule",
    "AzureBlobStorageRepository",
    "CrawlItem",
    "DecisionEvaluator",
    "EvaluationCheck",
    "EvaluationResult",
    "FeedbackRecord",
    "FeedbackRequest",
    "FoundryIQClient",
    "FoundryLLMClient",
    "GoalConfig",
    "LocalFileStorageRepository",
    "RelatedArticleRef",
    "ResearchArticle",
    "Settings",
    "SiteRecord",
    "SiteStatus",
    "SourceRef",
    "StorageRepository",
    "UnreachableAlert",
    "WorkflowExecutionOutcome",
    "WorkflowRun",
    "create_http_client",
    "create_storage_repository",
    "get_bearer_token",
    "get_entra_credential",
    "run_evaluated_workflow",
    "run_feedback_provider_workflow",
    "run_news_scout_workflow",
    "run_research_author_workflow",
    "run_trusted_site_scout_workflow",
    "sandbox_ssl_context",
]
