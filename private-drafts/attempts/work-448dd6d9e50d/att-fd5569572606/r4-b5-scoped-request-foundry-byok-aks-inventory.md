# R4 Scoped Request: Foundry BYO-AKS customer-fit inventory

**Checked:** 2026-12-16
**Data class:** public-safe request; outputs may become microsoft-internal or customer-private
**Private-preview status:** public preview only

## Requested action

B5 should determine whether any Mike-controlled customer or delivery opportunity is considering customer-owned AKS for Microsoft Foundry hosted agents. If so, build an inventory-only fit brief; do not deploy, modify, or provision any resource.

## Required dimensions

For each authorized candidate, capture only the fields needed for disposition:

- target region and whether it is one of the known regional networking caveat locations;
- existing AKS and private-network boundary;
- required publishing destination;
- required agent identity and Entra role model;
- required storage, snapshot, and CMK behavior;
- private-tool and egress requirements;
- required IaC mechanism;
- source-code deployment versus container image;
- session diagnostic or port needs;
- Microsoft Copilot harness or private skill catalog dependency;
- features released after the December 4, 2026 preview matrix baseline.

## Output

Return separate dispositions:

- `fit-under-preview-with-evidence`
- `blocked-by-preview-gap`
- `blocked-by-known-regional-networking-caveat`
- `prefer-fully-managed`
- `needs-r3-isolated-test`
- `no-action-or-out-of-scope`

Do not infer exposure or customer interest from the public feature announcement.

## Why this matters

BYO-AKS can be valuable for an organization that owns Kubernetes operations and expects to keep agent workloads in an established network and identity boundary. It can also create avoidable migration risk when a workload depends on an unsupported publishing, tool, storage, diagnostic, or IaC feature.

## Primary sources

- Microsoft Learn, "Hosted agent on your own AKS cluster (preview)," updated 2026-12-03: https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agent-own-aks
- Microsoft Learn, "Feature availability and limitations (preview)," updated 2026-12-12: https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agent-own-aks-feature-availability
