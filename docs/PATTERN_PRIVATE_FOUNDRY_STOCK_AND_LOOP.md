# Implementation Pattern: Private Foundry Stock-and-Loop

> **Audience:** Technical Architects, Platform Engineers, Technical Product Managers, and Security Reviewers  
> **Layer:** Implementation Pattern (concrete Microsoft Foundry + Azure realization of [Outside-in Insights](PATTERN_OUTSIDE_IN_INSIGHTS.md) and [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md); see the [Pattern Guide](PATTERNS.md))

Patterns stay abstract until you pick real models and real network boundaries. When we built this repo to run **Outside-in Insights** inside **Bounded Autonomy** on a private Azure landing zone, we ended up with a repeatable stack you can lift into other workloads.

We call this implementation pattern **Private Foundry Stock-and-Loop**.

The name tells you the three choices that shape the stack:

- **Private:** Zero Public IPs, Private Link across every Azure data plane, Internal Azure Container Apps with mandatory Microsoft Entra ID Built-in Authentication, 100% Managed Identity RBAC (zero API or storage keys), and `deny-internet-outbound` subnet rules. We also call out plainly where outbound web search leaves the Azure compliance boundary.
- **Foundry:** Native **Microsoft Foundry** end to end - `gpt-6.2-sol`, `Microsoft-Decision-1.1`, Microsoft Web IQ (`web_search`), offline Foundry IQ, Foundry Speech Neural HD voices, dual-protocol Foundry Hosted Agents, Microsoft Foundry Routines as the sole scheduler, and default-on Foundry OpenTelemetry GenAI Tracing.
- **Stock-and-Loop:** Durable **Azure Blob Storage stocks** with optimistic ETag atomicity and distributed single-flight leases decoupled across cyclic **Microsoft Agent Framework (`WorkflowBuilder`)** graphs, deterministic Python guardrails, and three nested feedback loops.

---

## Architecture Blueprint

![Private Foundry Stock-and-Loop Architecture Blueprint showing Private App and Identity Boundary, Microsoft Foundry Project with Routines, 5 Dual-Protocol Hosted Workflows, Models and Tracing, Private Data and Offline Knowledge, and the External Azure Compliance Boundary for Microsoft Web IQ](assets/pattern-private-foundry-stock-and-loop-blueprint.png)

*You can also open and edit the native blueprint directly in draw.io or VS Code:* [`docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio`](assets/pattern-private-foundry-stock-and-loop-blueprint.drawio)

Look across the blueprint from left to right. You'll spot three clear boundaries that make security and governance reviews much smoother:

1. **Left column (Private App & Identity):** The owner's browser hits `outside-in-web` over private networking. Entra ID Built-in Authentication (`authConfigs`) blocks unauthenticated traffic before it ever reaches the unprivileged nginx SPA or same-origin `/api/*` proxy to `outside-in-api`. Notice that `outside-in-web` never calls Microsoft Foundry directly - only `outside-in-api` invokes hosted workflows (`invocations 2.0`) or reads/writes Blob Storage (`Entra RBAC`).
2. **Center column (Microsoft Foundry Project + Private Data & Offline Knowledge):** **Microsoft Foundry Routines** drives scheduled background execution over `responses 2.0` (non-blocking background mode), while `outside-in-api` drives interactive triggers (like single-turn feedback or manual runs) over `invocations 2.0`. All five workflows share atomic Azure Blob Storage stocks, while only the strictly offline **Research Author** queries **Offline Foundry IQ** (`outside-in-research-kb` backed by `outside-in-blob-ks`) for prior-story lineage.
3. **Right column (External Compliance Boundary):** A bold double-dashed boundary calls out **Microsoft Web IQ** (`web_search`). Even though traffic reaches Foundry over Private Link, live web search queries leave the Azure compliance boundary to retrieve public web results. Only News Scout and Site Scout can call Web IQ, no confidential or internal data ever enters queries, and Research Author remains completely offline by construction.

---

## Pattern-to-Stack Mapping

Here's how every abstract role from the Business Pattern and Technical Pattern maps onto the concrete tech stack in this repository:

| Pattern Role | Concrete Technology in This Repo | Key Configuration & Boundaries |
| --- | --- | --- |
| **Reasoning, Authoring & Clustering Model** | **Microsoft Foundry (`gpt-6.2-sol`)** | Runs Web IQ discovery sweeps (configurable reasoning effort, default `medium`; companion search `low`), cross-facet development clustering, multi-depth brief authoring, podcast scripting, and `11/20` eval-trend rule synthesis. |
| **Independent Evaluator & Source Vetting Model** | **Microsoft Foundry (`Microsoft-Decision-1.1` via SystemOne API)** | Shared `EvalAgent` (`POST /providers/microsoft/v1/systemone`) grades every workflow's binary yes/no rubric, ranks developments (`0.6 x breadth + 0.4 x novelty`), and vets Trusted Source Scout candidate pages for goal relevance, AI-slop risk, and paraphrased plagiarism. |
| **Curated External Discovery** | **Microsoft Web IQ (Foundry Responses API `web_search`)** | Replaces retired legacy Foundry IQ web KS/KB (`ADR-002`). Filters strictly via `filters.allowed_domains` (auto-chunked at `<= 100` domains per call), returns native `url_citation` annotations + `web_search_call.action.sources`, tracks `tool_usage.web_search.num_requests`, and isolates open companion search into the Companion Candidate Queue. |
| **Offline Prior-Story Memory** | **Offline Foundry IQ (Azure AI Search)** | Strictly offline `azureBlob` Knowledge Source (`outside-in-blob-ks`) and Research KB (`outside-in-research-kb`) paired with `text-embedding-3-large`. Bound **only** to Research Author to link `story_parent_id` continuity without penalizing novelty. |
| **Weekly Audio Synthesis** | **Microsoft Foundry Speech Neural HD / MAI-Voice-2.1** | Rotates 6 regional voices across US (`Andrew`, `Harper`) -> UK (`Sonia`, `Harry`) -> AUS (`Isla`, `Sienna`), inserts explicit spoken transitions and calibrated acoustic pauses between stories, outputs `audio-24khz-160kbitrate-mono-mp3`, and streams via HTTP `206` Range requests. |
| **Cyclic Agent Orchestration** | **Microsoft Agent Framework (`WorkflowBuilder`)** | Five scoped workflows (`news_scout`, `trusted_site_scout`, `research_author`, `podcast_producer`, `feedback_provider`) + shared `EvalAgent` wired as `agent -> [deterministic validator ->] eval` up to **4 cycles** (`max_revisions=3`), passing lightweight storage refs across edges instead of bulky in-memory payloads. |
| **Agent Hosting Runtime** | **Dual-Protocol Microsoft Foundry Hosted Agents** | Packages all 5 workflows (`hosted/entrypoints/*_main.py`, `python_3_14`, SHA256 offline bundles, `azure-ai-agentserver-*` pinned) serving both `responses 2.0.0` (non-blocking background mode returning `< 100ms` to beat 30s caller timeouts) and `invocations 2.0.0` (synchronous API triggers). |
| **Native Background Scheduling** | **Microsoft Foundry Routines (`api-version=v1`)** | Sole scheduler (`scripts/Provision-FoundryRoutines.py`) - ACA Jobs removed completely. Runs News Scout, Site Scout, and Research Author at `*/5 * * * *` UTC (platform 5-minute minimum, `max_items=1`), Podcast Producer Sundays at `0 8 * * 0` UTC, and keeps Feedback Provider strictly event-driven from UI actions. |
| **Durable Stocks, Atomicity & Leases** | **Azure Blob Storage (`outside-in-insights` container)** | Stores Owner Goals, trusted `allowed_domains`, bounded addendums (`<= 20`/agent), Evidence Ledger, Companion Candidate Queue, Developments (FIFO + 3-strike quarantine), briefs, Weekly Top-7 stock & last 4 MP3s, 20-run Eval Trend Stock, notifications (`<= 100`), and traces (`<= 200`). Enforces ETag optimistic concurrency (`update_json`) and `300s` single-flight leases via Entra RBAC. |
| **Deterministic Code Guardrails** | **Network-Free Python Modules (`helpers/`)** | `citation_validator.py` (claim-to-evidence + trusted URL verification before Decision-1.1), `web_search_client.py` (`url_citation` + `allowed_domains` filter), `web_crawler.py` (5-gram verbatim plagiarism floor: `>= 45%` high, `>= 22%` medium), `site_trust.py` (strict `.gov`, Fortune 500 TLS Org <-> SEC EDGAR match, depth `<= 1`, cap `<= 10`/parent). |
| **Private Web & API Delivery** | **Internal Azure Container Apps (`outside-in-web` + `outside-in-api`)** | Replaces Static Web App + Functions (`ADR-001`) with a single private HTTPS origin, zero Public IPs, zero Azure Policy exemptions, pinned `Consumption` workload profile, mandatory Entra ID Built-in Auth (`authConfigs`), unprivileged nginx `:8080`, FastAPI `:8000`, HTTP `206` audio streaming, and SSRF guard (`api/app/security.py`). |
| **Executive Editorial UI** | **Botanical Folio (React 19 + TypeScript + Vite)** | WCAG AAA low-vision design across Day, Night, and High-Contrast themes; self-hosted Literata + Atkinson Hyperlegible variable fonts (zero external CDNs); 4-tab reader (`2 Sentences \| 2 Paragraphs \| 2 Pages \| References`); single-turn feedback; Goals & Loops drawer; one-click eval-trend Acknowledge/Revert. |
| **Observability & Governance** | **Microsoft Foundry Tracing (OpenTelemetry GenAI)** | Enabled by default on Azure deploy (`enable_foundry_tracing=true`), exporting MAF workflow, `web_search`, and `Microsoft-Decision-1.1` spans over Private Link (AMPLS) into Application Insights and **Microsoft Foundry Portal -> Tracing** (preserving `_FoundryEnrichmentSpanProcessor`). |
| **IaC & Release Discipline** | **Terraform + Local CI (`Invoke-LocalCI.ps1`)** | Reuses shared private Azure landing-zone resources with zero GitHub Actions workflows. Local CI gates secret hygiene (`Test-SecretHygiene.ps1`), `ruff`, `pytest`, Hosted Agent SHA256 verification, TypeScript/Vitest/Vite build, `npm audit`, and `terraform validate`. |

---

## Five Engineering Decisions You Can Reuse

When you adapt this blueprint for your own Azure environment, five concrete decisions from this repo will save you the most rework.

### 1. Dual-Protocol Hosted Agents With Non-Blocking Background Mode

Foundry Routines enforces a **30-second downstream HTTP timeout** when calling a hosted agent. Real multi-cycle research drafts and neural TTS podcast runs can easily take 30 to 370 seconds. If `POST /responses` runs synchronously, scheduled runs will time out even while work finishes cleanly in the background.

Our `DualProtocolHostedAgentHost` (`helpers/hosted_entrypoint.py`) handles both callers on one codebase:
- `/responses` (`2.0.0`) accepts the scheduled trigger and defers workflow execution inside `TextResponse`'s async callable so `response.created` returns in under 100 ms.
- `/invocations` (`2.0.0`) stays synchronous for interactive `outside-in-api` calls like single-turn feedback.
- Paired with `300s` Blob Storage single-flight leases and zero-token idle no-ops, `*/5 * * * *` Foundry Routines ticks can run continuously with zero overlapping state corruption and zero separate Container Apps Jobs to maintain.

### 2. Direct Foundry `web_search` With Deterministic Code Provenance (ADR-002)

Early prototypes routed web discovery through a Foundry IQ `web` knowledge source. Moving discovery directly to **Microsoft Foundry Responses API `web_search`** (Microsoft Web IQ) simplified the stack and gave us exact control over `filters.allowed_domains` (chunked at `<= 100` domains per call), native `url_citation` annotations, and `tool_usage.web_search.num_requests` cost tracking.

Two rules keep this safe for enterprise teams:
1. Plain Python code (`web_search_client.py`) drops every claim whose URL isn't backed by a native `url_citation` annotation on an active trusted domain before anything reaches the Evidence Ledger.
2. We call out the **Azure compliance boundary** openly. Web IQ calls reach Foundry over Private Link, and Web IQ then queries public web indexes outside Azure's compliance boundary. That means you shouldn't put confidential data in Owner Goals sent to Web IQ, and Research Author stays strictly offline against Blob Storage and offline Foundry IQ.

### 3. Internal Azure Container Apps Over Static Web Apps + Functions (ADR-001)

Enterprise Azure landing zones often ban Public IPs and trigger policy exemptions on public Static Web App + Functions layouts. Running the SPA and FastAPI backend on two **Internal Azure Container Apps** (`outside-in-web` + `outside-in-api`) gives you a single private HTTPS origin with zero Public IPs, zero policy exemptions, native **Microsoft Entra ID Built-in Auth (`authConfigs`)**, same-origin `/api/*` routing, and clean HTTP `206 Partial Content` streaming for weekly MP3 audio.

### 4. Deterministic Floors Paired With `Microsoft-Decision-1.1`

Across pre-publication evaluation and Trusted Source Scout candidate screening, we don't ask a generative model to grade its own work, and we don't ask *any* model to do a mechanical check that code can enforce cleanly:
- **Research briefs & Podcast Trends to Watch:** `citation_validator.py` checks every sentence's evidence IDs and trusted URLs in code *before* `Microsoft-Decision-1.1` grades format, tone, goals, and addendum compliance.
- **Candidate domain screening:** `web_crawler.py` enforces a non-waivable 5-gram shingle overlap floor (`>= 45%` forces high plagiarism risk; `>= 22%` elevates low to medium) alongside `Microsoft-Decision-1.1` scoring goal relevance, AI-slop risk, and paraphrased plagiarism.

### 5. Default-On Private Observability Without Key Sprawl

Long-running agents that fail silently will erode trust fast. Enabling OpenTelemetry GenAI tracing by default over Private Link (AMPLS) sends MAF workflow spans and `Microsoft-Decision-1.1` verdicts straight into **Microsoft Foundry Portal -> Tracing** so you can inspect every run. At the same time, 100% Managed Identity RBAC (`storage_use_azuread=true`, zero API keys, zero storage keys) keeps secret rotation off your backlog.

---

## Adapting Private Foundry Stock-and-Loop to Your Domain

If you want to reuse this blueprint for regulatory watch or competitive intelligence, you'll notice how little of the chassis actually changes:

| Keep Unchanged (The Reusable Chassis) | Swap for Your Domain |
| --- | --- |
| Dual-protocol Foundry Hosted Agents + Foundry Routines native scheduling | **Owner Goals (`goals[]`)** and initial trusted `allowed_domains` |
| Azure Blob Storage stocks (`update_json` ETag atomicity, `300s` leases, FIFO backoff + 3-strike quarantine) | **Per-workflow rubrics (`EVAL_INSTRUCTIONS`)** and deterministic domain validators |
| `gpt-6.2-sol` + `Microsoft-Decision-1.1` maker-checker split + `11/20` eval-trend adaptation loop | **Ranking weights** (replace `0.6 x breadth + 0.4 x novelty` with your domain's priority formula) |
| Offline synthesis isolation (Storage + offline Foundry IQ Blob KB only) | **Delivery channel** (keep the Botanical Folio SPA + weekly audio, or expose structured JSON briefs to downstream enterprise agents) |
| Internal ACA + Entra ID Built-in Auth + Private Link + Foundry Tracing + Terraform IaC | **Compliance data classification review** before adding any non-public query terms to Web IQ |

---

## Deep-Dive Technical References

- **[`docs/ARCHITECTURE.md`](ARCHITECTURE.md):** Full Hub-and-Spoke Private Link network topology, ADR-001 (Internal ACA), ADR-002 (Web IQ `web_search` Phase 0 lab validation & compliance caveats), and Entra RBAC matrix.
- **[`docs/TECHNICAL_PLAYBOOK.md`](TECHNICAL_PLAYBOOK.md):** Component-by-component guide (`T-01`..`T-20`) covering exact SDK pins, configuration knobs, and alternatives replaced.
- **[`docs/DESIGN_PHILOSOPHY.md`](DESIGN_PHILOSOPHY.md):** Systems Thinking stocks, flows, schedules, and the anti-pattern remediation ledger.
- **[`QUICKSTART.md`](../QUICKSTART.md):** Run locally in 2 minutes against Microsoft Foundry or deploy cleanly into a private Azure environment.
