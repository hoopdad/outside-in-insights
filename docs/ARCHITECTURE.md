# Outside-in Insights — Architecture & Networking Design

> **Public Repository Hygiene Notice:** Every Azure subscription ID, region, resource name, hostname, IP address, and principal ID in this document uses generic placeholders (for example `<subscription-id>`, `<azure-region>`, `<your-foundry-account>`, `<hub-dns-resolver-ip>`). Populate real environment values exclusively in gitignored local files (`.env`, `infra/terraform.tfvars`).

---

## 1. System Overview

**Outside-in Insights** implements a sustainable, long-running multi-agent research pattern on **Microsoft Foundry**. Five specialized AI agents collaborate across four **Microsoft Agent Framework (MAF)** workflows, pairing live reasoning models (`gpt-6.2-sol`) with a deterministic quality gate (**`Microsoft-Decision-1.1`** / `Decision-1.1`), grounded knowledge retrieval (**Foundry IQ** `azureBlob` + **Web IQ** `web`), durable state and instruction addendums (**Azure Blob Storage**), and a private single-page web experience (**Internal Azure Container Apps**).

> **Live Model Requirement:** Running Outside-in Insights always requires live Microsoft Foundry LLMs (`OUTSIDE_IN_AGENT_MODE=real`, validated at API startup and enforced by Terraform). There is no fake or stub runtime mode for the application; deterministic mock fixtures exist strictly for isolated automated `pytest` unit tests.

### High-Level Architecture

```mermaid
flowchart TB
    subgraph Access["Enterprise Private Access"]
        Browser["User Browser"]
        NetAccess["Corporate VPN / ExpressRoute<br/>or VNet Jump Host / Azure Bastion"]
        EntraAuth["Microsoft Entra ID<br/>ACA Built-in Auth on outside-in-web"]
        Browser --> NetAccess
        Browser -.->|Entra ID OIDC sign-in| EntraAuth
    end

    subgraph AzureNet["Azure Hub-and-Spoke VNet"]
        subgraph ACAEnv["Internal ACA Environment"]
            Web["outside-in-web (nginx :8080)<br/>VNet HTTPS + Entra ID Built-in Auth<br/>Private IP: aca-private-static-ip<br/>SPA and Same-Origin /api Proxy"]
            API["outside-in-api (FastAPI + MAF :8000)<br/>Environment-Internal Ingress Only<br/>UAMI: outside-in-id"]
            Jobs["4 Scheduled ACA Jobs (infra/jobs.tf)<br/>News Scout / Site Scout / Research Author: every 1 min (max 1 item)<br/>Podcast Producer: Sundays 08:00 UTC"]
            Web -->|Internal mesh /api| API
            Jobs -->|Internal mesh HTTP| API
        end

        subgraph Workflows["4 MAF Workflows"]
            W1["News Scout Workflow<br/>News Scout + Decision-1.1"]
            W2["Trusted Source Scout<br/>Site Scout + Decision-1.1"]
            W3["Research Author Workflow<br/>Research Author + Decision-1.1"]
            W4["Feedback Provider Workflow<br/>Feedback Provider + Decision-1.1"]
        end

        subgraph PrivateServices["Private Link Azure Services"]
            Foundry["Microsoft Foundry Account<br/>Project: outside-in-insights<br/>gpt-6.2-sol, Microsoft-Decision-1.1<br/>text-embedding-3-large"]
            Search["Foundry IQ (Azure AI Search)<br/>Blob KS: outside-in-blob-ks<br/>Web IQ KS: outside-in-web-iq"]
            Blob["Azure Storage Account<br/>Container: outside-in-insights<br/>publicNetworkAccess Disabled"]
            ACR["Azure Container Registry<br/>Private Pull via AcrPull"]
            KV["Azure Key Vault<br/>Private Link"]
        end
    end

    NetAccess -->|Private HTTPS via web-fqdn| Web
    EntraAuth -.->|ACA Built-in Auth| Web
    API --> W1
    API --> W2
    API --> W3
    API --> W4
    W1 -->|Web IQ| Search
    W2 -->|Web IQ| Search
    W3 -->|Blob KB offline| Search
    W1 -->|MI inference| Foundry
    W2 -->|MI inference| Foundry
    W3 -->|MI inference| Foundry
    W4 -->|MI inference| Foundry
    W1 -->|Crawl state| Blob
    W2 -->|Candidate sites| Blob
    W3 -->|Research briefs| Blob
    W4 -->|Goals, addendums| Blob
    Search -->|MI indexing| Blob
    Web -.->|Image pull| ACR
    API -.->|Image pull| ACR
    Jobs -.->|Image pull| ACR
    API -.->|Optional secrets| KV
```

### ASCII Flow Summary

```text
  [Enterprise User Browser]
              │
              ▼ (Corporate VPN / ExpressRoute or Azure Bastion / VNet Jump Host -> VNet)
              ▼ (Microsoft Entra ID sign-in via ACA Built-in Auth)
  ┌─────────────────────────────────────────────────────────────────────┐
  │ Internal ACA Environment (private static IP, ZERO Public IP)        │
  │                                                                     │
  │   outside-in-web (HTTPS VNet ingress, Entra ID Auth, nginx :8080)   │
  │        │  GET /             -> React/Vite SPA                       │
  │        │  /api/*            -> proxy_pass http://outside-in-api:80  │
  │        ▼                                                            │
  │   outside-in-api (internal-only ingress, FastAPI :8000, UAMI) ◄──── │ 3 Scheduled ACA Jobs
  │        │                                                            │ (news_scout, research_author,
  │        ├── Workflow Backend: local (in-process MAF) OR              │  trusted_site_scout via
  │        │                     hosted (Foundry Hosted Agents)         │  http://outside-in-api)
  │        ▼                                                            │
  │   ┌──────────────────────────────────────────────────────────────┐  │
  │   │  Primary Agent (gpt-6.2-sol) ──► Microsoft-Decision-1.1      │  │
  │   │         ▲                              │   Evaluator         │  │
  │   │         └──── Send back with reason ◄──┘ (if FAIL, <=3x)     │  │
  │   │                              │ (if PASS)                     │  │
  │   │                              ▼                               │  │
  │   │                     Persist & Publish                        │  │
  │   └──────────────────────────────────────────────────────────────┘  │
  └───────────────┬──────────────────────┬──────────────────────────────┘
                  │ Private Link         │ Private Link
                  ▼                      ▼
     [Foundry IQ + Web IQ]       [Azure Blob Storage]
     - outside-in-web-iq (web)   - owner goals & core instructions
     - outside-in-blob-ks        - live feedback addendums (per-agent)
     - outside-in-web-kb         - crawled items & 3-day health tracker
     - outside-in-research-kb    - live research briefs (2s/2p/2pg + References)
```

### Agents & Workflow Contracts

All five workflows follow the same **Primary Agent -> `Microsoft-Decision-1.1` Evaluator** bounded revision loop (`OUTSIDE_IN_MAX_REVISIONS=3`, up to 4 evaluation cycles): if the evaluator returns `NO` on any compliance criterion (format compliance, owner goal alignment, target language, adherence to core + feedback addendum instructions), the workflow feeds the critique back to the primary agent via MAF conditional edges until approved or capped. Workflow edges carry only lightweight storage paths (`WorkflowStart`, `DraftArtifactRef`, `EvalOutcomeRef`); primary agents and `EvalAgent` read and write artifacts via scoped MAF `@tool` bindings.

| Agent | Workflow | Trigger / Schedule | Model | Knowledge / Data Access | Direct Internet | Primary Responsibility & Storage Artifacts |
| --- | --- | --- | --- | --- | --- | --- |
| **News Scout** | News Scout Workflow (`outside-in-news-scout`) | Scheduled ACA Job (`* * * * *`, every 1 min, max 1 item/run, idle = OK) + on-demand | `gpt-6.2-sol` | Web IQ (`outside-in-web-kb`, `kind: "web"`) + Blob Storage | **No** (Web IQ over Private Link) | Checks at most 1 due trusted site per minute (oldest-polled-first round-robin with cooldowns and single-flight lease), captures at most 1 new item, tracks visit history, and raises a UI alert + pauses retries after 3 consecutive unreachable days. |
| **Trusted Source Scout** | Trusted Source Scout Workflow (`outside-in-trusted-site-scout`) | Scheduled ACA Job (`* * * * *`, every 1 min, max 1 candidate/run, idle = OK) + on-demand | `gpt-6.2-sol` | Web IQ (`outside-in-web-kb`, `kind: "web"`) + Blob Storage | **No** (Web IQ over Private Link) | Inspects at most 1 uninspected candidate domain per minute (24-hr candidate cooldown, single-flight lease), rejects AI-slop/plagiarism, auto-approves verified `.gov` domains, Fortune 500 TLS ↔ `.gov` filings, and depth/cap-bounded (`depth <= 1`, `cap <= 10`) parent-linked sites into Web IQ. |
| **Research Author** | Research Author Workflow (`outside-in-research-author`) | Scheduled ACA Job (`* * * * *`, every 1 min, max 1 item/run, idle = OK) + on-demand | `gpt-6.2-sol` | Foundry IQ Blob KB (`outside-in-research-kb`, `kind: "azureBlob"`) + Blob Storage | **Never** (Strictly offline by design & network) | Drains at most 1 unprocessed blob item per minute in FIFO oldest-first order (exponential retry backoff + quarantine after 3 failures) into a 4-tab brief (`2 Sentences | 2 Paragraphs | 2 Pages | References`), ranks the daily Top Story, and flows it into the 7-story Podcast Stock. |
| **Podcast Producer** | Podcast Producer Workflow (`outside-in-podcast-producer`) | Scheduled ACA Job (`0 8 * * 0`, Sundays 08:00 UTC) + on-demand | `gpt-6.2-sol` + Foundry Speech (`DragonHDV3Neural` / `MAI-Voice-2.1` / `DragonHDOmniLatestNeural`) | Blob Storage (Top-Story Stock, articles, Entra last user, voice rotation, MP3 audio) | **No** | Drains the bounded 7-story Top-Story Stock one story at a time, scripts a fresh personalized intro, **clear verbal & acoustic transitions between every consecutive story**, and warm closing, rotates US → UK → AUS Foundry voices, assembles a streamable MP3, retains 4 episodes, and cleans up orphaned segments. |
| **Feedback Provider** | Feedback Provider Workflow (`outside-in-feedback-provider`) | **Event-driven** (single-turn owner UI submission) | `gpt-6.2-sol` | Blob Storage (goals + existing addendums) | **No** | Accepts single-turn feedback (per-article, per-site, or ad-hoc), routes it to the target agent(s) including `podcast_producer`, de-duplicates and resolves conflicting rules against core goals, writes addendum updates, and returns inclusion status plus a 1-paragraph impact assessment. |
| **Evaluator & Trend Loop** | Embedded Gate in all 5 Workflows (`eval.py` + `helpers/eval_trends.py`) | Inline gate on every non-idle workflow run | `Microsoft-Decision-1.1` (`Decision-1.1` SystemOne API) + `gpt-6.2-sol` (trend reasoning) | Storage `@tool` reads (candidate draft, goals, addendums, `eval_trends/` stock) | **No** | Binary yes/no quality gate (max 4 cycles) that logs run-level outcomes into a 20-run sliding window per agent; when the same feedback theme recurs in `>= 11/20` runs, invokes `gpt-6.2-sol` to refine live instructions (with goal-drift/conflict guardrails + 10-run cooldown) and notifies the user with Revert/Acknowledge controls. |

### Scheduled Automation & Live-Only Content

- **Scheduled Azure Container Apps Jobs (`infra/jobs.tf`):** Four `azurerm_container_app_job` resources (`schedule_trigger_config`, `parallelism = 1`, `replica_completion_count = 1`) automate continuous single-item discovery, offline synthesis, and weekly podcast production inside the shared internal ACA environment with **zero Public IPs** and **zero extra container images** (see [**Systems Thinking Design Philosophy**](DESIGN_PHILOSOPHY.md)):
  - **News Scout (`news-scout-job`)**: `* * * * *` (every minute, `OUTSIDE_IN_JOB_MAX_ITEMS=1`, `replica_retry_limit = 0`, clean idle exit `0`)
  - **Research Author (`research-author-job`)**: `* * * * *` (every minute, `OUTSIDE_IN_JOB_MAX_ITEMS=1`, `replica_retry_limit = 0`, clean idle exit `0`)
  - **Trusted Source Scout (`site-scout-job`)**: `* * * * *` (every minute, `OUTSIDE_IN_JOB_MAX_ITEMS=1`, `replica_retry_limit = 0`, clean idle exit `0`)
  - **Podcast Producer (`podcast-producer-job`)**: `0 8 * * 0` (weekly Sundays at 08:00 UTC, 900s timeout, `replica_retry_limit = 1`)
  - **Feedback Provider** remains strictly **event-driven**, invoked synchronously from the web UI whenever the owner submits feedback.
  - Each job reuses `outside-in-api`'s image (`local.api_effective_image`), workload UAMI (`outside-in-id`), and private ACR, running `python -m outside_in_agents.helpers.job_runner --workflow <workflow>` against `OUTSIDE_IN_API_BASE_URL=http://outside-in-api` over the internal ACA mesh. All schedules and `enable_scheduled_jobs` are configurable via `infra/variables.tf`.
- **Zero Seeded Demo Articles & 4-Tab Attribution:** Storage initialization seeds only **Owner Goals** and initial **trusted Web IQ sites**—never demo or placeholder articles. Every brief on Today's News is live-authored by the Research Author workflow and exposes a 4-tab view (**`2 Sentences | 2 Paragraphs | 2 Pages | References`**) so owners can inspect depth progressively and verify grounded source citations.

### Switchable Workflow Execution (`local` vs. `hosted`)

`outside-in-api` abstracts workflow execution behind `OUTSIDE_IN_WORKFLOW_BACKEND` (configured via Terraform `workflow_backend`). Both execution modes invoke live Microsoft Foundry models over Entra ID authentication:
- **`local`** (default during bootstrap): Runs the four MAF workflows in-process inside `outside-in-api`, calling Microsoft Foundry (`gpt-6.2-sol`, `Microsoft-Decision-1.1`), Foundry IQ / Web IQ, and Azure Storage over Private Link using the `outside-in-id` user-assigned managed identity.
- **`hosted`**: Invokes the four **Foundry Hosted Agents** (`outside-in-news-scout`, `outside-in-trusted-site-scout`, `outside-in-research-author`, `outside-in-feedback-provider`) deployed into the `outside-in-insights` Foundry project over Private Link using the `Foundry Agent Consumer` RBAC role.

---

## 2. ADR-001: Internal Azure Container Apps vs. Azure Static Web Apps + Azure Functions

### Status
**Accepted** — Deploy `outside-in-web` and `outside-in-api` into an **Internal Azure Container Apps Environment** (`infra/apps.tf`). Keep `infra/optional_swa.tf` disabled by default (`enable_public_swa_reference = false`) strictly as a documented reference pattern.

### Context
The initial conceptual design in `README.md` described serving the UI from Azure Static Web Apps (SWA) and routing owner feedback and Web IQ mutations through Azure Functions. In an enterprise zero-trust Hub-and-Spoke Azure environment, shared PaaS services enforce `publicNetworkAccess = Disabled`, outbound Internet egress from workload subnets is blocked (`deny-internet-outbound`), and enterprise Azure Policies restrict Public IPs and public network endpoints.

### Architecture Options Comparison

| Dimension | Option A (Selected): Internal ACA (`outside-in-web` + `outside-in-api`) | Option B (Reference Only): Azure Static Web Apps + Azure Functions |
| --- | --- | --- |
| **Zero Public IPs & Azure Policy Compliance** | **Zero Public IPs** and **zero Azure Policy exemptions**. `outside-in-web` exposes VNet-only HTTPS on the internal ACA environment's existing private static IP and enforces **Microsoft Entra ID authentication** via ACA Built-in Auth. | Public SWA violates no-public-endpoint policies; Private Link SWA requires `Standard` SKU plus a dedicated Private Endpoint and still introduces SWA control-plane/public edge constraints that may require formal policy exceptions. |
| **Regional Alignment** | Co-located natively in **`<azure-region>`** inside the exact same region and VNet as Microsoft Foundry, Foundry IQ / Azure AI Search, Azure Storage, ACR, and Key Vault. | Azure Static Web Apps is only available in a subset of Azure regions; when the target Foundry region lacks SWA availability, cross-region SWA deployment adds cross-region Private Link latency and routing complexity. |
| **Same-Origin `/api/*` Proxy & Zero CORS** | **`outside-in-web`** (`nginx-unprivileged`) serves the SPA on `/` and proxies `/api/*` to `http://outside-in-api:80` over the internal ACA mesh. Strict **same-origin** (`connect-src 'self'`), zero CORS headers, and `outside-in-api` is completely unreachable outside the ACA environment. | Requires SWA Managed Functions (limited runtimes, no VNet/Private Link integration on basic tiers) or Bring-Your-Own (BYO) Azure Functions with VNet Integration, Private Endpoint, and linked backend configuration. |
| **Private DNS Zone Reuse** | **Zero new Private DNS zones.** Reuses the existing `<your-aca-domain>.<azure-region>.azurecontainerapps.io` wildcard Private DNS record pointing to `<aca-private-static-ip>`, exposing a single `<web-fqdn>` for client DNS resolution. | Requires provisioning and hub-linking additional Private DNS zones (`privatelink.azurestaticapps.net` and `privatelink.azurewebsites.net`) and resolving both SWA and Functions FQDNs. |
| **Runtime Footprint & Streaming Timeouts** | Single FastAPI + MAF Python 3.14 runtime (`min_replicas = 1`) capable of running in-process MAF workflows or proxying Foundry Hosted Agents with long-running streaming/workflow timeouts (`3600s` nginx proxy timeout). | Separate Functions host worker, host cold starts, and tighter HTTP trigger timeout ceilings for multi-iteration agent revision loops. |
| **Operational Simplicity & Incremental Cost** | Reuses the shared internal ACA environment, ACR, Storage, Foundry, and AI Search; minimal incremental container compute cost and a single unified Terraform lifecycle. | Adds SWA Standard SKU, Dedicated/Flex Functions plan for VNet integration, two additional Private Endpoints, and two separate build/deploy pipelines. |

### Enterprise Azure Policy & Governance Considerations

Enterprise landing zones that enforce zero-trust, no-public-IP, or private-endpoint-only Azure Policies commonly apply strict guardrails whenever a workload attempts to expose a public frontend or allocate a Public IP:

- **Formal Azure Policy exemptions or time-bound governance tags:** Public network access on PaaS frontends typically requires an approved Azure Policy exemption or a temporary governance tag that automatically expires or triggers non-compliance remediation, making it unsuitable as a durable production foundation.
- **Mandatory Public IP tagging & IP-restriction governance:** Organizations with network-perimeter policies frequently enforce immutable creation-time IP tags (`ipTags`) on any `Microsoft.Network/publicIPAddresses` resource, or require explicit IP allowlists (`ipSecurityRestrictions`) for temporary public access—leaving the endpoint publicly routable and subject to scanning and configuration drift.

Selecting **Internal Azure Container Apps** avoids public frontends and Public IPs completely: **zero** Azure Policy exemptions, **zero** temporary governance tags, and **zero** Public IP tags are required. `infra/optional_swa.tf` remains disabled by default (`enable_public_swa_reference = false`) strictly as a reference pattern for organizations that explicitly choose to run Azure Static Web Apps under their own governance policies.

### Decision Outcome
Choosing **Internal Azure Container Apps** keeps both web and API tiers 100% off the public Internet with zero Public IPs and zero Azure Policy exemptions, aligns natively with `<azure-region>` alongside Foundry, Storage, and Foundry IQ, and collapses Private DNS and client connectivity to a single private FQDN (`<web-fqdn>`).

---

## 3. Enterprise Private Link & Hub-and-Spoke Networking

### Hub-and-Spoke Private Link Topology

```mermaid
flowchart LR
    subgraph CorpNet["Enterprise Private Access"]
        Users["Corporate Users / Operators"]
        CorpDNS["Corporate DNS Forwarder"]
        VPN["VPN Gateway / ExpressRoute"]
        EntraID["Microsoft Entra ID<br/>ACA Built-in Auth OIDC"]
        Users --> VPN
        Users -.->|DNS query web-fqdn| CorpDNS
        Users -.->|Entra ID sign-in| EntraID
    end

    subgraph HubVNet["Hub VNet (hub-cidr)"]
        Bastion["Azure Bastion / Jump Host<br/>Optional Operator Access"]
        DNSPR["Azure DNS Private Resolver<br/>IP: hub-dns-resolver-ip"]
        PDNS["Linked Private DNS Zones<br/>aca.region.azurecontainerapps.io<br/>privatelink.blob.core.windows.net<br/>privatelink.search.windows.net<br/>privatelink.openai.azure.com<br/>privatelink.services.ai.azure.com<br/>privatelink.cognitiveservices.azure.com<br/>privatelink.azurecr.io<br/>privatelink.vaultcore.azure.net"]
        DNSPR --- PDNS
    end

    subgraph SpokeVNet["Spoke VNet (spoke-cidr)"]
        subgraph ACASubnet["ACA Subnet (no egress)"]
            JobsApp["Scheduled ACA Jobs<br/>News, Research, Site Scout"]
            WebApp["outside-in-web<br/>HTTPS 443 to 8080 + Entra ID<br/>IP: aca-private-static-ip"]
            ApiApp["outside-in-api<br/>Internal-only 80 to 8000<br/>ALLOW_DIRECT_INTERNET=false"]
            JobsApp -->|Internal mesh HTTP| ApiApp
            WebApp -->|Internal mesh /api| ApiApp
        end

        subgraph PESubnet["Private Endpoints Subnet"]
            PEFoundry["PE: Microsoft Foundry"]
            PESearch["PE: Foundry IQ / Web IQ"]
            PEBlob["PE: Azure Blob Storage"]
            PEACR["PE: Azure Container Registry"]
            PEKV["PE: Azure Key Vault"]
        end
    end

    VPN -->|VNet peering HTTPS| WebApp
    Bastion -->|Private HTTPS web-fqdn| WebApp
    EntraID -.->|ACA Built-in Auth| WebApp
    CorpDNS -.->|Conditional forward| DNSPR
    ApiApp -->|Private Link| PEFoundry
    ApiApp -->|Private Link| PESearch
    ApiApp -->|Private Link| PEBlob
    ApiApp -->|Private Link| PEKV
    WebApp -.->|Private pull| PEACR
    ApiApp -.->|Private pull| PEACR
    JobsApp -.->|Private pull| PEACR
```

### Zero-Trust Private Endpoints Reused

Outside-in Insights deploys into an existing `<azure-region>` Hub-and-Spoke landing zone and reuses the shared private PaaS services and their Private Endpoints—adding **zero** new Private Endpoints and **zero** new Private DNS zones:

| Shared Azure Resource | Private DNS Zone | Public Network Access | Workload Usage |
| --- | --- | --- | --- |
| **Microsoft Foundry Account** (`<your-foundry-account>`) | `privatelink.cognitiveservices.azure.com`, `privatelink.openai.azure.com`, `privatelink.services.ai.azure.com` | Disabled | Hosts project `outside-in-insights` plus deployments `gpt-6.2-sol`, `Microsoft-Decision-1.1` (`Decision-1.1`), `text-embedding-3-large`, and optional Foundry Hosted Agents. |
| **Azure Storage Account** (`<your-storage-account>`) | `privatelink.blob.core.windows.net` | Disabled | Hosts container `outside-in-insights` created via ARM control plane (`azapi_resource`) so Terraform succeeds without blob data-plane Internet exposure. |
| **Foundry IQ / Azure AI Search** (`<your-search-service>`) | `privatelink.search.windows.net` | Disabled | Hosts `outside-in-blob-ks` (`azureBlob`), `outside-in-web-iq` (`web`), `outside-in-research-kb`, and `outside-in-web-kb`. |
| **Azure Container Registry** (`<your-acr-name>`) | `privatelink.azurecr.io` | Disabled | Stores immutable `outside-in-api` and `outside-in-web` container images pulled via `AcrPull` by `outside-in-id`. |
| **Azure Key Vault** (`<your-key-vault>`) | `privatelink.vaultcore.azure.net` | Disabled | Available for optional future operator secrets via `Key Vault Secrets User`; core runtime requires zero static secrets. |
| **Internal ACA Environment** (`<your-aca-environment>`) | `<your-aca-domain>.<azure-region>.azurecontainerapps.io` | Internal VNet only (`<aca-private-static-ip>`) | Hosts `outside-in-web` (VNet HTTPS ingress) and `outside-in-api` (environment-internal ingress). |

### Data-Plane Isolation & Web IQ Over Private Link

A core architectural invariant of Outside-in Insights is that **News Scout** and **Trusted Source Scout** gather public web intelligence from approved domains, while **Research Author** never touches the Internet—all inside a workload subnet enforcing **`deny-internet-outbound`**:

- **Why Web IQ keeps News Scout & Trusted Source Scout 100% over Private Link:**
  - `infra/apps.tf` sets `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` on `outside-in-api`. The containers make **zero** outbound connections to the public Internet.
  - Instead, News Scout and Trusted Source Scout query **Web IQ** (`kind: "web"` Knowledge Source `outside-in-web-iq` attached to `outside-in-web-kb`) over the private Foundry IQ endpoint (`https://<your-search-service>.search.windows.net` -> `privatelink.search.windows.net`).
  - Microsoft's managed Foundry IQ / Web IQ service executes domain-filtered web retrieval service-side against the owner's approved trusted-domain list and returns grounded citations back over Private Link.
- **Why Research Author has zero Internet access by construction:**
  - Research Author is wired strictly to the Blob-backed Knowledge Base (`outside-in-research-kb` -> `outside-in-blob-ks` over `outside-in-insights` blob container) and Azure Blob Storage.
  - Even if a prompt attempted to instruct Research Author to fetch a URL, it has neither a Web IQ tool binding nor outbound Internet routing from the ACA subnet.

### Private Access & DNS Resolution

- **Single private FQDN:** Because `outside-in-web` reverse-proxies `/api/*` same-origin to the environment-internal `outside-in-api`, clients only need private routing and DNS resolution for one hostname (`<web-fqdn>`, exported by `terraform output -raw web_fqdn`) resolving to `<aca-private-static-ip>`.
- **Corporate VPN / ExpressRoute DNS forwarding:** Configure conditional DNS forwarding on corporate DNS servers for `<web-fqdn>` (or the shared `<your-aca-domain>.<azure-region>.azurecontainerapps.io` zone) to the Hub VNet's **Azure DNS Private Resolver** inbound endpoint (`<hub-dns-resolver-ip>`).
- **VNet-connected jump host or Azure Bastion:** Operators without hybrid corporate DNS forwarding can access `https://<web-fqdn>` directly from a VNet-connected jump host, Virtual Desktop, or via **Azure Bastion**, inheriting the hub-linked Private DNS zones automatically.

---

## 4. Security, Identity & Supply Chain

### 100% Entra ID Managed Identity RBAC

Outside-in Insights runs with **zero storage account keys**, **zero Foundry API keys**, **zero AI Search admin keys**, and **zero static secrets** in container environment variables (`provider "azurerm" { storage_use_azuread = true }`, `OUTSIDE_IN_AUTH_MODE=managed-identity`).

| Principal | Scope | Role / Role Definition ID | Purpose (Least Privilege) |
| --- | --- | --- | --- |
| `outside-in-id` (Workload UAMI) | Shared ACR | `AcrPull` | Pull private container images for `outside-in-api`, `outside-in-web`, and the 3 scheduled ACA Jobs. |
| `outside-in-id` (Workload UAMI) | Container `outside-in-insights` | `Storage Blob Data Contributor` | Read/write goals, articles, feedback addendums, crawl state; isolated from sibling containers in the storage account. |
| `outside-in-id` (Workload UAMI) | Shared Foundry Account | `Cognitive Services OpenAI User` + `Cognitive Services User` | Invoke `gpt-6.2-sol` and `text-embedding-3-large` via Entra ID tokens. |
| `outside-in-id` (Workload UAMI) | Shared Foundry Account | Custom Role `outside-in-decision-model-invoke` (`Microsoft.CognitiveServices/accounts/AIServices/providers/action`) | Single least-privilege dataAction required to invoke `Microsoft-Decision-1.1` (`Decision-1.1`) without granting broad account contributor rights. |
| `outside-in-id` (Workload UAMI) | Foundry Project `outside-in-insights` | `Foundry User` (`53ca6127-db72-4b80-b1b0-d745d6d5456d`) + `Foundry Agent Consumer` (`eed3b665-ab3a-47b6-8f48-c9382fb1dad6`) | Access project APIs and invoke Foundry Hosted Agents when `workflow_backend = "hosted"`. |
| `outside-in-id` (Workload UAMI) | Shared AI Search (Foundry IQ) | `Search Index Data Contributor` + `Search Service Contributor` | Query Foundry IQ / Web IQ knowledge bases and synchronize owner-approved trusted domains into Web IQ. |
| `outside-in-id` (Workload UAMI) | Shared Key Vault | `Key Vault Secrets User` | Read-only access to optional future secrets without key/certificate management rights. |
| Foundry Project SystemAssigned MI | Container `outside-in-insights`, Shared Foundry Account, Foundry Project, Shared AI Search | `Storage Blob Data Contributor`, `Cognitive Services OpenAI User`, `Cognitive Services User`, `outside-in-decision-model-invoke`, `Foundry User`, `Search Index Data Contributor`, `Search Service Contributor` | Enables project-managed operations, Foundry IQ connections, and Hosted Agent orchestration. |
| Hosted Agent MIs (`var.hosted_agent_identities`) | Container `outside-in-insights`, Shared Foundry Account, Foundry Project, Shared AI Search | Same least-privilege runtime set as project MI | Supports independent per-workflow Entra identities once Hosted Agents are published. |
| Shared AI Search MI (`var.search_managed_identity_principal_id`) | Container `outside-in-insights` | `Storage Blob Data Contributor` | Allows Foundry IQ (`azureBlob` Knowledge Source) to index curated blobs using managed identity with zero storage keys. |
| Optional Operator (`var.operator_principal_object_id`) | Foundry Project + Container `outside-in-insights` | `Foundry User`, `Azure AI Project Manager` (`eadc314b-1a2d-4efa-be10-5d325db5065e`), `Storage Blob Data Contributor` | Operator administration of the Foundry project and blob container over private VNet access. |

### End-User Authentication (ACA Built-in Microsoft Entra ID Auth)

- **Mandatory Entra ID Sign-In on `outside-in-web`:** `outside-in-web` enforces **Microsoft Entra ID authentication** via **Azure Container Apps Built-in Authentication** (OpenID Connect against `https://login.microsoftonline.com/<tenant-id>/v2.0` with an enterprise Entra ID app registration `<client-id>`).
- **Zero Anonymous App Access:** Unauthenticated browser requests to `https://<web-fqdn>` are intercepted by the ACA Built-in Auth platform layer and redirected to Microsoft Entra ID before reaching `nginx-unprivileged` or proxying `/api/*` to `outside-in-api`.
- **Same-Origin Identity Propagation & Probe Continuity:** Authenticated requests carry platform-verified Entra ID identity headers (such as `X-MS-CLIENT-PRINCIPAL`) through the same-origin `/api/*` proxy while `outside-in-api` remains isolated inside the ACA mesh; ACA readiness probes continue to validate `/health` internally.
- **Zero Committed Auth Secrets:** Tenant IDs, client IDs, and secret references remain strictly in gitignored deployment configuration (`infra/terraform.tfvars`) or Key Vault-backed ACA secrets—never in source control.

### Container, Network & Application Hardening

- **Multi-Stage Non-Root Containers:**
  - `api/Dockerfile`: Multi-stage `python:3.14-slim` build; uninstalls `pip` in the runtime layer; runs as non-root `USER 10001` (`--shell /usr/sbin/nologin`); listens on unprivileged port `8000` with `/health` readiness probe.
  - `web/Dockerfile`: Multi-stage `node:22-alpine` -> `nginxinc/nginx-unprivileged:1.27-alpine`; runs as non-root `USER 101`; listens on unprivileged port `8080` with `/health` probe; enforces `server_tokens off`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and strict CSP (`default-src 'self'; connect-src 'self'; frame-ancestors 'none'`).
  - `outside-in-web` sets `NGINX_ENVSUBST_FILTER=^API_UPSTREAM$` so only `${API_UPSTREAM}` is templated and rewrites the upstream `Host` header to the internal app name (`outside-in-api`) for ACA Envoy routing.
- **Optional Private / Corporate Package Registry Support (Zero Committed Credentials):**
  - Docker builds support enterprise-managed private/corporate npm and PyPI registries via build-time arguments—`--build-arg NPM_REGISTRY=<url>` for `web/Dockerfile` (optional; defaults to standard npm resolution when omitted) and `--build-arg PIP_INDEX_URL=<url>` for `api/Dockerfile` (required build arg so operators explicitly provide their corporate PyPI mirror or standard PyPI index rather than hardcoding an index URL in source control).
  - Build arguments are consumed only in the builder stage and never persisted into final runtime container layers; `.npmrc` and `pip.ini` are explicitly `.gitignore`d and must never be committed.
- **CVE Auditing:**
  - Local CI enforces `pip check` + `pip-audit` for Python dependencies and `npm audit --omit=dev --audit-level=high` for production web dependencies prior to image builds and deployment.
- **SSRF & Input Defenses:**
  - Owner-submitted and agent-discovered URLs are validated by `api/app/security.py` (strict `https://` scheme allowlist, rejection of loopback, link-local, RFC 1918 private, and cloud metadata IP ranges, plus strict domain normalization).
  - In Azure, `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` combined with the `deny-internet-outbound` subnet NSG enforces a hard network boundary: external content enters solely through Web IQ over Private Link.
- **Public-Repo Hygiene:**
  - `.gitignore` excludes `.env`, `*.tfvars` (except `infra/terraform.tfvars.example`), `*.tfstate*`, `*.tfplan`, `.npmrc`, `pip.ini`, keys/certificates, and local data directories.
  - `scripts/Test-SecretHygiene.ps1` scans every tracked and stageable file for private keys, npm/storage/SAS/bearer tokens, personal user paths, private RFC 1918 IPs, and real subscription GUID paths (plus optional gitignored `.secret-hygiene.local.json` environment blocklists).

---

## 5. Local CI/CD Pipeline (No GitHub Actions)

Because the deployment targets (ACR, Internal ACA, Microsoft Foundry, Storage, and Foundry IQ) sit strictly behind Azure Private Link, **GitHub-hosted runners cannot reach deployment endpoints** without relaxing the zero-trust network boundary. All CI validation and CD deployment gates therefore execute locally via PowerShell and Python scripts (verified by local CI to have zero `.github/workflows` files); organizations operating self-hosted VNet runners can invoke the same scripts directly.

While running the application itself always requires live Microsoft Foundry LLMs, the automated **`pytest` unit tests** inside `scripts/Invoke-LocalCI.ps1` execute against **isolated deterministic mock fixtures** so local CI validates workflow logic, evaluator gating, SSRF defenses, and API contracts without consuming live inference tokens or requiring Azure credentials.

### Pipeline Stages

```text
  Stage 1: Hygiene & Static Gates      scripts/Invoke-LocalCI.ps1
    ├── Test-SecretHygiene.ps1         (zero secrets, GUIDs, private IPs, env leaks)
    ├── Verify no .github/workflows    (local CI/CD enforcement)
    ├── ruff check + ruff format       (agents/, api/, hosted/, scripts/)
    ├── pytest (isolated mock fixtures)(agents/tests, api/tests — zero live tokens)
    ├── build_hosted_packages.py --check
    ├── pip check + pip-audit          (Python CVE gate)
    └── npm typecheck + vitest + vite build + npm audit --omit=dev --audit-level=high

  Stage 2: Infrastructure Validation   infra/
    ├── terraform fmt -check -recursive
    ├── terraform init -backend=false
    └── terraform validate

  Stage 3: Private Image Build & Push  (over private VNet connectivity / private ACR)
    ├── docker build -f api/Dockerfile --build-arg PIP_INDEX_URL=<index-url> .
    ├── docker build -f web/Dockerfile [--build-arg NPM_REGISTRY=<registry-url>] web/
    └── Push immutable sha256 digests to <your-acr-name>.azurecr.io

  Stage 4: Controlled Deployment       scripts/Deploy-OutsideInLab.ps1
    ├── Step=Plan      -> terraform plan -var-file=infra/terraform.tfvars -out=tfplan
    ├── Step=Terraform -> terraform apply tfplan (bootstrap -> immutable digests)
    ├── Provision-FoundryIQ.py         (create/update Blob KS, Web IQ KS, KBs via Entra ID)
    └── Optional: publish Foundry Hosted Agents & set workflow_backend = "hosted"

  Stage 5: Private E2E Verification    (via Corporate VPN / ExpressRoute or Azure Bastion)
    ├── Verify GET https://<web-fqdn>/health & GET https://<web-fqdn>/api/status
    ├── Trigger workflows against live Foundry models & verify Decision-1.1 + Blob persistence
    └── Verify UI flows (Today's News, Trusted Sites, single-turn feedback, A11y themes)
```

### Bootstrap vs. Steady-State Deployment Sequence

1. **Bootstrap apply (`api_image = null`, `web_image = null`):** `infra/apps.tf` automatically falls back to `var.placeholder_image` on port `80` while creating the Resource Group, `outside-in-id` UAMI, `outside-in-insights` Foundry project, `outside-in-insights` Blob container (via ARM control plane), least-privilege RBAC assignments, and both Container Apps. Scheduled ACA Jobs (`infra/jobs.tf`) are automatically omitted while `api_image` uses the quickstart placeholder.
2. **Image publish & steady-state apply:** Build `outside-in-api` and `outside-in-web` using your configured package registries (`PIP_INDEX_URL` and optional `NPM_REGISTRY`), push immutable `@sha256:<digest>` references to `<your-acr-name>.azurecr.io`, set `api_image` and `web_image` in gitignored `infra/terraform.tfvars`, and re-apply. `apps.tf` automatically switches target ports to `8000` (API) and `8080` (Web) with `/health` HTTP readiness probes, and `jobs.tf` provisions the three scheduled Container Apps Jobs (`news-scout-job`, `research-author-job`, `site-scout-job`) reusing `api_image` when `enable_scheduled_jobs = true`.
3. **Foundry IQ & Hosted Agents activation:** Run `scripts/Provision-FoundryIQ.py` over private VNet connectivity to configure `outside-in-blob-ks`, `outside-in-web-iq`, `outside-in-research-kb`, and `outside-in-web-kb`. Once the four Foundry Hosted Agents are published, populate `hosted_agent_identities` and switch `workflow_backend = "hosted"` in `infra/terraform.tfvars`.
