"""Foundry LLM wrapper using Microsoft Agent Framework and GPT Sol 6.2.

In `real` mode, uses Microsoft Agent Framework's `Agent` + `OpenAIChatClient`
backed by `AsyncAzureOpenAI` with Entra ID bearer tokens (zero API keys) and
strict sandbox TLS (`trust_env=False`).

In `stub` mode, provides deterministic, realistic responses for offline tests
and local development without calling Azure endpoints.
"""

from __future__ import annotations

import json
import re
from typing import Any

from outside_in_agents.auth import (
    COGNITIVE_SERVICES_SCOPE,
    create_http_client,
    make_async_token_provider,
)
from outside_in_agents.config import Settings


def _extract_json_block(text: str) -> dict[str, Any]:
    """Extract and parse a JSON object from raw LLM output (with or without code fences)."""
    stripped = text.strip()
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
    """Async LLM client targeting GPT Sol 6.2 through Microsoft Agent Framework."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._http_client: Any | None = None
        self._credential: Any | None = None
        self._openai_client: Any | None = None
        self._chat_client: Any | None = None

    @property
    def is_real(self) -> bool:
        return self._settings.agent_mode == "real"

    def _ensure_chat_client(self) -> Any:
        if self._chat_client is not None:
            return self._chat_client

        endpoint = self._settings.foundry_openai_endpoint
        if not endpoint:
            raise ValueError("OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT is required when OUTSIDE_IN_AGENT_MODE=real")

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

    async def run_agent_text(
        self,
        *,
        agent_name: str,
        instructions: str,
        prompt: str,
    ) -> str:
        """Execute a single Microsoft Agent Framework Agent turn returning plain text."""
        if not self.is_real:
            raise RuntimeError(
                "run_agent_text requires real mode; use generate_json or stub helpers in stub mode."
            )

        from agent_framework import Agent

        chat_client = self._ensure_chat_client()
        agent = Agent(
            client=chat_client,
            name=agent_name,
            instructions=instructions,
        )
        response = await agent.run(prompt)
        return (response.text or "").strip()

    async def generate_json(
        self,
        *,
        agent_name: str,
        instructions: str,
        prompt: str,
        fallback_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute an Agent turn expecting a strict JSON object response."""
        if not self.is_real:
            if fallback_payload is not None:
                return fallback_payload
            return {"agent": agent_name, "mode": "stub", "status": "ok"}

        json_instructions = (
            f"{instructions}\n\n"
            "Return ONLY a valid JSON object matching the requested schema. "
            "Do not wrap the response in prose outside the JSON object."
        )
        raw = await self.run_agent_text(
            agent_name=agent_name,
            instructions=json_instructions,
            prompt=prompt,
        )
        try:
            return _extract_json_block(raw)
        except Exception as exc:
            repair_prompt = (
                "The previous output could not be parsed as valid JSON. "
                f"Parser error: {exc}. Convert the following content into ONLY a valid JSON object:\n\n{raw}"
            )
            repaired = await self.run_agent_text(
                agent_name=agent_name,
                instructions="You repair malformed JSON into a single valid JSON object. Return JSON only.",
                prompt=repair_prompt,
            )
            return _extract_json_block(repaired)

    async def close(self) -> None:
        if self._openai_client is not None and hasattr(self._openai_client, "close"):
            await self._openai_client.close()
        if self._http_client is not None:
            await self._http_client.aclose()
        if self._credential is not None and hasattr(self._credential, "close"):
            await self._credential.close()
        self._openai_client = None
        self._chat_client = None
        self._http_client = None
        self._credential = None
