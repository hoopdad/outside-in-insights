When an agent starts drafting real `.pptx` decks, `.docx` memos, `.ics` calendar invites, and `.eml` drafts on its own schedule, an LLM judge by itself won't save you.

Asking a probabilistic model to check URL allowlists, verify real contact addresses, do calendar overlap math, or block accidental meta-demo phrasing ("in this hypothetical scenario...") is slow and still fails at the worst moments.

In Part 2 of the Outside-in Insights series, I walk through why we put boring, network-free Python validators directly in front of `Microsoft-Decision-1.1`:

- `citation_validator.py` verifies every factual sentence against real trusted-domain evidence IDs before any brief reaches evaluation.
- `action_validator.py` checks workspace recipients, Teams channels, SharePoint libraries, conflict-free weekday calendar slots (`08:00` to `18:00 UTC`), payload shape, and zero forbidden meta-demo leakage before staging an artifact.
- A deterministic 5-gram shingle overlap floor (`>= 45%` forces high plagiarism risk) runs ahead of `Microsoft-Decision-1.1` when vetting candidate sites, and the classifier cannot waive it.

Once Python clears the floor, `Microsoft-Decision-1.1` grades the judgment calls code can't check (role relevance, goal fit, language, and active addendums) across at most 4 cycles, failing closed if cycle 4 still misses. Recurring failure themes feed a bounded `11/20` eval-trend loop with a 10-run cooldown and one-click Revert.

Just as important, we pair those validators with physical isolation: offline Research Author and ActionAgent have zero `web_search` or Internet bindings inside a `deny-internet-outbound` private VNet, while ADR-002 candidly notes that News Scout's Web IQ queries leave the Azure compliance boundary so Owner Goals must stay non-confidential.

Part 2 includes real Python excerpts from `action_validator.py` and the full architecture walkthrough in `hoopdad/outside-in-insights`. Which invariants are you still asking an LLM to check that plain code could verify in two milliseconds?

