# Outside-in Insights - Systems Thinking Design Philosophy

![Outside-in Insights: Autonomous Loops, Stocks & Flows on Microsoft Azure and Microsoft Foundry](assets/outside-in-insights-systems-thinking-ignite.png)

*Regeneration prompt: [`docs/assets/outside-in-insights-systems-thinking-ignite.prompt.md`](assets/outside-in-insights-systems-thinking-ignite.prompt.md).*

## Designing Agents That Can Keep Running

This document explains how Outside-in Insights uses systems thinking to keep a set of agents running, learning from feedback, and working toward the owner's goals. We'll look at the queues, schedules, and feedback loops behind the implementation, including what happens when work fails or there is nothing to do.

A chain of agents can work well in a demonstration. Leave it running, though, and you have some familiar engineering questions. What happens if discovery produces work faster than the researcher can process it? Does a failed item get another attempt forever? Can two runs overwrite the same queue? A better model alone doesn't answer those questions.

Donella Meadows' *Thinking in Systems* gives us a useful way to reason about this. A stock is accumulated work or state, such as a queue of crawled articles. A flow adds to or drains that stock. Feedback changes the behavior that controls the flow. Outside-in Insights applies those ideas using Microsoft Azure, Microsoft Foundry, Foundry IQ, and Web IQ.

There are four choices to notice in the design:

1. **Move a small amount of work at a time.** Frequent triggers process one eligible item, and a run with nothing to do finishes successfully.
2. **Store work between agents.** Azure Blob Storage separates producers from consumers, preserves their handoffs, and gives us explicit capacity and retention controls.
3. **Correct errors at different timescales.** Evaluation can revise a draft immediately, recurring feedback can refine instructions across runs, and the owner can steer the goals over time.
4. **Limit capabilities in the implementation.** Tools, network access, identity, and storage controls enforce boundaries alongside the agents' instructions.

---

## The Three Nested Feedback Loops

An incorrect draft, a recurring instruction problem, and a change in the owner's priorities need different responses. We use three nested loops so that each can act at a useful pace.

### 1. Evaluate and Revise Each Draft

Each workflow pairs its agent (News Scout, Trusted Site Scout, Research Author, Podcast Producer, or Feedback Provider) with `EvalAgent` in a cyclic Microsoft Agent Framework `WorkflowBuilder` graph. The evaluator uses `Microsoft-Decision-1.1` through the SystemOne API, separately from the model producing the draft.

The agent writes its draft to Azure Blob Storage and passes a lightweight reference to the evaluator. The evaluator reads the draft, Owner Goals, and active instruction addendums, then checks four yes/no criteria: Format, Goal Alignment, Language, and Instruction Compliance. The last criterion includes workflow-specific requirements, such as clear transitions between podcast stories.

A failed draft returns to the agent with critique, up to a hard cap of 4 cycles. Artifacts that don't pass evaluation aren't published to downstream stocks. A separate decision model avoids asking the authoring model to grade its own work, though agreement with an evaluator is not proof of correctness.

### 2. Use Recurring Feedback to Refine Instructions

What if evaluation keeps correcting the same mistake? Retrying can fix today's draft while leaving tomorrow's agent with exactly the same instructions. That's a useful example of *Fixes that Fail*: the immediate correction leaves the recurring cause in place.

Each completed evaluated workflow run records its outcome in `eval_trends/{agent}.json`. Failed criteria and normalized feedback themes are collected across attempts, but a run contributes at most one vote per theme. Four retries aren't four independent pieces of evidence.

The adaptive loop looks across a configurable 20-run sliding window. If a theme appears in 11 or more runs and is outside its 10-run cooldown, `gpt-6.2-sol` reviews the critique alongside Owner Goals, base instructions, and active addendums. It proposes a concise instruction change, or a replacement for an outdated rule.

Before saving the change, deterministic checks screen for goal deviation, contradictions, and redundancy. These checks constrain adaptation; they don't establish that a generated rule will improve future work. The cooldown also gives a change time to take effect before another is applied.

An accepted `AddendumRule` records `source="eval_trend"`, the theme, the `11/20` count, and the rationale. A durable User Notification shows the exact change, with **Acknowledge** and **Revert Rule** actions. You can inspect what changed and undo it without editing a prompt file.

### 3. Let the Owner Steer the System

The owner defines Owner Goals and can submit single-turn feedback on a Research Brief, Trusted Site, or Podcast Episode, or send general guidance. Feedback Provider routes that guidance to the relevant agents, checks for goal deviations and conflicting or redundant rules, and writes accepted rules into the bounded Owner Goals & Live Addendums stock.

It also returns a short assessment of the expected effect. That gives you something to compare with later outcomes, rather than just confirmation that your feedback was stored. The owner retains authority over core goals, site trust toggles, pause acknowledgements, quarantined item requeues, and reverting instruction refinements.

---

## Frequent Triggers, Small Units of Work

Discovery and research run once per minute, processing at most one eligible item per run. Smaller runs limit the work affected by a failure and let the pipeline make progress throughout the day. Notice the difference between the trigger schedule and the cooldowns in the table; waking up every minute doesn't mean crawling the same site every minute.

| Workflow | Schedule (UTC) | Unit of Work (Max 1 / Run) | Idle Behavior | Anti-Oscillation & Fairness Control |
| --- | --- | --- | --- | --- |
| **News Scout** | `* * * * *` (every minute) | At most **1 eligible trusted site** & **1 new item** | Clean `succeeded` no-op (zero LLM/Eval calls) | Single-flight storage lease + per-site cooldown (default 60 min) + oldest-polled-first round-robin + 3-day unreachable auto-pause |
| **Trusted Site Scout** | `* * * * *` (every minute) | At most **1 eligible candidate domain** | Clean `succeeded` no-op (zero LLM/Eval calls) | Single-flight storage lease + durable candidate inspection cooldown (default 24 hr) + trust depth/parent cap |
| **Research Author** | `* * * * *` (every minute) | At most **1 unprocessed item / brief** | Clean `succeeded` no-op (zero LLM/Eval calls) | Single-flight storage lease + **FIFO oldest-first** selection + exponential retry backoff + quarantine after 3 failed runs |
| **Podcast Producer** | `0 8 * * 0` (Sundays 08:00) | Drains up to **7-Story Stock** one story at a time | Clean `succeeded` no-op if stock empty | Bounded 7-story buffer + mandatory inter-story transitions + 4-episode retention + orphaned segment cleanup |
| **Feedback Provider** | Event-driven (UI submit) | 1 owner single-turn feedback message | N/A (on-demand) | Conflict, redundancy, and goal-drift checks before mutating live addendums |

When no work is due, a run finishes successfully without calling the LLM or evaluator. An empty queue doesn't need a pep talk from a reasoning model. The scheduled job still has execution overhead, but idle runs avoid model-call costs.

Distributed storage leases (`leases/{workflow}.json`) prevent overlapping workflow executions when an item takes longer than 60 seconds. The podcast has a different cadence because it assembles a weekly episode, draining up to seven stories one at a time.

---

## Store the Work and Bound Its Growth

Storage-backed handoffs let discovery continue independently of research and podcast production. Shared updates use optimistic ETag writes in Azure Blob Storage and atomic locked writes locally, so concurrent changes don't silently overwrite one another.

The table below shows what enters each stock and how it leaves. Compare the crawl queue with the podcast stock; they serve different consumers and have different capacity rules. Capacity limits and pruning policies keep stored work manageable, while FIFO selection and quarantine help preserve progress through the research backlog.

| Stock (Azure Blob Storage) | Inflow | Outflow / Retention Bound | Systems Purpose |
| --- | --- | --- | --- |
| **Owner Goals & Live Addendums** | Owner edits, Feedback Provider, Eval Trend Loop | Capped at **20 active rules per agent** (oldest superseded retired cleanly) | Governs every agent dynamically without rule bloat or *Policy Resistance* |
| **Trusted & Suggested Sites** | Seeded domains, Site Scout vetting, bounded parent-link promotion | Per-parent cap (**10**) + max trust propagation depth (**1**) + acknowledged pause state | Prevents runaway reinforcing loops in auto-trust expansion |
| **Crawled Content Stock** | News Scout (`Web IQ` over Private Link) | FIFO drain by Research Author; quarantined after 3 failures; capped at **500** items (pruning processed/quarantined first) | Decouples online discovery from offline synthesis without starving older items |
| **Research Briefs (`Foundry IQ`)** | Research Author (offline-only) | Indexed in **`Foundry IQ`** (`outside-in-research-kb`); top stories flow into 7-Story Stock | Builds cumulative cross-referenced institutional memory without touching the Internet |
| **7-Story Stock & Podcast Episodes** | Daily Top Story inflow from Research Author | Capped at **7 stories** (deduplicated FIFO drain); **4 episodes** retained; orphaned segments pruned | Classic bounded buffer preventing audio sprawl and duplicate coverage |
| **Eval Trend Stock** | Every evaluated workflow run | Sliding window of **20 runs** (retained up to 50) + per-theme cooldown records | Powers evidence-based autonomous instruction tuning |
| **User Notifications & Workflow Leases** | Eval-trend updates, quarantine alerts, unreachable sites, active runs | Capped at **100** notifications (acknowledge / revert); TTL-bounded single-flight leases | Closes Meadows Leverage Point #6 (*Structure of Information Flows*) and prevents race conditions |

### Where the Platform Responsibilities Sit

- **Microsoft Foundry** hosts `gpt-6.2-sol` for synthesis and instruction refinement, `Microsoft-Decision-1.1` for evaluation, and `text-embedding-3-large` for semantic grounding. Foundry Speech Neural HD / MAI-Voice-2.1 provides the rotating US -> UK -> AUS podcast hosts. Access uses Microsoft Entra ID Managed Identity, with no API keys.
- **Foundry IQ (Azure AI Search)** provides the `azureBlob` Knowledge Source and `outside-in-research-kb` Knowledge Base to Research Author. Here, offline means researching stored content without Internet access; the agent still calls Azure services.
- **Web IQ (Microsoft Grounding over Private Link)** provides trusted-domain discovery through `outside-in-web-kb` to News Scout and Trusted Site Scout. The scouts can discover web content without direct Internet egress from Azure Container Apps.
- **Azure Container Apps and scheduled Jobs** run the internal-only `outside-in-web`, `outside-in-api`, and scheduled workflows with no public IPs. The web app requires built-in Entra ID authentication. Blob Storage, Key Vault, and Private Link support persistence and private service access.

---

## What Each Agent Is Responsible For

- **News Scout** polls at most one due trusted site per minute through Web IQ and captures at most one new item. Cooldowns and oldest-polled-first round-robin selection spread the work across sites. Visited URLs are deduplicated and bounded at 200 per site. After three consecutive unreachable days, the site is paused and the owner is notified.
- **Trusted Site Scout** evaluates at most one eligible candidate domain per minute, with a durable 24-hour inspection cooldown. It checks strict `.gov` suffixes and Fortune 500 TLS certificate organizations against `.gov` filings. Linked-site approvals are limited to trust depth `<= 1` and at most 10 promotions per parent, so one trusted source can't expand the trusted set indefinitely.
- **Research Author** uses only Storage and Foundry IQ tools, with no Web IQ or HTTP client access. It processes at most one unprocessed item per minute in FIFO order and produces attributed briefs across `2 Sentences`, `2 Paragraphs`, `2 Pages`, and `References`. Breadth of Impact and Novelty scores nominate daily Top Stories. Exponential backoff and quarantine after three failed runs keep a repeatedly failing item from holding up the queue.
- **Podcast Producer** drains the seven-story stock one story at a time on Sundays, rotates Foundry Speech HD voices (`US -> UK -> AUS`), and retains the four most recent streamable episodes. Scripts include explicit transitions between consecutive stories, with acoustic pauses and evaluation checks so listeners can follow the change of subject.
- **Evaluator (`Decision-1.1`)** makes independent, non-generative decisions on Format, Goal Alignment, Language, and compliance with core instructions and live addendums. It gates publication across up to four cycles and feeds evaluated run outcomes into the Eval Trend Stock.
- **Feedback Provider** routes single-turn owner guidance, checks addendums for redundancy, conflicts, and goal drift, and explains the expected effect of accepted changes.

---

## Failure Patterns and Their Fixes

Systems thinking is useful here because it connects a local failure to the behavior that keeps producing it. The audit identified the following failure patterns and implementation changes across the agents, storage, API, UI, and Terraform jobs. Read the middle column first; the systems terminology is a way to explain the problem, not a prerequisite for recognizing it.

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

These controls address specific failure modes; they aren't evidence that the system can run indefinitely without attention. You can use `/api/status` and the Goals & Workflows drawer to inspect backlog age, stock levels, quarantine counts, and evaluation pass rates. Compare those signals with instruction-change notifications to see whether adaptation is helping. If the backlog keeps growing, that's a reason to inspect arrival and processing rates before adding another retry.

---

## Further Reading

- [**Architecture & Networking Design**](ARCHITECTURE.md) - Private Link topology, ADR-001 (Internal ACA), Entra ID Built-in Auth, and the RBAC matrix.
- [**Quickstart Guide**](../QUICKSTART.md) - The 2-minute local quickstart, local CI/CD (`scripts/Invoke-LocalCI.ps1`), and private Azure lab deployment.
- [**Repository Overview**](../README.md) - The agent catalog, Botanical Folio web views, and live deployment screenshots.
