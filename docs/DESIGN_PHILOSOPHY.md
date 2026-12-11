# Outside-in Insights — Systems Thinking Design Philosophy

![Outside-in Insights: Autonomous Loops, Stocks & Flows on Microsoft Azure and Microsoft Foundry](assets/outside-in-insights-systems-thinking-ignite.png)

*Regeneration prompt: [`docs/assets/outside-in-insights-systems-thinking-ignite.prompt.md`](assets/outside-in-insights-systems-thinking-ignite.prompt.md).*

## Why Loops, Stocks, and Flows Are Core to Autonomy

Most multi-agent demos fail when moved from a laptop script into long-running production. They fail not because the underlying foundation model is weak, but because they are engineered as **linear chains** rather than **living systems**. Without explicit stocks, bounded flows, and multi-timescale balancing loops, autonomous agents inevitably degrade: queues bloat or starve, repeated evaluation failures burn compute without learning, prompt addendums drift away from owner intent, and overlapping triggers corrupt shared state.

**Outside-in Insights** is designed from first principles around **Systems Thinking** (grounded in Donella Meadows' *Thinking in Systems*). Every autonomous behavior in this architecture is governed by four structural primitives built natively on **Microsoft Azure**, **Microsoft Foundry**, **Foundry IQ**, and **Web IQ**:

1. **Triggers & Continuous Single-Item Flow** — Short, predictable cadences that move one bounded unit of work at a time and treat idle ticks as healthy equilibrium rather than errors.
2. **Explicit, Bounded Stocks** — Durable reservoirs in Azure Blob Storage that decouple producers from consumers, absorb arrival variability, enforce capacity limits, and preserve auditability.
3. **Nested Balancing Feedback Loops** — Fast per-run quality gating, medium-horizon autonomous instruction refinement from recurring evaluation trends, and slow human-in-the-loop governance.
4. **Structural Boundaries Over Prompt Policing** — Capability isolation enforced at the tool, network, identity, and storage layers so agents cannot violate core invariants even under adversarial or noisy inputs.

---

## The Three Nested Feedback Loops

Sustainable autonomy requires matching each feedback loop's speed to the kind of error it corrects.

### 1. Inner Quality Loop — Per-Run Evaluation & Bounded Revision

- **Participants:** Any workflow agent (`News Scout`, `Site Scout`, `Research Author`, `Podcast Producer`, `Feedback Provider`) paired with an independent **`Decision-1.1 Eval`** (`Microsoft-Decision-1.1` via SystemOne API) inside a real cyclic **Microsoft Agent Framework (`WorkflowBuilder`)** graph.
- **Mechanism:** The primary agent writes a draft artifact to Azure Blob Storage and passes a lightweight reference to `EvalAgent`. `EvalAgent` independently reads the draft, Owner Goals, and active live addendums, then evaluates four binary gates: **Format**, **Goal Alignment**, **Language**, and **Instruction Compliance** (including workflow-specific rules such as unmistakable story-to-story transitions in the Weekly Podcast).
- **Balancing Constraint:** Failed drafts loop back with concrete critique up to a hard cap of **4 cycles**. Publishing is **fail-closed**: artifacts that do not pass evaluation are never published to downstream stocks. Using an independent decision model eliminates self-grading bias (*Success to the Successful*).

### 2. Middle Adaptive Loop — Eval Trend Detection (`11 of 20 Runs`) & Live Instruction Refinement

- **The Problem Solved:** Per-run retries fix *one* draft, but if an agent keeps making the same mistake on attempt 1 and forces `Decision-1.1 Eval` to bounce it back week after week, the system is stuck in *Fixes that Fail* — burning tokens without learning.
- **Stock (`Eval Trend Stock`):** Every completed workflow run records a deduplicated run-level outcome into `eval_trends/{agent}.json` (capturing failed criteria and normalized feedback themes across attempts, so retries within one run count as at most one vote).
- **Trigger Threshold & Anti-Oscillation:** Across a configurable **20-run sliding window**, if the same feedback theme occurs in **11 or more runs** (`11/20`, a clear majority trend) and is outside its **10-run cooldown window**, the adaptive loop activates.
- **Reasoning Synthesis & Goal-Drift Guard:** A Microsoft Foundry reasoning model (**`gpt-6.2-sol`**) inspects the recurring critique evidence alongside Owner Goals, base instructions, and active addendums to synthesize a surgical, concise live instruction tweak (or supersede an outdated rule). Before persisting, the candidate tweak passes deterministic **goal-deviation, contradiction, and redundancy guards** so self-adaptation can never erode Owner Goals (*Drifting Goals*).
- **Transparent Information Flow:** Once applied to the agent's live `AddendumRule` stock (tagged with `source="eval_trend"`, theme, `11/20` count, and rationale), the system emits a durable **User Notification** surfacing the exact rule change in the UI with one-click **Acknowledge** and **Revert Rule** actions.

### 3. Outer Governance Loop — Owner Goals & Single-Turn Feedback

- **Feedback Sources:** The human owner defines strategic **Owner Goals** and submits lightweight single-turn feedback on any Research Brief, Trusted Site, Podcast Episode, or ad hoc prompt.
- **Guardrail (`Feedback Provider`):** Routes feedback to the right agent(s), rejects goal deviations, detects conflicts/redundancies against existing rules, and writes vetted rules into the bounded `Owner Goals & Live Addendums` stock — returning a concise assessment of how the change will alter agent outcomes.
- **Human Sovereignty:** Humans retain final authority over core goals, site trust toggles, unreachable-site pause acknowledgements, quarantined item requeues, and reverting any eval-trend instruction refinement.

---

## Triggers & Continuous Single-Item Flow

Rather than giant nightly batch sweeps that risk timeouts, partial failures, and thundering herds, the ingestion and synthesis pipelines run as **steady, low-variance single-item flows**:

| Workflow | Schedule (UTC) | Unit of Work (Max 1 / Run) | Idle Behavior | Anti-Oscillation & Fairness Control |
| --- | --- | --- | --- | --- |
| **News Scout** | `* * * * *` (every minute) | At most **1 eligible trusted site** & **1 new item** | Clean `succeeded` no-op (zero LLM/Eval calls) | Single-flight storage lease + per-site cooldown (default 60 min) + oldest-polled-first round-robin + 3-day unreachable auto-pause |
| **Trusted Site Scout** | `* * * * *` (every minute) | At most **1 eligible candidate domain** | Clean `succeeded` no-op (zero LLM/Eval calls) | Single-flight storage lease + durable candidate inspection cooldown (default 24 hr) + trust depth/parent cap |
| **Research Author** | `* * * * *` (every minute) | At most **1 unprocessed item / brief** | Clean `succeeded` no-op (zero LLM/Eval calls) | Single-flight storage lease + **FIFO oldest-first** selection + exponential retry backoff + quarantine after 3 failed runs |
| **Podcast Producer** | `0 8 * * 0` (Sundays 08:00) | Drains up to **7-Story Stock** one story at a time | Clean `succeeded` no-op if stock empty | Bounded 7-story buffer + mandatory inter-story transitions + 4-episode retention + orphaned segment cleanup |
| **Feedback Provider** | Event-driven (UI submit) | 1 owner single-turn feedback message | N/A (on-demand) | Conflict, redundancy, and goal-drift checks before mutating live addendums |

An idle trigger finding no due sites, no uninspected candidates, or no unprocessed crawl items is **expected steady-state operation — never an error**. Short-circuiting before invoking Foundry LLMs keeps 1-minute responsiveness virtually free during quiet periods, while distributed storage leases (`leases/{workflow}.json`) prevent overlapping executions if an item takes longer than 60 seconds.

---

## Durable Stocks & Platform Boundaries

Every stock in Azure Blob Storage has explicit ownership, concurrency safety (optimistic ETag writes in Azure Blob Storage and atomic locked writes locally), and bounded retention:

| Stock (Azure Blob Storage) | Inflow | Outflow / Retention Bound | Systems Purpose |
| --- | --- | --- | --- |
| **Owner Goals & Live Addendums** | Owner edits, Feedback Provider, Eval Trend Loop | Capped at **20 active rules per agent** (oldest superseded retired cleanly) | Governs every agent dynamically without rule bloat or *Policy Resistance* |
| **Trusted & Suggested Sites** | Seeded domains, Site Scout vetting, bounded parent-link promotion | Per-parent cap (**10**) + max trust propagation depth (**1**) + acknowledged pause state | Prevents runaway reinforcing loops in auto-trust expansion |
| **Crawled Content Stock** | News Scout (`Web IQ` over Private Link) | FIFO drain by Research Author; quarantined after 3 failures; capped at **500** items (pruning processed/quarantined first) | Decouples online discovery from offline synthesis without starving older items |
| **Research Briefs (`Foundry IQ`)** | Research Author (offline-only) | Indexed in **`Foundry IQ`** (`outside-in-research-kb`); top stories flow into 7-Story Stock | Builds cumulative cross-referenced institutional memory without touching the Internet |
| **7-Story Stock & Podcast Episodes** | Daily Top Story inflow from Research Author | Capped at **7 stories** (deduplicated FIFO drain); **4 episodes** retained; orphaned segments pruned | Classic bounded buffer preventing audio sprawl and duplicate coverage |
| **Eval Trend Stock** | Every evaluated workflow run | Sliding window of **20 runs** (retained up to 50) + per-theme cooldown records | Powers evidence-based autonomous instruction tuning |
| **User Notifications & Workflow Leases** | Eval-trend updates, quarantine alerts, unreachable sites, active runs | Capped at **100** notifications (acknowledge / revert); TTL-bounded single-flight leases | Closes Meadows Leverage Point #6 (*Structure of Information Flows*) and prevents race conditions |

### Platform Capabilities on Microsoft Azure & Microsoft Foundry

- **Microsoft Foundry:** Hosts **`gpt-6.2-sol`** (agent synthesis and eval-trend reasoning), **`Microsoft-Decision-1.1`** (independent binary evaluator), **`text-embedding-3-large`** (semantic grounding), and **Foundry Speech Neural HD / MAI-Voice-2.1** (rotating US → UK → AUS hosts) — all accessed via **Microsoft Entra ID Managed Identity** with zero API keys.
- **Foundry IQ (Azure AI Search):** Provides an `azureBlob` Knowledge Source and Knowledge Base (`outside-in-research-kb`) exclusively to the **Research Author**, enforcing a strict offline-only synthesis boundary by construction.
- **Web IQ (Microsoft Grounding over Private Link):** Provides curated trusted-domain discovery exclusively to **News Scout** and **Trusted Site Scout** (`outside-in-web-kb`), eliminating uncontrolled direct Internet egress from Azure Container Apps.
- **Microsoft Azure (ACA, ACA Jobs, Blob Storage, Key Vault, Entra ID, Private Link):** Runs internal-only `outside-in-web` (protected by mandatory ACA Built-in Entra ID authentication), `outside-in-api`, and scheduled ACA Jobs with zero public IPs.

---

## Behavioral Rules That Govern Each Agent

- **News Scout:** Polls at most 1 due trusted site per minute via **Web IQ**, enforces per-site crawl cooldowns and round-robin fairness, deduplicates visited URLs (bounded 200/site), captures at most 1 new item per run, and auto-pauses sites after 3 consecutive unreachable days while notifying the owner.
- **Trusted Site Scout:** Evaluates at most 1 uninspected candidate domain per minute with durable 24-hour inspection cooldowns, verifies `.gov` strict suffixes and Fortune 500 TLS ↔ `.gov` filings, and enforces strict trust-propagation depth (`<= 1`) and per-parent caps (`<= 10`) on linked-site approvals.
- **Research Author:** **Strictly offline** (Storage + **Foundry IQ** tools only; zero Web IQ or HTTP client access), drains at most 1 unprocessed item per minute in **FIFO oldest-first** order, produces 4-tab attributed briefs (`2 Sentences`, `2 Paragraphs`, `2 Pages`, `References`), scores Breadth of Impact and Novelty to nominate daily Top Stories, and applies exponential backoff + quarantine after 3 failed runs so poison items never jam the pipeline.
- **Podcast Producer:** Drains the bounded 7-Story Stock one story at a time on Sundays, rotates Foundry Speech HD voices (`US -> UK -> AUS`), scripts **explicit verbal transitions between every consecutive story** (plus clean inter-story acoustic pauses and verified rubric compliance) so listeners unmistakably hear one story conclude and the next begin, and retains the 4 most recent streamable episodes.
- **Evaluator (`Decision-1.1`):** Independent non-generative decision gate enforcing Format, Goal Alignment, Language, and core + live addendum compliance across up to 4 bounded cycles, feeding every outcome into the Eval Trend Stock.
- **Feedback Provider:** Single-turn human governance interpreter that routes owner guidance, prevents redundant or conflicting addendums, blocks goal drift, and explains expected downstream behavioral impact.

---

## Systems Thinking Audit & Anti-Pattern Remediations

Applying Systems Thinking to our own architecture exposed concrete anti-patterns that we structurally remediated across the agents, storage layer, API, UI, and Terraform jobs:

| Systems Thinking Anti-Pattern | Failure Mode Found in Audit | Structural Remediation Implemented |
| --- | --- | --- |
| **Accidental Adversaries (Concurrent State Drift)** | Multi-step read-modify-write updates on sites, addendums, and podcast stock could overwrite each other under parallel requests or overlapping jobs. | Added atomic `update_json` (ETag `IfNotModified` retry in Azure Blob Storage, reentrant lock + atomic replace locally) and durable single-flight workflow leases (`leases/{workflow}.json`). |
| **Runaway Reinforcing Loop (Unbounded Trust Propagation)** | Enabling *Trust linked sites* could promote arbitrary outbound domains without caps or propagation depth limits. | Added `trust_depth` tracking, `max_trust_propagation_depth = 1`, `max_linked_sites_per_parent = 10`, and URL validation guardrails on parent-link promotion. |
| **Poison-Pill Loop & Backlog Starvation** | Research Author re-attempted failed items forever without backoff/quarantine and favored newest batches, risking infinite starvation of older backlog items. | Switched to **FIFO oldest-first** selection, added `processing_attempts` + exponential `next_retry_at` backoff + automatic `quarantined` dead-lettering after 3 failures + owner `quarantine_alert` notification & requeue API. |
| **Fixes that Fail (Unlearned Eval Failures)** | Per-run Eval retries fixed individual drafts, but recurring defects across runs never improved the agent's live instructions. | Implemented the **Eval Trend Loop (`11/20` sliding window -> Foundry reasoning LLM -> validated live `AddendumRule` + User Notification + 10-run cooldown)** across all workflows. |
| **Tragedy of the Commons & Trigger Oscillation** | Moving to 1-minute triggers without cooldowns or single-item caps would hammer the same websites every 60 seconds and stack ACA job retries. | Enforced max 1 item/run, per-site & per-candidate cooldowns, fair round-robin scheduling, clean non-error idle short-circuiting, and `replica_retry_limit = 0` on 1-minute ACA Jobs. |
| **Limits to Growth & Rule Bloat (*Policy Resistance*)** | Workflow runs, crawl items, addendums, notifications, and orphaned podcast segments could accumulate without bounds. | Enforced explicit retention bounds (20 active addendums/agent with clean retirement, 200 workflow runs, 500 crawl items preserving unprocessed backlog, 100 notifications, orphaned segment cleanup). |
| **Unclosed Human Feedback Loop (Alert Fatigue)** | Clicking *Keep Paused* on a 3-day unreachable site left the alert permanently active in banners and counts. | Added durable `alert_acknowledged` state so owner decisions cleanly close the alert loop unless a fresh failure occurs after resume. |
| **Broken Information Flows (Meadows Leverage Point #6)** | Operators lacked visibility into stock levels, backlog age, quarantine counts, eval pass rates, and autonomous instruction changes. | Exposed `system_health` telemetry via `/api/status`, dedicated `/api/notifications` with acknowledge & revert endpoints, live UI evolution banners, and Systems Health indicators in the Goals & Workflows drawer. |

---

## Further Reading

- [**Architecture & Networking Design**](ARCHITECTURE.md) — Private Link topology, ADR-001 (Internal ACA), Entra ID Built-in Auth, and RBAC matrix.
- [**Quickstart Guide**](../QUICKSTART.md) — Running locally in 2 minutes, local CI/CD (`scripts/Invoke-LocalCI.ps1`), and private Azure lab deployment.
- [**Repository Overview**](../README.md) — Agent catalog, Botanical Folio web views, and live deployment screenshots.
