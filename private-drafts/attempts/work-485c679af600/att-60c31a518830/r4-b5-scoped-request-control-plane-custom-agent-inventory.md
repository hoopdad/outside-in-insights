# B5 Scoped Request: Check Foundry Control-Plane Custom-Agent Exposure

**Prepared:** 2026-12-16
**Data class:** personal-private; classify any discovered customer or Microsoft tenant details at ingestion.
**Public-source basis:** Microsoft Learn says new Foundry Control Plane custom-agent registration is closed and existing custom agents are deprecated on 2027-05-07.

## Request

Using authorized, read-only access, determine whether any **Mike-controlled** Foundry projects contain existing custom-agent registrations in the Foundry Control Plane. This is a distinct check from the older hosted-agent preview-backend migration and from general custom-built or hosted agents.

For each in-scope registration, report only the minimum needed for a decision: whether it is an existing Control Plane custom agent, whether its runtime uses an API Management gateway, whether it has a valid stable OpenTelemetry agent ID and Application Insights route, and what remains to confirm before a migration plan is actionable. If none are found, report no identified exposure and the inventory scope.

## Guardrails

- Do not inspect unrelated customer subscriptions or infer customer exposure.
- Do not create registrations, alter telemetry, change routes/policies, unregister agents, delete APIs, or migrate workloads.
- Keep any discovered customer-private or Microsoft-internal details in the corresponding restricted route; do not copy them into public-safe drafts.
- If existing access paths cannot verify the inventory, report the exact access gap rather than inferring that no assets exist or attempting a network-policy workaround.

## Decision value

The result will distinguish “no affected registration found” from an unverified inventory and, if an affected registration exists, give B5 a basis to track a scoped migration/verification plan before the public May 7, 2027 deprecation. No customer communication or production change is requested.

## Public primary sources

- Microsoft Learn, [Manage existing custom agents in Microsoft Foundry Control Plane](https://learn.microsoft.com/en-us/azure/foundry/control-plane/register-custom-agent), updated 2026-12-16.
- Microsoft Learn, [Migrate custom agents to external agents](https://learn.microsoft.com/en-us/azure/foundry/control-plane/migrate-custom-to-external-agent), updated 2026-12-16. The migration preserves the existing runtime and API Management invocation route; do not delete the original registration or API.
