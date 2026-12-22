# ADR-001: Codex Runtime Boundary

- Status: Accepted for the PoC; production suitability remains open
- Date: 2026-12-21

## Context

The product needs agent execution for an incident investigation and remediation workflow. It must preserve application ownership of identity, business state, authorization, policy, and audit records.

## Decision

Use the official `openai-codex` Python SDK, pinned at `0.179.0`, to drive Codex app-server from the platform-owned `itr_api.codex_adapter`. This product needs a thread-based investigation lifecycle; the SDK supplies a typed application client while app-server supplies Codex’s agent loop. The first PoC starts a thread and runs one turn. It uses a configured workspace, read-only sandbox, and deny-all approval mode. The application keeps tenant authorization, incident state, audit, and business decisions.

## Consequences

- Runtime event and error types do not leak into domain/business packages.
- Application authorization and business approvals remain independent of runtime approval UX.
- The PoC starts a thread per investigation and supports resume, persisted event streaming/replay, interruption, and bounded single-instance startup recovery.
- The read-only Linux container and bubblewrap preflight protect this investigation PoC. It does not provision isolated per-attempt repository workspaces; hostile repository execution and write access remain disabled.
- Reconfirm SDK/runtime releases and deployment support before production use.

## References

- [OpenAI Codex platform guidance](https://developers.openai.com/blog/codex-as-a-platform)
- [Codex Python SDK](https://github.com/openai/codex/tree/main/sdk/python)
- [Codex Python SDK getting started](https://github.com/openai/codex/blob/main/sdk/python/docs/getting-started.md)
