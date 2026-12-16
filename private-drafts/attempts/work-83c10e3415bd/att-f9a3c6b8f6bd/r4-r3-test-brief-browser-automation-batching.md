# R3 Test Brief: Browser Automation Batching Versus Step-by-Step Tools

**Checked:** 2026-12-16
**Data class:** public-safe
**Private-preview status:** Test only GA core behavior; do not enable preview VNet, proxy, profile, secret, or Web Bot Auth features unless separately authorized and provisioned.

## Falsifiable hypothesis

For bounded, repetitive browser workflows, a reviewed batched Playwright action sequence will reduce tool calls and wall time without reducing task success or increasing unintended actions, compared with separate browser MCP tool calls.

## Minimum test design

1. Use a fixed public or synthetic local web application with no credentials or sensitive data.
2. Run matched tasks through step-by-step browser tools and batched Playwright scripts.
3. Include one nominal form, one validation-error recovery, and one page-state change.
4. Keep model, workspace, browser version, task text, and timeout fixed across arms.
5. Enable Live View and require approval at each consequential write or submission step.
6. Disable code execution or preview capabilities except the reviewed batch being tested.

## Metrics

- Task success and verifier pass rate
- Browser tool calls
- Wall time
- Estimated cost
- Unintended navigation or write actions
- Human interventions
- Recovery success after a validation error
- Replay evidence completeness

## Acceptance gate

The batch arm wins only if it shows a meaningful reduction in tool calls or wall time while preserving task success and producing no increase in unintended actions or required interventions. Report confidence intervals and reruns; do not infer production savings from a smoke test.

## Disconfirmation

Reject the batching advantage if success falls, recovery becomes less observable, or batched scripts create larger blast radius than stepwise execution. If stepwise tools remain easier to interrupt and verify, favor them despite lower throughput.

## Sources

- Microsoft Learn, "Automate browser tasks with Foundry agents," updated 2026-12-16: https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/browser-automation
- Microsoft Learn documents Live View, Take control, batched actions, opt-in recording, and preview VNet/proxy/secret boundaries.
