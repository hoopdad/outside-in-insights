<div align="center">

<img src="https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/outside-in-insights-hero-banner.png?raw=true" alt="Outside-in Insights — Persistent, Proactive Agents for Enterprise Business Processes on Microsoft Foundry" width="100%" />

# Outside-in Insights

### Persistent, Proactive Agents for Enterprise Business Processes

**From External Signal to Decision-Ready Action: Agents Prepare. People Decide.**

*Six dual-protocol Microsoft Foundry Hosted Agents, five Microsoft Foundry Routines (sole scheduler, zero ACA Jobs), three nested control loops, and a zero-public-IP private Azure topology that turn curated external signals into claim-verified briefs, weekly audio recaps, and real downloadable work products (`.pptx`, `.docx`, `.eml`, `.ics`, Teams, SharePoint) awaiting human approval.*

[![License: MIT](https://img.shields.io/badge/License-MIT-2ea043?style=flat-square)](LICENSE)
[![Microsoft Foundry](https://img.shields.io/badge/Microsoft_Foundry-gpt--6.2--sol_%2B_Decision--1.1-0078D4?style=flat-square)](docs/ARCHITECTURE.md)
[![Microsoft Agent Framework](https://img.shields.io/badge/Microsoft_Agent_Framework-6_Hosted_Agents_%C2%B7_5_Routines-5C2D91?style=flat-square)](agents/src/outside_in_agents/)
[![Zero Public IPs · Entra ID RBAC](https://img.shields.io/badge/Zero_Public_IPs-Entra_ID_RBAC-0E7C66?style=flat-square)](SECURITY.md)
[![Customer Deck](https://img.shields.io/badge/Presentation-Customer_Deck_%C2%B7_PPTX_%2F_PDF-B45309?style=flat-square)](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pdf)
[![Blog & LinkedIn Series](https://img.shields.io/badge/Blog_Series-3_Posts_%2B_5_LinkedIn-1F2937?style=flat-square)](docs/blog-series/README.md)

<p>
  <a href="#why-persistent-proactive-agents">Why Proactive Agents</a> ·
  <a href="#three-reusable-patterns">Three Reusable Patterns</a> ·
  <a href="#see-it-in-action">See It in Action</a> ·
  <a href="#six-connected-hosted-agents-five-routines--three-control-loops">Meet the 6 Agents</a> ·
  <a href="#architect-playbooks--systems-thinking">Architect Playbooks</a> ·
  <a href="#run-locally-or-deploy-privately">Quickstart</a> ·
  <a href="https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pdf">Customer Deck</a> ·
  <a href="docs/blog-series/README.md">Blog Series</a> ·
  <a href="ROADMAP.md">Roadmap</a>
</p>

</div>

---

## Start Here by Role

| Audience | Recommended Starting Points | What You'll Walk Away With |
| --- | --- | --- |
| **Executives & Business Sponsors** | [**Customer Presentation (`.pptx`)**](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pptx) / [**(`.pdf`)**](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pdf) · [**Pattern Guide**](docs/PATTERNS.md) · [**Outside-in Insights to Action**](docs/PATTERN_OUTSIDE_IN_INSIGHTS.md) | Why persistent, proactive agents outperform inside-out dashboards and reactive chat—and how offline isolation plus explicit human approval protect executive trust while preparing real role-specific work before 9 a.m. |
| **Product Managers** | [**Outside-in Insights to Action**](docs/PATTERN_OUTSIDE_IN_INSIGHTS.md) · [**Persona Action Agent Spec**](docs/DESIGN_PERSONA_ACTION_AGENT.md) · [**Cross-Pattern Blog & LinkedIn Series**](docs/blog-series/README.md) · [**Functional Playbook (`F-01`–`F-24`)**](docs/FUNCTIONAL_PLAYBOOK.md) | How multi-depth briefs, weekly audio, real downloadable artifacts with inline edit regeneration, and single-turn owner steering create a calm product business teams trust. |
| **Solution Architects & Platform Engineers** | [**Bounded Autonomy**](docs/PATTERN_BOUNDED_AUTONOMY.md) · [**Private Foundry Stock-and-Loop**](docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md) (+ [editable `.drawio`](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio)) · [**Technical Playbook (`T-01`–`T-21`)**](docs/TECHNICAL_PLAYBOOK.md) · [**Architecture & ADRs**](docs/ARCHITECTURE.md) | Vendor-neutral runtime envelopes, two-stage deterministic + `Decision-1.1` gates, 6 dual-protocol Hosted Agents, 5 Foundry Routines (zero ACA Jobs), Private Link topology, and ADR-001 / ADR-002 trade-offs. |
| **AI & Cloud Engineers** | [**Quickstart Guide**](QUICKSTART.md) · [**MAF Cyclic Workflows**](agents/src/outside_in_agents/) · [**Systems Thinking Philosophy**](docs/DESIGN_PHILOSOPHY.md) · [**Contributing & Local CI**](CONTRIBUTING.md) | Run live against Microsoft Foundry locally in minutes, inspect teaching-first `WorkflowBuilder` graphs, or deploy privately with Terraform, Hosted Agents, and Foundry Routines. |

---

## Why Persistent, Proactive Agents?

Most enterprise analytics look **inside-out**—reporting yesterday's internal metrics while regulatory shifts, rulings, and market moves arrive as noisy link dumps. Meanwhile, **reactive AI chatbots** wait for busy leaders to think of the right prompt, produce unverified prose, and leave the entire **last mile**—drafting the client reply, updating the deck, prepping the broker call, or flagging compliance—to manual copy-paste.

**Outside-in Insights** flips that model into a calm, **human-led, agent-operated** enterprise workflow:

| Operating Model | Trigger & Cadence | Sourcing & Trust | Last-Mile Output | Human Control |
| --- | --- | --- | --- | --- |
| **Noisy Alerts & Dashboards** | Inside-out KPIs + raw keyword feeds | Unvetted press releases and link dumps | Zero — readers start from a blank slide or inbox | Manual triage and alert fatigue |
| **Reactive AI Chatbots** | Waits for a busy user to ask | Blended snippets; hard to verify sentence by sentence | One-off text pasted manually across apps | Prompt-by-prompt micromanagement |
| **Persistent, Proactive Agents** *(Outside-in Insights to Action)* | Runs continuously on a calm daily & weekly cadence against plain-language **Owner Goals** | Curated trusted `allowed_domains` + **strictly offline** synthesis & drafting | Multi-depth briefs (`2 Sentences`, `2 Paragraphs`, `2 Pages`, `References`), weekly HD audio, and **real `.pptx`, `.docx`, `.eml`, `.ics`, Teams `.md`, and SharePoint `.html` drafts** | **HITL by design:** every prepared action pauses in `Awaiting Approval`; single-turn feedback steers future runs |

- **Close the Last Mile with Role-Ready Work Products:** Using fictional **Crestline Specialty Insurance** (`crestline-ins.example`) as the concrete reference enterprise, the same verified external shift automatically produces tailored next actions for Commercial Sales (**Elena Vance**), Actuarial & Risk (**Marcus Thorne, FCAS**), and Regulatory Counsel (**Priya Nair, JD**) under **`Actions Already Taken`** ([Persona Action Agent Design Spec](docs/DESIGN_PERSONA_ACTION_AGENT.md)). Every draft stays paused in `Awaiting Approval` until a person approves, edits (atomically regenerating the real binary artifact), or dismisses it.
- **Dual Strictly Offline Isolation & Claim-Level Provenance:** Online discovery (**Microsoft Web IQ** via Foundry Responses API `web_search` over approved `allowed_domains`) is cleanly separated from **strictly offline** synthesis (**Research Author** over Azure Blob Storage + offline **Foundry IQ** Blob KB) and **strictly offline** action drafting (**Action Agent** over Blob Storage only). Deterministic Python guardrails retain only `url_citation`-backed claims from trusted domains, run network-free validators (`citation_validator.py`, `action_validator.py`, 5-gram plagiarism floor) ahead of `Microsoft-Decision-1.1`, and label model-extracted excerpts transparently as `"quoted by agent from source"`.
- **Bounded Autonomy That Self-Adapts Calmly:** Treats autonomy as a server-side grant, not a prompt wish—capping scheduled ticks to `<= 1` unit of work with zero LLM calls when idle, `300s` single-flight leases, atomic ETag Blob stocks, FIFO + round-robin persona fairness, exponential backoff (`15m -> 60m -> 240m`), 3-strike quarantine, and **three nested feedback loops**.
- **Enterprise-Private Zero-Trust Topology:** Runs on **Internal Azure Container Apps** with **zero Public IPs** and **zero Azure Policy exemptions** ([ADR-001](docs/ARCHITECTURE.md#2-adr-001-internal-azure-container-apps-vs-azure-static-web-apps--azure-functions)), enforced **Microsoft Entra ID Built-in Auth (`authConfigs`)**, 100% Managed Identity RBAC (zero API or storage keys), Private Link across every PaaS data plane, and default-on **Microsoft Foundry OpenTelemetry GenAI Tracing** over AMPLS.

> **Microsoft 2026 Platform Alignment:** Aligned with Microsoft's **Persistent, Proactive Agents** category framing, **Human-led, agent-operated** Frontier Firm operating model, and **HITL by design** governance under **Microsoft Foundry governance**. Following Microsoft Foundry's December 1, 2026 retirement of legacy visual Workflow Agents, building all **6 cyclic workflows** on **GA Microsoft Agent Framework (`WorkflowBuilder`) Hosted Agents** scheduled natively by **5 Microsoft Foundry Routines** (zero ACA Jobs) follows Microsoft's official recommended path—and provides a direct architectural on-ramp to **Foundry Autopilot** blueprints (distinct from Copilot Autopilot and Windows Autopilot). See [Authoritative Naming & 2026 Disambiguation (`docs/PATTERNS.md`)](docs/PATTERNS.md#where-these-names-come-from-authoritative-naming-guide--dec-2026).

---

## Three Reusable Patterns

Flattening business value, agent control loops, and private cloud infrastructure into one generic "AI agent architecture" hides the pieces you can actually reuse. Outside-in Insights separates **three cleanly stacked patterns** in the [**Pattern Documentation Suite (`docs/PATTERNS.md`)**](docs/PATTERNS.md) — **Business Pattern → Technical Pattern → Foundry Implementation Pattern** — summarized in one glance below:

<p align="center">
  <a href="docs/PATTERNS.md"><img src="https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-three-layer-elevator-pitch-ignite.png?raw=true" alt="Unified Three-Layer Pattern Stack infographic showing Layer 1 Business Pattern Outside-in Insights to Action for Executives and Product Leaders driving Layer 2 Technical Pattern Bounded Autonomy for PMs and Solution Architects realized on Microsoft Foundry via Layer 3 Private Foundry Stock-and-Loop for Cloud and Security Architects" width="100%" /></a>
  <br />
  <sub><strong>One-Glance Elevator Pitch (<a href="docs/PATTERNS.md"><code>docs/PATTERNS.md</code></a>):</strong> <strong>1. Outside-in Insights to Action</strong> (Curated Signal Sweep &rarr; Claim-Verified Briefs &rarr; Prepared Next Actions &rarr; Human Approval Gate) &rarr; <strong>2. Bounded Autonomy</strong> (Hard Runtime Envelopes &rarr; Offline Synthesis &amp; Drafts &rarr; Two-Stage Quality Gate &rarr; Three Nested Loops) &rarr; <strong>3. Private Foundry Stock-and-Loop</strong> (5 Foundry Routines &rarr; 6 MAF Hosted Agents &rarr; Web IQ &amp; Offline Blob KB &rarr; Private Zero-Trust Edge).</sub>
</p>

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <a href="docs/PATTERN_OUTSIDE_IN_INSIGHTS.md"><img src="https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-outside-in-insights-ignite.png?raw=true" alt="Business Pattern: Outside-in Insights to Action showing Goals and Trust flowing through Stage 1 Proactive Sweep, Stage 2 Offline Verified Synthesis, Stage 3 Multi-Depth Briefs and Weekly HD Audio, Stage 4 Prepared Actions with real .pptx .docx .eml .ics files behind a Human Approval gate, and a Human-Led Steering Loop" width="100%" /></a>
      <br />
      <sub><strong>1. Business Pattern &mdash; <a href="docs/PATTERN_OUTSIDE_IN_INSIGHTS.md">Outside-in Insights to Action</a>:</strong> Four-stage operating model turning curated external signals into goal-anchored briefs, weekly audio, and role-ready <strong>Prepared Actions</strong> gated behind <strong>Human Approval</strong>.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="docs/PATTERN_BOUNDED_AUTONOMY.md"><img src="https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-bounded-autonomy-ignite.png?raw=true" alt="Technical Pattern: Bounded Autonomy showing the dashed Hard Runtime Envelope with Offline Drafting Isolation, 300s Single-Flight Lease, 1 Work Unit per Run, Zero-Token Idle No-Op, and 3-Strike Quarantine wrapping Scoped Workflow, Deterministic Code Validators, Independent Decision Evaluator, Durable Stocks, HITL Approval Gate, and 3 Nested Loops" width="100%" /></a>
      <br />
      <sub><strong>2. Technical Pattern &mdash; <a href="docs/PATTERN_BOUNDED_AUTONOMY.md">Bounded Autonomy</a>:</strong> Server-side hard envelopes, dual offline isolation, deterministic <strong>Code Validators &rarr; Independent Decision Evaluator</strong> two-stage gates, atomic stocks with a <strong>HITL Approval Gate</strong>, and <strong>3 nested feedback loops</strong>.</sub>
    </td>
  </tr>
</table>

<p align="center">
  <a href="docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md"><img src="https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.png?raw=true" alt="Foundry Implementation Pattern Rev 2.0: Private Foundry Stock-and-Loop blueprint showing Private App and Identity with zero Public IPs, Microsoft Foundry Project with 5 Foundry Routines sole scheduler and 6 Dual-Protocol Hosted Workflows including offline Research Author and offline Action Workflow, Foundry Models and OpenTelemetry AMPLS Tracing, Atomic Azure Blob Storage Stocks with artifacts and Offline Foundry IQ, and the External Azure Compliance Boundary for Microsoft Web IQ" width="100%" /></a>
  <br />
  <sub><strong>3. Foundry Implementation Pattern &mdash; <a href="docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md">Private Foundry Stock-and-Loop (Rev 2.0)</a>:</strong> <strong>6 Dual-Protocol Hosted Agents</strong>, <strong>5 Foundry Routines</strong> (sole scheduler, zero ACA Jobs), strictly offline Research Author &amp; Action Workflow, atomic Blob Storage stocks &amp; real artifacts, Internal ACA + Entra ID + Private Link, and default-on AMPLS tracing &mdash; <a href="https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio">editable <code>.drawio</code> source included</a>.</sub>
</p>

---

## See It in Action

Every screenshot below is a **live capture from a private Internal Azure Container Apps + Microsoft Foundry deployment (`workflow_backend=hosted`, `OUTSIDE_IN_AGENT_MODE=real`)** rendered in the **Botanical Folio** editorial design system—self-hosted `Literata`, `Atkinson Hyperlegible Next`, and `Atkinson Hyperlegible Mono` (zero external font CDNs, WCAG AAA body ink), **zero seeded demo articles**, and **live Microsoft Foundry models only**.

### Live End-to-End Story: From External NFIP Signal to Ready-to-Approve Harborline Drafts

Follow one real live run at fictional **Crestline Specialty Insurance** (`crestline-ins.example`)—from the daily external funding signal, through Commercial Account Executive **Elena Vance's** M365 workspace context, to two distinct `Decision-1.1 Verified` work products waiting in **`Actions Already Taken`** for one-click human approval:

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/03-todays-news-light-mode-live.jpg" alt="Today's News in Botanical Folio Day Light Mode showing the 4-tab navigation with Actions Already Taken 14, museum-matted hero banner, Top Story Signed spending bill extends National Flood Insurance Program through March 19, 2027, Decision-1.1 Verified, 1 Foundry IQ connection, Breadth 84/100, Novelty 15/100, 4-tab reader, and the per-story Actions Already Taken 3 deep-link pill" width="100%" />
      <br />
      <sub><strong>Step 1 &mdash; Verified External Signal (<code>Today's News</code>, Day Mode):</strong> New 4-tab navigation with <strong><code>Actions Already Taken 14</code></strong>, Top Story <em>"Signed spending bill extends National Flood Insurance Program through March 19, 2027"</em>, Breadth <code>84/100</code>, Novelty <code>15/100</code>, <code>Decision-1.1 Verified</code>, <code>1 Foundry IQ connection</code>, 4-tab reader (<code>2 Sentences | 2 Paragraphs | 2 Pages | References (2)</code>), and per-story <strong><code>Actions Already Taken 3</code></strong> deep-link pill.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/10-actions-artifact-and-m365-workspace.jpg" alt="Elena Vance Simulated M365 Apps workspace showing Outlook Mail 4, Teams Chat 5, Outlook Calendar 5, and SharePoint 4 with incoming email from Harborline Logistics CFO David Morales titled Q3 Property Renewal Gulf Warehouse Flood Deductible Gap detailing $8.5M Houston and Mobile port hub inventory, $500K primary NFIP limit, 3 percent named-storm deductible, and CrestGuard Parametric Wind and Flood interest" width="100%" />
      <br />
      <sub><strong>Step 2 &mdash; Role &amp; Workspace Context (<code>Simulated M365 Apps 18</code>):</strong> Elena Vance's (<code>elena.vance@crestline-ins.example</code>) workspace across <code>Outlook Mail (4)</code>, <code>Teams Chat (5)</code>, <code>Outlook Calendar (5)</code>, and <code>SharePoint (4)</code> shows Harborline Logistics CFO <strong>David Morales's</strong> incoming <em>"Q3 Property Renewal &mdash; Gulf Warehouse Flood Deductible Gap"</em> email (<code>$8.5M</code> Houston &amp; Mobile inventory, <code>$500K</code> NFIP cap, <code>3%</code> named-storm deductible)&mdash;the exact internal context grounding strictly offline <code>ActionAgent</code>.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/09-actions-already-taken-queue.jpg" alt="Elena Vance live Outlook Email Draft in Actions Already Taken titled Harborline renewal reply: NFIP dates and CrestGuard options triggered by the March 19, 2027 NFIP Top Story showing Awaiting Approval, Decision-1.1 Verified, Why the Agent Prepared This Step, 3 linked M365 workspace pills, Evidence C1 www.insurancejournal.com, DRAFT X-UNSENT Outlook Compose Preview to david.morales@harborline-logistics.example, and Download .eml 5.3 KB, Approve and Send, Edit Draft, and Dismiss buttons" width="100%" />
      <br />
      <sub><strong>Step 3 &mdash; Prepared Client Reply (<code>OUTLOOK EMAIL DRAFT</code>):</strong> Triggered directly by the NFIP Top Story, offline <code>ActionAgent</code> prepares <em>"Harborline renewal reply: NFIP dates and CrestGuard options"</em> in <code>AWAITING APPROVAL</code> with <code>Decision-1.1 Verified</code>, <code>WHY THE AGENT PREPARED THIS STEP</code>, 3 linked M365 pills, <code>C1 &middot; www.insurancejournal.com</code>, a live <code>DRAFT &middot; X-UNSENT</code> Outlook Compose Preview to <code>david.morales@harborline-logistics.example</code>, and <strong><code>Download .eml (5.3 KB)</code> | <code>Approve &amp; Send</code> | <code>Edit Draft</code> | <code>Dismiss</code></strong>.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/11-actions-teams-weekly-trend.jpg" alt="Elena Vance live Teams Message draft titled Harborline: verify NFIP renewal assumptions before the broker call triggered by Weekly Trends to Watch Flood Reform, Privacy Notices and Cat Bond Renewals showing Awaiting Approval, Decision-1.1 Verified, linked M365 workspace pills, Evidence C1 www.insurancejournal.com, Microsoft Teams Channel Card targeting #ch-commercial-sales-desk @Hannah Park and @Owen Grant, and Download .md 1.2 KB, Approve and Post, Edit Draft, and Dismiss buttons" width="100%" />
      <br />
      <sub><strong>Step 4 &mdash; Complementary Team Check from Weekly Trends (<code>TEAMS MESSAGE</code>):</strong> Triggered by <strong><em>Weekly Trends to Watch &mdash; Flood Reform, Privacy Notices and Cat Bond Renewals</em></strong> (<code>Breadth 80/100</code>, <code>Novelty 80/100</code>), <code>ActionAgent</code> drafts <em>"Harborline: verify NFIP renewal assumptions before the broker call"</em> for <code>#ch-commercial-sales-desk</code> (<code>@Hannah Park</code>, <code>@Owen Grant</code>) separating the proposed 30% NFIP premium cap from documented renewal figures, ready to <strong><code>Download .md (1.2 KB)</code></strong> or <strong><code>Approve &amp; Post</code></strong>.</sub>
    </td>
  </tr>
</table>

### Claim-Level Provenance & Weekly Audio Briefing

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/07-article-references-attribution.jpg" alt="Fourth References tab displaying numbered claim-level Web IQ citations C1 and C2, verbatim quotes transparently labeled quoted by agent from source, clickable trusted source URLs, domains, reported publication dates, and Foundry IQ prior-story connections" width="100%" />
      <br />
      <sub><strong>Fourth <code>References</code> Tab:</strong> Every factual sentence maps to verified Web IQ citations (<code>C1</code>, <code>C2</code>, ...), with model-extracted excerpts transparently labeled <code>"quoted by agent from source"</code>, clickable trusted URLs, source domains, reported dates, and offline Foundry IQ prior-story connections.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/08-weekly-podcast-live.jpg" alt="Weekly Podcast page showing End-of-Week Top-7 Re-Ranking by novelty times breadth, rotating Foundry Speech host Isla AUS MAI-Voice-2.1 next up, latest episode narrated by Sonia UK DragonHDV3Neural, personalized Entra ID greeting, Decision-1.1 Verified badge, HTTP Range MP3 player, and Covered Stories with explicit spoken SEGUE cues" width="100%" />
      <br />
      <sub><strong>Weekly Podcast:</strong> End-of-week Top-7 re-ranking (<code>novelty &times; breadth</code>) plus citation-validated <em>Trends to Watch</em> (feeding Step 4 above), rotating US &rarr; UK &rarr; AUS Foundry Speech Neural HD / <code>MAI-Voice-2.1</code> hosts (<code>Isla &middot; AUS</code> next up; episode narrated by <code>Sonia &middot; UK &middot; DragonHDV3Neural</code>), personalized Entra ID greeting, <code>Decision-1.1 Verified</code>, HTTP <code>206</code> Range MP3 streaming, and explicit spoken <code>SEGUE</code> transitions.</sub>
    </td>
  </tr>
</table>

### Trusted Sites Governance & `Microsoft-Decision-1.1` Source Discovery

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/04-trusted-sites-web-iq.jpg" alt="Trusted Sites page showing Web IQ allowed_domains with 10 active domains, healthy source cards with pages-visited telemetry, and per-site Trust sites to which this site links toggles" width="100%" />
      <br />
      <sub><strong>Active Trusted Sites (<code>allowed_domains</code>):</strong> Live domain filter passed to Foundry <code>web_search</code> (auto-chunked <code>&lt;= 100</code>), health and visit telemetry, and bounded <em>"Trust sites to which this site links"</em> toggles (<code>depth &lt;= 1</code>, <code>&lt;= 10</code> promotions/parent).</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/05-trusted-sites-suggestions.jpg" alt="Suggested by Trusted Source Scout showing 9 pending candidates discovered via open companion search and vetted with Goal Relevance, Low AI-Slop Risk, Original Content Verified badges, and one-click Include in allowed_domains controls" width="100%" />
      <br />
      <sub><strong>Suggested by Trusted Source Scout (<code>9 pending review</code>):</strong> Open companion search discoveries vetted by <code>Microsoft-Decision-1.1</code> + a deterministic 5-gram plagiarism floor (<code>Goal Relevance 96%</code>, <code>Low AI-Slop Risk</code>, <code>Original Content Verified</code>) with one-click <code>Include in allowed_domains</code>.</sub>
    </td>
  </tr>
</table>

### Botanical Folio Night Mode, Single-Turn Steering & Live Foundry Telemetry

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/01-todays-news-dark-mode.jpg" alt="Today's News in Botanical Folio Night Dark Mode showing live intelligence in a calm low-glare deep forest palette with WCAG AAA typography" width="100%" />
      <br />
      <sub><strong>Botanical Folio Night (Dark) Mode:</strong> Identical live intelligence in a calm, low-glare deep forest palette with WCAG AAA contrast, paired with High-Contrast, All-Sans, text scaling, and Reduced Motion display controls.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/02-live-single-turn-feedback-dark.jpg" alt="Expanded per-item single-turn feedback input bar in Botanical Folio Night Dark Mode directly on the Top Story card reading Single turn, not a chat — press Enter to route directly to the Feedback Provider agent" width="100%" />
      <br />
      <sub><strong>Per-Item Single-Turn Steering:</strong> Expanded single-turn feedback input directly on any story, site, episode, or prepared action (<em>"Single turn, not a chat &mdash; press Enter to route directly to the Feedback Provider agent"</em>), avoiding multi-turn prompt surgery.</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/screenshots/06-foundry-iq-and-agent-loops.jpg" alt="Goals, Addendums and Agent Loops drawer on the Foundry and Loops tab showing real mode, gpt-6.2-sol, Microsoft-Decision-1.1, Web IQ allowed_domains and 7-day request telemetry, healthy offline outside-in-research-kb, hosted workflow backend, azure_blob storage, and Systems Health and Stocks metrics" width="100%" />
  <br />
  <sub><strong>Live <code>Foundry &amp; Loops</code> Operations Drawer:</strong> Inspect live <code>real</code> mode, <code>gpt-6.2-sol</code>, <code>Microsoft-Decision-1.1</code>, Web IQ usage (<code>allowed_domains &middot; medium reasoning &middot; 234 reqs (7d)</code>), healthy offline <code>outside-in-research-kb</code>, <code>hosted</code> workflow backend, <code>azure_blob</code> storage, and <em>Systems Health &amp; Stocks</em> telemetry.</sub>
</p>

---

## Six Connected Hosted Agents, Five Routines & Three Control Loops

Every workflow is implemented as a readable, teaching-first cyclic **Microsoft Agent Framework (`WorkflowBuilder`)** graph under [`agents/src/outside_in_agents/`](agents/src/outside_in_agents/), deployed as **6 dual-protocol GA Foundry Hosted Agents** (`responses` `2.0.0` in non-blocking background mode so 30–370s active runs never hit Foundry Routines' 30s downstream HTTP timeout, plus `invocations` `2.0.0` for synchronous API triggers) and scheduled solely by **5 Microsoft Foundry Routines** (`api-version=v1`, zero Azure Container Apps Jobs; **Feedback Provider** is strictly event-driven):

| Agent & Code | Schedule (5 Foundry Routines + Event-Driven) | Network Boundary | Responsibility & Guardrails |
| --- | --- | --- | --- |
| **News Scout**<br />[`news_scout_workflow.py`](agents/src/outside_in_agents/news_scout_workflow.py)<br />[`news_scout_agent.py`](agents/src/outside_in_agents/news_scout_agent.py) | `*/5 * * * *` UTC<br />`outside-in-news-scout-routine`<br />*(max 1 due facet/run, 24h cooldown)* | Foundry Private Endpoint only *(Web IQ executes server-side; [ADR-002](docs/ARCHITECTURE.md#3-adr-002-web-iq-discovery-via-microsoft-foundry-responses-api-web_search))* | Sweeps all active trusted `allowed_domains` (chunked `<= 100`) via Foundry Responses API `web_search` (`gpt-6.2-sol`, `medium` reasoning); deterministic `url_citation` + trusted-domain + URL/claim-hash dedupe guardrails persist only verified claims to the **Evidence Ledger**; runs 1 open companion search feeding non-trusted domains strictly to the **Companion Candidate Queue**; tracks `tool_usage.web_search.num_requests`. |
| **Trusted Source Scout**<br />[`trusted_site_scout_workflow.py`](agents/src/outside_in_agents/trusted_site_scout_workflow.py)<br />[`trusted_site_scout_agent.py`](agents/src/outside_in_agents/trusted_site_scout_agent.py) | `*/5 * * * *` UTC<br />`outside-in-trusted-site-scout-routine`<br />*(max 1 candidate/run, 24h cooldown)* | Foundry Private Endpoint + Blob Storage *(no direct Internet)* | Vets companion-search and outbound-link candidates for goal relevance, AI-slop risk, and paraphrased plagiarism using **`Microsoft-Decision-1.1`** anchored by a deterministic **5-gram verbatim overlap floor**; auto-approves verified `.gov` suffixes, Fortune 500 TLS ↔ `.gov` filings, and parent-linked sites (`depth <= 1`, `<= 10` promotions/parent) directly into `allowed_domains`. |
| **Research Author**<br />[`research_author.py`](agents/src/outside_in_agents/research_author.py)<br />[`research_author_agent.py`](agents/src/outside_in_agents/research_author_agent.py) | `*/5 * * * *` UTC<br />`outside-in-research-author-routine`<br />*(1 sweep cluster or max 1 development/run)* | **Strictly Offline** *(Blob Storage + offline Foundry IQ `outside-in-research-kb` only)* | **Pass 1:** Clusters new Evidence Ledger records across facets & ~48h into **Developments** and links prior coverage via offline Foundry IQ (`story_parent_id`, no novelty penalty). **Pass 2:** Drafts 1 development/run (FIFO oldest-first, exponential backoff, 3-strike quarantine) into `2 Sentences`, `2 Paragraphs`, `2 Pages`, and `References`, gated by deterministic [`citation_validator.py`](agents/src/outside_in_agents/helpers/citation_validator.py) and ranked by `0.6 × breadth + 0.4 × novelty`. |
| **Podcast Producer**<br />[`podcast_producer.py`](agents/src/outside_in_agents/podcast_producer.py)<br />[`podcast_producer_agent.py`](agents/src/outside_in_agents/podcast_producer_agent.py) | `0 8 * * 0` UTC<br />`outside-in-podcast-producer-routine`<br />*(Sundays 08:00 UTC)* | Foundry Private Endpoint (LLM + Speech HD TTS) + Blob Storage | Re-ranks the week's developments to the **Top 7** (`novelty × breadth`), synthesizes an offline citation-validated **"Trends to Watch"** closer, rotates US (`Andrew`/`Harper`) → UK (`Sonia`/`Harry`) → AUS (`Isla`/`Sienna`) Foundry Neural HD / `MAI-Voice-2.1` voices with personalized Entra greeting and explicit spoken + acoustic transitions between every story, streams HTTP `206` MP3s, and retains 4 episodes. |
| **Action Agent**<br />[`action_agent_workflow.py`](agents/src/outside_in_agents/action_agent_workflow.py)<br />[`action_agent.py`](agents/src/outside_in_agents/action_agent.py) | `*/5 * * * *` UTC<br />`outside-in-action-agent-routine`<br />*(max 1 persona/source review/run, round-robin fairness)* | **Strictly Offline** *(Blob Storage only — zero `web_search` or direct Internet)* | Converts eligible stories and weekly *Trends to Watch* into role-specific drafts under **`Actions Already Taken`** for 3 fixed **Crestline Specialty Insurance** personas (**Elena Vance**, **Marcus Thorne, FCAS**, **Priya Nair, JD**); gated by deterministic [`action_validator.py`](agents/src/outside_in_agents/helpers/action_validator.py) ahead of `Decision-1.1`; builds real offline `.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`, and SharePoint `.html` artifacts ([`action_artifacts.py`](agents/src/outside_in_agents/helpers/action_artifacts.py)) awaiting human approval to commit live into simulated M365 workspaces ([Design Spec](docs/DESIGN_PERSONA_ACTION_AGENT.md)). |
| **Feedback Provider**<br />[`feedback_provider.py`](agents/src/outside_in_agents/feedback_provider.py)<br />[`feedback_provider_agent.py`](agents/src/outside_in_agents/feedback_provider_agent.py) | **Event-driven**<br />*(synchronous single-turn owner UI submission)* | Foundry Private Endpoint + Blob Storage | Routes per-article, per-site, per-podcast, per-action, or ad-hoc owner guidance to target agent(s), prevents redundant, conflicting, or goal-drifting rules, persists live instruction addendums to Blob Storage, and returns inclusion status plus a 1-paragraph outcome-impact assessment. |

> **Three Nested Feedback Loops:**
> 1. **Inner Two-Stage Repair Loop (`<= 4` cycles, fail-closed):** Deterministic Python validators ([`citation_validator.py`](agents/src/outside_in_agents/helpers/citation_validator.py), [`action_validator.py`](agents/src/outside_in_agents/helpers/action_validator.py), 5-gram overlap floor) enforce hard safety floors ahead of [`eval.py`](agents/src/outside_in_agents/eval.py) (**`Microsoft-Decision-1.1`** via SystemOne API).
> 2. **Cross-Run Eval-Trend Adaptation Loop (`11/20` runs, 10-run cooldown):** Every evaluation writes to a bounded 20-run per-agent stock ([`eval_trends.py`](agents/src/outside_in_agents/helpers/eval_trends.py)); when the same critique theme recurs in **`>= 11/20` runs**, `gpt-6.2-sol` proposes one surgical live addendum validated against Owner Goals with one-click **Acknowledge** and **Revert Rule** controls.
> 3. **Human-Led Approval & Steering Loop (HITL by design):** Humans review, inline-edit (atomically regenerating real binary artifacts), approve, or dismiss every prepared action—and steer any story, site, episode, or action with a single plain-English sentence via **Feedback Provider**.

---

## Architect Playbooks & Systems Thinking

Use our paired architect playbooks to map stakeholder requirements directly to verified Microsoft Foundry & Azure building blocks:

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <a href="docs/FUNCTIONAL_PLAYBOOK.md"><img src="https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/outside-in-insights-top10-functional-needs.png?raw=true" alt="Top 10 Most Impactful Functional Needs diagram across Trust and Discovery, Autonomous Quality and Control, and Enterprise Scale and Delivery" width="100%" /></a>
      <br />
      <sub><strong><a href="docs/FUNCTIONAL_PLAYBOOK.md">Functional Architecture Playbook (<code>F-01</code>&ndash;<code>F-24</code>)</a>:</strong> <em>Needs &rarr; Solutions</em> catalog mapping 24 stakeholder requirements to proven guardrails, boundaries, and paired technical cards.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="docs/TECHNICAL_PLAYBOOK.md"><img src="https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/outside-in-insights-top10-technical-components.png?raw=true" alt="Top 10 Most Impactful Technical Components diagram across Foundational Microsoft Foundry and Grounding Primitives, Orchestration and Deterministic Safety, Durable State and Zero-Trust Boundaries, and Default-On Observability" width="100%" /></a>
      <br />
      <sub><strong><a href="docs/TECHNICAL_PLAYBOOK.md">Technical Architecture Playbook (<code>T-01</code>&ndash;<code>T-21</code>)</a>:</strong> <em>Components &rarr; When to Use Them</em> catalog detailing when to reach for each Microsoft Foundry, MAF, Storage, and zero-trust Azure primitive—and where each needs a partner control.</sub>
    </td>
  </tr>
</table>

Want the deep dive on *why* the queues, cooldowns, single-flight leases, and three nested loops stay stable over months? Read [**Systems Thinking Design Philosophy (`docs/DESIGN_PHILOSOPHY.md`)**](docs/DESIGN_PHILOSOPHY.md) for the full Loops, Stocks, and Flows model and anti-pattern remediation ledger.

---

## Run Locally or Deploy Privately

> **Live Model Requirement:** Outside-in Insights always runs against live **Microsoft Foundry** LLMs (`OUTSIDE_IN_AGENT_MODE=real`, Entra ID auth—zero API keys, zero stub runtime mode). Isolated mock fixtures exist strictly inside automated `pytest` unit tests.

### Option A — Local Microsoft Foundry Run

```powershell
# 1. Authenticate via Microsoft Entra ID and configure gitignored .env
az login
Copy-Item .env.example .env   # Set your Microsoft Foundry endpoints in .env

# 2. Install Python and Web dependencies (honors local pip.ini / ~/.npmrc proxies)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e "agents[dev]" -r api/requirements.txt
Push-Location web; npm ci; Pop-Location

# 3. Start FastAPI (:8000) in Terminal 1 and Vite SPA (:5173) in Terminal 2
Set-Location api; uvicorn app.main:app --port 8000
# In a second terminal:
Set-Location web; npm run dev
```

### Option B — Private Azure Deployment (Terraform + 6 Hosted Agents + 5 Foundry Routines)

Deploy into any existing Hub-and-Spoke Azure VNet with **zero Public IPs**, **zero ACA Jobs**, and **zero new Private DNS zones**:

1. **Configure:** Copy `infra/terraform.tfvars.example` to gitignored `infra/terraform.tfvars` and register the Entra ID app (`scripts/New-OutsideInEntraApp.ps1`).
2. **Provision & Build:** Run `scripts/Deploy-OutsideInLab.ps1 -Step All` for initial bootstrap or `scripts/Start-OutsideInDeploy.ps1` for repeatable digest-pinned releases (supports AMD64 builds from ARM64 laptops and optional private-VM Bastion transport).
3. **Wire Offline Grounding, Hosted Agents & Native Schedules:** Provision offline Foundry IQ (`scripts/Provision-FoundryIQ.py`), stage & deploy all **6 dual-protocol Hosted Agents** (`python hosted/build_hosted_packages.py` + `azd deploy` in `hosted/`), and apply/verify all **5 Microsoft Foundry Routines** (`scripts/Provision-FoundryRoutines.py`).

### Local CI/CD Gate (No GitHub Actions)

Because target Azure services live strictly behind Private Link, this repository enforces **local CI with zero `.github/workflows/` files**:

```powershell
# Full validation gate (secret hygiene, Pester, ruff, pytest, Hosted SHA256, pip-audit, tsc, Vitest, Vite build, npm audit, terraform validate)
pwsh -NoProfile -File .\scripts\Invoke-LocalCI.ps1

# Standalone public-repo secret & environment hygiene scanner
pwsh -NoProfile -File .\scripts\Test-SecretHygiene.ps1
```

See [**`QUICKSTART.md`**](QUICKSTART.md) for complete step-by-step commands and [**`docs/ARCHITECTURE.md`**](docs/ARCHITECTURE.md) for Private Link diagrams, RBAC matrices, and release gates.

---

## Tech Stack at a Glance

| Layer | Implementation & Key Invariants |
| --- | --- |
| **Models & Speech (Microsoft Foundry)** | **`gpt-6.2-sol`** (reasoning, authoring, action drafting & Responses API `web_search`, configurable reasoning effort defaulting to `medium`), **`Microsoft-Decision-1.1`** (SystemOne Evaluator + Site Scout candidate vetting), **`text-embedding-3-large`**, and **Foundry Speech Neural HD / `MAI-Voice-2.1`** (`DragonHDV3Neural`, `MAI-Voice-2.1`, `DragonHDOmniLatestNeural`). |
| **Discovery & Offline Grounding** | **Microsoft Web IQ** via Foundry Responses API `web_search` (`filters.allowed_domains` auto-chunked `<= 100`, `include=["web_search_call.action.sources"]`, `tool_usage.web_search.num_requests`); strictly offline **Foundry IQ** (`outside-in-blob-ks` `azureBlob` + `outside-in-research-kb` for Research Author prior-story linking; legacy web KS/KB retired). |
| **Orchestration & Native Scheduling** | **6 connected Microsoft Agent Framework (`WorkflowBuilder`) workflows** deployed as **6 dual-protocol GA Foundry Hosted Agents** (`responses` `2.0.0` background mode + `invocations` `2.0.0`) and **5 Microsoft Foundry Routines** (`api-version=v1`, sole scheduler—zero ACA Jobs; Feedback Provider event-driven) under **Microsoft Foundry governance**. |
| **Durable Stocks, Artifacts & Private App Tier** | **Azure Blob Storage** (`outside-in-insights` container, ETag atomic `update_json`, `300s` single-flight leases, `personas/` & `actions/` stocks, real offline `.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`, and SharePoint `.html` artifacts); **Internal Azure Container Apps** (`outside-in-web` + `outside-in-api`, zero Public IPs, [ADR-001](docs/ARCHITECTURE.md#2-adr-001-internal-azure-container-apps-vs-azure-static-web-apps--azure-functions)) enforcing **Microsoft Entra ID Built-in Auth (`authConfigs`)** and 100% Managed Identity RBAC. |
| **Observability & Editorial SPA** | Default-on **Microsoft Foundry OpenTelemetry GenAI Tracing** (`enable_foundry_tracing = true`, exported privately over AMPLS into **Foundry Portal → Tracing**); **Botanical Folio** React 19 + TypeScript + Vite SPA (Day / Night / High-Contrast, self-hosted variable fonts, `Actions Already Taken` workbench + simulated M365 workspace viewer, unprivileged nginx with strict CSP). |

> **Azure Compliance-Boundary Notice ([ADR-002](docs/ARCHITECTURE.md#compliance-policy--provenance-caveats)):** Even though API transport stays on the Microsoft Foundry Private Endpoint, queries sent to Microsoft Web IQ via Foundry Responses API `web_search` **leave the Azure compliance boundary** for server-side web search processing. Keep Owner Goals (`goals[]`) strictly non-confidential; both **Research Author** synthesis and **Action Agent** artifact drafting stay 100% offline inside the Azure compliance boundary. See [`SECURITY.md`](SECURITY.md) for the full defense-in-depth model.

---

## Documentation, Presentations & Blog Series

Presentations, their generators, diagram assets and the Morning Alabaster redesign
are maintained in
[`hoopdad/writings`](https://github.com/hoopdad/writings/tree/main/linkedin/outside-in-insights/resources/presentation).
The links below point to that repository; application documentation and UI
screenshots remain here.

| Document | Purpose |
| --- | --- |
| [**`docs/Outside-in-Insights-Customer-Presentation.pptx`**](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pptx) · [**`.pdf`**](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pdf) | **Customer Presentation Deck:** Executive, PM, and Solution Architect slide deck covering the 3-layer pattern stack, live NFIP → Harborline flow, and private Foundry architecture |
| [**`docs/blog-series/README.md`**](docs/blog-series/README.md) | **Cross-Pattern Blog & LinkedIn Series:** 3 practitioner blog posts + 5 companion LinkedIn posts weaving all three patterns end to end |
| [**`docs/PATTERNS.md`**](docs/PATTERNS.md) | Executive, PM, and Architect Pattern Guide, elevator pitches & authoritative Dec 2026 Microsoft naming guide |
| [**`docs/PATTERN_OUTSIDE_IN_INSIGHTS.md`**](docs/PATTERN_OUTSIDE_IN_INSIGHTS.md) | **Business Pattern:** *Outside-in Insights to Action* operating model, Stage 4 prepared actions & HITL approval |
| [**`docs/PATTERN_BOUNDED_AUTONOMY.md`**](docs/PATTERN_BOUNDED_AUTONOMY.md) | **Technical Pattern:** Long-running *Bounded Autonomy*, dual offline isolation, two-stage gates & 3 nested feedback loops |
| [**`docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md`**](docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md) | **Foundry Implementation Pattern:** *Private Foundry Stock-and-Loop* (6 Hosted Agents, 5 Routines, zero ACA Jobs + editable [`.drawio`](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio)) |
| [**`docs/DESIGN_PERSONA_ACTION_AGENT.md`**](docs/DESIGN_PERSONA_ACTION_AGENT.md) | Persona-Driven Action Agent, 3 Crestline Specialty Insurance personas & offline real artifact generation spec |
| [**`docs/FUNCTIONAL_PLAYBOOK.md`**](docs/FUNCTIONAL_PLAYBOOK.md) | Functional Architecture Playbook (*Needs → Solutions*, `F-01`–`F-24`) |
| [**`docs/TECHNICAL_PLAYBOOK.md`**](docs/TECHNICAL_PLAYBOOK.md) | Technical Architecture Playbook (*Components → When to Use Them*, `T-01`–`T-21`) |
| [**`docs/DESIGN_PHILOSOPHY.md`**](docs/DESIGN_PHILOSOPHY.md) | Systems Thinking Design Philosophy (Loops, Stocks, Flows & anti-pattern ledger) |
| [**`docs/ARCHITECTURE.md`**](docs/ARCHITECTURE.md) | System architecture, Private Link networking, ADR-001, ADR-002 & Entra RBAC |
| [**`QUICKSTART.md`**](QUICKSTART.md) | Local Microsoft Foundry setup, local CI/CD & private Azure deployment guide |
| [**`ROADMAP.md`**](ROADMAP.md) | Outcome-based product vision, shipped requirements & next-horizon exploration |
| [**`CONTRIBUTING.md`**](CONTRIBUTING.md) | Prerequisites, branching workflow, local CI gates & public-repo hygiene checklist |
| [**`SECURITY.md`**](SECURITY.md) | Private vulnerability disclosure & zero-trust security posture |
| [**`LICENSE`**](LICENSE) | MIT License |
