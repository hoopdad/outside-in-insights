# Outside-in Insights — Architecture & Networking Design

> **Public Repository Hygiene Notice:** Every Azure subscription ID, resource name, hostname, IP address, and principal ID in this document uses generic placeholders (for example `<subscription-id>`, `<your-foundry-account>`, `<hub-dns-resolver-ip>`). Populate real environment values exclusively in gitignored local files (`.env`, `infra/terraform.tfvars`).

---

## 1. System Overview

**Outside-in Insights** implements a sustainable, long-running multi-agent research pattern on **Microsoft Foundry**. Five specialized AI agents collaborate across four **Microsoft Agent Framework (MAF)** workflows, pairing reasoning models (`gpt-6.2-sol`) with a deterministic quality gate (**Microsoft Decision 1.1**), grounded knowledge retrieval (**Foundry IQ** + **Web IQ**), durable state and instruction addendums (**Azure Blob Storage**), and a private single-page web experience (**Internal Azure Container Apps**).

### High-Level Architecture

```mermaid
flowchart TB
    subgraph Operator["Operator Workstation (Zero System Proxy Mutation)"]
        Browser["Dedicated Edge/Chrome Copilot Profile<br/>Exact-Origin PAC (only &lt;web-fqdn&gt;)"]
        SSH["Pinned-Host SSH SOCKS5 Tunnel<br/>127.0.0.1:&lt;socks-port&gt;"]
        BastionCLI["Azure Bastion Standard Native Tunnel"]
        Browser --> SSH --> BastionCLI
    end

    subgraph LabNet["Sweden Central Private Lab (Hub-and-Spoke VNet)"]
        subgraph ACAEnv["Shared Internal ACA Environment (&lt;aca-private-static-ip&gt;)"]
            Web["outside-in-web (nginx-unprivileged :8080)<br/>VNet-Only HTTPS Ingress<br/>SPA + Same-Origin /api/* Proxy"]
            API["outside-in-api (FastAPI + MAF :8000)<br/>Environment-Internal Ingress Only<br/>UAMI: outside-in-id"]
            Web -- "HTTP internal mesh<br/>API_UPSTREAM=outside-in-api:80" --> API
        end

        subgraph Workflows["4 MAF Workflows (Local In-Process or Foundry Hosted Agents)"]
            W1["1. News Scout Workflow<br/>News Scout &lt;-&gt; Decision-1.1"]
            W2["2. Trusted Source Scout Workflow<br/>Trusted Source Scout &lt;-&gt; Decision-1.1"]
            W3["3. Research Author Workflow<br/>Research Author &lt;-&gt; Decision-1.1"]
            W4["4. Feedback Provider Workflow<br/>Feedback Provider &lt;-&gt; Decision-1.1"]
        end

        subgraph PrivateServices["Shared Lab Services (Private Link Only, Entra ID RBAC)"]
            Foundry["Microsoft Foundry Account<br/>Project: outside-in-insights<br/>Models: gpt-6.2-sol, Decision-1.1, text-embedding-3-large"]
            Search["Foundry IQ (Azure AI Search)<br/>Blob KS: outside-in-blob-ks<br/>Web IQ KS: outside-in-web-iq"]
            Blob["Azure Storage Account<br/>Container: outside-in-insights<br/>(publicNetworkAccess=Disabled)"]
            ACR["Azure Container Registry<br/>Private Pull via AcrPull"]
            KV["Azure Key Vault<br/>Private Link"]
        end
    end

    BastionCLI -- "Private VNet HTTPS" --> Web
    API --> W1 & W2 & W3 & W4
    W1 & W2 -- "Web IQ over Private Link<br/>(no container Internet egress)" --> Search
    W3 -- "Foundry IQ Blob KB Only<br/>(Zero Internet by construction)" --> Search
    W1 & W2 & W3 & W4 -- "Entra ID MI Inference" --> Foundry
    W1 & W2 & W3 & W4 -- "State, Articles, Addendums" --> Blob
    Search -- "Managed Identity Indexing" --> Blob
    ACAEnv -. "Private Image Pull" .-> ACR
    API -. "Optional Secrets" .-> KV
```

### ASCII Flow Summary

```text
  [Operator Browser + Exact-Origin PAC]
                   │
                   ▼ (SOCKS5 -> Bastion Standard Native Tunnel -> VNet)
  ┌─────────────────────────────────────────────────────────────────────┐
  │ Internal ACA Environment (private static IP, ZERO Public IP)        │
  │                                                                     │
  │   outside-in-web (HTTPS VNet ingress, nginx :8080)                  │
  │        │  GET /             -> React/Vite SPA                       │
  │        │  /api/*            -> proxy_pass http://outside-in-api:80  │
  │        ▼                                                            │
  │   outside-in-api (internal-only ingress, FastAPI :8000, UAMI)       │
  │        │                                                            │
  │        ├── Workflow Backend: local (in-process MAF) OR              │
  │        │                     hosted (Foundry Hosted Agents)         │
  │        ▼                                                            │
  │   ┌──────────────────────────────────────────────────────────────┐  │
  │   │  Primary Agent (gpt-6.2-sol) ──► Decision-1.1 Evaluator      │  │
  │   │         ▲                              │                     │  │
  │   │         └──── Send back with reason ◄──┘ (if FAIL, <=3x)     │  │
  │   │                              │ (if PASS)                     │  │
  │   │                              ▼                               │  │
  │   │                     Persist & Publish                        │  │
  │   └──────────────────────────────────────────────────────────────┘  │
  └───────────────┬──────────────────────┬──────────────────────────────┘
                  │ Private Link         │ Private Link
                  ▼                      ▼
     [Foundry IQ + Web IQ]       [Azure Blob Storage]
     - outside-in-web-iq         - owner goals & core instructions
     - outside-in-blob-ks        - live feedback addendums (per-agent)
     - outside-in-web-kb         - crawled items & 3-day health tracker
     - outside-in-research-kb    - research briefs (2s / 2p / 2pg)
```

### Agents & Workflow Contracts

All four workflows follow the same **Primary Agent -> Decision-1.1 Evaluator** bounded revision loop (`OUTSIDE_IN_MAX_REVISIONS=3`): if the evaluator returns `NO` on any compliance criterion (format compliance, owner goal alignment, target language, adherence to core + feedback addendum instructions), the workflow feeds the critique back to the primary agent until approved or capped.

| Agent | Workflow | Model | Knowledge / Data Access | Direct Internet | Primary Responsibility & Storage Artifacts |
| --- | --- | --- | --- | --- | --- |
| **News Scout** | News Scout Workflow (`outside-in-news-scout`) | `gpt-6.2-sol` | Web IQ (`outside-in-web-kb`) + Blob Storage | **No** (Web IQ over Private Link) | Checks trusted sites for content published since last visit, records visit history, stores extracted items + metadata, and raises a UI alert + pauses retries after 3 consecutive unreachable days. |
| **Trusted Source Scout** | Trusted Source Scout Workflow (`outside-in-trusted-site-scout`) | `gpt-6.2-sol` | Web IQ (`outside-in-web-kb`) + Blob Storage | **No** (Web IQ over Private Link) | Inspects outbound links from trusted sites, evaluates goal relevance, rejects predominantly AI-generated ("AI slop") or plagiarized sources, and queues candidate domains for owner inclusion/exclusion. Approved sites sync into Web IQ. |
| **Research Author** | Research Author Workflow (`outside-in-research-author`) | `gpt-6.2-sol` | Foundry IQ Blob KB (`outside-in-research-kb`) + Blob Storage | **Never** (Zero Internet by design & network) | Synthesizes newly ingested blob items without Internet access into a **2-sentence**, **2-paragraph**, and **2-page** research brief with cross-article connections, and ranks the most important daily item by breadth of impact and novelty. |
| **Feedback Provider** | Feedback Provider Workflow (`outside-in-feedback-provider`) | `gpt-6.2-sol` | Blob Storage (goals + existing addendums) | **No** | Accepts single-turn feedback (per-article, per-site, or ad-hoc), routes it to the target agent(s), de-duplicates and resolves conflicting rules against core goals, writes addendum updates, and returns inclusion status plus a 1-paragraph impact assessment. |
| **Evaluator** | Embedded Gate in all 4 Workflows | `Decision-1.1` (`Microsoft-Decision-1.1`) | Workflow payload + Goals + Addendums | **No** | Binary yes/no quality gate verifying format adherence, goal connection, owner language, and compliance with core and feedback-driven instructions; either approves completion or returns actionable revision feedback. |

### Switchable Workflow Execution (`local` vs. `hosted`)

`outside-in-api` abstracts workflow execution behind `OUTSIDE_IN_WORKFLOW_BACKEND`:
- **`local`** (default during bootstrap): Runs the four MAF workflows in-process inside `outside-in-api`, calling Foundry (`gpt-6.2-sol`, `Decision-1.1`), Foundry IQ / Web IQ, and Azure Storage over Private Link using the `outside-in-id` user-assigned managed identity.
- **`hosted`**: Invokes the four **Foundry Hosted Agents** (`outside-in-news-scout`, `outside-in-trusted-site-scout`, `outside-in-research-author`, `outside-in-feedback-provider`) deployed into the `outside-in-insights` Foundry project over Private Link using the `Foundry Agent Consumer` RBAC role.

---

## 2. ADR-001: Internal Azure Container Apps vs. Azure Static Web Apps + Azure Functions

### Status
**Accepted** — Deploy `outside-in-web` and `outside-in-api` into the existing **Internal Azure Container Apps Environment** (`infra/apps.tf`). Keep `infra/optional_swa.tf` disabled by default (`enable_public_swa_reference = false`) strictly as a documented reference pattern.

### Context
The initial conceptual design in `README.md` described serving the UI from Azure Static Web Apps (SWA) and routing owner feedback and Web IQ mutations through Azure Functions. In our Sweden Central zero-trust Hub-and-Spoke lab, all shared PaaS services enforce `publicNetworkAccess = Disabled`, outbound Internet egress from workload subnets is blocked (`deny-internet-outbound`), and enterprise Azure Policies strictly govern Public IPs and public network endpoints.

### Architecture Options Comparison

| Dimension | Option A (Selected): Internal ACA (`outside-in-web` + `outside-in-api`) | Option B (Reference Only): Azure Static Web Apps + Azure Functions |
| --- | --- | --- |
| **Public IP & Policy Impact** | **Zero Public IPs** and **zero policy exceptions**. `outside-in-web` exposes VNet-only HTTPS on the shared ACA environment's existing private static IP. | Public SWA triggers managed-environment public-network security controls; Private Link SWA requires `Standard` SKU plus a separate Private Endpoint and still cannot eliminate SWA control-plane/public edge constraints cleanly without additional exceptions. |
| **Regional Alignment** | Native in **`swedencentral`**, co-located in the exact region and VNet as Foundry, Foundry IQ, Storage, ACR, and Key Vault. | Azure Static Web Apps is **not available in `swedencentral`** (requires cross-region deployment such as `westeurope`), adding cross-region Private Link latency and routing complexity. |
| **CORS & Same-Origin Proxy** | **`outside-in-web`** (`nginx-unprivileged`) serves the SPA on `/` and proxies `/api/*` to `http://outside-in-api:80` over the internal ACA mesh. Strict **same-origin** (`connect-src 'self'`), zero CORS headers, and `outside-in-api` is completely unreachable outside the ACA environment. | Requires SWA Managed Functions (limited runtimes, no VNet/Private Link integration on Free/basic paths) or Bring-Your-Own (BYO) Azure Functions with VNet Integration + Private Endpoint + linked backend configuration. |
| **Private DNS Zone Reuse** | **Zero new Private DNS zones.** Reuses the existing `<your-aca-domain>.swedencentral.azurecontainerapps.io` wildcard private DNS record pointing to `<aca-private-static-ip>`. | Requires provisioning and hub-linking additional Private DNS zones (`privatelink.azurestaticapps.net` and `privatelink.azurewebsites.net`). |
| **Lab Connectivity Simplicity** | Requires adding **one** FQDN (`<web-fqdn>`) to OpenWrt `dnsmasq` and the browser's exact-origin PAC file. | Requires DNS forwarding and PAC entries for both SWA and Functions FQDNs (plus regional routing verification). |
| **Runtime Footprint & Cold Start** | Single FastAPI + MAF Python 3.14 runtime (`min_replicas = 1`) capable of running local MAF workflows or proxying Foundry Hosted Agents with streaming/long-running workflow timeouts (`3600s` nginx proxy timeout). | Separate Functions host worker, host cold starts, and tighter HTTP trigger timeout ceilings for multi-iteration agent revision loops. |
| **Incremental Cost & Ops** | Reuses the existing shared internal ACA environment, ACR, Storage, Foundry, and AI Search; minimal incremental container compute cost and unified Terraform lifecycle. | Adds SWA Standard SKU, Dedicated/Flex Functions plan for VNet integration, two extra Private Endpoints, and two separate deployment pipelines. |

### Security Policy & Governance Findings (WorkIQ Policy Research)

During architecture design, internal Microsoft security governance guidance (queried via WorkIQ) was evaluated for the public Static Web Apps / Public IP option. Three concrete controls govern public endpoints in MCAPS Managed Environments:

1. **`SecurityControl = Ignore` Resource Tag (Temporary 14-Day Relaxation):**
   - In MCAPS Managed Environments, applying `SecurityControl = "Ignore"` temporarily relaxes certain automated security control / public network access remediations on a resource.
   - **Critical limitation:** Governance automation **automatically removes the tag after 14 days**, after which remediation re-enforces private access or flags non-compliance. It is **not** a permanent Azure Policy exemption and is unsuitable as a durable architectural foundation.
   - In `infra/optional_swa.tf`, this tag is gated behind **both** `enable_public_swa_reference = true` and `apply_security_control_ignore_tag = true` (both `false` by default) and applies solely to the optional reference SWA resource.

2. **`FirstPartyUsage` Public IP Tag (SFI-NS2.1 / `cps-require-publicip-firstpartyusage-tag`):**
   - Any Azure Public IP (`Microsoft.Network/publicIPAddresses`) provisioned under SFI-NS2.1 policy enforcement must include the immutable creation-time IP tag:
     ```json
     "ipTags": [
       {
         "ipTagType": "FirstPartyUsage",
         "tag": "/Unprivileged"
       }
     ]
     ```
   - Because `ipTags` is immutable after Public IP creation, missing it causes deployment denial or forces resource replacement. `infra/variables.tf` documents `public_ip_first_party_tag = "/Unprivileged"` as a reference safeguard, though the selected Internal ACA design creates **zero Public IPs**.

3. **Internal Web Exposure Reduction (`ipSecurityRestrictions`):**
   - When an App Service or Function App must temporarily expose a public endpoint in a corporate lab, exposure can be narrowed via ARM REST `ipSecurityRestrictions` permitting only service tags `CorpNetPublic` and `MsftAzVPN` (default deny all other Internet sources).
   - Even with `ipSecurityRestrictions`, the endpoint remains publicly routable and subject to scanning/governance drift, whereas Internal ACA keeps the application 100% off the public Internet.

### Decision Outcome
Choosing **Internal Azure Container Apps** completely eliminates the need for any Public IP, any `FirstPartyUsage` tag, any `ipSecurityRestrictions` workaround, and any expiring `SecurityControl = Ignore` tag—while co-locating the application natively in `swedencentral` and cutting Private DNS and lab connectivity overhead to a single FQDN.

---

## 3. Networking & Private Link Design (Sweden Central Lab)

### Hub-and-Spoke Private Topology

```mermaid
flowchart LR
    subgraph Desktop["Operator Desktop"]
        PAC["Dedicated Browser Profile<br/>Exact-Origin PAC"]
        SOCKS["SSH SOCKS5<br/>127.0.0.1:&lt;port&gt;"]
        PAC --> SOCKS
    end

    subgraph VPN["Home / Lab VPN Router (OpenWrt)"]
        DNSMASQ["dnsmasq Relay<br/>stop-dns-rebind ON globally<br/>Scoped forward + rebind-domain-ok<br/>for &lt;web-fqdn&gt; ONLY"]
    end

    subgraph HubVNet["Hub VNet (&lt;hub-cidr&gt;) — swedencentral"]
        Bastion["Azure Bastion Standard<br/>(Native Tunneling)"]
        Jumpbox["Lab Jumpbox / SSH Host"]
        DNSPR["Azure DNS Private Resolver<br/>Inbound IP: &lt;hub-dns-resolver-ip&gt;"]
        PDNS["Linked Private DNS Zones<br/>• &lt;aca-domain&gt;.swedencentral.azurecontainerapps.io<br/>• privatelink.blob.core.windows.net<br/>• privatelink.search.windows.net<br/>• privatelink.openai.azure.com<br/>• privatelink.services.ai.azure.com<br/>• privatelink.cognitiveservices.azure.com<br/>• privatelink.azurecr.io<br/>• privatelink.vaultcore.azure.net"]
        Bastion --> Jumpbox
        DNSPR --- PDNS
    end

    subgraph SpokeVNet["Workload Spoke VNet (&lt;spoke-cidr&gt;) — swedencentral"]
        subgraph ACASubnet["ACA Subnet (&lt;aca-subnet-cidr&gt;) — deny-internet-outbound"]
            WebApp["outside-in-web<br/>HTTPS :443 -&gt; :8080<br/>Private IP: &lt;aca-private-static-ip&gt;"]
            ApiApp["outside-in-api<br/>Internal-only :80 -&gt; :8000<br/>OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false"]
            WebApp --> ApiApp
        end

        subgraph PESubnet["Private Endpoints Subnet (&lt;pe-subnet-cidr&gt;)"]
            PEFoundry["PE: Microsoft Foundry"]
            PESearch["PE: Foundry IQ / Web IQ"]
            PEBlob["PE: Azure Blob Storage"]
            PEACR["PE: Azure Container Registry"]
            PEKV["PE: Azure Key Vault"]
        end
    end

    SOCKS -- "Bastion Tunnel" --> Bastion
    Jumpbox -- "Private HTTPS (&lt;web-fqdn&gt;)" --> WebApp
    DNSMASQ -. "DNS Query for &lt;web-fqdn&gt;" .-> DNSPR
    ApiApp -- "Private Link" --> PEFoundry & PESearch & PEBlob & PEKV
    ACASubnet -. "Private Pull" .-> PEACR
```

### Zero-Trust Private Endpoints Reused

Outside-in Insights reuses all existing Sweden Central lab PaaS services and their Private Endpoints—adding **zero** new Private Endpoints and **zero** new Private DNS zones:

| Shared Lab Resource | Private DNS Zone | Public Network Access | Workload Usage |
| --- | --- | --- | --- |
| **Microsoft Foundry Account** (`<your-foundry-account>`) | `privatelink.cognitiveservices.azure.com`, `privatelink.openai.azure.com`, `privatelink.services.ai.azure.com` | Disabled | Hosts new project `outside-in-insights` plus deployments `gpt-6.2-sol`, `Decision-1.1`, `text-embedding-3-large`, and optional Foundry Hosted Agents. |
| **Azure Storage Account** (`<your-storage-account>`) | `privatelink.blob.core.windows.net` | Disabled | Hosts new container `outside-in-insights` created via ARM control plane (`azapi_resource`) so Terraform succeeds without blob data-plane internet exposure. |
| **Foundry IQ / Azure AI Search** (`<your-search-service>`) | `privatelink.search.windows.net` | Disabled | Hosts `outside-in-blob-ks` (`azureBlob`), `outside-in-web-iq` (`web`), `outside-in-research-kb`, and `outside-in-web-kb`. |
| **Azure Container Registry** (`<your-acr-name>`) | `privatelink.azurecr.io` | Disabled | Stores immutable `outside-in-api` and `outside-in-web` container images pulled via `AcrPull` by `outside-in-id`. |
| **Azure Key Vault** (`<your-key-vault>`) | `privatelink.vaultcore.azure.net` | Disabled | Available for optional future operator secrets via `Key Vault Secrets User`; core runtime requires zero static secrets. |
| **Internal ACA Environment** (`<your-aca-environment>`) | `<your-aca-domain>.swedencentral.azurecontainerapps.io` | Internal VNet only (`<aca-private-static-ip>`) | Hosts `outside-in-web` (VNet HTTPS ingress) and `outside-in-api` (environment-internal ingress). |

### Data-Plane Isolation & Web IQ Over Private Link

A key design requirement from `README.md` is that **News Scout** and **Trusted Source Scout** gather public web intelligence from trusted domains, while **Research Author** never touches the Internet—all inside a zero-trust lab whose ACA subnet enforces **`deny-internet-outbound`**.

- **Why Web IQ solves `deny-internet-outbound` cleanly:**
  - `infra/apps.tf` sets `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` on `outside-in-api`. The containers make **zero** outbound connections to the public Internet.
  - Instead, News Scout and Trusted Source Scout query **Web IQ** (`kind: "web"` Knowledge Source `outside-in-web-iq` attached to `outside-in-web-kb`) over the private Foundry IQ endpoint (`https://<your-search-service>.search.windows.net` -> `privatelink.search.windows.net`).
  - Microsoft's managed Foundry IQ / Web IQ service executes domain-filtered web retrieval on the Microsoft service side against the owner's approved trusted-domain list and returns grounded citations back over Private Link.
- **Why Research Author has zero Internet access by construction:**
  - Research Author is wired strictly to the Blob-backed Knowledge Base (`outside-in-research-kb` -> `outside-in-blob-ks` over `outside-in-insights` blob container) and Azure Blob Storage.
  - Even if a prompt attempted to instruct Research Author to fetch a URL, it has neither a Web IQ tool binding nor outbound Internet routing from the ACA subnet.

### VPN Server DNS Relay Changes (OpenWrt `dnsmasq`)

Because `outside-in-api` is strictly environment-internal and reverse-proxied same-origin by `outside-in-web`, **only one FQDN** (`<web-fqdn>`, exported by `terraform output -raw web_fqdn`) needs DNS forwarding on the lab VPN router.

Preserve `stop-dns-rebind` globally so private RFC 1918 answers from arbitrary public domains remain blocked. Scope both forwarding and the rebind allowlist strictly to `<web-fqdn>`:

#### Option 1 — Raw `dnsmasq` drop-in (for example `/etc/dnsmasq.d/outside-in.conf`)

```conf
# Forward only the Outside-in Insights internal ACA web FQDN to Azure DNS Private Resolver
server=/<web-fqdn>/<hub-dns-resolver-ip>

# Permit private VNet A-record responses ONLY for <web-fqdn>; keep stop-dns-rebind enabled globally
rebind-domain-ok=/<web-fqdn>/
```

#### Option 2 — OpenWrt UCI (`/etc/config/dhcp`)

```sh
uci add_list dhcp.@dnsmasq[0].server='/<web-fqdn>/<hub-dns-resolver-ip>'
uci add_list dhcp.@dnsmasq[0].rebind_domain='<web-fqdn>'
uci commit dhcp
/etc/init.d/dnsmasq reload
```

> **Note:** If the router already forwards the entire shared ACA environment suffix (`<your-aca-domain>.swedencentral.azurecontainerapps.io`) to `<hub-dns-resolver-ip>` with a matching scoped `rebind-domain-ok`, `<web-fqdn>` resolves automatically with **zero** VPN router changes. Verify resolution returns `<aca-private-static-ip>` before testing in the browser.

### Desktop Lab Connectivity (Zero System Proxy Mutations)

Operators access `https://<web-fqdn>` from a corporate/desktop workstation without modifying Windows WinINET/system proxy settings, without touching Global Secure Access (GSA), and without editing global `hosts` files:

```text
  [Edge/Chrome Dedicated Copilot Profile]
        │  --user-data-dir=<local-profile-dir>
        │  --proxy-pac-url=file:///<exact-origin.pac>
        │  (ONLY <web-fqdn> -> SOCKS5 127.0.0.1:<local-socks-port>; all else DIRECT)
        ▼
  [Pinned-Host SSH Dynamic SOCKS5 Forward]
        │  ssh -N -D 127.0.0.1:<local-socks-port> \
        │      -o StrictHostKeyChecking=yes \
        │      -o UserKnownHostsFile=<pinned-known-hosts> \
        │      -p <local-bastion-port> <jumpbox-user>@127.0.0.1
        ▼
  [Azure Bastion Standard Native Tunnel]
        │  az network bastion tunnel --name <bastion-name> ... --port <local-bastion-port>
        ▼
  [Lab Jumpbox] ──(VNet Private DNS -> <aca-private-static-ip>)──► [outside-in-web :443]
```

Exact-origin PAC template (kept locally inside the gitignored `.bastion-browser/` folder):

```javascript
function FindProxyForURL(url, host) {
  if (host === "<web-fqdn>") {
    return "SOCKS5 127.0.0.1:<local-socks-port>; DIRECT";
  }
  return "DIRECT";
}
```

Key properties:
- **GSA untouched:** Corporate traffic continues directly over Global Secure Access (`DIRECT`).
- **Pinned SSH host verification:** Rejects unknown or changed jumpbox host keys (`StrictHostKeyChecking=yes`).
- **Isolated browser profile:** Reuses the dedicated Copilot browser profile directory (gitignored under `.bastion-browser/`) for interactive browsing and automated Playwright / GitHub Copilot Browser verification.

---

## 4. Security, Identity & Supply Chain

### 100% Entra ID Managed Identity RBAC

Outside-in Insights runs with **zero storage account keys**, **zero Foundry API keys**, **zero AI Search admin keys**, and **zero static secrets** in container environment variables (`provider "azurerm" { storage_use_azuread = true }`, `OUTSIDE_IN_AUTH_MODE=managed-identity`).

| Principal | Scope | Role / Role Definition ID | Purpose (Least Privilege) |
| --- | --- | --- | --- |
| `outside-in-id` (Workload UAMI) | Shared ACR | `AcrPull` | Pull private container images for `outside-in-api` and `outside-in-web`. |
| `outside-in-id` (Workload UAMI) | Container `outside-in-insights` | `Storage Blob Data Contributor` | Read/write goals, articles, feedback addendums, crawl state; isolated from sibling lab containers. |
| `outside-in-id` (Workload UAMI) | Shared Foundry Account | `Cognitive Services OpenAI User` + `Cognitive Services User` | Invoke `gpt-6.2-sol` and `text-embedding-3-large` via Entra ID tokens. |
| `outside-in-id` (Workload UAMI) | Shared Foundry Account | Custom Role `outside-in-decision-model-invoke` (`Microsoft.CognitiveServices/accounts/AIServices/providers/action`) | Single least-privilege dataAction required to invoke `Decision-1.1` without granting broad account contributor rights. |
| `outside-in-id` (Workload UAMI) | Foundry Project `outside-in-insights` | `Foundry User` (`53ca6127-db72-4b80-b1b0-d745d6d5456d`) + `Foundry Agent Consumer` (`eed3b665-ab3a-47b6-8f48-c9382fb1dad6`) | Access project APIs and invoke Foundry Hosted Agents when `workflow_backend = "hosted"`. |
| `outside-in-id` (Workload UAMI) | Shared AI Search (Foundry IQ) | `Search Index Data Contributor` + `Search Service Contributor` | Query Foundry IQ / Web IQ knowledge bases and synchronize owner-approved trusted domains into Web IQ. |
| `outside-in-id` (Workload UAMI) | Shared Key Vault | `Key Vault Secrets User` | Read-only access to optional future secrets without key/certificate management rights. |
| Foundry Project SystemAssigned MI | Container `outside-in-insights`, Shared Foundry Account, Foundry Project, Shared AI Search | `Storage Blob Data Contributor`, `Cognitive Services OpenAI User`, `Cognitive Services User`, `outside-in-decision-model-invoke`, `Foundry User`, `Search Index Data Contributor`, `Search Service Contributor` | Enables project-managed operations, Foundry IQ connections, and Hosted Agent orchestration. |
| Hosted Agent MIs (`var.hosted_agent_identities`) | Container `outside-in-insights`, Shared Foundry Account, Foundry Project, Shared AI Search | Same least-privilege runtime set as project MI | Supports independent per-workflow Entra identities once Hosted Agents are published. |
| Shared AI Search MI (`var.search_managed_identity_principal_id`) | Container `outside-in-insights` | `Storage Blob Data Contributor` | Allows Foundry IQ (`azureBlob` Knowledge Source) to index curated blobs using managed identity with zero storage keys. |
| Optional Operator (`var.operator_principal_object_id`) | Foundry Project + Container `outside-in-insights` | `Foundry User`, `Azure AI Project Manager` (`eadc314b-1a2d-4efa-be10-5d325db5065e`), `Storage Blob Data Contributor` | Operator administration of the Foundry project and blob container over private lab access. |

### Container, Network & Application Hardening

- **Multi-Stage Non-Root Containers:**
  - `api/Dockerfile`: Multi-stage `python:3.14-slim` build; uninstalls `pip` in the runtime layer; runs as non-root `USER 10001` (`--shell /usr/sbin/nologin`); listens on unprivileged port `8000` with `/health` readiness probe.
  - `web/Dockerfile`: Multi-stage `node:22-alpine` -> `nginxinc/nginx-unprivileged:1.27-alpine`; runs as non-root `USER 101`; listens on unprivileged port `8080` with `/health` probe; enforces `server_tokens off`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and strict CSP (`default-src 'self'; connect-src 'self'; frame-ancestors 'none'`).
  - `outside-in-web` sets `NGINX_ENVSUBST_FILTER=^API_UPSTREAM$` so only `${API_UPSTREAM}` is templated and rewrites the upstream `Host` header to the internal app name (`outside-in-api`) for ACA Envoy routing.
- **Internal Package Proxy Routing (Zero Committed Credentials):**
  - Both local installs and Docker builds consume the operator's configured internal Microsoft **npm** registry (`.npmrc` / `--build-arg NPM_REGISTRY`) and internal **PyPI** index (`pip.ini` / `--build-arg PIP_INDEX_URL`) without falling back to public registries or embedding credentials into source control or final container layers (`api/Dockerfile` fails fast if `PIP_INDEX_URL` is unset and never copies build args into the final stage).
  - `.npmrc` and `pip.ini` are explicitly `.gitignore`d.
- **CVE Auditing:**
  - Local CI enforces `pip check` + `pip-audit` for Python dependencies and `npm audit --omit=dev --audit-level=high` for production web dependencies prior to image builds and deployment.
- **SSRF & Input Defenses:**
  - Owner-submitted and agent-discovered URLs are validated by `api/app/security.py` (strict `https://` scheme allowlist, rejection of loopback, link-local, RFC 1918 private, and cloud metadata IP ranges, plus strict domain normalization).
  - In Azure, `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` combined with the `deny-internet-outbound` subnet NSG enforces a hard network boundary: external content enters solely through Web IQ over Private Link.
- **Public-Repo Hygiene:**
  - `.gitignore` excludes `.env`, `*.tfvars` (except `infra/terraform.tfvars.example`), `*.tfstate*`, `*.tfplan`, `.npmrc`, `pip.ini`, `.bastion-browser/`, keys/certificates, and local data.
  - `scripts/Test-SecretHygiene.ps1` scans every tracked and stageable file for private keys, npm/storage/SAS/bearer tokens, personal user paths, private RFC 1918 IPs, and real subscription GUID paths (plus optional gitignored `.secret-hygiene.local.json` lab-name blocklists).

---

## 5. Local CI/CD Pipeline (No GitHub Actions)

Because the Sweden Central lab services (ACR, ACA, Foundry, Storage, Foundry IQ) are strictly private behind Private Link, **GitHub-hosted runners cannot reach deployment targets** without punching holes in the zero-trust boundary. All CI validation and CD deployment gates therefore execute locally via PowerShell and Python scripts (verified by local CI to have zero `.github/workflows` files).

### Pipeline Stages

```text
  Stage 1: Hygiene & Static Gates      scripts/Invoke-LocalCI.ps1
    ├── Test-SecretHygiene.ps1         (zero secrets, GUIDs, private IPs, lab names)
    ├── Verify no .github/workflows    (local CI/CD enforcement)
    ├── ruff check + ruff format       (agents/, api/, hosted/, scripts/)
    ├── pytest (stub + local mode)     (agents/tests, api/tests)
    ├── build_hosted_packages.py --check
    ├── pip check + pip-audit          (Python CVE gate)
    └── npm typecheck + vitest + vite build + npm audit --omit=dev --audit-level=high

  Stage 2: Infrastructure Validation   infra/
    ├── terraform fmt -check -recursive
    ├── terraform init -backend=false
    └── terraform validate

  Stage 3: Private Image Build & Push  (over lab connectivity / private ACR)
    ├── docker build -f api/Dockerfile --build-arg PIP_INDEX_URL=... .
    ├── docker build -f web/Dockerfile --build-arg NPM_REGISTRY=... web/
    └── Push immutable sha256 digests to <your-acr-name>.azurecr.io

  Stage 4: Controlled Deployment       scripts/Deploy-OutsideInLab.ps1
    ├── Step=Plan      -> terraform plan -var-file=infra/terraform.tfvars -out=tfplan
    ├── Step=Terraform -> terraform apply tfplan (bootstrap -> immutable digests)
    ├── Provision-FoundryIQ.py         (create/update Blob KS, Web IQ KS, KBs via Entra ID)
    └── Optional: publish Foundry Hosted Agents & set workflow_backend = "hosted"

  Stage 5: Private E2E Verification    (via Bastion + SOCKS5 + Dedicated Browser Profile)
    ├── Verify GET https://<web-fqdn>/health & GET https://<web-fqdn>/api/status
    ├── Trigger workflows & verify Decision-1.1 evaluator gating + Blob persistence
    └── Capture UI screenshots (light/dark, Today's News, Trusted Sites, feedback loop)
```

### Bootstrap vs. Steady-State Deployment Sequence

1. **Bootstrap apply (`api_image = null`, `web_image = null`):** `infra/apps.tf` automatically falls back to `var.placeholder_image` on port `80` while creating the Resource Group, `outside-in-id` UAMI, `outside-in-insights` Foundry project, `outside-in-insights` Blob container (via ARM control plane), least-privilege RBAC assignments, and both Container Apps.
2. **Image publish & steady-state apply:** Build `outside-in-api` and `outside-in-web` using the internal package proxies, push immutable `@sha256:<digest>` references to `<your-acr-name>.azurecr.io`, set `api_image` and `web_image` in gitignored `infra/terraform.tfvars`, and re-apply. `apps.tf` automatically switches target ports to `8000` (API) and `8080` (Web) and activates `/health` HTTP readiness probes.
3. **Foundry IQ & Hosted Agents activation:** Run `scripts/Provision-FoundryIQ.py` over private connectivity to configure `outside-in-blob-ks`, `outside-in-web-iq`, `outside-in-research-kb`, and `outside-in-web-kb`. Once the four Foundry Hosted Agents are published, populate `hosted_agent_identities` and switch `workflow_backend = "hosted"` in `infra/terraform.tfvars`.
