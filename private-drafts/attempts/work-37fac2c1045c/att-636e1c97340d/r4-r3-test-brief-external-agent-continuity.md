# R4 Test Brief: External-agent migration continuity

**Prepared:** 2026-12-16
**Attempt:** att-636e1c97340d
**Data classification:** public-safe
**Private-preview status:** no private-preview facts used

## Falsifiable hypothesis

A migration checklist that preserves the exact `gen_ai.agent.id`, existing API Management route, authentication, and telemetry resource will reduce invocation failures and trace discontinuity compared with a registration-only migration.

## Experiment

Use an isolated synthetic external agent and connected Application Insights resource.

### Control arm

Register the external agent with a newly generated or display-name-derived agent ID and verify only portal registration success.

### Treatment arm

Copy the exact existing `gen_ai.agent.id` from a recent trace, register against the Foundry project endpoint, preserve the API Management URL and authentication, and verify normal invocation.

## Measure

- Invocation success and response equivalence
- Trace continuity before and after registration
- SDK readback of the exact telemetry ID
- Gateway/authorization errors
- Time to identify and recover from a broken migration

## Disconfirming checks

- Some implementations may already encode a stable identity elsewhere.
- Trace ingestion delay may make continuity appear absent during short tests.
- Access-role differences can dominate migration failure.
- A synthetic result may not reproduce customer-specific gateway policies.

## Stop or adopt criterion

Adopt the treatment checklist if it demonstrably preserves invocation and trace identity in repeated isolated runs. Stop or revise if trace continuity cannot be measured reliably or if gateway and authentication checks are the only real failure modes.

## Primary sources

- Microsoft Learn, "Migrate custom agents to external agents in Microsoft Foundry," updated 2026-12-16: https://learn.microsoft.com/en-us/azure/foundry/control-plane/migrate-custom-to-external-agent
- Microsoft Learn, "Manage existing custom agents," updated 2026-12-16: https://learn.microsoft.com/en-us/azure/foundry/control-plane/register-custom-agent

