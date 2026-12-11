# Plan: Rebuild discovery around Web IQ (via Foundry `web_search`) with claim-level provenance

## Problem

The app's "Web IQ" today is the **Foundry IQ `web` knowledge source** (Bing Custom Search) queried through
Azure AI Search `retrieve`. News Scout polls **1 site/min**, asks for the top 3 hits for a generic query,
never sends a time window, and the per-site domain is only a text hint (not a filter). Results are
LLM-summarized (not verbatim), `published_at` falls back to crawl time, and each page becomes its own
brief. Nothing clusters multiple pages about the same development.

Microsoft Web IQ (GA, Ignite 2026) is now the engine behind Foundry's `web_search` tool in the
Responses API. Called directly on a Responses request (not via a toolbox), it supports
`filters.allowed_domains`, agentic multi-search with reasoning models (search / open_page /
find_in_page), and returns `url_citation` annotations. Traffic stays on the Foundry private endpoint;
Web IQ runs server-side.

## Confirmed goals (from Q&A)

| Decision | Choice |
|---|---|
| What "new" means | Most important new developments across trusted sites, ranked; missing a minor page is OK |
| Provenance | **Critical, claim-level**: every factual claim has a `url_citation` to a trusted domain + a short model-extracted verbatim quote; uncited / non-trusted-only claims are dropped |
| Unit of reading/ranking | A **development** (topic cluster) synthesized from all new pages about it |
| Network path | Foundry Responses API `web_search` tool (Web IQ-powered), no new egress |
| Discovery/synthesis split | Keep it: News Scout (online) emits an **evidence ledger**; Research Author (offline) clusters + writes from the ledger only |
| Discovery cadence | **Daily sweep per goal facet** (`goals[]` entries) across ALL trusted domains, last 24h |
| Novelty | Industry-first (first-of-its-kind), not "new to user" |
| Impact | Industry breadth (today's definition) |
| Weekly podcast | Week's developments re-ranked at week end by novelty x breadth, plus a closing "trends to watch" segment |
| New-source discovery | Open companion search per facet; cited non-trusted domains become Trusted Source Scout candidates, never evidence |

## Target flow

```mermaid
flowchart LR
  G[Owner goals[] = facets] --> NS
  TS[Trusted Sites = allowed_domains] --> NS
  subgraph Online[Online - News Scout, daily per facet]
    NS[Responses API + web_search\nallowed_domains, reasoning model] --> L[(Evidence Ledger\nclaim + quote + url_citation)]
    NS --> OC[Open companion web_search\nno domain filter]
    OC --> C[(Candidate domains)]
  end
  C --> TSS[Trusted Source Scout]
  TSS --> TS
  subgraph Offline[Offline - Research Author, Storage + Foundry IQ only]
    L --> CL[Cluster into Developments\n+ link to prior story via Foundry IQ]
    CL --> W[Write 2 sentences / 2 paragraphs / 2 pages\nevery sentence -> evidence ids]
    W --> V[Deterministic citation validator\n+ Decision-1.1 eval]
    V --> R[Rank: novelty x breadth\nTop Story of the Day]
  end
  R --> UI[Today's News + References tab]
  R --> P[Weekly re-rank -> Podcast\n+ trends to watch]
```

## Design details

### 1. Facet sweep (News Scout)
- One Responses API call per facet using the existing `/openai/v1/` client (already used in
  `foundry_llm.py`): `tools=[{"type":"web_search","filters":{"allowed_domains":[...trusted...]}}]`,
  reasoning model (`gpt-6.2-sol`), reasoning effort configurable (default medium).
- Prompt asks for developments **published or materially updated since `{window_start}`**
  (24h + small overlap). There's no freshness parameter, so the window is prompt-enforced and
  newness is enforced on our side by deduplicating against the ledger (URL plus a hash of the claim).
- Output: structured JSON `evidence[]` (claim, verbatim quote, url, title, reported date or
  "unknown", development hint). **Code guardrails** (not LLM): keep a record only if (a) its URL
  appears in the response's `url_citation` annotations and (b) its domain is in the trusted list
  (normalized, subdomain-aware). Drop everything else.
- Chunk `allowed_domains` across calls if the trusted list exceeds the tool's limit (limit TBD in spike).
- Scheduling: keep the existing per-minute tick, lease and round-robin machinery, but the unit
  is **one facet per run with a 24h facet cooldown**. Idle ticks stay clean no-ops. This bounds how
  long each job runs, since agentic search can take minutes. Capture
  `tool_usage.web_search.num_requests` on every run for cost tracking.

### 2. Open companion search (feeds Trusted Source Scout)
- After a facet sweep, one unrestricted `web_search` on the facet's top development hints.
  Cited domains that are not trusted or blocked go to the candidate queue
  (`CandidateInspectionRecord`). **They are never written to the evidence ledger.**
- Trusted Source Scout consumes this queue alongside today's outbound-link candidates. Its existing
  vetting, auto-approval rules, depth cap and per-parent cap are unchanged.

### 3. Evidence ledger and developments (new models + storage)
- `EvidenceRecord`: id, facet, claim, quote (labeled model-extracted), url, title, domain, site_id,
  reported_published_at, first_seen_at, sweep_run_id, search queries used.
- `Development`: id, facet(s), title, evidence_ids, status (pending_draft/drafted/failed/quarantined),
  story_parent_id (earlier development it updates), first_seen_at, last_updated_at.
- `ResearchArticle` gains optional `development_id`, `claims[]` (sentence → evidence ids) and
  `story_parent_id`. Old CrawlItem-based articles stay readable.

### 4. Research Author (offline; Storage + Foundry IQ only)
- **Clustering pass** (one unit per completed sweep): group new evidence into developments. Merge
  across facets and with developments from the last ~48h. Use Foundry IQ (research KB) to link
  each development to prior coverage as a story update (`story_parent_id`). This linking does not
  affect the novelty score.
- **Drafting pass** (one development per run, FIFO, with the existing backoff and quarantine): write
  2 Sentences / 2 Paragraphs / 2 Pages. Every factual sentence references ≥1 evidence id. The
  References tab lists each claim with its quote, URL, title, domain and reported date.
- **Deterministic citation validator** (code) runs before Decision-1.1 eval. Every factual sentence
  maps to existing evidence ids, every evidence id resolves to a trusted URL, and there are no
  orphaned ids. A failure sends the draft back to the author (counts toward the 4-cycle limit).
  Update the eval rubric to match.

### 5. Ranking
- Keep the Decision-1.1 `score_importance` definitions: novelty = industry-first, breadth =
  industry-wide, importance = 0.6·breadth + 0.4·novelty. Scoring now applies to a development.
  Top Story of the Day = the highest-ranked development of the day.

### 6. Weekly podcast
- Replace the one-story-per-day inflow with an **end-of-week selection**: re-rank the week's
  developments and take the top 7 (stock stays bounded). Add a closing "trends to watch" segment,
  written offline from those developments with the same citation rules. Voice rotation, transitions,
  retention and the MP3 pipeline are unchanged.

### 7. API / UI
- References tab: per-claim citations with quote and source link. A development shows all of its
  source pages. Add a "Story update" badge linking to the earlier development.
- Trusted Sites: "Include in Web IQ" now means "included in `allowed_domains`". Update labels and
  copy to match.

### 8. Retire the Foundry IQ web knowledge source for the scouts
- Scouts stop calling `outside-in-web-kb` and `outside-in-web-iq`. Keep the blob knowledge source
  and research KB for the Research Author. Remove or mark obsolete the web KS provisioning, settings
  and health checks. Update job crons and descriptions in `infra/jobs.tf` and `variables.tf`.

### 9. Docs
- README (agents, Web IQ description, cadences), ARCHITECTURE (new ADR: Web IQ via Foundry
  `web_search`. Note that data sent to Web IQ leaves the Azure compliance boundary, per Microsoft
  docs; note admin policy can disable web search), DESIGN_PHILOSOPHY (stocks and flows: Evidence
  Ledger stock, Development stock, weekly selection).

## Phase 0: lab spike (gate before building)
Run a throwaway script against the lab Foundry account and confirm:
1. `web_search` works from the private ACA environment through the Foundry private endpoint, and no
   Azure Policy blocks it.
2. `gpt-6.2-sol` supports `web_search` and reasoning effort in the Responses API.
3. The `allowed_domains` size limit and subdomain matching (e.g., `www.` vs apex).
4. Whether the Responses API can return the full list of sources consulted, not just the cited ones.
5. Rough request count and cost per facet sweep (`tool_usage.web_search.num_requests`).
If (1) fails, stop and revisit the networking decision. The fallback is narrow egress to `api.microsoft.ai`.

## Risks / notes
- [Unverified] Quotes are model-extracted. Web IQ through Foundry doesn't return source passages,
  and we have no page fetch, so we can't mechanically check that a quote is verbatim. Label it in the
  UI as "quoted by agent from source." An optional later add-on: a second `find_in_page` check for
  top-ranked developments only.
- The time window is prompt-enforced, and source dates can be missing. Being "new" is enforced by
  deduplicating against the ledger, not by a date filter.
- Web IQ ranks by relevance, so coverage isn't exhaustive (accepted per goals).
- Local dev: the facet sweep needs a real Foundry endpoint. Tests use a fake Responses client.

## Validation
- Unit tests using a fake Responses client: annotation parsing, the trusted-domain and citation
  guardrails, deduplication, facet cooldown, companion-candidate routing, clustering inputs and
  outputs, the citation validator (pass/fail cases), and weekly re-ranking.
- Run `pwsh -NoProfile -File .\scripts\Invoke-LocalCI.ps1`.
