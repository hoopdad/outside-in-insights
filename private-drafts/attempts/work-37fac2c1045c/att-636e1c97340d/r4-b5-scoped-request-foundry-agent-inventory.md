# R4 Scoped Request: Verify Foundry custom-agent migration exposure

**Prepared:** 2026-12-16
**Attempt:** att-636e1c97340d
**Data classification:** public-safe for product guidance; inventory output may become microsoft-internal or customer-private
**Private-preview status:** no private-preview facts used

## Request

Using only authorized subscriptions and customer-approved scope, inventory existing Microsoft Foundry custom-agent registrations and determine whether the 2027 deprecation creates an actionable migration backlog.

## Required output

For each in-scope registration, record:

- Project and agent name
- Exact existing `gen_ai.agent.id`
- Connected Application Insights resource
- API Management gateway and invocation URL
- Authentication and authorization schema
- Whether a trace exists and whether external-agent registration is already present
- Current production-criticality and migration owner

## Execution guardrails

- Do not delete or unregister custom registrations.
- Do not remove or modify API Management APIs.
- Do not infer customer exposure solely from public documentation.
- Classify inventory outputs as microsoft-internal or customer-private where applicable.
- Preserve the original invocation route during any test or migration.

## Fulfillment decision

Create a customer or executive briefing only if at least one authorized in-scope custom-agent registration is confirmed. If none is confirmed, record the inventory as a no-exposure result rather than a migration alert.

## Primary sources

- Microsoft Learn, "Manage existing custom agents in Microsoft Foundry Control Plane," updated 2026-12-16: https://learn.microsoft.com/en-us/azure/foundry/control-plane/register-custom-agent
- Microsoft Learn, "Migrate custom agents to external agents in Microsoft Foundry," updated 2026-12-16: https://learn.microsoft.com/en-us/azure/foundry/control-plane/migrate-custom-to-external-agent
