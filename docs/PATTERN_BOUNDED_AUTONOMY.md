# Technical Pattern: Bounded Autonomy

> **Audience:** Solution Architects, Product Managers, and Technical Executives  
> **Umbrella Theme:** *Persistent, Proactive Agents for Enterprise Business Processes — "Autonomy is a server-side grant, not a model behavior. Agents Prepare. People Decide."*  
> **Layer:** 2 — Technical Pattern (vendor-neutral control architecture; see the [Pattern Guide](PATTERNS.md) for how this enables [Outside-in Insights to Action](PATTERN_OUTSIDE_IN_INSIGHTS.md) and maps onto [Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md))

Giving an AI agent a recurring job is easy in a Tuesday afternoon demo. Keeping six persistent agents reliable on a Sunday morning three months later — especially when one of them prepares role-specific decks, proposals, emails, calendar invites, and workspace posts — is a completely different engineering challenge.

**Bounded Autonomy** is the vendor-neutral technical pattern we use to run persistent, long-running multi-step work safely while the runtime harness enforces network isolation, cost budgets, deterministic quality gates, state integrity, and explicit human approval before any action commits. You never rely on wishful prompting to keep things safe.

![Bounded Autonomy Technical Pattern showing the Hard Runtime Envelope containing Scoped Workflow, Two-Stage Code Guardrails and Independent Evaluator, Durable Stocks with HITL Approval Commit Boundary, Inner Repair Loop, Trend Adaptation Loop, and Human Steering](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-bounded-autonomy-ignite.png?raw=true)

*Notice the core architectural separation in the diagram above. Safety floors live in the dashed Hard Runtime Envelope and deterministic Code Guardrails, nuanced judgment belongs to an independent decision evaluator, state persists in atomic Durable Stocks with an explicit HITL approval boundary before workspace commits, and adaptation runs across three nested feedback loops.*

---

## Where the Name Comes From (and What We Added)

You don't have to invent a buzzword for this control architecture. **Microsoft explicitly names it in its `microsoft/agenticai-design-patterns` catalog:**

- **Bounded Autonomy: Budgets, Action Envelopes and Escalation** — anchored on a principle you can tape to any architecture whiteboard: *"Autonomy is a server-side grant, not a model behavior."* Tool allowlists, offline isolation, attempt/time/cost budgets, and fail-closed escalation belong in deterministic runtime code.
- Three companion patterns in the same Microsoft catalog reinforce the boundaries used here: **Governed Context-Aware Agent Harness**, **Verify Before Approve (Deterministic Verification Ahead of Human Approval)**, and **Evidence Ledger and Run Certificate**.
- **Microsoft Azure Architecture Center** names the inner review interaction **Maker-Checker**, while **Microsoft Learn** defines **Evaluator-Optimizer** and long-running **Agent Loops**.

Outside Microsoft, other major references name individual parts of the same control structure:

- **Anthropic** (*Building Effective Agents*): **Evaluator-Optimizer** workflows paired with explicit stopping conditions and ground truth from the environment.
- **Google Cloud Architecture Center**: **Loop / Iterative Refinement** and **Review and Critique (Generator-Critic)**.
- **AWS Prescriptive Guidance**: **Evaluator (Reflect-Refine Loop)** framed as an event-driven feedback control loop.
- **LangChain**: **Ambient Agents** — background agents where staying quiet when nothing needs attention is a feature and human input arrives asynchronously.
- **Systems Engineering & Governance**: **Human-on-the-Loop (HOTL)** oversight for read-only intelligence loops paired with **Human-in-the-Loop (HITL) by design** for workspace-mutating actions, plus Donella Meadows's **Stocks, Flows, and Feedback Loops**.

Here is the gap we solved for persistent enterprise workflows. Most published references stop at a *single prompt* or a *single retry loop*. When multiple decoupled agents run daily and prepare real work products across personas, single-turn guardrails aren't enough. What follows is **Bounded Autonomy for persistent, proactive agent processes**, unifying server-side envelopes, dual offline isolation, two-stage quality gates, HITL workspace commits, fair scheduling with 3-strike quarantine, and **three nested feedback loops**.

---

## The Technical Problem It Solves

When you move from interactive chatbots to persistent, proactive background agents, seven failure modes show up fast:

1. **Prompt-and-pray safety.** Telling a model "only use trusted sites, cite every claim, and check the calendar before proposing a meeting" might work 92% of the time. Across hundreds of background runs a month, 92% guarantees a trust incident.
2. **Ungrounded or unauthorized workspace actions.** Letting a proactive agent browse the open web while drafting emails or send/book/post without human approval turns one bad inference into an external incident.
3. **Runaway loops and surprise bills.** Without hard step ceilings, single-unit caps, eligibility thresholds, and zero-token idle exits, a stubborn draft can burn tokens silently overnight.
4. **Concurrency collisions (Accidental Adversaries).** A scheduled run takes 90 seconds, the next tick fires while the first is saving shared state, and two runs overwrite each other's updates.
5. **Persona starvation and poison-pill backlog jams.** One noisy role hogs every scheduled tick, or one failing item sits at the front of the queue forever and blocks healthy work behind it.
6. **Same-model blind spots.** Asking the generative model that wrote a brief or action bundle to grade its own work produces polite rubber-stamping instead of real quality control.
7. **Symptom patching — or drift from free self-editing.** When an evaluator catches the same mistake repeatedly, inner retries waste tokens patching symptoms; letting agents freely rewrite their own prompts causes rule bloat and silent goal drift.

---

## The Solution Pattern: Five Structural Pillars

Follow the diagram from the outside in. Each pillar neutralizes specific failure modes so persistent intelligence and action preparation stay calm and auditable.

### Pillar 1: Hard Runtime Envelopes (Server-Side Grants)

Every workflow executes inside a hard runtime envelope enforced by code and infrastructure before any model gets a turn:

- **Strict offline isolation for BOTH synthesis and action preparation:** Only designated discovery workflows can access an allowlisted search tool. Both **Research Author** (synthesis) and **Action Agent** (proactive action drafting) run strictly offline with zero web search or direct Internet tools — so neither briefs nor prepared `.pptx`/`.docx`/`.ics`/`.eml` artifacts can ever hallucinate external facts outside the verified Evidence Ledger.
- **Single-unit cadence (`<= 1` work unit per tick) + round-robin fairness:** Each scheduled tick handles at most **one** due unit of work (one goal facet, one candidate site, one development, or one `(persona, source)` action review). For multi-persona action preparation, **round-robin selection** guarantees balanced coverage across every role rather than starving quieter personas.
- **Eligibility gating & zero-token idle no-ops:** Proactive action preparation evaluates only high-signal published stories (`is_top_story_of_day` OR `importance >= 65` OR `novelty >= 70` OR `breadth >= 70`) and weekly *Trends to Watch*. When cooldowns are active or queues are empty, plain code exits immediately with **zero LLM or evaluator calls**.
- **Single-flight distributed leases:** Before mutating a stock, a workflow acquires a time-bounded lease (`300s`). If an earlier run is still executing, the next tick exits cleanly with a heartbeat.
- **FIFO draining, exponential backoff, and 3-strike quarantine:** Pending items drain oldest-first. Items that fail evaluation wait through **exponential backoff (`15m -> 60m -> 240m`)** and move into **quarantine after 3 failed runs** with an owner notification and one-click requeue — ensuring a single poison pill can never jam the queue.

### Pillar 2: Two-Stage Quality Gates — Deterministic Code Guardrails Ahead of Models

Never spend an evaluator call — or rely on probabilistic judgment — on an invariant that deterministic code can verify with 100% certainty. Every draft passes **Stage 1 (deterministic code validators)** *before* reaching **Stage 2 (independent decision model)**:

- **Discovery & source-vetting guardrails:** Strict `allowed_domains` filtering and native `url_citation` matching drop uncited or non-trusted claims before they reach storage; deterministic 5-gram shingle overlap floors enforce plagiarism ceilings (`>= 45%` high, `>= 22%` medium); hard numeric caps restrict link-following trust (`depth <= 1`, `<= 10` promotions/parent).
- **Synthesis citation guardrails (`citation_validator.py`):** Verifies that every factual sentence maps to an existing evidence ID in the Evidence Ledger, every ID resolves to a trusted URL, and zero orphaned IDs slip through.
- **Action-preparation guardrails (`action_validator.py`):** Verifies five deterministic invariants before the evaluator ever runs:
  1. Every action cites valid `evidence_id`s present in the published source's `evidence_refs`.
  2. Every targeted M365 contact email, Microsoft Teams channel, and SharePoint library actually exists in that persona's workspace.
  3. Every proposed calendar invite lands on a **conflict-free weekday business-hours slot** validated against existing busy events.
  4. **Zero meta-demo or placeholder words** (`hypothetical`, `simulated`, `fictional`, `pretend`, `demo placeholder`, `fake company`) leak into titles or deliverables.
  5. Every structured payload meets completeness bounds (slide counts, document sections, body lengths, or non-empty `no_action_rationale` when `relevant=false`).

Any Stage 1 failure bounces straight back to the workflow inside the inner repair budget without burning a decision-model call. Code enforces the safety floor; the independent evaluator judges nuance above that floor.

### Pillar 3: Durable Atomic Stocks + HITL Staging-to-Commit Boundary

Chaining six agents inside one long in-memory conversation means a single timeout can drop everything on the floor. Instead, decoupled workflows communicate strictly through **durable, bounded storage stocks**:

- **Atomic optimistic concurrency:** Shared state writes use compare-and-swap (ETag / version checks) with bounded retries so concurrent runs can never lose each other's updates.
- **Isolated staging vs. authoritative stocks:** Unvetted candidate domains wait in a staging queue separate from the verified Evidence Ledger.
- **HITL-by-design draft-to-commit separation:** Prepared action bundles and materialized binary artifacts (`.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`, SharePoint `.html`) persist strictly in an **`Awaiting Approval`** draft stock. **Only an explicit human approval call** commits an item into downstream workspace state (Outlook Mail, Teams Chat, Outlook Calendar, SharePoint). Inline human edits atomically regenerate the underlying binary artifact before commit — enforcing *Verify Before Approve* and *"Agents Prepare. People Decide."*
- **Explicit retention bounds:** Every stock carries a hard upper bound (active rules `<= 20`/agent, retained podcast episodes `<= 4`, workflow traces `<= 200`, notifications `<= 100`) so storage and prompt context stay predictable over months.

### Pillar 4: Independent Pre-Publication Evaluation (Maker-Checker / Evaluator-Optimizer)

Once Stage 1 code guardrails pass, **Stage 2** hands the draft to a separate, non-generative **decision model** (`Microsoft-Decision-1.1`) grading binary yes/no criteria:

- Structural format and configured output language.
- Genuine alignment with stated Owner Goals (and, for prepared actions, the specific persona's mandate, products/policies, and workspace context — including honoring legitimate `relevant=false` declines so agents never invent busywork).
- Strict compliance with both core instructions and live owner-steered addendums.
- Explicit draft/human-in-control framing on prepared actions, plus domain structural checks (such as clear spoken segues in podcast scripts).

Separating the **maker** (reasoning/authoring model) from the **checker** (independent decision model) eliminates self-grading bias and yields auditable pass/fail ledgers.

### Pillar 5: Three Nested Feedback Loops Across Minutes, Weeks, and Human Steering

This is what turns single-run safety into **long-running resilience** across all six workflows (discovery, vetting, synthesis, audio, action preparation, and steering):

1. **Loop 1 — Inner Repair (Seconds to Minutes, inside the envelope):** When deterministic code guardrails or the independent evaluator reject a draft, exact failure notes return to the scoped workflow for targeted repair up to a hard ceiling of **4 evaluation cycles** (`max_revisions=3`). If cycle 4 still fails, the workflow **fails closed** — nothing unverified is published or staged — and the item enters exponential backoff (`15m -> 60m -> 240m`) toward 3-strike quarantine.
2. **Loop 2 — Cross-Run Eval-Trend Self-Adaptation (Days to Weeks):** Every evaluated run records normalized critique themes into a bounded **20-run sliding window** per agent (at most one vote per theme per run so a 4-retry run cannot skew counts). When the same theme recurs in **11 or more of the last 20 runs** — outside a **10-run anti-oscillation cooldown** — a reasoning model synthesizes one surgical live rule, validates it against Owner Goals and conflict guards, caps active rules at **20 per agent**, records provenance, and alerts the owner with a **one-click Acknowledge / Revert** control.
3. **Loop 3 — Single-Turn Human Owner Steering (Ongoing, Event-Driven):** Background intelligence loops run Human-on-the-Loop while prepared actions pause Human-in-the-Loop for approval. Across *both*, any owner can submit **one plain-English steering note** on any article, trusted site, podcast, or prepared action. The feedback workflow validates non-redundancy, non-conflict, and goal alignment, persists an auditable live addendum, and replies in one paragraph describing what will change on future runs.

---

## Real Trade-Offs (Nothing in Architecture Is Free)

Honest trade-offs make it obvious where Bounded Autonomy fits best:

- **Latency over raw speed:** Two-stage code + decision evaluation and up to four repair cycles mean an active synthesis or action-drafting run takes 30 seconds to a few minutes. You trade raw speed for provenance and zero-embarrassment quality.
- **Steady single-unit cadence over bursts:** Processing `<= 1` unit per tick keeps leases short and bills predictable, so a sudden spike of fifty items drains calmly across ticks rather than flooding models in parallel.
- **Explicit HITL pause over silent auto-send:** Pausing prepared actions in `Awaiting Approval` adds a human click before an email sends or a meeting books — a deliberate governance feature for high-trust enterprise processes.
- **Upfront control design:** Authoring crisp binary rubrics, deterministic validators, stock schemas, and quarantine alerts takes more upfront design than wiring an unconstrained prompt loop, and pays back every week you avoid silent drift in production.

---

## When to Use Bounded Autonomy (and When to Keep It Simple)

**Reach for Bounded Autonomy when:**

- Persistent agents run **unattended on schedules or event streams** across weeks and months.
- Bad outputs or premature actions carry **real commercial, legal, reputational, or compliance risk**.
- Work separates cleanly into **distinct trust zones** (external web discovery vs. strictly offline synthesis & action preparation vs. human-approved workspace commits).
- Business owners need to **steer behavior over time** without opening engineering pull requests.

**Stick with a simpler pattern when:**

- A human is driving every turn interactively in a scratchpad chat.
- Plain deterministic code already solves the task faster and cheaper than an LLM.
- Mistakes are disposable and carry zero downstream state mutation.

---

## Next Step

These five pillars are completely vendor-neutral. To see every pillar wired into **6 dual-protocol Microsoft Foundry Hosted Agents**, **5 Foundry Routines**, deterministic Python validators, offline artifact generators, atomic Azure Blob Storage stocks, and a zero-Public-IP Private Link topology, continue to **[Implementation Pattern: Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md)**.
