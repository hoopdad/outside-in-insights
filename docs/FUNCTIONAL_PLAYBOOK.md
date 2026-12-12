# Outside-in Insights — Functional Architecture Playbook (Needs -> Solutions)

> **How to use this playbook:** Start here the moment you hear a stakeholder requirement in discovery (*"When you hear this need -> use this solution"*). Every functional need (`F-01` through `F-22`) is paired with concrete mechanics verified in this repository, explicit architectural boundaries, and direct links to its implementation building blocks in the companion [**Technical Architecture Playbook**](TECHNICAL_PLAYBOOK.md) (*Components -> When to Use Them*).

**Related guides:**
- [**Technical Architecture Playbook (`TECHNICAL_PLAYBOOK.md`)**](TECHNICAL_PLAYBOOK.md) — Component-first reference (`T-01`..`T-20`) detailing when and how to apply each Azure, Microsoft Foundry, and application building block.
- [**Architecture & Networking Design (`ARCHITECTURE.md`)**](ARCHITECTURE.md) — Private Link topology, Hub-and-Spoke networking, ADR-001 (Internal ACA), and ADR-002 (Foundry Responses API `web_search` Web IQ).
- [**Systems Thinking Design Philosophy (`DESIGN_PHILOSOPHY.md`)**](DESIGN_PHILOSOPHY.md) — Nested feedback loops, bounded Azure Blob Storage stocks, and long-running multi-agent stability.

*Public repository hygiene: All infrastructure references in this playbook are strictly generic and safe for public sharing—no subscription IDs, tenant IDs, personal resource names, private IPs, usernames, or credentials appear anywhere in this document.*

---

## Top 10 Most Impactful Functional Needs

### Selection & Impact Criteria

All 22 needs in this playbook are implemented in Outside-in Insights, but **10 editorial architectural leverage points** disproportionately determine whether a long-running multi-agent intelligence system succeeds in an enterprise environment rather than stalling as a fragile demo. Each Top 10 item was selected across five high-leverage criteria:

1. **Provenance & Trust:** Eliminating uncited claims, unverified sources, and AI-generated SEO slop before information ever enters synthesis (`#01`, `#02`, `#03`).
2. **Autonomous Quality & Control:** Enforcing independent pre-publication gates, self-correcting recurring failure modes, and keeping human steering low-friction yet safe (`#04`, `#05`, `#06`).
3. **Long-Running Stability:** Preventing concurrent state corruption, runaway trigger overload, and poison-pill queue jams without manual babysitting (`#07`).
4. **Operational Simplicity & Zero-Trust Security:** Collapsing scheduling into native serverless routines and enforcing private-only, zero-secret enterprise boundaries by construction (`#08`, `#09`).
5. **Accessible Executive Delivery:** Turning multi-source intelligence into calm, low-vision-accessible reading and personalized weekly audio briefings with zero external CDNs (`#10`).

![Outside-in Insights — Top 10 Most Impactful Functional Needs](assets/outside-in-insights-top10-functional-needs.png)

*Diagram regeneration prompt: [`assets/outside-in-insights-top10-functional-needs.prompt.md`](assets/outside-in-insights-top10-functional-needs.prompt.md).*

**Accessible diagram summary:** The blueprint flows left to right across three pillars:
1. **Trust & Discovery (`01`–`03`):** Claim-Level Provenance, AI-Slop & Quality Screening, and Strictly Offline Synthesis establish an auditable boundary between online search and offline authoring.
2. **Autonomous Quality & Control (`04`–`07`):** Multi-Cycle Quality Gates, Self-Adapting Eval Trends, Single-Turn Live Steering, and Bounded Resilient Execution govern quality and runtime stability, reinforced underneath by the **Live Governance & Adaptation Loop**.
3. **Enterprise Scale & Delivery (`08`–`10`):** Serverless Native Scheduling, Zero-Trust Private Security, and Accessible Briefs & Podcast run the pipeline privately and deliver outcomes across reading and audio channels (*Discover & Verify · Synthesize Offline · Evaluate & Adapt · Secure Privately · Deliver Accessibly*).

### Top 10 Summary Table

| Rank | Pillar | Functional Need | Solution Statement | Paired Technical Card(s) |
| --- | --- | --- | --- | --- |
| **#01** | Trust & Discovery | [**Claim-Level Provenance** (`F-02`)](#f-02-claim-level-source-provenance-with-zero-uncited-claims) | Retain claims only when backed by native `url_citation` annotations on normalized trusted domains; transparently label model-extracted quotes. | [T-03](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search), [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails), [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases) |
| **#02** | Trust & Discovery | [**AI-Slop & Quality Screening** (`F-03`)](#f-03-screen-candidate-sites-for-relevance-ai-slop-and-plagiarism) | Vet candidate sites with `Microsoft-Decision-1.1` on relevance, AI-slop, and paraphrased plagiarism, anchored by a non-waivable deterministic 5-gram copy floor. | [T-02](TECHNICAL_PLAYBOOK.md#t-02-microsoft-decision-11-systemone-api), [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails) |
| **#03** | Trust & Discovery | [**Strictly Offline Synthesis** (`F-06`)](#f-06-strictly-offline-research-synthesis-isolated-from-the-internet) | Strip all web, crawler, and `web_search` capabilities from Research Author so synthesis runs strictly over Azure Blob Storage and the offline Foundry IQ Blob KB. | [T-04](TECHNICAL_PLAYBOOK.md#t-04-foundry-iq-offline-blob-knowledge-base), [T-06](TECHNICAL_PLAYBOOK.md#t-06-microsoft-agent-framework-cyclic-workflows-and-scoped-tool-bindings), [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails) |
| **#04** | Autonomous Quality & Control | [**Multi-Cycle Quality Gates** (`F-10`)](#f-10-multi-cycle-pre-publication-quality-gates-across-every-agent) | Embed a cyclic MAF `WorkflowBuilder` graph (`agent -> [citation validator ->] eval`, up to 4 cycles) graded independently by `Microsoft-Decision-1.1` before publication. | [T-06](TECHNICAL_PLAYBOOK.md#t-06-microsoft-agent-framework-cyclic-workflows-and-scoped-tool-bindings), [T-02](TECHNICAL_PLAYBOOK.md#t-02-microsoft-decision-11-systemone-api), [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails) |
| **#05** | Autonomous Quality & Control | [**Self-Adapting Eval Trends** (`F-11`)](#f-11-detect-recurring-eval-failures-and-safely-refine-live-instructions) | Track a 20-run per-agent eval window; when a theme recurs in `>= 11/20` runs outside a 10-run cooldown, refine live addendums with one-click Acknowledge/Revert. | [T-10](TECHNICAL_PLAYBOOK.md#t-10-eval-trend-adaptation-engine-and-feedback-conflict-guard), [T-01](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol), [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases) |
| **#06** | Autonomous Quality & Control | [**Single-Turn Live Steering** (`F-12`)](#f-12-low-friction-single-turn-owner-steering-with-conflict-and-goal-drift-protection) | Route single-turn owner feedback through event-driven `FeedbackProvider` with redundancy, conflict, and goal-drift checks plus an impact assessment. | [T-10](TECHNICAL_PLAYBOOK.md#t-10-eval-trend-adaptation-engine-and-feedback-conflict-guard), [T-01](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol), [T-17](TECHNICAL_PLAYBOOK.md#t-17-botanical-folio-editorial-spa-and-self-hosted-low-vision-design-system) |
| **#07** | Autonomous Quality & Control | **Bounded Resilient Execution** ([`F-14`](#f-14-prevent-overlapping-runs-state-corruption-and-trigger-overload) & [`F-15`](#f-15-isolate-poison-pill-items-and-keep-every-storage-stock-bounded)) | Combine single-item cadence, clean idle no-ops, optimistic ETag writes, `300s` leases, FIFO exponential backoff, 3-failure quarantine, and bounded storage stocks. | [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases), [T-12](TECHNICAL_PLAYBOOK.md#t-12-fifo-queueing-exponential-backoff-and-poison-pill-quarantine), [T-08](TECHNICAL_PLAYBOOK.md#t-08-microsoft-foundry-routines-native-scheduler) |
| **#08** | Enterprise Scale & Delivery | [**Serverless Native Scheduling** (`F-13`)](#f-13-serverless-native-scheduling-without-separate-container-jobs-or-30s-timeouts) | Replace ACA Jobs with native Microsoft Foundry Routines invoking dual-protocol Hosted Agents in non-blocking Responses background mode (`response.created`). | [T-08](TECHNICAL_PLAYBOOK.md#t-08-microsoft-foundry-routines-native-scheduler), [T-07](TECHNICAL_PLAYBOOK.md#t-07-microsoft-foundry-hosted-agents-with-dual-protocols-and-background-mode) |
| **#09** | Enterprise Scale & Delivery | **Zero-Trust Private Security** ([`F-17`](#f-17-private-only-web-and-api-topology-with-zero-public-ips) & [`F-18`](#f-18-mandatory-end-user-identity-and-zero-secret-service-authentication)) | Run Internal ACA with zero Public IPs, Private Link everywhere, enforced ACA Built-in Entra ID Auth, Managed Identity RBAC (zero API keys), and SSRF guards. | [T-13](TECHNICAL_PLAYBOOK.md#t-13-internal-azure-container-apps-and-hardened-unprivileged-nginx-proxy), [T-14](TECHNICAL_PLAYBOOK.md#t-14-microsoft-entra-id-built-in-auth-and-managed-identity-rbac), [T-15](TECHNICAL_PLAYBOOK.md#t-15-azure-private-link-private-dns-relay-outbound-isolation-and-ssrf-guard), [T-19](TECHNICAL_PLAYBOOK.md#t-19-terraform-iac-and-repeatable-private-bastion-deployment-pipeline) |
| **#10** | Enterprise Scale & Delivery | **Accessible Briefs & Podcast** ([`F-09`](#f-09-personalized-weekly-audio-briefing-with-clear-inter-story-transitions) & [`F-20`](#f-20-uplifting-low-vision-accessible-editorial-reading-without-external-cdns)) | Deliver WCAG AAA self-hosted Botanical Folio 4-tab briefs alongside a personalized weekly Top-7 audio briefing with rotating HD voices and calibrated pauses. | [T-05](TECHNICAL_PLAYBOOK.md#t-05-microsoft-foundry-speech-hd-voices-and-mp3-pipeline), [T-16](TECHNICAL_PLAYBOOK.md#t-16-fastapi-backend-gateway-and-http-range-206-audio-streaming), [T-17](TECHNICAL_PLAYBOOK.md#t-17-botanical-folio-editorial-spa-and-self-hosted-low-vision-design-system), [T-13](TECHNICAL_PLAYBOOK.md#t-13-internal-azure-container-apps-and-hardened-unprivileged-nginx-proxy) |

---

## Quick-Lookup Functional Decision Matrix

Scan all 22 functional needs in 30 seconds to jump from a stakeholder requirement directly to its pattern card and technical building blocks.

| ID | Functional Need | Solution Summary | Technical Component(s) |
| --- | --- | --- | --- |
| **Group 1** | **Trustworthy Discovery & Source Governance** | | |
| [F-01](#f-01-daily-goal-facet-discovery-across-trusted-domains) | Daily Goal-Facet Discovery Across Trusted Domains | Sweep 1 due goal facet/run (24h cooldown, 2h overlap) via Foundry Responses `web_search` (`allowed_domains <= 100` chunked) + ledger dedupe. | [T-03](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search), [T-01](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol), [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases) |
| [F-02](#f-02-claim-level-source-provenance-with-zero-uncited-claims) | Claim-Level Source Provenance With Zero Uncited Claims *(Top 10 #01)* | Single-call hybrid output filtered by deterministic code guardrails (`url_citation` + trusted domain); label quotes transparently. | [T-03](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search), [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails), [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases) |
| [F-03](#f-03-screen-candidate-sites-for-relevance-ai-slop-and-plagiarism) | Screen Candidate Sites for Relevance, AI-Slop, and Plagiarism *(Top 10 #02)* | Vet 1 candidate/run with `Microsoft-Decision-1.1` backed by a non-waivable deterministic 5-gram shingle overlap floor (`>= 45%` / `>= 22%`). | [T-02](TECHNICAL_PLAYBOOK.md#t-02-microsoft-decision-11-systemone-api), [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails) |
| [F-04](#f-04-discover-new-candidate-domains-without-contaminating-evidence) | Discover New Candidate Domains Without Contaminating Evidence | Run 1 open companion `web_search` per facet (`reasoning_effort="low"`) routed strictly to the isolated Companion Candidate Queue. | [T-03](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search), [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases), [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails) |
| [F-05](#f-05-auto-approve-authoritative-sites-with-bounded-trust-propagation) | Auto-Approve Authoritative Sites With Bounded Trust Propagation | Auto-approve strict `.gov` domains, TLS-verified Fortune 500 corporate filings, and parent-linked sites capped at `depth <= 1` and `<= 10`/parent. | [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails), [T-03](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search), [T-17](TECHNICAL_PLAYBOOK.md#t-17-botanical-folio-editorial-spa-and-self-hosted-low-vision-design-system) |
| **Group 2** | **Offline Synthesis, Attribution & Executive Briefing** | | |
| [F-06](#f-06-strictly-offline-research-synthesis-isolated-from-the-internet) | Strictly Offline Research Synthesis Isolated From the Internet *(Top 10 #03)* | Construct `research_author.py` and `citation_validator.py` with zero web/crawler dependencies; bind strictly to Storage + offline Foundry IQ Blob KB. | [T-04](TECHNICAL_PLAYBOOK.md#t-04-foundry-iq-offline-blob-knowledge-base), [T-06](TECHNICAL_PLAYBOOK.md#t-06-microsoft-agent-framework-cyclic-workflows-and-scoped-tool-bindings), [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails) |
| [F-07](#f-07-cluster-multi-source-evidence-into-ranked-developments-with-story-lineage) | Cluster Multi-Source Evidence Into Ranked Developments With Story Lineage | Merge `EvidenceRecord`s across facets & ~48h, link prior coverage (`story_parent_id`) without novelty penalty, rank by `0.6*breadth + 0.4*novelty`. | [T-04](TECHNICAL_PLAYBOOK.md#t-04-foundry-iq-offline-blob-knowledge-base), [T-01](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol), [T-02](TECHNICAL_PLAYBOOK.md#t-02-microsoft-decision-11-systemone-api) |
| [F-08](#f-08-live-multi-depth-attributed-briefs-with-zero-seeded-demo-content) | Live Multi-Depth Attributed Briefs With Zero Seeded Demo Content | Seed only goals and trusted domains; draft live 4-tab briefs gated by deterministic code citation validation before Decision-1.1 runs. | [T-01](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol), [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails), [T-17](TECHNICAL_PLAYBOOK.md#t-17-botanical-folio-editorial-spa-and-self-hosted-low-vision-design-system), [T-20](TECHNICAL_PLAYBOOK.md#t-20-local-ci-gates-internal-package-proxy-and-public-repo-secret-hygiene) |
| [F-09](#f-09-personalized-weekly-audio-briefing-with-clear-inter-story-transitions) | Personalized Weekly Audio Briefing With Clear Inter-Story Transitions *(Top 10 #10)* | Weekly Top-7 re-rank + citation-validated Trends to Watch, rotating US->UK->AUS Foundry HD voices, calibrated pauses, HTTP `206` MP3 stream. | [T-05](TECHNICAL_PLAYBOOK.md#t-05-microsoft-foundry-speech-hd-voices-and-mp3-pipeline), [T-16](TECHNICAL_PLAYBOOK.md#t-16-fastapi-backend-gateway-and-http-range-206-audio-streaming), [T-14](TECHNICAL_PLAYBOOK.md#t-14-microsoft-entra-id-built-in-auth-and-managed-identity-rbac), [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases) |
| **Group 3** | **Closed-Loop Quality, Live Steering & Autonomous Self-Correction** | | |
| [F-10](#f-10-multi-cycle-pre-publication-quality-gates-across-every-agent) | Multi-Cycle Pre-Publication Quality Gates Across Every Agent *(Top 10 #04)* | Cyclic MAF `WorkflowBuilder` (`agent -> [citation validator ->] eval`, up to 4 cycles) driven by per-workflow binary rubrics on `Decision-1.1`. | [T-06](TECHNICAL_PLAYBOOK.md#t-06-microsoft-agent-framework-cyclic-workflows-and-scoped-tool-bindings), [T-02](TECHNICAL_PLAYBOOK.md#t-02-microsoft-decision-11-systemone-api), [T-11](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails) |
| [F-11](#f-11-detect-recurring-eval-failures-and-safely-refine-live-instructions) | Detect Recurring Eval Failures and Safely Refine Live Instructions *(Top 10 #05)* | Bounded 20-run Eval Trend Stock triggers surgical live addendum refinements at `>= 11/20` runs (10-run cooldown) with Acknowledge/Revert UI. | [T-10](TECHNICAL_PLAYBOOK.md#t-10-eval-trend-adaptation-engine-and-feedback-conflict-guard), [T-01](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol), [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases) |
| [F-12](#f-12-low-friction-single-turn-owner-steering-with-conflict-and-goal-drift-protection) | Low-Friction Single-Turn Owner Steering With Conflict and Goal-Drift Protection *(Top 10 #06)* | Single-turn per-item and page-bottom feedback routed by `FeedbackProvider` with conflict/redundancy/goal-drift blocks and outcome assessment. | [T-10](TECHNICAL_PLAYBOOK.md#t-10-eval-trend-adaptation-engine-and-feedback-conflict-guard), [T-01](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol), [T-17](TECHNICAL_PLAYBOOK.md#t-17-botanical-folio-editorial-spa-and-self-hosted-low-vision-design-system) |
| **Group 4** | **Sustainable Long-Running Autonomy & Systems Thinking Resilience** | | |
| [F-13](#f-13-serverless-native-scheduling-without-separate-container-jobs-or-30s-timeouts) | Serverless Native Scheduling Without Separate Container Jobs or 30s Timeouts *(Top 10 #08)* | Microsoft Foundry Routines as sole scheduler invoking dual-protocol Hosted Agents in non-blocking Responses background mode (`response.created`). | [T-08](TECHNICAL_PLAYBOOK.md#t-08-microsoft-foundry-routines-native-scheduler), [T-07](TECHNICAL_PLAYBOOK.md#t-07-microsoft-foundry-hosted-agents-with-dual-protocols-and-background-mode) |
| [F-14](#f-14-prevent-overlapping-runs-state-corruption-and-trigger-overload) | Prevent Overlapping Runs, State Corruption, and Trigger Overload *(Top 10 #07)* | Single-item cadence, zero-LLM idle no-ops, optimistic ETag atomic `update_json` (5 retries), and `300s` distributed single-flight workflow leases. | [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases), [T-08](TECHNICAL_PLAYBOOK.md#t-08-microsoft-foundry-routines-native-scheduler), [T-12](TECHNICAL_PLAYBOOK.md#t-12-fifo-queueing-exponential-backoff-and-poison-pill-quarantine) |
| [F-15](#f-15-isolate-poison-pill-items-and-keep-every-storage-stock-bounded) | Isolate Poison-Pill Items and Keep Every Storage Stock Bounded *(Top 10 #07)* | FIFO oldest-first draining, exponential retry backoff (`15 min * 2^attempt`), quarantine after 3 failures + `/requeue`, and capped storage stocks. | [T-12](TECHNICAL_PLAYBOOK.md#t-12-fifo-queueing-exponential-backoff-and-poison-pill-quarantine), [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases) |
| [F-16](#f-16-durable-storage-backed-handoffs-instead-of-in-memory-agent-passing) | Durable Storage-Backed Handoffs Instead of In-Memory Agent Passing | Pass lightweight storage references across MAF workflow edges; read and write durable JSON/audio payloads via scoped Blob Storage tools. | [T-09](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases), [T-06](TECHNICAL_PLAYBOOK.md#t-06-microsoft-agent-framework-cyclic-workflows-and-scoped-tool-bindings) |
| **Group 5** | **Enterprise Security, Private Networking & Observability** | | |
| [F-17](#f-17-private-only-web-and-api-topology-with-zero-public-ips) | Private-Only Web and API Topology With Zero Public IPs *(Top 10 #09)* | Internal ACA (`outside-in-web` + `outside-in-api`) with same-origin `nginx-unprivileged` proxy, shared Private Link, and `deny-internet-outbound`. | [T-13](TECHNICAL_PLAYBOOK.md#t-13-internal-azure-container-apps-and-hardened-unprivileged-nginx-proxy), [T-15](TECHNICAL_PLAYBOOK.md#t-15-azure-private-link-private-dns-relay-outbound-isolation-and-ssrf-guard), [T-19](TECHNICAL_PLAYBOOK.md#t-19-terraform-iac-and-repeatable-private-bastion-deployment-pipeline) |
| [F-18](#f-18-mandatory-end-user-identity-and-zero-secret-service-authentication) | Mandatory End-User Identity and Zero-Secret Service Authentication *(Top 10 #09)* | Enforce `require_entra_auth == true` + ACA Built-in Entra Auth (same-origin `Referer`), 100% Managed Identity RBAC, and SSRF validation. | [T-14](TECHNICAL_PLAYBOOK.md#t-14-microsoft-entra-id-built-in-auth-and-managed-identity-rbac), [T-15](TECHNICAL_PLAYBOOK.md#t-15-azure-private-link-private-dns-relay-outbound-isolation-and-ssrf-guard), [T-13](TECHNICAL_PLAYBOOK.md#t-13-internal-azure-container-apps-and-hardened-unprivileged-nginx-proxy) |
| [F-19](#f-19-automatic-end-to-end-genai-tracing-and-search-cost-telemetry) | Automatic End-to-End GenAI Tracing and Search Cost Telemetry | Default-on OpenTelemetry GenAI tracing over AMPLS Private Link into Foundry Portal Tracing plus per-sweep `web_search.num_requests` metrics. | [T-18](TECHNICAL_PLAYBOOK.md#t-18-microsoft-foundry-opentelemetry-genai-tracing-via-ampls), [T-07](TECHNICAL_PLAYBOOK.md#t-07-microsoft-foundry-hosted-agents-with-dual-protocols-and-background-mode), [T-03](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search) |
| **Group 6** | **Editorial Experience, Accessibility, Teachable Code & Repeatable Operations** | | |
| [F-20](#f-20-uplifting-low-vision-accessible-editorial-reading-without-external-cdns) | Uplifting Low-Vision-Accessible Editorial Reading Without External CDNs *(Top 10 #10)* | Botanical Folio SPA (Day/Night/High-Contrast), self-hosted Literata + Atkinson Hyperlegible fonts, WCAG AAA ink, All-Sans, text scale, hardened CSP. | [T-17](TECHNICAL_PLAYBOOK.md#t-17-botanical-folio-editorial-spa-and-self-hosted-low-vision-design-system), [T-13](TECHNICAL_PLAYBOOK.md#t-13-internal-azure-container-apps-and-hardened-unprivileged-nginx-proxy) |
| [F-21](#f-21-learner-first-multi-agent-code-layout-with-zero-runtime-stubs) | Learner-First Multi-Agent Code Layout With Zero Runtime Stubs | Place 5 `one workflow = one file` workflows, explicit `*_agent.py` classes, and `eval.py` at top level; isolate plumbing in `helpers/` and test doubles in tests. | [T-06](TECHNICAL_PLAYBOOK.md#t-06-microsoft-agent-framework-cyclic-workflows-and-scoped-tool-bindings), [T-20](TECHNICAL_PLAYBOOK.md#t-20-local-ci-gates-internal-package-proxy-and-public-repo-secret-hygiene) |
| [F-22](#f-22-repeatable-private-deployments-internal-package-proxies-and-public-repo-hygiene) | Repeatable Private Deployments, Internal Package Proxies, and Public-Repo Hygiene | Internal npm/PyPI proxies, local CI (`Invoke-LocalCI.ps1`), secret-hygiene scanner, and repeatable private Bastion/ACR release pipelines. | [T-19](TECHNICAL_PLAYBOOK.md#t-19-terraform-iac-and-repeatable-private-bastion-deployment-pipeline), [T-20](TECHNICAL_PLAYBOOK.md#t-20-local-ci-gates-internal-package-proxy-and-public-repo-secret-hygiene) |

---

## Group 1: Trustworthy Discovery & Source Governance

### F-01: Daily Goal-Facet Discovery Across Trusted Domains
*Group 1: Trustworthy Discovery & Source Governance*

> **Need -> Solution:** We needed to sweep the live web daily for every executive priority across strictly approved domains without brittle per-site scraping, so we used Microsoft Foundry Responses API `web_search` (Microsoft Web IQ) sweeping one due owner goal facet per run over chunked `allowed_domains` lists.

- **When you hear:** *"Monitor our approved industry and regulatory sources every day for each of our strategic focus areas—and don't miss subdomains or drown us in duplicates."*
- **How it works here:** News Scout (`news_scout_workflow.py`) processes at most 1 due owner goal facet (`goals[]`) per run with a 24-hour per-facet cooldown (`OUTSIDE_IN_FACET_SWEEP_COOLDOWN_HOURS=24`, plus a 2-hour overlap window) using `gpt-6.2-sol` (configurable reasoning effort defaulting to `"medium"`) over the Foundry Responses API `web_search` tool (`helpers/web_search_client.py`). Active trusted sites pass through `filters.allowed_domains` automatically chunked at `<= 100` domains per request (the verified hard platform cap), where apex domains match `www.` and subdomains natively. Freshness is prompt-enforced (last 24 hours) and backed by deterministic Evidence Ledger deduplication by URL + claim hash, while `tool_usage.web_search.num_requests` is logged per sweep. This directly replaces the legacy Foundry IQ `web` knowledge source/base (see ADR-002 in [`ARCHITECTURE.md`](ARCHITECTURE.md)).
- **Guardrail & boundary:** Queries sent through Foundry `web_search` leave the Azure compliance boundary for Microsoft Web IQ processing even though ACA-to-Foundry transport remains on Private Link; owner goals must contain only non-confidential topic descriptions—never customer-private, regulated, or internal data.
- **Paired technical components:** [T-03: Microsoft Web IQ via Foundry Responses `web_search`](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search) · [T-01: Microsoft Foundry & `gpt-6.2-sol`](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol) · [T-09: Azure Blob Storage Stocks, ETag Atomicity & Leases](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases)

---

### F-02: Claim-Level Source Provenance With Zero Uncited Claims
**Top 10 (#01)** · *Group 1: Trustworthy Discovery & Source Governance*

> **Need -> Solution:** We needed to guarantee that every individual factual claim traces back to a verified, approved URL—not an LLM's loose summary—so we paired a single-call hybrid extraction contract with deterministic Python `url_citation` and trusted-domain code guardrails.

- **When you hear:** *"If our executives quote a briefing in a board meeting, every single claim must link to an approved source—and we cannot rely on the LLM promising it didn't hallucinate."*
- **How it works here:** Each facet sweep requests a single-call hybrid output (inline-cited bullets + fenced JSON) that emits structured `EvidenceRecord`s containing the claim, model-extracted verbatim quote, URL, title, domain, reported publication date, and development hint. Before anything touches the Evidence Ledger, deterministic code guardrails in `helpers/web_search_client.py` retain a record **only** if (a) its URL appears in the Responses API's native `url_citation` annotations **and** (b) its normalized domain matches the approved `allowed_domains` list (subdomain-aware); uncited or untrusted-only claims are silently dropped and counted.
- **Guardrail & boundary:** Because Microsoft Web IQ does not return raw source HTML passages and Azure containers enforce `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false`, extracted quotes cannot be mechanically diffed against raw pages at ingest time. The UI therefore labels every quote transparently as `"quoted by agent from source"` in the `References` tab rather than overclaiming byte-exact HTML verification.
- **Paired technical components:** [T-03: Microsoft Web IQ via Foundry Responses `web_search`](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search) · [T-11: Deterministic Code Guardrails](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails) · [T-09: Azure Blob Storage Stocks, ETag Atomicity & Leases](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases)

---

### F-03: Screen Candidate Sites for Relevance, AI-Slop, and Plagiarism
**Top 10 (#02)** · *Group 1: Trustworthy Discovery & Source Governance*

> **Need -> Solution:** We needed to keep cliché-free AI-generated SEO filler, affiliate farms, and scraped copy out of our trusted source registry, so we replaced fragile keyword heuristics with `Microsoft-Decision-1.1` candidate quality vetting backed by a non-waivable deterministic 5-gram plagiarism floor.

- **When you hear:** *"Simple cliché word lists miss modern AI-generated slop and paraphrased rewrites—how do we automatically vet new sites before trusting them?"*
- **How it works here:** After controlled slop-vs-trusted localhost experiments exposed the limits of deterministic heuristics, `TrustedSiteScout` (`trusted_site_scout_workflow.py`) was upgraded to vet 1 eligible candidate domain per run (24-hour durable cooldown) via `assess_candidate_quality_with_decision` in `helpers/web_crawler.py`. It sends the candidate page and top Jaccard-matched corpus excerpts to `Microsoft-Decision-1.1` across three orthogonal choices: goal relevance, AI-slop risk, and paraphrased plagiarism risk. A non-waivable deterministic **5-gram shingle overlap floor** runs alongside the classifier (`>= 45%` overlap forces `high` plagiarism risk; `>= 22%` upgrades `low` to `medium`), and sparse pages (`< 10` words) skip the model and fail fast. High-risk candidates are rejected.
- **Guardrail & boundary:** The classifier keeps `ai_slop_risk` strictly orthogonal from `plagiarism_risk` so original marketing fluff isn't misclassified as scraping, and the 5-gram floor guarantees verbatim copies can never be waived by a model score. Vetting runs at most 1 domain per tick to bound latency and model cost.
- **Paired technical components:** [T-02: Microsoft Decision 1.1 (SystemOne API)](TECHNICAL_PLAYBOOK.md#t-02-microsoft-decision-11-systemone-api) · [T-11: Deterministic Code Guardrails](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails)

---

### F-04: Discover New Candidate Domains Without Contaminating Evidence
*Group 1: Trustworthy Discovery & Source Governance*

> **Need -> Solution:** We needed to continuously expand our radar to valuable emerging sources across the open web without ever letting unvetted domains pollute executive briefings, so we paired each trusted sweep with one unrestricted companion search routed strictly to an isolated candidate queue.

- **When you hear:** *"Restricting search to an allowlist keeps us safe, but how do we discover authoritative new sources we didn't think to add on day one—without weakening our trust boundary?"*
- **How it works here:** Immediately after each trusted facet sweep, News Scout runs **1 unrestricted open companion `web_search`** (`reasoning_effort="low"`) seeded with the facet's top development hints. Cited domains that are neither already trusted nor explicitly blocked are persisted exclusively into the isolated **Companion Candidate Queue** (`site_scout/companion_candidates.json` / `CandidateInspectionRecord`)—never into the Evidence Ledger. Trusted Source Scout then drains both companion-search candidates and outbound-link candidates through its standard vetting pipeline.
- **Guardrail & boundary:** Isolation is enforced at the storage stock boundary: companion search outputs carry zero evidence authority and cannot enter Research Author's offline clustering pass unless Trusted Source Scout vets and promotes the domain into `allowed_domains`. Using `reasoning_effort="low"` caps companion search cost.
- **Paired technical components:** [T-03: Microsoft Web IQ via Foundry Responses `web_search`](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search) · [T-09: Azure Blob Storage Stocks, ETag Atomicity & Leases](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases) · [T-11: Deterministic Code Guardrails](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails)

---

### F-05: Auto-Approve Authoritative Sites With Bounded Trust Propagation
*Group 1: Trustworthy Discovery & Source Governance*

> **Need -> Solution:** We needed to reduce manual source-approval toil for demonstrably authoritative domains while preventing transitive auto-trust from snowballing across the web, so we implemented deterministic `.gov` and TLS-to-filing verification plus strict depth and fan-out caps on parent-linked promotions.

- **When you hear:** *"Don't make us click approve on every government agency or Fortune 500 investor page—and let us opt in to trust outbound links from our top regulators without creating a runaway link-trust chain."*
- **How it works here:** Alongside curated baseline domains, `helpers/site_trust.py` auto-approves candidates matching three deterministic rules: (1) verified `.gov` domains via strict normalized ASCII suffix validation (`>= 2` labels, rejecting lookalikes such as `mygov.com`, `sec.gov.attacker.com`, IP literals, and IDN spoofs); (2) Fortune 500 corporate websites whose verified peer TLS certificate organization (`O`) matches official `.gov` corporate filings (such as SEC EDGAR); and (3) public HTTPS outbound sites discovered from a trusted parent where the owner toggled **"Trust sites to which this site links"** in the Trusted Sites UI.
- **Guardrail & boundary:** Transitive trust propagation is hard-bounded by **trust depth `<= 1`** (promoted children cannot themselves propagate auto-trust) and a **per-parent fan-out cap `<= 10`** promotions, neutralizing runaway reinforcing trust loops while still honoring SSRF and quality checks.
- **Paired technical components:** [T-11: Deterministic Code Guardrails](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails) · [T-03: Microsoft Web IQ via Foundry Responses `web_search`](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search) · [T-17: Botanical Folio Editorial SPA & Low-Vision Design System](TECHNICAL_PLAYBOOK.md#t-17-botanical-folio-editorial-spa-and-self-hosted-low-vision-design-system)

---

## Group 2: Offline Synthesis, Attribution & Executive Briefing

### F-06: Strictly Offline Research Synthesis Isolated From the Internet
**Top 10 (#03)** · *Group 2: Offline Synthesis, Attribution & Executive Briefing*

> **Need -> Solution:** We needed executive synthesis to remain 100% auditable, reproducible, and inside the Azure compliance boundary, so we constructed Research Author and its citation validator with zero network, `web_search`, or crawler dependencies—binding strictly to Azure Blob Storage and the offline Foundry IQ Blob KB.

- **When you hear:** *"Our authoring agent must never go wandering back onto the open Internet while drafting briefs; every word must come strictly from our verified internal evidence store."*
- **How it works here:** Separation of duties is enforced by code construction and scoped MAF `@tool` bindings, not prompt wishes. `research_author.py`, `helpers/research_support.py`, and `helpers/citation_validator.py` import zero HTTP crawlers or `web_search_client` modules. Research Author binds exclusively to Azure Blob Storage tools and the offline **Foundry IQ Blob Knowledge Base** (`outside-in-research-kb` -> `outside-in-blob-ks`). Discovery remains online in News Scout and Site Scout; synthesis remains offline, auditable, and strictly grounded in persisted `EvidenceRecord`s.
- **Guardrail & boundary:** "Offline" means zero Internet or Web IQ access—Research Author still communicates with private Azure services (Foundry inference, Blob Storage, and Azure AI Search) over Azure Private Link. Any new claim requiring external facts must wait for the next vetted News Scout sweep rather than bypassing the Evidence Ledger.
- **Paired technical components:** [T-04: Foundry IQ Offline Blob Knowledge Base](TECHNICAL_PLAYBOOK.md#t-04-foundry-iq-offline-blob-knowledge-base) · [T-06: Microsoft Agent Framework Cyclic Workflows & Scoped Tools](TECHNICAL_PLAYBOOK.md#t-06-microsoft-agent-framework-cyclic-workflows-and-scoped-tool-bindings) · [T-11: Deterministic Code Guardrails](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails)

---

### F-07: Cluster Multi-Source Evidence Into Ranked Developments With Story Lineage
*Group 2: Offline Synthesis, Attribution & Executive Briefing*

> **Need -> Solution:** We needed to stop generating fragmented one-brief-per-webpage noise and instead deliver ranked, multi-source developments connected to prior coverage, so we built a two-pass offline clustering pipeline using Foundry IQ lineage linking and `Decision-1.1` breadth-and-novelty scoring.

- **When you hear:** *"Five outlets covering the same regulatory ruling shouldn't create five separate summaries—consolidate them into one ranked development and show us when a story updates something you briefed last week."*
- **How it works here:** Research Author Pass 1 processes one completed sweep per run, clustering new `EvidenceRecord`s into multi-page **Developments** by merging across owner goal facets and across a `~48`-hour lookback window (`development_merge_window_hours=48`). It queries the offline Foundry IQ Research KB (`outside-in-research-kb`) to link follow-on updates to prior coverage via `story_parent_id` (rendered in the UI as a clickable **"Story update"** badge) **without reducing novelty**. `Microsoft-Decision-1.1` ranks each development using `importance = 0.6 × breadth + 0.4 × novelty` (where novelty measures industry-first significance and breadth measures industry-wide impact); the highest-ranked development each day becomes the **Top Story of the Day**.
- **Guardrail & boundary:** Linking to a prior `story_parent_id` explicitly avoids penalizing novelty so major breaking updates on an ongoing regulatory or market event can still earn Top Story placement. Clustering runs strictly offline against already-vetted `EvidenceRecord`s.
- **Paired technical components:** [T-04: Foundry IQ Offline Blob Knowledge Base](TECHNICAL_PLAYBOOK.md#t-04-foundry-iq-offline-blob-knowledge-base) · [T-01: Microsoft Foundry & `gpt-6.2-sol`](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol) · [T-02: Microsoft Decision 1.1 (SystemOne API)](TECHNICAL_PLAYBOOK.md#t-02-microsoft-decision-11-systemone-api)

---

### F-08: Live Multi-Depth Attributed Briefs With Zero Seeded Demo Content
*Group 2: Offline Synthesis, Attribution & Executive Briefing*

> **Need -> Solution:** We needed executives to scan a 10-second summary or drill into a two-page cited analysis with zero fake placeholder articles, so we eliminated seeded demo content and gated every live 4-tab brief with a deterministic sentence-to-evidence citation validator before LLM evaluation.

- **When you hear:** *"Busy leaders want two sentences, analysts want two pages with clickable citations for every fact, and nobody wants fake demo articles lingering in production."*
- **How it works here:** Storage initialization seeds **only** Owner Goals (`goals[]`) and initial trusted `allowed_domains`—zero demo/mocked articles and zero stub runtime mode (`OUTSIDE_IN_AGENT_MODE=real` always requires a live Foundry LLM). Research Author Pass 2 drafts each development across four synchronized tabs (**`2 Sentences | 2 Paragraphs | 2 Pages | References`**), mapping every factual sentence to `>= 1` trusted evidence ID. Before `Microsoft-Decision-1.1` even runs, `helpers/citation_validator.py` deterministically verifies that every factual sentence resolves to existing evidence IDs, every evidence ID resolves to a trusted URL, and zero orphaned evidence IDs remain; validation failures return immediately to the author within the 4-cycle cap.
- **Guardrail & boundary:** Requiring live Foundry models and zero seeded content means a brand-new deployment intentionally starts with an empty Today's News feed until the first News Scout sweep and Research Author drafting cycle complete (preventing stale showcase data from masquerading as live intelligence).
- **Paired technical components:** [T-01: Microsoft Foundry & `gpt-6.2-sol`](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol) · [T-11: Deterministic Code Guardrails](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails) · [T-17: Botanical Folio Editorial SPA & Low-Vision Design System](TECHNICAL_PLAYBOOK.md#t-17-botanical-folio-editorial-spa-and-self-hosted-low-vision-design-system) · [T-20: Local CI Gates, Package Proxy & Secret Hygiene](TECHNICAL_PLAYBOOK.md#t-20-local-ci-gates-internal-package-proxy-and-public-repo-secret-hygiene)

---

### F-09: Personalized Weekly Audio Briefing With Clear Inter-Story Transitions
**Top 10 (#10, paired with F-20)** · *Group 2: Offline Synthesis, Attribution & Executive Briefing*

> **Need -> Solution:** We needed a commute-ready weekly audio digest that surfaces the week's genuinely biggest developments without stories blurring together, so we built a Sunday end-of-week Top-7 re-ranking pipeline with citation-validated trends, rotating Foundry HD voices, calibrated acoustic pauses, and HTTP `Range` streaming.

- **When you hear:** *"Give executives a personalized weekly audio briefing they can listen to on Monday morning—with natural voices, unmistakable transitions between stories, and zero mutation when someone just opens the podcast page."*
- **How it works here:** Scheduled every Sunday at 08:00 UTC (`0 8 * * 0` via `outside-in-podcast-producer-routine`), `podcast_producer.py` re-ranks the entire week's developments (`importance`, then `novelty × breadth`) to select the bounded **Top 7** and synthesizes an offline, citation-validated closing **"Trends to Watch"** segment. It scripts a fresh intro greeting the last Entra-signed-in user by name (or `"friend"`), introduces the rotating **US (`Andrew`, `Harper`) -> UK (`Sonia`, `Harry`) -> AUS (`Isla`, `Sienna`)** Foundry Speech HD voice host by name, and weaves explicit spoken transitions plus calibrated MP3 silent frames (**450 ms** transition break, **850 ms** story boundary, **350 ms** default segment pause in `helpers/foundry_tts.py`). The assembled `audio-24khz-160kbitrate-mono-mp3` streams over HTTP `Range` (`206 Partial Content`), retains the last 4 episodes in Blob Storage while pruning orphaned segment blobs, and keeps `GET /api/podcasts` strictly read-only.
- **Guardrail & boundary:** Re-ranking at week's end prevents slow news days from crowding out weeks where three major stories break on the same day. Keeping `GET /api/podcasts` strictly read-only guarantees browsing the Weekly Podcast page never mutates or prematurely drains `podcast/top_story_stock.json`.
- **Paired technical components:** [T-05: Microsoft Foundry Speech HD Voices & MP3 Pipeline](TECHNICAL_PLAYBOOK.md#t-05-microsoft-foundry-speech-hd-voices-and-mp3-pipeline) · [T-16: FastAPI Backend Gateway & HTTP `Range` (`206`) Streaming](TECHNICAL_PLAYBOOK.md#t-16-fastapi-backend-gateway-and-http-range-206-audio-streaming) · [T-14: Microsoft Entra ID Built-in Auth & Managed Identity RBAC](TECHNICAL_PLAYBOOK.md#t-14-microsoft-entra-id-built-in-auth-and-managed-identity-rbac) · [T-09: Azure Blob Storage Stocks, ETag Atomicity & Leases](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases)

---

## Group 3: Closed-Loop Quality, Live Steering & Autonomous Self-Correction

### F-10: Multi-Cycle Pre-Publication Quality Gates Across Every Agent
**Top 10 (#04)** · *Group 3: Closed-Loop Quality, Live Steering & Autonomous Self-Correction*

> **Need -> Solution:** We needed every agent output to pass independent, structured verification before publication—rather than letting an authoring LLM grade its own homework—so we wired every workflow as a cyclic Microsoft Agent Framework graph gated by a dedicated `Microsoft-Decision-1.1` evaluator.

- **When you hear:** *"We can't let an agent publish straight to executives on the first draft—every workflow needs an independent quality gate that sends flawed work back for targeted revision."*
- **How it works here:** Every one of the five workflows runs a real cyclic **Microsoft Agent Framework (`WorkflowBuilder`)** graph (`agent -> [deterministic citation validator ->] eval`, bounded to `max_revisions=3` / 4 evaluation cycles). A shared `EvalAgent` (`eval.py`) reads each workflow's dedicated `EVAL_INSTRUCTIONS` binary rubric and queries `Microsoft-Decision-1.1` (`POST /providers/microsoft/v1/systemone`) on format compliance, owner goal alignment, target language, adherence to core + live addendum rules, claim-level grounding, and podcast inter-story transitions. Failed evaluations route structured critique back to the primary agent; artifacts that fail after cycle 4 are never published downstream.
- **Guardrail & boundary:** Using a non-generative decision model eliminates self-grading bias and keeps evaluation latency predictable, though evaluator agreement is a strong quality filter rather than mathematical proof of ground-truth perfection—which is why deterministic code validators precede it on citations and verbatim copying.
- **Paired technical components:** [T-06: Microsoft Agent Framework Cyclic Workflows & Scoped Tools](TECHNICAL_PLAYBOOK.md#t-06-microsoft-agent-framework-cyclic-workflows-and-scoped-tool-bindings) · [T-02: Microsoft Decision 1.1 (SystemOne API)](TECHNICAL_PLAYBOOK.md#t-02-microsoft-decision-11-systemone-api) · [T-11: Deterministic Code Guardrails](TECHNICAL_PLAYBOOK.md#t-11-deterministic-code-guardrails)

---

### F-11: Detect Recurring Eval Failures and Safely Refine Live Instructions
**Top 10 (#05)** · *Group 3: Closed-Loop Quality, Live Steering & Autonomous Self-Correction*

> **Need -> Solution:** We needed the system to stop repeating the same avoidable mistakes day after day without requiring engineers to redeploy prompt files, so we built a bounded 20-run Eval Trend Stock that synthesizes guarded live instruction refinements with full provenance and one-click owner revert.

- **When you hear:** *"If the evaluator keeps flagging the exact same formatting or focus mistake every day, why isn't the agent learning from that pattern—and how do we undo a bad self-adjustment?"*
- **How it works here:** Every evaluated run writes its normalized outcome into a bounded **20-run per-agent Eval Trend Stock** (`helpers/eval_trends.py`, contributing at most one vote per theme per run so 4 retries never count as 4 runs). When the same feedback theme recurs in **`>= 11` of the last 20 runs** outside a **10-run anti-oscillation cooldown**, `gpt-6.2-sol` synthesizes a surgical live instruction addendum tweak, runs deterministic validation against Owner Goals and conflict/redundancy guards, persists the rule with `source="eval_trend"` provenance, and emits an in-app notification with one-click **Acknowledge** and **Revert Rule** buttons.
- **Guardrail & boundary:** The 10-run cooldown prevents thrashing (*Fixes that Fail*), and the deterministic guard blocks goal drift or rule bloat (capped at 20 active rules per agent). Autonomous tuning constrains risk rather than guaranteeing improvement, which is why human visibility and instant one-click rollback remain mandatory.
- **Paired technical components:** [T-10: Eval Trend Adaptation Engine & Feedback Conflict Guard](TECHNICAL_PLAYBOOK.md#t-10-eval-trend-adaptation-engine-and-feedback-conflict-guard) · [T-01: Microsoft Foundry & `gpt-6.2-sol`](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol) · [T-09: Azure Blob Storage Stocks, ETag Atomicity & Leases](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases)

---

### F-12: Low-Friction Single-Turn Owner Steering With Conflict and Goal-Drift Protection
**Top 10 (#06)** · *Group 3: Closed-Loop Quality, Live Steering & Autonomous Self-Correction*

> **Need -> Solution:** We needed executives to steer tone, source preferences, and focus in seconds—without multi-turn chat friction or accidentally introducing contradictory prompt rules—so we built single-turn feedback cards routed through an event-driven `FeedbackProvider` with conflict and goal-drift guards.

- **When you hear:** *"Our stakeholders won't open a chatbot to tweak the system—they want to click an icon right on an article, site, or podcast, leave one sentence of guidance, and know immediately whether it took effect."*
- **How it works here:** Every brief, site card, and podcast episode includes a collapsed single-turn feedback icon alongside a permanently expanded page-bottom **"Feedback for Outside-in"** box. Submitting sends a single turn (not a chat session) to the event-driven `FeedbackProvider` workflow (`feedback_provider.py`), which determines which agent(s) should receive the instruction, screens out redundant, contradictory, or goal-drifting rules against Owner Goals and active addendums, persists accepted rules to Azure Blob Storage, and returns explicit inclusion/error status plus a 1-paragraph assessment of expected outcome changes.
- **Guardrail & boundary:** Because feedback is deliberately single-turn and bounded (max 20 active addendums per agent), stakeholders cannot accidentally create sprawling contradictory prompt chains; fundamental changes to core mission still belong in Owner Goals (`goals[]`), not ad-hoc addendums.
- **Paired technical components:** [T-10: Eval Trend Adaptation Engine & Feedback Conflict Guard](TECHNICAL_PLAYBOOK.md#t-10-eval-trend-adaptation-engine-and-feedback-conflict-guard) · [T-01: Microsoft Foundry & `gpt-6.2-sol`](TECHNICAL_PLAYBOOK.md#t-01-microsoft-foundry-and-gpt-62-sol) · [T-17: Botanical Folio Editorial SPA & Low-Vision Design System](TECHNICAL_PLAYBOOK.md#t-17-botanical-folio-editorial-spa-and-self-hosted-low-vision-design-system)

---

## Group 4: Sustainable Long-Running Autonomy & Systems Thinking Resilience

### F-13: Serverless Native Scheduling Without Separate Container Jobs or 30s Timeouts
**Top 10 (#08)** · *Group 4: Sustainable Long-Running Autonomy & Systems Thinking Resilience*

> **Need -> Solution:** We needed continuous background scheduling inside Microsoft Foundry without maintaining duplicate Azure Container Apps Jobs—and without long-running agent sweeps timing out—so we adopted Microsoft Foundry Routines invoking dual-protocol Hosted Agents in non-blocking Responses background mode.

- **When you hear:** *"Why are we managing separate container job infrastructure just to trigger our Foundry agents on a schedule—and how do we keep 5-minute agent runs from tripping a 30-second HTTP timeout?"*
- **How it works here:** After live verification, scheduled ACA Jobs (`infra/jobs.tf` and `job_runner.py`) were deleted in Deploy 2, making **Microsoft Foundry Routines** (`scripts/Provision-FoundryRoutines.py`, `api-version=v1`) the sole scheduler: `*/5 * * * *` UTC (the platform minimum) for News Scout, Site Scout, and Research Author, `0 8 * * 0` UTC for Podcast Producer, and event-driven execution for Feedback Provider. All five Foundry Hosted Agents serve dual protocols (`responses` `2.0.0` + `invocations` `2.0.0` in `helpers/hosted_entrypoint.py`), returning `response.created` immediately (`< 100 ms`) via deferred async `TextResponse` in non-blocking **Responses background mode** so active 30–370s workflow runs never hit Foundry Routines' 30-second downstream HTTP acceptance timeout.
- **Guardrail & boundary:** Foundry Routines' minimum interval is 5 minutes (`*/5 * * * *`), and asynchronous background execution requires distributed single-flight leases (`F-14`) so the next 5-minute tick never overlaps a still-running 370-second sweep. Synchronous UI on-demand triggers continue using `invocations` `2.0.0`.
- **Paired technical components:** [T-08: Microsoft Foundry Routines Native Scheduler](TECHNICAL_PLAYBOOK.md#t-08-microsoft-foundry-routines-native-scheduler) · [T-07: Microsoft Foundry Hosted Agents (Dual Protocol & Background Mode)](TECHNICAL_PLAYBOOK.md#t-07-microsoft-foundry-hosted-agents-with-dual-protocols-and-background-mode)

---

### F-14: Prevent Overlapping Runs, State Corruption, and Trigger Overload
**Top 10 (#07, paired with F-15)** · *Group 4: Sustainable Long-Running Autonomy & Systems Thinking Resilience*

> **Need -> Solution:** We needed frequent 5-minute triggers to stay cost-efficient and race-free even when runs take minutes or execute concurrently, so we combined single-item work caps, zero-LLM idle no-ops, optimistic ETag atomic JSON updates, and `300s` distributed workflow leases.

- **When you hear:** *"If a 5-minute schedule fires while the last sweep is still running—or while an owner submits feedback—how do you guarantee we don't burn LLM tokens on empty ticks or silently corrupt shared state?"*
- **How it works here:** Every scheduled workflow enforces a strict single-item cadence (max 1 due goal facet, 1 candidate domain, or 1 sweep/development per run) and short-circuits idle ticks as clean non-error no-ops with **zero** LLM, `web_search`, or Eval calls. Concurrent writers in `helpers/storage.py` use optimistic ETag atomic `update_json` (`MatchConditions.IfNotModified` / `IfMissing`, up to 5 retries with backoff in Azure Blob Storage, and reentrant path locks locally), while distributed single-flight workflow leases (`leases/{workflow}.json`, `300s` TTL) are acquired and released atomically to prevent overlapping executions.
- **Guardrail & boundary:** Lease TTL (`300s`) balances crash recovery against long-running sweeps; operators should keep single-unit run durations bounded inside the lease window rather than batching unbounded work into a single invocation.
- **Paired technical components:** [T-09: Azure Blob Storage Stocks, ETag Atomicity & Leases](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases) · [T-08: Microsoft Foundry Routines Native Scheduler](TECHNICAL_PLAYBOOK.md#t-08-microsoft-foundry-routines-native-scheduler) · [T-12: FIFO Queueing, Exponential Backoff & Poison-Pill Quarantine](TECHNICAL_PLAYBOOK.md#t-12-fifo-queueing-exponential-backoff-and-poison-pill-quarantine)

---

### F-15: Isolate Poison-Pill Items and Keep Every Storage Stock Bounded
**Top 10 (#07, paired with F-14)** · *Group 4: Sustainable Long-Running Autonomy & Systems Thinking Resilience*

> **Need -> Solution:** We needed a single stubborn development to never jam the publishing queue and long-running storage state to never grow unbounded, so we enforced FIFO oldest-first draining with exponential backoff, automatic 3-failure quarantine with one-click requeue, and explicit caps on every storage stock.

- **When you hear:** *"What happens at 2 AM when one malformed source item keeps failing quality evaluation—does it block every newer story forever, and how do you keep storage from growing infinitely?"*
- **How it works here:** Research Author (`helpers/research_support.py`) drains pending developments strictly **FIFO oldest-first** (`first_seen_at`, then `id`) with exponential retry backoff (`15 min × 2^(attempt-1)`). After **3 failed runs**, a stubborn item is automatically moved to **quarantine**, an owner notification alert is raised, and one-click recovery is exposed via `POST /api/developments/{id}/requeue`—guaranteeing forward progress for newer developments. Every storage stock carries an explicit ceiling: 20-run eval trend windows (50 retained), 20 active addendums per agent, 7 stories & 4 retained weekly podcast episodes, 100 notifications, bounded traces, and acknowledged site pause alerts.
- **Guardrail & boundary:** Quarantine halts infinite retry spend automatically, but recovering a quarantined item intentionally requires an explicit owner action (`/requeue`) after inspecting the alert or refining instructions.
- **Paired technical components:** [T-12: FIFO Queueing, Exponential Backoff & Poison-Pill Quarantine](TECHNICAL_PLAYBOOK.md#t-12-fifo-queueing-exponential-backoff-and-poison-pill-quarantine) · [T-09: Azure Blob Storage Stocks, ETag Atomicity & Leases](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases)

---

### F-16: Durable Storage-Backed Handoffs Instead of In-Memory Agent Passing
*Group 4: Sustainable Long-Running Autonomy & Systems Thinking Resilience*

> **Need -> Solution:** We needed multi-agent handoffs to survive process restarts, remain inspectable for audits, and avoid stuffing huge payloads through workflow memory, so we passed lightweight storage references across MAF workflow edges and persisted every intermediate artifact to Blob Storage.

- **When you hear:** *"If an agent crashes halfway through a multi-step revision loop, can we inspect the exact draft and evaluation artifact—and avoid passing multi-megabyte JSON or audio payloads in memory?"*
- **How it works here:** Across all five MAF workflows, graph edges exchange compact reference dataclasses (`WorkflowStart`, `DraftArtifactRef`, `EvalOutcomeRef`) pointing to durable keys under `contexts/`, `drafts/`, `evaluations/`, `evidence/`, `developments/`, and `podcasts/`. Primary agents and `EvalAgent` read and write JSON and MP3 artifacts exclusively through scoped storage `@tool` bindings backed by Azure Blob Storage in Azure (or `.local-data/` locally).
- **Guardrail & boundary:** Storage-backed handoffs add small blob read/write round-trips per cycle in exchange for crash durability, full post-mortem inspectability, and clean decoupling between online discovery, offline synthesis, and web serving.
- **Paired technical components:** [T-09: Azure Blob Storage Stocks, ETag Atomicity & Leases](TECHNICAL_PLAYBOOK.md#t-09-azure-blob-storage-stocks-optimistic-etag-atomicity-and-distributed-leases) · [T-06: Microsoft Agent Framework Cyclic Workflows & Scoped Tools](TECHNICAL_PLAYBOOK.md#t-06-microsoft-agent-framework-cyclic-workflows-and-scoped-tool-bindings)

---

## Group 5: Enterprise Security, Private Networking & Observability

### F-17: Private-Only Web and API Topology With Zero Public IPs
**Top 10 (#09, paired with F-18)** · *Group 5: Enterprise Security, Private Networking & Observability*

> **Need -> Solution:** We needed a zero-trust, enterprise-policy-compliant web and API footprint with zero Public IPs and zero outbound Internet egress, so we replaced Static Web Apps + Azure Functions with Internal Azure Container Apps fronted by a same-origin `nginx-unprivileged` proxy over shared Private Link.

- **When you hear:** *"Our landing zone forbids Public IPs, public PaaS endpoints, Azure Policy exemptions, and direct subnet Internet egress—how do we deploy the SPA and API cleanly?"*
- **How it works here:** Following ADR-001 ([`ARCHITECTURE.md`](ARCHITECTURE.md)), `infra/apps.tf` deploys `outside-in-web` (VNet-only HTTPS on the internal ACA environment's private static IP) and `outside-in-api` (environment-internal ingress only) with **zero Public IPs**. `outside-in-web` runs hardened `nginx-unprivileged` on `:8080`, serving the SPA on `/` and reverse-proxying `/api/*` over the internal ACA mesh (same-origin, zero CORS, `3600s` proxy read timeout). The deployment reuses shared Private Link endpoints and Private DNS Zones for Foundry, Storage, AI Search, Key Vault, and ACR, enforces `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` inside a `deny-internet-outbound` subnet, and supports enterprise VPN / Azure DNS Private Resolver relay access.
- **Guardrail & boundary:** Users and operators must reach `<web-fqdn>` over corporate VPN, ExpressRoute, or Azure Bastion / VNet jump host with Private DNS forwarding—by design, no unrouted public Internet client can reach the UI or API.
- **Paired technical components:** [T-13: Internal Azure Container Apps & Hardened Unprivileged Nginx Proxy](TECHNICAL_PLAYBOOK.md#t-13-internal-azure-container-apps-and-hardened-unprivileged-nginx-proxy) · [T-15: Azure Private Link, DNS Relay, Outbound Isolation & SSRF Guard](TECHNICAL_PLAYBOOK.md#t-15-azure-private-link-private-dns-relay-outbound-isolation-and-ssrf-guard) · [T-19: Terraform IaC & Repeatable Private Bastion Deployment Pipeline](TECHNICAL_PLAYBOOK.md#t-19-terraform-iac-and-repeatable-private-bastion-deployment-pipeline)

---

### F-18: Mandatory End-User Identity and Zero-Secret Service Authentication
**Top 10 (#09, paired with F-17)** · *Group 5: Enterprise Security, Private Networking & Observability*

> **Need -> Solution:** We needed every human browser session authenticated by Microsoft Entra ID and every service-to-service call completely free of static API or storage keys, so we enforced ACA Built-in Entra Auth via Terraform preconditions, 100% Managed Identity RBAC, and strict SSRF URL validation.

- **When you hear:** *"No unauthenticated web deployments, no static API keys or storage account keys anywhere, and make sure user-submitted URLs can't probe internal metadata endpoints."*
- **How it works here:** `infra/apps.tf` enforces `require_entra_auth == true` with fail-fast Terraform preconditions and wires ACA Built-in Microsoft Entra ID Auth (`Microsoft.App/containerApps/authConfigs@2024-03-01`) provisioned idempotently via `scripts/New-OutsideInEntraApp.ps1`. Nginx explicitly sets `Referrer-Policy: same-origin` (`web/docker/default.conf.template`) so Easy Auth's cookie-authenticated POST CSRF check succeeds without 403 errors on actions like notification Acknowledge/Revert. Across Foundry, Storage, AI Search, Key Vault, and ACR, the API and Hosted Agents authenticate 100% via Entra ID Managed Identity RBAC (zero API or storage keys), while `api/app/security.py` and `helpers/web_crawler.py` validate public URLs against SSRF, private IP ranges, and metadata hosts.
- **Guardrail & boundary:** Built-in Easy Auth requires an Entra App Registration before deployment (`New-OutsideInEntraApp.ps1`), and any future security-header edits in nginx must preserve `Referrer-Policy: same-origin` or browser POST mutations behind Easy Auth will fail with HTTP 403.
- **Paired technical components:** [T-14: Microsoft Entra ID Built-in Auth & Managed Identity RBAC](TECHNICAL_PLAYBOOK.md#t-14-microsoft-entra-id-built-in-auth-and-managed-identity-rbac) · [T-15: Azure Private Link, DNS Relay, Outbound Isolation & SSRF Guard](TECHNICAL_PLAYBOOK.md#t-15-azure-private-link-private-dns-relay-outbound-isolation-and-ssrf-guard) · [T-13: Internal Azure Container Apps & Hardened Unprivileged Nginx Proxy](TECHNICAL_PLAYBOOK.md#t-13-internal-azure-container-apps-and-hardened-unprivileged-nginx-proxy)

---

### F-19: Automatic End-to-End GenAI Tracing and Search Cost Telemetry
*Group 5: Enterprise Security, Private Networking & Observability*

> **Need -> Solution:** We needed out-of-the-box visibility into multi-cycle agent runs, evaluator verdicts, and web-search request volume without bolting on third-party telemetry SaaS, so we enabled OpenTelemetry GenAI tracing by default into Microsoft Foundry Portal over AMPLS alongside per-sweep search telemetry.

- **When you hear:** *"When a brief fails evaluation or search costs tick up, our operators need end-to-end traces right inside Foundry Portal—working automatically on day one over Private Link."*
- **How it works here:** Deploying to Foundry enables OpenTelemetry GenAI tracing by default (`enable_foundry_tracing=true`, `enable_foundry_tracing_content=true` in `infra/variables.tf` -> `OUTSIDE_IN_ENABLE_TRACING=true` and `ENABLE_INSTRUMENTATION=true` in `helpers/observability.py` and `hosted/azure.yaml.template`). MAF workflow/agent spans, Foundry `web_search` calls, and `Microsoft-Decision-1.1` evaluation spans export privately over Azure Monitor Private Link Scope (AMPLS) into the connected Application Insights resource and surface natively in **Microsoft Foundry Portal -> Tracing** (preserving Hosted Agent span enrichment). Every News Scout sweep also persists `tool_usage.web_search.num_requests` for search cost tracking.
- **Guardrail & boundary:** Content capture (`enable_foundry_tracing_content=true`) logs prompts, completions, and tool payloads to speed debugging; environments handling sensitive topics should flip that flag to `false` while keeping structural span tracing active.
- **Paired technical components:** [T-18: Microsoft Foundry OpenTelemetry GenAI Tracing via AMPLS](TECHNICAL_PLAYBOOK.md#t-18-microsoft-foundry-opentelemetry-genai-tracing-via-ampls) · [T-07: Microsoft Foundry Hosted Agents (Dual Protocol & Background Mode)](TECHNICAL_PLAYBOOK.md#t-07-microsoft-foundry-hosted-agents-with-dual-protocols-and-background-mode) · [T-03: Microsoft Web IQ via Foundry Responses `web_search`](TECHNICAL_PLAYBOOK.md#t-03-microsoft-web-iq-via-foundry-responses-web_search)

---

## Group 6: Editorial Experience, Accessibility, Teachable Code & Repeatable Operations

### F-20: Uplifting Low-Vision-Accessible Editorial Reading Without External CDNs
**Top 10 (#10, paired with F-09)** · *Group 6: Editorial Experience, Accessibility, Teachable Code & Repeatable Operations*

> **Need -> Solution:** We needed an executive reading experience that feels calm and uplifting while serving low-vision readers inside air-gapped private networks, so we built the Botanical Folio SPA with self-hosted hyperlegible fonts, WCAG AAA contrast modes, accessibility controls, and hardened cache/CSP headers.

- **When you hear:** *"Make the app genuinely pleasant to read every morning, accessible to low-vision readers without external font CDNs breaking inside our private network, and completely transparent about citations."*
- **How it works here:** The **Botanical Folio** React 19 + TypeScript SPA delivers calm editorial pacing (*"moves without moving"*) across **Day**, **Night**, and **High-Contrast** themes with a compact museum-matted dynamic hero banner. It self-hosts **Literata** display typography alongside **Atkinson Hyperlegible Next** and **Atkinson Hyperlegible Mono** (`web/src/styles/tokens.css` — zero external CDN requests), WCAG AAA body ink, an **All-Sans** headline toggle, **100% / 112% / 125%** text scaling, **Reduced Motion**, keyboard `Escape` dismissal (`A11yControls.tsx`, `GoalsAndWorkflowsDrawer.tsx`), and the 4-tab claim-attributed `References` view + clickable `Story update` badges. Nginx enforces strict CSP (`default-src 'self'`, `font-src 'self' data:`) and tailored cache headers (`no-store` on `/version`, `no-cache` on `/index.html`, 1-year `immutable` on `/assets/`).
- **Guardrail & boundary:** Bundling variable fonts locally slightly increases the initial static asset payload (cached immutably for 1 year), a deliberate trade-off that eliminates external network dependencies and guarantees typography works identically inside zero-egress private networks.
- **Paired technical components:** [T-17: Botanical Folio Editorial SPA & Low-Vision Design System](TECHNICAL_PLAYBOOK.md#t-17-botanical-folio-editorial-spa-and-self-hosted-low-vision-design-system) · [T-13: Internal Azure Container Apps & Hardened Unprivileged Nginx Proxy](TECHNICAL_PLAYBOOK.md#t-13-internal-azure-container-apps-and-hardened-unprivileged-nginx-proxy)

---

### F-21: Learner-First Multi-Agent Code Layout With Zero Runtime Stubs
*Group 6: Editorial Experience, Accessibility, Teachable Code & Repeatable Operations*

> **Need -> Solution:** We needed solution architects and engineers adopting this reference pattern to understand each agent workflow in minutes without chasing abstractions or stub-mode branches, so we flattened the top-level package into one-file-per-workflow code and confined all test doubles strictly to `tests/`.

- **When you hear:** *"This repository is also a teaching reference—new engineers should be able to open a single file to read a workflow and its rubric without wading through fake runtime flags."*
- **How it works here:** Under `agents/src/outside_in_agents/`, the five MAF workflows (`news_scout_workflow.py`, `trusted_site_scout_workflow.py`, `research_author.py`, `podcast_producer.py`, `feedback_provider.py` — `one workflow = one file`, each carrying its own `EVAL_INSTRUCTIONS` rubric), their explicit `*_agent.py` classes, and shared `eval.py` sit directly at the package root. Supporting infrastructure (storage, auth, clients, validators, observability) lives cleanly in `helpers/`, and isolated mock/fake clients live exclusively in `agents/tests/test_doubles.py`—zero stub runtime modes exist in production code.
- **Guardrail & boundary:** Keeping workflow files self-contained favors immediate readability over aggressive DRY framework inheritance, so contributors modifying shared contracts (such as storage keys or telemetry fields) should keep shared mechanics inside `helpers/` rather than duplicating plumbing across workflows.
- **Paired technical components:** [T-06: Microsoft Agent Framework Cyclic Workflows & Scoped Tools](TECHNICAL_PLAYBOOK.md#t-06-microsoft-agent-framework-cyclic-workflows-and-scoped-tool-bindings) · [T-20: Local CI Gates, Package Proxy & Secret Hygiene](TECHNICAL_PLAYBOOK.md#t-20-local-ci-gates-internal-package-proxy-and-public-repo-secret-hygiene)

---

### F-22: Repeatable Private Deployments, Internal Package Proxies, and Public-Repo Hygiene
*Group 6: Editorial Experience, Accessibility, Teachable Code & Repeatable Operations*

> **Need -> Solution:** We needed to publish a clean public reference repository while shipping repeatable, CVE-mitigated private lab deployments from developer laptops (including ARM64 machines), so we automated local CI gates, internal proxy compliance, secret-hygiene scanning, and private Bastion/ACR release pipelines.

- **When you hear:** *"We can't use GitHub Actions for our private lab, we must route npm and PyPI through corporate package proxies, our ARM64 laptops deploy to AMD64 containers, and not one lab ID can ever leak into git."*
- **How it works here:** Builds honor internal npm (`.npmrc`) and PyPI package proxies with CVE mitigation; `scripts/Invoke-LocalCI.ps1` runs all Python, API, TypeScript/Vite, and Pester quality gates locally without GitHub Actions; and `scripts/Test-SecretHygiene.ps1` blocks tracked lab identifiers, IPs, subscription/tenant IDs, and secrets while keeping real values in gitignored files (`.env`, `infra/terraform.tfvars`). Repeatable end-to-end releases run via `scripts/Start-OutsideInDeploy.ps1` + `scripts/Invoke-OutsideInPrivateTransport.ps1`, supporting private AMD64 Bastion VM ACR builds from ARM64 laptops, SOCKS `NO_PROXY` routing for Azure auth/ARM hosts during `azd deploy`, pinned `Consumption` workload profiles in `infra/apps.tf`, and bounded ACA revision readiness + tracing release gates.
- **Guardrail & boundary:** Because CI/CD runs locally rather than on hosted runners, release engineers must execute `Invoke-LocalCI.ps1` and `Test-SecretHygiene.ps1` before every commit or deployment to preserve public-repo hygiene and proxy compliance.
- **Paired technical components:** [T-19: Terraform IaC & Repeatable Private Bastion Deployment Pipeline](TECHNICAL_PLAYBOOK.md#t-19-terraform-iac-and-repeatable-private-bastion-deployment-pipeline) · [T-20: Local CI Gates, Package Proxy & Secret Hygiene](TECHNICAL_PLAYBOOK.md#t-20-local-ci-gates-internal-package-proxy-and-public-repo-secret-hygiene)
