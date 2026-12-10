# Outside-in Insights — Quickstart Guide

Practical guide to running **Outside-in Insights** locally in deterministic stub mode, executing the local CI/CD quality gates, and deploying into a private zero-trust Azure lab (**Sweden Central**, **Internal Azure Container Apps**, **Microsoft Foundry**, **Foundry IQ / Web IQ**, and **Entra ID Managed Identity**).

> **Public Repository Hygiene:** Never commit real Azure subscription IDs, tenant IDs, resource group or resource names, private IPs, usernames, or package-proxy tokens/credentials. All real values belong exclusively in gitignored local files (`.env`, `infra/terraform.tfvars`, `hosted/azure.yaml`, `~/.npmrc`, `pip.ini`).

---

## Prerequisites

| Tool | Minimum Version | Purpose |
| --- | --- | --- |
| **Python** | 3.12+ (**3.14** recommended) | `outside-in-agents`, FastAPI backend, Foundry Hosted Agents (`python_3_14`), provisioning scripts |
| **Node.js** | 22+ | React/Vite editorial web SPA (`web/`) |
| **PowerShell** | 7.2+ (`pwsh`) | Local CI/CD (`Invoke-LocalCI.ps1`), secret hygiene, and lab deployment scripts |
| **Terraform** | >= 1.9.0 | Infrastructure provisioning (`infra/`) |
| **Azure CLI (`az`)** | Latest + `bastion` extension | Entra ID login (`az login`) and Bastion native tunneling (`az extension add --name bastion`) |
| **Azure Developer CLI (`azd`)** | >= 1.34.2 + `azure.ai.agents` (`>= 1.0.0-beta.18`) | Optional packaging and deployment of the 4 Foundry Hosted Agents (`hosted/`) |

### Internal Package Proxy Configuration (Never Committed)

Configure your corporate/internal **npm** and **PyPI** proxies in user/system configuration files **outside** source control (`.npmrc` and `pip.ini` are `.gitignore`d):

- **npm:** user `~/.npmrc` (Windows: `%USERPROFILE%\.npmrc`) with your scoped/default internal registry. Verify with:
  ```powershell
  npm config get registry
  ```
- **PyPI:** system or user `pip.ini` (Windows: `%APPDATA%\pip\pip.ini` or `%ProgramData%\pip\pip.ini`). Verify active index routing (without printing credentials) with:
  ```powershell
  python -m pip config list
  ```

Never bypass your configured internal proxy with public registries, and never embed proxy tokens in repo files or container layers.

---

## Option 1: Run Locally in 2 Minutes (Offline Stub Mode)

Stub mode runs all five agents (`News Scout`, `Trusted Source Scout`, `Research Author`, `Feedback Provider`, and `Decision-1.1` Evaluator) deterministically with local JSON storage under `.local-data/` — **no Azure credentials or external network calls required**.

### 1. Configure `.env` and Install Dependencies

```powershell
Copy-Item .env.example .env

# Python virtual environment (uses configured pip.ini proxy)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e "agents[dev]" -r api/requirements.txt

# Web dependencies (uses configured ~/.npmrc proxy)
Push-Location web
npm ci
Pop-Location
```

`.env.example` already defaults to offline local execution:

```dotenv
OUTSIDE_IN_AGENT_MODE=stub
OUTSIDE_IN_STORAGE_MODE=local
OUTSIDE_IN_WORKFLOW_BACKEND=local
OUTSIDE_IN_LOCAL_DATA_DIR=.local-data
```

### 2. Start the FastAPI Backend and Vite Frontend

Open **Terminal 1** (API on `http://127.0.0.1:8000`):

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

### 3. Explore the App at `http://localhost:5173`

- **Today's News** (landing view):
  - Browse research articles in reverse chronological order with blog-style pagination and a highlighted **Top Story** (ranked by breadth of impact and novelty).
  - Switch each brief across **2 Sentences** (summary), **2 Paragraphs** (overview), and **2 Pages** (deep dive with cross-article connections).
  - Check the **3-day unreachable site alert** banner whenever a trusted source fails connectivity checks for three consecutive days (News Scout pauses retries until the owner acts).
  - Click the collapsed feedback icon on any article card—or use the permanently expanded single-turn **"Feedback for Outside-in"** card at the bottom—and press **Enter** to submit feedback. The Feedback Provider validates inclusion against core goals and returns a 1-paragraph impact assessment.
- **Trusted Sites**:
  - Review active domains configured in **Web IQ** alongside candidate domains discovered by **Trusted Source Scout** (screened for goal relevance, AI-slop, and plagiarism).
  - Use **Include / Exclude** to approve or reject domains (inclusions sync into Web IQ) and submit per-site or ad-hoc feedback.
- **Goals, Addendums & Workflows Drawer** (header button):
  - Edit owner goals and preferred language, inspect active per-agent feedback addendum rules persisted in storage, and trigger any of the four MAF workflows on demand.
  - Use the header accessibility controls to toggle **Light / Dark / High-Contrast**, text size (**Standard / Large / X-Large**), and **Reduced Motion**.

---

## Option 2: Run Local CI/CD Checks (No GitHub Actions)

Because lab resources live behind Private Link, all CI validation runs locally with zero `.github/workflows` files:

```powershell
pwsh -NoProfile -File .\scripts\Invoke-LocalCI.ps1
```

Optional skip flags for faster inner-loop iterations: `-SkipWeb`, `-SkipPython`, `-SkipTerraform`, `-SkipAudit`.

| Gate | Command / Script | What It Validates |
| --- | --- | --- |
| **Secret & Public-Repo Hygiene** | `scripts/Test-SecretHygiene.ps1` | Zero private keys, tokens, SAS/storage keys, personal user paths, private RFC 1918 IPs, real subscription GUID paths, or local blocklist matches |
| **No GitHub Actions** | `.github/workflows` check | Enforces local-only CI/CD policy |
| **Python Lint & Format** | `ruff check` + `ruff format --check` | Style and lint across `agents/`, `api/`, `hosted/`, and `scripts/` |
| **Python Unit & API Tests** | `pytest` (`agents/tests`, `api/tests`) | All 4 MAF workflows, `Decision-1.1` evaluator loop, Web IQ/crawler logic, SSRF guards, and FastAPI routes in stub/local mode |
| **Hosted Package Integrity** | `python hosted/build_hosted_packages.py --check` | Template hygiene (`azure.yaml.template`), workflow entrypoints, and SHA256 `manifest.json` integrity |
| **Python Dependency & CVE Check** | `pip check` + `pip-audit` | Dependency resolution consistency and known Python CVEs |
| **Web TypeScript Check** | `npm run typecheck` (`tsc --noEmit`) | Strict TypeScript compilation |
| **Web Unit Tests** | `npm test -- --run` (Vitest) | Component, view, and accessibility unit tests |
| **Web Production Build** | `npm run build` (`tsc --noEmit && vite build`) | Production SPA bundle compilation |
| **Web Production CVE Audit** | `npm audit --omit=dev --audit-level=high` | Zero high/critical production npm CVEs (retries proxy `429` limits) |
| **Terraform Format & Validate** | `terraform fmt -check -recursive`, `init -backend=false`, `validate` | HCL formatting and module validity under `infra/` |

---

## Option 3: Deploy into a Private Azure Lab (Sweden Central / Internal ACA)

All shared lab PaaS services run with `publicNetworkAccess = Disabled`, **100% Entra ID Managed Identity RBAC**, and **zero Public IPs**.

### Step 1 — Create Gitignored `infra/terraform.tfvars`

```powershell
Copy-Item infra/terraform.tfvars.example infra/terraform.tfvars
```

Edit `infra/terraform.tfvars` locally and replace every `<placeholder>` with your Sweden Central lab's existing shared resources:

- `subscription_id` = `<subscription-id>`
- Existing **Microsoft Foundry** account (`<your-foundry-account>`) with model deployments `gpt-6.2-sol`, `Decision-1.1` (`Microsoft-Decision-1.1`), and `text-embedding-3-large`
- Existing **Storage Account** (`<your-storage-account>`), **Foundry IQ / Azure AI Search** (`<your-search-service>` + `search_managed_identity_principal_id`), **Key Vault** (`<your-key-vault>`), **ACR** (`<your-acr-name>`), and **Internal ACA Environment** (`<your-aca-environment>` on `<your-aca-domain>.swedencentral.azurecontainerapps.io`)
- Keep `api_image = null`, `web_image = null`, `workflow_backend = "local"`, `allow_direct_internet = false`, and `enable_public_swa_reference = false` for the initial bootstrap apply.

### Step 2 — Bootstrap Infrastructure (Zero Public IPs)

Authenticate with Azure CLI (`az login`) and run:

```powershell
pwsh -NoProfile -File .\scripts\Deploy-OutsideInLab.ps1 -Step All
```

This reuses all existing shared services and Private Endpoints (creating **zero Public IPs** and **zero new Private DNS zones**), provisions the workload resource group, `outside-in-id` user-assigned managed identity, `outside-in-insights` Foundry project, `outside-in-insights` Blob container (via ARM control plane), least-privilege Entra ID RBAC (including custom role `outside-in-decision-model-invoke`), and bootstrap Container Apps (`outside-in-api`, `outside-in-web`).

Note the Terraform outputs (`web_fqdn`, `foundry_project_endpoint`, `aca_environment_static_ip`).

### Step 3 — Build & Push Container Images to Private ACR via Lab Command VM

Because the ACR has `publicNetworkAccess = Disabled`, build and push `outside-in/api` and `outside-in/web` from the private lab command VM reached over **Azure Bastion SSH**, using your internal package proxies (never committing proxy URLs/tokens or embedding them in final layers):

```bash
# Option A: Build with internal package proxy build args (run from repo root)
docker build -f api/Dockerfile \
  --build-arg PIP_INDEX_URL="$PIP_INDEX_URL" \
  --build-arg APP_VERSION="0.1.0" \
  -t <your-acr-name>.azurecr.io/outside-in/api:0.1.0 .

docker build -f web/Dockerfile \
  --build-arg NPM_REGISTRY="$NPM_REGISTRY" \
  --build-arg APP_VERSION="0.1.0" \
  -t <your-acr-name>.azurecr.io/outside-in/web:0.1.0 web/

# Option B (when the command VM cannot reach the corporate proxy directly):
# Pre-download Linux wheels via your local pip.ini proxy into a staging wheelhouse
# and pre-build web/dist via your local ~/.npmrc proxy, transfer the stage archive
# over Bastion SSH, and build offline on the command VM.

az acr login --name <your-acr-name>
docker push <your-acr-name>.azurecr.io/outside-in/api:0.1.0
docker push <your-acr-name>.azurecr.io/outside-in/web:0.1.0
```

Retrieve each image's immutable digest (`az acr repository show --name <your-acr-name> --image outside-in/api:0.1.0 --query digest -o tsv`), pin both references in `infra/terraform.tfvars`:

```hcl
api_image = "<your-acr-name>.azurecr.io/outside-in/api@sha256:<api-digest>"
web_image = "<your-acr-name>.azurecr.io/outside-in/web@sha256:<web-digest>"
```

Re-apply Terraform to switch both apps from the bootstrap placeholder (port `80`) to the hardened non-root containers (API `:8000`, Web `:8080`) with `/health` readiness probes enabled:

```powershell
pwsh -NoProfile -File .\scripts\Deploy-OutsideInLab.ps1 -Step Terraform
```

### Step 4 — Provision Foundry IQ & Web IQ Knowledge Sources and Bases

Open a Bastion SSH SOCKS5 tunnel (`127.0.0.1:<port>`) to the lab VNet and run the idempotent provisioner (uses Entra ID via `AzureCliCredential`):

```powershell
python scripts/Provision-FoundryIQ.py `
  --search-endpoint "https://<your-search-service>.search.windows.net" `
  --storage-resource-id "/subscriptions/<subscription-id>/resourceGroups/<your-storage-rg>/providers/Microsoft.Storage/storageAccounts/<your-storage-account>" `
  --storage-container "outside-in-insights" `
  --openai-endpoint "https://<your-foundry-account>.openai.azure.com" `
  --embedding-deployment "text-embedding-3-large" `
  --kb-model-deployment "gpt-4.1" `
  --proxy "socks5h://127.0.0.1:<port>"
```

This creates/updates:
- **`outside-in-blob-ks`** (`kind: "azureBlob"`) + **`outside-in-research-kb`** (`outputMode: "extractiveData"`) for the offline Research Author.
- **`outside-in-web-iq`** (`kind: "web"`) + **`outside-in-web-kb`** (`outputMode: "answerSynthesis"`) for News Scout and Trusted Source Scout over Private Link.

> **Important KB Settings:**
> 1. Web IQ knowledge bases (`kind: "web"`) require `outputMode: "answerSynthesis"` (configured automatically by `Provision-FoundryIQ.py`).
> 2. Assign a sufficient-capacity KB planning model such as `gpt-4.1` (`--kb-model-deployment gpt-4.1`) to avoid query-planning throttling.

### Step 5 — Package & Deploy the 4 Foundry Hosted Agents (Optional)

By default `outside-in-api` runs the four MAF workflows in-process (`workflow_backend = "local"`). To run them as standalone **Foundry Hosted Agents** (`python_3_14`, protocol `invocations` `2.0.0`):

1. Stage all four deterministic source bundles and SHA256 manifests under `hosted/dist/`:
   ```powershell
   python hosted/build_hosted_packages.py
   ```
2. Render `hosted/azure.yaml.template` into gitignored `hosted/azure.yaml` with your `FOUNDRY_PROJECT_NAME`, `FOUNDRY_PROJECT_ENDPOINT`, and shared private service endpoints.
3. Deploy via `azd` (with the `azure.ai.agents` extension installed) over private VNet connectivity:
   ```powershell
   Push-Location hosted
   azd deploy
   Pop-Location
   ```
4. Add the four Hosted Agent managed identity principal IDs to `hosted_agent_identities` and set `workflow_backend = "hosted"` in `infra/terraform.tfvars`, then re-apply:
   ```powershell
   pwsh -NoProfile -File .\scripts\Deploy-OutsideInLab.ps1 -Step Terraform
   ```

### Step 6 — Update VPN DNS Relay & Open the Private App

Because `outside-in-web` reverse-proxies `/api/*` same-origin to the internal-only `outside-in-api`, only **one** FQDN (`<web-fqdn>`, from `terraform output -raw web_fqdn`) needs DNS resolution.

1. On the lab VPN router (`dnsmasq`), add scoped forwarding while keeping `stop-dns-rebind` enabled globally:
   ```conf
   server=/<web-fqdn>/<hub-dns-resolver-ip>
   rebind-domain-ok=/<web-fqdn>/
   ```
   *(Skip if your router already forwards the shared `<your-aca-domain>.swedencentral.azurecontainerapps.io` suffix to `<hub-dns-resolver-ip>` with a matching scoped `rebind-domain-ok`.)*
2. Launch the isolated lab browser (zero Windows system proxy mutation; Global Secure Access remains untouched):
   ```powershell
   Start-LabBrowser.ps1 -Mode Start -Apps OutsideIn -UseCopilotProfile
   ```
3. Verify live health and configuration at `https://<web-fqdn>/health` and `https://<web-fqdn>/api/status`.

---

## Troubleshooting & Security Policy Notes

For full architectural rationale, Private Link diagrams, and RBAC matrices, see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

- **Why Internal ACA Avoids Public IP Policy Warnings (ADR-001):** `outside-in-web` exposes VNet-only HTTPS on the shared Internal ACA Environment's private static IP in `swedencentral`—requiring **zero Public IPs**, **zero new Private DNS zones**, and **zero Azure Policy exceptions**. Containers run with `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` inside a `deny-internet-outbound` subnet and retrieve trusted web sources exclusively through Web IQ over Private Link.
- **If an Optional Public Static Web App / Public IP Variant Is Ever Used (`infra/optional_swa.tf`, disabled by default):**
  - `SecurityControl = Ignore` is only a **temporary 14-day relaxation** automatically removed by MCAPS governance automation—not a permanent exemption.
  - Any Azure Public IP provisioned under SFI-NS2.1 policy requires the immutable creation-time IP tag `FirstPartyUsage = "/Unprivileged"` (`public_ip_first_party_tag` in `infra/variables.tf`).
- **Common Operational Checks:**
  - *RBAC propagation:* Wait 1–2 minutes after the first Terraform apply before running `Provision-FoundryIQ.py` or live workflows so Entra ID role assignments take effect.
  - *Docker build fails on `PIP_INDEX_URL`:* `api/Dockerfile` intentionally fails fast if `PIP_INDEX_URL` is unset to prevent falling back to public PyPI.
  - *`npm audit` returns `429`:* `Invoke-LocalCI.ps1` automatically retries proxy rate limits; rerun when proxy quota resets.
  - *Web UI shows unreachable/502 right after deploy:* Confirm `outside-in-api` readiness probe passes (`/health`) and verify `API_UPSTREAM=outside-in-api:80` in `infra/apps.tf`.
