# Outside-in Insights

![Outside-in Insights — Sustainable Long-Running Agents & Live Feedback Loops](docs/assets/outside-in-insights-hero.png)

Example implementation of the Outside-in Insights Agent pattern for uncovering insights that drive agent activity.

> **New here?** Read the [**Quickstart Guide**](QUICKSTART.md) to run locally in 2 minutes or deploy into a private Azure lab, and review the [**Architecture & Networking Design**](docs/ARCHITECTURE.md) (including our Internal Azure Container Apps ADR, Private Link / Web IQ topology, and local CI/CD gates).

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

Seeded with public websites in Microsoft Web IQ, this agent reviews the content on this trusted
sites for links to other sites. It evaluates links from trusted sites to other public sites, and
performs an evaluation of those sites to determine if the new site should be surfaced to the
owner for inclusion as a trusted site. That evaluation is based on the site's inclusion of content
relevant to the owner's goals, not predominately being AI-generated (avoiding "AI Slop"), and
not obviously plagarizing content. An enhancement could be made to evaluate the reputation of the site.

### News Scout

This agent works through the set of trusted sites, looking for new content since its last visit.
It crawls the site starting at the given URL. It saves new content with metadata, and stores it
in Azure Storage. It keeps track of visits to the site and pages it visited, and when, so that it
can continue searching. Issues such as connectivity errors are logged and retried; after 3 successive
days of being unable to reach the site, the owner will see a notification on the Outside-in Insights Page, 
and pauses attempts until the owner decides.

### Research Author

This agent works through the content in Azure Storage, and does not use the Internet. It looks for
items since its last run and uses them as the basis for a research article. Using Foundry IQ as
a knowledge source, the researcher writes 2 sentences, 2 paragraphs, and 2 pages summarizing,
descdribing, then detailing (respectively) the topic, drawing connections to other articles it
has already found. The new page is highlighted on the Outside-in Insights Page. This agent also
has the task of identifying the most important news item of the day, based on a scoring of breadth
of impact and novelty.

### Evaluator

The evaluator uses a Decision Model (Microsoft Decision, latest version) to asses the quality of
output of each agent. It asks the yes or no questions: did the output match the instructions in
format? Is the content clearly connected to the owner's goals? Is the content in the language
defined by the owner? Did the agent follow both the core and feedback-driven instructions? The
decsions are made by the model; the agent can send the work back to the respective agent if not.

### Feedback Provider

The feedback provider relays feedback from the owner to the respective agent. This can be steering
towards better accuracy in site selection, in authoring tone, or relevancy. It can originate
from the owner reviewing an article, a new suggested Trusted Site, or in pages to view. Or, it can
be ad hoc feedback and teh feedback provider can decide which agent or agents need the feedback.
Feedback is stored in Azure Storage and the agent is preventing redundancy, conflicting rules,
and deviations from core goals.

## Web Views on Outside-in Insights

This is the main page, served up by Azure Static Pages, with feedback from the owner to the agents
done via Azure Functions. The page has sections to help the owner focus. These are clean designs
with light and dark modes, with accessibility issues considered and easily configurable.

### Today's News

This is the landing page and shows the articles created by the research agent in reverse chronological order .
It shows a reasonable number on this page with a blog-style paging navigation controls. It has a feedback
card that is expandable (starting collapsed as an icon), for each item and a permanently expanded
"Feedback for Outside-in" window at the bottom. Typing into any of them and hitting enter will send
the message to the feedback agent; it is a single turn not a chat. The Feedback agent provides indication
of inclusion of the feedback or an error message, along with a 1 paragraph assessment of how the feedback
may change the outcomes.

### Trusted Sites

This page reflects all the sites set up in Web IQ for the News Scout, and the new sites suggested by the
Trusted Source Scout. The user can provide feedback in the same manner (per item or ad hoc) as the Today's
News feedback. The user can choose to include or exclude a site; inclusions are fed into Web IQ.

## Tech Stack

- **Microsoft Foundry** hosting **`gpt-6.2-sol`** (reasoning/authoring), **`Microsoft-Decision-1.1`** (binary/choice Evaluator model), and **`text-embedding-3-large`** (embeddings) — 100% Entra ID Managed Identity RBAC, zero API keys
- **Azure Storage Account** with dedicated private blob container (`outside-in-insights`) for goals, agent addendums, crawled items, research articles, feedback audit history, and workflow traces
- **Foundry IQ (Azure AI Search)** with an **`azureBlob` Knowledge Source** + Knowledge Base (`outside-in-research-kb`) for strictly offline Research Author grounding
- **Microsoft Web IQ** (`web` Knowledge Source `outside-in-web-iq` + `outside-in-web-kb`) over Private Link for trusted-domain news discovery and one-click Include/Exclude domain synchronization
- **Internal Azure Container Apps (`outside-in-web` + `outside-in-api`)** simplifying Static Web App + Azure Functions into a single private HTTPS origin with zero Public IPs (see [ADR-001 in `docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md))
- **Private Link enabled** across Foundry, Storage, Foundry IQ / Web IQ, Container Registry, and Key Vault
- **Foundry Hosted Agents** (`hosted/`) for **Microsoft Agent Framework Workflows** where each primary agent performs work and the **Decision-1.1 Evaluator** either returns revision guidance or declares success:
  - News Scout Workflow (`outside-in-news-scout`)
  - Trusted Site Scout Workflow (`outside-in-trusted-site-scout`)
  - Research Author Workflow (`outside-in-research-author`)
  - Feedback Provider Workflow (`outside-in-feedback-provider`)

## Screenshots

Captured directly from the live private Sweden Central deployment using the GitHub Copilot Browser Extension over the lab Bastion SOCKS5 tunnel:

### Today's News — Dark Mode & 3-Day Unreachable Site Alert

![Today's News in Dark Mode showing the 3-day unreachable site pause banner and Top Story of the Day](docs/screenshots/01-todays-news-dark-mode.jpg)

### Single-Turn Feedback with Live `gpt-6.2-sol` + `Decision-1.1` Assessment

![Expanded per-item single-turn feedback showing Included status, routed Research Author badge, and 1-paragraph outcome assessment](docs/screenshots/02-live-single-turn-feedback-dark.jpg)

### Today's News — Full Light Mode Briefing, Layered Depth & Pagination

![Full Light Mode Today's News view with Decision-1.1 four-check quality gate, 2 Sentences / 2 Paragraphs / 2 Pages tabs, blog pagination, and bottom Feedback for Outside-in](docs/screenshots/03-todays-news-light-mode-full.jpg)

### Trusted Sites — Active Web IQ Domains & Trusted Source Scout Suggestions

![Trusted Sites page showing Web IQ active domains, paused 3-day unreachable badge, and live synced sites](docs/screenshots/04-trusted-sites-web-iq.jpg)

![Suggested by Trusted Source Scout cards with Goal Relevance, Low AI-Slop Risk, Original Content Verified badges, and Include in Web IQ controls](docs/screenshots/05-trusted-sites-suggestions.jpg)

### Goals, Instruction Addendums & Foundry Agent Loops

![Goals, Addendums & Agent Loops drawer showing live gpt-6.2-sol, Microsoft-Decision-1.1, healthy Foundry IQ, Web IQ source, and on-demand workflow controls](docs/screenshots/06-foundry-iq-and-agent-loops.jpg)

## Documentation & Local CI/CD

- **[QUICKSTART.md](QUICKSTART.md)** — Local offline setup, local CI/CD (`.\scripts\Invoke-LocalCI.ps1`), and private Azure lab deployment
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — System architecture, networking, ADR-001 (Internal ACA vs. Static Web App + Functions & policy exception analysis), VPN DNS relay, and Bastion browser connectivity
- **Local CI/CD (no GitHub Actions):** Run `pwsh -NoProfile -File .\scripts\Invoke-LocalCI.ps1` to execute secret/public-repo hygiene checks, `ruff`, `pytest` (`agents` + `api`), Hosted Agent SHA256 verification, TypeScript check, Vitest, Vite production build, `npm audit`, and `terraform validate`.

