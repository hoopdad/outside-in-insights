"""Microsoft Agent Framework (`@tool`) offline Foundry IQ tool factory.

Bound to `ResearchAuthorAgent` so it actively searches prior research articles
in Foundry IQ (Azure Blob Knowledge Base / Storage corpus) without ever touching
Web IQ or the public internet.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from agent_framework import FunctionTool, tool

from outside_in_agents.helpers.foundry_iq import FoundryIQClient


@dataclass(frozen=True, slots=True)
class FoundryIQToolSet:
    """Strictly offline Foundry IQ tools for `ResearchAuthorAgent`."""

    search_foundry_iq_related_articles: FunctionTool

    def as_list(self) -> list[FunctionTool]:
        return [self.search_foundry_iq_related_articles]


def build_research_foundry_iq_tools(foundry_iq: FoundryIQClient) -> FoundryIQToolSet:
    """Build the offline Foundry IQ related-article search tool for `ResearchAuthorAgent`."""

    @tool(
        name="search_foundry_iq_related_articles",
        description=(
            "Search the strictly offline Foundry IQ knowledge base (Azure Blob research corpus) "
            "for prior published research articles related to a topic or query."
        ),
    )
    async def search_foundry_iq_related_articles(query: str, top: int = 4) -> str:
        bounded_top = max(1, min(top, 8))
        hits = await foundry_iq.retrieve_from_foundry_iq(query=query, top=bounded_top)
        return json.dumps(hits, ensure_ascii=False)

    return FoundryIQToolSet(search_foundry_iq_related_articles=search_foundry_iq_related_articles)
