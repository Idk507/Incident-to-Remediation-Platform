# Incident-to-Remediation Platform — Implementation TODO

**Status:** Phases 0–1 passed; the local Codex harness PoC is live-verified. External GitHub/production prerequisites and remediation/PR/product gates remain open.  
**Source of truth:** [`instruction.md`](./instruction.md); concise entry points: [`Instructions.md`](./Instructions.md), [`AGENTS.md`](./AGENTS.md), [`docs/requirements.md`](./docs/requirements.md), and [`docs/research/codex-harness.md`](./docs/research/codex-harness.md).
**Working stack:** Python 3.12+, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, PostgreSQL, pytest, Ruff, mypy; Codex via a version-pinned supported SDK/app-server adapter; Next.js frontend later.  
**Delivery rule:** A checkbox is marked complete only after code exists, tests run, and the acceptance gate passes. Record evidence in `docs/progress.md`. Never mark a planned feature as implemented.

## Milestone map

| Phase | Outcome | Depends on | Status |
|---|---|---|---|
| 0 | Repository and local development foundation | None | Gate passed |
| 1 | Incident domain, API, persistence, state machine | 0 | Gate passed |
| 2 | GitHub App, webhook, and CI failure ingestion | 1 | Local signed webhook slice implemented; external App setup open |
| 3 | Isolated workspace lifecycle | 0–2 | Not started |
| 4 | Codex harness adapter and event streaming | 3 | Local single-instance PoC verified; multi-replica lease open |
| 5 | Scoped MCP tool services | 2, 4 | Local read-only tools implemented; external providers open |
| 6 | Evidence-first investigation and hypotheses | 4–5 | Persistence/context foundation implemented; stage evaluation open |
| 7 | Reproduction, patch, tests, and risk assessment | 3, 6 | Not started |
| 8 | Branch, PR, approval, and review | 2, 7 | Not started |
| 9 | Product UI and end-to-end workflow | 1–8 | Not started |
| 10 | Security, reliability, scale, deployment | 0–9 | Not started |

## Phase 0 — Engineering foundation (START HERE)

### 0.1 Repository and architecture
- [x] Keep this workspace within its existing parent Git root; do not initialize or rewrite parent Git state.
- [x] Add root `README.md`, `instruction.md`, `Instructions.md`, `todo.md`, `AGENTS.md`, `.gitignore`, `.editorconfig`, and `.env.example` without secrets. Existing `.env` was left untouched and is ignored.
- [x] Maintain `.agents/skills/` workflows and optional `.codex/agents/` role definitions; keep them concise, scoped, and non-authoritative for security decisions.
- [x] Resolve ADR-001 using current official Codex research: use the pinned Python SDK/app-server lifecycle for persistent threads, events, resume, and interrupt.
- [ ] Turn `docs/requirements.md` into traceable requirement-to-test coverage as each phase is implemented.
- [x] Create the Phase 0 API, workflow interface, migration, test, and documentation structure. Defer worker, runner, web, MCP, policy, and provider packages until their owning phases.
- [x] Write `docs/architecture/overview.md` with trust boundaries, component responsibilities, and a Phase 0 sequence diagram.
- [x] Record ADR-001 (Codex runtime boundary, proposed pending Phase 4 API contract) and ADR-002 (PostgreSQL as source of truth).

### 0.2 Python project and configuration
- [x] Create `pyproject.toml` with compatible dependency ranges and dev tools, `uv.lock`, and Python version requirement.
- [x] Configure Ruff, mypy, pytest, and a coverage threshold.
- [x] Implement Pydantic Settings with environment validation and safe development defaults.
- [x] Implement structured JSON logging with correlation IDs and secret redaction.
- [x] Implement FastAPI app factory and `/health/live`, `/health/ready` endpoints; readiness checks actual dependencies with a timeout.
- [x] Implement typed exception handlers and standardized API error payloads.
- [x] Implement PostgreSQL engine/session factory and Alembic migrations. SQLAlchemy declarative domain models start in Phase 1.
- [x] Add a durable-workflow interface; defer queue technology selection until local constraints are evaluated. Redis is not required for Phase 0.

### 0.3 Development and CI
- [x] Provide local setup commands for Windows PowerShell and Linux/macOS via README/Make targets.
- [x] Provide a minimal PostgreSQL development path and isolated SQLite test databases.
- [x] Add Make targets for lint, typecheck, tests, migrations, and start.
- [x] Add CI workflow for lint, typing, unit tests, dependency audit, and migration validation.
- [x] Add `.env.example` and document local credential setup without committing secrets.
- [x] Implement basic OpenTelemetry request spans; capture only standard HTTP route/status attributes by default.
- [x] Write unit tests for settings, health routes, errors, readiness, and database failure/timeout behavior.

**Phase 0 acceptance gate:** A fresh checkout can install dependencies, boot the API, run the database migration, return healthy endpoints, and pass lint, typecheck, and unit tests. CI reproduces these results. Capture commands, versions, and outputs in `docs/progress.md`.

## Phase 1 — Incident domain and deterministic workflow
- [x] Define `Tenant`, `User`, `Service`, `Repository`, `Incident`, `Investigation`, and `AuditEvent` domain contracts.
- [x] Create tenant-scoped SQLAlchemy models and migrations with indexes and uniqueness constraints.
- [x] Implement incident statuses and an explicit allowed-transition table; reject invalid transitions.
- [x] Implement transaction-safe transition recording with actor, reason, timestamp, and correlation ID.
- [x] Implement incident create/list/get APIs with request validation, pagination, and tenant scoping.
- [x] Implement idempotent incident ingestion using `(tenant_id, source, external_id)`.
- [x] Introduce OIDC-compatible authentication boundary and RBAC enforcement; tests cover unauthorized access.
- [x] Implement transactional outbox records for domain events.
- [x] Test duplicate submissions, invalid transitions, concurrent updates on PostgreSQL, tenant isolation, and rejected-transition state preservation.

**Gate passed:** Incident lifecycle is persisted, auditable, idempotent, authorization-checked, and deterministic. Evidence is in `docs/progress.md`.

## Phase 2 — GitHub and CI ingestion
- [ ] Register GitHub App with least-privilege permissions and secret-manager-backed credentials.
- [x] Verify webhook signatures using raw request bytes and protect against replay/duplicates.
- [x] Normalize signed GitHub Actions failure events to tenant-scoped internal incidents.
- [ ] Implement scoped GitHub client: workflow run, logs, commit, diff, repository metadata.
- [ ] Store oversized logs as encrypted artifacts with content hashes and bounded retrieval.
- [ ] Add rate limits, timeout handling, retries for safe calls, and idempotency for writes.
- [x] Add mocked GitHub contract tests and webhook security tests.

**Gate:** A signed failed-CI event creates exactly one incident with reproducible provenance.

## Phase 3 — Secure isolated workspaces
- [ ] Design workspace lifecycle and per-attempt immutable identifiers.
- [ ] Check out the exact source commit into a tenant-scoped ephemeral workspace.
- [ ] Enforce filesystem, network, CPU, memory, process, duration, and artifact limits using actual OS/container isolation; do not confuse application checks with sandbox enforcement.
- [ ] Ensure host credentials, Docker socket, SSH keys, and production endpoints are inaccessible.
- [ ] Implement cancellation, cleanup, retention, and recovery after worker crash.
- [ ] Test malicious paths, symlinks, resource exhaustion, and cross-tenant access.

**Gate:** Untrusted code runs in an isolated environment and cannot access host or production resources.

## Phase 4 — Codex harness adapter
- [x] Confirm currently supported Python SDK/app-server interfaces and pin `openai-codex==0.179.0`; record the API contract in ADR-001.
- [x] Build an authenticated incident investigation endpoint that starts an official Codex app-server thread and persists the result.
- [x] Bind the PoC to an explicitly configured workspace, read-only sandbox, denied approvals, bounded objective/context, and tenant-scoped audit/outbox records.
- [x] Implement the async SDK lifecycle for thread start/resume, turn execution, streaming, interruption, and error normalization.
- [x] Persist thread/turn identifiers and operational events, not hidden model reasoning.
- [x] Bind execution to the read-only workspace, bubblewrap sandbox preflight, and deny-all approval policy.
- [x] Add deterministic adapter/API tests for thread lifecycle, tool policy, event mapping, tenant-scoped MCP, and durable state.
- [x] Run a live container smoke with explicit local credentials: sandbox, scoped MCP evidence lookup, SSE, resume, and interrupt.
- [x] Require a Codex collaboration event before accepting a completed turn; otherwise fail explicitly.
- [x] Recover persisted nonterminal turns on startup with bounded retries; replay events from an SSE sequence offset.
- [x] Re-run the live subagent smoke after the collaboration enforcement and multi-tool changes; collaboration events and workspace-file audit were observed.
- [ ] Add cross-replica recovery leases before running more than one API replica.

**PoC slice verified:** A live investigation ran in the read-only Linux container; the Codex harness called the tenant-scoped MCP tool, streamed and persisted events, resumed the same thread, and interrupted another active turn. Runtime service is limited to 2 CPUs, 2 GiB RAM, and 128 processes. Production crash recovery and broader MCP tools remain open.

## Phase 5 — MCP domain tools
- [x] Implement one scoped stdio MCP server with read-only incident, signed CI, stored observability, local knowledge, and bounded workspace-file tools.
- [x] Use bounded results, tenant/investigation scope, tool timeouts, and an explicit tool allowlist.
- [x] Keep mutations and unrestricted SQL/shell tools out of the MCP surface.
- [x] Audit incident, CI, observability, and knowledge reads; test schemas and tenant isolation.
- [ ] Add live provider-backed GitHub logs/diffs and observability ingestion after credentials and endpoints are provisioned.

**Gate:** Codex can retrieve only authorized evidence through tested MCP capabilities.

## Phase 6 — Evidence-first investigation
- [x] Implement a bounded context builder for incident, CI, and stored observability evidence.
- [x] Implement `Evidence`, `Hypothesis`, and provenance-link entities with source references and SHA-256 hashes.
- [x] Build ordered, capped evidence retrieval that avoids full log/repository dumps.
- [ ] Define investigation stages: triage, hypotheses, evidence collection, reproduction decision, RCA.
- [x] Mark hypothesis coverage insufficient until both supporting and contradicting evidence are linked.
- [ ] Deterministically distinguish suspected from confirmed root causes.
- [ ] Persist investigation checkpoints and expose status/events APIs.
- [ ] Build synthetic incident evaluation fixtures and score evidence quality and RCA accuracy.

**Gate:** An investigation produces traceable hypotheses and an evidence-backed conclusion or an explicit insufficient-evidence result.

## Phase 7 — Reproduce, remediate, verify
- [ ] Enforce explicit transition from investigation to write-enabled remediation.
- [ ] Reproduce the failure before patching when feasible; retain baseline test evidence.
- [ ] Generate minimal changes in the isolated workspace and record exact diffs.
- [ ] Run bounded format, lint, unit, integration, and regression checks relevant to the change.
- [ ] Implement deterministic risk classification for sensitive files, migrations, dependency and infrastructure changes.
- [ ] Reject unverified fixes and preserve diagnostic artifacts for failed attempts.
- [ ] Test no-op patches, malicious tests, flaky tests, and failed verification.

**Gate:** Golden fixture fails before the patch, passes after, and generates a reviewable evidence bundle.

## Phase 8 — Governed PR workflow
- [ ] Implement scoped branch/commit/push/PR creation through application-owned GitHub integration.
- [ ] Add human approval objects bound to actor, action, resource, expiry, and exact diff/version.
- [ ] Prevent model text from directly authorizing a repository write or deployment.
- [ ] Generate PR description from persisted evidence, test runs, risk assessment, and incident references.
- [ ] Support reject, request changes, review, and resume investigation.
- [ ] Test approval expiry, changed diff after approval, duplicate PR requests, and write failures.

**Gate:** Verified fix creates one governed PR, with review evidence and immutable audit trail. No autonomous production deployment.

## Phase 9 — Product experience and golden E2E
- [ ] Build incident dashboard, incident detail, timeline, evidence, hypotheses, diff, tests, and approval screens.
- [ ] Implement authenticated SSE or WebSocket stream with replay from persisted event offset.
- [ ] Add a synthetic `payments-api` repository with null-handling regression and failing GitHub Actions test.
- [ ] Run full workflow: CI failure → incident → Codex investigation → RCA → isolated patch → tests → risk → PR → review.
- [ ] Verify UI reconnection, user interruption, and recovery from worker restart.
- [ ] Publish a reproducible local demonstration and acceptance report.

**Gate:** A fresh environment can reproduce the complete golden path with recorded evidence.

## Phase 10 — Production hardening and release
- [ ] Complete threat model: prompt injection, malicious repos/logs, MCP abuse, SSRF, secret exfiltration, tenant breakout, approval bypass, and supply chain.
- [ ] Implement OIDC SSO, role matrix, tenant-level quotas, credential rotation, and audit retention.
- [ ] Add workload identity, encryption in transit/at rest, secret manager, egress policies, and sandbox hardening.
- [ ] Add metrics/traces/logs and alerts for latency, failure, cost, tool denials, queue backlog, and recovery.
- [ ] Introduce durable queue and worker autoscaling after validating load and failure modes.
- [ ] Add infrastructure-as-code, Kubernetes manifests, backups, restore drills, and deployment runbooks.
- [ ] Run load, chaos, penetration, tenant-isolation, and disaster-recovery tests.
- [ ] Define SLOs and release gates; perform a staged pilot with human-reviewed PRs only.

**Gate:** Security review, reliability tests, observability, rollback, documentation, and pilot sign-off are complete.

## Cross-phase engineering rules

Every implementation step must include typed code, docstrings for public interfaces, meaningful error handling, tests, a documentation update, and a concise entry in `docs/progress.md`. Never use a mock result as a production success path. Never store tokens in prompts, logs, or artifacts. Treat repository content and tool outputs as untrusted. Codex may propose actions but deterministic policy, sandboxing, and application authorization govern execution. Verify external API versions before implementing adapters. Do not advance phases with unresolved acceptance-gate failures.

## Follow-on work outside the read-only PoC

The local harness PoC is complete. Continue the larger product roadmap only when its integrations and write-enabled workflow are in scope. The first remaining product gate is provisioning the GitHub App and provider credentials; repository execution then requires ephemeral per-attempt isolation and its threat tests. Keep Codex read-only until those gates pass.

Local signed webhook and harness verification is recorded in [`docs/progress.md`](docs/progress.md). Production-provider verification requires live credentials and endpoints.

**Progress log template:**

```text
Date:
Phase / step:
Files created or changed:
Commands executed:
Tests and results:
Security checks:
Known issues:
Next task:
```
