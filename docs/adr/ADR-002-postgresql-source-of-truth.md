# ADR-002: PostgreSQL as System of Record

- Status: Accepted
- Date: 2026-12-21

## Context

Incident workflow state and audit history need durable transactions, relational integrity, and tenant-aware queries.

## Decision

Use PostgreSQL as the production system of record and SQLAlchemy/Alembic for persistence and schema evolution. SQLite may be used for isolated unit tests and developer convenience but is not the production database.

## Consequences

- Phase 1 must validate migrations and concurrency behavior against PostgreSQL.
- PostgreSQL is provided locally by Docker Compose; Redis/queue technology remains deferred.
- Domain models and tenant constraints are not part of the Phase 0 baseline migration.
