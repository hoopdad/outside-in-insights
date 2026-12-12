# Technical Pattern: Bounded Autonomy

> **Audience:** Technical Architects, Product Managers, and Technical Executives  
> **Layer:** Technical Pattern (vendor-neutral control architecture; see the [Pattern Guide](PATTERNS.md) for how this enables [Outside-in Insights](PATTERN_OUTSIDE_IN_INSIGHTS.md) and maps onto [Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md))

Giving an AI agent a recurring job is easy in a Tuesday afternoon demo. Keeping that same agent reliable on a Sunday morning three months later, without runaway token bills or silent quality decay, is a completely different engineering challenge.

**Bounded Autonomy** is the technical pattern we use to run long-running multi-step work safely while the runtime harness enforces cost limits and state integrity. You don't rely on wishful prompting to keep things safe.

![Bounded Autonomy Technical Pattern showing the Hard Runtime Envelope containing Scoped Workflow, Code Guardrails, Independent Evaluator, Durable Stocks, Inner Repair Loop, Trend Adaptation Loop, and Human-on-the-Loop Steering](assets/pattern-bounded-autonomy-ignite.png)

*Notice the main architectural move in the diagram above. Safety floors live in the dashed Hard Runtime Envelope and deterministic Code Guardrails, quality judgment belongs to an independent decision model, state persists in atomic Durable Stocks, and adaptation runs across three nested feedback loops.*

---

## Where the Name Comes From (and What We Added)

You don't have to guess what to call this pattern anymore. **Microsoft explicitly names it in its `microsoft/agenticai-design-patterns` preview catalog:**

- **Bounded Autonomy: Budgets, Action Envelopes and Escalation** - built on a crisp principle you can tape to any architecture whiteboard: *"Autonomy is a server-side grant, not a model behavior."* Tool allowlists, data boundaries, attempt/time/cost budgets, and fail-closed escalation belong in deterministic runtime code.
- Three companion patterns in the same Microsoft catalog back up the boundaries we use here: **Governed Context-Aware Agent Harness**, **Verify Before Approve (Deterministic Verification Ahead of Human Approval)**, and **Evidence Ledger and Run Certificate**.
- **Microsoft Azure Architecture Center** names the inner review interaction **Maker-Checker**, while **Microsoft Learn Durable Agents** defines **Evaluator-Optimizer** and long-running **Agent Loops**.

Outside Microsoft, other major guides name individual pieces of the same pattern:

- **Anthropic** (*Building Effective Agents*): **Evaluator-Optimizer** workflows paired with explicit stopping conditions and ground truth from the environment.
- **Google Cloud Architecture Center**: **Loop / Iterative Refinement** and **Review and Critique (Generator-Critic)**.
- **AWS Prescriptive Guidance**: **Evaluator (Reflect-Refine Loop)** framed as an event-driven feedback control loop.
- **LangChain**: **Ambient Agents** - background agents where staying quiet when nothing needs attention is a feature, and human input arrives asynchronously.
- **Systems Engineering & Operations**: **Human-on-the-Loop (HOTL)** oversight and Donella Meadows's **Stocks, Flows, and Feedback Loops**.

Here's the gap we ran into when designing for months of unattended execution. Most published references stop at a *single request* or a *single retry loop*. When your agents run every day across decoupled roles, single-turn guardrails aren't enough. What we describe below is **Bounded Autonomy for long-running agentic work**, combining Microsoft's server-side action envelope with durable stocks, independent evaluation, and **three nested feedback loops** across minutes, weeks, and owner steering.

---

## The Technical Problem It Solves

When you move from interactive chatbots to unattended background agents, you'll almost certainly run into six failure modes:

1. **Prompt-and-pray safety.** Telling a model "only use trusted sites and cite every claim" might work 92% of the time. In a system running hundreds of times a month, 92% will produce a trust incident.
2. **Runaway loops and surprise bills.** Without hard step ceilings, work-unit caps, and quiet idle exits, a stubborn draft can burn tokens in a tight loop while nobody is watching.
3. **Concurrency collisions (Accidental Adversaries).** A scheduled run takes 90 seconds, the next tick fires while the first is still saving shared state, and two runs can overwrite each other's updates.
4. **Poison-pill backlog jams.** One bad item fails evaluation every run, sits at the front of the queue forever, and blocks every healthy item behind it.
5. **Same-model blind spots.** Asking the same generative model that wrote a draft to grade its own work will often produce polite rubber-stamping instead of real quality control.
6. **Fixes that fail - and drift from free self-editing.** When an evaluator catches the same mistake run after run, inner retries waste tokens patching symptoms. If you swing to the other extreme and let agents freely rewrite their own prompts, you'll get rule bloat and slow drift away from your goals.

---

## The Solution Pattern: Five Structural Pillars

Follow the diagram from the outside in. Each pillar neutralizes one of those failure modes so you can run complex workflows calmly.

### Pillar 1: Hard Runtime Envelopes (Server-Side Grants)

Look at the dashed outer frame and the five constraint pills at the top of the diagram. Every workflow runs inside a hard runtime envelope enforced by code and infrastructure before a model ever gets a turn:

- **Tool and network isolation:** Each workflow only gets the tools its job needs. Your discovery workflow can reach an allowlisted search tool, while your synthesis workflow has zero network tools and literally can't touch the internet even if prompted to try.
- **Single-unit cadence (`1` work unit per run):** Every scheduled tick handles at most **one** due unit of work. That keeps runtimes predictable, blast radius small, and token cost steady.
- **Single-flight leases:** Before touching a stock, a workflow grabs a time-bounded distributed lease. If an earlier run is still active, the new tick sees the active lease and exits cleanly.
- **Zero-token idle no-ops:** When nothing is due (cooldowns active or queues empty), plain code exits immediately with **zero LLM or evaluator calls**. Silence is healthy.
- **FIFO processing with backoff and 3-strike quarantine:** Pending work drains oldest-first. Items that keep failing wait through exponential backoff and move into **quarantine after 3 failed runs** with an owner alert so one poison pill won't jam the queue.

### Pillar 2: Deterministic Code Guardrails Ahead of Models

Look at Step 2 inside the envelope (**Code Guardrails - Deterministic checks first**). You shouldn't spend an LLM call or trust probabilistic judgment on a rule that plain code can check with 100% certainty:

- Claim-level citation completeness (every factual sentence maps to a real evidence ID, every ID resolves to a trusted URL, and zero orphaned IDs slip through).
- Strict domain allowlist checks and native citation matching (code drops uncited or non-trusted claims before they reach storage).
- Mechanical verbatim overlap floors (such as n-gram shingle checks) and hard numeric caps on trust depth and retention sizes.

If code flags a violation, the draft bounces straight back to the workflow inside the inner repair budget without spending an evaluator call. Code enforces your safety floor, and models handle nuance above that floor.

### Pillar 3: Durable Stocks Between Decoupled Workflows

Look at Step 4 (**Durable Stocks - Atomic state & ledger**). Chaining five agents in one long in-memory conversation means a single timeout can drop everything on the floor. Instead, we pass work strictly through **durable, bounded storage stocks**:

- **Atomic optimistic concurrency:** Every shared state write uses compare-and-swap (ETag / version check) with bounded retries so concurrent runs can't drop each other's updates.
- **Isolated staging vs. authoritative ledgers:** Unvetted candidate sites wait in a separate staging stock, isolated from the verified Evidence Ledger that feeds synthesis.
- **Explicit retention caps:** Every stock has a hard upper bound (active rules, retained audio episodes, workflow traces, notifications) so state won't quietly grow into a cost or latency problem.

### Pillar 4: Independent Pre-Publication Evaluation (Maker-Checker / Evaluator-Optimizer)

Look at Step 3 (**Independent Evaluator - Separate decision model**). Once a draft passes code guardrails, a separate, non-generative **decision model** grades it against binary yes/no criteria:

- Does the output match your required format and language?
- Does it connect clearly to your stated Owner Goals?
- Did it follow both core instructions and live owner-steered addendums?
- Does it pass domain structural checks (like clear spoken transitions between stories in an audio script)?

Splitting the **maker** (reasoning/authoring model) from the **checker** (decision model) cuts out self-grading bias and keeps rubric checks fast and auditable.

### Pillar 5: Three Nested Feedback Loops + Human-on-the-Loop Steering

This is what turns single-run safety into **long-running resilience**. Look at the three return paths below the main pipeline, each working on its own timescale:

1. **Loop 1 - Inner Repair (Seconds to Minutes, inside the envelope):** When code guardrails or the independent evaluator reject a draft, exact failure notes go back to the scoped workflow for targeted repair. A hard ceiling (**maximum 4 evaluation cycles**) guarantees termination. If cycle 4 still fails, the run **fails closed** (nothing unverified gets published) and the item enters backoff and quarantine.
2. **Loop 2 - Cross-Run Trend Adaptation (Days to Weeks, lavender rail):** Every evaluated run logs normalized critique themes into a bounded **20-run sliding window** (at most one vote per theme per run so a 4-retry run can't skew the count). When the exact same theme recurs in **11 or more of the last 20 runs** - outside a **10-run anti-oscillation cooldown** - a reasoning model drafts one surgical live rule, checks it against Owner Goals and conflict guards, caps active rules at **20 per agent**, saves provenance, and notifies the owner with a **one-click Revert** control.
3. **Loop 3 - Human-on-the-Loop Steering (Ongoing, blue rail):** You don't sit in the hot path approving every draft (which would kill autonomy), and you don't lose control either. Whenever you want to adjust tone, sourcing, or coverage, you submit **single-turn guidance**. A feedback workflow routes your note to the right agent, checks for conflicts or goal drift, saves an auditable addendum, and replies in one plain paragraph explaining what will change.

---

## Real Trade-Offs (Nothing in Architecture Is Free)

Being honest about what Bounded Autonomy trades away will help you apply it to the right problems:

- **Latency over raw speed:** Code checks, independent evaluation, and up to four repair cycles mean an active drafting run can take 30 seconds to several minutes. You trade raw speed for provenance and accuracy.
- **Steady single-unit cadence over bursts:** Handling one work unit per tick keeps leases short and runs predictable, so a sudden backlog of fifty items will drain steadily across ticks.
- **Upfront governance design:** Writing crisp binary rubrics, stock schemas, and quarantine alerts takes more thought up front than wiring a quick prompt loop. That work pays back every week you don't spend chasing silent drift in production.

---

## When to Use Bounded Autonomy (and When to Keep It Simple)

**You can reach for this pattern when:**

- Your agents will run **unattended on a schedule or event stream** across weeks or months.
- Bad outputs carry **real business, compliance, or downstream risk** (a fabricated claim or ungrounded action will hurt trust).
- Your work splits cleanly into **distinct trust zones** (such as external collection vs. offline synthesis, or read-only analysis vs. state-changing action).
- Business owners will need to **steer behavior over time** without opening pull requests.

**You might stick with a simpler pattern when:**

- A human sits directly in the loop checking every response live (an interactive copilot).
- Plain deterministic code can already solve the task faster and cheaper than an LLM.
- Failures are cheap and stateless (one-off brainstorming or scratchpad drafts).

---

## Next Step

These five pillars are vendor-neutral, so you can build them on any cloud platform you use. To see every pillar wired into real Microsoft Foundry models and Private Link boundaries, continue to **[Implementation Pattern: Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md)**.
