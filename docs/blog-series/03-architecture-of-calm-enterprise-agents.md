# Persistent, Proactive Agents - Part 3 - The Architecture of Calm Enterprise Agents

This is part 3 of a three-part series on running persistent, proactive enterprise agents on Microsoft Foundry. [Part 1](01-why-chatbots-wait-while-markets-move.md) covered moving from reactive chatbots to role-specific drafts (`Actions Already Taken`), and [Part 2](02-deterministic-code-in-front-of-an-llm-judge.md) walked through placing boring Python validators in front of `Microsoft-Decision-1.1`.

Now we reach the hurdle where plenty of good AI pilots stall out. Running six agents once on your laptop on Tuesday afternoon is easy. Leaving those six workflows running unattended for months inside a private Azure landing zone - with zero Public IPs, zero API keys, zero Azure Policy exemptions, and no separate scheduler - takes a very different architecture.

This post walks through all three layers behind calm long-running operation in [Outside-in Insights](https://github.com/hoopdad/outside-in-insights). We'll cover why private-by-default infrastructure can speed up business delivery, how Systems Thinking (Stocks and Feedback Loops) keeps background queues steady, and which Microsoft Foundry and Azure choices removed our separate container scheduler and solved Foundry Routines' 30-second HTTP timeout.

## Why Zero Public IPs and Zero Policy Exemptions Are a Business Velocity Feature

Executives and product managers sometimes treat private networking and Managed Identity RBAC as late-stage ops work you can bolt on after a pilot wins approval. In an enterprise Azure landing zone, that order will usually backfire.

When a prototype enters security review with a public Static Web App, a Public IP requiring immutable IP tags, a temporary Azure Policy exemption, and storage keys in app settings, launch plans can stall for weeks. Your team will spend a month chasing governance exceptions while your users wait.

Designing for calm private operations from day one changes that conversation. When your app deploys with **zero Public IPs**, **zero API or storage keys**, **zero Azure Policy exemptions**, and mandatory **Microsoft Entra ID Built-in Auth**, InfoSec review will move much faster. For a product manager trying to get persistent, proactive agents into real hands, clean private infrastructure is a business velocity feature.

Quiet predictability matters for your users too. You'll keep opening a daily brief or an `Actions Already Taken` queue when it stays steady on a Monday morning, even during slow news weeks when the best output is silence.

## Systems Thinking for Long-Running Agents

A chain of six agents looks simple on a slide. Once you leave it running on a schedule, though, familiar bugs will show up fast. Two ticks can overlap and overwrite the same file. One broken upstream item can jam the front of a queue for days. Idle cron triggers might burn LLM tokens just to report that nothing changed.

Donella Meadows's *Thinking in Systems* gives us a practical way to design **Bounded Autonomy** over months by separating **Stocks** from **Flows** and **Feedback Loops**.

![Outside-in Insights Systems Thinking diagram mapping Autonomous Loops, Durable Stocks, and Bounded Flows across Microsoft Azure and Microsoft Foundry](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/outside-in-insights-systems-thinking-ignite.png?raw=true)

*Trace the named stocks across the middle of the diagram above. Passing work through durable storage stocks gives you clear visibility and clean recovery if any run times out.*

Here are four operational rules that keep all six workflows calm:

1. **Decouple every handoff through atomic durable stocks.** We don't chain six agents inside one long in-memory conversation where one timeout drops everything. Each workflow reads from and writes to bounded stocks in Azure Blob Storage (`outside-in-insights` container): **Evidence Ledger**, **Companion Candidate Queue** (isolated so unvetted sites can never enter evidence), **Developments**, **Weekly Top-7**, **Action Reviews**, and **Artifacts**. Workflow edges pass lightweight storage paths (`DraftArtifactRef`, `EvalOutcomeRef`), and every stock has a retention cap (20 active rules per agent, 4 retained audio episodes, and 100 notifications).
2. **Stop thundering herds and duplicate drafts with `300s` leases and ETags.** Four routines wake up every 5 minutes (`*/5 * * * *` UTC), while an active search or drafting run can take longer than 5 minutes. Every scheduled workflow first grabs a **`300s` single-flight distributed lease** (`leases/{workflow}.json`). If an earlier run still holds that lease, the new tick skips cleanly and exits. Every shared index write also uses **ETag optimistic concurrency** (`update_json`) with bounded retries so overlapping ticks can't overwrite state or build duplicate `.pptx` and `.eml` drafts.
3. **Handle bad items calmly with FIFO draining, backoff, and 3-strike quarantine.** Research Author and ActionAgent drain pending work oldest-first (with round-robin fairness across Elena, Marcus, and Priya). If a bad item fails its 4-cycle gate, it won't block healthy work behind it. It enters **exponential retry backoff** starting at 15 minutes (`base_minutes * 2^(attempt - 1)` in code, and configurable up to wider steps like `15m`, `60m`, and `240m` noted in the action agent design spec). After **3 failed runs**, the item moves into **quarantine**, sends a durable owner alert (`development_quarantined` or `action_review_quarantined`), and waits for inspection and **one-click requeue**.
4. **Burn zero LLM tokens when nothing is due.** Waking up every 5 minutes doesn't mean calling a model every 5 minutes. When 24-hour cooldowns are active or queues are empty, plain Python exits cleanly as `succeeded` with **zero LLM, `web_search`, or `Microsoft-Decision-1.1` calls**. An empty queue doesn't need a pep talk from a reasoning model.

## Four Concrete Private Foundry Engineering Decisions

Now let's map those controls onto **Private Foundry Stock-and-Loop**. These four Azure and Foundry choices cut out the most operational friction for us.

![Private Foundry Stock-and-Loop Architecture Blueprint covering Internal ACA with Entra ID Auth, Microsoft Foundry Project with Routines and Hosted Agents, Offline Foundry IQ, Azure Blob Stocks, Private Link, and the Web IQ Compliance Boundary](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.png?raw=true)

*Inspect the three columns in the blueprint above (or open the editable source at [`pattern-private-foundry-stock-and-loop-blueprint.drawio`](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio)). Notice that `outside-in-web` never talks to Microsoft Foundry directly, and every Azure data plane sits behind Private Link.*

### 1. Retiring Azure Container Apps Jobs for 5 Native Foundry Routines

Our first deployment used scheduled Azure Container Apps Jobs (`infra/jobs.tf` and `job_runner.py`) to trigger workflows. Running a separate fleet of container jobs beside Microsoft Foundry Hosted Agents meant duplicate environment variables and extra Terraform state to maintain.

In commit `5be3c52`, we deleted `infra/jobs.tf` and `job_runner.py` completely (and `scripts/Start-OutsideInDeploy.ps1` now verifies `retired_aca_jobs_remaining = 0`). All background scheduling now runs natively inside **5 Microsoft Foundry Routines** (`scripts/Provision-FoundryRoutines.py`, `api-version=v1`):

* `outside-in-news-scout-routine`, `outside-in-trusted-site-scout-routine`, `outside-in-research-author-routine`, and `outside-in-action-agent-routine`: `*/5 * * * *` UTC (Foundry Routines' platform 5-minute minimum) with `{"max_items": 1}`.
* `outside-in-podcast-producer-routine`: `0 8 * * 0` UTC (Sundays at 08:00 UTC) with `{}`.
* **Feedback Provider** stays strictly event-driven from the web UI, so it needs no routine.

### 2. Solving Foundry Routines' 30-Second Timeout With Dual-Protocol Hosted Agents

See the catch-22 when you point Foundry Routines at real multi-step workflows? Foundry Routines invokes Hosted Agents through `invoke_agent_responses_api` and enforces a **30-second downstream HTTP timeout**. Active `web_search` sweeps, 4-cycle drafting runs, and multi-segment Speech TTS jobs legitimately take **30 to 370 seconds** (our live lab run for commit `5be3c52` took 38 seconds for News Scout and 70 seconds for Weekly Podcast TTS). If `POST /responses` blocks synchronously, the routine will report a timeout even while the workflow finishes cleanly.

Our fix sits in [`agents/src/outside_in_agents/helpers/hosted_entrypoint.py`](../../agents/src/outside_in_agents/helpers/hosted_entrypoint.py). Each of our 6 Hosted Agents subclasses both `InvocationAgentServerHost` and `ResponsesAgentServerHost` (`DualProtocolHostedAgentHost`):

* **`invocations 2.0.0` (`POST /invocations`):** Stays synchronous for interactive `outside-in-api` calls like single-turn feedback or manual UI triggers.
* **`responses 2.0.0` (`POST /responses`):** Runs in non-blocking **Responses background mode**, deferring the workflow inside `TextResponse`'s async callable so `response.created` returns in under 100 ms while the workflow completes under its `300s` Blob Storage lease.

Here is the response handler excerpt from `hosted_entrypoint.py`:

```python
@app.response_handler
async def handle_response(
    request: Any,
    context: Any,
    cancellation_signal: Any,
) -> Any:
    del cancellation_signal

    # Defer workflow execution inside TextResponse's async text callable so
    # response.created is emitted immediately (<100ms), satisfying Foundry
    # Routines' 30s background acceptance timeout for long-running workflows.
    async def _run_deferred() -> str:
        raw_text = (await context.get_input_text() or "").strip()
        payload = parse_responses_input_payload(selected, raw_text)
        request_cfg = Settings.from_env()
        result = await dispatch_invocation(selected, payload, settings=request_cfg)
        return json.dumps(result, ensure_ascii=False)

    return TextResponse(context, request, text=_run_deferred)
```

Simple code, and zero dropped routine runs!

![Live Foundry and Loops telemetry drawer showing real mode, gpt-6.2-sol, Microsoft-Decision-1.1, Web IQ allowed_domains usage, healthy offline outside-in-research-kb, hosted backend, azure_blob storage, and Evidence Ledger counts](../screenshots/06-foundry-iq-and-agent-loops.jpg)

*Check the live `Foundry & Loops` drawer above. You can verify `real` mode, `hosted` backend, `azure_blob` storage, healthy offline `outside-in-research-kb`, and Evidence Ledger counts right inside the app.*

### 3. Internal ACA + Entra ID Built-in Auth (ADR-001) + 100% Managed Identity RBAC

Our first design sketch considered Azure Static Web Apps with Azure Functions. As we documented in **ADR-001** (`docs/ARCHITECTURE.md`), enterprise zero-trust landing zones often block public frontends or lack Static Web Apps in every Foundry region, which can force extra Private DNS zones and policy exemptions.

Running **`outside-in-web`** (unprivileged nginx `:8080` serving the Botanical Folio React 19 SPA with self-hosted fonts and zero external CDNs) and **`outside-in-api`** (FastAPI `:8000`, internal ingress only) inside an **Internal Azure Container Apps Environment** will avoid those blockers cleanly:

* **Zero Public IPs and zero new Private DNS zones:** Reuses the internal ACA environment's existing private static IP and wildcard Private DNS record.
* **Mandatory Entra ID Built-in Auth (`authConfigs`):** Blocks unauthenticated traffic at `outside-in-web` before nginx can serve a page.
* **Same-origin `/api/*` proxy with zero CORS:** `outside-in-web` forwards `/api/*` internally to `outside-in-api`, supporting HTTP `206` MP3 range streaming and authenticated `.pptx`, `.docx`, `.ics`, and `.eml` downloads.
* **100% Managed Identity RBAC (`storage_use_azuread=true`):** Zero Foundry API keys, zero storage keys, and default-on Foundry OpenTelemetry GenAI tracing over AMPLS.

### 4. Local PowerShell CI Gates for Private-Link Environments

Once every Azure PaaS service enforces `publicNetworkAccess = Disabled`, cloud-hosted GitHub Actions runners can't reach your deployment plane without network holes or self-hosted runner upkeep.

So this repo carries **zero `.github/workflows/` files** and runs a local PowerShell CI gate (`scripts/Invoke-LocalCI.ps1`) before commit and deploy. You can run one command to check `scripts/Test-SecretHygiene.ps1`, Pester preflight tests, `ruff`, `pytest` (279 automated tests in commit `8717447`), Hosted Agent SHA256 hashes, `pip-audit`, TypeScript `tsc`, Vitest, Vite build, `npm audit`, and `terraform validate`.

## Honest Trade-Offs to Weigh First

Three trade-offs are worth keeping in mind before you adopt this blueprint:

* **Steady cadence over burst speed:** Handling `<= 1` unit per tick keeps leases short and costs steady, so a sudden wave of twenty stories will drain across ticks rather than all at once.
* **Control-plane ticks vs. token spend:** Idle 5-minute Foundry Routines burn zero LLM or `web_search` tokens, though they still log small dispatch events on the Foundry control plane.
* **Local CI habit:** Skipping hosted GitHub Actions keeps your Private-Link perimeter tight, while relying on your team to run `Invoke-LocalCI.ps1` (or wire it into a private VNet runner if you want server-side PR gates).

## What to Try Next

You don't need a full private landing zone to see these workflows run. Follow [`QUICKSTART.md`](../../QUICKSTART.md) to run all six agents locally against live Microsoft Foundry models using `az login` and `.local-data/`. Trigger a News Scout sweep, let Research Author publish a cited brief, and watch `ActionAgent` stage real `.pptx`, `.docx`, `.ics`, and `.eml` drafts for Elena, Marcus, and Priya.

Once you see the chassis running, open [`docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio`](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio) and try mapping in your own Owner Goals and trusted domains. If you've built another clean pattern for Foundry Routine timeouts or private-link CI gates, I'd enjoy comparing notes.

## References

* [Implementation Pattern: Private Foundry Stock-and-Loop (`docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md`)](../PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md)
* [Systems Thinking Design Philosophy (`docs/DESIGN_PHILOSOPHY.md`)](../DESIGN_PHILOSOPHY.md)
* [ADR-001: Internal ACA vs. SWA + Functions (`docs/ARCHITECTURE.md`)](../ARCHITECTURE.md#2-adr-001-internal-azure-container-apps-vs-azure-static-web-apps--azure-functions)
* [Dual-Protocol Hosted Agent Entrypoint (`agents/src/outside_in_agents/helpers/hosted_entrypoint.py`)](../../agents/src/outside_in_agents/helpers/hosted_entrypoint.py)
* [Microsoft Foundry Routines Provisioner (`scripts/Provision-FoundryRoutines.py`)](../../scripts/Provision-FoundryRoutines.py)
* [Local CI/CD Validation Gate (`scripts/Invoke-LocalCI.ps1`)](../../scripts/Invoke-LocalCI.ps1)
* [Quickstart & Private Deployment Guide (`QUICKSTART.md`)](../../QUICKSTART.md)

