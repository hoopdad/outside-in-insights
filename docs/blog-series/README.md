# Outside-in Insights - Blog Series & LinkedIn Suite

This folder contains a three-part cross-pattern blog series and five companion LinkedIn posts written in a grounded practitioner voice for **Executives**, **Product Managers**, and **Solution Architects**.

## Unified Theme: Three Patterns Woven Through Every Post

Most AI writeups split business strategy, agent reliability, and cloud networking into separate silos. Each post in this series intentionally weaves all three stacked patterns from [`docs/PATTERNS.md`](../PATTERNS.md) into a single engineering narrative:

1. **Business Pattern (`Outside-in Insights`):** Moving from inside-out dashboards and reactive chatbots to persistent, proactive agents that prepare claim-verified briefs and real downloadable drafts (`.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`, SharePoint `.html`) awaiting human approval.
2. **Technical Pattern (`Bounded Autonomy`):** Keeping background agents calm and trustworthy through hard server-side envelopes (`<= 1` unit per tick, `300s` single-flight leases, strictly offline drafting), deterministic Python validators ahead of `Microsoft-Decision-1.1`, durable Blob stocks, and three nested feedback loops.
3. **Implementation Pattern (`Private Foundry Stock-and-Loop`):** Running all six Microsoft Agent Framework (`WorkflowBuilder`) Hosted Agents natively on Microsoft Foundry with 5 Foundry Routines (`api-version=v1`), Internal Azure Container Apps with Entra ID Built-in Auth, zero Public IPs, 100% Managed Identity RBAC, and Private Link tracing over AMPLS.

## Blog Series Index

| Part | File | Angle & Core Question | Primary Audience | Key Visuals |
| --- | --- | --- | --- | --- |
| **Part 1** | [`01-why-chatbots-wait-while-markets-move.md`](01-why-chatbots-wait-while-markets-move.md) | **The Reactive Trap:** Closing the "last mile" with prepared work product for 3 fictional Crestline Specialty Insurance personas, plus why bare "autopilot" fell short as a category label. | Executives, Product Managers, Solution Architects | `pattern-three-layer-elevator-pitch-ignite.png`, `pattern-outside-in-insights-ignite.png`, `09-actions-already-taken-queue.jpg`, `10-actions-artifact-and-m365-workspace.jpg` |
| **Part 2** | [`02-deterministic-code-in-front-of-an-llm-judge.md`](02-deterministic-code-in-front-of-an-llm-judge.md) | **Trust Through Two-Stage Gates:** Why boring Python (`citation_validator.py`, `action_validator.py`, 5-gram overlap floor) runs ahead of `Microsoft-Decision-1.1`, bounded `11/20` adaptation, and the ADR-002 Web IQ compliance boundary. | Product Managers, Solution Architects, AI Engineers | `pattern-bounded-autonomy-ignite.png`, `07-article-references-attribution.jpg`, `10-actions-artifact-and-m365-workspace.jpg` |
| **Part 3** | [`03-architecture-of-calm-enterprise-agents.md`](03-architecture-of-calm-enterprise-agents.md) | **Calm Private Operations:** Loops, Stocks, and Flows, retiring ACA Jobs for 5 Foundry Routines, dual-protocol Hosted Agents beating the 30-second timeout, Internal ACA (ADR-001), and local PowerShell CI behind Private Link. | Solution Architects, Platform Engineers, Technical PMs | `outside-in-insights-systems-thinking-ignite.png`, `pattern-private-foundry-stock-and-loop-blueprint.png` (+ `.drawio`), `06-foundry-iq-and-agent-loops.jpg` |

## LinkedIn Post Suite

| Post | File | Purpose & Suggested Visual Attachment | Target Audience |
| --- | --- | --- | --- |
| **Companion 1** | [`01-linkedin.md`](01-linkedin.md) | Launches Part 1 (proactive prepared drafts vs. reactive chat + the "Autopilot" naming lesson). Attach `docs/screenshots/09-actions-already-taken-queue.jpg`. | Broad engineering & product network |
| **Companion 2** | [`02-linkedin.md`](02-linkedin.md) | Launches Part 2 (boring Python validators ahead of `Microsoft-Decision-1.1` + strictly offline drafting). Attach `docs/screenshots/07-article-references-attribution.jpg` or `docs/assets/pattern-bounded-autonomy-ignite.png`. | AI Engineers, Solution Architects, Product Managers |
| **Companion 3** | [`03-linkedin.md`](03-linkedin.md) | Launches Part 3 (retiring ACA Jobs for 5 Foundry Routines + dual-protocol Hosted Agents background mode + zero Public IPs). Attach `docs/assets/pattern-private-foundry-stock-and-loop-blueprint.png`. | Cloud & Solution Architects, Platform Engineers |
| **Standalone Exec** | [`04-linkedin-executive-pitch.md`](04-linkedin-executive-pitch.md) | Executive pitch on shifting from backward-looking dashboards to pre-9 a.m. prepared drafts waiting for a human click. Attach `docs/screenshots/10-actions-artifact-and-m365-workspace.jpg`. | Executives, Business Leaders, Line-of-Business Sponsors |
| **Standalone PM/Arch** | [`05-linkedin-pm-architect-pitch.md`](05-linkedin-pm-architect-pitch.md) | Pitches the 3-Layer Pattern Stack in one view and points to the Customer Presentation deck (`docs/Outside-in-Insights-Customer-Presentation.pptx`). Attach `docs/assets/pattern-three-layer-elevator-pitch-ignite.png`. | Product Managers, Enterprise & Solution Architects |

## Publishing Notes

* **Suggested Cadence:** Publish Part 1 + `01-linkedin.md` in Week 1, `04-linkedin-executive-pitch.md` mid-week, Part 2 + `02-linkedin.md` in Week 2, Part 3 + `03-linkedin.md` in Week 3, and `05-linkedin-pm-architect-pitch.md` as the wrap-up pointing to the full three-part series and customer deck.
* **Cross-Links:** Each blog post uses relative links for GitHub rendering; swap the series and repo links to canonical blog URLs when publishing to `hoopdad.github.io` or Substack.
* **Public-Repo Hygiene:** All posts use fictional **Crestline Specialty Insurance** (`crestline-ins.example`) examples and verified metrics from commit `8717447` (279 automated tests) and commit `5be3c52` (ACA Jobs retirement), with zero subscription IDs, tenant IDs, private IPs, or internal hostnames.
