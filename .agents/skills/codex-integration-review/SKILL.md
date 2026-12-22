---
name: codex-integration-review
description: Review or plan a Codex harness integration change, checking supported public APIs, adapter boundaries, lifecycle, events, sandbox, approvals, and recovery.
---

# Codex Integration Review

1. Read `AGENTS.md` and Codex integration sections in `instruction.md`.
2. Confirm the current public interface from the official Codex repository and OpenAI docs before relying on a method, event, or protocol version.
3. Decide whether the use case is bounded execution (`codex exec`), SDK workflow, or an interactive product lifecycle suited to app-server. Do not choose from an old example alone.
4. Keep runtime calls inside `packages/codex_adapter`; normalize runtime events and errors into platform-owned contracts.
5. Check thread/turn persistence, cancellation, streaming/reconnect, sandbox, approval routing, retries, and runtime version recording.
6. Confirm application ownership of tenant access, policy, business transitions, and consequential actions.
7. Recommend contract tests against the selected runtime and deterministic tests using an isolated runtime/workspace. Flag credentials and untrusted-input paths.

Report actionable findings by severity, with evidence and a concrete correction. If no code exists, return design questions and a short implementation checklist.
