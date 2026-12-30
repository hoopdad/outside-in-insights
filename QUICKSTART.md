# Outside-in Insights — Quickstart Guide

Practical guide to running **Outside-in Insights** locally with **Microsoft Foundry** LLMs, executing the local CI/CD quality gates, and deploying to Azure (**Internal Azure Container Apps**, **Private Link**, **Microsoft Foundry**, **Foundry IQ / Web IQ**, and **Entra ID Managed Identity**).

> **Public Repository Hygiene:** Never commit real Azure subscription IDs, tenant IDs, resource group or resource names, private IPs, usernames, or package-proxy tokens/credentials. Keep all environment-specific values strictly in gitignored local files (`.env`, `infra/terraform.tfvars`, `hosted/azure.yaml`, `~/.npmrc`, `pip.ini`).

---

## Prerequisites

| Tool | Minimum Version | Purpose |
| --- | --- | --- |
| **Python** | 3.12+ (**3.14** recommended) | `outside-in-agents`, FastAPI backend, Foundry Hosted Agents (`python_3_14`), provisioning scripts |
| **Node.js** | 22+ | React/Vite editorial web SPA (`web/`) |
| **PowerShell** | 7.2+ (`pwsh`) | Local CI/CD (`Invoke-LocalCI.ps1`), secret hygiene, and deployment helper scripts |
| **Azure CLI (`az`)** | Latest | Entra ID login (`az login`) for local Foundry execution and Azure deployment |
| **Terraform** | >= 1.9.0 | Infrastructure provisioning (`infra/`, Option 3) |
| **WSL Containers (`wslc.exe`)** | WSL >= 2.9.3 | Local Linux container builds on Windows (**never use or install Docker Desktop**; see [WSL Containers](https://learn.microsoft.com/en-us/windows/wsl/tutorials/wsl-containers#build-and-run-your-own-container-image)). For `linux/amd64` Azure Container Apps builds from ARM64 Windows hosts, use `-ImageBuildMode PrivateVm` or `-ImageBuildMode AcrBuild` (Option 3). |
| **Azure Developer CLI (`azd`)** | >= 1.34.2 + `azure.ai.agents` (`>= 1.0.0-beta.18`) | Packaging and deployment of the 6 dual-protocol Foundry Hosted Agents (`hosted/`, Option 3) |

### Optional Corporate Package Registry Configuration (Never Committed)

If your organization uses internal **npm** or **PyPI** proxies/mirrors, configure them in user or system configuration files **outside** source control (`.npmrc` and `pip.ini` are `.gitignore`d):

- **npm:** user `~/.npmrc` (Windows: `%USERPROFILE%\.npmrc`) with your default or scoped registry. Verify with:
  ```powershell
  npm config get registry
  ```
- **PyPI:** system or user `pip.ini` (Windows: `%APPDATA%\pip\pip.ini` or `%ProgramData%\pip\pip.ini`). Verify active index routing (without printing credentials) with:
  ```powershell
  python -m pip config list
  ```

Never commit registry credentials or embed proxy tokens in repository files or container image layers.

---

## Option 1: Run Locally with Microsoft Foundry

Outside-in Insights requires a real LLM to run—**Microsoft Foundry-hosted models** (`gpt-6.2-sol` for reasoning/authoring and `Microsoft-Decision-1.1` for the Evaluator quality gate, authenticated via **Microsoft Entra ID**) are the recommended setup. API keys are not used.

### 1. Authenticate with Microsoft Entra ID

Sign in with Azure CLI so local agent workflows can acquire Entra ID tokens (`OUTSIDE_IN_AUTH_MODE=local-cli`):

```powershell
az login
```

Ensure your signed-in Entra ID identity has RBAC permissions on your target Microsoft Foundry account (for example, *Cognitive Services OpenAI User* / *Azure AI User* plus Decision model invoke access) and—if using Azure Blob Storage locally—*Storage Blob Data Contributor* on the target container.

### 2. Configure `.env` and Install Dependencies

Copy `.env.example` to gitignored `.env` and populate your Microsoft Foundry endpoints:

```powershell
Copy-Item .env.example .env
```

Edit `.env` with your Microsoft Foundry account and project URLs (and customize model deployment names if yours differ):

```dotenv
# Live Microsoft Foundry execution (default — API fails fast on startup if Foundry endpoints are unset)
OUTSIDE_IN_AGENT_MODE=real
OUTSIDE_IN_AUTH_MODE=local-cli

# Microsoft Foundry endpoints (REQUIRED — Entra ID auth via `az login`)
OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT=https://<your-foundry-account>.openai.azure.com
OUTSIDE_IN_FOUNDRY_SERVICES_ENDPOINT=https://<your-foundry-account>.services.ai.azure.com
OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT=https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>
OUTSIDE_IN_GPT_DEPLOYMENT=gpt-6.2-sol
OUTSIDE_IN_DECISION_DEPLOYMENT=Decision-1.1
OUTSIDE_IN_DECISION_MODEL_NAME=Microsoft-Decision-1.1
OUTSIDE_IN_EMBEDDING_DEPLOYMENT=text-embedding-3-large

# Storage backend: `local` (fast local JSON under .local-data/) or `azure_blob` (shared Azure Storage via Entra ID)
OUTSIDE_IN_STORAGE_MODE=local
OUTSIDE_IN_LOCAL_DATA_DIR=.local-data

# Workflow backend: `local` (in-process MAF calling Foundry) or `hosted` (deployed Foundry Hosted Agents)
OUTSIDE_IN_WORKFLOW_BACKEND=local
```

Key local configuration choices:

- **`OUTSIDE_IN_AGENT_MODE=real`** is the default; `outside-in-api` validates your Microsoft Foundry endpoints during startup and fails fast if required endpoints are missing or still contain `<placeholder>` values.
- **Local vs. Azure Blob storage:** Keep `OUTSIDE_IN_STORAGE_MODE=local` for fast local state under gitignored `.local-data/`, or set `OUTSIDE_IN_STORAGE_MODE=azure_blob` and configure `OUTSIDE_IN_STORAGE_ACCOUNT_URL`, `OUTSIDE_IN_STORAGE_CONTAINER`, and `OUTSIDE_IN_STORAGE_RESOURCE_ID` to share state in Azure Storage via Entra ID RBAC.
- **In-process vs. Hosted Agents:** Keep `OUTSIDE_IN_WORKFLOW_BACKEND=local` to execute the six Microsoft Agent Framework workflows in-process against your Foundry LLMs, or set `OUTSIDE_IN_WORKFLOW_BACKEND=hosted` (requires `OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT`) to invoke your six deployed GA Foundry Hosted Agents.
- **Optional Offline Foundry IQ Research KB:** Populate `OUTSIDE_IN_SEARCH_ENDPOINT` (with `OUTSIDE_IN_FOUNDRY_IQ_BLOB_KS` and `OUTSIDE_IN_FOUNDRY_IQ_RESEARCH_KB` in `.env`) to enable offline Research Author grounding and prior-story linking from your local session. *(Web IQ discovery uses Microsoft Foundry Responses API `web_search` directly with trusted `allowed_domains` from storage—legacy Foundry IQ web knowledge sources are retired.)*

Install Python and frontend dependencies (honoring your local `pip.ini` and `~/.npmrc`):

```powershell
# Python virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e "agents[dev]" -r api/requirements.txt

# Web dependencies
Push-Location web
npm ci
Pop-Location
```

### 3. Start the FastAPI Backend and Vite Frontend

Open **Terminal 1** (API on `http://127.0.0.1:8000`; automatically reads `<repo-root>/.env` and verifies Foundry endpoints on startup):

```powershell
.\.venv\Scripts\Activate.ps1
Set-Location api
uvicorn app.main:app --port 8000
```

Open **Terminal 2** (Vite dev server on `http://localhost:5173`, proxying `/api/*` to `http://127.0.0.1:8000`):

```powershell
Set-Location web
npm run dev
```

### 4. Explore the App at `http://localhost:5173`

- **Today's News** (landing view):
  - Starts with **zero seeded demo articles** (initialization seeds only **Owner Goals**, initial **trusted Web IQ sites**, and the 3 fixed **Crestline Specialty Insurance** persona profiles and simulated M365 workspace fixtures). Trigger **News Scout** followed by **Research Author** (and **Action Agent**) from the Goals & Workflows drawer—or let the 5 **Microsoft Foundry Routines** run on their `*/5 * * * *` UTC schedule in Azure—to author live briefs and role-specific action drafts.
  - Browse live research articles in reverse chronological order with blog-style pagination and a highlighted **Top Story** (ranked by breadth of impact and novelty).
  - Switch each brief across the 4-tab attribution view: **2 Sentences** (summary), **2 Paragraphs** (overview), **2 Pages** (deep dive with cross-article connections), and **References** (grounded source URLs and citations).
  - Click the **`Actions Already Taken (N)`** or **`Generate Actions`** badge on any eligible story (or Weekly Podcast *Trends to Watch* segment) to jump straight to persona drafts grounded in that signal.
  - Check the **3-day unreachable site alert** banner whenever a trusted source fails connectivity checks for three consecutive days (News Scout pauses retries until the owner acts).
  - Click the collapsed feedback icon on any article card—or use the permanently expanded single-turn **"Feedback for Outside-in"** card at the bottom—and press **Enter** to submit feedback. The Feedback Provider validates inclusion against core goals using `gpt-6.2-sol` + `Microsoft-Decision-1.1` and returns a 1-paragraph impact assessment.
- **Actions Already Taken** (proactive HITL action queue & simulated M365 workspaces):
  - Switch across the 3 fixed **Crestline Specialty Insurance** (`crestline-ins.example`) personas—**Elena Vance** (Commercial Account Executive), **Marcus Thorne, FCAS** (Chief Risk & Actuarial Lead), and **Priya Nair, JD** (VP, Regulatory & Compliance Counsel)—and click **Run Persona Review Now** (or wait for the 5-minute `outside-in-action-agent-routine` in Azure) to draft role-specific next steps strictly offline from eligible stories and weekly *Trends to Watch*.
  - Inspect rich inline previews (`.pptx` slide carousel, `.docx` structured proposal/memo, `.ics` calendar invite, `.eml` Outlook draft, Teams card, and sandboxed SharePoint advisory page) and download the real offline-generated artifacts (`GET /api/actions/{id}/artifact` — `.pptx`, `.docx`, `.ics`, `.eml` with companion attachment, `.md`, `.html`).
  - Inline-edit any draft to atomically regenerate its binary artifact, then click **Approve & Send / Book / Post / Publish** to watch it commit live into the persona's simulated **Outlook Mail**, **Teams Chat**, **Outlook Calendar**, or **SharePoint** workspace (use **Reset Demo Workspace** anytime to restore the seeded baseline).
- **Trusted Sites**:
  - Review active domains configured in **Web IQ** (`allowed_domains`) alongside candidate domains discovered by **Trusted Source Scout** (screened for goal relevance, AI-slop risk, and paraphrased plagiarism via **Microsoft Decision 1.1** `assess_candidate_quality_with_decision` backed by a deterministic 5-gram verbatim overlap floor).
  - Use **Include / Exclude** to approve or reject domains (approvals immediately update the trusted `allowed_domains` list passed to News Scout's Foundry `web_search` sweeps) and submit per-site or ad-hoc feedback.
- **Goals, Addendums & Workflows Drawer** (header button):
  - Edit owner goals and preferred language, inspect active per-agent feedback addendum rules persisted in storage, and trigger any of the six MAF workflows (`news_scout`, `trusted_site_scout`, `research_author`, `podcast_producer`, `action_agent`, `feedback_provider`) on demand.
  - Use the header accessibility controls to toggle **Light / Dark / High-Contrast**, text size (**Standard / Large / X-Large**), and **Reduced Motion**.

---

## Option 2: Run Local CI/CD Checks (No GitHub Actions)

All CI validation runs locally with zero `.github/workflows` files:

```powershell
pwsh -NoProfile -File .\scripts\Invoke-LocalCI.ps1
```

Optional skip flags for faster inner-loop iterations: `-SkipWeb`, `-SkipPython`, `-SkipTerraform`, `-SkipAudit`.

> **Note on Automated Unit Tests:** The `pytest` unit test suite (`agents/tests` and `api/tests`) uses isolated deterministic mock fixtures so CI checks run quickly and reproducibly without consuming Microsoft Foundry inference quota. Those fixtures exist strictly for automated unit testing—not as a way to run the application.

| Gate | Command / Script | What It Validates |
| --- | --- | --- |
| **Secret & Public-Repo Hygiene** | `scripts/Test-SecretHygiene.ps1` | Zero private keys, tokens, SAS/storage keys, personal user paths, private RFC 1918 IPs, real subscription GUID paths, or local blocklist matches |
| **No GitHub Actions** | `.github/workflows` check | Enforces local-only CI/CD policy |
| **Python Lint & Format** | `ruff check` + `ruff format --check` | Style and lint across `agents/`, `api/`, `hosted/`, and `scripts/` |
| **Python Unit & API Tests** | `pytest` (`agents/tests`, `api/tests`) | All 6 MAF workflows (including Action Agent offline validator & `.pptx`/`.docx`/`.ics`/`.eml` artifact builders), `Decision-1.1` evaluator & candidate quality vetting, Web IQ/crawler logic, SSRF guards, and FastAPI routes using isolated deterministic mock fixtures |
| **Hosted Package Integrity** | `python hosted/build_hosted_packages.py --check` | Template hygiene (`azure.yaml.template`), all 6 workflow entrypoints, and SHA256 `manifest.json` integrity |
| **Python Dependency & CVE Check** | `pip check` + `pip-audit` | Dependency resolution consistency and known Python CVEs |
| **Web TypeScript Check** | `npm run typecheck` (`tsc --noEmit`) | Strict TypeScript compilation |
| **Web Unit Tests** | `npm test -- --run` (Vitest) | Component, view, and accessibility unit tests |
| **Web Production Build** | `npm run build` (`tsc --noEmit && vite build`) | Production SPA bundle compilation |
| **Web Production CVE Audit** | `npm audit --omit=dev --audit-level=high` | Zero high/critical production npm CVEs (retries registry rate limits) |
| **Terraform Format & Validate** | `terraform fmt -check -recursive`, `init -backend=false`, `validate` | HCL formatting and module validity under `infra/` |

---

## Option 3: Deploy to Azure — Internal Azure Container Apps & Private Link

This deployment is enterprise-portable across **any Azure region and Virtual Network**, keeping shared PaaS services behind Private Link (`publicNetworkAccess = Disabled`), **100% Entra ID Managed Identity RBAC**, and **zero Public IPs**.

### Step 1 — Create Gitignored `infra/terraform.tfvars`

```powershell
Copy-Item infra/terraform.tfvars.example infra/terraform.tfvars
```

Edit `infra/terraform.tfvars` locally, set `location` to your target Azure region, and replace every `<placeholder>` with your environment's existing shared resources:

- `subscription_id` = `<subscription-id>` and `location` = `<your-azure-region>`
- Existing **Microsoft Foundry** account (`<your-foundry-account>`) with model deployments `gpt-6.2-sol`, `Decision-1.1` (`Microsoft-Decision-1.1`), and `text-embedding-3-large`
- Existing **Azure Storage Account** (`<your-storage-account>`), **Foundry IQ / Azure AI Search** (`<your-search-service>` + `search_managed_identity_principal_id`), **Key Vault** (`<your-key-vault>`), **Azure Container Registry** (`<your-acr-name>`), and **Internal Azure Container Apps Environment** (`<your-aca-environment>`)
- Keep `api_image = null`, `web_image = null`, `workflow_backend = "local"`, `allow_direct_internet = false`, and `enable_public_swa_reference = false` for the initial bootstrap apply.

### Step 2 — Bootstrap Infrastructure (Zero Public IPs)

Authenticate with Azure CLI (`az login`) and apply the parameterized Terraform configuration:

```powershell
pwsh -NoProfile -File .\scripts\Deploy-OutsideInLab.ps1 -Step All
```

This reuses your existing shared services and Private Endpoints (creating **zero Public IPs** and **zero new Private DNS zones**) and provisions the workload resource group, `outside-in-id` (API) and `outside-in-web-id` (web) user-assigned managed identities, `outside-in-insights` Foundry project, `outside-in-insights` Blob container (via ARM control plane), least-privilege Entra ID RBAC (including custom role `outside-in-decision-model-invoke`), and bootstrap Container Apps (`outside-in-api`, `outside-in-web`).

Record the Terraform outputs (`web_fqdn`, `foundry_project_endpoint`, `aca_environment_static_ip`).

### Step 3 — Build & Push Container Images to ACR

For repeat deployments from clean, reviewed `main`, use the end-to-end PowerShell script:

```powershell
pwsh -NoProfile -File .\scripts\Start-OutsideInDeploy.ps1
```

> **Container Runtime Policy (Windows):** **Never use or install Docker Desktop.** Use **WSL Containers (`wslc.exe`)**, built directly into WSL **>= 2.9.3** (`wsl --update`, verify with `wsl --version` and `wslc version`), for local Windows Linux-container workflows ([Microsoft Learn](https://learn.microsoft.com/en-us/windows/wsl/tutorials/wsl-containers#build-and-run-your-own-container-image)). Because `wslc build` targets the host WSL architecture and currently has no `--platform` cross-architecture flag, build `linux/amd64` Azure Container Apps images from ARM64 Windows workstations via `-ImageBuildMode PrivateVm` (native x86_64 Linux Command VM) or `-ImageBuildMode AcrBuild` (`az acr build`), or run `-ImageBuildMode LocalWslc` on an x86_64 Windows host.

The script defaults to `-ImageBuildMode LocalWslc` (unless overridden by gitignored `.local-data\deploy.private.json`), verifies `wslc version` / `wslc info` (WSL >= 2.9.3) and host architecture match before staging or building, and fails fast if `-ImageBuildMode LocalDocker` (Docker Desktop) is requested or if `LocalWslc` is invoked on an ARM64 Windows host for a `linux/amd64` target. It never silently falls back to cloud builds. `-DryRun` previews preflight without mutating state. For an explicitly configured ACR Tasks build environment, select `-ImageBuildMode AcrBuild` instead.
The script pins immutable image digests, applies Terraform, and saves release evidence
under gitignored `.local-data\releases\`.
After apply, it waits up to 300 seconds per app for Azure's latest revision to
become ready (`-RevisionReadyTimeoutSeconds` overrides the timeout), then checks
the exact deployed digests, Foundry Routines schedules, and Entra enforcement. A readiness
timeout fails verification without repeating the deployment.

For the existing private lab (and recommended on ARM64 Windows laptops), `PrivateVm` builds natively on the existing AMD64
command VM, avoiding ARM64 cross-arch limitations and desktop access to private ACR.
`scripts\Invoke-OutsideInPrivateTransport.ps1` reuses the lab-owned Bastion/SSH
configuration and Windows Job-based process cleanup. It transfers only a
SHA256-verified `git archive HEAD`, uses the VM's existing managed identity for
ACR push, and verifies private HTTPS after Terraform. No network exposure,
local Docker Desktop installation, credential forwarding, or new role assignments are needed.

The kickoff automatically reads gitignored `.local-data\deploy.private.json`
(or `-PrivateRegistryConfigFile`). Its fields are `ImageBuildMode` (`"PrivateVm"`),
`AzureConfigDir`, `LabRepositoryRoot`, `ProcessOwnerModule` (the existing
`BastionBrowser.psm1`), `IdentityFile`, `KnownHostsFile`, `TunnelPort`, and
`SocksPort`. Set `StartCommandVm` to `true` to opt into starting that existing VM
when deallocated. Existing strict SSH host trust is required. Package sources
still come from the desktop's configured pip/npm proxies; no public-registry
fallback is used. Keep this environment-specific configuration out of Git.

Build `outside-in/api` (from the repository root) and `outside-in/web` (from `web/`). Both Dockerfiles support optional corporate package registries via build arguments (`PIP_INDEX_URL`, `NPM_REGISTRY`) without committing credentials or persisting tokens in image layers. On an **x86_64 Windows host** with WSL >= 2.9.3, use `wslc` directly (from an ARM64 Windows host, use `-ImageBuildMode PrivateVm` or `az acr build` so images target `linux/amd64`; when your ACR has `publicNetworkAccess = Disabled`, run the build/push from a VNet-connected x86_64 build host or private CI runner):

```powershell
# Set $env:PIP_INDEX_URL to your corporate PyPI proxy (from pip.ini) or https://pypi.org/simple
# Optionally set $env:NPM_REGISTRY to your corporate npm registry (from ~/.npmrc)
# Run on an x86_64 Windows host (WSL >= 2.9.3); never install or use Docker Desktop
wslc build -f api/Dockerfile `
  --build-arg "PIP_INDEX_URL=$($env:PIP_INDEX_URL ?? 'https://pypi.org/simple')" `
  --build-arg "APP_VERSION=0.1.0" `
  -t "<your-acr-name>.azurecr.io/outside-in/api:0.1.0" .

wslc build -f web/Dockerfile `
  --build-arg "NPM_REGISTRY=$($env:NPM_REGISTRY ?? '')" `
  --build-arg "APP_VERSION=0.1.0" `
  -t "<your-acr-name>.azurecr.io/outside-in/web:0.1.0" web/

$acrToken = az acr login --name <your-acr-name> --expose-token --query accessToken -o tsv
$acrToken | wslc login <your-acr-name>.azurecr.io --username 00000000-0000-0000-0000-000000000000 --password-stdin
$acrToken = $null
wslc push <your-acr-name>.azurecr.io/outside-in/api:0.1.0
wslc push <your-acr-name>.azurecr.io/outside-in/web:0.1.0
```

> **Air-gapped / Restricted Build Hosts:** If your VNet build host cannot reach your corporate package proxy directly, pre-download Linux wheels via your local `pip.ini` and build `web/dist` via your local `~/.npmrc`, transfer the build artifacts securely to the build host, and assemble the container images offline.

Retrieve each image's immutable digest (`az acr repository show --name <your-acr-name> --image outside-in/api:0.1.0 --query digest -o tsv`), pin both references in `infra/terraform.tfvars`:

```hcl
api_image = "<your-acr-name>.azurecr.io/outside-in/api@sha256:<api-digest>"
web_image = "<your-acr-name>.azurecr.io/outside-in/web@sha256:<web-digest>"
```

Re-apply Terraform to switch both Container Apps from the bootstrap placeholder (port `80`) to the hardened non-root containers (API `:8000`, Web `:8080`) with `/health` readiness probes enabled:

```powershell
pwsh -NoProfile -File .\scripts\Deploy-OutsideInLab.ps1 -Step Terraform
```

### Step 4 — Provision Offline Foundry IQ Research Knowledge Source & Base

Run the idempotent Entra ID provisioner (`AzureCliCredential` by default, or `--auth-mode managed-identity` on an Azure host). If your AI Search service is behind a Private Endpoint and you are running from outside the VNet, include the optional `--proxy` flag (HTTP or SOCKS5 proxy URL); omit `--proxy` when running directly from a VNet-connected host:

```powershell
python scripts/Provision-FoundryIQ.py `
  --search-endpoint "https://<your-search-service>.search.windows.net" `
  --storage-resource-id "/subscriptions/<subscription-id>/resourceGroups/<your-storage-rg>/providers/Microsoft.Storage/storageAccounts/<your-storage-account>" `
  --storage-container "outside-in-insights" `
  --openai-endpoint "https://<your-foundry-account>.openai.azure.com" `
  --embedding-deployment "text-embedding-3-large" `
  --kb-model-deployment "gpt-4.1" `
  --proxy "socks5h://127.0.0.1:<port>"   # Optional: omit when running directly inside the VNet
```

This creates or updates:

- **`outside-in-blob-ks`** (`kind: "azureBlob"`) + **`outside-in-research-kb`** (`outputMode: "extractiveData"`) exclusively for the strictly offline Research Author. *(Legacy Foundry IQ `web` knowledge source/base `outside-in-web-iq` / `outside-in-web-kb` are retired in favor of direct Foundry Responses API `web_search` over Private Link.)*

> **Important Knowledge Base Setting:** Assign a sufficient-capacity KB planning model such as `gpt-4.1` (`--kb-model-deployment gpt-4.1`) to avoid query-planning throttling.

### Step 5 — Deploy the 6 Dual-Protocol Foundry Hosted Agents & Provision 5 Microsoft Foundry Routines

Scheduled automation runs natively in **Microsoft Foundry Routines** (`scripts/Provision-FoundryRoutines.py`, sole scheduler with zero ACA Jobs), invoking the six GA dual-protocol **Foundry Hosted Agents** (`python_3_14`, supporting both `responses` `2.0.0` for Foundry Routines and `invocations` `2.0.0` for synchronous API dispatch—Microsoft's recommended Hosted Agent path following the Dec 1, 2026 retirement of visual Workflow Agents) via `invoke_agent_responses_api` in non-blocking **Responses background mode**. Background mode immediately acknowledges the routine dispatch and executes the workflow asynchronously so 30–370s active runs never hit Foundry Routines' 30-second downstream HTTP timeout.

1. Stage all six deterministic source bundles and SHA256 manifests under `hosted/dist/`:
   ```powershell
   python hosted/build_hosted_packages.py
   ```
2. Render `hosted/azure.yaml.template` into gitignored `hosted/azure.yaml` with your `FOUNDRY_PROJECT_NAME`, `FOUNDRY_PROJECT_ENDPOINT`, and shared Azure service endpoints.
3. Deploy via `azd` (with the `azure.ai.agents` extension installed) over VNet/Private Link connectivity:
   ```powershell
   Push-Location hosted
   azd deploy
   Pop-Location
   ```
4. Add the six Hosted Agent managed identity principal IDs to `hosted_agent_identities` and set `workflow_backend = "hosted"` in `infra/terraform.tfvars`, then re-apply:
   ```powershell
   pwsh -NoProfile -File .\scripts\Deploy-OutsideInLab.ps1 -Step Terraform
   ```
5. Provision and verify the five **Microsoft Foundry Routines** (`api-version=v1`, Entra ID auth; omit `--socks-proxy` when running inside the VNet):
   ```powershell
   python scripts/Provision-FoundryRoutines.py `
     --project-endpoint "https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>" `
     --mode apply `
     --socks-proxy "socks5h://127.0.0.1:<port>"   # Optional: omit when running directly inside the VNet

   python scripts/Provision-FoundryRoutines.py `
     --project-endpoint "https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>" `
     --mode verify `
     --socks-proxy "socks5h://127.0.0.1:<port>"
   ```
   This configures the sole scheduled triggers (`*/5 * * * *` is Foundry Routines' 5-minute platform minimum interval):
   - **News Scout** (`outside-in-news-scout-routine`): `*/5 * * * *` UTC (max 1 due goal facet/run, 24h facet cooldown, clean idle no-op)
   - **Research Author** (`outside-in-research-author-routine`): `*/5 * * * *` UTC (strictly offline clustering of 1 sweep or drafting max 1 development/run, clean idle no-op)
   - **Trusted Source Scout** (`outside-in-trusted-site-scout-routine`): `*/5 * * * *` UTC (max 1 candidate domain/run with Decision-1.1 quality vetting, 24h cooldown, clean idle no-op)
   - **Podcast Producer** (`outside-in-podcast-producer-routine`): `0 8 * * 0` UTC (weekly Sundays at 08:00 UTC)
   - **Action Agent** (`outside-in-action-agent-routine`): `*/5 * * * *` UTC (strictly offline Blob-Storage-only persona review & real artifact generation for max 1 due `(persona_id, source)` pair/run, round-robin across 3 Crestline Specialty Insurance personas, clean idle no-op)
   - *(**Feedback Provider** runs strictly event-driven on owner UI submissions—never a scheduled Routine.)*

### Step 6 — Configure Private Network Access & Verify the App

Because `outside-in-web` reverse-proxies `/api/*` same-origin to the internal-only `outside-in-api`, only **one** private FQDN (`<web-fqdn>`, from `terraform output -raw web_fqdn`) needs DNS resolution.

1. Configure your organization's DNS forwarder or VPN DNS server to forward `<web-fqdn>` (or your Internal ACA Environment domain suffix) to your Azure DNS Private Resolver, or access the application from a VNet-connected jump host, corporate VPN, or Azure Bastion.
2. Verify live health and configuration from your private network at `https://<web-fqdn>/health` and `https://<web-fqdn>/api/status`, then open `https://<web-fqdn>/` in your browser.
3. Open **Actions Already Taken** (`https://<web-fqdn>/`) to review offline-generated persona drafts, preview or download real `.pptx`/`.docx`/`.ics`/`.eml`/Teams/SharePoint artifacts (`GET /api/actions/{id}/artifact`), and approve a draft to verify live commits into the simulated M365 workspace.

---

## Troubleshooting & Azure Policy Notes

For full architectural rationale, Private Link diagrams, and Entra ID RBAC matrices, see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

- **Internal Azure Container Apps & Azure Policy (Zero Public IPs):** Deploying `outside-in-web` inside an Internal Azure Container Apps Environment exposes HTTPS strictly on the VNet's private static IP—requiring **zero Public IPs** and avoiding public-endpoint Azure Policy exemptions. Containers run with `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` inside private subnets and retrieve trusted web sources exclusively through Web IQ over Private Link. Keep `enable_public_swa_reference = false` unless explicitly evaluating the optional Static Web App reference configuration documented in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
- **Common Operational Checks:**
  - *Local API fails fast on startup:* Verify `.env` sets `OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT` and `OUTSIDE_IN_FOUNDRY_SERVICES_ENDPOINT` (with no `<placeholder>` values), confirm `OUTSIDE_IN_AGENT_MODE=real`, and ensure `az login` succeeded.
  - *RBAC propagation:* Wait 1–2 minutes after the first Terraform apply before running `Provision-FoundryIQ.py` or live workflows so Entra ID role assignments take effect.
  - *Container build fails on `PIP_INDEX_URL`:* `api/Dockerfile` intentionally fails fast when `PIP_INDEX_URL` is unset so builds explicitly use your intended PyPI index; pass `--build-arg PIP_INDEX_URL="<your-index-url>"`.
  - *`npm audit` returns `429`:* `Invoke-LocalCI.ps1` automatically retries registry rate limits; rerun once quota resets.
  - *Web UI shows unreachable/502 right after deploy:* Confirm the `outside-in-api` readiness probe passes (`/health`) and that `API_UPSTREAM` on `outside-in-web` is the API's internal FQDN with port `443`.
  - *`/api/*` returns 503 "could not authenticate to the API":* `outside-in-web` could not get its managed-identity token. Check its log for `API token request failed`, and confirm the `entra_api_auth_client_id` app registration has a service principal.
  - *`/api/*` returns 401 or 403 after sign-in:* `outside-in-api` rejected the web app's token. Confirm its allowed identity matches the Terraform output `web_identity_client_id`.

