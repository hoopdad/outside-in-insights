# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in **Outside-in Insights**, please report it **privately** using GitHub Private Vulnerability Reporting (GitHub Security Advisories):

- **Report privately:** [Open a private Security Advisory on `hoopdad/outside-in-insights`](https://github.com/hoopdad/outside-in-insights/security/advisories/new)
- **Please do NOT open public GitHub issues, pull requests, or discussions** for suspected security vulnerabilities.

To help maintainers triage your report quickly, please include:

- The affected component, file path, or Terraform/container configuration
- Steps to reproduce or a minimal proof of concept
- Expected security impact and any suggested mitigation or patch

Reports are triaged on a best-effort basis for coordinated disclosure before any public details are shared.

---

## Defense-in-Depth Security Model

Outside-in Insights is architected as a zero-trust, enterprise-private multi-agent reference implementation on Microsoft Azure and Microsoft Foundry. Full architectural details and RBAC tables live in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

### 1. Zero API Keys — 100% Microsoft Entra ID Managed Identity RBAC

- The runtime uses **zero** Azure Storage account keys, Microsoft Foundry API keys, Azure AI Search admin keys, or static connection secrets (`storage_use_azuread = true`, `OUTSIDE_IN_AUTH_MODE=managed-identity` in Azure and `local-cli` via `az login` locally).
- Least-privilege RBAC is scoped to the workload user-assigned managed identity (`outside-in-id`), a separate web identity (`outside-in-web-id`, image pull and API calls only), the Foundry project system-assigned managed identity, per-workflow Hosted Agent identities, and the AI Search managed identity—restricted to the dedicated `outside-in-insights` blob container rather than the whole storage account.
- Invoking `Microsoft-Decision-1.1` uses a dedicated least-privilege custom role (`outside-in-decision-model-invoke` granting only `Microsoft.CognitiveServices/accounts/AIServices/providers/action`).

### 2. Private Link Across All Shared PaaS Services

- Shared Azure services keep `publicNetworkAccess = Disabled` and are accessed exclusively over existing **Azure Private Link** Private Endpoints:
  - **Microsoft Foundry** (LLMs, Responses API `web_search`, Speech HD TTS, Hosted Agents, and Microsoft Foundry Routines)
  - **Azure Blob Storage** (`outside-in-insights` container)
  - **Foundry IQ / Azure AI Search** (offline `outside-in-blob-ks` / `outside-in-research-kb`)
  - **Azure Key Vault** (optional Entra auth client secret / operator secrets via `Key Vault Secrets User`)
  - **Azure Container Registry** (private image pulls via `AcrPull`)
- When Microsoft Foundry Tracing is enabled (default), OpenTelemetry GenAI spans export privately over Azure Monitor Private Link Scope (AMPLS) to the Foundry-connected Application Insights resource.

### 3. Internal Azure Container Apps & Zero Public IPs

- Per [ADR-001](docs/ARCHITECTURE.md#2-adr-001-internal-azure-container-apps-vs-azure-static-web-apps--azure-functions), both `outside-in-web` and `outside-in-api` deploy inside an **Internal Azure Container Apps Environment** with **zero Public IPs**.
- `outside-in-api` has environment-internal ingress only. Other apps in a shared ACA environment can still reach that ingress, so the API also authenticates its caller (section 4).
- ACA workload containers (`outside-in-web` and `outside-in-api`) run with `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` inside the ACA workload subnet enforcing `deny-internet-outbound`. This rule is scoped to the ACA workload subnet; we have not yet verified network-level outbound blocking for the Foundry Hosted Agents.

### 4. Enforced Microsoft Entra ID Built-in Authentication

- `outside-in-web` enforces **Microsoft Entra ID authentication** via **Azure Container Apps Built-in Authentication** (`authConfigs`, with fail-fast Terraform preconditions on `require_entra_auth = true`).
- Unauthenticated requests are intercepted by the ACA platform layer and redirected to Microsoft Entra ID before reaching `nginx-unprivileged` or `/api/*`. Anonymous web deployments are not permitted.
- `outside-in-api` also enforces built-in authentication. It returns `401` without a token and accepts only the `outside-in-web-id` managed identity, using a secretless app registration as the token audience. `outside-in-web` replaces browser-supplied `Authorization`, cookie and user headers before calling it.

### 5. SSRF Guards, Provenance & Action Guardrails, HITL Controls & Hardened Containers

- **SSRF & URL Validation (`api/app/security.py`):** `validate_public_url` enforces public `http://`/`https://` URLs and rejects embedded credentials, raw or numeric IP literals (IPv4/IPv6/decimal/hex/octal), RFC 1918 private, loopback, link-local, and cloud metadata addresses, internal and `.privatelink.*` hostnames, non-standard ports (only 80/443), and private DNS resolutions.
- **Deterministic Provenance & Pre-Eval Action Guardrails:**
  - **News Scout (`helpers/web_search_client.py`):** Persists a claim into the Evidence Ledger only when its URL appears in native `url_citation` annotations **and** its normalized domain belongs to the approved trusted `allowed_domains` list.
  - **Research Author & Podcast Trends (`helpers/citation_validator.py`):** Research Author briefs and Podcast "Trends to Watch" segments pass a deterministic, network-free code citation validator before `Microsoft-Decision-1.1` evaluation.
  - **Action Agent (`helpers/action_validator.py`):** Every role-specific action draft passes a deterministic pre-eval code validator before `Microsoft-Decision-1.1` evaluation—verifying citation `evidence_id` grounding against source `evidence_refs`, strict M365 recipient/channel/SharePoint library allowlist membership against the persona's seeded workspace (blocking arbitrary external targeting), conflict-free weekday calendar slots, structured payload completeness, and zero meta-demo leakage (`hypothetical`, `simulated`, `fictional`).
- **Human-in-the-Loop (HITL) Approval & Hardened Artifact Downloads (`api/app/routers/actions.py`):**
  - **HITL by Design:** All Action Agent outputs remain strictly in `Awaiting Approval` draft state until an Entra-authenticated user explicitly approves (`POST /api/actions/{action_id}/approve`) to commit into the persona's simulated M365 workspace; inline edits (`PATCH /api/actions/{action_id}`) atomically regenerate stored binary artifacts.
  - **Hardened Download Headers:** `GET /api/actions/{action_id}/artifact` enforces authenticated access, strict MIME-type allowlisting (falling back to `application/octet-stream`), `X-Content-Type-Options: nosniff`, sanitized `Content-Disposition: attachment; filename="..."` headers, and a sandboxed HTML CSP (`Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; sandbox`) on zero-script SharePoint `.html` briefs built offline by `helpers/action_artifacts.py`.
- **Hardened Multi-Stage Non-Root Images:** `api/Dockerfile` runs as non-root `USER 10001` (`nologin`, with `pip` uninstalled from the runtime layer); `web/Dockerfile` runs `nginxinc/nginx-unprivileged` as `USER 101` with `server_tokens off`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, strict CSP (`default-src 'self'; connect-src 'self'; frame-ancestors 'none'`), and self-hosted fonts with zero external font CDNs.
- **Dependency CVE Auditing:** Local CI (`scripts/Invoke-LocalCI.ps1`) runs `pip check`, `pip-audit`, and `npm audit --omit=dev --audit-level=high`.

### 6. Tool Isolation of Research Author & Action Agent

- **Research Author** (`agents/src/outside_in_agents/research_author.py`) and its citation validator (`helpers/citation_validator.py`) have no web search, crawler or general HTTP tools: they have no Internet, `web_search`, or web crawler tool bindings and read exclusively from Azure Blob Storage and the offline Foundry IQ Blob Knowledge Base (`outside-in-research-kb` → `outside-in-blob-ks`).
- **Action Agent** (`agents/src/outside_in_agents/action_agent.py`, `action_agent_workflow.py`), its deterministic pre-eval validator (`helpers/action_validator.py`), and its real binary/text artifact builders (`helpers/action_artifacts.py` generating `.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`, and SharePoint `.html`) have no web search, crawler or general HTTP tools: they hold no `web_search`, HTTP, or crawler bindings and are given **Azure Blob Storage tools only**.
- This is an application design control. We have not yet verified network-level outbound blocking for the hosted agents, so it should not be read as a guarantee that these agents cannot reach the Internet.

### 7. Web IQ Azure Compliance-Boundary Notice (ADR-002)

> **Important Compliance Boundary:** Per [ADR-002 in `docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#compliance-policy--provenance-caveats), even though API transport from Azure Container Apps remains on the Microsoft Foundry Private Endpoint, **queries and prompts sent to Microsoft Web IQ through Foundry Responses API `web_search` leave the Azure compliance boundary** for server-side web search processing.
>
> - **Never place confidential, regulated, customer-private, or internal-only data** into Owner Goals (`goals[]`), discovery queries, or feedback addendums routed to News Scout or Trusted Source Scout.
> - Keep Owner Goals scoped strictly to non-confidential external topic descriptions.
> - Internal corpus clustering and briefing synthesis in **Research Author** and persona action/artifact generation in **Action Agent** rely on an application design control: Research Author and Action Agent have no web search, crawler or general HTTP tools. We have not yet verified network-level outbound blocking for the hosted agents.
> - If your tenant or subscription disables Foundry `web_search` via Azure Policy, do **not** open broad Internet egress from the ACA subnet; see [ADR-002](docs/ARCHITECTURE.md#compliance-policy--provenance-caveats) for the narrow allowlisted fallback (`api.microsoft.ai`).

---

## Contributor Secret & Public-Repo Hygiene

This is a **public repository**. Contributors must never commit secrets, private keys, tokens, real Azure subscription or tenant IDs, resource group or resource names, private RFC 1918 IP addresses, internal hostnames, personal filesystem paths, or package-proxy credentials.

- Keep all environment-specific files strictly local and gitignored: `.env`, `infra/terraform.tfvars`, `hosted/azure.yaml`, `.npmrc`, `pip.ini`, `*.tfstate*`, `*.tfplan`, and `.local-data/`.
- Run the hygiene scanner before every commit or pull request (also enforced automatically as the first gate in `scripts/Invoke-LocalCI.ps1`):

```powershell
pwsh -NoProfile -File .\scripts\Test-SecretHygiene.ps1
```

Operators may optionally add environment-specific blocklist regexes in a gitignored `.secret-hygiene.local.json` file in the repository root.

---

## Scope & Reference Implementation Notice

Outside-in Insights is a **reference and example implementation** licensed under the [MIT License](LICENSE) and provided "AS IS" without warranty. Organizations deploying or adapting these patterns in enterprise or production environments are solely responsible for their own Azure tenant governance, Entra ID RBAC and app registration management, data classification, network security policies, container image supply chain, and ongoing dependency patching.
