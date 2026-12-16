# R3 Test Brief: Foundry BYO-AKS hosted-agent parity gate

**Disposition:** public-safe hypothesis; test outputs may become microsoft-internal or customer-private
**Attempt:** att-fd5569572606

## Falsifiable hypothesis

A workload-specific parity gate will identify more accurate BYO-AKS fit decisions than an approval based only on "hosted agents on AKS" or the overall preview label.

## Test design

Use isolated or synthetic workloads in an authorized test subscription and, only if available, a non-production AKS cluster. Compare fully managed hosting with BYO-AKS across:

1. container deployment and release;
2. private HTTPS tools and customer egress policy;
3. Entra identity and role assignments;
4. session snapshot and customer-managed key behavior;
5. source-code deployment versus container deployment;
6. publishing to Teams or Microsoft 365 Copilot;
7. session diagnostics and ports;
8. standalone Terraform and Azure Developer CLI deployment;
9. public-IP egress observation in supported and known-regional-network fixtures;
10. features released after the December 4, 2026 matrix baseline.

## Measured gates

- workload fit: pass/fail for each required capability;
- false-positive approval count;
- false-negative rejection count;
- unsupported-feature discovery before deployment;
- region/network surprise count;
- IaC parity;
- identity and egress policy parity;
- time to reach a disposition;
- confidential trace or configuration exposure.

## Pass condition

A recommendation may say "fit," "blocked," or "needs a different hosting mode" only when every hard requirement has a dated Microsoft source and an isolated test outcome. Preview gaps must remain preview gaps; no result may infer GA or independent security assurance.

## Disconfirming checks

- BYO-AKS availability may differ by region, subscription, cluster configuration, or Microsoft rollout.
- The feature matrix's "Available" status is not an independent reliability or security benchmark.
- Fully managed hosting may remain preferable for workloads that require unsupported BYO-AKS features.
- Regional public-egress behavior must be measured, not inferred from documentation alone.

## Primary sources

- Microsoft Learn, "Hosted agent on your own AKS cluster (preview)," updated 2026-12-03: https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agent-own-aks
- Microsoft Learn, "Feature availability and limitations (preview)," updated 2026-12-12: https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agent-own-aks-feature-availability
