# R5 Grounded Lead: Foundry Is Retiring a Control-Plane Registration, Not the Agent Runtime

**Prepared:** 2026-12-16
**Source data class:** public-safe
**Disclosure:** Private draft lead; public publication and customer-specific recommendations require normal review.
**Private-preview status:** No private-preview sources used; Insights-to-Optimizer is public preview and should not be presented as production-ready.

## Working headline

Microsoft Foundry is moving custom-agent registrations to an external-agent model—but the gateway and runtime remain yours to operate.

## Draft angle

Foundry Control Plane stopped accepting new custom-agent registrations and will deprecate existing ones on May 7, 2027. The replacement is narrower than a runtime migration: external-agent registration lets Foundry match OpenTelemetry traces to an agent and evaluate those traces, while the agent continues running on its existing host.

For existing Control Plane custom agents, Microsoft's migration guide says to keep the same telemetry identity, API Management gateway, invocation URL, authentication, and policies. External registration does not proxy traffic or provide gateway-based blocking. That makes the useful planning question: **which control belongs to the observability plane, and which must remain in the request path?**

## Caveats and counter-evidence

- The May 7, 2027 date applies to agents registered as **custom agents in Foundry Control Plane**, not all custom-built agents or all hosted agents.
- External registration alone does not create traces or backfill historical telemetry. Correct OpenTelemetry identity and Application Insights configuration are prerequisites; multi-turn evaluation needs conversation IDs and required message attributes.
- Insights and multi-turn evaluation are GA per Microsoft's Ignite product update, but the Insights-to-Optimizer workflow is preview. Microsoft warns that optimization can execute tools and recommends read-only permissions or isolated resources.
- The official Learn migration guide, not the practitioner walkthrough, is the source for exact preservation and deprecation requirements.
- This is a product-scope signal, not evidence that any particular organization has affected deployments or will achieve better outcomes.

## Public primary sources

- Microsoft Learn, [Manage existing custom agents in Microsoft Foundry Control Plane](https://learn.microsoft.com/en-us/azure/foundry/control-plane/register-custom-agent), updated 2026-12-16.
- Microsoft Learn, [Migrate custom agents to external agents](https://learn.microsoft.com/en-us/azure/foundry/control-plane/migrate-custom-to-external-agent), updated 2026-12-16.
- Microsoft Learn, [Register external agents for observability and evaluation](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/register-external-agent), updated 2026-12-16.
- Microsoft Foundry Blog, [What's new in Microsoft Foundry | Ignite 2026](https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-ignite-2026/), published 2026-11-24.
- Microsoft Learn, [Fix insights with agent optimizer](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/optimize-agents-from-insights), updated 2026-12-16.
- Microsoft Foundry Blog, [How Microsoft Foundry observes, evaluates and improves your agents, wherever they run](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/how-microsoft-foundry-observes-evaluates-and-improves-your-agents-wherever-they-/4581511), published 2026-12-15.

**Disclosure boundary:** All claims in this lead derive from public sources. The draft stays private until Mike approves any public use; no private Roadmap facts, customer data, or private experiment results are included.
