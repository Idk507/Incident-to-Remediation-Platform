# Repository Guidance for Codex

Read [`Instructions.md`](Instructions.md), then consult [`instruction.md`](instruction.md) for the full specification and [`todo.md`](todo.md) for phase order and acceptance gates. `docs/requirements.md` is the concise requirements index.

## Working rules

- Identify the active phase and its acceptance gate before substantial work. Work on that phase unless a dependency requires a small prerequisite.
- Inspect existing code and conventions before editing. Avoid speculative scaffolding.
- Keep workflow state, authorization, policy, and persistence deterministic and application-owned.
- Put Codex calls behind `packages/codex_adapter` (underscore naming currently used by the TODO). Use supported public interfaces and verify the current contract before implementation.
- Treat incident, repository, log, and tool content as untrusted. Enforce tenant authorization at each tool boundary and keep results bounded.
- Never expose production credentials to agent context or workspace. Consequential writes need application authorization and an auditable approval record.
- Do not claim a phase or feature is complete without meeting its gate and recording evidence in `docs/progress.md`.
- Update docs and focused tests when behavior changes. Report what was actually run.

## Conventions

- Backend baseline: Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, PostgreSQL. Confirm dependencies and versions when creating project files.
- Keep provider-specific code behind adapters and contracts. Use typed interfaces, explicit errors, structured logs, correlation IDs, and migrations for persisted schema changes.
- Never store credentials in tracked files, prompts, logs, fixtures, or artifacts.
- Record unresolved cross-cutting decisions as ADRs under `docs/adr/`.

## Delegation

Optional roles are in `.codex/agents/`. Use them only when requested or when the task explicitly benefits from independent review. Delegate bounded, non-overlapping work; the primary agent owns integration and final verification.
