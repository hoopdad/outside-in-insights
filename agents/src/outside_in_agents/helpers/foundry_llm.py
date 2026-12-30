"""Microsoft Foundry LLM client backed by Microsoft Agent Framework (`Agent` + `OpenAIChatClient`).

Uses Entra ID bearer tokens exclusively (zero API keys) and strict sandbox TLS
(`trust_env=False`). Every primary agent creates a real MAF ``Agent`` bound to
this chat client and its domain tools. No stub or mock fallback lives here;
isolated tests inject a fake ``SupportsChatGetResponse`` chat client via DI.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from agent_framework import Agent

from outside_in_agents.helpers.auth import (
    COGNITIVE_SERVICES_SCOPE,
    create_http_client,
    make_async_token_provider,
)
from outside_in_agents.helpers.config import Settings


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract and parse a JSON object from LLM text (with or without code fences)."""
    stripped = (text or "").strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.DOTALL)
    candidate = fence_match.group(1) if fence_match else stripped
    if not candidate.startswith("{"):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end != -1 and end > start:
            candidate = candidate[start : end + 1]
    parsed = json.loads(candidate)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object from LLM, got {type(parsed).__name__}")
    return parsed


class FoundryLLMClient:
    """Async Microsoft Foundry client constructing real MAF ``Agent`` instances."""

    def __init__(
        self,
        settings: Settings,
        *,
        chat_client: Any | None = None,
    ) -> None:
        self._settings = settings
        self._injected_chat_client = chat_client is not None
        self._chat_client: Any | None = chat_client
        self._http_client: Any | None = None
        self._credential: Any | None = None
        self._openai_client: Any | None = None

    def get_chat_client(self) -> Any:
        """Return the MAF ``OpenAIChatClient`` (or injected chat client in tests)."""
        if self._chat_client is not None:
            return self._chat_client

        endpoint = self._settings.foundry_openai_endpoint
        if not endpoint:
            raise ValueError(
                "OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT is required to invoke Microsoft Foundry models."
            )

        from agent_framework.openai import OpenAIChatClient
        from openai import AsyncAzureOpenAI

        token_provider, credential = make_async_token_provider(
            self._settings,
            scope=COGNITIVE_SERVICES_SCOPE,
        )
        http_client = create_http_client(timeout=120.0)
        openai_client = AsyncAzureOpenAI(
            base_url=f"{endpoint.rstrip('/')}/openai/v1/",
            api_version="preview",
            azure_ad_token_provider=token_provider,
            max_retries=0,
            http_client=http_client,
        )
        chat_client = OpenAIChatClient(
            model=self._settings.gpt_deployment,
            async_client=openai_client,
        )
        self._credential = credential
        self._http_client = http_client
        self._openai_client = openai_client
        self._chat_client = chat_client
        return chat_client

    def create_agent(
        self,
        *,
        name: str,
        instructions: str,
        tools: Sequence[Any] | None = None,
        description: str | None = None,
    ) -> Agent:
        """Create a real Microsoft Agent Framework ``Agent`` with bound tools."""
        return Agent(
            client=self.get_chat_client(),
            name=name,
            description=description,
            instructions=instructions,
            tools=list(tools) if tools else None,
        )

    async def run_agent_for_json(
        self,
        agent: Agent,
        prompt: str,
    ) -> dict[str, Any]:
        """Run a MAF ``Agent`` turn (including any tool calls) and parse a JSON object."""
        response = await agent.run(prompt)
        raw = (response.text or "").strip()
        try:
            return extract_json_object(raw)
        except Exception as exc:
            repair_agent = self.create_agent(
                name=f"{agent.name or 'agent'}_json_repair",
                instructions="Convert the supplied content into ONLY one valid JSON object. Return JSON only.",
            )
            repaired = await repair_agent.run(
                f"Previous output could not be parsed as valid JSON ({exc}). "
                f"Convert it into ONLY one valid JSON object:\n\n{raw}"
            )
            return extract_json_object((repaired.text or "").strip())

    async def run_agent_to_artifact(
        self,
        agent: Agent,
        prompt: str,
        *,
        storage_tools: Any,
        draft_path: str,
        postprocess: Any | None = None,
    ) -> dict[str, Any]:
        """Run a MAF ``Agent`` turn and ensure its JSON draft is persisted to durable storage."""
        response = await agent.run(prompt)
        existing_raw = await storage_tools.read_storage_artifact(path=draft_path)
        existing = json.loads(existing_raw) if isinstance(existing_raw, str) else existing_raw
        if isinstance(existing, dict):
            candidate = existing
        else:
            raw = (response.text or "").strip()
            try:
                candidate = extract_json_object(raw)
            except Exception as exc:
                repair_agent = self.create_agent(
                    name=f"{agent.name or 'agent'}_json_repair",
                    instructions="Convert the supplied content into ONLY one valid JSON object. Return JSON only.",
                )
                repaired = await repair_agent.run(
                    f"Previous output could not be parsed as valid JSON ({exc}). "
                    f"Convert it into ONLY one valid JSON object:\n\n{raw}"
                )
                candidate = extract_json_object((repaired.text or "").strip())

        if postprocess is not None:
            candidate = postprocess(candidate)
        await storage_tools.write_storage_artifact(
            path=draft_path,
            payload_json=json.dumps(candidate, ensure_ascii=False),
        )
        return candidate

    async def close(self) -> None:
        if not self._injected_chat_client:
            if self._openai_client is not None and hasattr(self._openai_client, "close"):
                await self._openai_client.close()
            if self._http_client is not None:
                await self._http_client.aclose()
            if self._credential is not None and hasattr(self._credential, "close"):
                await self._credential.close()
            self._chat_client = None
        self._openai_client = None
        self._http_client = None
        self._credential = None
