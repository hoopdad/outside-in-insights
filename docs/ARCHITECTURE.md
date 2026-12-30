# Outside-in Insights — Architecture & Networking Design

> **Public Repository Hygiene Notice:** Every Azure subscription ID, region, resource name, hostname, IP address, and principal ID in this document uses generic placeholders (for example `<subscription-id>`, `<azure-region>`, `<your-foundry-account>`, `<hub-dns-resolver-ip>`). Populate real environment values exclusively in gitignored local files (`.env`, `infra/terraform.tfvars`).

---

## 1. System Overview

**Outside-in Insights** implements **persistent, proactive agents** (*human-led, agent-operated*, *HITL by design*) on **Microsoft Foundry**, uniting three reusable patterns ([Pattern Guide](PATTERNS.md): Business Pattern → Technical Pattern → Foundry Implementation Pattern). Six specialized AI agents collaborate across six **Microsoft Agent Framework (MAF)** cyclic workflows deployed as GA dual-protocol **Foundry Hosted Agents** (Microsoft's recommended path following the Dec 1, 2026 retirement of visual Workflow Agents, positioning teams cleanly for Foundry Autopilot blueprints), pairing live reasoning models (`gpt-6.2-sol`) and **Microsoft Web IQ** (via Foundry Responses API `web_search` over the Foundry private endpoint) with deterministic code validators and a quality gate (**`Microsoft-Decision-1.1`** / `Decision-1.1`), strictly offline grounded knowledge retrieval (**Foundry IQ** `azureBlob` `outside-in-blob-ks` / `outside-in-research-kb`), strictly offline role-aware persona action and real artifact generation (**`ActionAgent`** — see [**Persona Action Agent Design Spec**](DESIGN_PERSONA_ACTION_AGENT.md)), **5 Microsoft Foundry Routines** as the sole native scheduler (legacy ACA Jobs `infra/jobs.tf` and `job_runner.py` were completely deleted), durable state and instruction addendums (**Azure Blob Storage**), and a private single-page web experience (**Internal Azure Container Apps**).

> **Live Model Requirement:** Running Outside-in Insights always requires live Microsoft Foundry LLMs (`OUTSIDE_IN_AGENT_MODE=real`, validated at API startup and enforced by Terraform). There is no fake or stub runtime mode for the application; deterministic mock fixtures (including a fake Responses client) exist strictly for isolated automated `pytest` unit tests.

### High-Level Architecture

```mermaid
flowchart TB
    subgraph Access["Enterprise Private Access"]
        Browser["User Browser"]
        NetAccess["Corporate VPN / ExpressRoute<br/>or VNet Jump Host / Azure Bastion"]
        EntraAuth["Microsoft Entra ID<br/>ACA Built-in Auth on outside-in-web"]
        Browser --> NetAccess
        Browser -.->|Entra ID OIDC sign-in| EntraAuth
    end

    subgraph AzureNet["Azure Hub-and-Spoke VNet"]
        subgraph ACAEnv["Internal ACA Environment"]
            Web["outside-in-web (nginx :8080)<br/>VNet HTTPS + Entra ID Built-in Auth<br/>Private IP: aca-private-static-ip<br/>SPA and Same-Origin /api Proxy"]
            API["outside-in-api (FastAPI + MAF :8000)<br/>Environment-Internal Ingress Only<br/>UAMI: outside-in-id"]
            Web -->|Internal mesh /api| API
        end

        subgraph Workflows["6 MAF Workflows (Dual-Protocol Foundry Hosted Agents: responses 2.0.0 + invocations 2.0.0)"]
            W1["News Scout Workflow<br/>Responses web_search + Decision-1.1"]
            W2["Trusted Source Scout<br/>Site Scout + Decision-1.1 Quality Vetting"]
            W3["Research Author Workflow<br/>Offline Cluster/Draft + Citation Check + Decision-1.1"]
            W4["Feedback Provider Workflow<br/>Feedback Provider + Decision-1.1 (Event-Driven)"]
            W5["Podcast Producer Workflow<br/>Weekly Top-7 Re-rank + Trends + Speech TTS"]
            W6["Action Agent Workflow<br/>Offline Persona Next Steps + Real Artifacts + Decision-1.1"]
        end

        subgraph PrivateServices["Private Link Azure Services"]
            Foundry["Microsoft Foundry Account<br/>Project: outside-in-insights<br/>gpt-6.2-sol + Responses API web_search (Web IQ)<br/>Microsoft-Decision-1.1, text-embedding-3-large, Speech HD<br/>5 Foundry Routines (*/5 * * * * &amp; 0 8 * * 0 UTC)"]
            Search["Foundry IQ (Azure AI Search — Offline Only)<br/>Blob KS: outside-in-blob-ks<br/>Research KB: outside-in-research-kb<br/>(Legacy web KS/KB retired)"]
            Blob["Azure Storage Account<br/>Container: outside-in-insights<br/>publicNetworkAccess Disabled"]
            ACR["Azure Container Registry<br/>Private Pull via AcrPull"]
            KV["Azure Key Vault<br/>Private Link"]
        end
    end

    NetAccess -->|Private HTTPS via web-fqdn| Web
    EntraAuth -.->|ACA Built-in Auth| Web
    API -->|invocations 2.0.0 / local MAF| W1
    API -->|invocations 2.0.0 / local MAF| W2
    API -->|invocations 2.0.0 / local MAF| W3
    API -->|invocations 2.0.0 / local MAF| W4
    API -->|invocations 2.0.0 / local MAF| W5
    API -->|invocations 2.0.0 / local MAF| W6
    Foundry -.->|Foundry Routines: invoke_agent_responses_api background mode| W1
    Foundry -.->|Foundry Routines: invoke_agent_responses_api background mode| W2
    Foundry -.->|Foundry Routines: invoke_agent_responses_api background mode| W3
    Foundry -.->|Foundry Routines: invoke_agent_responses_api background mode| W5
    Foundry -.->|Foundry Routines: invoke_agent_responses_api background mode| W6
    W1 -->|Responses web_search + MI inference| Foundry
    W2 -->|Decision-1.1 + MI inference| Foundry
    W3 -->|Blob KB offline| Search
    W3 -->|MI inference| Foundry
    W4 -->|MI inference| Foundry
    W5 -->|MI inference + Speech TTS| Foundry
    W6 -->|MI inference| Foundry
    W1 -->|Evidence Ledger + Companion Candidates| Blob
    W2 -->|Trusted allowed_domains + Candidate Queue| Blob
    W3 -->|Developments + Research briefs| Blob
    W4 -->|Goals, addendums| Blob
    W5 -->|Weekly Top-7 episodes + MP3| Blob
    W6 -->|Persona actions + .pptx/.docx/.ics/.eml| Blob
    Search -->|MI indexing| Blob
    Web -.->|Image pull| ACR
    API -.->|Image pull| ACR
    API -.->|Optional secrets| KV
```

### Discovery-to-Briefing Data Flow

```mermaid
flowchart LR
    G["Owner goals[] = facets"] --> NS
    TS["Trusted Sites = allowed_domains"] --> NS
    subgraph Online["Online — News Scout (1 due facet/run, 24h cooldown)"]
        NS["Foundry Responses API web_search<br/>gpt-6.2-sol, allowed_domains <= 100"] --> Guard["Code Guardrails<br/>url_citation + trusted domain + dedupe"]
        Guard --> L[("Evidence Ledger<br/>claim + quote + url_citation")]
        NS --> OC["Open companion web_search<br/>no domain filter"]
        OC --> C[("Companion Candidate Queue<br/>never Evidence Ledger")]
    end
    C --> TSS["Trusted Source Scout<br/>1 candidate/run, 24h cooldown"]
    TSS --> TS
    subgraph Offline["Offline — Research Author (Storage + Foundry IQ Research KB only)"]
        L --> CL["Clustering Pass<br/>group across facets & 48h + Foundry IQ story_parent_id"]
        CL --> D[("Development Stock")]
        D --> W["Drafting Pass (1 dev/run, FIFO)<br/>2s / 2p / 2pg + claim-level References"]
        W --> V["Deterministic Citation Validator<br/>+ Microsoft-Decision-1.1 Eval"]
        V --> R["Rank: 0.6*breadth + 0.4*novelty<br/>Top Story of the Day"]
    end
    R --> UI["Today's News + References tab<br/>+ Story update badge"]
    R --> P["Weekly Podcast Producer<br/>Re-rank week -> Top 7 + Trends to Watch"]
    R --> AA["Action Agent (Strictly Offline)<br/>3 Insurance Personas -> .pptx/.docx/.ics/.eml"]
    P --> AA
    AA --> AUI["Actions Already Taken<br/>Human Approval -> Simulated M365 Workspace"]
```

### ASCII Flow Summary

```text
  [Enterprise User Browser]
              │
              ▼ (Corporate VPN / ExpressRoute or Azure Bastion / VNet Jump Host -> VNet)
              ▼ (Microsoft Entra ID sign-in via ACA Built-in Auth)
  ┌─────────────────────────────────────────────────────────────────────────┐
  │ Internal ACA Environment (private static IP, ZERO Public IP)            │
  │                                                                         │
  │   outside-in-web (HTTPS VNet ingress, Entra ID Auth, nginx :8080)       │
  │        │  GET /             -> React/Vite SPA                           │
  │        │  /api/*            -> HTTPS + web managed-identity token       │
  │        ▼                                                                │
  │   outside-in-api (internal ingress, Entra auth: web identity only)      │
  │        │  On-demand UI runs & feedback_provider (event-driven):         │
  │        ├── Workflow Backend: local (in-process MAF) OR                  │
  │        │                     hosted (Foundry Hosted Agents invocations) │
  │        ▼                                                                │
  │   ┌──────────────────────────────────────────────────────────────────┐  │
  │   │  Primary Agent (gpt-6.2-sol)  ◄── Scheduled by 5 Foundry Routines│  │
  │   │         │  [News Scout: Responses API web_search (Web IQ)]       │  │
  │   │         │  [Site Scout: Decision-1.1 quality + 5-gram floor]     │  │
  │   │         ▼  (responses 2.0.0 background mode: */5 * * * *, Sun 8h)│  │
  │   │  [Code Guardrails / Deterministic Citation & Action Validators]  │  │
  │   │         ▼                                                        │  │
  │   │  Microsoft-Decision-1.1 Evaluator ──► Send back (FAIL, <=3x)     │  │
  │   │         │ (PASS)                                                 │  │
  │   │         ▼                                                        │  │
  │   │  Persist & Publish (Evidence Ledger / Developments / Briefs /    │  │
  │   │                     Weekly Top-7 Podcast / Persona Artifacts)    │  │
  │   └──────────────────────────────────────────────────────────────────┘  │
  └───────────────┬──────────────────────┬─────────────────────────┬────────┘
                  │ Private Link         │ Private Link            │ Private Link
                  ▼                      ▼                         ▼
     [Microsoft Foundry]      [Foundry IQ — Offline]     [Azure Blob Storage]
     - gpt-6.2-sol +          - outside-in-blob-ks       - goals[] facets & addendums
       Responses web_search   - outside-in-research-kb   - trusted allowed_domains
       (Web IQ, <=100/chunk)  (web KS/KB retired)        - Evidence Ledger & Candidates
     - Microsoft-Decision-1.1                            - Developments & live briefs
     - Speech Neural HD TTS                              - Weekly top-7 podcast MP3s
     - 6 Hosted Agents + 5 Foundry Routines (v1)         - Persona workspaces & artifacts
```

### Agents & Workflow Contracts

All six workflows follow the same **Primary Agent → [Deterministic Code Guardrail / Citation or Action Validator →] `Microsoft-Decision-1.1` Evaluator** bounded revision loop (`OUTSIDE_IN_MAX_REVISIONS=3`, up to 4 evaluation cycles): if a deterministic guardrail or the evaluator returns `NO` on any compliance criterion (citation integrity, format compliance, owner goal alignment, target language, adherence to core + feedback addendum instructions), the workflow feeds the critique back to the primary agent via MAF conditional edges until approved or capped. Workflow edges carry only lightweight storage paths (`WorkflowStart`, `DraftArtifactRef`, `EvalOutcomeRef`); primary agents and `EvalAgent` read and write artifacts via scoped MAF `@tool` bindings.

| Agent | Workflow | Trigger / Schedule | Model | Knowledge / Data Access | Direct Internet | Primary Responsibility & Storage Artifacts |
| --- | --- | --- | --- | --- | --- | --- |
| **News Scout** | News Scout Workflow (`outside-in-news-scout`) | Microsoft Foundry Routine `outside-in-news-scout-routine` (`*/5 * * * *` UTC, max 1 due goal facet/run, 24h per-facet cooldown, idle = OK) + on-demand | `gpt-6.2-sol` (configurable reasoning effort, default `medium`) | Foundry Responses API `web_search` (Web IQ, `filters.allowed_domains` chunked `<= 100`, `include=["web_search_call.action.sources"]`) + Blob Storage | **No** (Foundry Private Endpoint; Web IQ executes server-side — see ADR-002) | Sweeps all trusted `allowed_domains` over the last 24h for 1 due goal facet (`goals[]`), enforces deterministic `url_citation` + trusted-domain guardrails + URL/claim-hash dedupe to write `EvidenceRecord`s to the Evidence Ledger, executes 1 open companion `web_search` feeding non-trusted cited domains solely to `CandidateInspectionRecord`, and records `tool_usage.web_search.num_requests`. |
| **Trusted Source Scout** | Trusted Source Scout Workflow (`outside-in-trusted-site-scout`) | Microsoft Foundry Routine `outside-in-trusted-site-scout-routine` (`*/5 * * * *` UTC, max 1 candidate/run, 24h candidate cooldown, idle = OK) + on-demand | `gpt-6.2-sol` + `Microsoft-Decision-1.1` (`assess_candidate_quality_with_decision`) | Blob Storage (Companion Candidate Queue + outbound-link candidates + trusted `allowed_domains`; legacy Foundry IQ web KS/KB retired) | **No** | Vets at most 1 eligible candidate domain per run from open-companion search results and trusted outbound links, assesses goal relevance, AI-slop risk, and paraphrased plagiarism using **Microsoft Decision 1.1** (`assess_candidate_quality_with_decision`) backed by a deterministic **5-gram verbatim overlap floor**, and auto-approves verified `.gov` domains, Fortune 500 TLS ↔ `.gov` filings, and depth/cap-bounded (`depth <= 1`, `cap <= 10`) parent-linked sites directly into trusted `allowed_domains`. |
| **Research Author** | Research Author Workflow (`outside-in-research-author`) | Microsoft Foundry Routine `outside-in-research-author-routine` (`*/5 * * * *` UTC, offline clustering of 1 sweep or drafting max 1 development/run, idle = OK) + on-demand | `gpt-6.2-sol` | Foundry IQ Research KB (`outside-in-research-kb` → `outside-in-blob-ks`, `kind: "azureBlob"`) + Blob Storage | **Never** (Strictly offline by design, tool bindings, & network) | Two passes: (1) clusters new Evidence Ledger records across facets & ~48h developments and links prior coverage via Foundry IQ (`story_parent_id`, no novelty penalty); (2) drafts 1 pending `Development` per run (FIFO oldest-first, exponential backoff + quarantine after 3 failures) into `2 Sentences \| 2 Paragraphs \| 2 Pages \| References`, gated by the **deterministic code citation validator** before `Decision-1.1` eval, ranked by `0.6*breadth + 0.4*novelty` (Top Story of the Day = day's highest-ranked development). |
| **Podcast Producer** | Podcast Producer Workflow (`outside-in-podcast-producer`) | Microsoft Foundry Routine `outside-in-podcast-producer-routine` (`0 8 * * 0`, Sundays 08:00 UTC) + on-demand | `gpt-6.2-sol` + Foundry Speech (`DragonHDV3Neural` / `MAI-Voice-2.1` / `DragonHDOmniLatestNeural`) | Blob Storage (week's developments, research briefs, Entra last user, voice rotation, MP3 audio) | **No** | Re-ranks the week's developments to the **top 7** (`novelty × breadth`), authors an offline citation-validated closing **"Trends to Watch"** segment, scripts a personalized intro, **clear verbal & acoustic transitions between every consecutive story**, and warm sign-off, rotates US → UK → AUS Foundry voices, assembles a streamable MP3, retains 4 episodes, and cleans up orphaned segments. |
| **Action Agent** ([Design Spec](DESIGN_PERSONA_ACTION_AGENT.md)) | Action Agent Workflow (`outside-in-action-agent`) | Microsoft Foundry Routine `outside-in-action-agent-routine` (`*/5 * * * *` UTC, max 1 due `(persona_id, source)` review/run, round-robin across 3 personas, idle = OK) + on-demand | `gpt-6.2-sol` | Blob Storage (published briefs, Podcast *Trends to Watch*, 3 Crestline Specialty Insurance persona profiles & simulated M365 workspaces, offline artifact storage) | **Never** (Strictly offline by design, tool bindings, & network) | Reviews eligible `ResearchArticle`s (`is_top_story_of_day` or importance `>= 65` / novelty `>= 70` / breadth `>= 70`) and weekly *Trends to Watch* for 3 fixed Insurance personas; runs deterministic pre-eval validation (`action_validator.py`: citations, M365 targets, conflict-free calendar slots, zero meta-demo words) before `Decision-1.1` eval (`<= 4` cycles); materializes real offline `.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`, and SharePoint `.html` artifacts awaiting human approval to commit into simulated M365 workspaces. |
| **Feedback Provider** | Feedback Provider Workflow (`outside-in-feedback-provider`) | **Event-driven** (single-turn owner UI submission) | `gpt-6.2-sol` | Blob Storage (goals + existing addendums) | **No** | Accepts single-turn feedback (per-article, per-site, per-podcast, per-action, or ad-hoc), routes it to the target agent(s) including `podcast_producer` and `action_agent`, de-duplicates and resolves conflicting rules against core goals, writes addendum updates, and returns inclusion status plus a 1-paragraph impact assessment. |
| **Evaluator & Trend Loop** | Embedded Gate in all 6 Workflows (`eval.py` + `helpers/eval_trends.py`) | Inline gate on every non-idle workflow run | `Microsoft-Decision-1.1` (`Decision-1.1` SystemOne API) + `gpt-6.2-sol` (trend reasoning) | Storage `@tool` reads (candidate draft, goals, addendums, `eval_trends/` stock) | **No** | Binary yes/no quality gate (max 4 cycles; preceded by deterministic citation validation for Research Author & Podcast Trends to Watch and deterministic action validation for Action Agent) that logs run-level outcomes into a 20-run sliding window per agent; when the same feedback theme recurs in `>= 11/20` runs, invokes `gpt-6.2-sol` to refine live instructions (with goal-drift/conflict guardrails + 10-run cooldown) and notifies the user with Revert/Acknowledge controls. |

### Scheduled Automation & Live-Only Content

- **Microsoft Foundry Routines (`scripts/Provision-FoundryRoutines.py`):** Five native Microsoft Foundry Routines (`api-version=v1`, Entra ID auth, replacing legacy scheduled ACA Jobs) automate continuous single-unit discovery, offline clustering/synthesis, candidate vetting, weekly podcast production, and offline persona action drafting directly inside the `outside-in-insights` Foundry project with **zero extra ACA Jobs** and **zero Public IPs** (see [**Systems Thinking Design Philosophy**](DESIGN_PHILOSOPHY.md) and [**Persona Action Agent Design Spec**](DESIGN_PERSONA_ACTION_AGENT.md)):
  - **News Scout (`outside-in-news-scout-routine`)**: `*/5 * * * *` UTC (every 5 minutes — Foundry Routines' platform minimum interval; `input='{"max_items": 1}'`, executes at most 1 due goal facet sweep/run with `OUTSIDE_IN_FACET_SWEEP_COOLDOWN_HOURS=24`, clean idle no-op)
  - **Research Author (`outside-in-research-author-routine`)**: `*/5 * * * *` UTC (every 5 minutes; `input='{"max_items": 1}'`, strictly offline clustering of 1 completed sweep or drafting max 1 development/run, clean idle no-op)
  - **Trusted Source Scout (`outside-in-trusted-site-scout-routine`)**: `*/5 * * * *` UTC (every 5 minutes; `input='{"max_items": 1}'`, vets max 1 candidate domain/run with `Microsoft-Decision-1.1` `assess_candidate_quality_with_decision` + 5-gram verbatim overlap floor, clean idle no-op)
  - **Podcast Producer (`outside-in-podcast-producer-routine`)**: `0 8 * * 0` UTC (weekly Sundays at 08:00 UTC; `input='{}'`, re-ranks the week's developments to top 7 + citation-validated Trends to Watch)
  - **Action Agent (`outside-in-action-agent-routine`)**: `*/5 * * * *` UTC (every 5 minutes; `input='{"max_items": 1}'`, strictly offline persona review & real artifact generation for at most 1 due `(persona_id, source)` pair/run with round-robin fairness across the 3 Insurance personas, clean idle no-op)
  - **Feedback Provider** remains strictly **event-driven**, invoked synchronously from the web UI whenever the owner submits feedback.
  - **Dual-Protocol Hosted Agents & Non-Blocking Responses Background Mode:** Each routine uses `action.type = "invoke_agent_responses_api"` targeting the corresponding dual-protocol **Foundry Hosted Agent** (`responses` `2.0.0` via `ResponsesAgentServerHost` + `invocations` `2.0.0` via `InvocationAgentServerHost` in `hosted_entrypoint.py`). Because active workflow runs take **30–370 seconds** (e.g., multi-chunk `web_search` sweeps, 4-cycle Research Author drafting, or multi-segment Speech TTS synthesis) while Foundry Routines enforces a **30-second downstream HTTP acceptance timeout**, the `responses` protocol endpoint executes workflows in non-blocking **Responses background mode** (immediately acknowledging the routine dispatch with a deferred async `TextResponse` and completing asynchronously while guarded by single-flight storage leases).
- **Zero Seeded Demo Articles & Claim-Level 4-Tab Attribution:** Storage initialization seeds only **Owner Goals** (`goals[]`), initial **trusted `allowed_domains` sites**, and the 3 fictional **Crestline Specialty Insurance** persona profiles + simulated M365 workspace fixtures—never demo articles or pre-generated actions. Every brief on Today's News is live-authored from clustered `EvidenceRecord`s across a 4-tab view (**`2 Sentences | 2 Paragraphs | 2 Pages | References`**), displaying per-claim citations with `"quoted by agent from source"` quotes, source links across all contributing pages, and a `"Story update"` badge when linked to an earlier development (`story_parent_id`). Legacy `CrawlItem`-based articles remain readable.

### Switchable Workflow Execution (`local` vs. `hosted`)

`outside-in-api` abstracts workflow execution behind `OUTSIDE_IN_WORKFLOW_BACKEND` (configured via Terraform `workflow_backend`). Both execution modes invoke live Microsoft Foundry models over Entra ID authentication:
- **`local`** (default during bootstrap): Runs the six MAF workflows in-process inside `outside-in-api`, calling Microsoft Foundry (`gpt-6.2-sol` + Responses API `web_search`, `Microsoft-Decision-1.1`, Speech TTS), offline Foundry IQ (`outside-in-research-kb`), and Azure Storage over Private Link using the `outside-in-id` user-assigned managed identity.
- **`hosted`**: Invokes the six dual-protocol **Foundry Hosted Agents** (`outside-in-news-scout`, `outside-in-trusted-site-scout`, `outside-in-research-author`, `outside-in-feedback-provider`, `outside-in-podcast-producer`, `outside-in-action-agent`) deployed into the `outside-in-insights` Foundry project over Private Link (`invocations` `2.0.0` for synchronous API on-demand triggers via `Foundry Agent Consumer`, and `responses` `2.0.0` in non-blocking background mode for scheduled Microsoft Foundry Routines).

### Microsoft Foundry Tracing (Enabled by Default)

Deploying to Microsoft Foundry enables OpenTelemetry GenAI tracing by default (`enable_foundry_tracing = true` in `infra/variables.tf` → `OUTSIDE_IN_ENABLE_TRACING=true` and `ENABLE_INSTRUMENTATION=true` on `outside-in-api` and all six Hosted Agents in `hosted/azure.yaml.template`; `enable_foundry_tracing_content = true` controls `OUTSIDE_IN_ENABLE_TRACING_CONTENT`, `ENABLE_SENSITIVE_DATA`, and `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT`):
- **End-to-End Foundry Portal Visibility:** Exports MAF workflow/agent spans, Foundry Responses API `web_search` sweeps, and `Microsoft-Decision-1.1` evaluation spans over Private Link (Azure Monitor Private Link Scope — AMPLS) into the Foundry project's connected Application Insights resource so every run appears in **Microsoft Foundry Portal → Tracing**.
- **Zero-Secret Connection Wiring:** When optional `app_insights_name` is specified in `infra/terraform.tfvars`, Terraform grants `Monitoring Metrics Publisher` RBAC to `outside-in-id`, the Foundry project MI, and Hosted Agent MIs and injects `APPLICATIONINSIGHTS_CONNECTION_STRING` as an ACA secret (`appinsights-connection-string`). When omitted (`null`), `outside-in-api` auto-discovers the connected Application Insights resource from `OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT` via Entra Managed Identity.
- **Air-Gapped AMPLS Exporter Hygiene:** In deny-internet-outbound private subnets (`allow_direct_internet = false` / `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false`), `infra/apps.tf`, `hosted/azure.yaml.template`, and the runtime observability bootstrap (`configure_airgapped_azure_monitor_env` in `helpers/observability.py` and `helpers/hosted_entrypoint.py`) default `APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL=true` and `APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED=true` (respecting explicit operator overrides). This suppresses `azure-monitor-opentelemetry-exporter`'s internal Microsoft EU Statsbeat (`westeurope-5.in.applicationinsights.azure.com`) and OneSettings control-plane (`settings.sdk.monitor.azure.com`) external DNS lookups while keeping Application Insights GenAI span ingestion active over AMPLS (`privatelink.monitor.azure.com`).
- **Release Gate Enforcement:** `scripts/Start-OutsideInDeploy.ps1` verifies that `outside-in-api` carries `OUTSIDE_IN_ENABLE_TRACING=true` and `ENABLE_INSTRUMENTATION=true` whenever Terraform output `foundry_tracing_enabled` is `true`, and records `foundry_tracing_enabled` in the release record.

### Botanical Folio Web SPA & FastAPI REST Gateway

- **FastAPI Routers (`api/app/routers/`):** `outside-in-api` mounts eight domain routers behind `outside-in-web`'s same-origin `/api/*` proxy:
  - **`actions.py`:** `GET /api/personas`, `GET /api/personas/{persona_id}/workspace`, `POST /api/personas/{persona_id}/workspace/reset`, `GET /api/actions`, `GET /api/actions/{action_id}`, `PATCH /api/actions/{action_id}` (inline edit + atomic offline binary artifact regeneration), `POST /api/actions/{action_id}/approve` (HITL-by-design commit into simulated Outlook Mail, Teams Chat, Outlook Calendar, or SharePoint), `POST /api/actions/{action_id}/dismiss`, `GET /api/actions/{action_id}/artifact` (strict MIME allowlist, `X-Content-Type-Options: nosniff`, sanitized `Content-Disposition: attachment; filename="..."`, and sandboxed HTML CSP `default-src 'none'; style-src 'unsafe-inline'; sandbox`), `POST /api/actions/review` (on-demand trigger), and `POST /api/actions/reviews/{review_id}/requeue` (3-strike quarantine recovery).
  - **`articles.py`, `podcasts.py`, `sites.py`, `goals.py`, `feedback.py`, `notifications.py`, `workflows.py`:** Serve 4-tab briefs and developments (`/api/articles`, `/api/developments`, `/api/developments/{id}/requeue`), strictly read-only Weekly Podcast listings + HTTP `206` Range MP3 audio streaming, trusted `allowed_domains` governance, Owner Goals & live addendums, single-turn feedback routing, eval-trend Acknowledge/Revert notifications, workflow dispatch, and `/api/status` Systems Health telemetry.
- **Botanical Folio Editorial SPA (`web/src/`):** Self-hosted WCAG AAA typography (`Literata`, `Atkinson Hyperlegible Next`, `Atkinson Hyperlegible Mono`; zero external font CDNs) across Day, Night, and High-Contrast themes with four primary pages:
  - **`Today's News`** (`TodaysNewsPage.tsx`, `ArticleCard.tsx`): Reverse-chronological 4-tab reader (`2 Sentences | 2 Paragraphs | 2 Pages | References`), `"Story update"` lineage badges, and clickable **`Actions Already Taken (N)` / `Generate Actions`** deep-link badges.
  - **`Actions Already Taken`** (`ActionsAlreadyTakenPage.tsx`, `ActionCard.tsx`, `M365WorkspaceViewer.tsx`): 3-persona switcher for **Crestline Specialty Insurance** (**Elena Vance**, **Marcus Thorne, FCAS**, **Priya Nair, JD**), rich inline previews (`.pptx` slide carousel, `.docx` structured doc, `.ics` invite, `.eml` draft, Teams card, sandboxed SharePoint page), real artifact downloads, atomic inline edit, explicit HITL **Approve & Send / Book / Post / Publish** updating the live simulated **Outlook Mail | Teams Chat | Outlook Calendar | SharePoint** workspace viewer, single-turn feedback, and **Reset Demo Workspace**.
  - **`Weekly Podcast`** (`WeeklyPodcastPage.tsx`): Top-7 re-rank meter, HTTP `206` Range audio player, spoken transition cues, and citation-backed *Trends to Watch* with clickable action deep-links.
  - **`Trusted Sites`** (`TrustedSitesPage.tsx`): Active Web IQ `allowed_domains` governance, `Microsoft-Decision-1.1` candidate vetting badges, and bounded parent-link trust toggles (`depth <= 1`, `cap <= 10`).

---

## 2. ADR-001: Internal Azure Container Apps vs. Azure Static Web Apps + Azure Functions

### Status
**Accepted** — Deploy `outside-in-web` and `outside-in-api` into an **Internal Azure Container Apps Environment** (`infra/apps.tf`). Keep `infra/optional_swa.tf` disabled by default (`enable_public_swa_reference = false`) strictly as a documented reference pattern.

### Context
The initial conceptual design in `README.md` described serving the UI from Azure Static Web Apps (SWA) and routing owner feedback and Web IQ mutations through Azure Functions. In an enterprise zero-trust Hub-and-Spoke Azure environment, shared PaaS services enforce `publicNetworkAccess = Disabled`, outbound Internet egress from workload subnets is blocked (`deny-internet-outbound`), and enterprise Azure Policies restrict Public IPs and public network endpoints.

### Architecture Options Comparison

| Dimension | Option A (Selected): Internal ACA (`outside-in-web` + `outside-in-api`) | Option B (Reference Only): Azure Static Web Apps + Azure Functions |
| --- | --- | --- |
| **Zero Public IPs & Azure Policy Compliance** | **Zero Public IPs** and **zero Azure Policy exemptions**. `outside-in-web` exposes VNet-only HTTPS on the internal ACA environment's existing private static IP and enforces **Microsoft Entra ID authentication** via ACA Built-in Auth. | Public SWA violates no-public-endpoint policies; Private Link SWA requires `Standard` SKU plus a dedicated Private Endpoint and still introduces SWA control-plane/public edge constraints that may require formal policy exceptions. |
| **Regional Alignment** | Co-located natively in **`<azure-region>`** inside the exact same region and VNet as Microsoft Foundry, Foundry IQ / Azure AI Search, Azure Storage, ACR, and Key Vault. | Azure Static Web Apps is only available in a subset of Azure regions; when the target Foundry region lacks SWA availability, cross-region SWA deployment adds cross-region Private Link latency and routing complexity. |
| **Same-Origin `/api/*` Proxy & Zero CORS** | **`outside-in-web`** (`nginx-unprivileged`) serves the SPA on `/` and proxies `/api/*` to `outside-in-api` over HTTPS inside the ACA environment, attaching its managed-identity token. Strict **same-origin** (`connect-src 'self'`), zero CORS headers, and `outside-in-api` is completely unreachable outside the ACA environment. | Requires SWA Managed Functions (limited runtimes, no VNet/Private Link integration on basic tiers) or Bring-Your-Own (BYO) Azure Functions with VNet Integration, Private Endpoint, and linked backend configuration. |
| **Private DNS Zone Reuse** | **Zero new Private DNS zones.** Reuses the existing `<your-aca-domain>.<azure-region>.azurecontainerapps.io` wildcard Private DNS record pointing to `<aca-private-static-ip>`, exposing a single `<web-fqdn>` for client DNS resolution. | Requires provisioning and hub-linking additional Private DNS zones (`privatelink.azurestaticapps.net` and `privatelink.azurewebsites.net`) and resolving both SWA and Functions FQDNs. |
| **Runtime Footprint & Streaming Timeouts** | Single FastAPI + MAF Python 3.14 runtime (`min_replicas = 1`) capable of running in-process MAF workflows or proxying Foundry Hosted Agents with long-running streaming/workflow timeouts (`3600s` nginx proxy timeout). | Separate Functions host worker, host cold starts, and tighter HTTP trigger timeout ceilings for multi-iteration agent revision loops. |
| **Operational Simplicity & Incremental Cost** | Reuses the shared internal ACA environment, ACR, Storage, Foundry, and AI Search; minimal incremental container compute cost and a single unified Terraform lifecycle. | Adds SWA Standard SKU, Dedicated/Flex Functions plan for VNet integration, two additional Private Endpoints, and two separate build/deploy pipelines. |

### Enterprise Azure Policy & Governance Considerations

Enterprise landing zones that enforce zero-trust, no-public-IP, or private-endpoint-only Azure Policies commonly apply strict guardrails whenever a workload attempts to expose a public frontend or allocate a Public IP:

- **Formal Azure Policy exemptions or time-bound governance tags:** Public network access on PaaS frontends typically requires an approved Azure Policy exemption or a temporary governance tag that automatically expires or triggers non-compliance remediation, making it unsuitable as a durable production foundation.
- **Mandatory Public IP tagging & IP-restriction governance:** Organizations with network-perimeter policies frequently enforce immutable creation-time IP tags (`ipTags`) on any `Microsoft.Network/publicIPAddresses` resource, or require explicit IP allowlists (`ipSecurityRestrictions`) for temporary public access—leaving the endpoint publicly routable and subject to scanning and configuration drift.

Selecting **Internal Azure Container Apps** avoids public frontends and Public IPs completely: **zero** Azure Policy exemptions, **zero** temporary governance tags, and **zero** Public IP tags are required. `infra/optional_swa.tf` remains disabled by default (`enable_public_swa_reference = false`) strictly as a reference pattern for organizations that explicitly choose to run Azure Static Web Apps under their own governance policies.

### Decision Outcome
Choosing **Internal Azure Container Apps** keeps both web and API tiers 100% off the public Internet with zero Public IPs and zero Azure Policy exemptions, aligns natively with `<azure-region>` alongside Foundry, Storage, and Foundry IQ, and collapses Private DNS and client connectivity to a single private FQDN (`<web-fqdn>`).

---

## 3. ADR-002: Web IQ Discovery via Microsoft Foundry Responses API `web_search`

### Status
**Accepted** — Retire the legacy Foundry IQ `web` Knowledge Source/Base (`outside-in-web-iq` / `outside-in-web-kb`) for News Scout and Trusted Source Scout. Run online discovery directly via Microsoft Foundry Responses API `web_search` (powered by **Microsoft Web IQ**) using `gpt-6.2-sol` over the existing Foundry Private Endpoint. Keep Foundry IQ `azureBlob` (`outside-in-blob-ks` / `outside-in-research-kb`) exclusively for strictly offline Research Author grounding and prior-story linking.

### Context & Problem with Legacy Foundry IQ `web` Knowledge Source
The initial implementation queried an Azure AI Search `kind: "web"` knowledge source (`outside-in-web-iq` / `outside-in-web-kb`, backed by Bing Custom Search) via the `retrieve` API:
- **Shallow per-site polling:** News Scout polled 1 site per minute, requested only the top 3 hits for a generic query, and passed no time-window constraint.
- **Unenforced domain scoping:** The per-site domain acted as a text query hint rather than a strict domain filter.
- **Weak provenance & fragmented briefs:** Results arrived as LLM-summarized snippets rather than claim-level quotes with verified URL annotations, `published_at` fell back to crawl time, and every retrieved page turned into its own isolated brief with no multi-page clustering into developments.

### Decision
1. **Direct Foundry Responses API `web_search` (Web IQ):** News Scout calls the existing `/openai/v1/` Responses API client (Entra ID Managed Identity, zero API keys) on the shared Foundry Private Endpoint with:
   - `tools=[{"type": "web_search", "filters": {"allowed_domains": [...]}}]` (automatically chunked at `OUTSIDE_IN_WEB_SEARCH_MAX_ALLOWED_DOMAINS=100` when the active trusted list exceeds 100 domains),
   - Reasoning model `gpt-6.2-sol` with configurable reasoning effort (`OUTSIDE_IN_WEB_SEARCH_REASONING_EFFORT`, default `"medium"`),
   - `include=["web_search_call.action.sources"]` to inspect every consulted URL alongside cited URLs, and
   - A single-call hybrid output contract (inline-cited bullets + fenced JSON block) returning both native `url_citation` annotations and structured claim entries.
2. **Daily Facet Sweeps & Claim-Level Code Guardrails:** News Scout runs on a **5-minute Microsoft Foundry Routine** (`outside-in-news-scout-routine`, `*/5 * * * *` UTC — Foundry Routines' platform minimum interval, invoking the Hosted Agent in non-blocking Responses background mode) with a single-flight lease, executing at most **1 due owner goal facet (`goals[]`) per run** with a **24-hour per-facet cooldown** (`OUTSIDE_IN_FACET_SWEEP_COOLDOWN_HOURS=24`). Because `web_search` has no native freshness filter, the 24h window is prompt-enforced and actual novelty is enforced by deduplicating against the Evidence Ledger (URL + claim hash). **Deterministic code guardrails** persist an `EvidenceRecord` only if (a) its URL appears in the response's `url_citation` annotations and (b) its normalized domain matches the approved trusted `allowed_domains` list (subdomain-aware); uncited or non-trusted-only claims are dropped. Every sweep captures `tool_usage.web_search.num_requests` for cost/request tracking.
3. **Isolated Open Companion Search & Decision-1.1 Candidate Quality Vetting:** After a facet sweep, News Scout runs **1 unrestricted companion `web_search`** on the facet's top development hints. Cited domains that are neither trusted nor blocked are written exclusively to the `CandidateInspectionRecord` queue for Trusted Source Scout — **never** to the Evidence Ledger. Trusted Source Scout then vets candidate pages for goal relevance, AI-slop risk, and paraphrased plagiarism using **Microsoft Decision 1.1** (`assess_candidate_quality_with_decision`) backed by a deterministic **5-gram verbatim overlap floor**.
4. **Offline Clustering, Citation Validation, and Weekly Re-Ranking:** Research Author remains 100% offline (Azure Blob Storage + Foundry IQ Research KB `outside-in-research-kb` → `outside-in-blob-ks` only), clustering `EvidenceRecord`s into `Development`s across facets and ~48h lookback, linking prior coverage (`story_parent_id`) without reducing novelty, enforcing a **deterministic code citation validator** before `Microsoft-Decision-1.1` eval, ranking by `0.6*breadth + 0.4*novelty`, and feeding weekly end-of-week Top-7 re-ranking plus a citation-validated **"Trends to Watch"** podcast segment.

### Phase 0 Lab Validation Summary (Verified Inside Private ACA)
Before implementing the redesign, all six assumptions were validated live inside the private Azure Container Apps environment (`deny-internet-outbound`):
1. **Private-network viability:** `web_search` succeeded from the private ACA environment over the Microsoft Foundry Private Endpoint (`/openai/v1/`, Entra Managed Identity, zero API keys), with no blocking Azure Policy.
2. **Reasoning model compatibility:** `gpt-6.2-sol` supported both `web_search` and `reasoning={"effort": "medium"}` in the Responses API.
3. **Domain filter cap & subdomain semantics:** Exact `filters.allowed_domains` hard limit is **100 domains** per call (101 returns HTTP `400`). Apex domains match `www.` and subdomains automatically (verified for `insurancejournal.com` → `www.insurancejournal.com`, `sec.gov` → `www.sec.gov`, `fema.gov` → `www.fema.gov`).
4. **Consulted source visibility:** `include=["web_search_call.action.sources"]` succeeded and returned the full set of consulted source URLs across `web_search_call` items.
5. **Cost & request telemetry:** `tool_usage.web_search.num_requests` is returned directly in the Responses API payload (sample lab facet sweep observed 16 search requests across 6 `web_search_call` actions, ~43k input / ~1k output tokens).
6. **Single-call hybrid output:** Inline-cited prose bullets paired with a fenced JSON block reliably produced both native `url_citation` annotations and structured claim records in a single Responses API request.

### Compliance, Policy & Provenance Caveats

> **Azure Compliance Boundary:** Per Microsoft documentation, queries and prompts sent to Microsoft Web IQ through Foundry `web_search` **leave the Azure compliance boundary** for server-side web search processing, even though API transport from ACA stays on the Microsoft Foundry Private Endpoint. Owner goals and facet queries sent to News Scout must therefore contain only non-confidential topic descriptions, never regulated, customer-private, or internal-only data. Research Author runs strictly offline (Azure Storage + Foundry IQ Research KB only) so internal corpus synthesis never leaves the Azure compliance boundary.

> **Tenant / Subscription Policy Control & Documented Fallback:** Enterprise tenant or subscription administrators can disable Foundry `web_search` via Azure Policy or Foundry governance settings. If `web_search` is disabled or policy-blocked in a target environment, do not open broad outbound Internet access from the ACA subnet; the documented fallback is narrow, explicitly allowlisted outbound egress to `api.microsoft.ai`.

> **Model-Extracted Quote Provenance:** Web IQ through Foundry does not return raw verbatim source passages, and containers enforce `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` (no direct page fetch), so quotes stored in `EvidenceRecord` cannot be mechanically diffed against raw HTML at ingest time. Every quote is therefore labeled **"quoted by agent from source"** in the Today's News References tab (with an optional future enhancement to run targeted `find_in_page` verification for top-ranked developments only).

---

## 4. Enterprise Private Link & Hub-and-Spoke Networking

### Hub-and-Spoke Private Link Topology

```mermaid
flowchart LR
    subgraph CorpNet["Enterprise Private Access"]
        Users["Corporate Users / Operators"]
        CorpDNS["Corporate DNS Forwarder"]
        VPN["VPN Gateway / ExpressRoute"]
        EntraID["Microsoft Entra ID<br/>ACA Built-in Auth OIDC"]
        Users --> VPN
        Users -.->|DNS query web-fqdn| CorpDNS
        Users -.->|Entra ID sign-in| EntraID
    end

    subgraph HubVNet["Hub VNet (hub-cidr)"]
        Bastion["Azure Bastion / Jump Host<br/>Optional Operator Access"]
        DNSPR["Azure DNS Private Resolver<br/>IP: hub-dns-resolver-ip"]
        PDNS["Linked Private DNS Zones<br/>aca.region.azurecontainerapps.io<br/>privatelink.blob.core.windows.net<br/>privatelink.search.windows.net<br/>privatelink.openai.azure.com<br/>privatelink.services.ai.azure.com<br/>privatelink.cognitiveservices.azure.com<br/>privatelink.azurecr.io<br/>privatelink.vaultcore.azure.net"]
        DNSPR --- PDNS
    end

    subgraph SpokeVNet["Spoke VNet (spoke-cidr)"]
        subgraph ACASubnet["ACA Subnet (no egress)"]
            WebApp["outside-in-web<br/>HTTPS 443 to 8080 + Entra ID<br/>IP: aca-private-static-ip"]
            ApiApp["outside-in-api<br/>Internal-only 80 to 8000<br/>ALLOW_DIRECT_INTERNET=false"]
            WebApp -->|Internal mesh /api| ApiApp
        end

        subgraph PESubnet["Private Endpoints Subnet"]
            PEFoundry["PE: Microsoft Foundry<br/>(LLMs + Responses web_search + Speech<br/>+ 6 Hosted Agents + 5 Foundry Routines)"]
            PESearch["PE: Foundry IQ (Offline Blob KB)"]
            PEBlob["PE: Azure Blob Storage"]
            PEACR["PE: Azure Container Registry"]
            PEKV["PE: Azure Key Vault"]
        end
    end

    VPN -->|VNet peering HTTPS| WebApp
    Bastion -->|Private HTTPS web-fqdn| WebApp
    EntraID -.->|ACA Built-in Auth| WebApp
    CorpDNS -.->|Conditional forward| DNSPR
    ApiApp -->|Private Link| PEFoundry
    ApiApp -->|Private Link| PESearch
    ApiApp -->|Private Link| PEBlob
    ApiApp -->|Private Link| PEKV
    WebApp -.->|Private pull| PEACR
    ApiApp -.->|Private pull| PEACR
```

### Zero-Trust Private Endpoints Reused

Outside-in Insights deploys into an existing `<azure-region>` Hub-and-Spoke landing zone and reuses the shared private PaaS services and their Private Endpoints—adding **zero** new Private Endpoints and **zero** new Private DNS zones:

| Shared Azure Resource | Private DNS Zone | Public Network Access | Workload Usage |
| --- | --- | --- | --- |
| **Microsoft Foundry Account** (`<your-foundry-account>`) | `privatelink.cognitiveservices.azure.com`, `privatelink.openai.azure.com`, `privatelink.services.ai.azure.com` | Disabled | Hosts project `outside-in-insights`, deployments `gpt-6.2-sol` (including Responses API `web_search` / Web IQ), `Microsoft-Decision-1.1` (`Decision-1.1`), `text-embedding-3-large`, Speech HD TTS, the 6 dual-protocol **Foundry Hosted Agents**, and the 5 **Microsoft Foundry Routines** (`*/5 * * * *` and `0 8 * * 0` UTC). |
| **Azure Storage Account** (`<your-storage-account>`) | `privatelink.blob.core.windows.net` | Disabled | Hosts container `outside-in-insights` created via ARM control plane (`azapi_resource`) for goals, `allowed_domains`, Evidence Ledger, Companion Candidate Queue, Developments, briefs, podcast MP3s, persona workspaces, and generated action artifacts. |
| **Foundry IQ / Azure AI Search** (`<your-search-service>`) | `privatelink.search.windows.net` | Disabled | Hosts **`outside-in-blob-ks`** (`azureBlob`) and **`outside-in-research-kb`** exclusively for strictly offline Research Author grounding & prior-story linking (legacy `outside-in-web-iq` and `outside-in-web-kb` are retired). |
| **Azure Container Registry** (`<your-acr-name>`) | `privatelink.azurecr.io` | Disabled | Stores immutable `outside-in-api` and `outside-in-web` container images pulled via `AcrPull` by `outside-in-id` and `outside-in-web-id`. |
| **Azure Key Vault** (`<your-key-vault>`) | `privatelink.vaultcore.azure.net` | Disabled | Stores Entra auth client secret (optional) and future operator secrets via `Key Vault Secrets User`; core runtime requires zero static secrets. |
| **Internal ACA Environment** (`<your-aca-environment>`) | `<your-aca-domain>.<azure-region>.azurecontainerapps.io` | Internal VNet only (`<aca-private-static-ip>`) | Hosts `outside-in-web` (VNet HTTPS ingress) and `outside-in-api` (environment-internal ingress). |
| **Application Insights (Foundry-Connected)** (`<your-app-insights>`, optional explicit ref) | Azure Monitor Private Link Scope (`AMPLS` / `privatelink.monitor.azure.com`) | Private ingestion over AMPLS | Receives OpenTelemetry GenAI spans (MAF workflows/agents, Foundry `web_search`, `Microsoft-Decision-1.1`) so runs appear in **Microsoft Foundry Portal → Tracing** (auto-discovered from the Foundry project endpoint when `app_insights_name = null`). |

### Data-Plane Isolation & Web IQ Over Private Link

A core architectural invariant of Outside-in Insights is that **News Scout** gathers public web intelligence from approved domains, while **Research Author** never touches the Internet or Web IQ—all inside a workload subnet enforcing **`deny-internet-outbound`**:

- **Why Foundry `web_search` keeps News Scout containers 100% off direct Internet egress:**
  - `infra/apps.tf` sets `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` on `outside-in-api`. The containers make **zero** outbound connections to the public Internet.
  - News Scout invokes **Microsoft Web IQ** via the Foundry Responses API `web_search` tool over the private Microsoft Foundry endpoint (`/openai/v1/` → `privatelink.openai.azure.com` / `privatelink.services.ai.azure.com`), passing `filters.allowed_domains` (chunked `<= 100` domains).
  - Microsoft's managed Foundry / Web IQ service executes domain-filtered web retrieval server-side and returns `url_citation` annotations and `action.sources` back over Private Link (see [ADR-002](#3-adr-002-web-iq-discovery-via-microsoft-foundry-responses-api-web_search) for the Azure compliance-boundary notice and policy fallback).
- **Why Research Author and Action Agent have zero Internet access by construction:**
  - Research Author is wired strictly to the Blob-backed Knowledge Base (`outside-in-research-kb` → `outside-in-blob-ks` over `outside-in-insights` blob container) and Azure Blob Storage; **Action Agent** ([`DESIGN_PERSONA_ACTION_AGENT.md`](DESIGN_PERSONA_ACTION_AGENT.md)) is wired strictly to Azure Blob Storage and generates real `.pptx`, `.docx`, `.ics`, `.eml`, Teams Markdown, and SharePoint HTML artifacts 100% offline inside the private container.
  - Even if a prompt attempted to instruct Research Author or Action Agent to fetch a URL or search the web, neither has a `web_search` tool binding nor outbound Internet routing from the ACA subnet.

### Private Access & DNS Resolution

- **Single private FQDN:** Because `outside-in-web` reverse-proxies `/api/*` same-origin to the environment-internal `outside-in-api`, clients only need private routing and DNS resolution for one hostname (`<web-fqdn>`, exported by `terraform output -raw web_fqdn`) resolving to `<aca-private-static-ip>`.
- **Corporate VPN / ExpressRoute DNS forwarding:** Configure conditional DNS forwarding on corporate DNS servers for `<web-fqdn>` (or the shared `<your-aca-domain>.<azure-region>.azurecontainerapps.io` zone) to the Hub VNet's **Azure DNS Private Resolver** inbound endpoint (`<hub-dns-resolver-ip>`).
- **VNet-connected jump host or Azure Bastion:** Operators without hybrid corporate DNS forwarding can access `https://<web-fqdn>` directly from a VNet-connected jump host, Virtual Desktop, or via **Azure Bastion**, inheriting the hub-linked Private DNS zones automatically.

---

## 5. Security, Identity & Supply Chain

### 100% Entra ID Managed Identity RBAC

Outside-in Insights runs with **zero storage account keys**, **zero Foundry API keys**, **zero AI Search admin keys**, and **zero static secrets** in container environment variables (`provider "azurerm" { storage_use_azuread = true }`, `OUTSIDE_IN_AUTH_MODE=managed-identity`).

| Principal | Scope | Role / Role Definition ID | Purpose (Least Privilege) |
| --- | --- | --- | --- |
| `outside-in-id` (Workload UAMI) | Shared ACR | `AcrPull` | Pull the private container image for `outside-in-api`. |
| `outside-in-web-id` (Web UAMI) | Shared ACR; Entra client secret in Key Vault only when `entra_auth_client_secret_kv_uri` is set | `AcrPull`; `Key Vault Secrets User` on that one secret | Pull the `outside-in-web` image and identify the web app to `outside-in-api`. It has no Storage, Foundry, Speech or Search access. |
| `outside-in-id` (Workload UAMI) | Container `outside-in-insights` | `Storage Blob Data Contributor` | Read/write goals, `allowed_domains`, Evidence Ledger, Candidate Queue, Developments, briefs, addendums, podcast MP3s, persona workspaces, action reviews/items, and offline artifacts; isolated from sibling containers in the storage account. |
| `outside-in-id` (Workload UAMI) | Shared Foundry Account | `Cognitive Services OpenAI User` + `Cognitive Services User` + `Cognitive Services Speech User` | Invoke `gpt-6.2-sol` (including Responses API `web_search`), `text-embedding-3-large`, and Speech HD TTS via Entra ID tokens. |
| `outside-in-id` (Workload UAMI) | Shared Foundry Account | Custom Role `outside-in-decision-model-invoke` (`Microsoft.CognitiveServices/accounts/AIServices/providers/action`) | Single least-privilege dataAction required to invoke `Microsoft-Decision-1.1` (`Decision-1.1`) without granting broad account contributor rights. |
| `outside-in-id` (Workload UAMI) | Foundry Project `outside-in-insights` | `Foundry User` (`53ca6127-db72-4b80-b1b0-d745d6d5456d`) + `Foundry Agent Consumer` (`eed3b665-ab3a-47b6-8f48-c9382fb1dad6`) | Access project APIs and invoke Foundry Hosted Agents when `workflow_backend = "hosted"`. |
| `outside-in-id` (Workload UAMI) | Shared AI Search (Foundry IQ) | `Search Index Data Contributor` + `Search Service Contributor` | Query the offline Foundry IQ Research KB (`outside-in-research-kb`) for Research Author prior-story linking and corpus grounding. |
| `outside-in-id` (Workload UAMI) | Shared Key Vault | `Key Vault Secrets User` | Read-only access to Entra client secret or future operator secrets without key/certificate management rights. |
| Foundry Project SystemAssigned MI | Container `outside-in-insights`, Shared Foundry Account, Foundry Project, Shared AI Search | `Storage Blob Data Contributor`, `Cognitive Services OpenAI User`, `Cognitive Services User`, `Cognitive Services Speech User`, `outside-in-decision-model-invoke`, `Foundry User`, `Search Index Data Contributor`, `Search Service Contributor` | Enables project-managed operations, Foundry IQ connections, and Hosted Agent orchestration. |
| Hosted Agent MIs (`var.hosted_agent_identities`) | Container `outside-in-insights`, Shared Foundry Account, Foundry Project, Shared AI Search | Same least-privilege runtime set as project MI | Supports independent per-workflow Entra identities once Hosted Agents are published. |
| Shared AI Search MI (`var.search_managed_identity_principal_id`) | Container `outside-in-insights` | `Storage Blob Data Contributor` | Allows Foundry IQ (`azureBlob` Knowledge Source `outside-in-blob-ks`) to index curated blobs using managed identity with zero storage keys. |
| Optional Operator (`var.operator_principal_object_id`) | Foundry Project + Container `outside-in-insights` | `Foundry User`, `Azure AI Project Manager` (`eadc314b-1a2d-4efa-be10-5d325db5065e`), `Storage Blob Data Contributor` | Operator administration of the Foundry project and blob container over private VNet access. |
| `outside-in-id`, Foundry Project MI, Hosted Agent MIs (`var.hosted_agent_identities`) | Optional Shared Application Insights (`var.app_insights_name`) | `Monitoring Metrics Publisher` | Conditional Entra ID telemetry ingestion permission when `app_insights_name` is set, supporting OpenTelemetry GenAI export to **Microsoft Foundry Portal → Tracing** over AMPLS. |

### End-User Authentication (ACA Built-in Microsoft Entra ID Auth)

- **Mandatory Entra ID Sign-In on `outside-in-web`:** `outside-in-web` enforces **Microsoft Entra ID authentication** via **Azure Container Apps Built-in Authentication** (OpenID Connect against `https://login.microsoftonline.com/<tenant-id>/v2.0` with an enterprise Entra ID app registration `<client-id>`).
- **Zero Anonymous App Access:** Unauthenticated browser requests to `https://<web-fqdn>` are intercepted by the ACA Built-in Auth platform layer and redirected to Microsoft Entra ID before reaching `nginx-unprivileged` or proxying `/api/*` to `outside-in-api`.
- **Same-Origin Identity Propagation & Probe Continuity:** Authenticated requests carry platform-verified Entra ID identity headers (such as `X-MS-CLIENT-PRINCIPAL`) to nginx, which forwards the user to `outside-in-api` as described below; ACA readiness probes continue to validate `/health` internally.
- **Zero Committed Auth Secrets:** Tenant IDs, client IDs, and secret references remain strictly in gitignored deployment configuration (`infra/terraform.tfvars`) or Key Vault-backed ACA secrets—never in source control.

### Service-to-Service Authentication (`outside-in-web` -> `outside-in-api`)

Other apps can share the ACA environment and reach its internal ingress, so `outside-in-api` does not treat network location as proof of identity.

- **Who can call:** Built-in auth on `outside-in-api` returns `401` to unauthenticated requests on every path and accepts only tokens issued to the `outside-in-web-id` managed identity (`allowedApplications` and `allowedPrincipals`). ACA readiness probes reach the container directly and are unaffected.
- **Token audience:** A second app registration (`entra_api_auth_client_id`) exists only to name the API as a token audience. It has no secret, redirect URI or permissions.
- **How the token is sent:** `web/docker/api_token.js` (nginx njs) gets the token from the ACA identity endpoint, keeps it in nginx shared memory and renews it five minutes before expiry. If no valid token is available, `/api/*` returns `503`. The access log records `api_auth=attached`, never the token.
- **Signed-in user:** API auth overwrites `X-MS-CLIENT-PRINCIPAL*` with the web app's identity. nginx therefore forwards the user in `X-Outside-In-User-Principal` and `X-Outside-In-User-Name`, always overwriting browser-supplied values. It does not forward the browser's cookie or `Authorization` header.
- **Upgrading an existing deployment:** Build and pin the new images first (`Start-OutsideInDeploy.ps1 -SkipTerraform`), because an older web image cannot call the API over HTTPS. Then apply Terraform once with `-var api_auth_enforced=false`, confirm `/api/` lines in the web log show `api_auth=attached` with successful statuses, then run the normal deployment with `-ImageBuildMode Skip`. If the API then rejects the web app's token, re-apply with `false` to roll back. A single apply would make the API HTTPS-only while the old web revision still calls it over HTTP. Release verification fails until enforcement is on.
- **Local development:** With `API_AUTH_RESOURCE` unset, nginx sends no token and can use plain HTTP (`API_UPSTREAM_SCHEME=http`).

### Container, Network & Application Hardening

- **Multi-Stage Non-Root Containers:**
  - `api/Dockerfile`: Multi-stage `python:3.14-slim` build; uninstalls `pip` in the runtime layer; runs as non-root `USER 10001` (`--shell /usr/sbin/nologin`); listens on unprivileged port `8000` with `/health` readiness probe.
  - `web/Dockerfile`: Multi-stage `node:22-alpine` -> `nginxinc/nginx-unprivileged:1.27-alpine`; runs as non-root `USER 101`; listens on unprivileged port `8080` with `/health` probe; enforces `server_tokens off`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin` (required for ACA Built-in Entra Auth CSRF validation on browser `POST` requests while stripping `Referer` on all cross-origin traffic), and strict CSP (`default-src 'self'; connect-src 'self'; frame-ancestors 'none'`).
  - `outside-in-web` sets `NGINX_ENVSUBST_FILTER=^API_UPSTREAM(_SCHEME)?$` so only `${API_UPSTREAM}` and `${API_UPSTREAM_SCHEME}` are templated and rewrites the upstream `Host` header to the API's internal FQDN for ACA Envoy routing. The API certificate is verified against that name.
- **Optional Private / Corporate Package Registry Support (Zero Committed Credentials):**
  - Docker builds support enterprise-managed private/corporate npm and PyPI registries via build-time arguments—`--build-arg NPM_REGISTRY=<url>` for `web/Dockerfile` (optional; defaults to standard npm resolution when omitted) and `--build-arg PIP_INDEX_URL=<url>` for `api/Dockerfile` (required build arg so operators explicitly provide their corporate PyPI mirror or standard PyPI index rather than hardcoding an index URL in source control).
  - Build arguments are consumed only in the builder stage and never persisted into final runtime container layers; `.npmrc` and `pip.ini` are explicitly `.gitignore`d and must never be committed.
- **CVE Auditing:**
  - Local CI enforces `pip check` + `pip-audit` for Python dependencies and `npm audit --omit=dev --audit-level=high` for production web dependencies prior to image builds and deployment.
- **SSRF & Input Defenses:**
  - Owner-submitted and agent-discovered URLs are validated by `api/app/security.py` (strict `https://` scheme allowlist, rejection of loopback, link-local, RFC 1918 private, and cloud metadata IP ranges, plus strict domain normalization).
  - In Azure, `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` combined with the `deny-internet-outbound` subnet NSG enforces a hard network boundary: external web discovery flows exclusively through Microsoft Foundry Responses API `web_search` over the Foundry Private Endpoint, and deterministic code guardrails discard any claim lacking a verified `url_citation` annotation on a normalized trusted domain.
- **Public-Repo Hygiene:**
  - `.gitignore` excludes `.env`, `*.tfvars` (except `infra/terraform.tfvars.example`), `*.tfstate*`, `*.tfplan`, `.npmrc`, `pip.ini`, keys/certificates, and local data directories.
  - `scripts/Test-SecretHygiene.ps1` scans every tracked and stageable file for private keys, npm/storage/SAS/bearer tokens, personal user paths, private RFC 1918 IPs, and real subscription GUID paths (plus optional gitignored `.secret-hygiene.local.json` environment blocklists).

---

## 6. Local CI/CD Pipeline (No GitHub Actions)

Because the deployment targets (ACR, Internal ACA, Microsoft Foundry, Storage, and Foundry IQ) sit strictly behind Azure Private Link, **GitHub-hosted runners cannot reach deployment endpoints** without relaxing the zero-trust network boundary. All CI validation and CD deployment gates therefore execute locally via PowerShell and Python scripts (verified by local CI to have zero `.github/workflows` files); organizations operating self-hosted VNet runners can invoke the same scripts directly.

While running the application itself always requires live Microsoft Foundry LLMs, the automated **`pytest` unit tests** inside `scripts/Invoke-LocalCI.ps1` execute against **isolated deterministic mock fixtures** (including a fake Responses API client for `web_search` sweeps) so local CI validates workflow logic, citation guardrails, evaluator gating, SSRF defenses, and API contracts without consuming live inference tokens or requiring Azure credentials.

### Pipeline Stages

```text
  Stage 1: Hygiene & Static Gates      scripts/Invoke-LocalCI.ps1
    ├── Test-SecretHygiene.ps1         (zero secrets, GUIDs, private IPs, env leaks)
    ├── Verify no .github/workflows    (local CI/CD enforcement)
    ├── ruff check + ruff format       (agents/, api/, hosted/, scripts/)
    ├── pytest (isolated mock fixtures)(agents/tests, api/tests — zero live tokens)
    ├── build_hosted_packages.py --check
    ├── pip check + pip-audit          (Python CVE gate)
    └── npm typecheck + vitest + vite build + npm audit --omit=dev --audit-level=high

  Stage 2: Infrastructure Validation   infra/
    ├── terraform fmt -check -recursive
    ├── terraform init -backend=false
    └── terraform validate

  Stage 3: Private Image Build & Push  (over private VNet connectivity / private ACR)
    ├── docker build -f api/Dockerfile --build-arg PIP_INDEX_URL=<index-url> .
    ├── docker build -f web/Dockerfile [--build-arg NPM_REGISTRY=<registry-url>] web/
    └── Push immutable sha256 digests to <your-acr-name>.azurecr.io

  Stage 4: Controlled Deployment       scripts/Deploy-OutsideInLab.ps1 & Start-OutsideInDeploy.ps1
    ├── Step=Plan      -> terraform plan -var-file=infra/terraform.tfvars -out=tfplan
    ├── Step=Terraform -> terraform apply tfplan (bootstrap -> immutable digests)
    ├── Provision-FoundryIQ.py         (create/update offline Blob KS & Research KB via Entra ID; legacy web KS/KB retired)
    ├── Publish 6 dual-protocol Foundry Hosted Agents (`responses` 2.0.0 + `invocations` 2.0.0) & set `workflow_backend = "hosted"`
    └── Provision-FoundryRoutines.py   (apply & verify 5 scheduled Microsoft Foundry Routines via Entra ID `api-version=v1`)

  Stage 5: Private E2E Verification    (via Corporate VPN / ExpressRoute or Azure Bastion)
    ├── Verify GET https://<web-fqdn>/health & GET https://<web-fqdn>/api/status
    ├── Trigger workflows against live Foundry models & verify Decision-1.1 + Blob persistence
    └── Verify UI flows (Today's News + References, Actions Already Taken + offline artifact downloads & HITL workspace commits, Trusted Sites, Weekly Podcast, single-turn feedback, A11y themes)
```

### Bootstrap vs. Steady-State Deployment Sequence

1. **Bootstrap apply (`api_image = null`, `web_image = null`):** `infra/apps.tf` automatically falls back to `var.placeholder_image` on port `80` while creating the Resource Group, `outside-in-id` and `outside-in-web-id` UAMIs, `outside-in-insights` Foundry project, `outside-in-insights` Blob container (via ARM control plane), least-privilege RBAC assignments, and both Container Apps.
2. **Image publish & steady-state apply:** Build `outside-in-api` and `outside-in-web` using your configured package registries (`PIP_INDEX_URL` and optional `NPM_REGISTRY`), push immutable `@sha256:<digest>` references to `<your-acr-name>.azurecr.io`, set `api_image` and `web_image` in gitignored `infra/terraform.tfvars`, and re-apply. `apps.tf` automatically switches target ports to `8000` (API) and `8080` (Web) with `/health` HTTP readiness probes.
3. **Foundry IQ, Dual-Protocol Hosted Agents & Foundry Routines activation:** Run `scripts/Provision-FoundryIQ.py` over private VNet connectivity to configure **only** the offline Research Author resources: **`outside-in-blob-ks`** (`kind: "azureBlob"`) and **`outside-in-research-kb`** (`outputMode: "extractiveData"`). Legacy scout web KS/KB provisioning (`outside-in-web-iq` / `outside-in-web-kb`) is retired because scouts invoke Foundry Responses API `web_search` directly (any pre-existing web KS/KB resources in Azure AI Search are left untouched, never destructively deleted). Publish all six dual-protocol **Foundry Hosted Agents** (`responses` `2.0.0` + `invocations` `2.0.0`, including `outside-in-action-agent`), populate `hosted_agent_identities` and switch `workflow_backend = "hosted"` in `infra/terraform.tfvars`, and run `scripts/Provision-FoundryRoutines.py --mode apply` + `--mode verify` to activate the five scheduled **Microsoft Foundry Routines** (`*/5 * * * *` and `0 8 * * 0` UTC) as the sole scheduler.
