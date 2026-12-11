"""Foundry IQ (Azure AI Search) async client for the offline Research Author corpus.

Uses Entra ID authentication (`https://search.azure.com/.default`) with strict
sandbox TLS (`trust_env=False`). When `search_endpoint` is configured, talks
directly to Azure AI Search Foundry IQ (`outside-in-research-kb` /
`outside-in-blob-ks`); when `search_endpoint` is unset in local-only
development, `retrieve_from_foundry_iq` queries the local/Azure Storage research
corpus directly (never the public internet).

NOTE: Web IQ discovery for News Scout and Trusted Source Scout now runs via
Foundry Responses API `web_search` (`helpers/web_search_client.py`). The legacy
Azure AI Search `web` Knowledge Source / Web KB methods remain on this client as
deprecated compatibility shims until legacy callers are fully retired.
"""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import urlparse

from outside_in_agents.helpers.auth import (
    SEARCH_SCOPE,
    create_http_client,
    get_bearer_token,
    get_entra_credential,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.storage import StorageRepository

_TOKEN_RE = re.compile(r"[a-zA-Z0-9]{3,}")
_STOP_WORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "are",
        "was",
        "were",
        "have",
        "has",
        "had",
        "will",
        "can",
        "not",
        "but",
        "all",
        "our",
        "their",
        "its",
        "more",
        "about",
        "across",
        "over",
    }
)


def _normalize_domain(value: str) -> str:
    raw = value.strip().lower()
    if "://" in raw:
        raw = urlparse(raw).hostname or raw
    return raw.split("/")[0].split(":")[0].strip(".")


def _tokenize(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOP_WORDS}


class FoundryIQClient:
    """Async client for Azure AI Search Foundry IQ Knowledge Bases and Web IQ Knowledge Sources."""

    def __init__(
        self,
        settings: Settings,
        storage: StorageRepository | None = None,
    ) -> None:
        self._settings = settings
        self._storage = storage
        self._credential: Any | None = None
        self._http_client: Any | None = None

    @property
    def is_live_azure(self) -> bool:
        return bool(self._settings.search_endpoint)

    def _ensure_clients(self) -> tuple[Any, Any]:
        if self._credential is None:
            self._credential = get_entra_credential(self._settings)
        if self._http_client is None:
            self._http_client = create_http_client(timeout=45.0)
        return self._credential, self._http_client

    async def _auth_headers(self) -> dict[str, str]:
        credential, _ = self._ensure_clients()
        token = await get_bearer_token(
            self._settings,
            SEARCH_SCOPE,
            credential=credential,
        )
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def build_web_iq_payload(
        self,
        allowed_domains: list[str],
        blocked_domains: list[str] | None = None,
    ) -> dict[str, Any]:
        """DEPRECATED/RETIRED: Build legacy Foundry IQ Web Knowledge Source PUT payload.

        Web IQ domain filtering now runs directly via Foundry Responses API
        ``web_search`` ``filters.allowed_domains`` (see ``WebSearchClient``).
        """
        norm_allowed = sorted({_normalize_domain(d) for d in allowed_domains if _normalize_domain(d)})
        norm_blocked = sorted({_normalize_domain(d) for d in (blocked_domains or []) if _normalize_domain(d)})
        norm_allowed = [d for d in norm_allowed if d not in norm_blocked]
        ks_name = self._settings.foundry_iq_web_ks or "outside-in-web-iq"

        domains_block: dict[str, Any] = {
            "allowedDomains": [{"address": d, "includeSubpages": True} for d in norm_allowed],
            "blockedDomains": [{"address": d, "includeSubpages": True} for d in norm_blocked],
        }
        return {
            "name": ks_name,
            "kind": "web",
            "description": "Trusted public insurance websites managed by Outside-in Insights Web IQ.",
            "webParameters": {
                "domains": domains_block,
            },
        }

    def build_blob_knowledge_source_payload(self) -> dict[str, Any]:
        """Build the Azure Blob Knowledge Source payload using Entra ID ResourceId auth."""
        if not self._settings.storage_resource_id:
            raise ValueError(
                "OUTSIDE_IN_STORAGE_RESOURCE_ID is required to provision the Foundry IQ blob knowledge source"
            )
        return {
            "name": self._settings.foundry_iq_blob_ks,
            "kind": "azureBlob",
            "description": "Outside-in Insights Azure Blob Storage knowledge source (crawls + research articles).",
            "azureBlobParameters": {
                "connectionString": f"ResourceId={self._settings.storage_resource_id};",
                "containerName": self._settings.storage_container,
                "folderPath": "articles/",
                "isADLSGen2": False,
            },
        }

    def build_knowledge_base_payload(
        self,
        *,
        name: str,
        knowledge_source_name: str,
        description: str,
    ) -> dict[str, Any]:
        """Build a Foundry IQ Knowledge Base definition."""
        payload: dict[str, Any] = {
            "name": name,
            "description": description,
            "knowledgeSources": [{"name": knowledge_source_name}],
        }
        if self._settings.foundry_openai_endpoint:
            payload["models"] = [
                {
                    "kind": "azureOpenAI",
                    "azureOpenAIParameters": {
                        "resourceUri": self._settings.foundry_openai_endpoint,
                        "deploymentId": self._settings.gpt_deployment,
                        "modelName": self._settings.gpt_deployment,
                    },
                }
            ]
        return payload

    async def sync_web_iq_domains(
        self,
        allowed_domains: list[str],
        blocked_domains: list[str] | None = None,
    ) -> dict[str, Any]:
        """DEPRECATED/RETIRED: Legacy Azure AI Search Web Knowledge Source sync.

        Web IQ domain scoping now reads active trusted sites directly from storage
        and passes them to Foundry Responses API ``web_search`` ``filters.allowed_domains``.
        Kept non-breaking for legacy callers; returns a no-op when the deprecated
        ``foundry_iq_web_ks`` setting is unset.
        """
        payload = self.build_web_iq_payload(allowed_domains, blocked_domains)
        norm_allowed = [entry["address"] for entry in payload["webParameters"]["domains"]["allowedDomains"]]
        norm_blocked = [entry["address"] for entry in payload["webParameters"]["domains"]["blockedDomains"]]

        if not self.is_live_azure:
            return {
                "mode": "local_registry",
                "knowledge_source": payload["name"],
                "allowed_domains": norm_allowed,
                "blocked_domains": norm_blocked,
                "synced": True,
                "deprecated": True,
                "message": (
                    f"Recorded {len(norm_allowed)} allowed and {len(norm_blocked)} blocked domains "
                    "in local registry (Web IQ now uses Foundry Responses API web_search allowed_domains)."
                ),
            }

        if not self._settings.foundry_iq_web_ks:
            return {
                "mode": "responses_web_search",
                "knowledge_source": "",
                "allowed_domains": norm_allowed,
                "blocked_domains": norm_blocked,
                "synced": True,
                "deprecated": True,
                "message": (
                    "Azure AI Search Web Knowledge Source is retired; trusted domains are applied "
                    "directly via Foundry Responses API web_search filters.allowed_domains."
                ),
            }

        _, http_client = self._ensure_clients()
        headers = await self._auth_headers()
        url = (
            f"{self._settings.search_endpoint}/knowledgesources('{self._settings.foundry_iq_web_ks}')"
            f"?api-version={self._settings.foundry_iq_api_version}"
        )
        resp = await http_client.put(url, headers=headers, json=payload)
        resp.raise_for_status()
        return {
            "mode": "azure_web_iq",
            "knowledge_source": self._settings.foundry_iq_web_ks,
            "allowed_domains": norm_allowed,
            "blocked_domains": norm_blocked,
            "synced": True,
            "deprecated": True,
            "status_code": resp.status_code,
            "message": f"Updated deprecated Azure Web IQ knowledge source '{self._settings.foundry_iq_web_ks}' with {len(norm_allowed)} trusted domains.",
        }

    # Deprecated alias matching historical naming.
    sync_web_knowledge_source = sync_web_iq_domains

    async def retrieve_from_web_iq(
        self,
        query: str,
        allowed_domains: list[str] | None = None,
        top: int = 5,
    ) -> list[dict[str, Any]]:
        """DEPRECATED/RETIRED: Query the legacy Azure AI Search Web IQ Knowledge Base.

        Replaced by ``WebSearchClient.sweep_facet`` and ``WebSearchClient.inspect_candidate_domain``
        using Foundry Responses API ``web_search``. Returns ``[]`` when retired/unconfigured.
        """
        if (
            not self.is_live_azure
            or not self._settings.foundry_iq_web_kb
            or not self._settings.foundry_iq_web_ks
        ):
            return []

        _, http_client = self._ensure_clients()
        headers = await self._auth_headers()
        url = (
            f"{self._settings.search_endpoint}/knowledgebases('{self._settings.foundry_iq_web_kb}')/retrieve"
            f"?api-version={self._settings.foundry_iq_api_version}"
        )
        scoped_query = query
        if allowed_domains:
            domains_hint = ", ".join(
                _normalize_domain(d) for d in allowed_domains[:5] if _normalize_domain(d)
            )
            if domains_hint:
                scoped_query = f"{query} (focus domains: {domains_hint})"

        body: dict[str, Any] = {
            "messages": [
                {
                    "role": "user",
                    "content": [{"type": "text", "text": scoped_query}],
                }
            ],
            "knowledgeSourceParams": [
                {
                    "knowledgeSourceName": self._settings.foundry_iq_web_ks,
                    "kind": "web",
                    "includeReferences": True,
                    "includeReferenceSourceData": True,
                }
            ],
        }
        try:
            resp = await http_client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            return self._normalize_retrieve_response(resp.json(), top=top)
        except Exception:
            return []

    async def retrieve_from_foundry_iq(
        self,
        query: str,
        top: int = 5,
        exclude_article_ids: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve related stored research from Foundry IQ (Azure Blob KB) or storage corpus.

        Strictly queries enterprise Foundry IQ / Azure Storage — NEVER the public internet.
        """
        excluded = exclude_article_ids or set()
        if self.is_live_azure:
            try:
                _, http_client = self._ensure_clients()
                headers = await self._auth_headers()
                url = (
                    f"{self._settings.search_endpoint}/knowledgebases('{self._settings.foundry_iq_research_kb}')/retrieve"
                    f"?api-version={self._settings.foundry_iq_api_version}"
                )
                body = {
                    "messages": [
                        {
                            "role": "user",
                            "content": [{"type": "text", "text": query}],
                        }
                    ],
                    "knowledgeSourceParams": [
                        {
                            "knowledgeSourceName": self._settings.foundry_iq_blob_ks,
                            "kind": "azureBlob",
                            "includeReferences": True,
                            "includeReferenceSourceData": True,
                        }
                    ],
                }
                resp = await http_client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                remote_hits = self._normalize_retrieve_response(resp.json(), top=top)
                filtered = [h for h in remote_hits if h.get("id") not in excluded]
                if filtered:
                    return filtered[:top]
            except Exception:
                # Fall back to storage-backed corpus retrieval if KB has not indexed recent blobs yet.
                pass

        return await self._retrieve_from_storage_corpus(query, top=top, exclude_article_ids=excluded)

    # Clear domain alias for offline Research KB retrieval.
    retrieve_from_research_kb = retrieve_from_foundry_iq

    async def _retrieve_from_storage_corpus(
        self,
        query: str,
        *,
        top: int = 5,
        exclude_article_ids: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        if self._storage is None:
            return []
        excluded = exclude_article_ids or set()
        query_tokens = _tokenize(query)
        articles = await self._storage.list_articles()
        scored: list[tuple[float, dict[str, Any]]] = []
        for article in articles:
            if article.id in excluded:
                continue
            doc_text = (
                f"{article.title} {' '.join(article.topics)} {article.two_sentences} {article.two_paragraphs}"
            )
            doc_tokens = _tokenize(doc_text)
            overlap = query_tokens & doc_tokens
            if not overlap and query_tokens:
                continue
            score = len(overlap) / max(len(query_tokens), 1)
            scored.append(
                (
                    score,
                    {
                        "id": article.id,
                        "title": article.title,
                        "snippet": article.two_sentences,
                        "topics": article.topics,
                        "score": round(score, 4),
                        "shared_terms": sorted(overlap)[:6],
                        "source": "storage_corpus",
                    },
                )
            )
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in scored[:top]]

    @staticmethod
    def _clean_text(value: Any) -> str:
        if value is None:
            return ""
        return re.sub(r"\s+", " ", html.unescape(str(value))).strip()

    @classmethod
    def _derive_title_from_url(cls, url: str) -> str:
        parsed = urlparse(url)
        segments = [seg for seg in parsed.path.split("/") if seg]
        if segments:
            slug = re.sub(r"\.(html?|php|aspx?)$", "", segments[-1], flags=re.IGNORECASE)
            slug = re.sub(r"[-_]+", " ", slug).strip()
            if len(slug) >= 4 and not slug.isdigit():
                return slug.title()
        return (parsed.hostname or "").removeprefix("www.")

    @classmethod
    def _normalize_retrieve_response(cls, data: dict[str, Any], *, top: int) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        synthesized_chunks: list[str] = []
        for entry in data.get("response") or []:
            if not isinstance(entry, dict):
                continue
            for part in entry.get("content") or []:
                if isinstance(part, dict) and part.get("text"):
                    synthesized_chunks.append(str(part["text"]))
        synthesized_text = cls._clean_text("\n\n".join(synthesized_chunks))

        references = data.get("references") or data.get("value") or []
        for idx, ref in enumerate(references):
            if not isinstance(ref, dict):
                continue
            source_data = ref.get("sourceData") if isinstance(ref.get("sourceData"), dict) else {}
            doc_id = str(ref.get("docKey") or ref.get("id") or f"ref-{idx}").strip()
            url = str(
                ref.get("url")
                or ref.get("webUrl")
                or source_data.get("url")
                or source_data.get("webUrl")
                or ""
            ).strip()

            raw_title = cls._clean_text(
                ref.get("title")
                or source_data.get("title")
                or source_data.get("headline")
                or source_data.get("name")
                or ""
            )
            if not raw_title or raw_title == doc_id or raw_title.startswith(("http://", "https://")):
                derived = cls._derive_title_from_url(url) if url else ""
                title = derived or raw_title or doc_id
            else:
                title = raw_title

            site_name = cls._clean_text(
                ref.get("siteName")
                or ref.get("site_name")
                or source_data.get("siteName")
                or source_data.get("site_name")
                or source_data.get("publisher")
                or source_data.get("sourceName")
                or ""
            )
            published_at = cls._clean_text(
                ref.get("publishedAt")
                or ref.get("published_at")
                or ref.get("publishedDate")
                or ref.get("datePublished")
                or source_data.get("publishedAt")
                or source_data.get("published_at")
                or source_data.get("publishedDate")
                or source_data.get("datePublished")
                or source_data.get("lastModified")
                or ""
            )

            raw_content = cls._clean_text(
                ref.get("content")
                or source_data.get("content")
                or source_data.get("body")
                or ref.get("snippet")
                or source_data.get("snippet")
                or source_data.get("description")
                or synthesized_text
                or title
            )
            raw_snippet = cls._clean_text(
                ref.get("snippet")
                or source_data.get("snippet")
                or source_data.get("description")
                or raw_content
            )

            outbound_links: list[str] = []
            for container in (ref, source_data):
                for key in ("outboundLinks", "outbound_links", "links", "citations"):
                    val = container.get(key)
                    if isinstance(val, list):
                        for entry in val:
                            if isinstance(entry, str) and entry.strip():
                                outbound_links.append(entry.strip())
                            elif isinstance(entry, dict):
                                link_url = entry.get("url") or entry.get("webUrl")
                                if isinstance(link_url, str) and link_url.strip():
                                    outbound_links.append(link_url.strip())

            item_payload: dict[str, Any] = {
                "id": doc_id,
                "title": title,
                "url": url,
                "snippet": raw_snippet[:1200],
                "content": raw_content[:4000],
                "score": float(ref.get("rerankerScore") or ref.get("score") or 0.75),
                "source": "foundry_iq",
            }
            if site_name:
                item_payload["site_name"] = site_name
            if published_at:
                item_payload["published_at"] = published_at
            if outbound_links:
                item_payload["outbound_links"] = list(dict.fromkeys(outbound_links))[:20]

            results.append(item_payload)
            if len(results) >= top:
                break
        return results

    async def ensure_foundry_iq_resources(
        self,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
    ) -> dict[str, Any]:
        """Idempotently provision Foundry IQ Blob KS and offline Research KB.

        Legacy Web KS / Web KB resources are only provisioned if explicitly configured
        (both are retired in favor of Foundry Responses API ``web_search``).
        """
        if not self.is_live_azure:
            return {
                "mode": "local_registry",
                "provisioned": False,
                "message": "Skipped Azure AI Search provisioning because OUTSIDE_IN_SEARCH_ENDPOINT is unset.",
            }

        _, http_client = self._ensure_clients()
        headers = await self._auth_headers()
        api_v = self._settings.foundry_iq_api_version
        base = self._settings.search_endpoint
        results: dict[str, Any] = {"mode": "azure_foundry_iq", "resources": {}}

        if self._settings.storage_resource_id:
            blob_payload = self.build_blob_knowledge_source_payload()
            r_blob = await http_client.put(
                f"{base}/knowledgesources('{self._settings.foundry_iq_blob_ks}')?api-version={api_v}",
                headers=headers,
                json=blob_payload,
            )
            r_blob.raise_for_status()
            results["resources"][self._settings.foundry_iq_blob_ks] = r_blob.status_code

            research_kb_payload = self.build_knowledge_base_payload(
                name=self._settings.foundry_iq_research_kb,
                knowledge_source_name=self._settings.foundry_iq_blob_ks,
                description="Foundry IQ knowledge base indexing Outside-in Insights Azure Blob research corpus.",
            )
            r_rkb = await http_client.put(
                f"{base}/knowledgebases('{self._settings.foundry_iq_research_kb}')?api-version={api_v}",
                headers=headers,
                json=research_kb_payload,
            )
            r_rkb.raise_for_status()
            results["resources"][self._settings.foundry_iq_research_kb] = r_rkb.status_code

        if self._settings.foundry_iq_web_ks and self._settings.foundry_iq_web_kb:
            web_sync = await self.sync_web_iq_domains(allowed_domains or [], blocked_domains or [])
            results["resources"][self._settings.foundry_iq_web_ks] = web_sync.get("status_code", 200)

            web_kb_payload = self.build_knowledge_base_payload(
                name=self._settings.foundry_iq_web_kb,
                knowledge_source_name=self._settings.foundry_iq_web_ks,
                description="Deprecated Web IQ knowledge base scoped to approved trusted public insurance sites.",
            )
            r_wkb = await http_client.put(
                f"{base}/knowledgebases('{self._settings.foundry_iq_web_kb}')?api-version={api_v}",
                headers=headers,
                json=web_kb_payload,
            )
            r_wkb.raise_for_status()
            results["resources"][self._settings.foundry_iq_web_kb] = r_wkb.status_code
        results["provisioned"] = True
        return results

    async def health_check(self) -> dict[str, Any]:
        """Report offline Foundry IQ Research KB / Blob KS health for /api/status.

        Does NOT require the retired ``outside-in-web-iq`` or ``outside-in-web-kb``
        Azure AI Search resources for healthy status.
        """
        if not self.is_live_azure:
            return {
                "status": "ready",
                "mode": "local_registry",
                "configured": False,
                "research_kb": self._settings.foundry_iq_research_kb,
                "blob_ks": self._settings.foundry_iq_blob_ks,
                "web_search_mode": "foundry_responses_web_search",
                "web_ks": self._settings.foundry_iq_web_ks,
                "web_kb": self._settings.foundry_iq_web_kb,
            }

        try:
            _, http_client = self._ensure_clients()
            headers = await self._auth_headers()
            kb_url = (
                f"{self._settings.search_endpoint}/knowledgebases('{self._settings.foundry_iq_research_kb}')"
                f"?api-version={self._settings.foundry_iq_api_version}"
            )
            resp = await http_client.get(kb_url, headers=headers)
            if resp.status_code != 200 and self._settings.foundry_iq_blob_ks:
                ks_url = (
                    f"{self._settings.search_endpoint}/knowledgesources('{self._settings.foundry_iq_blob_ks}')"
                    f"?api-version={self._settings.foundry_iq_api_version}"
                )
                resp = await http_client.get(ks_url, headers=headers)
            return {
                "status": "healthy" if resp.status_code == 200 else "degraded",
                "mode": "azure_foundry_iq",
                "configured": True,
                "http_status": resp.status_code,
                "research_kb": self._settings.foundry_iq_research_kb,
                "blob_ks": self._settings.foundry_iq_blob_ks,
                "web_search_mode": "foundry_responses_web_search",
                "web_ks": self._settings.foundry_iq_web_ks,
                "web_kb": self._settings.foundry_iq_web_kb,
            }
        except Exception as exc:
            return {
                "status": "degraded",
                "mode": "azure_foundry_iq",
                "configured": True,
                "error": str(exc),
                "research_kb": self._settings.foundry_iq_research_kb,
                "blob_ks": self._settings.foundry_iq_blob_ks,
                "web_search_mode": "foundry_responses_web_search",
                "web_ks": self._settings.foundry_iq_web_ks,
                "web_kb": self._settings.foundry_iq_web_kb,
            }

    # Alias matching documented health-check naming.
    check_health = health_check

    async def close(self) -> None:
        if self._http_client is not None:
            await self._http_client.aclose()
        if self._credential is not None and hasattr(self._credential, "close"):
            await self._credential.close()
        self._http_client = None
        self._credential = None
