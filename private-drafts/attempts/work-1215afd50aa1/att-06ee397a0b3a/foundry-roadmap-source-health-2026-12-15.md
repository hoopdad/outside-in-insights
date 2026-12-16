# Private Foundry Roadmap source-health check

**Status:** Blocked — the canonical private collection and its daily diff were not accessible through the read-only routes available in this attempt.
**Attempt:** `att-06ee397a0b3a`
**Work:** `work-1215afd50aa1`, revision 2
**Checked:** 2026-12-15 23:14 -05:00
**Requested source class:** `microsoft-internal`
**Report classification:** `personal-private` access evidence; separately labeled public documentation below

## Result

The private collection's exact timestamp, revision, owner, contents, daily-diff status, and item-level disclosure tags remain **unverified**. No private roadmap records were retrieved, so no private-roadmap deltas could be verified. This does not establish that the collection had no changes. No private-preview item is asserted or classified.

The missing source is not reconciled against public material. The earlier public roadmap diff in the workspace is not evidence of this private collection's inventory.

## Read-only source checks

- Azure AI Search service inventory returned `status=200` and `services=[]`; the check was repeated against the accessible subscription with the same result.
- Microsoft Foundry resource inventory succeeded, but did not return a project endpoint for the Roadmap collection. Foundry project command discovery failed before execution with `ChainedTokenCredential` unable to obtain a token: environment credentials were incomplete, Visual Studio/VS Code broker credentials unavailable, Azure CLI/PowerShell/Azure Developer CLI credentials unavailable, and interactive browser authentication unavailable. No interactive sign-in was attempted.
- A constructed Foundry project URL was rejected as an invalid project endpoint; it is not treated as evidence about the contents or health of any collection. No project name or endpoint was inferred.
- No relevant OneDrive, Foundry, Search, or project endpoint variables were configured in the current process.

These results establish a current access gap, not source absence or a collection timestamp. No Microsoft-internal roadmap content or customer-private data was accessed.

## Separate public confirmation — BYO-AKS

Microsoft Learn's public [Feature availability and limitations (preview)](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agent-own-aks-feature-availability) page was fetched on 2026-12-15. It says hosted agents on a customer-owned AKS cluster are currently in preview and describes BYO-AKS as an option where agents run on a cluster the customer owns. The article identifies December 4, 2026 as the preview comparison date; the fetch did not expose a page revision timestamp.

**Classification:** `public-safe`; feature status: **preview**. This confirms only the publicly documented BYO-AKS preview. It is not a private-roadmap delta, does not establish an internal/private-preview item, and must remain separate from the inaccessible collection.

## Resolution needed

Restore an authorized read-only route to the canonical collection or provide its exact document pointer and project endpoint. Then record the collection timestamp, source owner and revision, compare the daily diff, and preserve each item's Microsoft-internal/public/private-preview disclosure tag. Until that is available, do not claim a private roadmap refresh or substitute public sources for it.
