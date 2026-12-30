# Contributing to Outside-in Insights

Thank you for your interest in **Outside-in Insights**! Whether you are fixing a bug, improving documentation, strengthening tests, or adapting the **Outside-in Insights**, **Bounded Autonomy**, and **Private Foundry Stock-and-Loop** patterns for your own enterprise architecture, contributions are welcome.

Before diving in, skim [`README.md`](README.md), [`QUICKSTART.md`](QUICKSTART.md), [`docs/PATTERNS.md`](docs/PATTERNS.md), and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) so your changes align with the repository's design invariants.

> **Security issues:** Please do **not** report security vulnerabilities through public issues or pull requests. Follow [`SECURITY.md`](SECURITY.md) to submit a private report via GitHub Security Advisories.

---

## Prerequisites

| Tool | Version | Used For |
| --- | --- | --- |
| **Python** | 3.12+ (**3.14** recommended) | `agents/`, `api/`, `hosted/` (`python_3_14`), provisioning scripts, `ruff`, `pytest` |
| **Node.js** | 20+ (**22+** recommended) | `web/` React + TypeScript + Vite SPA, Vitest (`web/Dockerfile` uses Node 22) |
| **Terraform** | >= 1.9.0 | `infra/` HCL formatting and validation (`infra/versions.tf`) |
| **PowerShell** | 7.2+ (`pwsh`) | Local CI/CD (`scripts/Invoke-LocalCI.ps1`), secret hygiene (`scripts/Test-SecretHygiene.ps1`), and Pester tests |

**Optional (for live Microsoft Foundry runs & Azure deployment):**
- **Azure CLI (`az`)** for Entra ID authentication (`az login`) when running the app locally against live Microsoft Foundry LLMs (`OUTSIDE_IN_AGENT_MODE=real`)
- **WSL Containers (`wslc.exe`, WSL >= 2.9.3)** — **never use or install Docker Desktop** on Windows workstations (see [WSL Containers](https://learn.microsoft.com/en-us/windows/wsl/tutorials/wsl-containers#build-and-run-your-own-container-image)); use `-ImageBuildMode PrivateVm` (native x86_64 Linux Command VM) or `-ImageBuildMode AcrBuild` for `linux/amd64` Azure images from ARM64 Windows hosts — and **Azure Developer CLI (`azd` >= 1.34.2 + `azure.ai.agents`)** when building container images or deploying the 6 dual-protocol Foundry Hosted Agents and provisioning the 5 Microsoft Foundry Routines

**Corporate Package Proxies:** If your organization requires internal npm or PyPI registries, configure them only in user/system files outside Git (`~/.npmrc` and `pip.ini`). Never commit registry tokens or hardcode internal index URLs in tracked files.

---

## Branching & Pull Request Workflow

1. **Create a feature branch from `main`** — avoid working directly on `main`:
   ```powershell
   git checkout main
   git pull --ff-only
   git checkout -b feat/<short-topic>
   ```
2. **Keep changes focused and cleanly scoped:**
   - Write clear, concise commit messages describing the *why* as well as the *what*.
   - Preserve key architectural invariants: 100% Entra ID RBAC (zero API/storage keys), strictly offline Research Author and Action Agent, deterministic pre-eval citation and action validation, HITL-by-design approval before workspace commits, 5 Microsoft Foundry Routines as the sole scheduler (zero ACA Jobs), and zero stub runtime mode (isolated mock fixtures live strictly in unit tests under `agents/tests/` and `api/tests/`).
   - Keep fictional persona/workspace test fixtures strictly on RFC 2606 `.example` domains (such as `crestline-ins.example`) so public-repo hygiene checks stay clean.
3. **Update related documentation and index entries:**
   - Update affected docs (`README.md`, `QUICKSTART.md`, `docs/ARCHITECTURE.md`, `docs/DESIGN_PERSONA_ACTION_AGENT.md`, or pattern/playbook guides) whenever behavior, configuration, or architecture changes.
   - When adding or modifying a workflow, keep Hosted Agent packaging (`hosted/entrypoints/`, `hosted/azure.yaml.template`, `python hosted/build_hosted_packages.py --check`), 5-Routine provisioning (`scripts/Provision-FoundryRoutines.py`), and action/workflow unit, API, and UI tests in sync.
   - Refresh `.github/repo-index.md` when adding or deleting files or making architecture-significant changes.
4. **Run the full local CI gate** (below) and fix all warnings/failures before opening your pull request.
5. **Open a pull request** against `main` summarizing the change, motivation, and local CI verification results.

---

## Local CI Gate (Required Before Opening a PR)

This repository intentionally uses **local CI rather than GitHub Actions**—there is no `.github/workflows/` directory, and the CI runner fails if any workflow file is added—because private Azure deployment targets (ACR, Internal ACA, Microsoft Foundry, Blob Storage, and Foundry IQ) live strictly behind Azure Private Link.

Run the full validation suite from the repository root before opening a PR:

```powershell
pwsh -NoProfile -File .\scripts\Invoke-LocalCI.ps1
```

And you can run the public-repository secret hygiene check standalone at any time:

```powershell
pwsh -NoProfile -File .\scripts\Test-SecretHygiene.ps1
```

### What `Invoke-LocalCI.ps1` Validates

| Gate | Checks Executed |
| --- | --- |
| **Secret & Public-Repo Hygiene** | `scripts/Test-SecretHygiene.ps1` across all tracked and untracked non-ignored files; also rejects any tracked file under `private-drafts/` |
| **No GitHub Actions Workflows** | Confirms `.github/workflows/` remains absent |
| **Deployment Script Preflight Tests** | `scripts/tests/Start-OutsideInDeploy.Tests.ps1` and `scripts/tests/PrivateTransport.Tests.ps1` |
| **Python Lint & Format** | `ruff check` and `ruff format --check` across `agents/`, `api/`, `hosted/`, and `scripts/` |
| **Python Unit & API Tests** | `pytest` on `agents/tests` (including `test_action_agent.py`, `test_action_validator.py`, `test_action_artifacts.py`, `test_persona_storage.py`) and `api/tests` (`test_api.py`, `test_actions_api.py`) using isolated deterministic mock fixtures—no live LLM quota consumed |
| **Hosted Agent Package Integrity** | `python hosted/build_hosted_packages.py --check` (all 6 Hosted Agent entrypoints, template hygiene, SHA256 manifest) |
| **Python Dependency & CVE Check** | `pip check` and `pip-audit` (when installed in the active virtual environment) |
| **Web TypeScript, Tests & Build** | `npm run typecheck`, `npm test -- --run` (Vitest, including `App.test.tsx` and `ActionsAlreadyTaken.test.tsx`), and `npm run build` (Vite) in `web/` |
| **Web Dependency CVE Audit** | `npm audit --omit=dev --audit-level=high` in `web/` |
| **Terraform Format & Validate** | `terraform fmt -check -recursive`, `terraform init -backend=false`, and `terraform validate` in `infra/` |

For faster inner-loop iterations while developing, `Invoke-LocalCI.ps1` supports `-SkipWeb`, `-SkipPython`, `-SkipTerraform`, and `-SkipAudit`. Always run the **complete** gate without skip flags before opening a PR.

---

## Repository Layout

| Directory | Purpose |
| --- | --- |
| `agents/` | Core Python package (`outside-in-agents`): the 6 Microsoft Agent Framework (`WorkflowBuilder`) cyclic workflows (`news_scout_workflow.py`, `trusted_site_scout_workflow.py`, `research_author.py`, `podcast_producer.py`, `action_agent_workflow.py`, `feedback_provider.py`), explicit agent classes (including `action_agent.py`), shared `Microsoft-Decision-1.1` `EvalAgent`, Web IQ `web_search` client, deterministic citation & action validators (`helpers/citation_validator.py`, `helpers/action_validator.py`), Crestline Specialty Insurance persona fixtures & offline real artifact builders (`helpers/persona_seed_data.py`, `helpers/action_artifacts.py`), OpenTelemetry Foundry tracing, storage/lease helpers, and `pytest` suite (`agents/tests/`). |
| `api/` | FastAPI backend (`outside-in-api`), REST routers (`api/app/routers/{actions,articles,feedback,goals,notifications,podcasts,sites,workflows}.py` including `/api/personas`, `/api/actions`, hardened artifact downloads, and HITL workspace commits), Hosted Agent gateway, SSRF validator (`api/app/security.py`), hardened `api/Dockerfile`, and `api/tests/` (`test_api.py`, `test_actions_api.py`). |
| `web/` | React 19 + TypeScript + Vite SPA (**Botanical Folio** design system with Day/Night/High-Contrast modes, self-hosted variable fonts, `Today's News`, **`Actions Already Taken`** via `web/src/pages/ActionsAlreadyTakenPage.tsx` + `ActionCard.tsx` + `M365WorkspaceViewer.tsx`, `Weekly Podcast`, and `Trusted Sites`), Vitest tests (`web/src/__tests__/`), and hardened unprivileged nginx `web/Dockerfile`. |
| `hosted/` | 6 dual-protocol (`responses` `2.0.0` + `invocations` `2.0.0`) Foundry Hosted Agent entrypoints (`hosted/entrypoints/`, including `action_agent_main.py`), deterministic SHA256 bundle packager (`build_hosted_packages.py`), and sanitized `azure.yaml.template`. |
| `infra/` | Parameterized Terraform configuration provisioning the workload resource group, UAMI, Foundry project, Blob container, least-privilege Entra ID RBAC, Internal ACA apps with mandatory Entra Built-in Auth, optional Foundry Tracing wiring, Action Agent config vars (zero ACA Jobs), and `terraform.tfvars.example`. |
| `scripts/` | Local CI runner (`Invoke-LocalCI.ps1`), secret hygiene scanner (`Test-SecretHygiene.ps1`), Entra ID app registration (`New-OutsideInEntraApp.ps1`), Terraform/release deploy scripts (`Deploy-OutsideInLab.ps1`, `Start-OutsideInDeploy.ps1`, `Invoke-OutsideInPrivateTransport.ps1`), offline Foundry IQ & 5-Routine Foundry Routines provisioners (`Provision-FoundryIQ.py`, `Provision-FoundryRoutines.py`), and Pester tests (`scripts/tests/`). |
| `docs/` | Architecture & ADRs (`ARCHITECTURE.md`), Persona Action Agent design spec (`DESIGN_PERSONA_ACTION_AGENT.md`), Systems Thinking design philosophy (`DESIGN_PHILOSOPHY.md`), Pattern Documentation Suite (`PATTERNS.md`, `PATTERN_*.md`), Functional & Technical Playbooks (`FUNCTIONAL_PLAYBOOK.md`, `TECHNICAL_PLAYBOOK.md`), and UI screenshots (`docs/screenshots/`). Presentations, generators and diagram assets live in [`hoopdad/writings`](https://github.com/hoopdad/writings/tree/main/linkedin/outside-in-insights/resources/presentation). |

---

## Public-Repo Hygiene Checklist

Before committing or opening a pull request, confirm every item below:

- [ ] **No real Azure identifiers:** Zero real subscription IDs, tenant IDs, Entra object/client IDs, resource group names, or deployed Azure resource names—use `<placeholder>` tokens instead.
- [ ] **No private network details:** Zero private RFC 1918 IP addresses, internal lab hostnames, private FQDNs, or VPN/Bastion endpoint addresses.
- [ ] **No secrets or credentials:** Zero API keys, storage account keys, SAS tokens, bearer tokens, private keys, certificates, or npm/PyPI proxy tokens.
- [ ] **No personal data or local paths:** Zero personal email addresses, usernames, or machine-specific user directory paths.
- [ ] **Local files stay gitignored:** `.env`, `infra/terraform.tfvars`, `hosted/azure.yaml`, `.npmrc`, `pip.ini`, `.local-data/`, `*.tfstate*`, `*.tfplan`, and `.secret-hygiene.local.json` are never staged or committed.
- [ ] **Hygiene check passes:** `pwsh -NoProfile -File .\scripts\Test-SecretHygiene.ps1` exits `0` with zero findings.

---

## License

By contributing to Outside-in Insights, you agree that your contributions will be licensed under the repository's [MIT License](LICENSE).
