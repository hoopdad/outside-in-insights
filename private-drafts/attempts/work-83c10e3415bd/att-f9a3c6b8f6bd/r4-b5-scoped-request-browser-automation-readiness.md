# B5 Scoped Request: Foundry Browser Automation Readiness Inventory

**Checked:** 2026-12-16
**Data class:** public-safe for source; resulting subscription, project, runtime, customer, and usage findings may be microsoft-internal or customer-private
**Create work:** true

## Request

Inventory Mike-authorized Microsoft Foundry projects for browser automation candidates and record whether the work can use GA browser actions or requires a preview enterprise capability.

## Required rows

For each authorized project or candidate workflow, record:

- Project/subscription ownership and environment
- Existing agent type and purpose
- Target application API status
- Need for VNet private access
- Need for browser proxy
- Need for profile reuse
- Need for Key Vault secret management
- Need for Web Bot Auth
- Human approval requirements
- Recording or retention requirement
- Current exposure of sensitive page or trace data
- Recommended pilot boundary

## Decision gates

Do not infer deployment or customer exposure from the public GA release. Mark a project as preview-dependent only when the project explicitly requires a preview capability. Report exact evidence and access gaps for each row.

## Remediation focus

For an eligible candidate, recommend an isolated or public test workflow first. Require Live View, a reviewed write boundary, least-privilege storage/RBAC, opt-in recording review, and explicit approval for consequential actions.

## Executive output

Return a boardroom-ready briefing that states the number of authorized candidates, preview-dependent candidates, blocked inventory gaps, recommended pilots, and the next decision owner. Do not include credentials, resource identifiers, or customer-private source text in the Executive Desk summary.

## Primary source

Microsoft Learn, "Automate browser tasks with Foundry agents," updated 2026-12-16: https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/browser-automation
