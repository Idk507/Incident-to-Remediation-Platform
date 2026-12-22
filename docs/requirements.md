# Requirements Baseline

Status: the read-only Codex investigation PoC is implemented and verified. The rows below describe the broader product; local PoC coverage is summarized after the table. Source: [`instruction.md`](../instruction.md).

## Product requirements

| ID | Requirement | Initial acceptance evidence |
|---|---|---|
| PR-01 | Ingest GitHub Actions failures idempotently with repository, run, commit, failed jobs/steps, time, and provenance. | Signed event fixture yields one incident; replay/duplicate is safely handled. |
| PR-02 | Maintain tenant-scoped incident and investigation records with deterministic, auditable transitions. | Tests cover valid/denied transitions, rollback, and tenant isolation. |
| PR-03 | Collect bounded evidence from CI, GitHub, observability, runbooks, and prior incidents. | Evidence retains source references/hashes; no unbounded log dump enters agent context. |
| PR-04 | Produce evidence-first hypotheses, supporting/contradicting evidence, and an insufficient-evidence outcome. | Synthetic scenarios produce traceable evidence and RCA status. |
| PR-05 | Reproduce/remediate in an ephemeral isolated workspace at the incident commit. | Isolation tests show host secrets, production endpoints, and other tenants are inaccessible. |
| PR-06 | Verify changes with bounded checks and preserve test output and diff provenance. | Golden regression fails before and passes after; failed checks block PR creation. |
| PR-07 | Create a scoped, reviewable GitHub PR only after authorization and verification. | Approval-bound PR includes evidence, test results, risk, and audit history. |
| PR-08 | Expose investigation progress and artifacts to authorized users. | End-to-end workflow can be inspected, interrupted, and resumed. |
| PR-09 | Recover from worker/runtime interruption without losing durable workflow state. | Recovery exercise resumes from persisted state with replay-safe events. |

## Security and quality

- Application-owned identity, tenant isolation, RBAC, and authorization apply at every MCP/tool boundary.
- Use least privilege for GitHub, secret storage, workspaces, and egress. No production credentials enter agent context/workspace.
- Enforce filesystem, network, CPU, memory, process, duration, and artifact limits at OS/container level.
- Treat external text and code as untrusted; address prompt injection, SSRF, secret exfiltration, and tool misuse.
- Persist auditable state transitions, policy decisions, approvals, tool calls, and consequential writes.
- Bound requests/results; use timeouts, safe retries, idempotency, cancellation, and cleanup.
- Provide structured observability with correlation IDs and secret/PII redaction.
- Keep probabilistic investigation separate from deterministic workflow authority and verification.
- Pin and record Codex runtime/protocol versions; test the adapter against the selected version.

## Local PoC coverage

| Requirement | PoC status | Evidence |
|---|---|---|
| PR-01 | Partial: signed CI webhook normalization is tested; GitHub App and provider retrieval are not configured. | `tests/unit/test_github_webhook.py` |
| PR-02 | Implemented for local tenant-scoped incidents and investigations. | `tests/unit/test_incidents.py` |
| PR-03 | Partial: bounded incident, stored CI/observability, knowledge, and workspace reads. | `tests/unit/test_mcp_server.py` |
| PR-04 | Partial: persisted evidence links and insufficient-coverage assessment; no scored RCA evaluator. | `tests/test_evidence_context.py` |
| PR-05–07 | Deferred: no repository checkout, write-enabled remediation, verification runner, approval flow, or PR creation. | Phase 3 and Phases 7–8 in [`todo.md`](../todo.md) |
| PR-08 | Implemented for API status, durable events, replay, resume, and interruption; no UI. | `tests/unit/test_investigations.py`, `tests/unit/test_codex_adapter.py` |
| PR-09 | Partial: same-instance startup recovery is tested; cross-replica coordination is not implemented. | `tests/unit/test_codex_adapter.py` |

This PoC does not claim the full product requirements or production readiness. Live GitHub and observability providers, production identity/secrets, and multi-replica hosting require external configuration.

## Initial-release exclusions

- Autonomous production deployment or infrastructure mutation.
- Unrestricted shell, SQL, HTTP, cloud, or repository-wide credentials exposed to Codex.
- Confirming a generated root cause without evidence.
- A general multi-agent framework where deterministic workflows suffice.

## Open architecture decisions

The Codex SDK/app-server lifecycle is resolved in [ADR-001](adr/ADR-001-codex-runtime-boundary.md). Resolve these remaining assumptions before the broader product depends on them:

1. Per-attempt workspace provisioning, isolation, and network policy.
2. Queue and cross-replica recovery semantics.
3. Live observability provider and evidence retention/storage policy.
4. Production identity and deployment environment.
