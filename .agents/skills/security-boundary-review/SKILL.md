---
name: security-boundary-review
description: Review a platform change for tenant isolation, prompt injection, secrets, sandbox escape, tool authority, approval bypass, and audit gaps.
---

# Security Boundary Review

1. Trace data from external incident/repository/log sources through context, tools, workspace, artifacts, and outputs.
2. Identify trust boundaries and check authentication, tenant/resource authorization, validation, output bounds, timeout, and audit coverage.
3. Check whether untrusted content can influence tool use or bypass deterministic policy. Model text is data, never authorization.
4. Check secrets, credentials, environment, filesystem mounts, egress, subprocesses, artifacts, and logs for exposure.
5. Check write paths for policy and approval bound to actor, action, resource, and exact diff/version where relevant.
6. Report actionable findings with severity, exploit path, evidence, remediation, and material limits.

Do not make security claims based only on configuration intent; identify the enforcement point.
