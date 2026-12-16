# Business Pattern: Outside-in Insights to Action

> **Audience:** Executives, Product Managers, and Solution Architects  
> **Umbrella Theme:** *Persistent, Proactive Agents for Enterprise Business Processes — Human-led, agent-operated workflows that turn external signals into decision-ready next actions at enterprise scale.*  
> **Layer:** 1 — Business Pattern (see the [Pattern Guide](PATTERNS.md) for how this connects to [Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md) and [Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md))

Most companies run on inside-out reporting. Your dashboards track yesterday's revenue and this morning's operational queue. That tells you how well your internal machine is running right up until a regulator rewrites the rules, a secondary peril reshapes loss ratios, or a competitor shifts the market.

Even teams that fix external monitoring usually stall at the **last mile**: someone reads a great morning brief, agrees it matters, and then loses two days turning it into a client deck, an actuarial sensitivity memo, a compliance redline, or a cross-functional review meeting.

**Outside-in Insights to Action** closes that entire loop. It is a business pattern for **persistent, proactive agents** that turn curated external signals into claim-verified briefs, commute-ready audio recaps, and **role-specific prepared actions with real downloadable work products** waiting for human approval.

*From External Signal to Decision-Ready Action: Agents Prepare. People Decide.*

![Outside-in Insights to Action Business Pattern showing Owner Goals and Curated Trust Boundary flowing through Continuous Sweep, Offline Synthesis, Multi-Depth Delivery, Stage 4 Prepared Actions awaiting HITL Approval, and the Owner Steering Loop](https://github.com/hoopdad/writings/blob/main/linkedin/outside-in-insights/resources/presentation/docs/assets/pattern-outside-in-insights-ignite.png?raw=true)

*Notice how the pattern treats trust, offline isolation, and human approval as first-class business steps. External discovery stays anchored to your goals and vetted sources, both synthesis and action preparation run strictly offline, and every prepared action pauses in `Awaiting Approval` before touching a workspace.*

---

## Where the Name Comes From

"Outside-in Insights" builds on **Outside-In Strategy**, formalized by Wharton's George S. Day and Duke's Christine Moorman (*Strategy from the Outside In*, 2010), alongside advisory **Outside-In Analysis**, **Market Sensing**, and Gartner's **Continuous Intelligence**. Traditional Outside-In strategy is an episodic consulting project or an analyst fire drill before an offsite. **Outside-in Insights to Action** translates that discipline into an always-on **human-led, agent-operated** operating model: continuous sensing, claim-level verification, multi-depth reading and audio, proactive action preparation with **human-in-the-loop (HITL) by design**, and direct single-turn owner steering.

---

## Why Persistent, Proactive Preparation Beats Noisy Alerts and Reactive Chat

When teams try to track and act on external change, they usually fall into one of two dead ends — noisy keyword feeds or prompt-driven chat sessions. Here is how **Outside-in Insights to Action** changes the operating rhythm:

| Dimension | Noisy Alerts & Link Dumps | Reactive AI Chat | Persistent, Proactive Agents (*Outside-in Insights to Action*) |
| --- | --- | --- | --- |
| **Trigger** | Raw keyword match floods inboxes | Waits for a busy person to think of a prompt | Runs continuously on a calm daily and weekly cadence against stated Owner Goals |
| **Sourcing Trust** | Recycled press releases and thin blogs | Blended web snippets; hard to audit | Curated trusted `allowed_domains` boundary + strictly offline synthesis & action drafting |
| **Proof & Citations** | Unstructured URLs | Smooth prose that breaks under executive scrutiny | Sentence-level citations (`C1`, `C2`...), clickable trusted links, `"quoted by agent from source"` |
| **Last-Mile Work** | Zero — reader starts from a blank slide or email | One-off text pasted manually across apps | Stage 4 prepares real `.pptx`, `.docx`, `.ics`, `.eml`, Teams `.md`, and SharePoint `.html` drafts per role |
| **Human Control** | Manual triage & inbox fatigue | Prompt-by-prompt micromanagement | **HITL by design:** drafts wait in `Actions Already Taken` (`Awaiting Approval`); single-turn steering tunes future runs |

---

## The Business Problem It Solves

1. **Inside-out tunnel vision.** Analytics budgets monitor internal KPIs while external shifts arrive late through forwarded links or surprise customer questions.
2. **Alert fatigue mixed with blind spots.** Keyword alerts drown leaders in recycled press releases, so the one regulatory ruling or market move that actually mattered slips past everyone.
3. **Unverified AI summaries nobody will quote.** One fabricated stat or blended rumor in an executive meeting destroys trust in an intelligence tool permanently.
4. **One-size-fits-all length.** Long memos lose executives who have ninety seconds between calls, while short bullets leave product, risk, and legal leads without the nuance and primary sources they need.
5. **The reading-to-action gap.** Even trusted intelligence stalls when every department still has to build decks, proposals, compliance memos, outreach emails, and conflict-free meetings from scratch.

---

## The Solution Pattern: Four Stages Plus Owner Steering

Look at the diagram above from left to right. We structured **Outside-in Insights to Action** around seven business rules spanning four operational stages and a direct return rail.

### 1. Start From Stated Owner Goals

Everything begins with plain-language **Owner Goals** (for example, tracking regulatory solvency legislation, catastrophe modeling shifts, or AI governance rules in your industry). Every step downstream — what gets searched, which candidate sites merit screening, how stories get ranked, what enters the weekly podcast, and which roles deserve prepared actions — checks itself against your stated goals.

### 2. Draw a Curated Trust Boundary

Signal quality jumps when you separate **trusted sources** from **candidate sources**:

- Active sweeps gather evidence strictly from your curated list of trusted domains (such as `.gov` regulators, verified primary corporate sites, and vetted industry publications).
- When a sweep notices an unfamiliar domain alongside a real story, that domain lands in a separate **Companion Candidate Queue** for vetting — never directly in your Evidence Ledger.
- Before a candidate earns trust, it is screened for goal relevance, AI-generated filler ("AI slop"), and copied text (anchored by a deterministic plagiarism floor). Even when you opt to trust outbound links from a respected site, automatic trust stops at one hop (`depth <= 1`) and a strict per-parent cap (`<= 10` promotions/parent).

### 3. Stage 1 & Stage 2 — Separate Continuous Sweep From Strictly Offline Synthesis

Splitting discovery from synthesis is what makes executives comfortable quoting the briefs:

- **Stage 1 (Continuous Sweep)** checks your trusted sources against each Owner Goal on a steady cadence and saves claim-level evidence with exact URLs and excerpts.
- **Stage 2 (Offline Synthesis — Isolated from Internet)** cannot touch the web at all. It reads only the verified Evidence Ledger and your archive of prior developments, groups overlapping reports into coherent **Developments**, links updates to prior coverage (`story_parent_id`) so you see how a story evolved, and ranks importance by weighing **breadth of impact** alongside **novelty** (`0.6 x breadth + 0.4 x novelty`).

If a fact is not sitting in the verified Evidence Ledger from a trusted source, it cannot appear in your brief.

### 4. Enforce Claim-Level Provenance

Every factual sentence in a brief maps back to at least one verified evidence record from a trusted source, with source title, reported date, clickable URL, and a verbatim excerpt labeled `"quoted by agent from source"`. Any brief with an unverified factual claim fails deterministic validation before a reader ever sees it.

### 5. Stage 3 — Deliver at the Reader's Depth (Plus Weekly Audio)

Every published development renders across four instant views of the same verified evidence:

- **2 Sentences:** Scan the core shift in ten seconds between calls.
- **2 Paragraphs:** Pick up business context and immediate impact in under a minute.
- **2 Pages:** Read the structured full brief when a topic hits your roadmap, treaty, or policy register.
- **References:** Inspect every supporting claim, quote, trusted source link, and prior-story connection in one tab.

Each week, a **Weekly Audio Briefing** re-ranks the week's developments to the **Top 7** (`novelty x breadth`), adds a citation-validated **"Trends to Watch"** closer, and renders a commute-ready spoken broadcast with rotating regional Neural HD / `MAI-Voice-2.1` hosts and explicit spoken transitions between stories.

### 6. Stage 4 — Proactive Role-Specific Prepared Actions & Real Work Products (HITL by Design)

Intelligence earns its keep when it removes blank-page friction for the people accountable for acting on it (see the full specification in [`docs/DESIGN_PERSONA_ACTION_AGENT.md`](DESIGN_PERSONA_ACTION_AGENT.md)):

- **High-Signal Eligibility:** An offline **Action Agent** evaluates only high-signal published stories (`is_top_story_of_day` OR `importance >= 65` OR `novelty >= 70` OR `breadth >= 70`) and weekly *Trends to Watch* segments — staying quiet (`relevant=false`) when a story warrants no action for a role.
- **Strictly Offline & Claim-Grounded:** Just like synthesis, action preparation has zero Internet or `web_search` access. Every slide, memo section, email claim, and advisory paragraph cites verified evidence IDs carried straight from the published story or trend.
- **Real, Downloadable Work Products:** Rather than dumping generic chat text, the agent builds genuine, ready-to-use files completely offline: **`.pptx`** briefing/pitch decks, **`.docx`** proposals and memos, **`.ics`** conflict-free weekday calendar invitations, **`.eml`** Outlook drafts (`X-Unsent: 1`, auto-attaching companion `.pptx`/`.docx` deliverables), Microsoft Teams **`.md`** posts, and self-contained SharePoint **`.html`** advisories.
- **Human-in-the-Loop (HITL) Approval Before Commit:** Prepared drafts land in the **`Actions Already Taken`** workbench clearly tagged **`Awaiting Approval`** with rich inline previews and downloads. Nothing sends, books, posts, or publishes until a human reviews it, optionally edits inline (regenerating the real binary artifact atomically), and clicks **Approve** to commit into the workspace.

### 7. Close the Loop With Low-Friction Single-Turn Owner Steering

Your priorities shift faster than software releases. Drop a single plain-English note on any **article, trusted site, podcast episode, or prepared action** ("focus more on commercial property underwriting impact" or "keep Compliance Council decks to five slides"). That single-turn note is checked against Owner Goals and existing rules, saved as an auditable live addendum, takes effect on the next run, and returns a one-paragraph explanation of how future outputs will change.

---

## Concrete Value Story: Crestline Specialty Insurance (3 Personas)

To prove Stage 4 end to end without exposing real customer data, this repository models a fictional specialty carrier — **Crestline Specialty Insurance** (`crestline-ins.example`) — with three fixed leadership personas and realistic simulated Microsoft 365 workspaces (Outlook Mail, Teams Chat, Outlook Calendar, SharePoint). When a verified regulatory, catastrophe, or market development publishes, the **same evidence base** produces distinct, decision-ready deliverables tailored to each role:

| Persona & Role | Workspace Channels & Mandate | Decision-Ready Actions Prepared (Awaiting HITL Approval) |
| --- | --- | --- |
| **Elena Vance**<br />Commercial Account Executive | `#commercial-sales-desk`, `#underwriting-broker-sync`<br />*Grow & retain mid-market commercial property, parametric, cyber, and fleet accounts with brokers and underwriting.* | Account pitch deck (`.pptx`) for an exposed renewal (e.g., parametric wind/flood gap), commercial coverage proposal (`.docx`), client/broker outreach `.eml` with the deck attached, conflict-free customer briefing invite (`.ics`), and Teams pricing/capacity ping. |
| **Marcus Thorne, FCAS**<br />Chief Risk & Actuarial Lead | `#actuarial-cat-modeling`, `#reinsurance-treaty-war-room`<br />*Protect combined ratio across catastrophe severity, secondary perils, reinsurance treaties, reserves, and actuarial AI models.* | Reserve & catastrophe sensitivity memo (`.docx`), Reserve Committee executive deck (`.pptx`), SharePoint actuarial advisory (`.html`), Treaty/Claims review invite (`.ics`), and war-room Teams alert or CFO/broker email (`.eml`). |
| **Priya Nair, JD**<br />VP, Regulatory & Compliance Counsel | `#regulatory-watch-legal`, `#ai-governance-council`<br />*Translate NAIC bulletins, state DOI rate rulings, AI governance mandates, and solvency legislation into enforceable controls.* | Compliance gap analysis & policy redline memo (`.docx`), AI Governance Council briefing deck (`.pptx`), SharePoint regulatory advisory (`.html`), Underwriting/Audit outreach `.eml`, alignment meeting invite (`.ics`), and `#ai-governance-council` Teams brief. |

Every deliverable reads as natural business work product — zero "hypothetical" or "demo" meta-language — and stays paused at `Awaiting Approval` until Elena, Marcus, or Priya approves or edits it.

---

## Where This Pattern Travels Well (and Where It Doesn't)

Executive insurance intelligence and action preparation are only our reference workload. You can apply **Outside-in Insights to Action** anywhere external facts move faster than manual research and trust + human sign-off matter more than raw speed:

- **Regulatory Horizon Scanning & Compliance Prep:** Watch `.gov` rule proposals and enforcement actions, then prepare policy redlines and council decks for legal review.
- **Commercial Account & Renewal Intelligence:** Track earnings, filings, and sector risks affecting strategic accounts, then stage account briefs and outreach drafts for AEs.
- **Supply-Chain & Geopolitical Risk Watch:** Monitor port notices, trade rulings, and regional alerts, then stage contingency memos and supplier check-in invites.
- **Technical Standards & Research Monitoring:** Synthesize newly published standards or security advisories and stage engineering impact notes for architecture review.

**Skip this pattern when:**

- You need **sub-second automation** (live trading or outage paging). Vetting, offline synthesis, and HITL approval deliberately trade raw latency for provenance and accountability.
- Your question is **purely internal** (warehouse inventory or ERP numbers). Standard BI solves inside-out reporting better.
- You are running **transactional customer chat** (order status or support tickets). Those belong to interactive workflows wired to systems of record.

---

## Executive & Product Scorecard

Track five plain signals to verify your **Outside-in Insights to Action** operating model is delivering value:

| Signal | What Healthy Looks Like | Early Warning Sign |
| --- | --- | --- |
| **Signal-to-Noise Discipline** | Readers open the daily top story and weekly audio; quiet periods stay quiet and low-relevance roles receive zero forced actions. | Briefs pad slow days with filler or flood personas with generic tasks. |
| **Zero-Friction Verification** | Anyone challenged in a meeting clicks **References** (or a deck/memo citation) and lands on the primary trusted source in seconds. | Citations break, point to aggregators, or don't match claims in briefs or artifacts. |
| **Action Readiness & HITL Quality** | Personas approve or lightly edit prepared `.pptx`/`.docx`/`.ics`/`.eml` drafts straight into their workflow; zero unauthorized commits occur. | Drafts require heavy rewriting, miss real contacts/channels, or conflict with open calendar slots. |
| **Low Steering Effort** | Business owners spend minutes a week tuning coverage, sourcing, or action style via single-turn feedback. | Tuning requires engineering tickets, pull requests, or multi-turn prompt debugging. |
| **Actionable Continuity** | Updates link cleanly to prior coverage ("Story update") and connect across daily briefs, weekly audio, and downstream actions. | Every day reads like isolated amnesia with no thread across weeks. |

---

## Next Step

An intelligence-to-action business pattern looks simple on a slide until six persistent agents run unattended every day and start preparing real decks, emails, and calendar invites. Next, read **[Technical Pattern: Bounded Autonomy](PATTERN_BOUNDED_AUTONOMY.md)** to see the server-side control envelopes, two-stage deterministic + decision quality gates, HITL commit boundaries, and three nested feedback loops that keep persistent agents accurate, bounded, and safe. Then inspect **[Implementation Pattern: Private Foundry Stock-and-Loop](PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md)** for the concrete Microsoft Foundry and private Azure blueprint.
