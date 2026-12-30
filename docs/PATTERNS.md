# Outside-in Insights Pattern Guide

> **Persistent, Proactive Agents for Enterprise Business Processes** — *Human-led, agent-operated workflows that turn external signals into decision-ready next actions at enterprise scale.*  
> **Elevator Pitch:** *From External Signal to Decision-Ready Action: Agents Prepare. People Decide.*

![Three-Layer Pattern Stack: Business Pattern -> Technical Pattern -> Foundry Implementation Pattern](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-three-layer-elevator-pitch-ignite.png?raw=true)

When teams inspect this repository, they see two different strengths depending on their role. Executives and product leaders see a persistent intelligence-to-action product that watches external market shifts, publishes calm daily briefs and a weekly audio recap, and prepares role-specific decks, proposals, emails, invites, and advisories waiting for one-click human approval. Technical architects see **six connected Microsoft Agent Framework (`WorkflowBuilder`) workflows** running as **six dual-protocol Foundry Hosted Agents** scheduled by **five Microsoft Foundry Routines** inside a zero-Public-IP Azure environment with deterministic code guardrails and three nested feedback loops.

Both groups are looking at the same codebase, and both are right. Flattening those perspectives into one generic "AI agent architecture" hides the parts you can actually reuse. We separate the system into **three distinct, stacked patterns**:

1. **Business Pattern — [Outside-in Insights to Action](PATTERN_OUTSIDE_IN_INSIGHTS.md):** How an organization turns curated external signals into goal-anchored, claim-verified briefs, weekly audio recaps, and role-specific prepared actions with real downloadable work products awaiting human-in-the-loop (HITL) approval.
2. **Technical Pattern — [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md):** How you run persistent, long-lived agentic work safely in the background with hard server-side runtime envelopes, strictly offline isolation for synthesis and action drafting, two-stage deterministic + independent evaluator quality gates, durable atomic stocks, HITL commit boundaries, and three nested feedback loops.
3. **Foundry Implementation Pattern — [Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md):** How we built both patterns end to end on **Microsoft Foundry** and private Azure — **6 dual-protocol Hosted Agents**, **5 Foundry Routines** (sole scheduler, zero Container Apps Jobs), Web IQ + offline Foundry IQ, atomic Azure Blob Storage stocks, Internal Azure Container Apps, Entra ID Built-in Auth, Private Link, and default-on Foundry OpenTelemetry tracing.

Keeping these three layers cleanly separated pays off immediately. You can apply **Outside-in Insights to Action** to regulatory watch, competitive intelligence, or account prep. You can reuse **Bounded Autonomy** for any long-running enterprise agent process that has nothing to do with market news. And if you build in a private Azure landing zone, you can lift **Private Foundry Stock-and-Loop** straight into your own domain.

---

## Pitching the Pattern Stack by Audience

Different stakeholders care about different proofs. Use this guide when introducing the three-layer stack inside your organization:

### 1. Executives (CIO / COO / Line-of-Business Leaders)

- **30-Second Elevator Pitch:** *"Most enterprise analytics look inside-out at yesterday's dashboards, while reactive AI chatbots wait for busy leaders to ask the right question. Outside-in Insights to Action runs persistent, proactive agents on a calm daily and weekly cadence — turning curated external signals into citation-verified briefs and role-ready work products for commercial, risk, and regulatory leaders. Agents prepare; people decide before anything sends, books, or publishes."*
- **Concrete Value Proposition:** Eliminates blind spots and alert fatigue without introducing hallucination risk. Using fictional **Crestline Specialty Insurance** (`crestline-ins.example`) as the concrete reference enterprise, the same verified external shift automatically produces role-tailored drafts for Commercial Sales (**Elena Vance**), Actuarial & Risk (**Marcus Thorne, FCAS**), and Regulatory Counsel (**Priya Nair, JD**) — all gated behind explicit human approval.
- **Key Objections Answered:**
  - *"How do we stop an agent from sending an embarrassing email or quoting a bad stat?"* — Both synthesis (**Research Author**) and action drafting (**Action Agent**) run **strictly offline** against verified Evidence Ledger citations, and every prepared action pauses in `Awaiting Approval` until a person approves or edits it.
  - *"Will unattended agents run up unpredictable AI bills?"* — Hard runtime envelopes cap each scheduled tick to `<= 1` unit of work, exit with zero LLM calls when idle, and quarantine failing items after 3 attempts.
- **Where to Look First:** [Business Pattern: Outside-in Insights to Action](PATTERN_OUTSIDE_IN_INSIGHTS.md) · [Persona Action Agent Design Spec](DESIGN_PERSONA_ACTION_AGENT.md) · [Customer Presentation (`.pptx`)](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pptx) / [(`.pdf`)](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pdf).

### 2. Product Managers

- **30-Second Elevator Pitch:** *"Instead of forcing users into chat boxes or one-size-fits-all newsletters, we deliver one verified evidence base across four reading depths (`2 Sentences`, `2 Paragraphs`, `2 Pages`, `References`), a commute-ready weekly audio broadcast, and an `Actions Already Taken` workbench with real `.pptx`, `.docx`, `.ics`, `.eml`, Teams, and SharePoint deliverables — steered by single-turn plain-English feedback."*
- **Concrete Value Proposition:** Builds durable user trust through progressive disclosure, transparent `"quoted by agent from source"` attribution, inline editing that atomically regenerates real binary artifacts, and low-friction single-turn steering on any story, trusted site, podcast, or prepared action.
- **Key Objections Answered:**
  - *"Do business owners have to become prompt engineers to tune coverage?"* — No. Single-turn feedback on any item routes through the event-driven **Feedback Provider**, checks for conflicts against Owner Goals, persists an auditable live addendum, and explains what will change in one plain paragraph.
  - *"What if the agent keeps repeating the same subtle formatting or tone mistake?"* — The cross-run `11/20` eval-trend loop proposes one surgical rule after a recurring critique theme hits 11 of 20 runs and gives the owner a one-click **Acknowledge / Revert** control.
- **Where to Look First:** [Outside-in Insights to Action](PATTERN_OUTSIDE_IN_INSIGHTS.md) · [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md) · [Functional Playbook (`F-01`–`F-24`)](FUNCTIONAL_PLAYBOOK.md) · [Blog Series Index](blog-series/README.md).

### 3. Solution Architects & Platform Engineers

- **30-Second Elevator Pitch:** *"Private Foundry Stock-and-Loop implements Microsoft's Bounded Autonomy guidance for persistent multi-agent processes on GA Microsoft Agent Framework Hosted Agents and Foundry Routines — zero Public IPs, Private Link everywhere, 100% Managed Identity RBAC, deterministic Python validators ahead of `Microsoft-Decision-1.1`, atomic ETag Blob Storage stocks, and default-on Foundry OpenTelemetry tracing over AMPLS."*
- **Concrete Value Proposition:** Gives security and landing-zone teams an auditable, policy-clean blueprint (`ADR-001` Internal ACA, `ADR-002` explicit Web IQ compliance boundary) with zero Container Apps Jobs to maintain and a direct architectural stepping stone toward **Foundry Autopilot** blueprints.
- **Key Objections Answered:**
  - *"How do 30–370 second multi-cycle workflows survive Foundry Routines' 30-second caller timeout?"* — All 6 workflows run as dual-protocol Hosted Agents: `/responses` (`2.0.0`) accepts scheduled ticks in non-blocking background mode (`< 100ms` ack), while `/invocations` (`2.0.0`) serves synchronous API triggers.
  - *"How do you prevent concurrent runs or poison pills from corrupting state?"* — `300s` Blob Storage single-flight leases, optimistic ETag compare-and-swap (`update_json`), FIFO queues with round-robin persona fairness, exponential backoff (`15m -> 60m -> 240m`), and 3-strike quarantine.
- **Where to Look First:** [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md) · [Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md) · [Editable `.drawio` Blueprint](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio) · [Technical Playbook (`T-01`–`T-21`)](TECHNICAL_PLAYBOOK.md) · [Architecture & ADRs](ARCHITECTURE.md).

---

## Where These Names Come From (Authoritative Naming Guide — Dec 2026)

Before choosing names, we checked Microsoft's official 2026 pattern catalogs, Microsoft Learn documentation, major cloud/AI vendor guidance, and strategy literature to align with authoritative terminology and avoid product-name collisions.

| Pattern Layer | Name Used Here | Official Microsoft Pattern? | Other Authoritative Names & Lineage | What Was Still Unnamed |
| --- | --- | --- | --- | --- |
| **1. Business Pattern** | **Outside-in Insights to Action** *(short: Outside-in Insights)* | **No.** Microsoft doesn't publish a formal enterprise architecture pattern with this name; aligns with Microsoft's **Persistent, Proactive Agents** and **Human-led, agent-operated** Frontier Firm framing. | **Outside-In Strategy** (George S. Day & Christine Moorman, Wharton/Duke, *Strategy from the Outside In*, 2010); **Outside-In Analysis** (KPMG); **Market Sensing**, **Horizon Scanning**, and Gartner's **Continuous Intelligence**. | Traditional Outside-In strategy is an episodic consulting exercise. There wasn't a crisp operating pattern for *continuous*, goal-anchored, claim-verified external intelligence that carries straight into role-specific prepared work products gated by **HITL by design** approval. |
| **2. Technical Pattern** | **Bounded Autonomy** *(for long-running persistent agentic work)* | **Yes — directly named by Microsoft.** Microsoft's `microsoft/agenticai-design-patterns` catalog explicitly defines **Bounded Autonomy: Budgets, Action Envelopes and Escalation**, paired with **Governed Context-Aware Agent Harness**, **Verify Before Approve**, and **Evidence Ledger and Run Certificate**. Azure Architecture Center adds **Maker-Checker**, and Microsoft Learn defines **Evaluator-Optimizer** and **Agent Loops**. | **Evaluator-Optimizer** (Anthropic); **Loop / Review and Critique** (Google Cloud Architecture Center); **Evaluator / Reflect-Refine Control Loop** (AWS Prescriptive Guidance); **Ambient Agents** (LangChain); **Human-on-the-Loop (HOTL)** & **Human-in-the-Loop (HITL) by design**; **Stocks, Flows, and Feedback Loops** (Donella Meadows). | Most published references cover a single request or a single critique loop. Few unify server-side **Bounded Autonomy** envelopes with scheduled background execution, dual offline isolation (synthesis + action preparation), deterministic code gates ahead of an independent decision model, explicit HITL workspace commits, and **three nested feedback loops** operating across minutes, weeks, and human owner guidance. |
| **3. Foundry Implementation Pattern** | **Private Foundry Stock-and-Loop** | **No** (our concrete reference stack aligned with **Microsoft Agent Framework**, **Foundry Agent Service** GA Hosted Agents, **Foundry Routines**, **Microsoft Foundry governance**, **Foundry IQ**, and the **Responses API**). | Built from 6 dual-protocol Microsoft Foundry Hosted Agents, 5 Foundry Routines (sole scheduler), Microsoft Web IQ (`web_search`), offline Foundry IQ, Foundry Speech Neural HD / `MAI-Voice-2.1`, Azure Blob Storage atomic stocks, and Internal Azure Container Apps over Private Link. | Teams need a plain shorthand for a private-network Microsoft Foundry stack that decouples online discovery from strictly offline synthesis and action preparation through atomic Blob Storage stocks and cyclic evaluation loops. **Private Foundry Stock-and-Loop** names all three structural pillars clearly. |

### Microsoft 2026 Terminology & Autopilot Disambiguation

When presenting this architecture to Microsoft customers and engineering teams, precision around 2026 Microsoft product names prevents confusion:

- **Why "Persistent, Proactive Agents" + "Human-led, agent-operated" + "HITL by design" instead of bare "autopilots":**
  - We adopt **"Persistent, Proactive Agents"** (Microsoft Copilot Studio's October 2026 category framing), **"Human-led, agent-operated"** (Microsoft's Frontier Firm operating-model framing), and **"Human-in-the-loop (HITL) by design"** (explicit human approval pause before committing external or workspace-mutating actions).
  - In 2026, Microsoft uses the word **Autopilot** for three distinct, specific products:
    1. **Foundry Autopilot** (`https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/autopilot-overview`) — a specific persistent, named organizational Hosted Agent blueprint equipped with an Entra agent identity and agent user account. Our **6 Hosted Agents + 5 Foundry Routines** architecture is a direct, production-ready stepping stone toward **Foundry Autopilot** blueprints, while keeping our general pattern layer clear across products.
    2. **Copilot Autopilot** — Microsoft's personal cloud agent in Frontier preview.
    3. **Windows Autopilot** — Microsoft's Windows device MDM setup and provisioning technology.
- **December 2026 Microsoft Foundry Orchestration Alignment:** Microsoft Foundry retired legacy visual Workflow Agents on **December 1, 2026**. Implementing every cyclic workflow in **Microsoft Agent Framework (`WorkflowBuilder`)** deployed as **GA Foundry Hosted Agents** and triggered natively by **Foundry Routines** follows Microsoft's official recommended path for durable multi-agent processes.
- **Current Microsoft Foundry Platform Terms Used Throughout This Suite:** **Microsoft Foundry governance** (formerly Foundry Control Plane), **Foundry Agent Service**, **Foundry IQ** (offline Blob Knowledge Source/Base), **Responses API** (`web_search` / Microsoft Web IQ and `responses 2.0.0` background mode), and **Microsoft Agent Framework**.

### The Short Takeaway on Naming

- **Bounded Autonomy already has an authoritative Microsoft name** with a thesis every executive and architect remembers: *"Autonomy is a server-side grant, not a model behavior."*
- **Outside-in Insights to Action** turns classic Outside-In Strategy into an always-on intelligence-and-preparation rhythm: *"Agents Prepare. People Decide."*
- **Private Foundry Stock-and-Loop** cleanly separates *what the architecture does* from *which private Microsoft Foundry and Azure services run it today*.

---

## How the Three Patterns Stack

```text
+-----------------------------------------------------------------------------+
|  1. BUSINESS PATTERN: Outside-in Insights to Action                         |
|     Theme:   Persistent, Proactive Agents — Human-led, agent-operated       |
|     Problem: Inside-out blind spots, noisy alerts, unquoted AI summaries,   |
|              and the "last-mile gap" between reading news and taking action |
|     Outcome: Claim-verified multi-depth briefs, weekly audio, and role-     |
|              specific prepared actions (.pptx/.docx/.ics/.eml) with HITL    |
+-----------------------------------------------------------------------------+
                                      |
                                  enabled by
                                      v
+-----------------------------------------------------------------------------+
|  2. TECHNICAL PATTERN: Bounded Autonomy (Long-Running Multi-Loop)           |
|     Problem: Runaway agents, silent drift, concurrency races, backlog jams, |
|              ungrounded workspace writes                                    |
|     Outcome: Hard envelopes, dual offline isolation (synthesis + actions),  |
|              two-stage code + decision gates, atomic stocks, HITL commits,  |
|              3-strike quarantine, and 3 nested feedback loops               |
+-----------------------------------------------------------------------------+
                                      |
                                realized via
                                      v
+-----------------------------------------------------------------------------+
|  3. IMPLEMENTATION PATTERN: Private Foundry Stock-and-Loop                  |
|     Stack:   6 Dual-Protocol MAF Hosted Agents + 5 Foundry Routines (sole   |
|              scheduler) + gpt-6.2-sol + Microsoft-Decision-1.1 + Web IQ +   |
|              Offline Foundry IQ + Speech HD/MAI-Voice-2.1 + Foundry Tracing |
|              + Atomic Blob Stocks + Internal ACA + Entra ID + Private Link  |
+-----------------------------------------------------------------------------+
```

---

## Start Here by Role

| If You Are... | Start With | What You'll Walk Away With |
| --- | --- | --- |
| **An Executive or Sponsor** | [Business Pattern: Outside-in Insights to Action](PATTERN_OUTSIDE_IN_INSIGHTS.md) · [Customer Presentation (`.pdf`)](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pdf) | Strategic problem solved, why offline isolation and HITL approval protect executive credibility, and how 3 Crestline Specialty Insurance personas turn signals into ready-to-approve work. |
| **A Product Manager** | [Outside-in Insights to Action](PATTERN_OUTSIDE_IN_INSIGHTS.md), then [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md) · [Persona Action Agent Design Spec](DESIGN_PERSONA_ACTION_AGENT.md) | How multi-depth briefs, weekly audio, real downloadable action artifacts, inline edit regeneration, and single-turn owner steering create a calm product users trust. |
| **A Solution Architect or Platform Engineer** | [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md), then [Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md) | Vendor-neutral control-loop mechanics followed by the exact 6-agent / 5-routine private Microsoft Foundry blueprint (plus editable `.drawio` source and ADR trade-offs). |

---

## Visual Index, Presentations & Companion Playbooks

- **Unified 3-Pattern Elevator-Pitch Infographic:** [`docs/assets/pattern-three-layer-elevator-pitch-ignite.png`](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-three-layer-elevator-pitch-ignite.png?raw=true) ([prompt spec](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-three-layer-elevator-pitch-ignite.prompt.md))
- **Business Pattern Diagram:** [`docs/assets/pattern-outside-in-insights-ignite.png`](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-outside-in-insights-ignite.png?raw=true) ([prompt spec](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-outside-in-insights-ignite.prompt.md))
- **Technical Pattern Diagram:** [`docs/assets/pattern-bounded-autonomy-ignite.png`](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-bounded-autonomy-ignite.png?raw=true) ([prompt spec](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-bounded-autonomy-ignite.prompt.md))
- **Implementation Pattern Blueprint:** [`docs/assets/pattern-private-foundry-stock-and-loop-blueprint.png`](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.png?raw=true) ([prompt spec](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.prompt.md)) and editable native draw.io source [`docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio`](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio)
- **Executive & Field Enablement:** [3-Part Blog Series Index](blog-series/README.md) | [Customer Presentation (`.pptx`)](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pptx) | [Customer Presentation (`.pdf`)](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/Outside-in-Insights-Customer-Presentation.pdf)
- **Deep-Dive Repo Guides:** [Persona Action Agent Design Spec](DESIGN_PERSONA_ACTION_AGENT.md) | [Systems Thinking Design Philosophy](DESIGN_PHILOSOPHY.md) | [Functional Architecture Playbook (`F-01`–`F-24`)](FUNCTIONAL_PLAYBOOK.md) | [Technical Architecture Playbook (`T-01`–`T-21`)](TECHNICAL_PLAYBOOK.md) | [Architecture & ADRs](ARCHITECTURE.md)
