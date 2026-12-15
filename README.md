<div align="center">

<img src="docs/assets/outside-in-insights-hero-banner.png" alt="Outside-in Insights — Sustainable Long-Running Agents and Live Feedback Loops on Microsoft Foundry" width="100%" />

# Outside-in Insights

**Continuous, claim-verified external intelligence and role-specific action drafts powered by six long-running Microsoft Foundry agents, three nested control loops, and a zero-public-IP private Azure topology.**

[![License: MIT](https://img.shields.io/badge/License-MIT-2ea043?style=flat-square)](LICENSE)
[![Microsoft Foundry](https://img.shields.io/badge/Microsoft_Foundry-gpt--6.2--sol_%2B_Decision--1.1-0078D4?style=flat-square)](docs/ARCHITECTURE.md)
[![Microsoft Agent Framework](https://img.shields.io/badge/Microsoft_Agent_Framework-6_Cyclic_Workflows-5C2D91?style=flat-square)](agents/src/outside_in_agents/)
[![Zero Public IPs · Entra ID RBAC](https://img.shields.io/badge/Zero_Public_IPs-Entra_ID_RBAC-0E7C66?style=flat-square)](SECURITY.md)
[![Local CI Gate](https://img.shields.io/badge/CI-Local_PowerShell_Gate-1F2937?style=flat-square)](QUICKSTART.md)

<p>
  <a href="#why-outside-in-insights">Why Outside-in Insights</a> ·
  <a href="#see-it-in-action">See It in Action</a> ·
  <a href="#three-reusable-patterns">Three Reusable Patterns</a> ·
  <a href="#meet-the-six-connected-agents--nested-control-loops">Meet the Agents</a> ·
  <a href="#architect-playbooks--systems-thinking">Architect Playbooks</a> ·
  <a href="#run-locally-or-deploy-privately">Quickstart</a> ·
  <a href="ROADMAP.md">Roadmap</a>
</p>

</div>

---

## Start Here by Role

| Role | Recommended Starting Points | What You'll Get |
| --- | --- | --- |
| **Executives & Product Leaders** | [**Pattern Guide**](docs/PATTERNS.md) · [**Business Pattern: Outside-in Insights**](docs/PATTERN_OUTSIDE_IN_INSIGHTS.md) · [**Product Vision & Roadmap**](ROADMAP.md) | Why continuous outside-in sensing beats noisy alerts, how claim-level provenance protects executive trust, and how owners steer agents in one turn. |
| **Enterprise Architects** | [**Bounded Autonomy**](docs/PATTERN_BOUNDED_AUTONOMY.md) · [**Private Foundry Stock-and-Loop**](docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md) · [**Functional**](docs/FUNCTIONAL_PLAYBOOK.md) & [**Technical**](docs/TECHNICAL_PLAYBOOK.md) Playbooks · [**Architecture & ADRs**](docs/ARCHITECTURE.md) | Vendor-neutral control loops, `F-01`–`F-22` / `T-01`–`T-20` architect cards, editable `.drawio` blueprint, Private Link topology, and ADR-001 / ADR-002 trade-offs. |
| **AI & Cloud Engineers** | [**Quickstart Guide**](QUICKSTART.md) · [**Systems Thinking Philosophy**](docs/DESIGN_PHILOSOPHY.md) · [**MAF Workflows**](agents/src/outside_in_agents/) · [**Contributing & Local CI**](CONTRIBUTING.md) | Run live against Microsoft Foundry locally in minutes, inspect teaching-first `WorkflowBuilder` graphs, or deploy privately with Terraform, Hosted Agents, and Foundry Routines. |

---

## Why Outside-in Insights?

Most enterprise dashboards look **inside-out**—tracking internal metrics while regulatory shifts, industry rulings, and market moves arrive as noisy link dumps or unverified AI summaries. Outside-in Insights demonstrates a production-grade, reusable reference pattern built for months of unattended operation:

- **Outside-in Operating Rhythm:** Sweeps curated trusted sources daily across plain-language **Owner Goals** (`goals[]` facets) and delivers calm, multi-depth intelligence—from a 10-second `2 Sentences` scan to a cited `2 Pages` brief, claim-level `References`, a commute-ready **Weekly Podcast**, and role-specific drafts under **`Actions Already Taken`** ([Persona Action Agent Design Spec](docs/DESIGN_PERSONA_ACTION_AGENT.md)) with real downloadable offline artifacts (`.pptx`, `.docx`, `.ics`, `.eml`, Teams Markdown, SharePoint HTML) awaiting human approval.
- **Claim-Level Trust with Offline Synthesis:** Decouples online discovery (**Microsoft Web IQ** via Foundry Responses API `web_search` over approved `allowed_domains`) from **strictly offline** synthesis (Azure Blob Storage + offline **Foundry IQ** Blob KB). Deterministic Python guardrails retain only `url_citation`-backed claims from trusted domains, a network-free citation validator runs before LLM evaluation, and model-extracted quotes are transparently labeled `"quoted by agent from source"`.
- **Bounded Autonomy that Self-Adapts Safely:** Treats autonomy as a server-side grant—capping work to `<= 1` unit per scheduled tick with `300s` single-flight leases, atomic ETag Blob stocks, FIFO draining with 3-strike quarantine, and **three nested feedback loops**: per-draft `Microsoft-Decision-1.1` evaluation (`<= 4` cycles), cross-run `11/20` eval-trend instruction refinement (with one-click Acknowledge/Revert), and single-turn owner steering.
- **Enterprise-Private Zero-Trust Topology:** Runs on **Internal Azure Container Apps** with **zero Public IPs** and **zero Azure Policy exemptions** ([ADR-001](docs/ARCHITECTURE.md#2-adr-001-internal-azure-container-apps-vs-azure-static-web-apps--azure-functions)), enforced **Microsoft Entra ID Built-in Auth**, 100% Managed Identity RBAC (zero API or storage keys), Private Link across every PaaS data plane, and default-on **Microsoft Foundry OpenTelemetry GenAI Tracing** over AMPLS.

---

## See It in Action

Every screenshot below is a **live capture from a private Internal Azure Container Apps + Microsoft Foundry deployment (`workflow_backend=hosted`)** using the **Botanical Folio** editorial design system—self-hosted `Literata`, `Atkinson Hyperlegible Next`, and `Atkinson Hyperlegible Mono` (zero external font CDNs, WCAG AAA body ink), **zero seeded demo articles**, and **live Microsoft Foundry models only** (`OUTSIDE_IN_AGENT_MODE=real`).

### Botanical Folio Day (Light) & Night (Dark) — Today's News

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/03-todays-news-light-mode-live.jpg" alt="Today's News in Botanical Folio Day Light Mode showing the museum-matted hero banner, Top Story of the Day on the NFIP Solvency Act, Breadth 84/100 and Novelty 77/100 gauges, Decision-1.1 Verified badge, 2 Foundry IQ connections, and 4-tab reader" width="100%" />
      <br />
      <sub><strong>Day (Light) Mode:</strong> Museum-matted hero banner, live Top Story of the Day, Breadth (<code>84/100</code>) &amp; Novelty (<code>77/100</code>) gauges, <code>Decision-1.1 Verified</code>, <code>2 Foundry IQ connections</code>, and 4-tab reader (<code>2 Sentences | 2 Paragraphs | 2 Pages | References (3)</code>).</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/01-todays-news-dark-mode.jpg" alt="Today's News in Botanical Folio Night Dark Mode showing identical live intelligence in a low-glare deep forest palette with WCAG AAA typography" width="100%" />
      <br />
      <sub><strong>Night (Dark) Mode:</strong> Identical live intelligence rendered in a calm, low-glare deep forest palette with WCAG AAA contrast (plus High-Contrast, All-Sans, text scaling, and Reduced Motion display controls).</sub>
    </td>
  </tr>
</table>

### Claim-Level Source Attribution (`References` Tab)

<p align="center">
  <img src="docs/screenshots/07-article-references-attribution.jpg" alt="Fourth References tab displaying numbered claim-level Web IQ citations C1 and C2, verbatim quotes transparently labeled quoted by agent from source, clickable trusted source URLs, domains, reported publication dates, and Foundry IQ prior-story connections" width="100%" />
  <br />
  <sub><strong>Fourth <code>References</code> Tab:</strong> Every factual sentence maps to verified Web IQ citations (<code>C1</code>, <code>C2</code>, ...), with model-extracted excerpts transparently labeled <code>"quoted by agent from source"</code>, clickable trusted URLs, source domains, reported dates, and offline Foundry IQ prior-story connections.</sub>
</p>

### Weekly Podcast — Top-7 Re-Rank, Rotating HD Voices & Spoken Segues

<p align="center">
  <img src="docs/screenshots/08-weekly-podcast-live.jpg" alt="Weekly Podcast page showing End-of-Week Top-7 Re-Ranking by novelty times breadth, rotating Foundry Speech host Isla AUS MAI-Voice-2.1 next up, latest episode narrated by Sonia UK DragonHDV3Neural, personalized Entra ID greeting, Decision-1.1 Verified badge, HTTP Range MP3 player, and Covered Stories with explicit spoken SEGUE cues" width="100%" />
  <br />
  <sub><strong>Weekly Podcast:</strong> End-of-week Top-7 re-ranking (<code>novelty &times; breadth</code>) plus citation-validated <em>Trends to Watch</em>, rotating US &rarr; UK &rarr; AUS Foundry Speech Neural HD / <code>MAI-Voice-2.1</code> hosts (<code>Isla &middot; AUS</code> next up; latest episode narrated by <code>Sonia &middot; UK &middot; DragonHDV3Neural</code>), personalized Entra ID greeting, <code>Decision-1.1 Verified</code>, HTTP <code>206</code> Range MP3 streaming, and explicit spoken <code>SEGUE</code> transitions between every story.</sub>
</p>

### Trusted Sites Governance & `Microsoft-Decision-1.1` Source Discovery

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/04-trusted-sites-web-iq.jpg" alt="Trusted Sites page showing Web IQ allowed_domains with 10 active domains, healthy source cards with pages-visited telemetry, and per-site Trust sites to which this site links toggles" width="100%" />
      <br />
      <sub><strong>Active Trusted Sites (<code>allowed_domains</code>):</strong> Live domain filter passed to Foundry <code>web_search</code> (<code>10 active domains</code>, auto-chunked <code>&lt;= 100</code>), health and visit telemetry, and bounded <em>"Trust sites to which this site links"</em> toggles (<code>depth &lt;= 1</code>, <code>&lt;= 10</code> promotions/parent).</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/05-trusted-sites-suggestions.jpg" alt="Suggested by Trusted Source Scout showing 9 pending candidates discovered via open companion search and vetted with Goal Relevance, Low AI-Slop Risk, Original Content Verified badges, and one-click Include in allowed_domains controls" width="100%" />
      <br />
      <sub><strong>Suggested by Trusted Source Scout (<code>9 pending review</code>):</strong> Open companion search discoveries vetted by <code>Microsoft-Decision-1.1</code> + a deterministic 5-gram plagiarism floor (<code>Goal Relevance 96%</code>, <code>Low AI-Slop Risk</code>, <code>Original Content Verified</code>) with one-click <code>Include in allowed_domains</code>.</sub>
    </td>
  </tr>
</table>

### Live Foundry & Loops Telemetry & Single-Turn Per-Item Feedback

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <img src="docs/screenshots/06-foundry-iq-and-agent-loops.jpg" alt="Goals, Addendums and Agent Loops drawer on the Foundry and Loops tab showing real mode, gpt-6.2-sol, Microsoft-Decision-1.1, 10 allowed_domains with 234 web_search requests over 7 days, healthy offline outside-in-research-kb, hosted workflow backend, azure_blob storage, and 17 Evidence Ledger records" width="100%" />
      <br />
      <sub><strong>Live <code>Foundry &amp; Loops</code> Drawer:</strong> Inspect live <code>real</code> mode, <code>gpt-6.2-sol</code>, <code>Microsoft-Decision-1.1</code>, Web IQ usage (<code>10 allowed_domains &middot; medium reasoning &middot; 234 reqs (7d)</code>), healthy offline <code>outside-in-research-kb</code>, <code>hosted</code> workflow backend, <code>azure_blob</code> storage, and <em>Systems Health &amp; Stocks</em> (<code>17</code> Evidence Ledger records).</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/screenshots/02-live-single-turn-feedback-dark.jpg" alt="Expanded per-item single-turn feedback input bar in Botanical Folio Night Dark Mode directly on the Top Story card reading Single turn, not a chat — press Enter to route directly to the Feedback Provider agent" width="100%" />
      <br />
      <sub><strong>Per-Item Single-Turn Steering (Night Mode):</strong> Expanded single-turn feedback interface directly on any story, site, or episode (<em>"Single turn, not a chat &mdash; press Enter to route directly to the Feedback Provider agent"</em>), avoiding multi-turn prompt surgery.</sub>
    </td>
  </tr>
</table>

---

## Three Reusable Patterns

Mixing business value, agent control loops, and Azure infrastructure into one generic diagram hides what you can actually reuse. Outside-in Insights separates **three stacked patterns** in our [**Pattern Documentation Suite**](docs/PATTERNS.md):

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <a href="docs/PATTERN_OUTSIDE_IN_INSIGHTS.md"><img src="docs/assets/pattern-outside-in-insights-ignite.png" alt="Business Pattern: Outside-in Insights diagram showing continuous goal-anchored sensing, claim verification, multi-depth delivery, and owner steering" width="100%" /></a>
      <br />
      <sub><strong>1. Business Pattern &mdash; <a href="docs/PATTERN_OUTSIDE_IN_INSIGHTS.md">Outside-in Insights</a>:</strong> Turn curated external signals into goal-anchored, claim-verified briefs and audio briefings that drive human decisions and downstream agents.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="docs/PATTERN_BOUNDED_AUTONOMY.md"><img src="docs/assets/pattern-bounded-autonomy-ignite.png" alt="Technical Pattern: Bounded Autonomy diagram illustrating hard runtime envelopes, deterministic code guardrails, durable storage stocks, independent decision evaluator, and three nested feedback loops" width="100%" /></a>
      <br />
      <sub><strong>2. Technical Pattern &mdash; <a href="docs/PATTERN_BOUNDED_AUTONOMY.md">Bounded Autonomy</a>:</strong> Run long-lived agentic work safely in the background with server-side envelopes, deterministic code gates, durable stocks, and three nested feedback loops.</sub>
    </td>
  </tr>
</table>

<p align="center">
  <a href="docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md"><img src="docs/assets/pattern-private-foundry-stock-and-loop-blueprint.png" alt="Implementation Pattern: Private Foundry Stock-and-Loop architecture blueprint on Microsoft Foundry, offline Foundry IQ, Azure Blob Storage, Internal Azure Container Apps, Entra ID, and Private Link" width="100%" /></a>
  <br />
  <sub><strong>3. Implementation Pattern &mdash; <a href="docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md">Private Foundry Stock-and-Loop</a>:</strong> End-to-end private Microsoft Foundry &amp; Azure blueprint across Hosted Agents, Foundry Routines, Web IQ, offline Foundry IQ, atomic Blob stocks, Internal ACA, and AMPLS tracing &mdash; <a href="docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio">editable <code>.drawio</code> source included</a>.</sub>
</p>

---

## Meet the Six Connected Agents & Nested Control Loops

Every workflow is implemented as a readable, teaching-first cyclic **Microsoft Agent Framework (`WorkflowBuilder`)** graph under [`agents/src/outside_in_agents/`](agents/src/outside_in_agents/), deployed as dual-protocol **Foundry Hosted Agents** (`responses` `2.0.0` in non-blocking background mode for scheduled Foundry Routines so 30–370s active runs never hit the 30s downstream HTTP timeout, plus `invocations` `2.0.0` for synchronous API triggers):

| Agent & Code | Schedule (Foundry Routines) | Network Boundary | Responsibility & Guardrails |
| --- | --- | --- | --- |
| **News Scout**<br />[`news_scout_workflow.py`](agents/src/outside_in_agents/news_scout_workflow.py)<br />[`news_scout_agent.py`](agents/src/outside_in_agents/news_scout_agent.py) | `*/5 * * * *` UTC<br />`outside-in-news-scout-routine`<br />*(max 1 due facet/run, 24h cooldown)* | Foundry Private Endpoint only *(Web IQ executes server-side; [ADR-002](docs/ARCHITECTURE.md#3-adr-002-web-iq-discovery-via-microsoft-foundry-responses-api-web_search))* | Sweeps all active trusted `allowed_domains` (chunked `<= 100`) via Foundry Responses API `web_search` (`gpt-6.2-sol`, `medium` reasoning); deterministic `url_citation` + trusted-domain + URL/claim-hash dedupe guardrails persist only verified claims to the **Evidence Ledger**; runs 1 open companion search feeding non-trusted domains strictly to the **Companion Candidate Queue**; tracks `tool_usage.web_search.num_requests`. |
| **Trusted Source Scout**<br />[`trusted_site_scout_workflow.py`](agents/src/outside_in_agents/trusted_site_scout_workflow.py)<br />[`trusted_site_scout_agent.py`](agents/src/outside_in_agents/trusted_site_scout_agent.py) | `*/5 * * * *` UTC<br />`outside-in-trusted-site-scout-routine`<br />*(max 1 candidate/run, 24h cooldown)* | Foundry Private Endpoint + Blob Storage *(no direct Internet)* | Vets companion-search and outbound-link candidates for goal relevance, AI-slop risk, and paraphrased plagiarism using **`Microsoft-Decision-1.1`** anchored by a deterministic **5-gram verbatim overlap floor**; auto-approves verified `.gov` suffixes, Fortune 500 TLS ↔ `.gov` filings, and parent-linked sites (`depth <= 1`, `<= 10` promotions/parent) directly into `allowed_domains`. |
| **Research Author**<br />[`research_author.py`](agents/src/outside_in_agents/research_author.py)<br />[`research_author_agent.py`](agents/src/outside_in_agents/research_author_agent.py) | `*/5 * * * *` UTC<br />`outside-in-research-author-routine`<br />*(1 sweep cluster or max 1 development/run)* | **Strictly Offline** *(Blob Storage + offline Foundry IQ `outside-in-research-kb` only)* | **Pass 1:** Clusters new Evidence Ledger records across facets & ~48h into **Developments** and links prior coverage via offline Foundry IQ (`story_parent_id`, no novelty penalty). **Pass 2:** Drafts 1 development/run (FIFO oldest-first, exponential backoff, 3-strike quarantine) into `2 Sentences`, `2 Paragraphs`, `2 Pages`, and `References`, gated by deterministic [`citation_validator.py`](agents/src/outside_in_agents/helpers/citation_validator.py) and ranked by `0.6 × breadth + 0.4 × novelty`. |
| **Podcast Producer**<br />[`podcast_producer.py`](agents/src/outside_in_agents/podcast_producer.py)<br />[`podcast_producer_agent.py`](agents/src/outside_in_agents/podcast_producer_agent.py) | `0 8 * * 0` UTC<br />`outside-in-podcast-producer-routine`<br />*(Sundays 08:00 UTC)* | Foundry Private Endpoint (LLM + Speech HD TTS) + Blob Storage | Re-ranks the week's developments to the **Top 7** (`novelty × breadth`), synthesizes an offline citation-validated **"Trends to Watch"** closer, rotates US (`Andrew`/`Harper`) → UK (`Sonia`/`Harry`) → AUS (`Isla`/`Sienna`) Foundry Neural HD / `MAI-Voice-2.1` voices with personalized Entra greeting and explicit spoken + acoustic transitions between every story, streams HTTP `206` MP3s, and retains 4 episodes. |
| **Action Agent**<br />[`action_agent_workflow.py`](agents/src/outside_in_agents/action_agent_workflow.py)<br />[`action_agent.py`](agents/src/outside_in_agents/action_agent.py) | `*/5 * * * *` UTC<br />`outside-in-action-agent-routine`<br />*(max 1 persona/source review/run)* | **Strictly Offline** *(Blob Storage only — zero `web_search` or direct Internet)* | Converts eligible stories and weekly *Trends to Watch* into role-specific drafts under **Actions Already Taken** for 3 fixed Insurance personas (**Crestline Specialty Insurance**); gated by deterministic [`action_validator.py`](agents/src/outside_in_agents/helpers/action_validator.py) before `Decision-1.1`; builds real offline `.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`, and SharePoint `.html` artifacts awaiting human approval to commit into simulated M365 workspaces ([Design Spec](docs/DESIGN_PERSONA_ACTION_AGENT.md)). |
| **Feedback Provider**<br />[`feedback_provider.py`](agents/src/outside_in_agents/feedback_provider.py)<br />[`feedback_provider_agent.py`](agents/src/outside_in_agents/feedback_provider_agent.py) | **Event-driven**<br />*(synchronous single-turn owner UI submission)* | Foundry Private Endpoint + Blob Storage | Routes per-article, per-site, per-podcast, per-action, or ad-hoc owner guidance to target agent(s), prevents redundant, conflicting, or goal-drifting rules, persists live instruction addendums to Blob Storage, and returns inclusion status plus a 1-paragraph outcome-impact assessment. |

> **Shared Quality Gate & Self-Adapting Eval-Trend Loop:** Every non-idle workflow run passes through [`eval.py`](agents/src/outside_in_agents/eval.py) (**`Microsoft-Decision-1.1`** via SystemOne API, up to **4 evaluation cycles**, preceded by [`citation_validator.py`](agents/src/outside_in_agents/helpers/citation_validator.py) on Research Author briefs and Podcast *Trends to Watch*, and [`action_validator.py`](agents/src/outside_in_agents/helpers/action_validator.py) on Action Agent drafts). Outcomes flow into a bounded **20-run per-agent Eval Trend Stock** ([`eval_trends.py`](agents/src/outside_in_agents/helpers/eval_trends.py)): when the same critique theme recurs in **`>= 11/20` runs** (outside a 10-run cooldown, max 1 vote/theme/run), `gpt-6.2-sol` synthesizes a surgical live addendum validated against Owner Goals and conflict guards and emits an in-app notification with one-click **Acknowledge** and **Revert Rule** controls.

---

## Architect Playbooks & Systems Thinking

Use our paired architect playbooks to map stakeholder requirements directly to verified Microsoft Foundry & Azure building blocks:

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <a href="docs/FUNCTIONAL_PLAYBOOK.md"><img src="docs/assets/outside-in-insights-top10-functional-needs.png" alt="Top 10 Most Impactful Functional Needs diagram across Trust and Discovery, Autonomous Quality and Control, and Enterprise Scale and Delivery" width="100%" /></a>
      <br />
      <sub><strong><a href="docs/FUNCTIONAL_PLAYBOOK.md">Functional Architecture Playbook (<code>F-01</code>&ndash;<code>F-22</code>)</a>:</strong> <em>Needs &rarr; Solutions</em> catalog mapping 22 stakeholder requirements to proven guardrails, boundaries, and paired technical cards.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="docs/TECHNICAL_PLAYBOOK.md"><img src="docs/assets/outside-in-insights-top10-technical-components.png" alt="Top 10 Most Impactful Technical Components diagram across Foundational Microsoft Foundry and Grounding Primitives, Orchestration and Deterministic Safety, Durable State and Zero-Trust Boundaries, and Default-On Observability" width="100%" /></a>
      <br />
      <sub><strong><a href="docs/TECHNICAL_PLAYBOOK.md">Technical Architecture Playbook (<code>T-01</code>&ndash;<code>T-20</code>)</a>:</strong> <em>Components &rarr; When to Use Them</em> catalog detailing when to reach for each Microsoft Foundry, MAF, Storage, and zero-trust Azure primitive—and where each needs a partner control.</sub>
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

### Option B — Private Azure Deployment (Terraform + Hosted Agents + Foundry Routines)

Deploy into any existing Hub-and-Spoke Azure VNet with **zero Public IPs** and **zero new Private DNS zones**:

1. **Configure:** Copy `infra/terraform.tfvars.example` to gitignored `infra/terraform.tfvars` and register the Entra ID app (`scripts/New-OutsideInEntraApp.ps1`).
2. **Provision & Build:** Run `scripts/Deploy-OutsideInLab.ps1 -Step All` for initial bootstrap or `scripts/Start-OutsideInDeploy.ps1` for repeatable digest-pinned releases (supports AMD64 builds from ARM64 laptops and optional private-VM Bastion transport).
3. **Wire Offline Grounding, Hosted Agents & Native Schedules:** Provision offline Foundry IQ (`scripts/Provision-FoundryIQ.py`), stage & deploy the 6 dual-protocol Hosted Agents (`python hosted/build_hosted_packages.py` + `azd deploy` in `hosted/`), and apply/verify the 5 **Microsoft Foundry Routines** (`scripts/Provision-FoundryRoutines.py`).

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
| **Models & Speech (Microsoft Foundry)** | **`gpt-6.2-sol`** (reasoning, authoring & Responses API `web_search`, configurable reasoning effort defaulting to `medium`), **`Microsoft-Decision-1.1`** (SystemOne Evaluator + Site Scout candidate vetting), **`text-embedding-3-large`**, and **Foundry Speech Neural HD / `MAI-Voice-2.1`** (`DragonHDV3Neural`, `MAI-Voice-2.1`, `DragonHDOmniLatestNeural`). |
| **Discovery & Offline Grounding** | **Microsoft Web IQ** via Foundry Responses API `web_search` (`filters.allowed_domains` auto-chunked `<= 100`, `include=["web_search_call.action.sources"]`, `tool_usage.web_search.num_requests`); strictly offline **Foundry IQ** (`outside-in-blob-ks` `azureBlob` + `outside-in-research-kb` for Research Author prior-story linking; legacy web KS/KB retired). |
| **Orchestration & Native Scheduling** | **Microsoft Agent Framework (`WorkflowBuilder`)** cyclic graphs, 6 dual-protocol **Foundry Hosted Agents** (`responses` `2.0.0` background mode + `invocations` `2.0.0`), and 5 **Microsoft Foundry Routines** (`api-version=v1`, retiring separate ACA Jobs). |
| **Durable Stocks & Private App Tier** | **Azure Blob Storage** (`outside-in-insights` container, ETag atomic `update_json`, `300s` single-flight leases); **Internal Azure Container Apps** (`outside-in-web` + `outside-in-api`, zero Public IPs, [ADR-001](docs/ARCHITECTURE.md#2-adr-001-internal-azure-container-apps-vs-azure-static-web-apps--azure-functions)) enforcing **Microsoft Entra ID Built-in Auth (`authConfigs`)** and 100% Managed Identity RBAC. |
| **Observability & Editorial SPA** | Default-on **Microsoft Foundry OpenTelemetry GenAI Tracing** (`enable_foundry_tracing = true`, exported privately over AMPLS into **Foundry Portal → Tracing**); **Botanical Folio** React 19 + TypeScript + Vite SPA (Day / Night / High-Contrast, self-hosted variable fonts, unprivileged nginx with strict CSP). |

> **Azure Compliance-Boundary Notice ([ADR-002](docs/ARCHITECTURE.md#compliance-policy--provenance-caveats)):** Even though API transport stays on the Microsoft Foundry Private Endpoint, queries sent to Microsoft Web IQ via Foundry Responses API `web_search` **leave the Azure compliance boundary** for server-side web search processing. Keep Owner Goals (`goals[]`) strictly non-confidential; offline Research Author synthesis stays 100% inside the Azure boundary. See [`SECURITY.md`](SECURITY.md) for the full defense-in-depth model.

---

## Documentation, Roadmap & Community

| Document | Purpose |
| --- | --- |
| [**`docs/PATTERNS.md`**](docs/PATTERNS.md) | Executive, PM, and Architect Pattern Guide & authoritative naming reference |
| [**`docs/PATTERN_OUTSIDE_IN_INSIGHTS.md`**](docs/PATTERN_OUTSIDE_IN_INSIGHTS.md) | **Business Pattern:** Outside-in Insights operating model & trust boundaries |
| [**`docs/PATTERN_BOUNDED_AUTONOMY.md`**](docs/PATTERN_BOUNDED_AUTONOMY.md) | **Technical Pattern:** Long-running Bounded Autonomy & 3 nested feedback loops |
| [**`docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md`**](docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md) | **Implementation Pattern:** Private Foundry Stock-and-Loop (+ editable [`.drawio`](docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio)) |
| [**`docs/FUNCTIONAL_PLAYBOOK.md`**](docs/FUNCTIONAL_PLAYBOOK.md) | Functional Architecture Playbook (*Needs → Solutions*, `F-01`–`F-22`) |
| [**`docs/TECHNICAL_PLAYBOOK.md`**](docs/TECHNICAL_PLAYBOOK.md) | Technical Architecture Playbook (*Components → When to Use Them*, `T-01`–`T-20`) |
| [**`docs/DESIGN_PHILOSOPHY.md`**](docs/DESIGN_PHILOSOPHY.md) | Systems Thinking Design Philosophy (Loops, Stocks, Flows & anti-pattern ledger) |
| [**`docs/ARCHITECTURE.md`**](docs/ARCHITECTURE.md) | System architecture, Private Link networking, ADR-001, ADR-002 & Entra RBAC |
| [**`docs/DESIGN_PERSONA_ACTION_AGENT.md`**](docs/DESIGN_PERSONA_ACTION_AGENT.md) | Persona-Driven Action Agent & offline real artifact generation architecture & UX spec |
| [**`QUICKSTART.md`**](QUICKSTART.md) | Local Microsoft Foundry setup, local CI/CD & private Azure deployment guide |
| [**`ROADMAP.md`**](ROADMAP.md) | Outcome-based product vision, shipped requirements & next-horizon exploration |
| [**`CONTRIBUTING.md`**](CONTRIBUTING.md) | Prerequisites, branching workflow, local CI gates & public-repo hygiene checklist |
| [**`SECURITY.md`**](SECURITY.md) | Private vulnerability disclosure & zero-trust security posture |
| [**`LICENSE`**](LICENSE) | MIT License |
