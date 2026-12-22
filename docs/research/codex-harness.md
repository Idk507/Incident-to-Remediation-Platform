# Codex Harness Research Notes

Research checked: 2026-12-21. Recheck official documentation immediately before changing the pinned integration version.

## PoC runtime policy

The incident MCP server is app-owned and tenant/investigation scoped. Its allowlist contains only `get_incident_evidence`; Codex config sets that server's default tool approval to `approve`, so this single read-only application tool can run under noninteractive `deny_all` turn approval. Other MCP servers and command/file approval requests remain denied. The Linux container uses a pinned Moby default seccomp profile with namespace and mount syscalls enabled for unprivileged bubblewrap; the container itself drops all capabilities and retains `no-new-privileges`.

## What “Codex harness” means here

The harness is the execution system around model inference: conversation/task state, context management, tool routing, policy and approvals, sandboxed execution, event streaming, and recovery across turns. The product should integrate this runtime; it should own the incident workflow, identity, business authority, integrations, records, and UX.

OpenAI describes three open-source surfaces in the Codex repository: CLI, app-server, and SDK. Their fit is not identical:

| Surface | Best fit to evaluate | Relevance here |
|---|---|---|
| `codex exec` | Bounded script, CI job, or one-off background task | Useful for prototypes or constrained worker jobs. |
| Official SDK | Application code that starts/resumes tasks with a relatively direct programmatic interface | Candidate for worker-side bounded investigation/remediation. Verify the actual language/runtime support and lifecycle needs. |
| `codex app-server` | Product-owned interactive lifecycle with threads, turns, streamed events, approvals, interruption, and tools | Strong candidate if the incident console needs a persistent interactive investigation. |

This PoC uses the published `openai-codex` Python SDK at `0.179.0`. The SDK installs the exactly matching `openai-codex-cli-bin` runtime and exposes async thread start, resume, turn, streaming, and interrupt APIs. The incident product uses app-server because users need Codex inside an incident workflow; `codex exec` is a better fit for bounded one-off jobs. The integration is isolated in `itr_api.codex_adapter` and configured for a local workspace, read-only sandbox, and denied approvals.

## Codex customization files

- `AGENTS.md` provides repository instructions that Codex can discover.
- Skills are packages centered on `SKILL.md`, with required `name` and `description` frontmatter and optional supporting resources. This repository uses `.agents/skills/<skill-name>/SKILL.md`.
- Custom agent roles can be described in `.codex/agents/*.toml`. These definitions are optional delegation profiles; they do not replace the product’s application-level workflow or establish authority. Use only when delegation is asked for or genuinely useful.
- Skills and role files are workflow aids, not security enforcement. Security controls must exist in application/runtime/OS boundaries.

## Product implications

1. Use the official Python SDK to drive app-server for product-owned threads and interaction. Use `codex exec` for bounded scripts and CI jobs.
2. Keep integration behind the application adapter; normalize requests, events, and errors into platform contracts.
3. Persist platform workflow and audit records independently of runtime session state. Runtime thread IDs are references, not the system of record.
4. Keep MCP/tool capabilities narrow, tenant-authorized, bounded, and application-owned.
5. Treat sandbox configuration as a runtime boundary that still requires OS/container enforcement for hostile repositories and commands.
6. Model/harness approval requests are not business authorization. The platform approval must bind actor, operation, resource, and exact version/diff.
7. Pin the selected CLI/SDK/app-server versions and validate their protocol/API in contract tests.

## Official sources

- [OpenAI: Codex as a platform](https://developers.openai.com/blog/codex-as-a-platform) — explains the harness, open-source components, and choosing `codex exec`, SDK, or app-server.
- [OpenAI Codex repository](https://github.com/openai/codex) — source for CLI, app-server, SDKs, and current release details.
- [Codex app-server source and docs](https://github.com/openai/codex/tree/main/codex-rs/app-server) — app-server implementation surface.
- [Codex Python SDK](https://github.com/openai/codex/tree/main/sdk/python) — current SDK package and documentation.
- [Codex Python SDK getting started](https://github.com/openai/codex/blob/main/sdk/python/docs/getting-started.md) — thread, turn, sandbox, and async client contract.
- [OpenAI: Using skills to accelerate OSS maintenance](https://developers.openai.com/blog/skills-agents-sdk) — repo-local `AGENTS.md`, skills, and repeatable workflows.
- [Codex non-interactive execution](https://developers.openai.com/codex/noninteractive) — `codex exec` guidance.

