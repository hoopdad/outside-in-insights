# Outside-in Insights: Turn External Change into Decision-Ready Evidence

This article starts with a problem that is easy to recognize in practice. An organization can have dashboards for yesterday's revenue, queues for today's work, and alerts for the latest market event, but still miss the external shift that changes the plan.

The Outside-in Insights pattern connects three parts that are usually separate: a stated set of owner goals, a continuously refreshed evidence ledger, and delivery that gives each reader the amount of detail they need.

## Start with the problem, not the model

Inside-out reporting tells you how well the internal machine is running. It does not tell you when a regulator, competitor, supplier, or new technology changes the game.

The raw Internet does not solve that problem by itself. Keyword alerts produce noise. Generic summaries lose their source trail. An AI summary that cannot name the primary source and support each fact is difficult to quote in an executive meeting.

We needed a working pattern that could watch external sources, keep the evidence separate from the synthesis, and let the owner steer priorities without filing engineering tickets.

## What changes in the pattern

The pattern starts with Owner Goals. Each goal becomes a discovery facet, so search and ranking stay connected to what the organization actually cares about.

News Scout runs against a curated trust boundary. It sweeps trusted domains and emits claim-level evidence records. A claim includes a source, a citation, a verbatim quote, and a reported publication date. Open companion search can discover new sources, but discovered domains enter a candidate queue rather than the evidence ledger.

Research Author works strictly offline. It clusters evidence from multiple sources, links related developments to prior coverage, and drafts two sentences, two paragraphs, two pages, or a References view. Every factual sentence must map to an evidence record.

The owner can then give single-turn guidance on sources, coverage, tone, or a specific brief. Feedback Provider routes that guidance to the relevant agent and turns accepted changes into auditable live instructions.

## The useful delivery boundary

This is one of the parts that makes the pattern practical. The evidence is the same, but the reader's moment determines the depth.

An executive can read the two-sentence view while moving between meetings. A product manager can use the two-paragraph context to decide whether a roadmap assumption changed. An architect can open References and inspect the primary sources. A weekly audio recap provides a separate catch-up format.

That is not four unrelated products. It is the same source-grounded development delivered at four depths.

## A screenshot of the working system

The Today's News view shows a ranked development with breadth and novelty signals, a four-depth reader, and References.

![Today's News live view](../screenshots/03-todays-news-light-mode-live.jpg)

The References view keeps the source trail visible instead of hiding it behind a summary.

![Claim-level references view](../screenshots/07-article-references-attribution.jpg)

## Where it applies

Outside-in Insights travels well to regulatory horizon scanning, competitive intelligence, supply-chain risk watch, standards monitoring, and account preparation. It is not the right pattern for sub-second operations, purely internal reporting, or transactional customer support.

The point is not to replace analysts or planners. It is to give them a continuously maintained evidence base and fewer low-value hunts for source material.

## What to try next

Read the full [Outside-in Insights business pattern](https://github.com/hoopdad/outside-in-insights/blob/main/docs/PATTERN_OUTSIDE_IN_INSIGHTS.md). Then identify one information stream that currently changes a roadmap or risk register. Define its owner goals and its trusted sources before adding an agent.
