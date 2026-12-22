# Codex container policy

`seccomp.json` starts from the Moby default profile at commit `245180c51918481c0525424b3ee025d2b435d46c`. The PoC permits namespace creation and mount operations needed by Codex bubblewrap inside the container. The container runs as UID 10001 with every capability dropped, `no-new-privileges`, a read-only root filesystem, a read-only workspace mount, and explicit CPU, memory, and PID limits. The app-server sandbox preflight must prove a workspace write is rejected or investigation startup returns 503.

The MCP server is a separate, app-owned read-only process with identity-bound database scope. It is the only server listed in the app-server thread config, and only `get_incident_evidence` is allowlisted for automatic approval.
