# Architecture & UX Design Specification — Persona-Driven Action Agent & Real Artifact Generation

**Repository:** `outside-in-insights`  
**Branch:** `feat/persona-action-agent`  
**Architectural Alignment:** Outside-in Insights (Business Pattern), Bounded Autonomy (Technical Pattern), Private Foundry Stock-and-Loop (Implementation Pattern)

---

## 1. Executive Summary & Design Goals

This specification defines a **6th connected Microsoft Agent Framework (MAF) workflow — `ActionAgent`** — that converts verified external intelligence (`ResearchArticle` briefs and weekly `Trends to Watch`) into **role-specific next steps and real downloadable artifacts** for **3 fixed Insurance Industry personas**, while keeping the human user explicitly in control.

### Core Design Principles
1. **Zero "Hypothetical" Leakage into Artifacts:** The simulated demo setup (fictional carrier **Crestline Specialty Insurance** and each persona's Outlook Mail, Teams Chat, Outlook Calendar, and SharePoint workspace) is framed once in the website UI. Every generated email, PowerPoint deck, Word proposal/memo, calendar invite, Teams message, and SharePoint brief reads 100% naturally as real work product.
2. **Real, Downloadable, Offline-Generated Artifacts:** Generates genuine `.pptx`, `.docx`, `.ics`, `.eml`, Teams Markdown/cards, and SharePoint HTML/Markdown pages 100% offline inside the private Zero-Public-IP container and persists them in Azure Blob Storage / `.local-data/`.
3. **Full Bounded Autonomy Compliance:** `ActionAgent` is **strictly offline** (zero `web_search` or direct Internet bindings), uses a **two-stage quality gate** (deterministic pre-eval code validator + `Microsoft-Decision-1.1` `EvalAgent` up to 4 cycles), runs on a `300s` single-flight lease with `<= 1` review per scheduled tick, participates in `11/20` eval-trend self-adaptation, and supports single-turn `FeedbackProvider` steering.
4. **Zero Seeded Demo Articles Preserved:** Only the 3 persona profiles and their simulated M365 workspace fixtures are seeded on fresh startup (matching how Owner Goals and initial trusted sites are seeded in `seed_data.py`). All actions and artifacts are generated live by `gpt-6.2-sol` + `Microsoft-Decision-1.1` from real published news stories and weekly trends.
5. **Human-in-the-Loop Control & Visible Commit:** Drafted items appear immediately under **"Actions Already Taken"** with inline previews and download links, clearly marked `Awaiting Approval`. Clicking **Approve & Send / Book / Post / Publish** commits the draft live into the persona's simulated Outlook, Teams, Calendar, or SharePoint workspace; inline editing regenerates the real binary artifact atomically.

---

## 2. Fictional Company & 3 Fixed Insurance Personas

All fictional addresses and domains use RFC 2606 `.example` domains to guarantee public-repo secret hygiene (`scripts/Test-SecretHygiene.ps1`) and zero collision with real people or companies.

### Fictional Carrier: **Crestline Specialty Insurance** (`crestline-ins.example`)
- **Flagship Commercial Products:**
  1. **CrestGuard Parametric Wind & Flood** — index-triggered commercial property protection filling NFIP and high-deductible catastrophe gaps.
  2. **CyberShield Excess Layer** — $10M–$25M excess cyber liability for mid-market logistics, hospitality, and manufacturing accounts.
  3. **FleetTelemetry Commercial Auto** — telematics-priced commercial fleet coverage with active loss-control analytics.

### Persona Profiles & Seeded Simulated M365 Workspaces

| Persona ID | Name & Role | Job Mandate | Simulated M365 Workspace Resources (`personas/{id}/workspace.json`) | Typical Agent Next Steps & Artifacts |
| --- | --- | --- | --- | --- |
| `commercial_ae` | **Elena Vance**<br />Commercial Account Executive | Grow and retain mid-market commercial property, parametric, and specialty accounts; partner with brokers and underwriting to pitch timely coverage upgrades. | **Outlook Mail:** 4 threads (Harborline Logistics CFO renewal/flood gap, Alder & Birch Risk Partners broker note on convective storm deductibles, Underwriting Q2 parametric capacity memo, Bluewater Coastal Hospitality renewal prep).<br />**Teams:** `#commercial-sales-desk`, `#underwriting-broker-sync`.<br />**Calendar:** Rolling 5-business-day schedule with realistic meetings + guaranteed open slots.<br />**SharePoint (`Commercial Sales & Product Hub`):** Product sheets (CrestGuard, CyberShield, FleetTelemetry), Account Dossiers (Harborline, Bluewater, Summit Manufacturing), Proposal Template. | Pitch deck (`.pptx`) for an exposed account; commercial product proposal (`.docx`); client/broker outreach email (`.eml` with attached deck/proposal); customer briefing calendar invite (`.ics`); Teams pricing/capacity ping. |
| `chief_risk_actuary` | **Marcus Thorne, FCAS**<br />Chief Risk & Actuarial Lead | Monitor catastrophe loss severity, secondary perils, reinsurance treaty pricing, loss-reserve adequacy, and actuarial AI model performance to protect combined ratio. | **Outlook Mail:** 4 threads (Northstar Re Advisory treaty renewal prep, CFO Q2 Reserve Committee agenda, Cat-model vendor v4.2 release note, Claims VP severe convective storm severity alert).<br />**Teams:** `#actuarial-cat-modeling`, `#reinsurance-treaty-war-room`.<br />**Calendar:** Rolling 5-business-day schedule (Reserve Committee prep, Treaty Dry Run, open review slots).<br />**SharePoint (`Actuarial & Enterprise Risk Library`):** 2026 Cat Treaty Attachment Summary, Secondary Peril Loss Ratio Baseline, Reserve Sensitivity Playbook, AI Pricing Model Inventory. | Technical risk/reserve sensitivity memo (`.docx`); executive/committee risk briefing deck (`.pptx`); SharePoint actuarial advisory page; Treaty/Claims review meeting invite (`.ics`); Teams alert or email (`.eml`) to CFO / Northstar Re. |
| `regulatory_counsel` | **Priya Nair, JD**<br />VP, Regulatory & Compliance Counsel | Track NAIC model bulletins, state DOI rate-filing rulings, AI governance requirements, and solvency legislation; translate regulatory shifts into policy updates and controls. | **Outlook Mail:** 4 threads (State DOI third-party AI vendor inquiry, Chief Underwriting Officer question on NAIC AI Model Bulletin documentation, Outside counsel rate-filing timeline note, Internal Audit AI control checklist request).<br />**Teams:** `#regulatory-watch-legal`, `#ai-governance-council`.<br />**Calendar:** Rolling 5-business-day schedule (AI Governance Council, State Filing Review, open slots).<br />**SharePoint (`Legal & Regulatory Compliance Portal`):** Crestline AI Governance Policy v2.1, Multi-State Rate Filing Tracker, NAIC Model Bulletin Mapping Matrix, Vendor Model Risk Checklist. | Compliance gap analysis & policy redline memo (`.docx`); AI Governance Council briefing deck (`.pptx`); SharePoint regulatory compliance advisory; email (`.eml`) to Underwriting/Audit/outside counsel; alignment review invite (`.ics`); `#ai-governance-council` Teams brief. |

---

## 3. Agent Architecture — 1 Role-Aware `ActionAgent` MAF Workflow

### File Layout
```text
agents/src/outside_in_agents/
├── action_agent.py                  # Explicit MAF Executor class (ActionAgent) + system instructions
├── action_agent_workflow.py         # Top-level MAF WorkflowBuilder graph (ActionAgent -> EvalAgent, <= 4 cycles)
└── helpers/
    ├── persona_seed_data.py         # 3 fixed Insurance personas & rolling M365 workspace fixtures
    ├── action_validator.py          # Deterministic pre-eval validator (citations, M365 targets, calendar, no-meta)
    └── action_artifacts.py          # Offline real binary/file builders (.pptx, .docx, .ics, .eml, Teams, SharePoint)
```

### Bounded Autonomy Flow
1. **Eligibility & Scheduling:** Reviews published `ResearchArticle`s (`is_top_story_of_day` OR `importance >= 65` OR `novelty >= 70` OR `breadth >= 70`) and `PodcastEpisode.trends_segment` (*Trends to Watch*). Scheduled Foundry Routine (`outside-in-action-agent-routine`, `*/5 * * * *` UTC, `{"max_items": 1}`) acquires `leases/action_agent.json` (`300s`), picks at most 1 due `(persona_id, source_type, source_id)` with round-robin fairness across the 3 personas, and exits with zero LLM/eval calls when idle. Manual UI triggers support `persona_id`, `source_type`, `source_id`, `force=True`, and `max_items`.
2. **Two-Stage Quality Gate (`max_attempts = 4`):**
   - **Deterministic Pre-Eval Validator (`action_validator.py`):** Verifies citation `evidence_id` grounding against source `evidence_refs`, M365 recipient/channel/SharePoint library existence, conflict-free weekday calendar slots, zero meta-demo words (`hypothetical`, `simulated`, `fictional`), and structured payload completeness.
   - **`Microsoft-Decision-1.1` `EvalAgent`:** Grades format, goal alignment, language, instruction compliance, role relevance, and human-in-control draft framing; feeds `11/20` eval trends and accepts single-turn `FeedbackProvider` addendums (`addendums/action_agent.json`).
3. **Offline Artifact Materialization (`action_artifacts.py`):** Generates real `.pptx` (`python-pptx`), `.docx` (`python-docx`), `.ics` (RFC 5545), `.eml` (RFC 5322 `X-Unsent: 1`, auto-attaching companion `.pptx`/`.docx`), Teams `.md`/JSON card, and SharePoint `.html`/`.md` page, persisted to `actions/artifacts/{action_id}/{filename}`.
4. **Resilience:** Exponential backoff (`15m -> 60m -> 240m`) + 3-strike quarantine (`action_review_quarantined` notification) with one-click requeue.

---

## 4. Storage Layout & REST API

### Storage Paths (`StorageRepository`)
- `personas/profiles.json` — 3 fixed Insurance personas (seed-once)
- `personas/{persona_id}/workspace.json` — simulated Outlook/Teams/Calendar/SharePoint state
- `actions/reviews/{review_id}.json` + `actions/reviews/_index.json`
- `actions/items/{action_id}.json` + `actions/items/_index.json`
- `actions/artifacts/{action_id}/{filename}` — binary/text artifact blobs
- `addendums/action_agent.json`, `eval_trends/action_agent.json`, `leases/action_agent.json`, `workflow_heartbeats/action_agent.json`

### FastAPI Endpoints (`api/app/routers/actions.py`)
- `GET /api/personas` — list 3 personas + pending/approved counts + workspace counts
- `GET /api/personas/{persona_id}/workspace` — simulated Outlook Mail, Teams, Calendar, SharePoint
- `POST /api/personas/{persona_id}/workspace/reset` — reset simulated commits to seeded state
- `GET /api/actions` — list/filter actions + review records + `counts_by_source` / `counts_by_persona`
- `GET /api/actions/{action_id}` — single action detail
- `PATCH /api/actions/{action_id}` — inline edit draft payload + regenerate real binary artifact
- `POST /api/actions/{action_id}/approve` — approve & atomically commit into persona's simulated M365 workspace
- `POST /api/actions/{action_id}/dismiss` — dismiss draft
- `GET /api/actions/{action_id}/artifact` — authenticated download (`nosniff`, sanitized filename, sandboxed HTML CSP)
- `POST /api/actions/review` — on-demand trigger (`persona_id`, `source_type`, `source_id`, `force`, `max_items`)
- `POST /api/actions/reviews/{review_id}/requeue` — requeue quarantined review

---

## 5. Botanical Folio UX & Hosted/Terraform Wiring

- **Header (`Header.tsx`):** Adds **`Actions Already Taken`** nav tab with pending-approval count pill alongside `Today's News`, `Weekly Podcast`, and `Trusted Sites`.
- **Per-Story & Trend Links:** `ArticleCard.tsx` and `WeeklyPodcastPage.tsx` show clickable **`Actions Already Taken (N)`** badges (or **`Generate Actions`**) deep-linking into filtered actions.
- **`ActionsAlreadyTakenPage.tsx`:** 3-Persona Switcher, collapsible Demo Workspace Context strip, `Run Persona Review Now` & `Reset Demo Workspace` actions, **`Action Queue & Artifacts`** (rich inline previews for `.pptx` slide carousel, `.docx` structured doc, `.ics` invite, `.eml` email, Teams card, safe SharePoint page + download + Approve/Edit/Dismiss + single-turn Feedback), and **`Simulated M365 Apps`** (`Outlook Mail | Teams Chat | Outlook Calendar | SharePoint`) updating live upon approval.
- **Hosted Agent #6, Routine #5 & Terraform:** Dual-protocol `hosted/entrypoints/action_agent_main.py`, `outside-in-action-agent` in `hosted/azure.yaml.template`, `outside-in-action-agent-routine` (`*/5 * * * *` UTC) in `scripts/Provision-FoundryRoutines.py`, and env-var wiring in `infra/{variables,apps,terraform.tfvars.example}` (zero new Azure PaaS resources, zero Public IPs).
