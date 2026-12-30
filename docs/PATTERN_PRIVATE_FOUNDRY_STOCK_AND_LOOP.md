# Implementation Pattern: Private Foundry Stock-and-Loop

> **Audience:** Solution Architects, Platform Engineers, Technical Product Managers, and Security Reviewers  
> **Umbrella Theme:** *Persistent, Proactive Agents for Enterprise Business Processes — realized on GA Microsoft Agent Framework Hosted Agents and Microsoft Foundry Routines*  
> **Layer:** 3 — Foundry Implementation Pattern (concrete Microsoft Foundry + Azure realization of [Outside-in Insights to Action](PATTERN_OUTSIDE_IN_INSIGHTS.md) and [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md); see the [Pattern Guide](PATTERNS.md))

Patterns stay abstract until you pick real models, real runtimes, and real network boundaries. When we built this repository to run **Outside-in Insights to Action** inside **Bounded Autonomy** on a private Azure landing zone, we arrived at a repeatable reference stack you can lift into other persistent enterprise processes.

We call this implementation pattern **Private Foundry Stock-and-Loop**.

The name captures the three architectural choices that shape the stack:

- **Private:** Zero Public IPs, Private Link across every Azure PaaS data plane, Internal Azure Container Apps with mandatory Microsoft Entra ID Built-in Authentication (`authConfigs`), 100% Managed Identity RBAC (zero API or storage keys), and `deny-internet-outbound` subnet rules. We also mark plainly where outbound web search leaves the Azure compliance boundary (`ADR-002`) — and keep both **Research Author** and **Action Agent** strictly offline.
- **Foundry:** Native **Microsoft Foundry** end to end — `gpt-6.2-sol`, `Microsoft-Decision-1.1`, Microsoft Web IQ (Responses API `web_search`), offline Foundry IQ, Foundry Speech Neural HD / `MAI-Voice-2.1` voices, **6 dual-protocol GA Hosted Agents** built with **Microsoft Agent Framework (`WorkflowBuilder`)**, **5 Microsoft Foundry Routines** as the **sole scheduler** (Azure Container Apps Jobs completely removed), and default-on Foundry OpenTelemetry GenAI Tracing under **Microsoft Foundry governance**. Following the December 1, 2026 retirement of legacy visual Workflow Agents, this MAF Hosted Agents + Foundry Routines topology follows Microsoft's recommended production path and provides a clean stepping stone toward **Foundry Autopilot** blueprints.
- **Stock-and-Loop:** Durable **Azure Blob Storage stocks** (including `personas/` and `actions/` stocks plus real offline `.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`, and SharePoint `.html` artifacts) with optimistic ETag atomicity and `300s` distributed single-flight leases, decoupled across 6 cyclic MAF graphs, deterministic Python guardrails, HITL approval commits, and three nested feedback loops.

---

## Architecture Blueprint

![Private Foundry Stock-and-Loop Architecture Blueprint showing Private App and Identity Boundary, Microsoft Foundry Project with 5 Routines, 6 Dual-Protocol Hosted Workflows, Models and Tracing, Private Data and Offline Knowledge with Personas and Action Artifacts, and the External Azure Compliance Boundary for Microsoft Web IQ](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.png?raw=true)

*You can also open and edit the native blueprint directly in draw.io or VS Code:* [`docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio`](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio)

Look across the blueprint from left to right. Three clean boundaries keep security, networking, and governance reviews straightforward:

1. **Left column (Private App & Identity — Zero Public IPs):** The owner's browser reaches `outside-in-web` over private networking. Entra ID Built-in Authentication (`authConfigs`) blocks unauthenticated requests before they ever reach the unprivileged nginx Botanical Folio SPA (`Today's News`, `Weekly Podcast`, `Trusted Sites`, and **`Actions Already Taken`** with the live **`M365WorkspaceViewer`**) or the same-origin `/api/*` proxy to `outside-in-api`. Notice that `outside-in-web` never calls Microsoft Foundry directly — only `outside-in-api` invokes hosted workflows (`invocations 2.0`), serves authenticated artifact downloads / HTTP `206` MP3 streams, or reads/writes Blob Storage via Entra RBAC.
2. **Center column (Microsoft Foundry Project + Private Data & Offline Knowledge):** **5 Microsoft Foundry Routines** (`api-version=v1`) act as the sole background scheduler over `responses 2.0` (non-blocking background mode), while `outside-in-api` handles synchronous interactive calls (single-turn feedback, on-demand runs, action reviews) over `invocations 2.0`. All **6 dual-protocol Hosted Workflows** share atomic Azure Blob Storage stocks (including `personas/` workspaces, `actions/` queues, and generated binary artifacts), while only the strictly offline **Research Author** queries **Offline Foundry IQ** (`outside-in-research-kb` backed by `outside-in-blob-ks`) for prior-story lineage.
3. **Right column (External Compliance Boundary):** A bold dashed boundary isolates **Microsoft Web IQ** (`web_search`). Even though traffic reaches Foundry over Private Link, live web search queries leave the Azure compliance boundary to retrieve public web results. Only **News Scout** and **Trusted Source Scout** call Web IQ, zero confidential data enters queries, and both **Research Author** and **Action Agent** stay strictly offline by construction (`OUTSIDE_IN_ALLOW_DIRECT_INTERNET="false"`).

---

## The Six Dual-Protocol Hosted Agents & Five Foundry Routines

Every agent runs `python_3_14` with SHA256-verified offline bundles (`hosted/azure.yaml.template`, `hosted/entrypoints/*_main.py`) exposing both `responses 2.0.0` (non-blocking background mode for scheduled Routines) and `invocations 2.0.0` (synchronous API triggers). **Azure Container Apps Jobs (`infra/jobs.tf`, `job_runner.py`) are completely removed.**

| # | Hosted Agent (`hosted/azure.yaml.template`) | Workflow Source (`agents/src/outside_in_agents/`) | Foundry Routine (`scripts/Provision-FoundryRoutines.py`) | Network Posture & Core Role |
| --- | --- | --- | --- | --- |
| 1 | `outside-in-news-scout` | `news_scout_workflow.py` | `outside-in-news-scout-routine` (`*/5 * * * *` UTC, `{"max_items": 1}`, 24h facet cooldown) | Foundry PE -> Web IQ (`<= 100` `allowed_domains` chunked) + 1 open companion search -> Evidence Ledger & Companion Candidate Queue |
| 2 | `outside-in-trusted-site-scout` | `trusted_site_scout_workflow.py` | `outside-in-trusted-site-scout-routine` (`*/5 * * * *` UTC, `{"max_items": 1}`) | Foundry PE + Blob (no direct Internet) -> `Decision-1.1` + 5-gram floor candidate vetting & bounded `.gov`/Fortune 500/parent auto-trust |
| 3 | `outside-in-research-author` | `research_author.py` | `outside-in-research-author-routine` (`*/5 * * * *` UTC, `{"max_items": 1}`) | **Strictly Offline** (Blob + offline Foundry IQ `outside-in-research-kb` only) -> cross-facet clustering, `story_parent_id` linking, 4-depth brief drafting gated by `citation_validator.py` |
| 4 | `outside-in-podcast-producer` | `podcast_producer.py` | `outside-in-podcast-producer-routine` (`0 8 * * 0` UTC Sundays) | Foundry PE (LLM + Speech HD TTS) + Blob -> Top-7 re-rank (`novelty x breadth`), citation-validated *Trends to Watch*, 6 rotating US/UK/AUS Neural HD / `MAI-Voice-2.1` voices, retains 4 MP3s |
| 5 | `outside-in-action-agent` | `action_agent_workflow.py` | `outside-in-action-agent-routine` (`*/5 * * * *` UTC, `{"max_items": 1}`) | **Strictly Offline** (Blob Storage only — zero `web_search` or Internet) -> evaluates eligible stories & weekly *Trends to Watch* across 3 Crestline personas (round-robin), gated by `action_validator.py` -> `Decision-1.1`, materializes offline `.pptx`/`.docx`/`.ics`/`.eml`/`.md`/`.html` artifacts |
| 6 | `outside-in-feedback-provider` | `feedback_provider.py` | **Event-driven** *(never a scheduled Routine; invoked synchronously via `invocations 2.0` from UI)* | Foundry PE + Blob -> validates single-turn owner steering on any article, site, podcast, or action; prevents redundant/conflicting/goal-drifting rules; persists live instruction addendums |

---

## Pattern-to-Stack Mapping

Here is how every abstract role from the Business Pattern and Technical Pattern maps onto the concrete tech stack in this repository:

| Pattern Role | Concrete Technology in This Repo | Key Configuration & Boundaries |
| --- | --- | --- |
| **Reasoning, Authoring & Action Synthesis Model** | **Microsoft Foundry (`gpt-6.2-sol`)** | Runs Web IQ sweeps (default `medium` reasoning; companion search `low`), cross-facet development clustering, multi-depth brief authoring, podcast scripting, persona action drafting, and `11/20` eval-trend rule synthesis. |
| **Independent Evaluator & Source Vetting Model** | **Microsoft Foundry (`Microsoft-Decision-1.1` via SystemOne API)** | Shared `EvalAgent` (`POST /providers/microsoft/v1/systemone`) grades every workflow's binary rubric (up to 4 cycles), ranks developments (`0.6 x breadth + 0.4 x novelty`), vets Trusted Source Scout candidates, and validates Action Agent role relevance and HITL draft framing. |
| **Curated External Discovery** | **Microsoft Web IQ (Foundry Responses API `web_search`)** | Replaces retired legacy Foundry IQ web KS/KB (`ADR-002`). Filters strictly via `filters.allowed_domains` (auto-chunked `<= 100` domains/call), returns native `url_citation` annotations + `web_search_call.action.sources`, tracks `tool_usage.web_search.num_requests`, and isolates non-trusted domains into the Companion Candidate Queue. |
| **Offline Prior-Story Memory** | **Offline Foundry IQ (Azure AI Search)** | Strictly offline `azureBlob` Knowledge Source (`outside-in-blob-ks`) and Research KB (`outside-in-research-kb`) paired with `text-embedding-3-large`. Bound **only** to Research Author to link `story_parent_id` continuity without penalizing novelty. |
| **Weekly Audio Synthesis** | **Microsoft Foundry Speech Neural HD / `MAI-Voice-2.1`** | Rotates 6 voices across US (`Andrew`, `Harper`) -> UK (`Sonia`, `Harry`) -> AUS (`Isla`, `Sienna`), inserts explicit spoken transitions and acoustic pauses between stories, outputs `audio-24khz-160kbitrate-mono-mp3`, and streams via HTTP `206` Range requests. |
| **Cyclic Agent Orchestration** | **Microsoft Agent Framework (`WorkflowBuilder`)** | **6 scoped workflows** (`news_scout`, `trusted_site_scout`, `research_author`, `podcast_producer`, `action_agent`, `feedback_provider`) + shared `EvalAgent` wired as `agent -> [deterministic validator ->] eval` up to **4 cycles** (`max_revisions=3`), passing lightweight storage refs across edges. |
| **Agent Hosting & Native Scheduling** | **6 Dual-Protocol Foundry Hosted Agents + 5 Foundry Routines (`api-version=v1`)** | Sole scheduling and hosting layer (`hosted/azure.yaml.template`, `scripts/Provision-FoundryRoutines.py`). Zero ACA Jobs (`infra/jobs.tf`, `job_runner.py` removed). Aligns with Dec 2026 MAF Hosted Agents guidance and provides a clean trajectory toward **Foundry Autopilot** blueprints. |
| **Durable Stocks, Atomicity & Leases** | **Azure Blob Storage (`outside-in-insights` container)** | Stores Owner Goals, trusted `allowed_domains`, bounded addendums (`<= 20`/agent), Evidence Ledger, Companion Candidate Queue, Developments (FIFO + 3-strike quarantine), briefs, Weekly Top-7 & last 4 MP3s, **`personas/profiles.json` & `personas/{id}/workspace.json`**, **`actions/reviews/`, `actions/items/`, `actions/artifacts/{action_id}/{filename}`**, `eval_trends/*`, `workflow_heartbeats/*`, notifications (`<= 100`), and traces (`<= 200`). Enforces ETag optimistic concurrency (`update_json`) and `300s` single-flight leases via Entra RBAC. |
| **Deterministic Code Guardrails** | **Network-Free Python Modules (`helpers/`)** | `citation_validator.py` (brief & podcast claim/URL checks), **`action_validator.py`** (citations, valid M365 contacts/channels/SharePoint libraries, conflict-free weekday calendar slots, zero meta-demo words, payload completeness before `Decision-1.1`), `web_search_client.py` (`url_citation` + `allowed_domains`), `web_crawler.py` (5-gram plagiarism floor: `>= 45%` high, `>= 22%` medium), `site_trust.py` (`.gov`, Fortune 500 TLS <-> `.gov`, `depth <= 1`, `<= 10`/parent). |
| **Offline Real Work-Product Generation** | **Deterministic Python Builders (`helpers/action_artifacts.py`)** | Generates real files 100% offline inside the private container (zero network calls): `.pptx` (`python-pptx` 16:9 decks), `.docx` (`python-docx` proposals/memos), `.ics` (RFC 5545 invites), `.eml` (RFC 5322 `X-Unsent: 1` Outlook drafts auto-attaching companion `.pptx`/`.docx`), Teams `.md` channel posts, and self-contained zero-script SharePoint `.html` pages. |
| **Private Web, API & HITL Commit Surface** | **Internal Azure Container Apps (`outside-in-web` + `outside-in-api`)** | Zero Public IPs, zero Azure Policy exemptions (`ADR-001`), mandatory Entra ID Built-in Auth (`authConfigs`), unprivileged nginx `:8080`, FastAPI `:8000` with **`api/app/routers/actions.py`** (persona workspaces, `PATCH /api/actions/{id}` atomic binary regeneration on inline edit, `POST /api/actions/{id}/approve` atomic workspace commit, `GET /api/actions/{id}/artifact` authenticated download with `nosniff` + sanitized filename + sandboxed HTML CSP), HTTP `206` audio streaming, and SSRF guard (`api/app/security.py`). |
| **Executive Editorial & Action UI** | **Botanical Folio (React 19 + TypeScript + Vite)** | WCAG AAA Day, Night, and High-Contrast themes; self-hosted Literata + Atkinson Hyperlegible variable fonts (zero external CDNs); 4-tab reader (`2 Sentences \| 2 Paragraphs \| 2 Pages \| References`); **`Actions Already Taken`** (`ActionsAlreadyTakenPage.tsx`, `ActionCard.tsx`) with 3-persona Crestline switcher, inline previews, downloads, Approve/Edit/Dismiss, live **`M365WorkspaceViewer.tsx`** (Outlook Mail, Teams Chat, Outlook Calendar, SharePoint), single-turn feedback on every item, and Goals & Loops drawer with one-click Acknowledge/Revert. |
| **Observability & Governance** | **Microsoft Foundry Tracing (OpenTelemetry GenAI)** | Enabled by default on Azure deploy (`enable_foundry_tracing=true`), exporting MAF workflow, `web_search`, and `Microsoft-Decision-1.1` spans over Private Link (AMPLS) into Application Insights and **Microsoft Foundry Portal -> Tracing** (preserving `_FoundryEnrichmentSpanProcessor`) under **Microsoft Foundry governance**. |
| **IaC & Release Discipline** | **Terraform + Local CI (`Invoke-LocalCI.ps1`)** | Reuses shared private Azure landing-zone resources with zero GitHub Actions workflows and zero new PaaS resources required for Action Agent. Local CI gates secret hygiene (`Test-SecretHygiene.ps1`), `ruff`, `pytest`, Hosted Agent SHA256 verification, TypeScript/Vitest/Vite build, `npm audit`, and `terraform validate`. |

---

## Six Engineering Decisions You Can Reuse

When adapting this blueprint to your own Azure environment, six concrete decisions from this repository save the most rework:

### 1. Dual-Protocol Hosted Agents With Non-Blocking Background Mode (Sole Scheduler)

Foundry Routines enforces a **30-second downstream HTTP timeout** when invoking a hosted agent, whereas active multi-cycle synthesis, TTS podcast, or action-drafting runs take 30 to 370 seconds. Our `DualProtocolHostedAgentHost` (`helpers/hosted_entrypoint.py`) serves both callers from one codebase:
- `/responses` (`2.0.0`) accepts all **5 scheduled Foundry Routines** and defers workflow execution inside `TextResponse`'s async callable so `response.created` returns in under 100 ms.
- `/invocations` (`2.0.0`) stays synchronous for interactive `outside-in-api` triggers (single-turn feedback, on-demand persona reviews, manual runs).
- Combined with `300s` Blob Storage single-flight leases and zero-token idle no-ops, Foundry Routines runs cleanly as the **sole scheduler** with zero Azure Container Apps Jobs to maintain.

### 2. Direct Foundry `web_search` With Explicit Compliance Isolation (`ADR-002`)

Moving web discovery directly to **Microsoft Foundry Responses API `web_search`** (Microsoft Web IQ) gives exact `filters.allowed_domains` control (chunked at `<= 100` domains/call), native `url_citation` annotations, and `tool_usage.web_search.num_requests` tracking:
1. `web_search_client.py` drops any claim whose URL is not backed by a native `url_citation` on an active trusted domain before persisting to the Evidence Ledger.
2. We call out the **Azure compliance boundary** openly: Web IQ queries reach Foundry over Private Link and execute public web searches outside Azure's compliance boundary. Keep confidential data out of Owner Goals, and keep both **Research Author** and **Action Agent** strictly offline against Blob Storage (plus offline Foundry IQ for Research Author only).

### 3. Strictly Offline Action Drafting & Atomic Artifact Regeneration (`DESIGN_PERSONA_ACTION_AGENT.md`)

Generating `.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`, and SharePoint `.html` deliverables in pure Python (`helpers/action_artifacts.py`) inside the private zero-Public-IP container keeps external dependencies zero and guarantees auditability:
- Every `.eml` draft (`X-Unsent: 1`) automatically attaches companion `.pptx`/`.docx` binaries produced in the same review.
- When a human edits a draft inline (`PATCH /api/actions/{action_id}` in `api/app/routers/actions.py`), the API regenerates the real binary blob atomically before approval.
- Clicking **Approve** (`POST /api/actions/{action_id}/approve`) atomically commits the approved item into the persona's `personas/{persona_id}/workspace.json` so **`M365WorkspaceViewer`** reflects the sent email, Teams post, booked calendar event, or published SharePoint advisory immediately.
- Authenticated downloads (`GET /api/actions/{action_id}/artifact`) enforce `X-Content-Type-Options: nosniff`, sanitized filenames, and sandboxed CSP for HTML previews.

### 4. Internal Azure Container Apps Over Static Web Apps + Functions (`ADR-001`)

Running the Botanical Folio SPA (`outside-in-web`) and FastAPI backend (`outside-in-api`) on two **Internal Azure Container Apps** delivers a single private HTTPS origin with zero Public IPs, zero Azure Policy exemptions, mandatory **Microsoft Entra ID Built-in Auth (`authConfigs`)**, same-origin `/api/*` routing, authenticated binary artifact downloads, and clean HTTP `206 Partial Content` streaming for weekly MP3 audio.

### 5. Deterministic Floors Paired With `Microsoft-Decision-1.1`

Across every quality gate, plain Python enforces mechanical invariants before `Microsoft-Decision-1.1` grades nuance:
- **Research briefs & Podcast *Trends to Watch*:** `citation_validator.py` verifies claim-to-evidence IDs and trusted URLs before `Decision-1.1`.
- **Prepared persona actions:** `action_validator.py` verifies source `evidence_id` grounding, known M365 contacts/channels/SharePoint libraries, conflict-free weekday calendar slots, zero meta-demo words, and payload completeness before `Decision-1.1` — with exponential backoff (`15m -> 60m -> 240m`) and 3-strike quarantine (`action_review_quarantined`).
- **Candidate domain screening:** `web_crawler.py` enforces a non-waivable 5-gram shingle overlap floor (`>= 45%` high; `>= 22%` medium) alongside `Decision-1.1` scoring goal relevance, AI-slop risk, and paraphrased plagiarism.

### 6. Default-On Private Observability & Zero Key Sprawl

OpenTelemetry GenAI tracing exports MAF workflow, `web_search`, and `Microsoft-Decision-1.1` spans by default over Private Link (AMPLS) into Application Insights and **Microsoft Foundry Portal -> Tracing** across all 6 hosted agents. Paired with 100% Managed Identity RBAC (`storage_use_azuread=true`, zero API or storage keys), teams get full run-level auditability without secret rotation debt.

---

## Adapting Private Foundry Stock-and-Loop to Your Domain

Notice how little of the reusable chassis changes when you lift this stack into another enterprise process:

| Keep Unchanged (The Reusable Chassis) | Swap for Your Domain |
| --- | --- |
| 6 dual-protocol MAF Hosted Agents + 5 Foundry Routines native scheduling | **Owner Goals (`goals[]`)**, initial trusted `allowed_domains`, and **Persona profiles (`personas/profiles.json`)** |
| Azure Blob Storage stocks (`update_json` ETag atomicity, `300s` leases, round-robin fairness, `15m -> 60m -> 240m` backoff + 3-strike quarantine) | **Per-workflow rubrics (`EVAL_INSTRUCTIONS`)**, eligibility thresholds, and deterministic domain validators |
| `gpt-6.2-sol` + `Microsoft-Decision-1.1` maker-checker split + `11/20` eval-trend adaptation loop | **Ranking weights** (`0.6 x breadth + 0.4 x novelty`) and domain-specific artifact templates (`.pptx`/`.docx`/`.ics`/`.eml`) |
| Dual offline isolation for synthesis (`Research Author`) and action drafting (`Action Agent`) | **Commit target** (keep simulated `M365WorkspaceViewer` for safe demos, or swap `POST /api/actions/{id}/approve` to Graph / CRM / ticketing connectors behind the same HITL approval gate) |
| Internal ACA + Entra ID Built-in Auth + Private Link + Foundry Tracing + Terraform IaC | **Compliance data classification review** before placing any non-public terms in Web IQ queries |

---

## Deep-Dive Technical References

- **[`docs/DESIGN_PERSONA_ACTION_AGENT.md`](DESIGN_PERSONA_ACTION_AGENT.md):** Persona Action Agent architecture, Crestline Specialty Insurance 3-persona workspaces, offline artifact builders, REST API (`api/app/routers/actions.py`), and `Actions Already Taken` UX spec.
- **[`docs/ARCHITECTURE.md`](ARCHITECTURE.md):** Full Hub-and-Spoke Private Link network topology, ADR-001 (Internal ACA), ADR-002 (Web IQ `web_search` validation & compliance boundary), and Entra RBAC matrix.
- **[`docs/TECHNICAL_PLAYBOOK.md`](TECHNICAL_PLAYBOOK.md):** Component-by-component guide (`T-01`–`T-21`) covering exact SDK pins, configuration knobs, and alternatives replaced.
- **[`docs/DESIGN_PHILOSOPHY.md`](DESIGN_PHILOSOPHY.md):** Systems Thinking stocks, flows, schedules, and anti-pattern remediation ledger.
- **[`QUICKSTART.md`](../QUICKSTART.md):** Run locally in 2 minutes against Microsoft Foundry or deploy privately into Azure.
