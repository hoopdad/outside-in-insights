# Building a Private Foundry Stock-and-Loop

A pattern is easier to reuse once the architecture maps onto real services and real boundaries.

Private Foundry Stock-and-Loop is the concrete Microsoft Foundry and Azure implementation behind Outside-in Insights. It combines private delivery, managed identity, hosted agents, durable stocks, native scheduling, and offline synthesis.

## The main architectural split

The browser reaches an Internal Azure Container Apps boundary that requires Microsoft Entra ID authentication. The SPA does not call Foundry directly. It calls a same-origin API, and the API invokes scoped hosted workflows or reads and writes storage.

Microsoft Foundry Routines trigger five dual-protocol hosted agents:

- News Scout
- Trusted Source Scout
- Research Author
- Podcast Producer
- Feedback Provider

Each workflow accepts one small unit of work at a time. Azure Blob Storage connects the workflows through explicit stocks instead of one long in-memory agent chain.

## Discovery and synthesis use different trust zones

News Scout and Trusted Source Scout use Microsoft Foundry Responses API `web_search` with curated domains. Foundry Web IQ can consult public web sources, while the application applies deterministic citation and trusted-domain checks before evidence reaches storage.

This boundary matters. Web search leaves the Azure compliance boundary. Owner goals or confidential data should not be sent to that service, and the architecture should disclose that condition in implementation reviews.

Research Author has no web tools. It reads Azure Storage and an offline Foundry IQ knowledge source to cluster developments and link prior coverage. Every factual sentence then passes a deterministic citation validator before an independent Microsoft Decision 1.1 evaluator grades the brief.

## Stocks make the flow visible

The Evidence Ledger holds verified claim-level records. The Companion Candidate Queue holds discovered domains that have not earned trust. The Development Stock holds clustered work waiting for drafting, backoff, or quarantine. The Podcast Stock holds the bounded weekly selection.

Those names matter because they describe state and responsibility. A candidate never silently becomes evidence. A failed development does not run forever at the front of the queue. A weekly podcast cannot grow without a retention boundary.

Optimistic ETag writes and distributed leases preserve state under overlapping routine ticks. Retention limits keep rule, notification, trace, and episode growth bounded.

## Microsoft services provide roles, not one magic agent

The implementation uses `gpt-6.2-sol` for reasoning and authoring, Microsoft Decision 1.1 for independent evaluation and source vetting, Foundry Speech for audio, Foundry Hosted Agents for runtime packaging, and Foundry Routines for native scheduling.

Azure Blob Storage provides durable state. Internal Azure Container Apps provide private delivery. Microsoft Entra ID and Managed Identity provide identity. Private Link and OpenTelemetry GenAI tracing provide network and run visibility.

This separation of roles makes the architecture easier to review. A model can make a probabilistic judgment, while code enforces a citation floor, runtime code enforces budgets, storage enforces state boundaries, and policy review decides whether external search is appropriate for the workload.

## The architecture has a clear compliance note

This implementation uses public web search for discovery. It therefore documents that Web IQ queries leave the Azure compliance boundary. It keeps confidential data out of web-search goals and keeps Research Author offline.

That distinction should be part of any adaptation. A private model endpoint and private Azure data plane do not make every public web query private.

## Start with the reusable chassis

Teams can keep the hosted-agent, routine, stock, evaluator, tracing, and private-delivery pattern while changing owner goals, source validators, ranking weights, and delivery channels.

The exact [implementation pattern](https://github.com/hoopdad/outside-in-insights/blob/main/docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md), [architecture blueprint](https://github.com/hoopdad/outside-in-insights/blob/main/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.png), and [architecture guide](https://github.com/hoopdad/outside-in-insights/blob/main/docs/ARCHITECTURE.md) are in the repository.
