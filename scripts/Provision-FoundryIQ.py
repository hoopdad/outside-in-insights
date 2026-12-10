"""Idempotent Foundry IQ (azureBlob) and Web IQ (web) Knowledge Source/Base provisioner.

Uses Entra ID authentication (ManagedIdentityCredential or explicit local-cli AzureCliCredential).
Never embeds keys, subscription IDs, or resource names.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any

import httpx


def _build_ssl_context():
    import ssl

    import certifi

    ctx = ssl.create_default_context()
    ctx.load_verify_locations(cafile=certifi.where())
    return ctx


async def _get_search_token(auth_mode: str, client_id: str | None) -> str:
    if auth_mode == "managed-identity":
        from azure.identity.aio import ManagedIdentityCredential

        cred = (
            ManagedIdentityCredential(client_id=client_id)
            if client_id
            else ManagedIdentityCredential()
        )
    else:
        from azure.identity.aio import AzureCliCredential

        cred = AzureCliCredential()
    try:
        token = await cred.get_token("https://search.azure.com/.default")
        return token.token
    finally:
        await cred.close()


async def _put_resource(
    client: httpx.AsyncClient,
    url: str,
    payload: dict[str, Any],
    token: str,
    label: str,
) -> dict[str, Any]:
    resp = await client.put(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        json=payload,
    )
    if resp.status_code not in (200, 201, 204):
        return {
            "resource": label,
            "ok": False,
            "status": resp.status_code,
            "detail": resp.text[:500],
        }
    return {"resource": label, "ok": True, "status": resp.status_code}


async def provision(args: argparse.Namespace) -> int:
    search_endpoint = (
        args.search_endpoint or os.environ.get("OUTSIDE_IN_SEARCH_ENDPOINT", "")
    ).rstrip("/")
    storage_resource_id = args.storage_resource_id or os.environ.get(
        "OUTSIDE_IN_STORAGE_RESOURCE_ID", ""
    )
    container_name = args.storage_container or os.environ.get(
        "OUTSIDE_IN_STORAGE_CONTAINER", "outside-in-insights"
    )
    api_version = args.api_version or os.environ.get(
        "OUTSIDE_IN_FOUNDRY_IQ_API_VERSION", "2025-11-01-preview"
    )
    blob_ks = os.environ.get("OUTSIDE_IN_FOUNDRY_IQ_BLOB_KS", "outside-in-blob-ks")
    web_ks = os.environ.get("OUTSIDE_IN_FOUNDRY_IQ_WEB_KS", "outside-in-web-iq")
    research_kb = os.environ.get(
        "OUTSIDE_IN_FOUNDRY_IQ_RESEARCH_KB", "outside-in-research-kb"
    )
    web_kb = os.environ.get("OUTSIDE_IN_FOUNDRY_IQ_WEB_KB", "outside-in-web-kb")

    if not search_endpoint or not storage_resource_id:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "OUTSIDE_IN_SEARCH_ENDPOINT and OUTSIDE_IN_STORAGE_RESOURCE_ID are required.",
                }
            ),
            file=sys.stderr,
        )
        return 2

    default_domains = [
        "www.iii.org",
        "content.naic.org",
        "www.swissre.com",
        "www.munichre.com",
        "www.insurancejournal.com",
        "www.carriermanagement.com",
    ]
    domains = (
        [d.strip() for d in args.domains.split(",") if d.strip()]
        if args.domains
        else default_domains
    )

    token = await _get_search_token(
        args.auth_mode, os.environ.get("AZURE_CLIENT_ID") or None
    )

    client_kwargs: dict[str, Any] = {
        "timeout": 45.0,
        "verify": _build_ssl_context(),
        "trust_env": False,
    }
    if args.proxy:
        client_kwargs["proxy"] = args.proxy

    results: list[dict[str, Any]] = []
    async with httpx.AsyncClient(**client_kwargs) as client:
        ingestion_params: dict[str, Any] = {
            "ingestionPermissionOptions": [],
            "contentExtractionMode": "minimal",
        }
        if args.search_uami_id:
            ingestion_params["identity"] = {
                "@odata.type": "#Microsoft.Azure.Search.DataUserAssignedIdentity",
                "userAssignedIdentity": args.search_uami_id,
            }
        if args.openai_endpoint and args.embedding_deployment:
            ingestion_params["embeddingModel"] = {
                "kind": "azureOpenAI",
                "azureOpenAIParameters": {
                    "resourceUri": args.openai_endpoint.rstrip("/"),
                    "deploymentId": args.embedding_deployment,
                    "apiKey": None,
                    "modelName": args.embedding_deployment,
                    "authIdentity": None,
                },
            }

        blob_ks_payload = {
            "name": blob_ks,
            "description": "Outside-in Insights crawled content and research corpus in Azure Blob Storage",
            "kind": "azureBlob",
            "azureBlobParameters": {
                "connectionString": f"ResourceId={storage_resource_id};",
                "containerName": container_name,
                "folderPath": "",
                "isADLSGen2": False,
                "ingestionParameters": ingestion_params,
            },
        }
        results.append(
            await _put_resource(
                client,
                f"{search_endpoint}/knowledgesources('{blob_ks}')?api-version={api_version}",
                blob_ks_payload,
                token,
                blob_ks,
            )
        )

        web_ks_payload = {
            "name": web_ks,
            "description": "Outside-in Insights Microsoft Web IQ trusted public domains",
            "kind": "web",
            "webParameters": {
                "domains": {
                    "allowedDomains": [
                        {"address": domain, "includeSubpages": True}
                        for domain in domains
                    ],
                }
            },
        }
        results.append(
            await _put_resource(
                client,
                f"{search_endpoint}/knowledgesources('{web_ks}')?api-version={api_version}",
                web_ks_payload,
                token,
                web_ks,
            )
        )

        kb_models: list[dict[str, Any]] = []
        if args.openai_endpoint and args.kb_model_deployment:
            kb_models.append(
                {
                    "kind": "azureOpenAI",
                    "azureOpenAIParameters": {
                        "resourceUri": args.openai_endpoint.rstrip("/"),
                        "deploymentId": args.kb_model_deployment,
                        "apiKey": None,
                        "modelName": args.kb_model_deployment,
                        "authIdentity": None,
                    },
                }
            )

        research_kb_payload: dict[str, Any] = {
            "name": research_kb,
            "description": "Foundry IQ knowledge base for Research Author (offline Azure Storage corpus)",
            "outputMode": "extractiveData",
            "retrievalReasoningEffort": {"kind": "low"},
            "knowledgeSources": [{"name": blob_ks}],
        }
        if kb_models:
            research_kb_payload["models"] = kb_models
        results.append(
            await _put_resource(
                client,
                f"{search_endpoint}/knowledgebases('{research_kb}')?api-version={api_version}",
                research_kb_payload,
                token,
                research_kb,
            )
        )

        web_kb_payload: dict[str, Any] = {
            "name": web_kb,
            "description": "Web IQ knowledge base for News Scout and Trusted Source Scout",
            "outputMode": "answerSynthesis",
            "retrievalReasoningEffort": {"kind": "low"},
            "knowledgeSources": [{"name": web_ks}],
        }
        if kb_models:
            web_kb_payload["models"] = kb_models
        results.append(
            await _put_resource(
                client,
                f"{search_endpoint}/knowledgebases('{web_kb}')?api-version={api_version}",
                web_kb_payload,
                token,
                web_kb,
            )
        )

    all_ok = all(item["ok"] for item in results)
    print(
        json.dumps(
            {"ok": all_ok, "api_version": api_version, "results": results}, indent=2
        )
    )
    return 0 if all_ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Provision Foundry IQ and Web IQ resources."
    )
    parser.add_argument("--search-endpoint", default="")
    parser.add_argument("--storage-resource-id", default="")
    parser.add_argument("--storage-container", default="")
    parser.add_argument("--api-version", default="")
    parser.add_argument("--domains", default="")
    parser.add_argument("--search-uami-id", default="")
    parser.add_argument("--openai-endpoint", default="")
    parser.add_argument("--embedding-deployment", default="text-embedding-3-large")
    parser.add_argument("--kb-model-deployment", default="gpt-4.1")
    parser.add_argument(
        "--auth-mode", choices=["local-cli", "managed-identity"], default="local-cli"
    )
    parser.add_argument(
        "--proxy",
        default="",
        help="Optional SOCKS5/HTTP proxy for private Search endpoint",
    )
    args = parser.parse_args()
    return asyncio.run(provision(args))


if __name__ == "__main__":
    raise SystemExit(main())
