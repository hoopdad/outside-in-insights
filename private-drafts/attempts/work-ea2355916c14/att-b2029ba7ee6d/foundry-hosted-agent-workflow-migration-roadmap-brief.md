# Private Roadmap Brief: Hosted Agents and Workflow Migration

**Audience:** Microsoft practitioners planning or operating agent workloads in Foundry

**Bottom line:** Foundry now has two separate migration tracks that are easy to confuse. Hosted agents need to move to the refreshed agent runtime and protocol model. Declarative workflows are retiring on December 1, 2026. Neither change should be treated as permission to ignore the separate Foundry IQ and package-supply-chain advisories.

## What changed

### 1. Hosted agents: the original preview runtime is not being upgraded in place

The 2026-12-05 migration guide says the initial public-preview hosting backend is retiring. Existing deployments on the old backend were not migrated automatically. The old backend was supported only until August 20, 2026, so the guide is now a redeployment guide, not a future-tense planning note.

The refreshed model changes more than a hosting package. It introduces:

- session-based isolation and automatic compute lifecycle;
- protocol libraries instead of framework-specific adapters;
- a dedicated Microsoft Entra identity for each agent;
- dedicated agent endpoints rather than a shared project endpoint;
- REST coverage for agent, version, session, and file operations; and
- automatic infrastructure provisioning, with storage declared through capability settings.

The practical migration is to inventory deployed agents, choose the Agent Framework, LangGraph, or custom/BYO path, update code and protocol packages, remove retired CLI commands, assign resource access to the agent identity, update `azure.yaml` or SDK calls, redeploy, and verify the active version. A container or protocol change is not evidence that the downstream RBAC and invocation behavior are correct.

The guide’s main caution is concrete: initial-preview deployments will not appear to have been transformed safely just because the project or SDK has moved forward. Rebuild and redeploy them using the latest model.

**Primary source:** [Migrate hosted agents to the latest version - Microsoft Foundry](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/migrate-hosted-agent-preview)  
**Source note:** Microsoft Learn page retrieved December 15, 2026; its current technical content includes the migration checklist and explicit August 20, 2026 old-backend support end.

### 2. Declarative workflows: December 1, 2026 is a feature retirement, not an overnight deletion of YAML

Microsoft Foundry is retiring declarative workflows on December 1, 2026. The visual designer and in-portal workflow execution are not supported after that date. Microsoft’s migration guidance directs teams to Microsoft Agent Framework for new development and describes three broad paths for existing work: Agent Framework declarative YAML or code-first orchestration, Azure Logic Apps for a low-code canvas, or direct A2A connections.

Before retirement, export the workflow YAML and preserve the original definition. Test the current version, convert it to Agent Framework code as a starting point, then compare branching, variables, tools, model connections, human approvals, and failure behavior against the original. The generated code does not deploy or prove parity.

One important distinction is that retirement of the declarative workflow experience does not retire code-based orchestration in hosted agents. YAML workflow definitions can also continue to run when deployed as a hosted agent through the current hosting model, but that is a supported migration/hosting pattern—not a reason to leave a visual Foundry workflow untouched.

**Primary sources:**  
- [Use and migrate declarative agent workflows with Microsoft Foundry Toolkit](https://learn.microsoft.com/en-us/azure/foundry/how-to/develop/vs-code-agents-workflow-low-code)  
- [Build a workflow in Microsoft Foundry](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/workflow)

**Source note:** Both pages state the December 1, 2026 retirement and identify Microsoft Agent Framework for new workflow development. Local VS Code conversion is a review and migration aid, not a parity guarantee.

### 3. Managed Foundry IQ: public-preview access, not a single global release switch

On November 18, 2026, Microsoft announced a managed Foundry IQ resource for every Foundry project, with limited preview access and a plan to roll the experience out broadly in December 2026. The managed resource lets a project create knowledge bases and ground agents without provisioning a separate Foundry IQ or Azure AI Search service.

Teams that want to reuse existing search indexes, define custom schemas, or operate existing indexing pipelines can still bring their own Foundry IQ/Azure AI Search resource. The public announcement does not eliminate service dependencies or prove that every tenant, region, or project is eligible at the same moment.

The operational test is narrower than “add knowledge to an agent.” Verify permissions and source boundaries, confirm that a supported knowledge source becomes active, ask one document-grounded question and one unanswerable question, and verify that the returned citations support the conclusion. Evidence quality is not an infrastructure feature; it is still a workflow acceptance criterion.

**Primary source:** [Foundry IQ: Now managed for you in every Foundry project](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/foundry-iq-now-managed-for-you-in-every-foundry-project/4573316)  
**Caveat:** This is a limited preview announcement. Microsoft states rollout to all projects is planned for December 2026, so availability should be treated as eligibility- and region-dependent until the target project proves it.

## Separate incident advisory: compromised `agent-framework` releases

This is a package-compromise issue, not a product or workflow-retirement signal.

On November 17, 2026, unauthorized releases `agent-framework` 1.26.1 and 1.26.2 were published to PyPI. Microsoft says neither package came from the Agent Framework repository, that both contained credential-stealing code and were removed from PyPI, and that 1.26.0 and earlier, `.NET` packages, and Semantic Kernel were not affected.

The malicious packages add Python startup hooks that can execute without an application importing Agent Framework. If either version was installed, Microsoft’s advisory directs teams to treat the environment as compromised: isolate it, rebuild from a clean image, rotate credentials reachable from it, and review cloud and CI/CD audit logs from November 17 onward. Pinning a clean version is appropriate for an environment that never installed the affected releases, but it is not a substitute for rebuild and credential rotation after exposure.

**Primary sources:**  
- [Microsoft Agent Framework repository update](https://devblogs.microsoft.com/agent-framework/microsoft-agent-framework-repository-update/)  
- [GitHub Advisory GHSA-764m-3ppc-5m73](https://github.com/advisories/GHSA-764m-3ppc-5m73)

**Caveat:** Search lockfiles, pip output, CI logs, container images, caches, and internal mirrors; package removal does not remove copies already downloaded or cached.

## Recommended actions for the next operating cycle

1. **Inventory hosted agents.** Identify deployments created before April 2026 or that use `azure-ai-agentserver-agentframework`, `azure-ai-agentserver-langgraph`, or initial-preview hosting APIs. Name an owner and list the framework, protocol, endpoint, Entra identity, downstream resources, and `azure.yaml`/SDK dependencies for each row.

2. **Export and test declarative workflows.** Save the original YAML before editing. Record one nominal, one branch/error, and one approval scenario. Confirm whether conversion to Agent Framework code, a hosted YAML deployment, Logic Apps, or A2A is the right destination.

3. **Redeploy hosted agents and test identity.** Update protocol packages and endpoints, assign least-privilege resource access to the dedicated agent identity, redeploy, and verify real downstream calls. A successful deployment status is the start of validation, not the end.

4. **Check package exposure before the next build.** Search for `agent-framework==1.26.1` or `1.26.2`, including caches and internal mirrors. If found, isolate and rebuild; if not, pin clean 1.26.0 or exact sub-package versions until the next approved update.

5. **Pilot Foundry IQ only where access is confirmed.** Choose a tightly bounded document set, test both answerable and unanswerable questions, verify source citations and permissions, and distinguish a managed-preview pilot from a general availability commitment.

## Source register

| Date | Source | Use |
|---|---|---|
| 2026-12-05 | Microsoft Learn: hosted-agent migration guide | Hosted-agent migration steps, changed architecture, and affected preview packages |
| 2026-12-01 | Microsoft Learn: workflow migration and retirement guidance | Declarative-workflow retirement and migration choices |
| 2026-11-18 | Microsoft Foundry Blog / Community Hub | Managed Foundry IQ announcement and preview access |
| 2026-11-17 | Microsoft Agent Framework repository update | Unauthorized agent-framework package releases and remediation |
| 2026-11-18 | GitHub Advisory GHSA-764m-3ppc-5m73 | Technical affected-version and indicator details |

*Data class: public-safe. This brief contains no customer names, tenant details, internal meeting information, screenshots, or credentials. It is ready for private review and should remain private until Mike approves the exact revision for use.*
