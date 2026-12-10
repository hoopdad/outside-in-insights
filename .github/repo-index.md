# Repository Index — Outside-in Insights

Compact navigation map for the **Outside-in Insights** multi-agent research, evaluation, and editorial web application on Microsoft Foundry.

> **Public Repo Rule:** Keep real Azure subscription/tenant IDs, resource names, private IPs, usernames, and credentials strictly out of tracked files (verified by `scripts/Test-SecretHygiene.ps1`).

## Freshness

- **Branch / Base HEAD:** `feat/outside-in-insights-app` @ `8a68aaf`
- **Paths Considered (working tree additions/updates):** `README.md`, `QUICKSTART.md`, `.env.example`, `.gitignore`, `.github/repo-index.md`, `agents/`, `api/`, `web/`, `hosted/`, `infra/` (including `infra/jobs.tf`), `scripts/`, `docs/ARCHITECTURE.md`, `docs/assets/`, `docs/screenshots/`

## Functional Areas

| Area | Purpose | Owning Paths |
| --- | --- | --- |
| **Multi-Agent Core & MAF Workflows** | Five agents across four bounded `Primary <-> Decision-1.1` MAF workflows, Foundry LLM / Decision / Foundry IQ / Web IQ clients, Entra ID auth, Blob/local storage, initial Goals + trusted Web IQ site config (zero seeded demo articles), and scheduled job CLI runner (`job_runner.py`) | `agents/src/outside_in_agents/`, `agents/tests/`, `agents/pyproject.toml` |
| **FastAPI Backend & Hosted Gateway** | REST API for articles, sites, feedback, goals/addendums, workflow execution, SSRF URL validation, and `local` vs. `hosted` workflow dispatch | `api/app/`, `api/tests/`, `api/Dockerfile`, `api/requirements.txt` |
| **Editorial Web SPA** | React 19 + TypeScript + Vite SPA (Today's News with 4-tab `2 Sentences \| 2 Paragraphs \| 2 Pages \| References` attribution view, Trusted Sites, Goals & Workflows drawer, single-turn feedback, A11y controls) + hardened `nginx-unprivileged` same-origin `/api/*` proxy | `web/src/`, `web/docker/`, `web/Dockerfile`, `web/package.json` |
| **Foundry Hosted Agent Packaging** | Per-workflow `invocations` 2.0.0 entrypoints, offline SHA256 bundle packager, and sanitized `azd` deployment template (`python_3_14`, `remote_build`) | `hosted/entrypoints/`, `hosted/build_hosted_packages.py`, `hosted/azure.yaml.template` |
| **Infrastructure as Code (Terraform)** | Private Azure deployment reusing shared Foundry, Storage, AI Search, Key Vault, ACR, and Internal ACA (zero Public IPs) + 3 scheduled ACA Jobs (`0 6 * * *` News Scout, `30 6 * * *` Research Author, `0 7 * * 1` Trusted Source Scout) + disabled optional SWA reference | `infra/` (`main.tf`, `data.tf`, `apps.tf`, `jobs.tf`, `optional_swa.tf`, `variables.tf`, `outputs.tf`, `versions.tf`, `terraform.tfvars.example`) |
| **Local CI/CD & Provisioning Scripts** | Local CI gate runner (no GitHub Actions), secret-hygiene scanner, Terraform lab deployer, and Entra ID Foundry IQ / Web IQ provisioner | `scripts/` (`Invoke-LocalCI.ps1`, `Test-SecretHygiene.ps1`, `Deploy-OutsideInLab.ps1`, `Provision-FoundryIQ.py`) |
| **Documentation & Media** | Pattern overview, hero graphic, live screenshots, quickstart guide, and Architecture / ADR-001 / networking / RBAC design | `README.md`, `QUICKSTART.md`, `docs/ARCHITECTURE.md`, `docs/assets/`, `docs/screenshots/` |

## Technical Layers & Boundaries

```text
Browser (SPA)
  -> web/ (nginx-unprivileged :8080, serves SPA on /, same-origin proxy /api/* -> outside-in-api:80)
    -> api/ (FastAPI :8000, internal-only ingress, security headers + SSRF guard in api/app/security.py)
      ▲ Scheduled ACA Jobs (infra/jobs.tf, reuse api_image, invoke `python -m outside_in_agents.job_runner` -> http://outside-in-api)
      │   • news_scout (0 6 * * * UTC) | research_author (30 6 * * * UTC) | trusted_site_scout (0 7 * * 1 UTC)
      │   • feedback_provider remains event-driven via UI /api/feedback
      -> OUTSIDE_IN_WORKFLOW_BACKEND switch (api/app/deps.py)
           ├─ "local"  -> in-process MAF runner (agents/src/outside_in_agents/workflows/runner.py)
           └─ "hosted" -> Foundry Hosted Agents client (api/app/hosted_client.py -> hosted/entrypoints/*)
        -> External Azure services (100% Entra ID RBAC, Private Link only):
             • Microsoft Foundry: gpt-6.2-sol (foundry_llm.py), Decision-1.1 (decision_evaluator.py)
             • Foundry IQ / Web IQ: outside-in-research-kb (Blob) & outside-in-web-kb (Web) (foundry_iq.py)
             • Azure Blob Storage (or .local-data/ in local mode): goals, addendums, crawl state, live briefs (storage.py)
```

- **Entry Points:**
  - Web UI: `web/src/main.tsx` -> `web/src/App.tsx` (dev proxy in `web/vite.config.ts`; prod proxy in `web/docker/default.conf.template`)
  - API: `api/app/main.py` (`create_app`, `app`) with routers under `api/app/routers/{articles,feedback,goals,sites,workflows}.py`
  - MAF Workflows: `agents/src/outside_in_agents/workflows/{runner,news_scout,trusted_site_scout,research_author,feedback_provider}.py`
  - Scheduled Job Runner: `agents/src/outside_in_agents/job_runner.py` (invoked by ACA Jobs in `infra/jobs.tf`)
  - Hosted Agents: `hosted/entrypoints/{news_scout,trusted_site_scout,research_author,feedback_provider}_main.py` -> `agents/src/outside_in_agents/hosted_entrypoint.py`
  - IaC: `infra/main.tf` (RG, UAMI, Foundry project, Blob container via `azapi`, RBAC) + `infra/apps.tf` (`outside-in-api`, `outside-in-web`) + `infra/jobs.tf` (3 scheduled ACA Jobs)
- **Key Architectural Boundaries:**
  - **Zero direct Internet in Azure:** `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` + `deny-internet-outbound` subnet; News Scout and Trusted Source Scout use **Web IQ** over Private Link.
  - **Research Author zero-Internet by construction:** Wired only to `outside-in-research-kb` (Blob KS) and Blob Storage—never Web IQ or crawler.
  - **Zero seeded demo articles:** Initialization seeds only Owner Goals + initial trusted Web IQ sites; all briefs on Today's News are live agent-authored with 4-tab attribution (`2 Sentences | 2 Paragraphs | 2 Pages | References`).
  - **Internal-only API:** `outside-in-api` has `external_enabled = false`; all browser traffic enters `outside-in-web` same-origin (`connect-src 'self'`), and scheduled ACA Jobs call `http://outside-in-api` over the internal mesh.
  - **100% Entra ID Auth:** `storage_use_azuread = true`, `OUTSIDE_IN_AUTH_MODE=managed-identity` (or `local-cli` locally); zero API/storage keys.

## Navigation (Common Task -> Files)

| Common Task | Primary Files |
| --- | --- |
| Modify agent prompts, scoring, or workflow logic | `agents/src/outside_in_agents/workflows/{news_scout,trusted_site_scout,research_author,feedback_provider}.py` |
| Change `Decision-1.1` evaluation criteria or retry cap | `agents/src/outside_in_agents/decision_evaluator.py`, `agents/src/outside_in_agents/workflows/runner.py` |
| Change Foundry LLM, Web IQ/Foundry IQ, or Blob/local persistence | `agents/src/outside_in_agents/{foundry_llm,foundry_iq,storage,models,config,auth}.py` |
| Add/modify REST endpoints, DI container, or SSRF validation | `api/app/{main,deps,security,hosted_client}.py`, `api/app/routers/*.py` |
| Edit Today's News, Trusted Sites, feedback cards, or A11y/theming | `web/src/pages/{TodaysNewsPage,TrustedSitesPage}.tsx`, `web/src/components/*.tsx`, `web/src/styles/{tokens,app}.css`, `web/src/api/client.ts` |
| Update Hosted Agent bundles or `azd` template | `hosted/build_hosted_packages.py`, `hosted/azure.yaml.template`, `hosted/entrypoints/*.py`, `agents/src/outside_in_agents/hosted_entrypoint.py` |
| Update Azure Container Apps, scheduled ACA Jobs, RBAC, or Foundry project IaC | `infra/{main,data,apps,jobs,variables,outputs,optional_swa}.tf`, `infra/terraform.tfvars.example` |
| Provision/update Foundry IQ & Web IQ knowledge sources/bases | `scripts/Provision-FoundryIQ.py` |
| Run local CI, hygiene scan, or lab deploy | `scripts/{Invoke-LocalCI,Test-SecretHygiene,Deploy-OutsideInLab}.ps1` |
| Check architecture decisions, VPN DNS relay, or policy guidance | `docs/ARCHITECTURE.md`, `QUICKSTART.md` |

## Important Conventions & Tests

- **No GitHub Actions:** `.github/workflows/` must remain absent; CI runs locally via `pwsh -NoProfile -File .\scripts\Invoke-LocalCI.ps1`.
- **Public-Repo Hygiene:** Run `pwsh -NoProfile -File .\scripts\Test-SecretHygiene.ps1` before commits. Keep `.env`, `infra/terraform.tfvars`, `hosted/azure.yaml`, `.npmrc`, `pip.ini`, `.local-data/`, and `*.tfstate*` gitignored.
- **Internal Package Proxies:** Use configured `~/.npmrc` (`NPM_REGISTRY`) and `pip.ini` (`PIP_INDEX_URL`); `api/Dockerfile` fails fast if `PIP_INDEX_URL` is unset.
- **Targeted Test Commands (isolated unit-test mocks; runtime requires Microsoft Foundry LLMs):**
  - Python agents: `pytest -c agents/pyproject.toml agents/tests -v`
  - Python API: `pytest -c api/pytest.ini api/tests -v` (with `PYTHONPATH=agents/src;api`)
  - Python lint/format: `ruff check agents api hosted scripts` and `ruff format --check agents api hosted scripts`
  - Hosted packaging check: `python hosted/build_hosted_packages.py --check`
  - Web checks: `cd web && npm run typecheck && npm test -- --run && npm run build`
  - Terraform checks: `cd infra && terraform fmt -check -recursive && terraform init -backend=false && terraform validate`
