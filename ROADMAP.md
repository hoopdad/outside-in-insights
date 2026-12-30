# Outside-in Insights — Public Product Vision, Functional Requirements & Roadmap

> **Document Purpose:** This public roadmap documents the **outcome-based product vision**, the **delivered functional requirements** currently shipped in `Outside-in Insights`, and the **future evolution horizon** under exploration. It supersedes the completed internal Web IQ discovery redesign plan (now fully delivered and verified in `main`).
>
> **Public Reference Notice:** Items in the [Roadmap & Evolution Horizon](#roadmap--evolution-horizon-future-exploration) represent directional exploration grounded in documented architecture caveats and community feedback—not committed release dates or service-level guarantees.

---

## Product Outcome Vision

Most enterprise analytics look **inside-out**—tracking internal revenue, queues, and telemetry—while external regulatory changes, market shifts, and competitive moves arrive through noisy keyword alerts or ad-hoc link forwarding. Generic AI digests often trade credibility for speed, blending unverified commentary with broken or missing citations.

**Outside-in Insights** delivers a calm, continuous **outside-in operating rhythm** powered by **persistent, proactive agents** (*human-led, agent-operated*, *HITL by design*) for executives, product leaders, architects, and business-line personas:

- **What it achieves:** Continuously monitors curated, trustworthy external sources against plain-language **Owner Goals**, verifies every factual claim against approved URLs, synthesizes multi-source developments strictly offline, delivers intelligence at the reader's chosen depth—from a 10-second scan to a cited two-page brief or a commute-ready weekly audio broadcast—and proactively prepares role-specific next steps with real offline `.pptx`, `.docx`, `.ics`, `.eml`, Teams, and SharePoint artifacts awaiting explicit human approval.
- **How it stays trustworthy over months:** Applies **Bounded Autonomy**—combining deterministic code guardrails, independent decision-model evaluation (`Microsoft-Decision-1.1`), durable atomic storage stocks, native serverless scheduling (**5 Microsoft Foundry Routines** invoking **6 GA dual-protocol Hosted Agents**), and three nested feedback loops (per-draft repair, cross-run trend adaptation, and low-friction single-turn human steering).
- **Why this repository exists:** Serves both as a working zero-trust enterprise reference implementation on **Microsoft Foundry** and **Microsoft Azure**, and as a learner-friendly showcase of three reusable patterns (*Persistent, Proactive Agents for Enterprise Business Processes*) documented in [`docs/PATTERNS.md`](docs/PATTERNS.md):
  1. **Business Pattern:** [Outside-in Insights](docs/PATTERN_OUTSIDE_IN_INSIGHTS.md)
  2. **Technical Pattern:** [Bounded Autonomy](docs/PATTERN_BOUNDED_AUTONOMY.md)
  3. **Implementation Pattern:** [Private Foundry Stock-and-Loop](docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md)

---

## Delivery Status at a Glance

| Milestone Area | Status | Key Outcome Delivered |
| --- | --- | --- |
| **Core Multi-Agent Research & Editorial SPA** | **Shipped** | 6 cyclic Microsoft Agent Framework (MAF) workflows, live Microsoft Foundry LLMs (`gpt-6.2-sol` + `Microsoft-Decision-1.1`), Botanical Folio WCAG AAA UI, zero seeded demo articles, zero stub runtime mode |
| **Web IQ Discovery Redesign & Claim-Level Provenance** | **Shipped** | Foundry Responses API `web_search` (`filters.allowed_domains` chunked `<= 100`), deterministic `url_citation` code guardrails, isolated Companion Candidate Queue, offline 2-pass Development clustering, deterministic citation validator, weekly Top-7 re-rank + citation-backed *Trends to Watch* ([ADR-002](docs/ARCHITECTURE.md)) |
| **Weekly Audio Intelligence** | **Shipped** | Rotating US / UK / AUS Foundry Speech Neural HD voices, personalized Entra greeting, explicit spoken transitions & calibrated acoustic pauses, HTTP `206` Range streaming, 4-episode retention |
| **Persona-Driven Action Agent, Offline Artifacts & HITL M365 Workspace** | **Shipped** | Strictly offline 6th MAF workflow (`action_agent`, Blob Storage only) for 3 fixed **Crestline Specialty Insurance** personas, deterministic `action_validator.py` pre-eval gate + `Microsoft-Decision-1.1`, real offline `.pptx`/`.docx`/`.ics`/`.eml`/Teams/SharePoint builders (`action_artifacts.py`), exponential backoff (`15m -> 60m -> 240m`) + 3-strike quarantine, and Botanical Folio **`Actions Already Taken`** HITL commits into simulated Outlook, Teams, Calendar, and SharePoint ([Design Spec](docs/DESIGN_PERSONA_ACTION_AGENT.md)) |
| **Systems Thinking Resilience & Self-Adaptation** | **Shipped** | Atomic ETag Blob stocks, `300s` single-flight leases, FIFO oldest-first draining with exponential backoff & 3-strike quarantine, `11/20` eval-trend live instruction refinement with one-click Acknowledge/Revert |
| **Native Serverless Scheduling & Decision-1.1 Vetting** | **Shipped** | 5 Microsoft Foundry Routines as sole scheduler (ACA Jobs completely retired), 6 GA dual-protocol non-blocking Hosted Agents (recommended Foundry path after Dec 1, 2026 visual Workflow Agents retirement), `Microsoft-Decision-1.1` AI-slop/plagiarism candidate vetting backed by a deterministic 5-gram floor |
| **Private Zero-Trust Enterprise Topology & Tracing** | **Shipped** | Internal Azure Container Apps with zero Public IPs ([ADR-001](docs/ARCHITECTURE.md)), enforced Entra ID Built-in Auth, 100% Managed Identity RBAC, Private Link, default-on Foundry OpenTelemetry GenAI Tracing via AMPLS, local CI & secret-hygiene gates |
| **Next-Horizon Capabilities** | **Exploring** | Passage-verified top-story quotes, site-reputation scoring, live Microsoft Graph M365 write connectors & MCP feeds, Foundry Autopilot blueprint publishing with Entra Agent IDs, multi-owner workspaces, policy-fallback & sovereign discovery adapters, benchmark telemetry, opt-in digest delivery |

---

## Delivered Functional & Outcome-Based Requirements (Shipped)

Every requirement below captures a stakeholder outcome established across the design and build lifecycle of Outside-in Insights, traced directly to how the shipped repository satisfies it. For detailed architect cards (`F-01`–`F-24` and `T-01`–`T-21`), see the paired [**Functional Architecture Playbook**](docs/FUNCTIONAL_PLAYBOOK.md) and [**Technical Architecture Playbook**](docs/TECHNICAL_PLAYBOOK.md).

### 1. Goal-Anchored Discovery & Curated Trust Boundary

| Outcome Requirement | Shipped Capability & Guardrail |
| --- | --- |
| **Align every agent to shared Owner Goals & language** | Owner Goals (`goals[]`) and preferred output language live in durable Azure Storage and govern all six workflows. Each goal acts as a daily discovery facet for external sweeps and an evaluation anchor for quality checks. |
| **Sweep all approved sources daily without brittle scraping** | **News Scout** sweeps at most 1 due goal facet per run (24-hour per-facet cooldown with overlap) across all active trusted domains via Microsoft Foundry Responses API `web_search` (**Microsoft Web IQ**), automatically chunking `filters.allowed_domains` at the verified `<= 100`-domain platform cap with native apex-to-subdomain matching. |
| **Discover valuable new sources without contaminating evidence** | After each trusted sweep, News Scout runs 1 unrestricted companion `web_search` on the facet's top development hints and routes cited non-trusted, non-blocked domains strictly into an isolated **Companion Candidate Queue**—never into the Evidence Ledger. |
| **Reject AI-generated slop, off-topic filler, and plagiarism** | **Trusted Source Scout** vets at most 1 eligible candidate domain per run (24-hour cooldown) using **`Microsoft-Decision-1.1`** across goal relevance, AI-slop risk, and paraphrased plagiarism, anchored by a non-waivable deterministic **5-gram verbatim overlap floor** (`>= 45%` high, `>= 22%` medium). |
| **Reduce approval toil for authoritative sources without runaway trust loops** | Seeded with curated baseline domains and deterministic auto-approval for strict `.gov` suffixes (rejecting lookalikes) and Fortune 500 corporate websites whose peer TLS certificate organization matches official `.gov` corporate filings. Owners can toggle **"Trust sites to which this site links"** per source, hard-capped at propagation **depth `<= 1`** and **`<= 10` promotions per parent**. |
| **Surface broken sources calmly and respect owner decisions** | Unreachable trusted sites trigger an owner alert after 3 consecutive days of failure and pause retries; choosing **Keep Paused** records durable `alert_acknowledged` state to close the feedback loop and prevent alert fatigue. |

### 2. Claim-Level Provenance & Strictly Offline Synthesis

| Outcome Requirement | Shipped Capability & Guardrail |
| --- | --- |
| **Guarantee claim-level provenance with zero uncited facts** | Deterministic Python code guardrails in News Scout retain an `EvidenceRecord` **only** when its URL appears in native Responses API `url_citation` annotations **and** its normalized domain belongs to the approved trusted list. Uncited or untrusted claims are dropped in code, and ledger deduplication enforces novelty by URL + claim hash. |
| **Be transparent about quote verification boundaries** | Because Web IQ does not return raw HTML passages and containers enforce zero direct Internet egress, extracted quotes are transparently labeled **"quoted by agent from source"** in the UI rather than overclaiming byte-exact HTML diffing. |
| **Isolate research synthesis completely from the open Internet** | **Research Author** and its citation validator are strictly offline by construction—holding zero `web_search`, HTTP, or crawler bindings and reading exclusively from Azure Blob Storage and the offline **Foundry IQ Blob Knowledge Base** (`outside-in-research-kb` -> `outside-in-blob-ks`). |
| **Consolidate multi-source coverage into ranked Developments with story lineage** | Offline Pass 1 clusters Evidence Ledger records across goal facets and a ~48-hour lookback window into coherent **Developments**, querying offline Foundry IQ to link updates back to earlier coverage (`story_parent_id`) **without penalizing novelty**. |
| **Rank what truly matters using clear industry criteria** | Developments are scored via `Microsoft-Decision-1.1` using **`importance = 0.6 × breadth + 0.4 × novelty`**, where novelty means industry-first significance and breadth means industry-wide impact. The highest-ranked development each day is highlighted as **Top Story of the Day**. |
| **Enforce deterministic citation integrity ahead of LLM evaluation** | Before `Microsoft-Decision-1.1` evaluates a draft, a network-free Python **citation validator** verifies that every factual sentence maps to existing evidence IDs, every evidence ID resolves to a trusted URL, and zero orphaned IDs exist. Failures bounce directly back to the author within the 4-cycle repair budget. |
| **Deliver 100% live agent-authored intelligence with zero fake content** | Initialization seeds only Owner Goals, initial trusted domains, and the 3 fixed Crestline Specialty Insurance persona profiles/workspaces—never demo articles or pre-generated actions. Running the application always requires live Microsoft Foundry models (`OUTSIDE_IN_AGENT_MODE=real`); deterministic mocks exist strictly inside automated unit tests. |

### 3. Calm Executive Consumption & Low-Vision Accessibility

| Outcome Requirement | Shipped Capability & Guardrail |
| --- | --- |
| **Read at the exact depth the moment requires** | Every development brief on **Today's News** opens across four synchronized tabs—**`2 Sentences`** (10-second scan), **`2 Paragraphs`** (1-minute context), **`2 Pages`** (full cited brief), and **`References`** (per-claim quotes, domains, reported dates, clickable trusted URLs)—plus a clickable **"Story update"** badge linking back to prior coverage. |
| **Create an uplifting, calm editorial aesthetic ("moves without moving")** | The **Botanical Folio** React + TypeScript SPA pairs calm visual pacing and a compact, museum-matted dynamic hero banner across **Day (Light)**, **Night (Dark)**, and **High-Contrast** themes, with reverse-chronological pagination and clear site-governance controls on **Trusted Sites**. |
| **Support low-vision readers inside zero-egress private networks** | Self-hosts **Literata** display typography with **Atkinson Hyperlegible Next** and **Atkinson Hyperlegible Mono** (zero external font CDNs), WCAG AAA body-ink contrast, an **All-Sans** headline toggle, **100% / 112% / 125%** text scaling, **Reduced Motion**, and full keyboard dismissal (`Escape`). |

### 4. Personalized Weekly Audio Intelligence

| Outcome Requirement | Shipped Capability & Guardrail |
| --- | --- |
| **Turn the week's highest-impact shifts into a commute-ready broadcast** | Scheduled weekly (Sundays 08:00 UTC), **Podcast Producer** re-ranks the entire week's developments by `novelty × breadth` (`0.6 × breadth + 0.4 × novelty`) to select the bounded **Top 7**—preventing slow days from crowding out weeks when multiple major stories break on the same day. |
| **Close with grounded forward-looking synthesis** | Authors an offline, citation-validated closing **"Trends to Watch"** segment synthesized from the week's top developments under the exact same deterministic citation rules as written briefs. |
| **Make audio listening natural, personal, and unmistakable between stories** | Scripts a fresh personalized intro addressing the last Entra-authenticated user (or `"friend"`), rotates highest-quality Microsoft Foundry Speech Neural HD / MAI-Voice-2.1 voices across **US (`Andrew`, `Harper`) -> UK (`Sonia`, `Harry`) -> AUS (`Isla`, `Sienna`)** with each host introducing themselves by name, inserts **explicit verbal transitions and calibrated acoustic pauses** between every consecutive story, and closes with a warm sign-off. |
| **Stream efficiently with bounded storage and safe read-only browsing** | Assembles a single MP3 streamed via HTTP `Range` (`206 Partial Content`), retains the last **4 episodes** in descending order on the **Weekly Podcast** page with chapters and expandable transcripts, prunes orphaned segment blobs, and keeps `GET /api/podcasts` strictly read-only so viewing never mutates weekly stock state. |

### 5. Human-on-the-Loop Steering & Self-Adapting Bounded Autonomy

| Outcome Requirement | Shipped Capability & Guardrail |
| --- | --- |
| **Gate every agent with an independent pre-publication evaluator** | All six workflows run real cyclic **Microsoft Agent Framework (`WorkflowBuilder`)** graphs (`agent -> [citation/action validator ->] eval`, capped at **4 evaluation cycles**) graded by a dedicated **`Microsoft-Decision-1.1`** `EvalAgent` checking format, goal alignment, target language, and core + live addendum compliance. |
| **Steer agents in seconds with single-turn feedback—never prompt surgery** | Every brief, trusted site, podcast episode, and persona action draft offers a collapsed single-turn feedback icon alongside a permanently expanded page-bottom **"Feedback for Outside-in"** card. Event-driven **Feedback Provider** routes guidance to the appropriate agent(s) (including `action_agent`), blocks redundant, conflicting, or goal-drifting rules, persists live addendums, and returns inclusion status plus a **1-paragraph outcome-impact assessment**. |
| **Learn from recurring evaluation critiques without silent drift** | Evaluated runs across all workflows flow into a bounded **20-run per-agent Eval Trend Stock** (max one vote per theme per run). When a theme recurs in **`>= 11/20` runs** outside a **10-run cooldown**, `gpt-6.2-sol` synthesizes a surgical live addendum tweak validated against Owner Goals and conflict guards (capped at 20 active rules/agent) and emits an in-app notification with one-click **Acknowledge** and **Revert Rule** controls. |
| **Keep unattended long-running schedules stable, atomic, and jam-free** | Frequent triggers execute at most **1 work unit per run** and exit cleanly with **zero LLM/eval calls** when idle. Durable storage-backed handoffs use optimistic ETag `update_json` writes and `300s` single-flight leases to prevent concurrency drift, while **FIFO oldest-first** draining, exponential backoff (`15m -> 60m -> 240m`), and **3-strike quarantine** with one-click owner requeue stop poison-pill items from stalling the pipeline. |

### 6. Proactive Persona Action Preparation, Real Offline Artifacts & HITL Workspace Commits

| Outcome Requirement | Shipped Capability & Guardrail |
| --- | --- |
| **Turn high-signal intelligence into role-specific drafts strictly offline** | **Action Agent** (`action_agent.py` + `action_agent_workflow.py`, [Design Spec](docs/DESIGN_PERSONA_ACTION_AGENT.md)) runs strictly offline (Blob Storage only—zero `web_search` or direct Internet), reviewing eligible `ResearchArticle`s (`is_top_story_of_day` OR `importance >= 65` OR `novelty >= 70` OR `breadth >= 70`) and weekly Podcast *Trends to Watch* round-robin across 3 fixed **Crestline Specialty Insurance** (`crestline-ins.example`) personas (**Elena Vance** Commercial AE, **Marcus Thorne, FCAS** Chief Risk & Actuarial Lead, **Priya Nair, JD** VP Regulatory & Compliance Counsel). |
| **Enforce deterministic action integrity before LLM evaluation** | `helpers/action_validator.py` deterministically verifies citation `evidence_id` grounding, M365 recipient/channel/SharePoint library membership against the persona's seeded workspace, conflict-free weekday calendar slots, payload completeness, and zero meta-demo words (`hypothetical`, `simulated`, `fictional`) ahead of `Microsoft-Decision-1.1` evaluation (up to 4 cycles). |
| **Materialize real, downloadable work product with zero external dependencies** | `helpers/action_artifacts.py` generates real offline `.pptx` (`python-pptx`), `.docx` (`python-docx`), `.ics` (RFC 5545), `.eml` (RFC 5322 `X-Unsent: 1` with companion `.pptx`/`.docx` attachments), Teams `.md`, and zero-script SharePoint `.html` pages served via hardened `GET /api/actions/{id}/artifact` (`nosniff`, sanitized filenames, sandboxed HTML CSP). |
| **Keep humans explicitly in control before anything commits** | Drafts land in Botanical Folio's **`Actions Already Taken`** view (`ActionsAlreadyTakenPage.tsx`, `ActionCard.tsx`, `M365WorkspaceViewer.tsx`) marked `Awaiting Approval`, with inline previews, atomic inline edit + binary artifact regeneration (`PATCH /api/actions/{id}`), and explicit HITL approval committing live into simulated Outlook Mail, Teams Chat, Outlook Calendar, and SharePoint (plus one-click workspace reset and 3-strike quarantine requeue). |

### 7. Enterprise Privacy, Native Operations & Open Reference Craft

| Outcome Requirement | Shipped Capability & Guardrail |
| --- | --- |
| **Deploy privately with zero Public IPs and zero Azure Policy exemptions** | Consolidates web and API tiers into **Internal Azure Container Apps** (`outside-in-web` + `outside-in-api`) with a same-origin unprivileged nginx `/api/*` proxy ([ADR-001](docs/ARCHITECTURE.md)), reusing shared Private Link services, Private DNS zones, and `deny-internet-outbound` subnets (`OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false`). |
| **Enforce end-user identity and eliminate static secrets** | Requires **Microsoft Entra ID Built-in Authentication** (`authConfigs`, scripted app registration, same-origin CSRF-compatible headers for authenticated POST actions like notification Acknowledge/Revert), uses **100% Entra Managed Identity RBAC** across all Azure data planes (zero API or storage keys), and enforces strict SSRF URL validation. |
| **Schedule natively inside Foundry without 30-second timeout failures** | Uses **5 Microsoft Foundry Routines** as the sole native scheduler (completely retiring separate ACA Jobs) invoking **6 GA dual-protocol Foundry Hosted Agents** (`responses` `2.0.0` in non-blocking background mode returning `< 100ms` for 30–370s active runs, plus `invocations` `2.0.0` for synchronous API calls). |
| **Provide automatic end-to-end GenAI tracing and search cost visibility** | Enables **Microsoft Foundry OpenTelemetry GenAI Tracing** by default on deploy, exporting MAF workflow, `web_search`, and `Microsoft-Decision-1.1` spans privately over AMPLS into **Microsoft Foundry Portal -> Tracing**, alongside per-sweep `tool_usage.web_search.num_requests` telemetry and `/api/status` Systems Health metrics. |
| **Optimize the codebase and docs for learners, architects, and executives** | Uses a teaching-first top-level package layout (`one workflow = one file`, explicit `*_agent.py` classes, shared `eval.py`, plumbing in `helpers/`), paired Functional & Technical Playbooks, Systems Thinking Design Philosophy, and the three-layer Pattern Documentation Suite. |
| **Ship repeatable private releases with strict public-repo hygiene** | Enforces **local CI/CD with zero GitHub Actions** (`Invoke-LocalCI.ps1`), corporate npm/PyPI proxy compatibility, Python/Node CVE auditing, repeatable private image-build/deploy automation (supporting AMD64 targets from ARM64 hosts), and automated secret-hygiene scanning (`Test-SecretHygiene.ps1`). |

---

## Roadmap & Evolution Horizon (Future Exploration)

The shipped baseline delivers the complete single-owner **Outside-in Insights**, **Bounded Autonomy**, and **Private Foundry Stock-and-Loop** reference architecture. The themes below represent promising next-horizon enhancements grounded directly in documented ADR caveats, architectural boundaries, and recurring enterprise adoption questions.

### Near-Term Exploration (Verification, Quality & Observability)

- **Targeted Passage Verification for Top Developments (`find_in_page` Check):**
  - *Context ([ADR-002](docs/ARCHITECTURE.md)):* Today, evidence quotes are extracted by News Scout during Web IQ sweeps and transparently labeled *"quoted by agent from source"* because containers disallow direct page fetches.
  - *Direction:* Explore an optional, budget-bounded secondary `find_in_page` verification pass restricted to top-ranked developments (for example, Top Story of the Day and Weekly Top-7 candidates) to upgrade quote provenance from agent-extracted to passage-confirmed without introducing broad container egress.
- **Source Reputation & Credibility Signals in Trusted Source Scout:**
  - *Context:* Trusted Source Scout currently combines deterministic `.gov` / Fortune 500 TLS verification, `Microsoft-Decision-1.1` relevance/AI-slop/plagiarism vetting, and a deterministic 5-gram overlap floor.
  - *Direction:* Explore adding structured reputation and editorial-credibility indicators (such as editorial transparency, publication cadence consistency, and historical citation durability) into candidate vetting so high-authority niche research sources and trade journals are ranked more accurately.
- **Adaptation Effectiveness & Golden-Corpus Evaluation Benchmarks:**
  - *Context ([Design Philosophy](docs/DESIGN_PHILOSOPHY.md)):* The `11/20` eval-trend loop safely constrains autonomous instruction edits, and operators can already inspect pass rates and revert rules.
  - *Direction:* Build a repeatable local benchmark harness (controlled AI-slop vs. trusted fixtures, citation-integrity stress cases, and pre/post rule-change pass-rate deltas) so teams can quantify whether an autonomous addendum measurably improved downstream quality over the next 20 runs.

### Medium-Term Exploration (Enterprise Scale & Governance)

- **Live Microsoft Graph M365 Write Connectors & External Agent Feeds:**
  - *Context:* Outside-in Insights now ships the strictly offline `ActionAgent`, real `.pptx`/`.docx`/`.ics`/`.eml`/Teams/SharePoint artifacts, and HITL approval commits into simulated M365 workspaces ([Design Spec](docs/DESIGN_PERSONA_ACTION_AGENT.md)).
  - *Direction:* Extend the exact same HITL approval boundary (`POST /api/actions/{id}/approve`) with optional delegated Microsoft Graph write connectors (live Outlook Drafts/Send, Teams channel posts, Outlook Calendar invites, and SharePoint publishing) and expose read-only, citation-complete Development feeds (such as an authenticated MCP resource/tool server or webhook/Event Grid notifications) for external enterprise agents.
- **Foundry Autopilot Blueprint Publishing & Microsoft Entra Agent IDs:**
  - *Context:* The shipped 6 GA dual-protocol Hosted Agents and 5 Microsoft Foundry Routines already align with Microsoft's recommended path following the Dec 1, 2026 retirement of visual Workflow Agents.
  - *Direction:* Package the Private Foundry Stock-and-Loop topology as a repeatable **Foundry Autopilot** blueprint with dedicated **Microsoft Entra Agent IDs**, policy-enforced approval scopes, and automated multi-environment promotion.
- **Multi-Owner & Team Workspaces:**
  - *Context:* The current reference implementation centers on a single owner's goals, trusted domain list, weekly podcast, and 3 fixed Crestline Specialty Insurance demo personas.
  - *Direction:* Explore workspace partitioning backed by Entra ID security groups—supporting separate `goals[]` facets, team-scoped `allowed_domains`, customizable enterprise persona catalogs, isolated live addendums and eval-trend windows, and per-team weekly audio briefings on one shared Private Foundry chassis.
- **Policy-Fallback & In-Boundary Discovery Adapters:**
  - *Context ([ADR-002](docs/ARCHITECTURE.md) & [`SECURITY.md`](SECURITY.md)):* Web IQ via Foundry `web_search` leaves the Azure compliance boundary for public web search processing and may be disabled by enterprise Azure Policy in strictly regulated tenants.
  - *Direction:* Implement clean pluggable discovery adapters behind the Evidence Ledger contract—including the documented narrow allowlisted `api.microsoft.ai` fallback as well as 100% in-boundary ingestion adapters (curated RSS/Atom mirrors, licensed enterprise news wires, or internal SharePoint/regulatory document feeds).

### Longer-Term Exploration (Personalization, Models & Distribution)

- **Configurable Ranking Profiles & Pluggable Foundry Model Catalog:**
  - *Context:* Importance currently uses a fixed `0.6 × breadth + 0.4 × novelty` formula paired with `gpt-6.2-sol` and `Microsoft-Decision-1.1`.
  - *Direction:* Allow owners to tune domain-specific ranking weights (for example, weighting regulatory urgency or account-specific impact alongside industry breadth and novelty) and adopt newer Microsoft Foundry reasoning, decision, and multimodal models seamlessly through configuration.
- **Multilingual Voice Profiles & Opt-In Executive Distribution:**
  - *Context:* Owner Goals already support a configurable output language, while weekly podcast voices currently rotate across English US/UK/AUS Neural HD hosts.
  - *Direction:* Align Foundry Speech Neural HD voice rotations dynamically to the owner's configured language and explore opt-in, authenticated push delivery (such as private podcast feeds or weekly Microsoft Teams / email summary cards that deep-link directly to the private Botanical Folio brief and `References` tab).

---

## Adapting or Contributing to This Roadmap

Outside-in Insights is designed to be forked, adapted, and extended for your own domain—whether regulatory watch, supply-chain risk monitoring, technical standards tracking, or competitive intelligence.

- **Understand the reusable patterns:** Start with [`docs/PATTERNS.md`](docs/PATTERNS.md) to separate the business operating model, bounded-autonomy control loops, and private Microsoft Foundry stack.
- **Run or deploy it yourself:** Follow [`QUICKSTART.md`](QUICKSTART.md) for the local Microsoft Foundry setup or private Azure Terraform deployment.
- **Propose or build a roadmap item:** Review [`CONTRIBUTING.md`](CONTRIBUTING.md) for branching, architectural invariants, and the local CI gate (`scripts/Invoke-LocalCI.ps1`), and follow [`SECURITY.md`](SECURITY.md) for any security-sensitive disclosures.
