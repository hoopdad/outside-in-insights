# R3 Test Brief: External-Agent Registration Migration Parity

**Prepared:** 2026-12-16
**Data class:** public-safe test design; use synthetic traces and non-production resources only.
**Private-preview status:** No private-preview source used. Do not depend on Insights-to-Optimizer preview for the core test.

## Lead

Microsoft's public migration guide says existing Foundry Control Plane custom agents can be registered as external agents while retaining the same OpenTelemetry agent ID, runtime, API Management gateway, invocation URL, authentication, and policies. External registration itself does not proxy or block traffic. That distinction makes migration parity measurable rather than a documentation-only checklist.

## Falsifiable hypothesis

For an existing, synthetic external runtime, registering its telemetry as an external agent while preserving its API Management route will maintain request-path behavior and provide equivalent trace continuity for seeded single- and multi-turn interactions, without changing gateway authentication or policy decisions.

## Bounded experiment

In an isolated test project with a synthetic agent and synthetic prompts:

1. Record a baseline through the existing gateway route, including request success/failure, auth and policy outcomes, stable `gen_ai.agent.id`, trace/span counts, tool/model spans, and multi-turn conversation attributes.
2. Create the external-agent registration using the existing telemetry ID, without changing the runtime, gateway, route, authentication, policies, or tool permissions.
3. Replay the same seeded interactions through the same gateway URL and compare request-path and trace outcomes.
4. Run trace-based evaluation on the synthetic traces; include single-turn cases and multi-turn cases with and without the required conversation attributes to verify the documented boundary.

Do not unregister the original registration or delete the API Management API. Do not route production traffic, capture real prompt content, or use tools with production side effects.

## Measures and gates

- Gateway request completion and error rates; authentication and policy decisions must be unchanged.
- Trace continuity: matching agent ID, trace count, relevant model/tool spans, and trace-to-interaction mapping.
- Evaluation eligibility and completion for individual interactions and multi-turn conversations.
- Missing/partial-span rate and instrumentation effort needed to meet the documented semantic conventions.

Pass only if the existing request route and its enforcement remain unchanged and the expected synthetic traces can be evaluated. Fail or stop on any route/policy change, identity mismatch, missing trace coverage that prevents evaluation, or need for production content/side effects. Report sample size and project/SDK constraints; do not generalize a synthetic result into a customer outcome.

## Disconfirming checks

- External-agent registration is a telemetry association, not a gateway replacement; preserving Foundry visibility does not prove equivalent gateway enforcement.
- Multi-turn evaluation requires stable conversation IDs and the required message attributes; registration alone is insufficient.
- Trace ingestion depends on connected Application Insights, correct identity, and valid instrumentation. Registration does not backfill old traces.
- Optimizer runs are outside this test because the Insights-to-Optimizer flow is preview and can execute agent tools.

## Primary sources

- Microsoft Learn, [Migrate custom agents to external agents](https://learn.microsoft.com/en-us/azure/foundry/control-plane/migrate-custom-to-external-agent), updated 2026-12-16.
- Microsoft Learn, [Manage existing custom agents in Microsoft Foundry Control Plane](https://learn.microsoft.com/en-us/azure/foundry/control-plane/register-custom-agent), updated 2026-12-16.
- Microsoft Learn, [Register external agents for observability and evaluation](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/register-external-agent), updated 2026-12-16.
