# Outside-in Insights

![Outside-in Insights — Sustainable Long-Running Agents & Live Feedback Loops](docs/assets/outside-in-insights-hero-banner.png)

Example implementation of the Outside-in Insights Agent pattern for uncovering insights that drive agent activity.

> **New here?** Start with our [**Pattern Documentation Suite**](docs/PATTERNS.md) (executive- and architect-ready guides for the **Outside-in Insights** business pattern, **Bounded Autonomy** technical pattern, and **Private Foundry Stock-and-Loop** implementation pattern, with Ignite and architecture-blueprint visuals). Then read the [**Systems Thinking Design Philosophy**](docs/DESIGN_PHILOSOPHY.md), explore our paired architect playbooks—[**Functional Architecture Playbook (`Needs -> Solutions`)**](docs/FUNCTIONAL_PLAYBOOK.md) and [**Technical Architecture Playbook (`Components -> When to Use Them`)**](docs/TECHNICAL_PLAYBOOK.md)—follow the [**Quickstart Guide**](QUICKSTART.md) to run locally in 2 minutes or deploy into a private Azure lab, and review the [**Architecture & Networking Design**](docs/ARCHITECTURE.md) (including our Internal Azure Container Apps ADR, Private Link / Web IQ topology, and local CI/CD gates).

## What's it do?

This implementation sweeps trusted sources on the Internet across each of the owner's stated goals via Microsoft Web IQ (Foundry Responses API `web_search`), captures claim-level evidence with verified citations, synthesizes multi-source developments offline, and discovers new candidate sources that can become trusted. It leverages reasoning large language models and decision models across a connected set of long-running AI agents.

## About the Implementation

This example implementation is intended to demonstrate the pattern in an enterprise-scale
Microsoft Foundry environment. The pattern is applicable to other Agentic Workspaces and
Harnesses.

## Agents

The set of Agents used in this repo do the following jobs. Goals of the owner (`goals[]`) are stored
and accessed by all agents, and each goal defines a discovery facet for daily sweeps. For example,
the owner may want to stay informed of the latest events, trends and discoveries in the insurance
industry. When all agents know these goals, they can exercise judgement to gather evidence, synthesize
developments, or suggest related sites. The agents follow instructions from Azure Storage as
addendums; this is the live-feedback mechanism that lets them keep running.

### News Scout

This agent is scheduled by **Microsoft Foundry Routines** (`outside-in-news-scout-routine`) on a **5-minute cadence** (`*/5 * * * *` UTC — Foundry Routines' platform minimum interval), executing **at most 1 due owner goal facet (`goals[]`) per run** with a **24-hour per-facet cooldown** (`OUTSIDE_IN_FACET_SWEEP_COOLDOWN_HOURS=24`), distributed single-flight leases, and clean no-op exits with zero LLM/Eval calls when no facet is due. For each due facet, News Scout calls **Microsoft Foundry Responses API `web_search`** (powered by **Microsoft Web IQ**, `gpt-6.2-sol`, configurable reasoning effort defaulting to `"medium"`, `include=["web_search_call.action.sources"]`) over the Foundry private endpoint across **all active trusted sites** (`filters.allowed_domains`, automatically chunked at `<= 100` domains per request — the verified hard API limit, with apex domains matching `www.` and subdomains) targeting developments published or materially updated over the last 24 hours:
- **Claim-level Evidence Ledger (`EvidenceRecord`):** Uses a single-call hybrid output (inline-cited bullets + fenced JSON) to emit claims, model-extracted verbatim quotes, source metadata, and development hints. Deterministic **code guardrails** (not LLM judgment) retain an evidence record **only** when its URL appears in the response's native `url_citation` annotations **and** its normalized domain belongs to the trusted `allowed_domains` list — dropping all uncited or non-trusted-only claims — and deduplicate against the ledger by URL + claim hash.
- **Open Companion Search:** After each facet sweep, runs **1 unrestricted companion `web_search`** on the facet's top development hints and routes cited non-trusted, non-blocked domains into the Trusted Source Scout candidate queue — **never** into the Evidence Ledger.
- **Cost & Request Telemetry:** Records `tool_usage.web_search.num_requests` on every sweep run for request-volume and cost tracking.

### Trusted Source Scout

Seeded with curated, generally trustable websites (including authoritative `.gov` and industry sources), this agent is scheduled by **Microsoft Foundry Routines** (`outside-in-trusted-site-scout-routine`) on a **5-minute single-item cadence** (`*/5 * * * *` UTC, vetting **at most 1 candidate domain per run** with durable 24-hour candidate cooldowns and treating idle ticks as clean non-error runs). It consumes **open-companion search candidate domains** from News Scout alongside **outbound-link candidates** from trusted sites, vets candidate pages for goal relevance, AI-slop risk, and paraphrased plagiarism using **Microsoft Decision 1.1** (`assess_candidate_quality_with_decision`) backed by a deterministic **5-gram verbatim overlap floor**, and approves vetted sites directly into the trusted **`allowed_domains`** list used by News Scout's Foundry `web_search` sweeps (retiring the legacy Foundry IQ `web` knowledge source `outside-in-web-iq` / `outside-in-web-kb`):
- Verified `.gov` domains (strict suffix check rejecting lookalikes),
- Fortune 500 corporate websites whose TLS certificate organization matches their `.gov` corporate filings (e.g., SEC EDGAR), and
- Outbound sites linked from any trusted source where the owner has enabled **"Trust sites to which this site links"** — bounded by a strict **trust propagation depth cap (`<= 1`)** and **per-parent promotion cap (`<= 10`)** to prevent runaway reinforcing loops.

### Research Author

This agent is scheduled by **Microsoft Foundry Routines** (`outside-in-research-author-routine`) every **5 minutes** (`*/5 * * * *` UTC) and runs **strictly offline** against Azure Storage and the **Foundry IQ Research KB (`outside-in-research-kb` → `outside-in-blob-ks`) ONLY** — never touching the Internet or Web IQ (exiting cleanly when idle). It operates in two decoupled passes:
1. **Clustering Pass** (one unit per completed sweep): Groups new `EvidenceRecord`s from the Evidence Ledger into **Developments** (topic clusters), merging across goal facets and with developments from the last ~48 hours, and querying Foundry IQ (`outside-in-research-kb`) to link each development to prior coverage (`story_parent_id`) **without reducing its novelty score**.
2. **Drafting Pass** (at most **1 pending development per run**, **FIFO oldest-first**, with exponential retry backoff and automatic quarantine after 3 failed runs + owner notification so poison items never jam the pipeline): Authors a live brief across four tabs — **2 Sentences**, **2 Paragraphs**, **2 Pages**, and **References** — where every factual sentence maps to `>= 1` trusted evidence ID.

Before `Microsoft-Decision-1.1` evaluation runs, a **deterministic code citation validator** checks that every factual sentence maps to existing evidence IDs, every evidence ID resolves to a trusted URL, and there are no orphaned IDs (validation failures send the draft back to the author within the 4-cycle limit). Developments are ranked by **`importance = 0.6 × breadth + 0.4 × novelty`** (novelty = industry-first, breadth = industry-wide), and the **Top Story of the Day** is the highest-ranked development of the day. No demo articles are pre-seeded (only Owner Goals and initial trusted `allowed_domains` sites are initialized); every brief is live agent-authored.

### Podcast Producer

Replaces the legacy one-story-per-day inflow with **end-of-week re-ranking** (`0 8 * * 0`, Sundays at 08:00 UTC): re-ranks the week's developments by `novelty × breadth` (`0.6 × breadth + 0.4 × novelty`) and selects the **top 7** (keeping the 7-story Stock bounded), then authors an offline, citation-validated closing **"Trends to Watch"** segment synthesized from those developments under the same citation rules. Using Microsoft Foundry's highest-quality Speech voices rotating across **US (`Andrew`, `Harper`) → UK (`Sonia`, `Harry`) → AUS (`Isla`, `Sienna`)**, it scripts a fresh personalized intro addressing the last Entra-authenticated user (or `"friend"`), introduces the voice host by name, weaves **explicit spoken transitions and distinct acoustic pauses between every consecutive story** (making it unmistakably clear when one story concludes and the next begins), closes with the Trends to Watch segment and a warm "see you next week" sign-off, assembles a single browser-streamable MP3, retains the last 4 episodes in Blob Storage, and cleans up orphaned segment blobs.

### Evaluator & Eval-Trend Adaptation Loop

The evaluator uses a Decision Model (`Microsoft-Decision-1.1`) to assess the quality of
output of each agent (preceded by the deterministic code citation validator on Research Author briefs and Podcast Trends to Watch). It asks binary yes/no questions: did the output match the instructions in
format? Is the content clearly connected to the owner's goals? Is the content in the language
defined by the owner? Did the agent follow both the core and feedback-driven instructions (including claim-level grounding and clear inter-story transitions for the Weekly Podcast)? The
decisions are made by the model; the workflow can send the work back to the respective agent up to 4 cycles if not.

Every evaluated run also flows into a per-agent **Eval Trend Stock** (bounded **20-run sliding window**). When the same feedback theme recurs in **11 or more of the last 20 runs** (outside a 10-run anti-oscillation cooldown), a Microsoft Foundry reasoning LLM (`gpt-6.2-sol`) synthesizes a surgical tweak to that agent's live instruction addendums, validates it against Owner Goals and conflict/redundancy guards, persists it live with full provenance, and emits an in-app **User Notification** with one-click **Acknowledge** and **Revert Rule** controls.

### Feedback Provider

The feedback provider relays feedback from the owner to the respective agent. This can be steering
towards better accuracy in site selection, in authoring tone, or relevancy. It can originate
from the owner reviewing an article, a new suggested Trusted Site, a Weekly Podcast episode, or in pages to view. Or, it can
be ad hoc feedback and the feedback provider can decide which agent or agents need the feedback.
Feedback is stored in Azure Storage and the agent prevents redundancy, conflicting rules,
and deviations from core goals.

## Web Views on Outside-in Insights

The web application is served from an authenticated private **Internal Azure Container App** (`outside-in-web`, enforcing **Microsoft Entra ID Built-in Authentication** before any traffic reaches the SPA or same-origin `/api/*` backend). The interface uses the **Botanical Folio** aesthetic across **Day (Light)**, **Night (Dark)**, and **High-Contrast** modes—pairing self-hosted **Literata** display typography with **Atkinson Hyperlegible Next** & **Atkinson Hyperlegible Mono** (zero external font CDNs, WCAG AAA body ink, one-click All-Sans headlines, text scaling, and Reduced Motion) alongside a compact, museum-matted dynamic hero banner.

### Today's News

This is the landing page and shows the live agent-authored development briefs created by the Research Author in
reverse chronological order (zero seeded demo articles — only Owner Goals and initial trusted `allowed_domains`
sites are initialized). Each brief opens across a 4-tab attribution view (**`2 Sentences | 2 Paragraphs | 2 Pages | References`**):
- The **References** tab lists every claim-level citation across all source pages synthesized into that development, displaying the claim, its model-extracted verbatim quote (explicitly labeled **"quoted by agent from source"**), verified trusted URL, source title, domain, and reported publication date.
- When Foundry IQ links a development to earlier coverage, a **"Story update"** badge links directly back to the prior development (`story_parent_id`).

It shows a reasonable number on this page with blog-style paging navigation controls, an expandable per-item single-turn feedback card (starting collapsed as an icon), and a permanently expanded "Feedback for Outside-in" window at the bottom. Submitting feedback sends a single turn (not a chat) to Feedback Provider, which reports inclusion status or an error plus a 1-paragraph assessment of how the feedback may change outcomes.

### Weekly Podcast

Streams the last 4 weekly podcast episodes stored in Azure Blob Storage in descending order over HTTP `Range` (`206 Partial Content`), displays the weekly **Top-7 re-ranked developments** (`novelty × breadth`) plus the closing citation-validated **"Trends to Watch"** segment, shows the next voice in the US → UK → AUS Foundry voice rotation, lists story chapters and expandable transcripts, and lets the owner trigger on-demand episodes or submit single-turn feedback.

### Trusted Sites

This page reflects all active trusted domains passed to News Scout's Web IQ `allowed_domains` filter (`filters.allowed_domains`, chunked automatically at `<= 100` domains per sweep), along with candidate sites discovered by Trusted Source Scout from both open companion `web_search` results and trusted outbound links. Active trusted sites include a **"Trust sites to which this site links"** toggle that automatically approves linked sites into `allowed_domains`, alongside provenance badges for `.gov`, Fortune 500 SSL ↔ `.gov` filing, curated, and parent-linked auto-approvals. The user can provide per-item or ad hoc feedback and toggle **"Include in Web IQ"** (which adds or removes a site from News Scout's `allowed_domains` filter; the legacy Foundry IQ web knowledge source is retired).

## Tech Stack

- **Microsoft Foundry** hosting **`gpt-6.2-sol`** (reasoning/authoring + **Web IQ via Responses API `web_search`** with `filters.allowed_domains` chunked `<= 100`, configurable reasoning effort, `include=["web_search_call.action.sources"]`, and `tool_usage.web_search.num_requests` tracking), **`Microsoft-Decision-1.1`** (binary/choice Evaluator model), **`text-embedding-3-large`** (embeddings), and **Foundry Speech Neural HD / MAI-Voice-2.1** voices (`DragonHDV3Neural`, `MAI-Voice-2.1`, `DragonHDOmniLatestNeural`) — 100% Entra ID Managed Identity RBAC over Private Link, zero API keys (see [ADR-002 in `docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for Phase 0 lab validation and compliance-boundary caveats)
- **Azure Storage Account** with dedicated private blob container (`outside-in-insights`) for owner goals (`goals[]` facets), trusted `allowed_domains`, agent addendums, **Evidence Ledger** (`EvidenceRecord`s), **Companion Candidate Queue**, **Developments**, research briefs, weekly top-7 podcast episodes & MP3 audio blobs, feedback audit history, and workflow traces
- **Foundry IQ (Azure AI Search)** with an **`azureBlob` Knowledge Source (`outside-in-blob-ks`)** + **Research Knowledge Base (`outside-in-research-kb`)** strictly for offline Research Author grounding and prior-story linking (`story_parent_id`). Legacy Foundry IQ `web` knowledge source/base (`outside-in-web-iq` / `outside-in-web-kb`) are **retired** in favor of direct Foundry Responses API `web_search`
- **Internal Azure Container Apps (`outside-in-web` + `outside-in-api`)** simplifying Static Web App + Azure Functions into a single private HTTPS origin with zero Public IPs (see [ADR-001 in `docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)), enforced by **Microsoft Entra ID Built-in Authentication (`authConfigs`)** provisioned via `scripts/New-OutsideInEntraApp.ps1` (no unauthenticated web deployments permitted)
- **Microsoft Foundry Routines (`scripts/Provision-FoundryRoutines.py`)** as the sole native scheduler, invoking the dual-protocol **Foundry Hosted Agents** (`responses` `2.0.0` + `invocations` `2.0.0`) via `invoke_agent_responses_api` in non-blocking **Responses background mode** (which avoids Foundry Routines' 30-second downstream HTTP timeout during 30–370s active workflow runs) — **News Scout** (`outside-in-news-scout-routine`, `*/5 * * * *` UTC — Foundry Routines' 5-minute platform minimum interval, max 1 due goal facet/run with 24h facet cooldown), **Research Author** (`outside-in-research-author-routine`, `*/5 * * * *` UTC, strictly offline clustering of 1 sweep or drafting max 1 development/run), **Trusted Source Scout** (`outside-in-trusted-site-scout-routine`, `*/5 * * * *` UTC, max 1 candidate domain/run with Decision-1.1 quality vetting), and weekly **Podcast Producer** (`outside-in-podcast-producer-routine`, `0 8 * * 0` UTC, top-7 weekly re-rank + Trends to Watch) — guarded by single-flight storage leases and clean non-error idle short-circuiting, while **Feedback Provider** stays event-driven via owner UI submissions
- **Private Link enabled** across Foundry, Storage, Foundry IQ (Azure AI Search), Container Registry, and Key Vault
- **Microsoft Foundry Tracing (Enabled by Default):** Deploying to Microsoft Foundry enables OpenTelemetry GenAI tracing by default (`enable_foundry_tracing = true` → `OUTSIDE_IN_ENABLE_TRACING=true` + `ENABLE_INSTRUMENTATION=true`, with `enable_foundry_tracing_content = true` for prompt/completion/tool content capture), exporting MAF workflow/agent, Foundry `web_search`, and `Microsoft-Decision-1.1` spans over Private Link (AMPLS) into the Foundry project's connected Application Insights resource so every run appears in **Microsoft Foundry Portal → Tracing**
- **Teaching-First MAF Workflows (`agents/src/outside_in_agents/`)** & **Foundry Hosted Agents** (`hosted/`) implementing real cyclic **Microsoft Agent Framework (`WorkflowBuilder`)** graphs (`agent -> [deterministic citation validator ->] eval [-> agent -> eval ... up to 4 cycles]`) with durable disk/Blob storage handoffs, scoped MAF `@tool` bindings (Storage, Foundry `web_search` for News Scout only, offline Foundry IQ Research KB for Research Author only, Foundry Speech TTS for Podcast Producer), and **Microsoft Decision 1.1** (`POST /providers/microsoft/v1/systemone`) in `eval.py`:
  - `news_scout_workflow.py` + `news_scout_agent.py` (`outside-in-news-scout`)
  - `trusted_site_scout_workflow.py` + `trusted_site_scout_agent.py` (`outside-in-trusted-site-scout`)
  - `research_author.py` + `research_author_agent.py` (`outside-in-research-author`)
  - `feedback_provider.py` + `feedback_provider_agent.py` (`outside-in-feedback-provider`)
  - `podcast_producer.py` + `podcast_producer_agent.py` (`outside-in-podcast-producer`)
  - `eval.py` (shared `EvalAgent` driven by each workflow's `EVAL_INSTRUCTIONS` rubric) + `helpers/`

## Screenshots

Captured from a live private Azure Container Apps & Microsoft Foundry deployment (illustrative UI captures; discovery now uses Foundry Responses API `web_search` `allowed_domains` with claim-level References):

### Today's News — Dark Mode & Site Health Alerts

![Today's News in Dark Mode showing the Top Story of the Day and notification banner](docs/screenshots/01-todays-news-dark-mode.jpg)

### Single-Turn Feedback with Live `gpt-6.2-sol` + `Decision-1.1` Assessment

![Expanded per-item single-turn feedback showing Included status, routed Research Author badge, and 1-paragraph outcome assessment](docs/screenshots/02-live-single-turn-feedback-dark.jpg)

### Today's News — Live Agent-Authored Briefing (Light Mode, 4-Tab Reader)

![Live Today's News in Light Mode with 100% agent-authored Top Story, Breadth of Impact and Novelty gauges, and 2 Sentences / 2 Paragraphs / 2 Pages / References tabs](docs/screenshots/03-todays-news-light-mode-live.jpg)

### Source Attribution & Foundry IQ Connections (`References` Tab)

![Fourth References tab displaying claim-level Web IQ source citations, domains, timestamps, model-extracted quotes, clickable URLs, and Foundry IQ prior-story links](docs/screenshots/07-article-references-attribution.jpg)

### Trusted Sites — Active Web IQ `allowed_domains` & Trusted Source Scout Suggestions

![Trusted Sites page showing active Web IQ allowed_domains entries and provenance badges](docs/screenshots/04-trusted-sites-web-iq.jpg)

![Suggested by Trusted Source Scout cards with Goal Relevance, Low AI-Slop Risk, Original Content Verified badges, and Include in Web IQ allowed_domains controls](docs/screenshots/05-trusted-sites-suggestions.jpg)

### Goals, Instruction Addendums, Hosted Agents & Cron Schedules

![Goals, Addendums & Agent Loops drawer showing live gpt-6.2-sol, Microsoft-Decision-1.1, healthy offline Foundry IQ Research KB, Web IQ discovery status, workflow_backend, and scheduled cron badges](docs/screenshots/06-foundry-iq-and-agent-loops.jpg)

## Documentation & Local CI/CD

- **[docs/PATTERNS.md](docs/PATTERNS.md)** — Executive, PM, and Architect Pattern Guide with authoritative Microsoft & industry naming reference and links to all three patterns:
  - **[docs/PATTERN_OUTSIDE_IN_INSIGHTS.md](docs/PATTERN_OUTSIDE_IN_INSIGHTS.md)** — Business Pattern: **Outside-in Insights** (Ignite Arctic Cerulean visual)
  - **[docs/PATTERN_BOUNDED_AUTONOMY.md](docs/PATTERN_BOUNDED_AUTONOMY.md)** — Technical Pattern: **Bounded Autonomy** for long-running agentic work (Ignite Ocean Teal & Lavender visual)
  - **[docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md](docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md)** — Implementation Pattern: **Private Foundry Stock-and-Loop** (Architecture Blueprint PNG + editable [`.drawio`](docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio))
- **[docs/DESIGN_PHILOSOPHY.md](docs/DESIGN_PHILOSOPHY.md)** — Systems Thinking design philosophy (Loops, Stocks, and Flows), Evidence Ledger & Development stocks, nested feedback loops (`11/20` eval-trend adaptation), and anti-pattern remediation ledger
- **[QUICKSTART.md](QUICKSTART.md)** — Local Microsoft Foundry setup, local CI/CD (`.\scripts\Invoke-LocalCI.ps1`), and private Azure deployment
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — System architecture, Private Link networking, ADR-001 (Internal ACA vs. Static Web App + Functions), ADR-002 (Web IQ Discovery via Foundry Responses API `web_search` + Phase 0 validation + compliance caveats), and Entra ID RBAC security
- **Local CI/CD (no GitHub Actions):** Run `pwsh -NoProfile -File .\scripts\Invoke-LocalCI.ps1` to execute secret/public-repo hygiene checks, `ruff`, `pytest` (`agents` + `api`), Hosted Agent SHA256 verification, TypeScript check, Vitest, Vite production build, `npm audit`, and `terraform validate`.

