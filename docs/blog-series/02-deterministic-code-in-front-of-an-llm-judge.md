# Persistent, Proactive Agents - Part 2 - Why We Put Boring Python Code in Front of an LLM Judge

This is part 2 of a three-part series on running persistent, proactive enterprise agents on Microsoft Foundry. In [Part 1](01-why-chatbots-wait-while-markets-move.md), we looked at moving from reactive chatbots to role-specific drafts (`Actions Already Taken`) that wait for your approval.

Now let's look at the part that makes every product manager and compliance lead hesitate. When a chatbot drops a weak sentence in chat, you can shrug and ask again. When a persistent agent puts a PowerPoint deck or calendar invite on your desk before a morning meeting, one bad citation or wrong email address can kill adoption on day one.

This post is a hybrid architecture-and-code walkthrough of how [Outside-in Insights](https://github.com/hoopdad/outside-in-insights) protects executive trust across all three pattern layers. We'll walk through the business trust cliff, the deterministic Python validators we run in front of `Microsoft-Decision-1.1`, the bounded `11/20` self-adaptation loop, and the Microsoft Foundry network boundaries (plus an explicit ADR-002 compliance caveat) that back those validators in Azure.

## The Trust Cliff When Agents Draft Real Work

Imagine opening your morning workspace at our fictional insurance carrier fixture, **Crestline Specialty Insurance** (`crestline-ins.example`), and finding four ready-to-review drafts. That head start will vanish fast if any of these misses slips through:

* A commercial pitch deck (`.pptx`) for **Elena Vance** includes a sharp market claim that never appeared in a trusted source.
* A calendar invite (`.ics`) for **Marcus Thorne, FCAS** double-books the CFO's Q2 Reserve Committee hold.
* An Outlook draft (`.eml`) tries to email a hallucinated contact who does not exist in the workspace.
* A SharePoint compliance brief (`.html`) for **Priya Nair, JD** accidentally prints "in this hypothetical simulated scenario" on an intranet draft.

Oops. One mistake like that will turn a useful tool into a risk nobody wants to touch.

The **Outside-in Insights** business pattern protects trust before you ever commit a draft. First, every brief carries a fourth **`References`** tab that maps each factual claim (`C1`, `C2`, and the rest) back to a trusted domain, clickable URL, and excerpt labeled **`"quoted by agent from source"`**. Second, every prepared action sits clearly in **`Awaiting Approval`** so nothing will send or publish on its own. Third, if you edit a draft inline (`PATCH /api/actions/{action_id}`), the API updates the payload and regenerates the real binary `.pptx`, `.docx`, `.ics`, or `.eml` file atomically so the preview and download always match.

![Claim-level References tab displaying numbered citations C1 and C2, excerpts labeled quoted by agent from source, clickable trusted URLs, domains, and offline Foundry IQ prior-story connections](../screenshots/07-article-references-attribution.jpg)

*Notice the attribution layout in the References tab above. Every claim carries a numbered citation (`C1`, `C2`), a clickable primary link, and the `"quoted by agent from source"` label so you can check the source in two seconds during a meeting.*

![Action artifact inline preview and approval controls alongside the persona's simulated M365 workspace](../screenshots/10-actions-artifact-and-m365-workspace.jpg)

*Compare the draft preview on the left with the simulated Microsoft 365 workspace on the right. Staging lets you inspect and edit the real file before clicking approve.*

## Putting Boring Python Ahead of `Microsoft-Decision-1.1`

Ok, so why not just let a stronger LLM judge catch all of those mistakes? I still see teams try that approach all the time. Asking a probabilistic model to verify URL hostnames, email allowlists, or calendar overlap math will cost more, run slower, and still miss edge cases once a week.

Under **Bounded Autonomy**, we use a **two-stage quality gate**. Boring Python code - not another LLM prompt - enforces hard invariants first. Then an independent decision model grades judgment calls above that floor.

![Bounded Autonomy Technical Pattern illustrating Hard Runtime Envelope, Code Guardrails ahead of Independent Evaluator, Durable Stocks, Inner Repair Loop, Trend Adaptation Loop, and Human-on-the-Loop Steering](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-bounded-autonomy-ignite.png?raw=true)

*Follow Steps 2 and 3 inside the dashed Hard Runtime Envelope above. Notice how Code Guardrails bounce structural errors straight back into repair without spending an evaluator call, while the Independent Evaluator (`Microsoft-Decision-1.1`) grades rubric judgment.*

Three network-free Python validators sit ahead of **`Microsoft-Decision-1.1`** (called through the SystemOne API in `eval.py`):

1. **Claim-level citation validator (`helpers/citation_validator.py`):** Runs ahead of `Microsoft-Decision-1.1` on every Research Author brief and every weekly Podcast *Trends to Watch* script. Plain offline Python checks that every factual sentence maps to real evidence IDs from the Evidence Ledger, verifies that each ID resolves to an approved trusted domain (rejecting lookalikes like `naic.org.evil.com`), and flags orphaned IDs.
2. **Persona action validator (`helpers/action_validator.py`):** Runs ahead of `Microsoft-Decision-1.1` on every `ActionAgent` draft. It checks that every cited `evidence_id` exists in the source brief's `evidence_refs` and confirms that every email recipient, Teams channel, or SharePoint library ID actually exists in the persona's workspace. For calendar invites, it enforces weekday business hours (`08:00` to `18:00 UTC`), duration (`15` to `180` minutes), non-past timestamps, and zero overlap with existing busy events. It also checks payload shape (3 to 10 slides with speaker notes on a deck) and scans every string for forbidden meta-demo words.
3. **Deterministic 5-gram verbatim overlap floor (`helpers/web_crawler.py`):** When Trusted Source Scout vets candidate domains from open companion search, `Microsoft-Decision-1.1` grades goal relevance and AI-slop risk. Plain Python computes 5-gram shingle overlap against our corpus first: `>= 45%` overlap forces `plagiarism_risk = "high"`, and `>= 22%` raises `"low"` to `"medium"`. The model cannot waive that floor.

Here is a short excerpt from [`agents/src/outside_in_agents/helpers/action_validator.py`](../../agents/src/outside_in_agents/helpers/action_validator.py) so you can see how plain these checks look in code:

```python
FORBIDDEN_META_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bhypothetical\b", re.IGNORECASE),
    re.compile(r"\bsimulated\b", re.IGNORECASE),
    re.compile(r"\bfictional\b", re.IGNORECASE),
    re.compile(r"\bdemo\s+placeholder\b", re.IGNORECASE),
    re.compile(r"\bpretend\b", re.IGNORECASE),
    re.compile(r"\bfake\s+company\b", re.IGNORECASE),
)

# Inside _validate_calendar_invite(): reject any overlap with existing busy slots
for ev in targets.calendar_events:
    if start_dt < ev.end_dt and end_dt > ev.start_dt:
        add_error(
            "workspace_targets",
            f"{prefix} slot '{_format_utc(start_dt)}' conflicts with "
            f"existing event '{ev.subject}' ({_format_utc(ev.start_dt)}).",
        )
```

Not exciting code at all. And that is the whole point! You can test every edge case in milliseconds (part of our 279 automated tests in commit `8717447`), and the validator will give you the exact same answer every time.

Once Python passes the draft, **`Microsoft-Decision-1.1`** grades the questions regex cannot answer. Does the draft fit the persona's role and Owner Goals? Does it read naturally in the configured language? Did it obey active addendums and keep human-in-control framing? Splitting the maker (`gpt-6.2-sol`) from the checker (`Microsoft-Decision-1.1`) avoids the polite self-grading bias you often get when one model critiques its own draft.

Both stages share a hard inner repair budget of **at most 4 evaluation cycles** (`OUTSIDE_IN_MAX_REVISIONS=3`). When a validator or `Microsoft-Decision-1.1` rejects a draft, the exact failure notes flow back to the agent for repair. If cycle 4 still fails, the workflow **fails closed** and nothing unverified gets staged.

## Fixing Recurring Misses Without Unchecked Prompt Drift

What if the validator or evaluator catches the same mistake week after week? Inner retries might fix today's draft while leaving tomorrow's instructions broken (a classic *Fixes that Fail* trap). Yet if you let an agent rewrite its own prompt after every failure, you'll get rule bloat and quiet drift away from your goals.

Look at the two outer feedback loops at the bottom of the Bounded Autonomy diagram above:

* **Loop 2 - Cross-run `11/20` eval-trend self-adaptation (`helpers/eval_trends.py`):** Every evaluated run logs normalized critique themes into a bounded **20-run sliding window** per agent. Each run gets **at most one vote per theme** so a draft that retries three times doesn't count as four separate failures. When the same theme appears in **`>= 11/20` runs** outside a **10-run cooldown**, `gpt-6.2-sol` drafts one short instruction addendum (`<= 400` characters, capped at **20 active rules per agent**). Deterministic guards check the proposed rule against Owner Goals and existing addendums (and it can never replace an `owner_feedback` rule). Accepted rules save with full provenance and post an in-app alert with one-click **Acknowledge** and **Revert Rule** buttons.
* **Loop 3 - Single-turn owner steering (`FeedbackProvider`):** Whenever you want to adjust tone or focus yourself, you can drop one plain-English note on any story, site, podcast, or draft action. `FeedbackProvider` routes your note to the right agent, checks for conflicts or goal drift, writes an auditable addendum, and replies with one paragraph explaining what will change next.

One important limit belongs right beside these loops. Deterministic validators prove structural rules, and `Microsoft-Decision-1.1` filters obvious relevance misses, though agreement between a validator and an evaluator is not proof of truth. A well-cited deck can still pitch the wrong commercial angle for a sensitive renewal. That is why you should treat the gate as a reliable screening floor ahead of human judgment, not as a substitute for reading before you click approve.

Also note a provenance boundary on quotes. Because our offline containers enforce `OUTSIDE_IN_ALLOW_DIRECT_INTERNET=false` and Web IQ doesn't hand back raw source HTML pages at ingest time, we can't mechanically diff quotes against live HTML. Marking every excerpt `"quoted by agent from source"` beside the clickable primary URL keeps that limit visible to every reader.

## Enforcing Trust Boundaries in Private Microsoft Foundry

Code validators hold up even better when your cloud network enforces the same split. In **Private Foundry Stock-and-Loop**, an offline workflow doesn't merely promise to stay off the Internet; the tool bindings and VNet rules block it.

* **Online discovery stays isolated to News Scout and Trusted Source Scout.** Both call **Microsoft Web IQ** via the Foundry Responses API `web_search` tool on `gpt-6.2-sol` over the Foundry Private Endpoint (Entra Managed Identity, zero API keys). Our Phase 0 lab tests inside private ACA confirmed a hard cap of **100 domains** per `filters.allowed_domains` call (101 returns HTTP `400`). So `web_search_client.py` automatically chunks trusted domains at `<= 100`, requests `include=["web_search_call.action.sources"]`, tracks `tool_usage.web_search.num_requests`, and drops any claim missing a native `url_citation` annotation on a trusted domain. Open companion searches send non-trusted domains strictly to the separate **Companion Candidate Queue**, never to the Evidence Ledger.
* **Synthesis and action drafting stay strictly offline inside `deny-internet-outbound`.** Research Author talks only to Azure Blob Storage and the offline **Foundry IQ** Blob Knowledge Base (`outside-in-blob-ks` and `outside-in-research-kb` with `text-embedding-3-large`) for prior-story links (`story_parent_id`). `ActionAgent` talks only to Azure Blob Storage and builds real files locally with `python-pptx`, `python-docx`, RFC 5545 `.ics` (CRLF and 75-octet folding), RFC 5322 `.eml` (`X-Unsent: 1`, auto-attaching companion `.pptx` or `.docx` files from the same review), Teams `.md`, and zero-script SharePoint `.html`. Zero `web_search` bindings and zero direct Internet egress.
* **Default-on private observability lets you audit every gate.** Setting `enable_foundry_tracing = true` exports Microsoft Agent Framework workflow spans, `web_search` sweeps, validator rejections, and `Microsoft-Decision-1.1` decisions over Azure Monitor Private Link Scope (AMPLS) into **Microsoft Foundry Portal -> Tracing** while preserving `_FoundryEnrichmentSpanProcessor`.

Here is the compliance caveat from **ADR-002** (`docs/ARCHITECTURE.md`) that you will want in your own security review. Even though API traffic stays on the Microsoft Foundry Private Endpoint, queries sent to **Microsoft Web IQ** via Responses API `web_search` **leave the Azure compliance boundary** for server-side web search processing. You should keep Owner Goals strictly non-confidential (never put customer-private or internal-only data in discovery goals). Offline Research Author synthesis and `ActionAgent` drafting stay 100% inside your private Azure boundary.

## What's Next

Once you trust what your agents draft, the next question is operational. How can you keep six persistent workflows running calmly for months inside a private VNet without managing separate cron jobs, hitting 30-second HTTP timeouts, or tripping over concurrency bugs?

In [Part 3 - The Architecture of Calm Enterprise Agents](03-architecture-of-calm-enterprise-agents.md), we'll look at Loops, Stocks, and Flows, why we deleted `infra/jobs.tf` for 5 native Microsoft Foundry Routines, how dual-protocol Hosted Agents beat the 30-second timeout in non-blocking background mode, and how local PowerShell CI gates verify everything behind Private Link.

## References

* [Technical Pattern: Bounded Autonomy (`docs/PATTERN_BOUNDED_AUTONOMY.md`)](../PATTERN_BOUNDED_AUTONOMY.md)
* [Deterministic Action Validator (`agents/src/outside_in_agents/helpers/action_validator.py`)](../../agents/src/outside_in_agents/helpers/action_validator.py)
* [Deterministic Citation Validator (`agents/src/outside_in_agents/helpers/citation_validator.py`)](../../agents/src/outside_in_agents/helpers/citation_validator.py)
* [Eval-Trend Self-Adaptation Loop (`agents/src/outside_in_agents/helpers/eval_trends.py`)](../../agents/src/outside_in_agents/helpers/eval_trends.py)
* [ADR-002: Web IQ Discovery & Compliance Boundary (`docs/ARCHITECTURE.md`)](../ARCHITECTURE.md#3-adr-002-web-iq-discovery-via-microsoft-foundry-responses-api-web_search)

