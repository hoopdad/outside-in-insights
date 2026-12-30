"""Outside-in Insights multi-agent package.

Top-level modules expose the seven explicit Microsoft Agent Framework agents and
their six bounded `agent -> eval` workflows (up to 4 passes via Decision 1.1):
- `eval.py` (`EvalAgent`)
- `news_scout_agent.py` + `news_scout_workflow.py`
- `trusted_site_scout_agent.py` + `trusted_site_scout_workflow.py`
- `feedback_provider_agent.py` + `feedback_provider.py`
- `research_author_agent.py` + `research_author.py`
- `podcast_producer_agent.py` + `podcast_producer.py`
- `action_agent.py` + `action_agent_workflow.py`
"""

from outside_in_agents.action_agent import ActionAgent
from outside_in_agents.action_agent_workflow import (
    build_action_agent_workflow,
    run_action_agent,
)
from outside_in_agents.eval import (
    DEFAULT_MAX_ATTEMPTS,
    DraftArtifactRef,
    EvalAgent,
    EvalOutcomeRef,
    WorkflowStart,
)
from outside_in_agents.feedback_provider import (
    build_feedback_provider_workflow,
    run_feedback_provider,
)
from outside_in_agents.feedback_provider_agent import FeedbackProviderAgent
from outside_in_agents.helpers.auth import (
    AI_FOUNDRY_SCOPE,
    COGNITIVE_SERVICES_SCOPE,
    SEARCH_SCOPE,
    STORAGE_SCOPE,
    create_http_client,
    get_bearer_token,
    get_entra_credential,
    sandbox_ssl_context,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.foundry_iq import FoundryIQClient
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.foundry_tts import FoundryTTSClient, FoundryTTSError
from outside_in_agents.helpers.models import (
    ActionItem,
    ActionReviewRecord,
    AddendumRule,
    ArtifactRef,
    AutoApprovalRule,
    CrawlItem,
    EvaluationCheck,
    EvaluationResult,
    FeedbackRecord,
    FeedbackRequest,
    GoalConfig,
    LastUserProfile,
    PersonaProfile,
    PersonaWorkspace,
    PodcastEpisode,
    PodcastStorySegment,
    RelatedArticleRef,
    ResearchArticle,
    SiteRecord,
    SiteStatus,
    SourceRef,
    TopStoryRef,
    TopStoryStock,
    UnreachableAlert,
    VoiceProfile,
    VoiceRotationState,
    WorkflowRun,
)
from outside_in_agents.helpers.storage import (
    AzureBlobStorageRepository,
    LocalFileStorageRepository,
    StorageRepository,
    create_storage_repository,
)
from outside_in_agents.helpers.systemone_client import (
    DecisionBackpressure,
    DecisionProviderError,
    SystemOneDecisionClient,
)
from outside_in_agents.news_scout_agent import NewsScoutAgent
from outside_in_agents.news_scout_workflow import (
    build_news_scout_workflow,
    run_news_scout,
)
from outside_in_agents.podcast_producer import (
    build_podcast_producer_workflow,
    run_podcast_producer,
)
from outside_in_agents.podcast_producer_agent import PodcastProducerAgent
from outside_in_agents.research_author import (
    build_research_author_workflow,
    run_research_author,
)
from outside_in_agents.research_author_agent import ResearchAuthorAgent
from outside_in_agents.trusted_site_scout_agent import TrustedSiteScoutAgent
from outside_in_agents.trusted_site_scout_workflow import (
    build_trusted_site_scout_workflow,
    run_trusted_site_scout,
)

__all__ = [
    "AI_FOUNDRY_SCOPE",
    "COGNITIVE_SERVICES_SCOPE",
    "DEFAULT_MAX_ATTEMPTS",
    "SEARCH_SCOPE",
    "STORAGE_SCOPE",
    "ActionAgent",
    "ActionItem",
    "ActionReviewRecord",
    "AddendumRule",
    "ArtifactRef",
    "AutoApprovalRule",
    "AzureBlobStorageRepository",
    "CrawlItem",
    "DecisionBackpressure",
    "DecisionProviderError",
    "DraftArtifactRef",
    "EvalAgent",
    "EvalOutcomeRef",
    "EvaluationCheck",
    "EvaluationResult",
    "FeedbackProviderAgent",
    "FeedbackRecord",
    "FeedbackRequest",
    "FoundryIQClient",
    "FoundryLLMClient",
    "FoundryTTSClient",
    "FoundryTTSError",
    "GoalConfig",
    "LastUserProfile",
    "LocalFileStorageRepository",
    "NewsScoutAgent",
    "PersonaProfile",
    "PersonaWorkspace",
    "PodcastEpisode",
    "PodcastProducerAgent",
    "PodcastStorySegment",
    "RelatedArticleRef",
    "ResearchArticle",
    "ResearchAuthorAgent",
    "Settings",
    "SiteRecord",
    "SiteStatus",
    "SourceRef",
    "StorageRepository",
    "SystemOneDecisionClient",
    "TopStoryRef",
    "TopStoryStock",
    "TrustedSiteScoutAgent",
    "UnreachableAlert",
    "VoiceProfile",
    "VoiceRotationState",
    "WorkflowRun",
    "WorkflowStart",
    "build_action_agent_workflow",
    "build_feedback_provider_workflow",
    "build_news_scout_workflow",
    "build_podcast_producer_workflow",
    "build_research_author_workflow",
    "build_trusted_site_scout_workflow",
    "create_http_client",
    "create_storage_repository",
    "get_bearer_token",
    "get_entra_credential",
    "run_action_agent",
    "run_feedback_provider",
    "run_news_scout",
    "run_podcast_producer",
    "run_research_author",
    "run_trusted_site_scout",
    "sandbox_ssl_context",
]
