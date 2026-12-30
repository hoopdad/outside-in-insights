# Copilot Instructions — Outside-in Insights

## Container Runtime Policy (Windows Workstations)

- **Never use or install Docker Desktop.** Docker Desktop is prohibited on Windows workstations.
- Use **WSL Containers (`wslc.exe`)** for local Linux container build, run, and test workflows on Windows. WSL Containers is built into **WSL version 2.9.3 or higher** (`wsl --update`; verify with `wsl --version` and `wslc version`). No separate container engine or Docker Desktop license is needed.
- Authoritative documentation: [WSL Containers — Build and run your own container image](https://learn.microsoft.com/en-us/windows/wsl/tutorials/wsl-containers#build-and-run-your-own-container-image).
- **Cross-architecture & CLI limits (critical):** `wslc build` builds from existing `Dockerfile` or `Containerfile` files for the **host WSL architecture** (`linux/arm64` on ARM64 Windows laptops; `linux/amd64` on x86_64 Windows hosts). It currently has **no `--platform` cross-architecture flag** and **no `compose` subcommand**.
- **Deploying `linux/amd64` Azure Container Apps images:**
  - From an **ARM64 Windows workstation**, use `-ImageBuildMode PrivateVm` (native x86_64 Linux Command VM via `scripts/Invoke-OutsideInPrivateTransport.ps1`) or `-ImageBuildMode AcrBuild` (`az acr build`).
  - From an **x86_64 Windows host** (WSL >= 2.9.3), `-ImageBuildMode LocalWslc` builds natively with `wslc build` and pushes via `wslc login`/`wslc push` (or `wslc save` over private transport).
  - `-ImageBuildMode LocalDocker` is prohibited and fails fast in `scripts/Start-OutsideInDeploy.ps1`.
- Store code inside the WSL Linux filesystem (`\\wsl$` / distro home) for fastest build I/O when working directly from a WSL distro, or run `wslc` directly from PowerShell.

## Repository Hygiene, Proxies & Local CI

- **Public-repo secret hygiene (mandatory):** Never commit real Azure subscription/tenant/client/object IDs, deployed resource names, private RFC 1918 IP addresses, usernames, machine-specific user directory paths, or credentials/proxy tokens. Always run `pwsh -NoProfile -File .\scripts\Test-SecretHygiene.ps1` and confirm exit `0`.
- **Keep local files gitignored:** `.env`, `infra/terraform.tfvars`, `hosted/azure.yaml`, `.npmrc`, `pip.ini`, `.local-data/`, `*.tfstate*`, `*.tfplan`, and `.secret-hygiene.local.json` stay outside Git.
- **Package proxies:** Honor configured `pip.ini` (`PIP_INDEX_URL`) and `~/.npmrc` (`NPM_REGISTRY`) without bypassing proxies or printing/committing credentials.
- **Local CI only (no GitHub Actions):** Keep `.github/workflows/` absent. Validate code changes with `pwsh -NoProfile -File .\scripts\Invoke-LocalCI.ps1` (or the targeted test scripts under `scripts/tests/`, `agents/tests/`, `api/tests/`, `web/`).
- **Navigation:** Start with `.github/repo-index.md`, `QUICKSTART.md`, and `CONTRIBUTING.md`.
