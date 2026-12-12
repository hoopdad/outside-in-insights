# Outside-in Insights Pattern Guide

When teams look at this repository, they usually see one of two things depending on their role. Executives and product managers see an intelligence product that watches external market shifts and delivers calm daily briefs plus a weekly audio recap. Technical architects see five Microsoft Agent Framework workflows running in a private Microsoft Foundry environment with code guardrails and three nested feedback loops.

Both groups are looking at the same repo, and both are right. Mixing those views into one generic "AI agent architecture" hides the part you can actually reuse. We're combining **three distinct patterns** stacked on top of each other.

1. **Business Pattern - [Outside-in Insights](PATTERN_OUTSIDE_IN_INSIGHTS.md):** How a team can turn curated external signals into goal-anchored, citation-verified briefs that inform decisions and downstream work.
2. **Technical Pattern - [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md):** How you can run long-lived agentic work safely in the background with hard runtime envelopes, deterministic code guardrails, durable stocks, independent evaluators, and three nested feedback loops.
3. **Implementation Pattern - [Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md):** How we built both patterns on a private Microsoft Foundry and Azure stack, with every model, network boundary, and trade-off laid out plainly.

Calling these out as three separate patterns pays off quickly. You can reuse the **Outside-in Insights** business pattern for regulatory watch or competitive intelligence. You can reuse the **Bounded Autonomy** technical pattern for other long-running AI work that has nothing to do with news. And if you build on Microsoft Foundry in a private Azure landing zone, you can adapt the **Private Foundry Stock-and-Loop** implementation pattern directly for your own domain.

---

## Where These Names Come From (Authoritative Naming Check)

Before inventing names, we checked Microsoft's official pattern catalogs, major cloud and AI vendor guidance, and management strategy literature to see what already carries an authoritative name and where genuine gaps remain.

| Pattern Layer | Name Used Here | Official Microsoft Pattern? | Other Authoritative Names & Lineage | What Was Still Unnamed |
| --- | --- | --- | --- | --- |
| **1. Business Pattern** | **Outside-in Insights** | **No.** Microsoft doesn't publish a formal enterprise architecture or AI pattern with this name. | **Outside-In Strategy** (George S. Day & Christine Moorman, Wharton/Duke, *Strategy from the Outside In*, 2010); **Outside-In Analysis** (KPMG advisory practice); **Market Sensing**, **Horizon Scanning**, and Gartner's **Continuous Intelligence**. | Traditional Outside-In strategy is an episodic consulting or analyst exercise. There isn't a widely standardized operating pattern for *continuous*, goal-anchored, claim-verified external intelligence steered directly by the business owner. Keeping **Outside-in Insights** honors the strategy lineage while naming the continuous operating model cleanly. |
| **2. Technical Pattern** | **Bounded Autonomy** *(for long-running agentic work)* | **Yes - directly named by Microsoft.** Microsoft's `microsoft/agenticai-design-patterns` preview catalog explicitly defines **Bounded Autonomy: Budgets, Action Envelopes and Escalation**, paired with **Governed Context-Aware Agent Harness**, **Verify Before Approve**, and **Evidence Ledger and Run Certificate**. Azure Architecture Center adds **Maker-Checker**, and Microsoft Learn Durable Agents defines **Evaluator-Optimizer** and **Agent Loops**. | **Evaluator-Optimizer** (Anthropic, *Building Effective Agents*); **Loop / Review and Critique** (Google Cloud Architecture Center); **Evaluator / Reflect-Refine Control Loop** (AWS Prescriptive Guidance); **Ambient Agents** (LangChain); **Human-on-the-Loop (HOTL)**; **Stocks, Flows, and Feedback Loops** (Donella Meadows, Systems Thinking). | Most published agent patterns stop at a single request or a single critique loop. Few unify Microsoft's server-side **Bounded Autonomy** envelope with background **Ambient** scheduling, durable storage stocks, deterministic code gates ahead of model evaluation, and **three nested feedback loops** operating across minutes, weeks, and human owner guidance. Anchoring on Microsoft's **Bounded Autonomy** name connects directly to emerging standards while spelling out the long-running multi-loop architecture. |
| **3. Implementation Pattern** | **Private Foundry Stock-and-Loop** | **No** (this is our concrete reference stack, aligned with Microsoft's *Production Hosted Agents on Microsoft Foundry* guidance). | Built from Microsoft Foundry Hosted Agents, Foundry Routines, Microsoft Web IQ (`web_search`), offline Foundry IQ, Microsoft Agent Framework (`WorkflowBuilder`), Azure Blob Storage, and Internal Azure Container Apps over Private Link. | Teams need a crisp shorthand for a private-network Microsoft Foundry stack that decouples online discovery from offline synthesis through atomic Blob Storage stocks and cyclic evaluation loops. **Private Foundry Stock-and-Loop** names all three structural pillars in four plain words. |

### The Short Takeaway on Naming

- **You don't need to invent a technical buzzword for bounded autonomy.** Microsoft already gave the core principle an authoritative name - **Bounded Autonomy** - with a thesis every executive and architect can get behind: *"Autonomy is a server-side grant, not a model behavior."* Our contribution is showing how Bounded Autonomy holds up when work runs continuously over weeks and months instead of in a single prompt session.
- **"Outside-in Insights" earns its own business-pattern name.** It translates the well-known management idea of Outside-In Strategy into an always-on intelligence rhythm with verifiable evidence and multi-depth delivery.
- **"Private Foundry Stock-and-Loop" grounds the stack.** Naming our third layer separates *what the architecture does* from *which Azure services run it today*.

---

## How the Three Patterns Stack

```text
+-----------------------------------------------------------------------------+
|  1. BUSINESS PATTERN: Outside-in Insights                                   |
|     Problem: Inside-out blind spots, noisy feeds, untrustworthy summaries   |
|     Outcome: Goal-anchored, claim-verified external intelligence & audio    |
+-----------------------------------------------------------------------------+
                                      |
                                  enabled by
                                      v
+-----------------------------------------------------------------------------+
|  2. TECHNICAL PATTERN: Bounded Autonomy (Long-Running Multi-Loop)           |
|     Problem: Runaway agents, silent drift, concurrency races, backlog jams  |
|     Outcome: Hard envelopes, code guardrails, durable stocks, 3 loops       |
+-----------------------------------------------------------------------------+
                                      |
                                realized via
                                      v
+-----------------------------------------------------------------------------+
|  3. IMPLEMENTATION PATTERN: Private Foundry Stock-and-Loop                  |
|     Stack:   Microsoft Foundry (gpt-6.2-sol, Decision-1.1, Web IQ, Speech,  |
|              Hosted Agents, Routines, Tracing) + Offline Foundry IQ +       |
|              Azure Blob Stocks + Internal ACA + Entra ID + Private Link     |
+-----------------------------------------------------------------------------+
```

---

## Start Here by Role

| If You Are... | Start With | What You'll Walk Away With |
| --- | --- | --- |
| **An Executive or Sponsor** | [Business Pattern: Outside-in Insights](PATTERN_OUTSIDE_IN_INSIGHTS.md) | Clear view of the strategic problem solved, why trust boundaries and offline synthesis protect credibility, and how to judge whether the pattern is working. |
| **A Product Manager** | [Outside-in Insights](PATTERN_OUTSIDE_IN_INSIGHTS.md), then [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md) | How multi-depth delivery, single-turn owner steering, and safe adaptation loops create a calm product experience users can trust without becoming prompt engineers. |
| **A Technical Architect or Platform Engineer** | [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md), then [Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md) | Vendor-neutral control-loop mechanics followed by the exact Microsoft Foundry and private Azure blueprint (plus the editable `.drawio` source and ADR trade-offs). |

---

## Visual Index & Companion Playbooks

- **Business Pattern Diagram (Ignite Arctic Cerulean variant):** [`docs/assets/pattern-outside-in-insights-ignite.png`](assets/pattern-outside-in-insights-ignite.png) ([prompt spec](assets/pattern-outside-in-insights-ignite.prompt.md))
- **Technical Pattern Diagram (Ignite Deep Ocean Teal & Lavender variant):** [`docs/assets/pattern-bounded-autonomy-ignite.png`](assets/pattern-bounded-autonomy-ignite.png) ([prompt spec](assets/pattern-bounded-autonomy-ignite.prompt.md))
- **Implementation Pattern Blueprint (Architecture-Blueprint style):** [`docs/assets/pattern-private-foundry-stock-and-loop-blueprint.png`](assets/pattern-private-foundry-stock-and-loop-blueprint.png) ([prompt spec](assets/pattern-private-foundry-stock-and-loop-blueprint.prompt.md)) and editable native draw.io blueprint [`docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio`](assets/pattern-private-foundry-stock-and-loop-blueprint.drawio)
- **Deep-Dive Repo Guides:** [Systems Thinking Design Philosophy](DESIGN_PHILOSOPHY.md) | [Functional Architecture Playbook (`F-01`..`F-22`)](FUNCTIONAL_PLAYBOOK.md) | [Technical Architecture Playbook (`T-01`..`T-20`)](TECHNICAL_PLAYBOOK.md) | [Architecture & ADRs](ARCHITECTURE.md)
