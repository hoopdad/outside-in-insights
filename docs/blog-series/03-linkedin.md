Getting six AI agents to run once on your laptop is easy. Leaving them running unattended for months inside a private enterprise Azure VNet - with zero Public IPs, zero API keys, and no separate scheduler - is where real engineering starts.

In Part 3 of the Outside-in Insights series, I share the operational architecture we shipped on Microsoft Foundry:

1. Retiring Azure Container Apps Jobs completely: we deleted `infra/jobs.tf` and moved all background triggers onto 5 native Microsoft Foundry Routines (`api-version=v1`, `*/5 * * * *` and `0 8 * * 0` UTC), with release verification asserting zero remaining ACA Jobs.
2. Beating Foundry Routines' 30-second HTTP timeout: active multi-chunk `web_search` sweeps, 4-cycle drafting passes, and neural Speech TTS runs routinely take 30 to 370 seconds. Our 6 dual-protocol Hosted Agents solve this on one codebase by serving `responses 2.0.0` in non-blocking background mode (`response.created` returns in under 100 ms via a deferred `TextResponse` callable) alongside synchronous `invocations 2.0.0` for interactive API calls.
3. Keeping queues calm over months: atomic Azure Blob stocks, ETag optimistic concurrency, `300s` single-flight leases, FIFO draining with exponential backoff and 3-strike quarantine, and zero-token idle exits when nothing is due.
4. Shipping privately without public CI holes: Internal ACA with Entra ID Built-in Auth (ADR-001), 100% Managed Identity RBAC, AMPLS tracing to Foundry Portal, and local PowerShell CI gates (`Invoke-LocalCI.ps1` and `Test-SecretHygiene.ps1`) with zero `.github/workflows/`.

Part 3 includes the `hosted_entrypoint.py` snippet and our editable `.drawio` blueprint in `hoopdad/outside-in-insights`. How are you handling long-running routine timeouts and private-link CI in your own Foundry landing zones?

