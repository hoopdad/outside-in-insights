# Bounded Autonomy: How to Run Agentic Work Without Prompt-and-Pray

A recurring agent is easy to demonstrate. It is much harder to keep one useful after it runs unattended for weeks.

Bounded Autonomy is a technical pattern for that problem. It combines a hard runtime envelope, deterministic guardrails, durable state, independent evaluation, and feedback loops at different timescales.

## The failure starts after the demo

Most agent designs rely heavily on the model's instructions. The prompt says which tools to use, how to format an answer, and when to stop.

That is a weak basis for a system that may run hundreds of times. Models can vary, scheduled work can overlap, one bad item can block a queue, and the same authoring model can become a polite grader of its own output.

The pattern changes the control point. The runtime enforces the hard limits. Models operate inside those limits.

## Five structural choices

The first choice is a hard runtime envelope. Tool allowlists, network boundaries, work-unit limits, attempt budgets, distributed leases, and idle exits belong in code and infrastructure.

The second choice is deterministic verification before model judgment. Citation completeness, trusted domains, overlap checks, and numeric caps do not require a generative model. Code can make those checks repeatable.

The third choice is durable state. Evidence, developments, candidates, instructions, and audio should pass between workflows through bounded stocks. Atomic writes and leases keep concurrent runs from overwriting shared state.

The fourth choice separates the author from the evaluator. The authoring model produces the work. An independent decision model grades format, goal alignment, language, and instruction compliance.

The fifth choice uses nested feedback loops.

## Three loops, three speeds

Inner repair handles today's draft. When a deterministic check or evaluator rejects a result, the exact critique returns to the author. The repair loop stops after four cycles and can fail closed.

Trend adaptation handles recurring mistakes. Evaluated runs feed a bounded 20-run stock. A theme that appears in 11 of the latest 20 runs, outside an anti-oscillation cooldown, can trigger a small live instruction change.

Human steering handles changing priorities. The owner can submit plain-language guidance. A feedback workflow checks it for conflicts and redundancy, saves it as an auditable addendum, and explains what should change next.

These loops solve different problems. The first fixes the current artifact. The second addresses the recurring cause. The third changes the system's direction over time.

## The anti-patterns it removes

Bounded Autonomy is deliberately built against several familiar patterns.

- Prompt-and-pray hides safety in probabilistic behavior.
- Runaway loops make retries and token cost the default instead of an exception.
- Fixes that Fail patches today's output while leaving tomorrow's root cause unchanged.
- Self-grading lets the same model act as both author and critic.
- Unbounded queues let one poison item block healthy work.
- Human-on-the-loop becomes a bottleneck only if every output needs approval.

The system stays autonomous while it remains inside its envelope.

## The trade-offs are real

The pattern adds latency. Code checks and independent evaluation can take seconds or minutes. It also costs more design up front: rubrics, state schemas, backoff rules, quarantine behavior, and owner notifications are all work.

That work buys a steadier operating model. One work unit at a time creates predictable progress. Deterministic checks remove obvious failure modes before model evaluation spends a call. A four-cycle ceiling guarantees termination.

## Try the pattern at the right boundary

This pattern is useful for unattended background work with real business, compliance, or downstream risk. It is less useful for a cheap one-off brainstorm or an interactive copilot where a person reviews every answer.

The code and architecture are documented in [Bounded Autonomy](https://github.com/hoopdad/outside-in-insights/blob/main/docs/PATTERN_BOUNDED_AUTONOMY.md) and the [Systems Thinking Design Philosophy](https://github.com/hoopdad/outside-in-insights/blob/main/docs/DESIGN_PHILOSOPHY.md).
