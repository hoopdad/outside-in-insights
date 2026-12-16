# Grounded Lead: Foundry Browser Automation Becomes an Enterprise Agent Workflow Primitive

**Checked:** 2026-12-16
**Data class:** public-safe
**Disclosure:** private draft; publication requires Mike's approval

## Executive finding

Microsoft Foundry's Browser Automation tool is generally available and now supports batched Playwright actions, Live View, Take control, opt-in session recording, and MCP-based browser operations. This moves browser automation from a public-site demonstration toward supervised operational workflows, but private-network access, browser proxying, profile reuse, secret stores, and Web Bot Auth remain preview features.

## What changed

- The tool is GA and is designed for applications with no API or an incomplete API.
- A batched action mode can reduce separate tool calls for repetitive multi-step browser work.
- Live View and Take control provide human intervention for sign-in, MFA, approval, or unexpected states.
- Session recording is opt-in and stored in the customer's storage account with RBAC.
- Private VNet injection, browser proxy, profile reuse, Key Vault secret management, and Web Bot Auth are preview or coming-soon capabilities.
- Microsoft cautions that agents can take unintended actions and recommends testing, monitoring, and human approval for consequential actions.

## Why it matters

The capability is credible for legacy-system, third-party form, customer-support, quality-assurance, and web-research workflows. The customer decision is no longer whether browser control exists; it is whether a workflow is safely bounded with approvals, isolated resources, data handling, and preview-feature eligibility.

## Caveats

GA of the core tool does not make adjacent networking or credential features GA. Browser code execution remains opt-in and should be enabled only for reviewed scenarios. Browser profiles and credentials may contain sensitive data. Web Bot Auth identifies legitimate automation but does not bypass security controls or solve every CAPTCHA.

## Primary sources

- Microsoft Learn, "Automate browser tasks with Foundry agents," updated 2026-12-16: https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/browser-automation
- Microsoft Foundry Blog, "What's new in Microsoft Foundry | Ignite 2026," 2026-11-24: https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-ignite-2026/
- Microsoft Foundry Blog, "Browser Automation Tool in Microsoft Foundry: Ignite'26 Announcements," 2026-11-18: https://devblogs.microsoft.com/foundry/browser-automation-tool-ignite/

## Suggested use

Prepare a practical private draft for practitioners that separates GA browser actions from preview enterprise controls and recommends a human-gated pilot using public or isolated test applications.
