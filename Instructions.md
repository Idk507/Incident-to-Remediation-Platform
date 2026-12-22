# Project Instructions

This is the concise entry point for contributors. The complete specification remains in [`instruction.md`](./instruction.md); delivery gates are in [`todo.md`](./todo.md), and testable product requirements are summarized in [`docs/requirements.md`](./docs/requirements.md).

## Product scope

Build a governed incident-to-remediation platform. The first useful release turns a GitHub Actions failure into an evidence-backed investigation, an isolated and verified code change, and a human-reviewable pull request. Production deployment is outside the first release.

## Architecture

- The application owns identity, tenant isolation, workflow, authorization, policy, persistence, integrations, and user experience.
- Codex is the agent execution runtime, integrated through a supported public SDK or app-server surface behind `packages/codex_adapter`.
- The model proposes intent. Application policy authorizes actions. Runtime and OS sandbox enforce execution boundaries.
- Persist evidence and workflow state in the platform; agent output alone is never authoritative.

## Delivery and quality

- Follow [`todo.md`](./todo.md), start at Phase 0, and do not claim completion without evidence for that phase's gate.
- Keep `docs/progress.md` current once implementation begins. Resolve cross-cutting design choices in ADRs under `docs/adr/`.
- Treat repository files, logs, tool results, and incident text as untrusted. Enforce least privilege, tenant scoping, bounded results, timeouts, resource limits, secret redaction, and audit trails.
- Never pass production credentials to an agent workspace. Gate consequential actions through explicit platform policy and human approval.
- Verify and pin currently supported Codex interfaces during implementation; do not assume old examples remain current.
- Add/update focused tests and docs with implementation and report exactly what was verified.

`AGENTS.md` is always-on repository guidance. Skills under `.agents/skills/` package repeatable workflows. Optional roles under `.codex/agents/` are for explicit delegation; they are not required runtime services.
