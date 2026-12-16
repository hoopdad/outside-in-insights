# R4 Grounded Lead: Foundry external-agent migration is now a dated delivery action

**Prepared:** 2026-12-16
**Attempt:** att-636e1c97340d
**Data classification:** public-safe
**Private-preview status:** no private-preview facts used

## Executive finding

Microsoft Foundry Control Plane can no longer accept new custom-agent registrations, and existing custom-agent registrations are scheduled for deprecation on May 7, 2027. Microsoft directs existing owners to add an external-agent registration while preserving the existing OpenTelemetry identity and API Management invocation route.

## Why it matters

This is a migration of observability and governance registration, not a runtime replacement. External-agent registration does not host, proxy, or invoke the agent. Teams that mistake it for a gateway migration could break invocation or lose trace continuity.

## The practical migration boundary

- Preserve the exact existing `gen_ai.agent.id` as `OTEL_AGENT_ID`.
- Keep the existing Foundry project and connected Application Insights resource.
- Register the external agent against the project endpoint.
- Keep the original custom-agent registration and API Management API in place.
- Send normal requests through the original gateway and authentication mechanism.
- Verify the agent responds, SDK readback preserves the telemetry ID, and traces appear under the external agent.

Do not delete or unregister the original custom-agent registration or API Management API as part of migration.

## Caveats

External-agent registration is for evaluation and observability continuity. It does not provide runtime hosting or gateway-based blocking. The migration guide applies to existing custom agents; the absence of a custom registration alone does not establish exposure.

## Primary sources

- Microsoft Learn, "Manage existing custom agents in Microsoft Foundry Control Plane," updated 2026-12-16: https://learn.microsoft.com/en-us/azure/foundry/control-plane/register-custom-agent
- Microsoft Learn, "Migrate custom agents to external agents in Microsoft Foundry," updated 2026-12-16: https://learn.microsoft.com/en-us/azure/foundry/control-plane/migrate-custom-to-external-agent

