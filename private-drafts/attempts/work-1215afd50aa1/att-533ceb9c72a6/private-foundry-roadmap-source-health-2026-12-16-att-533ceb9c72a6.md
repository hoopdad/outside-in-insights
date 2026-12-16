# Private Foundry Roadmap source-health check

- **Checked:** 2026-12-16 (America/New_York; exact private-collection timestamp not retrieved)
- **Attempt:** `att-533ceb9c72a6`
- **Work:** `work-1215afd50aa1`, revision 3
- **Classification:** `personal-private`
- **Status:** `blocked` for the requested canonical private Roadmap refresh

## Result

The canonical private Foundry Roadmap collection, its exact collection timestamp/revision, daily diff, and item-level disclosure classifications could not be verified in this attempt. No private Roadmap deltas or private-preview classifications are asserted. Public information was not used to reconstruct or reconcile the private inventory.

The request remains timely: this is a daily-change check with no stated expiry, and freshness matters for customer and practice decisions. This run expanded the access check to the visible Azure subscription, Foundry project, Search data plane, storage metadata route, WorkIQ discovery, and the independent public Learn page.

## Access evidence

1. **Foundry project discovery:** Azure CLI read-only ARM inventory found Foundry account `mike-foundry-swc-8341` and project `think-fast-wus3` in `mike-foundry-wus3-rg`. A Foundry knowledge-index listing against the project endpoint was denied by the MCP policy: `The connection to mike-foundry-wus3-8341.services.ai.azure.com is not allowed per policy` (`AntiSSRFException`). No direct-network or policy workaround was attempted.
2. **Azure AI Search:** The visible subscriptions include Search service `mike-search-swc-8341` in `mike-foundry-swc-rg`. Its read-only index listing exposed seven indexes, including `outside-in-blob-ks-index`; none was identifiable by its name as the canonical Roadmap collection. Read-only searches for “Foundry roadmap” and “daily diff” in that index returned unrelated research-evaluation artifacts and public-site-scout/news-scout records in the top results, not an attributable Roadmap collection revision. This limited search is not proof that no such source exists.
3. **Storage metadata:** Read-only container and blob-name listing for the associated `mikefoundryswc8341` storage account failed with: `The request may be blocked by network rules of storage account. Please check network rule set using 'az storage account show -n accountname --query networkRuleSet'.` No network rules were changed.
4. **WorkIQ:** `workiq agents list` could not silently authenticate. It returned MSAL `unknown_broker_error`, HRESULT `0xffffffff800703f0`. No interactive sign-in was initiated.
5. **Azure MCP credentials:** Search index inspection through the Azure MCP returned `401` because the chained Azure credential was unavailable; Azure CLI read-only Search index metadata and query operations did work. This does not resolve the Foundry project endpoint or storage access gap.

## Public-source check — kept separate

Microsoft Learn, [Hosted agent on your own AKS cluster (preview)](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agent-own-aks), accessed 2026-12-16, states that hosted agents on customer-managed AKS are currently in preview and describes the split between Foundry-managed agent service/orchestration and customer-managed AKS infrastructure. This is public documentation evidence for BYO-AKS preview only; it is not evidence of a private Roadmap entry, a private collection timestamp, or any private-preview item classification.

## Classification and follow-through

- **Private collection data class:** `personal-private`.
- **Roadmap item disclosure / private-preview status:** unverified; no item-level claims made.
- **Public BYO-AKS Learn confirmation:** `public-safe`; kept separate from private Roadmap status.
- **Deltas:** none verified from the canonical private source.
- **Next qualifying evidence:** an authorized read-only retrieval that returns an attributable collection owner/source, exact revision and timestamp, daily changes, and per-item disclosure status. Until then, do not infer private inventory from public sources.
