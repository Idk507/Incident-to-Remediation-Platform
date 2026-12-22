# Architecture Overview

## Phase 0 foundation

The FastAPI application is the future control-plane entry point. Settings are validated at startup, the database engine is created through one module, and health readiness executes a real `SELECT 1`. PostgreSQL is the intended system of record; SQLite is only a lightweight local/test option until domain persistence arrives in Phase 1.

```text
Client -> FastAPI app -> health / future domain routes
                         |
                         +-> validated settings
                         +-> database adapter -> PostgreSQL
```

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI control plane
    participant Config as Validated settings
    participant DB as Database adapter
    Client->>API: GET /health/ready
    API->>Config: Read configured database URL and timeout
    API->>DB: Execute bounded SELECT 1
    DB-->>API: Ready or unavailable
    API-->>Client: 200 ready or 503 not_ready
```

The Codex runtime, workflow engine, integrations, and UI are deliberately not implemented in Phase 0. When added, the application retains identity, workflow authority, policy, and persistence; Codex access belongs behind `packages/codex_adapter`.

## Trust boundaries

- HTTP input is untrusted. Correlation IDs are parsed as UUIDs and replaced when malformed.
- Environment configuration is outside source control. Logs use structured JSON and redact common credential patterns.
- Readiness reveals only dependency state, not credentials or driver exceptions.
- Future repository/log/tool content is untrusted, and all future writes require application-owned policy.

