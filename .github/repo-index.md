# Repository Index — Outside-in Insights

Compact navigation map for the **Outside-in Insights** multi-agent research, evaluation, and editorial web application on Microsoft Foundry.

> **Public Repo Rule:** Keep real Azure subscription/tenant IDs, resource names, private IPs, usernames, and credentials strictly out of tracked files (verified by `scripts/Test-SecretHygiene.ps1`).

## Freshness

- **Branch / Base HEAD:** `feat/outside-in-insights-app` @ `0700920` (+ Weekly Podcast Producer & Trusted Site auto-approval/trust-links)
- **Paths Considered (working tree additions/updates):** `README.md`, `.github/repo-index.md`, `docs/ARCHITECTURE.md`, `agents/src/outside_in_agents/{podcast_producer,podcast_producer_agent}.py`, `agents/src/outside_in_agents/helpers/{podcast_stock,podcast_tools,foundry_tts,site_trust}.py`, `api/app/routers/podcasts.py`, `api/app/routers/sites.py`, `api/app/main.py`, `hosted/entrypoints/podcast_producer_main.py`, `web/src/pages/WeeklyPodcastPage.tsx`, `web/src/components/{Header,SiteCard,GoalsAndWorkflowsDrawer}.tsx`, `web/docker/default.conf.template`, `infra/{main,apps,jobs,variables,outputs,terraform.tfvars.example}`

## Functional Areas

| Area | Purpose | Owning Paths |
| --- | --- | --- |
| **Multi-Agent Core & MAF Workflows** | Teaching-first top-level MAF cyclic workflows (`agent -> eval` up to 4 cycles via `WorkflowBuilder`), explicit agent classes (`*_agent.py`), shared `EvalAgent` (`eval.py` backed by Microsoft Decision 1.1 SystemOne API), durable disk/Blob artifact handoffs, 7-story Top-Story Stock & Flow + Foundry Speech TTS podcast synthesis, `.gov`/Fortune 500 SSL/parent-linked site auto-approval, and all support utilities under `helpers/` (zero stub runtime mode) | `agents/src/outside_in_agents/{eval,news_scout_*,trusted_site_scout_*,feedback_provider*,research_author*,podcast_producer*}.py`, `agents/src/outside_in_agents/helpers/`, `agents/tests/`, `agents/pyproject.toml` |
| **FastAPI Backend & Hosted Gateway** | REST API for articles, sites (including `PATCH /api/sites/{id}/trust-links`), podcasts (`GET /api/podcasts`, HTTP `Range` `206` audio streaming `GET /api/podcasts/{id}/audio`), Entra last-user middleware, feedback, goals/addendums, workflow execution, SSRF URL validation, and `local` vs. `hosted` workflow dispatch | `api/app/`, `api/app/routers/podcasts.py`, `api/tests/`, `api/Dockerfile`, `api/requirements.txt` |
| **Editorial Web SPA (Botanical Folio)** | React 19 + TypeScript + Vite SPA in **Botanical Folio** (Day, Night, High-Contrast), self-hosted low-vision variable fonts (`Atkinson Hyperlegible Next`, `Literata`, `Atkinson Hyperlegible Mono`, optional All-Sans headlines), compact museum-matted dynamic `HeroBanner.tsx`, Today's News, **Weekly Podcast** streaming page (`WeeklyPodcastPage.tsx`), Trusted Sites (`Trust sites to which this site links` toggle + auto-approval provenance), single-turn feedback + hardened `nginx-unprivileged` proxy (`media-src 'self'`) | `web/src/`, `web/src/pages/WeeklyPodcastPage.tsx`, `web/src/components/HeroBanner.tsx`, `web/src/assets/`, `web/docker/`, `web/Dockerfile`, `web/package.json` |
| **Foundry Hosted Agent Packaging** | 5 per-workflow `invocations` 2.0.0 entrypoints (including `podcast_producer_main.py`), offline SHA256 bundle packager, and sanitized `azd` deployment template (`python_3_14`, `remote_build`) | `hosted/entrypoints/`, `hosted/build_hosted_packages.py`, `hosted/azure.yaml.template` |
| **Infrastructure as Code (Terraform)** | Private Azure deployment reusing shared Foundry, Storage, AI Search, Key Vault, ACR, and Internal ACA (zero Public IPs), **enforced ACA Built-in Microsoft Entra ID Auth (`authConfigs`) on `outside-in-web`**, `Cognitive Services Speech User` RBAC, 4 scheduled ACA Jobs (`news_scout`, `research_author`, `trusted_site_scout`, `podcast_producer`), and disabled optional SWA reference | `infra/` (`main.tf`, `data.tf`, `apps.tf`, `jobs.tf`, `optional_swa.tf`, `variables.tf`, `outputs.tf`, `versions.tf`, `terraform.tfvars.example`) |
| **Local CI/CD, Entra App & Provisioning Scripts** | Local CI gate runner (`Invoke-LocalCI.ps1`), secret-hygiene scanner, idempotent `az ad app` Entra App Registration script (`New-OutsideInEntraApp.ps1`), pre-deploy Terraform launcher (`Deploy-OutsideInLab.ps1`), and Foundry IQ / Web IQ provisioner | `scripts/` (`Invoke-LocalCI.ps1`, `Test-SecretHygiene.ps1`, `New-OutsideInEntraApp.ps1`, `Deploy-OutsideInLab.ps1`, `Provision-FoundryIQ.py`) |
| **Documentation & Media** | Pattern overview, compact panoramic hero banner (`docs/assets/outside-in-insights-hero-banner.png`), live screenshots, quickstart guide, and Architecture / ADR-001 / verified Mermaid diagrams / Entra auth & RBAC design | `README.md`, `QUICKSTART.md`, `docs/ARCHITECTURE.md`, `docs/assets/`, `docs/screenshots/` |

## Technical Layers & Boundaries

```text
Browser (SPA — Botanical Folio, self-hosted low-vision fonts)
  -> outside-in-web (ACA Built-in Microsoft Entra ID Auth `authConfigs` -> nginx-unprivileged :8080, same-origin /api/*)
    -> outside-in-api (FastAPI :8000, internal-only ingress, SSRF guard in api/app/security.py)
      ▲ Scheduled ACA Jobs (infra/jobs.tf -> `python -m outside_in_agents.helpers.job_runner` -> http://outside-in-api)
      │   • news_scout (0 6 * * * UTC) | research_author (30 6 * * * UTC) | trusted_site_scout (0 7 * * 1 UTC)
      │   • feedback_provider remains event-driven via UI /api/feedback
      -> OUTSIDE_IN_WORKFLOW_BACKEND switch (api/app/deps.py)
           ├─ "local"  -> top-level MAF WorkflowBuilder graphs (`news_scout_workflow.py`, `trusted_site_scout_workflow.py`, `research_author.py`, `feedback_provider.py`, `eval.py`)
           └─ "hosted" -> Foundry Hosted Agents client (api/app/hosted_client.py -> hosted/entrypoints/*)
        -> Durable Storage Handoffs (LocalJsonStorage / AzureBlobStorage) + Scoped MAF @tool bindings:
             • Microsoft Foundry: gpt-6.2-sol (helpers/foundry_llm.py), Decision-1.1 SystemOne (helpers/systemone_client.py)
             • Foundry IQ / Web IQ: outside-in-research-kb (Blob) & outside-in-web-kb (Web) (helpers/foundry_iq.py)
             • Azure Blob Storage (or .local-data/): drafts, eval receipts, goals, addendums, crawls, articles (helpers/storage.py)
```

- **Entry Points:**
  - Web UI: `web/src/main.tsx` (imports self-hosted variable fonts) -> `web/src/App.tsx` -> `web/src/components/HeroBanner.tsx` (dev proxy in `web/vite.config.ts`; prod proxy in `web/docker/default.conf.template`)
  - API: `api/app/main.py` (`create_app`, `app`) with routers under `api/app/routers/{articles,feedback,goals,sites,workflows}.py`
  - MAF Workflows & Agents (top-level for learners): `agents/src/outside_in_agents/{eval,news_scout_workflow,news_scout_agent,trusted_site_scout_workflow,trusted_site_scout_agent,feedback_provider,feedback_provider_agent,research_author,research_author_agent}.py`
  - Support Utilities: `agents/src/outside_in_agents/helpers/{auth,config,foundry_llm,systemone_client,foundry_iq,storage,storage_tools,web_iq_tools,foundry_iq_tools,web_crawler,models,seed_data,research_support,hosted_entrypoint,job_runner}.py`
  - Hosted Agents: `hosted/entrypoints/{news_scout,trusted_site_scout,research_author,feedback_provider}_main.py` -> `agents/src/outside_in_agents/helpers/hosted_entrypoint.py`
  - Entra App Registration & IaC: `scripts/New-OutsideInEntraApp.ps1` -> `scripts/Deploy-OutsideInLab.ps1` -> `infra/{main,apps,jobs}.tf`
- **Key Architectural Boundaries:**
  - **Mandatory Entra ID End-User Auth:** `infra/apps.tf` enforces `require_entra_auth == true` with fail-fast preconditions and ACA Built-in Auth (`Microsoft.App/containerApps/authConfigs@2024-03-01`) redirecting unauthenticated requests to Entra ID.
  - **Storage-Backed Agent Handoffs:** MAF workflow edges carry lightweight storage paths (`WorkflowStart`, `DraftArtifactRef`, `EvalOutcomeRef`); primary agents and `EvalAgent` read/write artifacts via scoped MAF `@tool` functions.
  - **Zero direct Internet in Azure:** `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` + `deny-internet-outbound` subnet; News Scout and Trusted Source Scout use **Web IQ** over Private Link.
  - **Research Author zero-Internet by construction:** Bound strictly to Storage tools and Foundry IQ Blob KB tool (`outside-in-research-kb`)—never Web IQ, crawler, or `httpx`.
  - **Zero stub runtime / zero seeded demo articles:** Initialization seeds only Owner Goals + initial trusted Web IQ sites; isolated test doubles live strictly in `agents/tests/test_doubles.py`.
  - **100% Entra ID Auth for Azure data planes:** `storage_use_azuread = true`, `OUTSIDE_IN_AUTH_MODE=managed-identity` (or `local-cli` locally); zero API/storage keys.

## Navigation (Common Task -> Files)

| Common Task | Primary Files |
| --- | --- |
| Read or modify MAF workflows & per-agent rubrics (`EVAL_INSTRUCTIONS`) | `agents/src/outside_in_agents/{news_scout_workflow,trusted_site_scout_workflow,research_author,feedback_provider}.py` |
| Modify explicit agent behavior or scoped tools | `agents/src/outside_in_agents/{news_scout_agent,trusted_site_scout_agent,research_author_agent,feedback_provider_agent}.py`, `agents/src/outside_in_agents/helpers/{storage,web_iq,foundry_iq}_tools.py` |
| Change `Decision-1.1` SystemOne evaluation or retry cap | `agents/src/outside_in_agents/eval.py`, `agents/src/outside_in_agents/helpers/systemone_client.py` |
| Change Foundry LLM, Web IQ/Foundry IQ, or Blob/local persistence | `agents/src/outside_in_agents/helpers/{foundry_llm,foundry_iq,storage,models,config,auth}.py` |
| Add/modify REST endpoints, DI container, or SSRF validation | `api/app/{main,deps,security,hosted_client}.py`, `api/app/routers/*.py` |
| Edit Botanical Folio UI, HeroBanner, low-vision fonts, or A11y controls | `web/src/styles/{tokens,app}.css`, `web/src/components/{HeroBanner,ArticleCard,A11yControls,Header,FeedbackCard,SiteCard}.tsx`, `web/src/pages/{TodaysNewsPage,TrustedSitesPage}.tsx` |
| Update Hosted Agent bundles or `azd` template | `hosted/build_hosted_packages.py`, `hosted/azure.yaml.template`, `hosted/entrypoints/*.py`, `agents/src/outside_in_agents/helpers/hosted_entrypoint.py` |
| Configure Entra ID App Reg, ACA authConfigs, scheduled ACA Jobs, or RBAC | `scripts/New-OutsideInEntraApp.ps1`, `scripts/Deploy-OutsideInLab.ps1`, `infra/{apps,jobs,main,variables,outputs,optional_swa}.tf` |
| Provision/update Foundry IQ & Web IQ knowledge sources/bases | `scripts/Provision-FoundryIQ.py` |
| Run local CI, hygiene scan, or lab deploy | `scripts/{Invoke-LocalCI,Test-SecretHygiene,Deploy-OutsideInLab}.ps1` |
| Check architecture diagrams, ADR-001, Entra auth, or networking | `docs/ARCHITECTURE.md`, `QUICKSTART.md` |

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
