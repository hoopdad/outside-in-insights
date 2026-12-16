# Persistent, Proactive Agents - Part 1 - Why Chatbots Wait While Markets Move

This is part 1 of a three-part series on building persistent, proactive enterprise agents that still work well months after the demo. Across these three posts, we'll walk through [Outside-in Insights](https://github.com/hoopdad/outside-in-insights), an open-source reference repo built on Microsoft Foundry. Each post connects three stacked layers in one story so you can see how a business decision shapes the agent code and the Azure deployment.

Here's the problem we are tackling in Part 1. Most company dashboards look inside-out (tracking yesterday's revenue and today's internal queue), while reactive chatbots sit quiet until a busy person thinks to type a prompt. Even when an AI tool gives you a good summary, it leaves you with the "last mile" of real work. You still have to turn that news into a draft slide deck or client email before your next meeting.

This post walks through how Outside-in Insights moved from verified daily briefs and weekly audio into role-specific drafts waiting for human approval. Along the way, we'll look at why I stopped calling these agents "autopilots," which runtime limits keep proactive agents calm, and how Microsoft Foundry Hosted Agents and Foundry Routines run the whole stack privately.

![Three-Layer Pattern Stack connecting Business Pattern Outside-in Insights, Technical Pattern Bounded Autonomy, and Implementation Pattern Private Foundry Stock-and-Loop](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-three-layer-elevator-pitch-ignite.png?raw=true)

*See the diagram above for the three stacked patterns. Keeping the business pattern, the control loops, and the Microsoft Foundry stack separate lets you reuse one layer even if you swap out another.*

## The Reactive Trap and the Unfinished "Last Mile"

Inside-out dashboards will tell you how smoothly your internal business ran yesterday. They won't warn you when a regulator publishes a new AI bulletin or a flood bill shifts commercial property demand.

Many teams try to close that gap with keyword alerts or an internal chatbot. Keyword alerts can flood your inbox with recycled press releases until you stop opening them. A reactive chatbot keeps your inbox quieter, though it creates a different problem. You still have to know something happened, stop your work to write the prompt, and then build the real file by hand.

That gap between "useful headline" and "ready-to-review draft" is where outside intelligence stalls. You read an update between calls and watch it get buried by 3 p.m.

The **Outside-in Insights** business pattern starts on the input side. You set plain-language **Owner Goals** (`goals[]`) and a curated list of trusted domains (`allowed_domains`). Scheduled sweeps collect claim-level evidence from those trusted domains, and strictly offline synthesis groups related reports into ranked **Developments**. You can read any story at the depth you have time for (`2 Sentences`, `2 Paragraphs`, `2 Pages`, or claim-level `References`), or listen to the weekly Top-7 audio recap.

![Outside-in Insights Business Pattern showing Owner Goals, Curated Trust Boundary, Continuous Sweep, Offline Synthesis, Multi-Depth Delivery, and the Owner Steering Loop](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-outside-in-insights-ignite.png?raw=true)

*Notice how offline synthesis sits behind an air-gapped boundary from web discovery in the diagram above. That verified evidence stock is what lets downstream agents draft real work safely.*

Reading verified briefs is already useful, though you still have to open PowerPoint or Outlook to act on them. So we built a sixth workflow (`ActionAgent`) and an **`Actions Already Taken`** view to see if persistent agents can prepare the next step while leaving the decision with you.

## From Verified Briefs to Prepared Work Product

To keep the public repo clean and free of real customer data, we built a fictional insurance carrier fixture called **Crestline Specialty Insurance** (`crestline-ins.example`, using RFC 2606 `.example` domains). When you start the app fresh, it seeds only Owner Goals, initial trusted domains, and three realistic personas with simulated Microsoft 365 workspaces (Outlook Mail, Teams Chat, Outlook Calendar, and SharePoint). There are zero seeded demo articles and zero pre-built actions. Every brief and every draft is produced live by `gpt-6.2-sol` and checked by `Microsoft-Decision-1.1` against real news stories and weekly *Trends to Watch*.

Compare what the same verified regulatory or weather shift turns into for three different roles at Crestline:

* **Elena Vance (Commercial Account Executive):** Elena focuses on mid-market commercial property and specialty products like CrestGuard Parametric Wind & Flood. When an eligible flood or storm story arrives, `ActionAgent` reads her account threads and SharePoint dossiers (such as Harborline Logistics or Bluewater Coastal Hospitality). It can prepare a pitch deck (`.pptx`), a product proposal (`.docx`), an Outlook email draft (`.eml` with the deck or proposal attached), a conflict-free customer meeting invite (`.ics`), or a Teams note (`.md`) for `#commercial-sales-desk`.
* **Marcus Thorne, FCAS (Chief Risk & Actuarial Lead):** Marcus watches catastrophe loss severity and reinsurance treaty renewals. Against his actuarial emails (like Northstar Re Advisory), Reserve Committee calendar holds, and treaty baseline files, the agent can draft a reserve sensitivity memo (`.docx`), a committee deck (`.pptx`), a SharePoint advisory (`.html`), or a treaty review invite (`.ics`).
* **Priya Nair, JD (VP, Regulatory & Compliance Counsel):** Priya tracks NAIC model bulletins and state Department of Insurance rate-filing rulings. Using her compliance library (`Crestline AI Governance Policy v2.1` and `#ai-governance-council`), the agent can draft a compliance gap memo (`.docx`), an AI Governance Council deck (`.pptx`), a SharePoint compliance page (`.html`), or an alignment email (`.eml`) for Underwriting and Internal Audit.

![Actions Already Taken queue showing persona switching, pending approval drafts, inline artifact previews, and Approve, Edit, and Dismiss controls](../screenshots/09-actions-already-taken-queue.jpg)

*Notice how the Actions Already Taken view above stages every draft under `Awaiting Approval`. You can inspect what the agent prepared before anything moves into your live workspace.*

These are real downloadable files generated completely offline (`python-pptx` for `.pptx`, `python-docx` for `.docx`, strict RFC 5545 `.ics`, RFC 5322 `.eml` with `X-Unsent: 1`, Teams Markdown, and zero-script SharePoint HTML). You can preview the draft inline, download the file, edit the draft in place (which regenerates the binary file atomically), dismiss it, or click **Approve** to commit it into the persona's workspace.

![Action artifact preview paired with the simulated Microsoft 365 workspace across Outlook Mail, Teams Chat, Outlook Calendar, and SharePoint](../screenshots/10-actions-artifact-and-m365-workspace.jpg)

*Look at the split between the staged draft and the simulated Microsoft 365 workspace above. Agents prepare; people decide. Nothing will land in Outlook or SharePoint until you click approve.*

Ok, so can an executive just stop reading and click approve all morning? No. A real `.pptx` draft and verified source citations will save you from staring at a blank slide, while client timing and compliance judgment still belong to you.

## Why I Stopped Calling These "Autopilots"

Early on, I called background agents like this "autopilots." The label felt natural because the workflows wake up on a schedule and prepare drafts while nobody is sitting in a chat window.

That name broke down fast in 2026. First, Microsoft now uses **Foundry Autopilot**, **Copilot Autopilot**, and **Windows Autopilot** for different products. If you say bare "autopilot" in a meeting, half the room will picture laptop setup while the other half thinks of a different preview tool. Oops.

Second, "autopilot" tells executives and risk leads that the AI is running hands-off. If a VP of Compliance thinks an agent is sending regulatory emails "on autopilot," your review meeting will stall before slide two.

Calling this operating model **"persistent, proactive agents"** with **human-in-the-loop by design** clears up both problems right away. "Persistent" tells you the workflows run across weeks through durable state rather than one-off chat sessions. "Proactive" tells you the agent watches for change and prepares the next draft without waiting for a prompt. "Human-in-the-loop by design" tells your risk team that drafts stop at the approval gate. At the same time, packaging these workflows as Microsoft Foundry Hosted Agents keeps them well aligned with **Foundry Autopilot** blueprints as managed packaging options mature.

## Why Proactive Agents Need Hard Bounds Before They Run

If you turn a reactive chatbot into a background agent without server-side limits, things will get messy quickly. An unbounded agent might read every minor headline, browse random blogs while drafting, double-book your calendar, and run up a surprise token bill while you sleep.

That is where the second pattern layer - **Bounded Autonomy** - comes in. Microsoft's `microsoft/agenticai-design-patterns` catalog states the core rule plainly: *"Autonomy is a server-side grant, not a model behavior."* In Outside-in Insights, plain runtime code enforces five hard limits before `ActionAgent` ever asks `gpt-6.2-sol` to write a draft:

1. **Score gates filter out noise.** `ActionAgent` won't draft work for every routine story. A brief becomes eligible only if it is the `Top Story of the Day` or crosses configurable bars (`importance >= 65`, `novelty >= 70`, or `breadth >= 70`), alongside the weekly podcast's *Trends to Watch*.
2. **At most one unit of work per tick (`<= 1`).** Every scheduled tick (`{"max_items": 1}`) grabs a `300s` single-flight storage lease and picks at most one due `(persona_id, source)` review using round-robin fairness across Elena, Marcus, and Priya. If nothing is due, the run exits with zero LLM calls.
3. **Strictly offline drafting.** `ActionAgent` has zero `web_search` tools and zero Internet access. It can read only verified briefs and workspace state already stored in Azure Blob Storage, so it can't drift onto an unvetted site while building a deck.
4. **Two-stage verification before staging.** Every draft runs through deterministic Python checks in `action_validator.py` (verifying evidence IDs, real workspace recipients, conflict-free calendar slots, and zero meta-demo text) before an independent **`Microsoft-Decision-1.1`** evaluator checks role fit and goal alignment across at most **4 cycles**. If cycle 4 fails, the run fails closed and stages nothing.
5. **Human approval plus single-turn steering.** Approved drafts commit visibly into the workspace. If you want to change how an agent writes ("keep proposals under three sections"), you can submit one plain-English note through `FeedbackProvider` and save an auditable live addendum without touching code.

We'll dig straight into those Python validators and `Microsoft-Decision-1.1` checks in [Part 2](02-deterministic-code-in-front-of-an-llm-judge.md).

## The Private Foundry Runtime Behind the Curtain

A business model and a set of control loops still need a practical home in Azure, which brings us to the third layer: **Private Foundry Stock-and-Loop**.

Outside-in Insights runs natively on **Microsoft Foundry** inside a zero-public-IP private Azure landing zone:

* **6 dual-protocol Microsoft Agent Framework (`WorkflowBuilder`) Hosted Agents:** `News Scout`, `Trusted Source Scout`, `Research Author`, `Podcast Producer`, `Action Agent`, and `Feedback Provider`. You can read every workflow as plain Python verified by **279 automated tests** (as of commit `8717447`).
* **5 native Microsoft Foundry Routines (`api-version=v1`):** Four routines wake up every 5 minutes (`*/5 * * * *` UTC) and Podcast Producer runs Sundays (`0 8 * * 0` UTC), so you don't have to manage separate Azure Container Apps Jobs. Feedback Provider stays event-driven from the web UI.
* **Atomic Azure Blob Storage stocks:** Every workflow hands off state through explicit Blob stocks (`Evidence Ledger`, `Developments`, `Weekly Top-7`, `Action Reviews`, and `Artifacts`) protected by ETag optimistic concurrency and `300s` single-flight leases over Private Link with 100% Managed Identity RBAC.

That code-first Hosted Agent path matters even more right now. Microsoft Foundry's legacy visual **Workflow Agents** retired on **December 1, 2026**, so teams that leaned on visual flows need a durable path forward. Writing explicit `WorkflowBuilder` graphs in Python and deploying them as Microsoft Foundry Hosted Agents gives you version control and local unit tests you can actually inspect.

Notice how the three layers support each other. The business pattern makes sure the agent prepares drafts you will actually use before a 9 a.m. call. Bounded Autonomy keeps those background runs quiet and safe. Private Foundry Stock-and-Loop keeps your platform team happy with zero Public IPs and zero API keys.

## What's Next

Letting an agent draft a real PowerPoint deck or calendar invite raises the trust bar immediately. You can shrug off a chatbot typo, while a proactive draft that emails a made-up address or double-books your CFO will kill adoption in one morning.

In [Part 2 - Why We Put Boring Python Code in Front of an LLM Judge](02-deterministic-code-in-front-of-an-llm-judge.md), we'll look at the two-stage quality gate (`citation_validator.py`, `action_validator.py`, our 5-gram overlap floor, and `Microsoft-Decision-1.1`), the `11/20` self-adaptation loop, and the Foundry network boundaries that keep offline drafting honest.

## References

* [Outside-in Insights Repository (`hoopdad/outside-in-insights`)](https://github.com/hoopdad/outside-in-insights)
* [Outside-in Insights Pattern Guide (`docs/PATTERNS.md`)](../PATTERNS.md)
* [Business Pattern: Outside-in Insights (`docs/PATTERN_OUTSIDE_IN_INSIGHTS.md`)](../PATTERN_OUTSIDE_IN_INSIGHTS.md)
* [Persona-Driven Action Agent Design Spec (`docs/DESIGN_PERSONA_ACTION_AGENT.md`)](../DESIGN_PERSONA_ACTION_AGENT.md)
* [Architecture & Networking Design (`docs/ARCHITECTURE.md`)](../ARCHITECTURE.md)

