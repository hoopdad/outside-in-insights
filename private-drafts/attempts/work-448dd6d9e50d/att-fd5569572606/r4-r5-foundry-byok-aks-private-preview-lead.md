# R4 Grounded Lead: Foundry hosted agents on customer-owned AKS

**Checked:** 2026-12-16
**Data class:** public-safe
**Private-preview status:** public preview; no microsoft-internal or customer-private source used
**Disclosure:** private drafting material; publication requires normal review

## Executive lead

Microsoft has opened a bring-your-own-AKS option for Microsoft Foundry hosted agents. The option keeps Foundry as the management and invocation plane but makes the customer responsible for AKS nodes, networking, firewalls, private endpoints, identities, role assignments, storage, and capacity.

This creates a credible governed edge for enterprises that need agent workloads inside an existing Kubernetes boundary. It is not a parity promise: Microsoft’s dated feature matrix excludes or differs on several production-relevant capabilities.

## What changed

- Customer-operated AKS can run container-based Foundry hosted agents while Foundry retains deployment and invocation management.
- Microsoft and customer responsibilities are explicitly divided: Microsoft manages Foundry service APIs, deployment of Foundry-managed components, and service health; the customer manages cluster operations, network controls, identities, storage, registry, capacity, and agent monitoring.
- The preview supports established hosted-agent scenarios, but feature releases after December 4, 2026 default to "not verified" for BYO-AKS until parity is assessed.

## Customer significance

The option may suit customers who already operate AKS and require customer-managed identities, networking, storage, and application monitoring. The useful decision is where operational control has value and whether the workload depends on a preview gap.

Do not sell BYO-AKS as a production-ready substitute for fully managed hosting. The primary documentation is preview guidance, and the feature matrix identifies unsupported or materially different behaviors.

## Material caveats

- The preview does not support direct publishing to Microsoft 365 Copilot or Microsoft Teams, source-code deployment, session diagnostic commands or ports, Azure Policy egress governance, Microsoft Copilot harness in Agent Service, startup memory snapshots, or a private skill catalog.
- BYO-AKS has known public-network traffic behavior in Japan West, Poland Central, Switzerland West, UK West, and West Central US, even with custom virtual-network egress enabled.
- Secret-backed header values and other guardrail details differ from fully managed hosting.
- Session snapshots use customer storage; Microsoft manages content and can delete or change the format without notice under the documented hosted-agent design.
- Terraform deployment through Azure Developer CLI is not supported for BYO-AKS; standalone Terraform remains supported.
- A new feature after December 4, 2026 is not covered by the matrix until Microsoft marks it verified.

## Why this matters now

The December 2026 primary documentation changes the private delivery question from "Can Foundry agents run on AKS?" to "Which customer-controlled hosting features are ready enough for a named architecture?" The answer depends on workload, region, network, identity, publishing, storage, and IaC requirements rather than a single preview label.

## Primary sources

- Microsoft Learn, "Hosted agent on your own AKS cluster (preview)," updated 2026-12-03: https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agent-own-aks
- Microsoft Learn, "Feature availability and limitations (preview)," updated 2026-12-12: https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agent-own-aks-feature-availability
- Microsoft Foundry Blog, "What's new in Microsoft Foundry | Ignite 2026," 2026-11-24: https://devblogs.microsoft.com/foundry/whats-new-in-microsoft-foundry-ignite-2026/

## Disconfirming checks

The source establishes documented preview status and feature scope. It does not establish customer ROI, regional reliability, security assurance, or independent production adoption. Foundry-managed and customer-managed responsibilities are a support model, not a security certification.

## Suggested draft angle

"The right question for Foundry on AKS is not whether Microsoft can deploy an agent to Kubernetes. It is whether the customer's required publishing, identity, network, storage, and automation features are all supported in the same preview. Start with a feature matrix and a regional/network parity test, not a blanket production migration."
