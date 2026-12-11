# Outside-in Insights

![Outside-in Insights — Sustainable Long-Running Agents & Live Feedback Loops](docs/assets/outside-in-insights-hero-banner.png)

Example implementation of the Outside-in Insights Agent pattern for uncovering insights that drive agent activity.

> **New here?** Read the [**Systems Thinking Design Philosophy**](docs/DESIGN_PHILOSOPHY.md) (with our Microsoft Ignite Loops, Stocks & Flows diagram), follow the [**Quickstart Guide**](QUICKSTART.md) to run locally in 2 minutes or deploy into a private Azure lab, and review the [**Architecture & Networking Design**](docs/ARCHITECTURE.md) (including our Internal Azure Container Apps ADR, Private Link / Web IQ topology, and local CI/CD gates).

## What's it do?

This implementation polls trusted sources on the Internet for new ideas related to
stated goals, and looks for new sources that can become trusted. It leverages reasoning
of large language models and decision models, with a set of connected AI agents.

## About the Implementation

This example implementation is intended to demonstrate the pattern in an enterprise-scale
Microsoft Foundry environment. The pattern is applicable to other Agentic Workspaces and
Harnesses.

## Agents

The set of Agents used in this repo do the following jobs. Goals of the owner are stored
and accessed by all agents. For example, the owner may want to stay informed of the latest
events, trends and discoveries in the insurance indusry. When all agents know this, they
can exercise judgement to include content or suggest related sites. The agents follow instructions
from Azure Storage as addendums; this is the live-feedback mechanism that lets them keep running.

### Trusted Source Scout

Seeded with curated, generally trustable websites in Microsoft Web IQ (including authoritative `.gov` and industry sources), this agent runs on a **1-minute continuous single-item cadence** (`* * * * *`, inspecting **at most 1 candidate domain per run** with durable 24-hour candidate cooldowns and treating idle ticks as clean non-error runs). It reviews outbound links from trusted sites, vets candidate domains for goal relevance, low AI-slop risk, and originality, and automatically approves and syncs into Web IQ:
- Verified `.gov` domains (strict suffix check rejecting lookalikes),
- Fortune 500 corporate websites whose TLS certificate organization matches their `.gov` corporate filings (e.g., SEC EDGAR), and
- Outbound sites linked from any trusted source where the owner has enabled **"Trust sites to which this site links"** — bounded by a strict **trust propagation depth cap (`<= 1`)** and **per-parent promotion cap (`<= 10`)** to prevent runaway reinforcing loops.

### Podcast Producer

Tracks daily Top Stories through an explicit **Stock & Flow** pipeline in Azure Blob Storage: each daily Top Story flows into a queue feeding a bounded 7-story Stock, which the Podcast Producer drains one story at a time as audio segments are generated. Using Microsoft Foundry's highest-quality Speech voices rotating across **US (`Andrew`, `Harper`) → UK (`Sonia`, `Harry`) → AUS (`Isla`, `Sienna`)**, it scripts a fresh personalized intro addressing the last Entra-authenticated user (or `"friend"`), introduces the voice host by name, weaves **explicit spoken transitions and distinct acoustic pauses between every consecutive story** (making it unmistakably clear when one story concludes and the next begins), closes with a warm "see you next week" sign-off, assembles a single browser-streamable MP3, retains the last 4 episodes in Blob Storage, and cleans up orphaned segment blobs.

### News Scout

This agent runs **once per minute** (`* * * * *`) working on **at most 1 eligible site / 1 new item per run**, using fair oldest-polled-first round-robin selection with per-site cooldowns and distributed single-flight leases (exiting cleanly with zero LLM/Eval calls when nothing is due). It crawls trusted sites via Web IQ over Private Link, saves new content with metadata in Azure Storage, tracks visited pages (bounded per site), and after 3 successive days of being unable to reach a site, surfaces a notification on the Outside-in Insights page and pauses attempts until the owner decides (acknowledging *"Keep Paused"* cleanly closes the alert).

### Research Author

This agent runs **once per minute** (`* * * * *`) strictly offline against Azure Storage and **Foundry IQ** (never touching the Internet), draining **at most 1 unprocessed item per run** in **FIFO oldest-first** order (exiting cleanly when idle). Items that repeatedly fail evaluation receive exponential retry backoff and are automatically quarantined after 3 failed runs with an owner notification so poison items never jam the pipeline. Using Foundry IQ as a knowledge source, the researcher writes a live brief structured across four tabs — **2 Sentences**,
**2 Paragraphs**, **2 Pages**, and **References** — summarizing, describing, detailing, and attributing
the topic while drawing connections to other articles it has already found. No demo articles are
pre-seeded (only Owner Goals and initial trusted Web IQ sites are initialized); every brief is live
agent-authored. The new page is highlighted on the Outside-in Insights Page. This agent also has the
task of identifying the most important news item of the day, based on a scoring of breadth of impact
and novelty.

### Evaluator & Eval-Trend Adaptation Loop

The evaluator uses a Decision Model (`Microsoft-Decision-1.1`) to assess the quality of
output of each agent. It asks binary yes/no questions: did the output match the instructions in
format? Is the content clearly connected to the owner's goals? Is the content in the language
defined by the owner? Did the agent follow both the core and feedback-driven instructions (including clear inter-story transitions for the Weekly Podcast)? The
decisions are made by the model; the workflow can send the work back to the respective agent up to 4 cycles if not.

Every evaluated run also flows into a per-agent **Eval Trend Stock** (bounded **20-run sliding window**). When the same feedback theme recurs in **11 or more of the last 20 runs** (outside a 10-run anti-oscillation cooldown), a Microsoft Foundry reasoning LLM (`gpt-6.2-sol`) synthesizes a surgical tweak to that agent's live instruction addendums, validates it against Owner Goals and conflict/redundancy guards, persists it live with full provenance, and emits an in-app **User Notification** with one-click **Acknowledge** and **Revert Rule** controls.

### Feedback Provider

The feedback provider relays feedback from the owner to the respective agent. This can be steering
towards better accuracy in site selection, in authoring tone, or relevancy. It can originate
from the owner reviewing an article, a new suggested Trusted Site, or in pages to view. Or, it can
be ad hoc feedback and teh feedback provider can decide which agent or agents need the feedback.
Feedback is stored in Azure Storage and the agent is preventing redundancy, conflicting rules,
and deviations from core goals.

## Web Views on Outside-in Insights

The web application is served from an authenticated private **Internal Azure Container App** (`outside-in-web`, enforcing **Microsoft Entra ID Built-in Authentication** before any traffic reaches the SPA or same-origin `/api/*` backend). The interface uses the **Botanical Folio** aesthetic across **Day (Light)**, **Night (Dark)**, and **High-Contrast** modes—pairing self-hosted **Literata** display typography with **Atkinson Hyperlegible Next** & **Atkinson Hyperlegible Mono** (zero external font CDNs, WCAG AAA body ink, one-click All-Sans headlines, text scaling, and Reduced Motion) alongside a compact, museum-matted dynamic hero banner.

### Today's News

This is the landing page and shows the live agent-authored articles created by the research agent in
reverse chronological order (zero seeded demo articles — only Owner Goals and initial trusted Web IQ
sites are initialized). Each brief opens across a 4-tab attribution view (**`2 Sentences | 2 Paragraphs | 2 Pages | References`**).
It shows a reasonable number on this page with a blog-style paging navigation controls. It has a feedback
card that is expandable (starting collapsed as an icon), for each item and a permanently expanded
"Feedback for Outside-in" window at the bottom. Typing into any of them and hitting enter will send
the message to the feedback agent; it is a single turn not a chat. The Feedback agent provides indication
of inclusion of the feedback or an error message, along with a 1 paragraph assessment of how the feedback
may change the outcomes.

### Weekly Podcast

Streams the last 4 weekly podcast episodes stored in Azure Blob Storage in descending order over HTTP `Range` (`206 Partial Content`), displays the live 7-story **Top-Story Stock & Flow** queue and next voice in the US → UK → AUS Foundry voice rotation, shows story chapters and expandable transcripts, and lets the owner trigger on-demand episodes or submit single-turn feedback.

### Trusted Sites

This page reflects all the sites set up in Web IQ for the News Scout, and the new sites suggested by the
Trusted Source Scout. Active trusted sites include a **"Trust sites to which this site links"** toggle that
automatically approves linked sites and syncs them into Web IQ, alongside provenance badges for `.gov`,
Fortune 500 SSL ↔ `.gov` filing, curated, and parent-linked auto-approvals. The user can provide feedback in
the same manner (per item or ad hoc) as Today's News and include or exclude suggested sites into Web IQ.

## Tech Stack

- **Microsoft Foundry** hosting **`gpt-6.2-sol`** (reasoning/authoring), **`Microsoft-Decision-1.1`** (binary/choice Evaluator model), **`text-embedding-3-large`** (embeddings), and **Foundry Speech Neural HD / MAI-Voice-2.1** voices (`DragonHDV3Neural`, `MAI-Voice-2.1`, `DragonHDOmniLatestNeural`) — 100% Entra ID Managed Identity RBAC, zero API keys
- **Azure Storage Account** with dedicated private blob container (`outside-in-insights`) for goals, agent addendums, crawled items, research articles, top-story stock/flow queues, the last 4 podcast episodes & MP3 audio blobs, feedback audit history, and workflow traces
- **Foundry IQ (Azure AI Search)** with an **`azureBlob` Knowledge Source** + Knowledge Base (`outside-in-research-kb`) for strictly offline Research Author grounding
- **Microsoft Web IQ** (`web` Knowledge Source `outside-in-web-iq` + `outside-in-web-kb`) over Private Link for trusted-domain news discovery and one-click/auto-approved domain synchronization
- **Internal Azure Container Apps (`outside-in-web` + `outside-in-api`)** simplifying Static Web App + Azure Functions into a single private HTTPS origin with zero Public IPs (see [ADR-001 in `docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)), enforced by **Microsoft Entra ID Built-in Authentication (`authConfigs`)** provisioned via `scripts/New-OutsideInEntraApp.ps1` (no unauthenticated web deployments permitted)
- **Scheduled Azure Container Apps Jobs (`infra/jobs.tf`)** reusing the shared internal ACA environment and `outside-in-api` image (zero Public IPs, zero extra images) for continuous single-item UTC runs (`python -m outside_in_agents.helpers.job_runner`) — **News Scout** (`* * * * *`, max 1 item/run), **Research Author** (`* * * * *`, max 1 item/run), **Trusted Source Scout** (`* * * * *`, max 1 candidate/run), and weekly **Podcast Producer** (`0 8 * * 0`) — guarded by single-flight storage leases and clean non-error idle short-circuiting, while **Feedback Provider** stays event-driven via owner UI submissions
- **Private Link enabled** across Foundry, Storage, Foundry IQ / Web IQ, Container Registry, and Key Vault
- **Teaching-First MAF Workflows (`agents/src/outside_in_agents/`)** & **Foundry Hosted Agents** (`hosted/`) implementing real cyclic **Microsoft Agent Framework (`WorkflowBuilder`)** graphs (`agent -> eval [-> agent -> eval ... up to 4 cycles]`) with durable disk/Blob storage handoffs, scoped MAF `@tool` bindings (Storage, Web IQ for scouts only, Foundry IQ for Research Author, Foundry Speech TTS for Podcast Producer), and **Microsoft Decision 1.1** (`POST /providers/microsoft/v1/systemone`) in `eval.py`:
  - `news_scout_workflow.py` + `news_scout_agent.py` (`outside-in-news-scout`)
  - `trusted_site_scout_workflow.py` + `trusted_site_scout_agent.py` (`outside-in-trusted-site-scout`)
  - `research_author.py` + `research_author_agent.py` (`outside-in-research-author`)
  - `feedback_provider.py` + `feedback_provider_agent.py` (`outside-in-feedback-provider`)
  - `podcast_producer.py` + `podcast_producer_agent.py` (`outside-in-podcast-producer`)
  - `eval.py` (shared `EvalAgent` driven by each workflow's `EVAL_INSTRUCTIONS` rubric) + `helpers/`

## Screenshots

Captured from a live private Azure Container Apps & Microsoft Foundry deployment:

### Today's News — Dark Mode & 3-Day Unreachable Site Alert

![Today's News in Dark Mode showing the 3-day unreachable site pause banner and Top Story of the Day](docs/screenshots/01-todays-news-dark-mode.jpg)

### Single-Turn Feedback with Live `gpt-6.2-sol` + `Decision-1.1` Assessment

![Expanded per-item single-turn feedback showing Included status, routed Research Author badge, and 1-paragraph outcome assessment](docs/screenshots/02-live-single-turn-feedback-dark.jpg)

### Today's News — Live Agent-Authored Briefing (Light Mode, 4-Tab Reader)

![Live Today's News in Light Mode with 100% agent-authored Top Story, Breadth of Impact and Novelty gauges, and 2 Sentences / 2 Paragraphs / 2 Pages / References tabs](docs/screenshots/03-todays-news-light-mode-live.jpg)

### Source Attribution & Foundry IQ Connections (`References` Tab)

![Fourth References tab displaying primary Web IQ source citations, domains, timestamps, excerpts, clickable URLs, and Foundry IQ cross-article connections](docs/screenshots/07-article-references-attribution.jpg)

### Trusted Sites — Active Web IQ Domains & Trusted Source Scout Suggestions

![Trusted Sites page showing Web IQ active domains, paused 3-day unreachable badge, and live synced sites](docs/screenshots/04-trusted-sites-web-iq.jpg)

![Suggested by Trusted Source Scout cards with Goal Relevance, Low AI-Slop Risk, Original Content Verified badges, and Include in Web IQ controls](docs/screenshots/05-trusted-sites-suggestions.jpg)

### Goals, Instruction Addendums, Hosted Agents & Cron Schedules

![Goals, Addendums & Agent Loops drawer showing live gpt-6.2-sol, Microsoft-Decision-1.1, healthy Foundry IQ, Web IQ source, workflow_backend hosted, and scheduled daily/weekly cron badges](docs/screenshots/06-foundry-iq-and-agent-loops.jpg)

## Documentation & Local CI/CD

- **[docs/DESIGN_PHILOSOPHY.md](docs/DESIGN_PHILOSOPHY.md)** — Systems Thinking design philosophy (Loops, Stocks, and Flows), Microsoft Ignite marketing diagram, nested feedback loops (`11/20` eval-trend adaptation), and anti-pattern remediation ledger
- **[QUICKSTART.md](QUICKSTART.md)** — Local Microsoft Foundry setup, local CI/CD (`.\scripts\Invoke-LocalCI.ps1`), and private Azure deployment
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — System architecture, Private Link networking, ADR-001 (Internal ACA vs. Static Web App + Functions & policy rationale), and Entra ID RBAC security
- **Local CI/CD (no GitHub Actions):** Run `pwsh -NoProfile -File .\scripts\Invoke-LocalCI.ps1` to execute secret/public-repo hygiene checks, `ruff`, `pytest` (`agents` + `api`), Hosted Agent SHA256 verification, TypeScript check, Vitest, Vite production build, `npm audit`, and `terraform validate`.

