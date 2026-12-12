# Outside-in Insights - Systems Thinking Design Philosophy

![Outside-in Insights: Autonomous Loops, Stocks & Flows on Microsoft Azure and Microsoft Foundry](assets/outside-in-insights-systems-thinking-ignite.png)

*Graphic regeneration prompt: [`docs/assets/outside-in-insights-systems-thinking-ignite.prompt.md`](assets/outside-in-insights-systems-thinking-ignite.prompt.md).*

## Designing Agents That Can Keep Running

This document explains how Outside-in Insights uses systems thinking to keep a set of agents running, learning from feedback, and working toward the owner's goals. We'll look at the queues, schedules, and feedback loops behind the implementation, including what happens when work fails or there is nothing to do.

A chain of agents can work well in a demonstration. Leave it running, though, and you have some familiar engineering questions. What happens if discovery produces work faster than the researcher can process it? Does a failed item get another attempt forever? Can two runs overwrite the same queue? A better model alone doesn't answer those questions.

Donella Meadows' *Thinking in Systems* gives us a useful way to reason about this. A stock is accumulated work or state, such as the Evidence Ledger of verified claims or the Development Stock waiting to be drafted. A flow adds to or drains that stock. Feedback changes the behavior that controls the flow. Outside-in Insights applies those ideas using Microsoft Azure, Microsoft Foundry (including Web IQ via Responses API `web_search`), and offline Foundry IQ.

There are four choices to notice in the design:

1. **Move a small amount of work at a time.** Frequent triggers execute one due work unit (one goal facet sweep, one candidate domain, or one offline clustering/drafting pass), and a run with nothing to do finishes successfully.
2. **Store work between agents.** Azure Blob Storage separates online discovery from offline synthesis and weekly selection through explicit stocks (Evidence Ledger, Companion Candidate Queue, Development Stock, and Weekly Podcast Stock), giving us clear provenance, isolation, capacity, and retention controls.
3. **Correct errors at different timescales.** Deterministic code guardrails and `Microsoft-Decision-1.1` evaluation revise a draft immediately, recurring feedback refines instructions across runs, and the owner steers goals over time.
4. **Limit capabilities in the implementation.** Tool bindings, `allowed_domains` filters, network access, identity, and storage controls enforce boundaries alongside the agents' instructions.

---

## The Three Nested Feedback Loops

An incorrect draft, a recurring instruction problem, and a change in the owner's priorities need different responses. We use three nested loops so that each can act at a useful pace.

### 1. Evaluate and Revise Each Draft

Each workflow pairs its agent (News Scout, Trusted Site Scout, Research Author, Podcast Producer, or Feedback Provider) with `EvalAgent` in a cyclic Microsoft Agent Framework `WorkflowBuilder` graph. The evaluator uses `Microsoft-Decision-1.1` through the SystemOne API, separately from the model producing the draft.

The agent writes its draft to Azure Blob Storage and passes a lightweight reference to the evaluator. For Research Author briefs and the Weekly Podcast's closing **"Trends to Watch"** segment, a **deterministic code citation validator** runs first—checking that every factual sentence maps to existing trusted evidence IDs, every evidence ID resolves to a trusted URL, and no orphaned IDs exist. Failures return the draft immediately (counting toward the 4-cycle cap) before the evaluator reads the draft, Owner Goals, and active instruction addendums to check four yes/no criteria: Format, Goal Alignment, Language, and Instruction Compliance (including claim-level grounding and clear transitions between podcast stories).

A failed draft returns to the agent with critique, up to a hard cap of 4 cycles. Artifacts that don't pass deterministic validation and evaluation aren't published to downstream stocks. A separate decision model avoids asking the authoring model to grade its own work, though agreement with an evaluator is not proof of correctness.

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

Discovery, vetting, and offline research trigger every **5 minutes** (`*/5 * * * *` UTC — **Microsoft Foundry Routines'** platform minimum interval) via `scripts/Provision-FoundryRoutines.py`, invoking the dual-protocol Foundry Hosted Agents (`responses` `2.0.0` + `invocations` `2.0.0`) through `invoke_agent_responses_api` in non-blocking **Responses background mode**. Background mode immediately acknowledges the routine dispatch while active workflow runs (30–370 seconds) execute asynchronously, cleanly avoiding Foundry Routines' 30-second downstream HTTP timeout. Each trigger processes at most one eligible work unit per run, bounding agentic search duration and failure blast radius while letting the pipeline make steady progress throughout the day. Notice the difference between the trigger schedule and the cooldowns in the table: waking up every 5 minutes doesn't mean sweeping the same goal facet or re-vetting the same candidate every 5 minutes.

| Workflow | Foundry Routine & Schedule (UTC) | Unit of Work (Max 1 / Run) | Idle Behavior | Anti-Oscillation & Fairness Control |
| --- | --- | --- | --- | --- |
| **News Scout** | `outside-in-news-scout-routine` · `*/5 * * * *` (every 5 min) | At most **1 due owner goal facet** (`goals[]`) swept across all trusted `allowed_domains` (chunked `<= 100`) via Foundry Responses API `web_search` + **1 open companion `web_search`** | Clean `succeeded` no-op (zero LLM/Eval/`web_search` calls) | Single-flight storage lease + **24-hour per-facet cooldown** + URL & claim-hash ledger deduplication + deterministic `url_citation` & trusted-domain code guardrails + `tool_usage.web_search.num_requests` tracking |
| **Trusted Site Scout** | `outside-in-trusted-site-scout-routine` · `*/5 * * * *` (every 5 min) | At most **1 eligible candidate domain** (from News Scout's **Companion Candidate Queue** + trusted outbound links) | Clean `succeeded` no-op (zero LLM/Eval calls) | Single-flight storage lease + durable candidate inspection cooldown (default 24 hr) + **Microsoft Decision 1.1** candidate quality vetting (`assess_candidate_quality_with_decision`) with deterministic 5-gram verbatim overlap floor + `.gov`/Fortune 500 checks + trust depth (`<= 1`) & per-parent cap (`<= 10`) before promoting into `allowed_domains` |
| **Research Author** | `outside-in-research-author-routine` · `*/5 * * * *` (every 5 min) | Strictly offline: **1 clustering pass** for a completed sweep OR drafting at most **1 pending Development** | Clean `succeeded` no-op (zero LLM/Eval calls) | Single-flight storage lease + **FIFO oldest-first** development selection + **deterministic code citation validator** before `Decision-1.1` eval + exponential retry backoff + quarantine after 3 failed runs |
| **Podcast Producer** | `outside-in-podcast-producer-routine` · `0 8 * * 0` (Sundays 08:00) | End-of-week **re-ranking** of the week's developments (`0.6*breadth + 0.4*novelty`) into the bounded **Top-7 Stock** + offline citation-validated **"Trends to Watch"** closing segment | Clean `succeeded` no-op if no eligible developments exist for the week | Bounded 7-story weekly selection + citation validator on Trends to Watch + mandatory inter-story spoken transitions & acoustic pauses + 4-episode retention + orphaned segment cleanup |
| **Feedback Provider** | Event-driven (UI submit) | 1 owner single-turn feedback message | N/A (on-demand) | Conflict, redundancy, and goal-drift checks before mutating live addendums |

When no work is due, a run finishes successfully without calling the LLM, `web_search`, or evaluator. An empty queue doesn't need a pep talk from a reasoning model. The scheduled Foundry Routine dispatch still has minimal control-plane overhead, but idle runs avoid model-call and web-search costs.

Distributed storage leases (`leases/{workflow}.json`) prevent overlapping workflow executions when an agentic `web_search` sweep or 4-cycle authoring loop runs longer than the 5-minute routine interval (for example, up to ~370s). The podcast has a weekly cadence because it re-ranks the entire week's developments at week end into a single top-7 episode plus Trends to Watch.

---

## Store the Work and Bound Its Growth

Storage-backed handoffs decouple online Web IQ discovery from offline clustering, drafting, candidate vetting, and weekly podcast selection. Critically, unvetted domains discovered in open companion searches flow into their own **Companion Candidate Queue** stock and can **never** enter the **Evidence Ledger Stock** until Trusted Source Scout approves them into `allowed_domains`. Shared updates use optimistic ETag writes in Azure Blob Storage and atomic locked writes locally, so concurrent changes don't silently overwrite one another.

The table below shows what enters each stock and how it leaves. Capacity limits, deduplication, and pruning policies keep stored work bounded, while FIFO selection and quarantine preserve forward progress through the Development Stock.

| Stock (Azure Blob Storage) | Inflow | Outflow / Retention Bound | Systems Purpose |
| --- | --- | --- | --- |
| **Owner Goals & Live Addendums** | Owner edits (`goals[]` facets), Feedback Provider, Eval Trend Loop | Capped at **20 active rules per agent** (oldest superseded retired cleanly) | Defines News Scout's discovery facets and governs every agent dynamically without rule bloat or *Policy Resistance* |
| **Trusted `allowed_domains` & Suggested Sites** | Seeded domains, Trusted Site Scout vetting, bounded parent-link promotion | Per-parent cap (**10**) + max trust propagation depth (**1**) + acknowledged pause state | Drives News Scout's Foundry `web_search` `filters.allowed_domains` (chunked `<= 100`) while preventing runaway reinforcing loops in auto-trust expansion |
| **Evidence Ledger Stock** | News Scout daily per-facet Web IQ `web_search` sweeps — gated by deterministic `url_citation` + trusted-domain code guardrails + URL/claim-hash dedupe (quotes labeled *"quoted by agent from source"*) | Offline Research Author clustering pass groups records into Developments across facets & ~48h lookback; bounded retention (legacy `CrawlItem` articles remain readable) | Decouples online discovery from offline synthesis while enforcing claim-level provenance at the stock boundary |
| **Companion Candidate Queue** | News Scout unrestricted companion `web_search` (non-trusted, non-blocked cited domains) + outbound links from trusted sites — **strictly isolated from the Evidence Ledger** | Trusted Source Scout drains at most 1 candidate/run with a 24-hour durable candidate cooldown | Lets the system discover valuable new sources across the open web without ever contaminating the Evidence Ledger or research briefs |
| **Development Stock & Research Briefs (`Foundry IQ`)** | Research Author offline clustering pass merges Evidence Ledger claims across facets & ~48h developments + links prior coverage via Foundry IQ (`outside-in-research-kb` → `story_parent_id`, no novelty penalty) | FIFO oldest-first drafting (max 1 development/run), gated by **deterministic code citation validator** + `Decision-1.1` eval, exponential backoff & quarantine after 3 failures; ranked by `0.6*breadth + 0.4*novelty` (Top Story of the Day = day's highest-ranked development); indexed offline in `Foundry IQ` | Replaces fragmented 1-page-per-brief churn with multi-source synthesis and cumulative offline institutional memory |
| **Weekly Top-7 Podcast Stock & Episodes** | **End-of-week re-ranking** of the week's developments by `0.6*breadth + 0.4*novelty` (`novelty × breadth`, replacing 1-story-per-day inflow) + offline citation-validated closing **"Trends to Watch"** segment | Capped at **7 stories** per weekly episode; **4 episodes** retained; orphaned segments pruned | Captures the week's genuinely highest-impact developments (even when several break the same day) inside a bounded audio stock |
| **Eval Trend Stock** | Every evaluated workflow run | Sliding window of **20 runs** (retained up to 50) + per-theme cooldown records | Powers evidence-based autonomous instruction tuning |
| **User Notifications & Workflow Leases** | Eval-trend updates, quarantine alerts, site alerts, active runs | Capped at **100** notifications (acknowledge / revert); TTL-bounded single-flight leases | Closes Meadows Leverage Point #6 (*Structure of Information Flows*) and prevents race conditions |

### Where the Platform Responsibilities Sit

- **Microsoft Foundry** hosts `gpt-6.2-sol` for facet discovery (via **Responses API `web_search`**, powered by **Microsoft Web IQ** with `filters.allowed_domains` chunked `<= 100`, configurable reasoning effort, and `include=["web_search_call.action.sources"]`), offline synthesis, and instruction refinement; `Microsoft-Decision-1.1` for workflow evaluation and Trusted Source Scout candidate quality assessment (`assess_candidate_quality_with_decision`); `text-embedding-3-large` for semantic grounding; Foundry Speech Neural HD / MAI-Voice-2.1 for rotating US → UK → AUS podcast hosts; dual-protocol **Foundry Hosted Agents** (`responses` `2.0.0` + `invocations` `2.0.0`); and **Microsoft Foundry Routines** (`scripts/Provision-FoundryRoutines.py`) as the native scheduler. Access uses Microsoft Entra ID Managed Identity over Private Link, with no API keys. Note that queries sent to Web IQ through Foundry `web_search` leave the Azure compliance boundary and can be restricted by tenant/subscription policy (see [ADR-002 in `ARCHITECTURE.md`](ARCHITECTURE.md)).
- **Foundry IQ (Azure AI Search)** provides the offline **`azureBlob` Knowledge Source (`outside-in-blob-ks`)** and **`outside-in-research-kb`** Knowledge Base exclusively to Research Author for prior-story linking (`story_parent_id`) and corpus grounding. Legacy Foundry IQ `web` knowledge sources (`outside-in-web-iq` / `outside-in-web-kb`) are retired. Here, offline means researching stored content without Internet or Web IQ access; the agent still calls private Azure services.
- **Internal Azure Container Apps** run `outside-in-web` and `outside-in-api` with no public IPs and `deny-internet-outbound`. The web app requires built-in Entra ID authentication. Scheduled workflow runs are orchestrated natively by **Microsoft Foundry Routines** against the Hosted Agents (replacing scheduled ACA Jobs). Blob Storage, Key Vault, and Private Link support persistence and private service access.

---

## What Each Agent Is Responsible For

- **News Scout** executes at most one due owner goal facet (`goals[]`) per run (scheduled every 5 minutes via Foundry Routine `outside-in-news-scout-routine`) with a 24-hour per-facet cooldown, sweeping all trusted `allowed_domains` (chunked `<= 100`) over the last 24h via Foundry Responses API `web_search`. Deterministic code guardrails keep only claims backed by verified `url_citation` annotations on normalized trusted domains, deduplicate by URL + claim hash into the Evidence Ledger, and track `tool_usage.web_search.num_requests`. A single open companion `web_search` feeds non-trusted cited domains solely to the Companion Candidate Queue.
- **Trusted Site Scout** evaluates at most one eligible candidate domain every 5 minutes (via Foundry Routine `outside-in-trusted-site-scout-routine`) from the Companion Candidate Queue and trusted outbound links, with a durable 24-hour inspection cooldown. It assesses candidate page goal relevance, AI-slop risk, and paraphrased plagiarism with **Microsoft Decision 1.1** (`assess_candidate_quality_with_decision`) backed by a deterministic 5-gram verbatim overlap floor, checks strict `.gov` suffixes and Fortune 500 TLS certificate organizations against `.gov` filings, and caps linked-site promotions at trust depth `<= 1` and at most 10 promotions per parent before adding approved sites to trusted `allowed_domains`.
- **Research Author** uses only Storage and offline Foundry IQ (`outside-in-research-kb`) tools, with no `web_search` or HTTP client access. Triggered every 5 minutes (via Foundry Routine `outside-in-research-author-routine`), it clusters completed sweeps into `Development`s across facets and a ~48h window, links prior coverage via Foundry IQ (`story_parent_id`) without penalizing novelty, and drafts at most one pending development per run in FIFO order across `2 Sentences`, `2 Paragraphs`, `2 Pages`, and claim-level `References`. Every draft passes a **deterministic code citation validator** before `Decision-1.1` evaluation; developments are ranked by `0.6*breadth + 0.4*novelty` to select the Top Story of the Day, and exponential backoff + quarantine after three failed runs protect the backlog.
- **Podcast Producer** runs weekly on Sundays (via Foundry Routine `outside-in-podcast-producer-routine`, `0 8 * * 0` UTC), re-ranking the week's developments by `0.6*breadth + 0.4*novelty` into the bounded 7-story stock, authoring an offline citation-validated closing **"Trends to Watch"** segment, rotating Foundry Speech HD voices (`US → UK → AUS`), inserting explicit verbal transitions and acoustic pauses between every consecutive story, and retaining the four most recent streamable episodes.
- **Evaluator (`Decision-1.1`)** makes independent, non-generative decisions on Format, Goal Alignment, Language, and compliance with core instructions and live addendums (after deterministic citation validation), and also powers Trusted Site Scout's candidate page quality assessment (`assess_candidate_quality_with_decision`). It gates publication across up to four cycles and feeds evaluated run outcomes into the Eval Trend Stock.
- **Feedback Provider** routes single-turn owner guidance, checks addendums for redundancy, conflicts, and goal drift, and explains the expected effect of accepted changes.

---

## Failure Patterns and Their Fixes

Systems thinking is useful here because it connects a local failure to the behavior that keeps producing it. The audit and discovery redesign identified the following failure patterns and structural controls across the agents, storage, API, UI, and Foundry Routines scheduler. Read the middle column first; the systems terminology is a way to explain the problem, not a prerequisite for recognizing it.

| Systems Thinking Anti-Pattern | Failure Mode Found in Audit | Structural Remediation Implemented |
| --- | --- | --- |
| **Accidental Adversaries (Concurrent State Drift)** | Multi-step read-modify-write updates on sites, addendums, ledgers, and developments could overwrite each other under parallel requests or overlapping runs. | Added atomic `update_json` (ETag `IfNotModified` retry in Azure Blob Storage, reentrant lock + atomic replace locally) and durable single-flight workflow leases (`leases/{workflow}.json`). |
| **Provenance Drift & Untrusted Contamination** | Summarized search snippets without hard domain filters or verified citations allowed untrusted pages or uncited claims to enter briefs, and 1-page-per-brief output fragmented multi-source stories. | Enforced Foundry `web_search` `filters.allowed_domains` (`<= 100`/chunk), deterministic code guardrails (`url_citation` + trusted domain + URL/claim-hash dedupe) on the Evidence Ledger, strict isolation of the Companion Candidate Queue, Decision-1.1 candidate quality vetting (`assess_candidate_quality_with_decision`) with a 5-gram verbatim overlap floor, offline clustering into Developments, and a deterministic code citation validator before `Decision-1.1` eval. |
| **Runaway Reinforcing Loop (Unbounded Trust Propagation)** | Enabling *Trust linked sites* could promote arbitrary outbound domains without caps or propagation depth limits. | Added `trust_depth` tracking, `max_trust_propagation_depth = 1`, `max_linked_sites_per_parent = 10`, and URL validation guardrails on parent-link promotion into `allowed_domains`. |
| **Poison-Pill Loop & Backlog Starvation** | Research Author re-attempted failed items forever without backoff/quarantine and favored newest batches, risking infinite starvation of older backlog items. | Switched to **FIFO oldest-first** development selection, added `processing_attempts` + exponential `next_retry_at` backoff + automatic `quarantined` dead-lettering after 3 failures + owner `quarantine_alert` notification & requeue API. |
| **Fixes that Fail (Unlearned Eval Failures)** | Per-run Eval retries fixed individual drafts, but recurring defects across runs never improved the agent's live instructions. | Implemented the **Eval Trend Loop (`11/20` sliding window → Foundry reasoning LLM → validated live `AddendumRule` + User Notification + 10-run cooldown)** across all workflows. |
| **Tragedy of the Commons & Trigger Oscillation** | Frequent scheduled triggers without cooldowns, single-unit caps, or non-blocking dispatch would repeatedly re-sweep the same facets/candidates and fail 30–370s active runs against Foundry Routines' 30-second downstream HTTP timeout. | Standardized on **Microsoft Foundry Routines** at the 5-minute platform minimum (`*/5 * * * *`), non-blocking **Responses background mode** (`responses` `2.0.0` via `invoke_agent_responses_api`), max 1 work unit/run, 24-hour per-facet & per-candidate cooldowns, single-flight leases, clean non-error idle short-circuiting, and `tool_usage.web_search.num_requests` tracking. |
| **Limits to Growth & Rule Bloat (*Policy Resistance*)** | Workflow runs, evidence records, developments, addendums, notifications, and orphaned podcast segments could accumulate without bounds. | Enforced explicit retention bounds (20 active addendums/agent with clean retirement, 200 workflow runs, bounded Evidence Ledger & Development retention, 7-story weekly podcast selection, 4 retained episodes, 100 notifications, orphaned segment cleanup). |
| **Unclosed Human Feedback Loop (Alert Fatigue)** | Clicking *Keep Paused* on a site alert left the alert permanently active in banners and counts. | Added durable `alert_acknowledged` state so owner decisions cleanly close the alert loop unless a fresh failure occurs after resume. |
| **Broken Information Flows (Meadows Leverage Point #6)** | Operators lacked visibility into stock levels, backlog age, quarantine counts, `web_search` request usage, eval pass rates, and autonomous instruction changes. | Exposed `system_health` telemetry via `/api/status`, dedicated `/api/notifications` with acknowledge & revert endpoints, live UI evolution banners, and Systems Health indicators in the Goals & Workflows drawer. |

These controls address specific failure modes; they aren't evidence that the system can run indefinitely without attention. You can use `/api/status` and the Goals & Workflows drawer to inspect backlog age, stock levels, quarantine counts, and evaluation pass rates. Compare those signals with instruction-change notifications to see whether adaptation is helping. If the backlog keeps growing, that's a reason to inspect arrival and processing rates before adding another retry.

---

## Further Reading

- [**Architecture & Networking Design**](ARCHITECTURE.md) - Private Link topology, ADR-001 (Internal ACA), ADR-002 (Web IQ Discovery via Foundry Responses API `web_search` + Phase 0 validation + compliance caveats), Entra ID Built-in Auth, and the RBAC matrix.
- [**Quickstart Guide**](../QUICKSTART.md) - The 2-minute local quickstart, local CI/CD (`scripts/Invoke-LocalCI.ps1`), and private Azure lab deployment.
- [**Repository Overview**](../README.md) - The agent catalog, Botanical Folio web views, and live deployment screenshots.
