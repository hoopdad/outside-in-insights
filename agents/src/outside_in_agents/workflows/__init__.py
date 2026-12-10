"""Microsoft Agent Framework workflows for Outside-in Insights."""

from outside_in_agents.workflows.feedback_provider import run_feedback_provider_workflow
from outside_in_agents.workflows.news_scout import run_news_scout_workflow
from outside_in_agents.workflows.research_author import run_research_author_workflow
from outside_in_agents.workflows.runner import WorkflowExecutionOutcome, run_evaluated_workflow
from outside_in_agents.workflows.trusted_site_scout import run_trusted_site_scout_workflow

__all__ = [
    "WorkflowExecutionOutcome",
    "run_evaluated_workflow",
    "run_feedback_provider_workflow",
    "run_news_scout_workflow",
    "run_research_author_workflow",
    "run_trusted_site_scout_workflow",
]
