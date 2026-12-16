# R4 Outside-in Finding: Foundry Custom-Agent Control-Plane Transition

**Checked:** 2026-12-16
**Data class:** public-safe
**Disclosure:** Private research note; publication or customer-specific use requires normal review.
**Private-preview status:** No private-preview source used. The Insights-to-Optimizer workflow is public preview; see caveats.

## Executive finding

Microsoft Foundry Control Plane no longer accepts new custom-agent registrations and is deprecating existing custom agents on **May 7, 2027**. Microsoft directs teams to register external agents for Foundry evaluation and observability, but this is not a runtime or gateway replacement: external registration links OpenTelemetry traces to Foundry, while the existing API Management gateway and invocation route must remain in place.

The practical shift is a two-part migration: move the Foundry-side registration to the external-agent model while preserving the separately operated agent, gateway, URL, authentication, and policies. Do not equate this date with the retirement of all custom-built agents or the separate hosted-agent backend migration.

## What changed and why it matters

- **New registrations are closed.** Microsoft Learn says custom agents in Foundry Control Plane are deprecated on May 7, 2027, and instructs new integrations to use external agents.
- **External registration is an observability/evaluation link, not an execution path.** Foundry stores registration metadata and matches traces by a stable `gen_ai.agent.id`; it does not host, invoke, proxy, or provide gateway-based blocking for the external runtime.
- **Existing control remains separate.** The migration guide explicitly says to preserve the same OpenTelemetry agent ID and keep the API Management gateway, invocation URL, authentication, and policies unchanged. It warns not to unregister the original custom agent or delete the API Management API.
- **Evaluation can use production traces.** The external-agent guide supports trace-based evaluation; multi-turn evaluation requires stable conversation IDs and the required message attributes. Insights and multi-turn evaluation are listed as GA in Microsoft's Ignite 2026 product update.
- **Safety boundary remains material.** Insights-to-Optimizer is preview, without an SLA and not recommended for production. Optimization runs may execute agent tools even if no candidate is promoted; Microsoft says to use read-only permissions or isolated test resources.

This is a time-bounded architecture and inventory signal, not evidence that Mike or a customer currently has an affected registration. The public source covers only agents registered as **custom agents in Foundry Control Plane**; it does not establish exposure for arbitrary custom code, hosted agents, or other integration types.

## Disconfirming checks and limitations

- The transition is not a blanket agent-runtime shutdown: the documented migration retains the existing runtime and API Management invocation route.
- External-agent registration does not replace API Management policies or act as a gateway. Any team relying on gateway enforcement must preserve and verify that route separately.
- Trace evaluation depends on correct OpenTelemetry instrumentation, stable agent identity, connected Application Insights, and required conversation attributes. Registration alone does not create or backfill traces.
- The Learn pages describe the documented public-cloud flow; project, region, permissions, SDK, and feature availability still need verification for a real deployment.
- The canonical private Foundry Roadmap revision, daily diff, and item-level disclosure tags remain unverified in the previously recorded source-health check. This finding uses public documentation only and makes no private-Roadmap claim.
- The product update is not an independent adoption study or benchmark. It establishes feature scope and status, not customer outcomes or savings.

## Source register

All sources below are public Microsoft product documentation or announcements, checked 2026-12-16:

1. Microsoft Learn, [Manage existing custom agents in Microsoft Foundry Control Plane](https://learn.microsoft.com/en-us/azure/foundry/control-plane/register-custom-agent), updated 2026-12-16. States the May 7, 2027 deprecation, closure of new registrations, existing gateway role, and that migration must not delete the original registration/API.
2. Microsoft Learn, [Migrate custom agents to external agents](https://learn.microsoft.com/en-us/azure/foundry/control-plane/migrate-custom-to-external-agent), updated 2026-12-16. Specifies preserving the OpenTelemetry ID, runtime, API Management gateway, invocation URL, authentication, and policies.
3. Microsoft Learn, [Register external agents for observability and evaluation](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/register-external-agent), updated 2026-12-16. Documents telemetry registration, trace-based evaluation, and trace identity/conversation requirements.
4. Microsoft Foundry Blog, [What's new in Microsoft Foundry | Ignite 2026](https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-ignite-2026/), 2026-11-24. Lists external-agent registration, Insights, and multi-turn evaluation as GA.
5. Microsoft Learn, [Fix insights with agent optimizer](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/optimize-agents-from-insights), updated 2026-12-16. Labels the workflow preview and warns that evaluation may run production-capable tools.
6. Microsoft Foundry Blog, [How Microsoft Foundry observes, evaluates and improves your agents, wherever they run](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/how-microsoft-foundry-observes-evaluates-and-improves-your-agents-wherever-they-/4581511), published 2026-12-15. Practitioner demonstration of an in-Foundry and external agent; its feature claims were checked against the Learn sources above.

## Routing recommendations

- **R5:** Draft a private, source-grounded explanation of the distinction between an external-agent observability registration and the agent's runtime/gateway. Keep the May 7, 2027 date scoped to Foundry Control Plane custom-agent registrations.
- **R3:** Run an isolated, synthetic parity check of trace continuity and gateway enforcement before/after an external-agent registration migration; do not alter production assets.
- **B5:** Inventory only Mike-controlled Foundry Control Plane custom-agent registrations and report whether any require a migration plan before May 7, 2027. Do not infer customer exposure or make changes.
