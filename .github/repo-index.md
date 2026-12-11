# Repository Index — Outside-in Insights

Compact navigation map for the **Outside-in Insights** multi-agent research, evaluation, and editorial web application on Microsoft Foundry.

> **Public Repo Rule:** Keep real Azure subscription/tenant IDs, resource names, private IPs, usernames, and credentials strictly out of tracked files (verified by `scripts/Test-SecretHygiene.ps1`).

## Freshness

- **Branch / Base HEAD:** `fix/deploy-docker-readiness` over `main` @ `456ff4b`
- **Deployment refresh:** Read current `scripts/`, Dockerfiles, Terraform app/output contracts, manifests, and quickstart. Added `scripts/tests/Start-OutsideInDeploy.Tests.ps1`; deploy preflight starts stopped Docker Desktop with a bounded wait, verifies Linux readiness, and targets `linux/amd64` on ARM64 hosts. Tests run via `Invoke-LocalCI.ps1`.
- **Private deployment paths added:** `scripts/Invoke-OutsideInPrivateTransport.ps1`, `scripts/tests/PrivateTransport.Tests.ps1`. Optional gitignored private configuration selects native `PrivateVm` builds from a SHA256-verified committed archive through the existing lab-owned Bastion/strict SSH transport; VM managed identity publishes to private ACR and private HTTPS checks run after apply. No application/infrastructure topology changes.
- **Readiness follow-up (base `7eda0ea`):** `Start-OutsideInDeploy.ps1` uses a bounded Azure resource wait after Terraform, before verifying image custody; regression tests cover delayed readiness and timeout. No added/deleted paths or runtime app changes.
- **Canonical-state follow-up (base `bc01a8c`):** `infra/{apps,jobs}.tf` explicitly retain Azure's existing `Consumption` workload profile to remove recurring null/default drift. Private transport cleanup waits for listener-table propagation after owned processes exit and preserves the original operation error. No added/deleted paths or topology changes.
- **Paths Considered (additions/updates):** `README.md`, `QUICKSTART.md`, `.github/repo-index.md`, `docs/ARCHITECTURE.md`, `docs/DESIGN_PHILOSOPHY.md`, `docs/assets/outside-in-insights-systems-thinking-ignite.png`, `agents/src/outside_in_agents/helpers/eval_trends.py`, `agents/src/outside_in_agents/{eval,feedback_provider,news_scout_*,trusted_site_scout_*,research_author*,podcast_producer*}.py`, `agents/src/outside_in_agents/helpers/{config,crawl_support,feedback_support,foundry_tts,hosted_entrypoint,job_runner,models,podcast_stock,research_support,site_trust,storage,storage_tools}.py`, `agents/tests/{test_eval_trends,test_systems_thinking_resilience,*}.py`, `api/app/routers/notifications.py`, `api/app/{main,deps,hosted_client}.py`, `api/app/routers/{goals,sites,workflows}.py`, `web/src/components/SystemNotificationsBanner.tsx`, `web/src/{App,api/client,types/api,styles/app.css}`, `web/src/components/{Header,GoalsAndWorkflowsDrawer}.tsx`, `web/src/pages/{TodaysNewsPage,WeeklyPodcastPage}.tsx`, `infra/{jobs,variables,terraform.tfvars.example}`

## Functional Areas

| Area | Purpose | Owning Paths |
| --- | --- | --- |
| **Multi-Agent Core, Systems Thinking & MAF Workflows** | Teaching-first top-level MAF cyclic workflows (`agent -> eval` up to 4 cycles via `WorkflowBuilder`), explicit agent classes (`*_agent.py`), shared `EvalAgent` (`eval.py` backed by Microsoft Decision 1.1 SystemOne API), **`11/20` eval-trend sliding window & Foundry reasoning-LLM live instruction refinement (`helpers/eval_trends.py`)**, concurrency-safe atomic `update_json` (ETags / locks), distributed single-flight workflow leases, 1-item-max continuous flow (`news_scout`, `trusted_site_scout`, `research_author`) with cooldowns/FIFO/quarantine & clean idle no-ops, bounded trust propagation (`depth <= 1`, `cap <= 10`), 7-story Top-Story Stock & Flow + explicit inter-story transitions & Foundry Speech TTS podcast synthesis, and retention bounds (zero stub runtime mode) | `agents/src/outside_in_agents/{eval,news_scout_*,trusted_site_scout_*,feedback_provider*,research_author*,podcast_producer*}.py`, `agents/src/outside_in_agents/helpers/`, `agents/tests/`, `agents/pyproject.toml` |
| **FastAPI Backend & Hosted Gateway** | REST API for articles, sites (including depth/cap-bounded `PATCH /api/sites/{id}/trust-links` and `keep_paused` alert acknowledgement), podcasts (`GET /api/podcasts`, HTTP `Range` `206` audio streaming `GET /api/podcasts/{id}/audio`), **notifications & quarantine requeue (`GET /api/notifications`, `POST /api/notifications/{id}/acknowledge`, `POST /api/notifications/{id}/revert`, `POST /api/crawls/{id}/requeue`)**, `/api/status` (`system_health` + 1-minute schedules), Entra last-user middleware, feedback, goals/addendums (with provenance), workflow execution (`max_items`), SSRF URL validation, and `local` vs. `hosted` dispatch | `api/app/`, `api/app/routers/{podcasts,notifications,sites,workflows,goals,articles,feedback}.py`, `api/tests/`, `api/Dockerfile`, `api/requirements.txt` |
| **Editorial Web SPA (Botanical Folio)** | React 19 + TypeScript + Vite SPA in **Botanical Folio** (Day, Night, High-Contrast), self-hosted low-vision variable fonts, compact museum-matted dynamic `HeroBanner.tsx`, Today's News, **`SystemNotificationsBanner.tsx`** (eval-trend instruction updates with Acknowledge & Revert + quarantine alerts), **Weekly Podcast** streaming page (`WeeklyPodcastPage.tsx`, rendering inter-story `transition_in` cues), Trusted Sites (`Trust sites to which this site links` toggle + provenance), Goals & Workflows drawer (1-minute schedules, addendum provenance, Systems Health & Stocks), single-turn feedback + hardened `nginx-unprivileged` proxy | `web/src/`, `web/src/pages/WeeklyPodcastPage.tsx`, `web/src/components/{HeroBanner,SystemNotificationsBanner,GoalsAndWorkflowsDrawer,Header}.tsx`, `web/src/assets/`, `web/docker/`, `web/Dockerfile`, `web/package.json` |
| **Foundry Hosted Agent Packaging** | 5 per-workflow `invocations` 2.0.0 entrypoints (including `podcast_producer_main.py`), offline SHA256 bundle packager, and sanitized `azd` deployment template (`python_3_14`, `remote_build`) | `hosted/entrypoints/`, `hosted/build_hosted_packages.py`, `hosted/azure.yaml.template` |
| **Infrastructure as Code (Terraform)** | Private Azure deployment reusing shared Foundry, Storage, AI Search, Key Vault, ACR, and Internal ACA (zero Public IPs), **enforced ACA Built-in Microsoft Entra ID Auth (`authConfigs`) on `outside-in-web`**, `Cognitive Services Speech User` RBAC, 4 scheduled ACA Jobs (`news_scout`, `research_author`, `trusted_site_scout` at `* * * * *` with `max_items=1`, `replica_retry_limit=0`; `podcast_producer` at `0 8 * * 0`), and disabled optional SWA reference | `infra/` (`main.tf`, `data.tf`, `apps.tf`, `jobs.tf`, `optional_swa.tf`, `variables.tf`, `outputs.tf`, `versions.tf`, `terraform.tfvars.example`) |
| **Local CI/CD, Entra App & Provisioning Scripts** | Local CI gate runner (`Invoke-LocalCI.ps1`), secret-hygiene scanner, idempotent `az ad app` Entra App Registration script (`New-OutsideInEntraApp.ps1`), end-to-end release kickoff (`Start-OutsideInDeploy.ps1`), pre-deploy Terraform launcher (`Deploy-OutsideInLab.ps1`), and Foundry IQ / Web IQ provisioner | `scripts/` (`Invoke-LocalCI.ps1`, `Test-SecretHygiene.ps1`, `New-OutsideInEntraApp.ps1`, `Start-OutsideInDeploy.ps1`, `Deploy-OutsideInLab.ps1`, `Provision-FoundryIQ.py`) |
| **Documentation & Media** | Pattern overview, **Systems Thinking Design Philosophy (`docs/DESIGN_PHILOSOPHY.md`) with Microsoft Ignite Loops, Stocks & Flows marketing diagram (`docs/assets/outside-in-insights-systems-thinking-ignite.png`) and regeneration prompt (`docs/assets/outside-in-insights-systems-thinking-ignite.prompt.md`)**, panoramic hero banner, live screenshots, quickstart guide, and Architecture / ADR-001 / Entra auth & RBAC design | `README.md`, `QUICKSTART.md`, `docs/DESIGN_PHILOSOPHY.md`, `docs/ARCHITECTURE.md`, `docs/assets/`, `docs/screenshots/` |

## Technical Layers & Boundaries

```text
Browser (SPA — Botanical Folio, self-hosted low-vision fonts)
  -> outside-in-web (ACA Built-in Microsoft Entra ID Auth `authConfigs` -> nginx-unprivileged :8080, same-origin /api/*)
    -> outside-in-api (FastAPI :8000, internal-only ingress, SSRF guard in api/app/security.py)
      ▲ Scheduled ACA Jobs (infra/jobs.tf -> `python -m outside_in_agents.helpers.job_runner` -> http://outside-in-api)
      │   • news_scout (* * * * *, max 1 item) | research_author (* * * * *, max 1 item) | trusted_site_scout (* * * * *, max 1 candidate)
      │   • podcast_producer (0 8 * * 0, weekly 7-story drain) | feedback_provider (event-driven via UI /api/feedback)
      -> OUTSIDE_IN_WORKFLOW_BACKEND switch (api/app/deps.py)
           ├─ "local"  -> top-level MAF WorkflowBuilder graphs (`news_scout_workflow.py`, `trusted_site_scout_workflow.py`, `research_author.py`, `podcast_producer.py`, `feedback_provider.py`, `eval.py`)
           └─ "hosted" -> Foundry Hosted Agents client (api/app/hosted_client.py -> hosted/entrypoints/*)
        -> Durable Atomic Storage Handoffs (LocalFileStorageRepository / AzureBlobStorageRepository + leases + eval_trends + notifications) + Scoped MAF @tool bindings:
             • Microsoft Foundry: gpt-6.2-sol (agents + 11/20 eval-trend reasoning), Decision-1.1 SystemOne (eval), Foundry Speech HD voices (podcast)
             • Foundry IQ / Web IQ: outside-in-research-kb (Blob, Research Author offline only) & outside-in-web-kb (Web, Scouts only)
             • Azure Blob Storage (or .local-data/): goals, bounded addendums, crawls (FIFO + quarantine), articles, 7-story stock, 4 podcasts, eval_trends, notifications, leases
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
