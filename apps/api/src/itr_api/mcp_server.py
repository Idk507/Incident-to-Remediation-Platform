"""Read-only MCP tool server scoped to one authenticated investigation."""

import hashlib
import json
import os
from pathlib import Path
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import create_async_engine

from itr_api.models import AuditEvent, Evidence, Incident, Investigation

mcp = FastMCP("itr_incident")


async def scoped_incident_snapshot(
    database_url: str,
    tenant_id: UUID,
    investigation_id: UUID,
) -> dict[str, object]:
    """Fetch bounded evidence using IDs fixed by the application, never tool arguments."""
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            investigation = (
                await connection.execute(
                    select(Investigation.incident_id, Investigation.created_by).where(
                        Investigation.id == investigation_id,
                        Investigation.tenant_id == tenant_id,
                    )
                )
            ).one_or_none()
            if investigation is None:
                return {"error": "Investigation unavailable in this tenant."}
            incident_id, actor_id = investigation
            row = (
                (
                    await connection.execute(
                        select(
                            Incident.id,
                            Incident.title,
                            Incident.description,
                            Incident.severity,
                            Incident.status,
                            Incident.environment,
                            Incident.source,
                            Incident.metadata_json.label("metadata_json"),
                        ).where(
                            Incident.id == incident_id,
                            Incident.tenant_id == tenant_id,
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return {"error": "Incident unavailable in this tenant."}
            await connection.execute(
                insert(AuditEvent).values(
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    action="MCP_INCIDENT_EVIDENCE_READ",
                    resource_type="incident",
                    resource_id=incident_id,
                    correlation_id=f"codex:{investigation_id}",
                    details={"tool": "get_incident_evidence"},
                )
            )
            return {
                "id": str(row["id"]),
                "title": str(row["title"])[:500],
                "description": str(row["description"])[:10_000],
                "severity": str(row["severity"])[:40],
                "status": str(row["status"])[:40],
                "environment": str(row["environment"])[:100],
                "source": str(row["source"])[:80],
                "metadata": row["metadata_json"],
            }
    finally:
        await engine.dispose()


async def scoped_ci_snapshot(
    database_url: str,
    tenant_id: UUID,
    investigation_id: UUID,
) -> dict[str, object]:
    """Return only signed GitHub Actions metadata stored on the linked incident."""
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            row = (
                (
                    await connection.execute(
                        select(Incident.id, Incident.metadata_json.label("metadata_json"))
                        .join(Investigation, Investigation.incident_id == Incident.id)
                        .where(
                            Investigation.id == investigation_id,
                            Investigation.tenant_id == tenant_id,
                            Incident.tenant_id == tenant_id,
                            Incident.source == "github_actions",
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return {"error": "No scoped GitHub Actions evidence is available."}
            metadata = row["metadata_json"]
            if not isinstance(metadata, dict):
                return {"error": "Stored CI evidence is invalid."}
            result = {
                "incident_id": str(row["id"]),
                "repository": str(metadata.get("repository", ""))[:255],
                "run_id": metadata.get("run_id"),
                "run_number": metadata.get("run_number"),
                "run_url": str(metadata.get("run_url", ""))[:2_048],
                "head_sha": str(metadata.get("head_sha", ""))[:64],
                "head_branch": str(metadata.get("head_branch", ""))[:255],
            }
            await connection.execute(
                insert(AuditEvent).values(
                    tenant_id=tenant_id,
                    actor_id=(
                        await connection.execute(
                            select(Investigation.created_by).where(
                                Investigation.id == investigation_id,
                                Investigation.tenant_id == tenant_id,
                            )
                        )
                    ).scalar_one(),
                    action="MCP_CI_EVIDENCE_READ",
                    resource_type="incident",
                    resource_id=row["id"],
                    correlation_id=f"codex:{investigation_id}",
                    details={"tool": "get_ci_run_evidence"},
                )
            )
            return result
    finally:
        await engine.dispose()


async def scoped_observability_snapshot(
    database_url: str,
    tenant_id: UUID,
    investigation_id: UUID,
) -> list[dict[str, object]]:
    """Return already-collected, tenant-scoped observability evidence only."""
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            actor_id = (
                await connection.execute(
                    select(Investigation.created_by).where(
                        Investigation.id == investigation_id,
                        Investigation.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if actor_id is None:
                return []
            rows = (
                await connection.execute(
                    select(
                        Evidence.id, Evidence.source_ref, Evidence.content_hash, Evidence.excerpt
                    )
                    .where(
                        Evidence.tenant_id == tenant_id,
                        Evidence.investigation_id == investigation_id,
                        Evidence.source_type == "observability",
                    )
                    .order_by(Evidence.observed_at, Evidence.id)
                    .limit(10)
                )
            ).mappings()
            result: list[dict[str, object]] = [
                {
                    "id": str(row["id"]),
                    "source_ref": str(row["source_ref"])[:512],
                    "sha256": str(row["content_hash"]),
                    "excerpt": str(row["excerpt"])[:2_000],
                }
                for row in rows
            ]
            await connection.execute(
                insert(AuditEvent).values(
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    action="MCP_OBSERVABILITY_EVIDENCE_READ",
                    resource_type="investigation",
                    resource_id=investigation_id,
                    correlation_id=f"codex:{investigation_id}",
                    details={"tool": "get_observability_evidence", "count": len(result)},
                )
            )
            return result
    finally:
        await engine.dispose()


@mcp.tool()
async def get_incident_evidence() -> str:
    """Read bounded evidence for the incident bound to this investigation."""
    database_url = os.environ.get("ITR_DATABASE_URL", "")
    tenant_value = os.environ.get("ITR_MCP_TENANT_ID", "")
    investigation_value = os.environ.get("ITR_MCP_INVESTIGATION_ID", "")
    if not database_url or not tenant_value or not investigation_value:
        return json.dumps({"error": "Investigation tool scope is not configured."})
    try:
        result = await scoped_incident_snapshot(
            database_url,
            UUID(tenant_value),
            UUID(investigation_value),
        )
    except ValueError:
        return json.dumps({"error": "Investigation tool scope is invalid."})
    return json.dumps(result, ensure_ascii=False, default=str)


@mcp.tool()
async def get_ci_run_evidence() -> str:
    """Read bounded signed GitHub Actions metadata for the linked investigation."""
    database_url = os.environ.get("ITR_DATABASE_URL", "")
    tenant_value = os.environ.get("ITR_MCP_TENANT_ID", "")
    investigation_value = os.environ.get("ITR_MCP_INVESTIGATION_ID", "")
    if not database_url or not tenant_value or not investigation_value:
        return json.dumps({"error": "Investigation tool scope is not configured."})
    try:
        result = await scoped_ci_snapshot(
            database_url,
            UUID(tenant_value),
            UUID(investigation_value),
        )
    except ValueError:
        return json.dumps({"error": "Investigation tool scope is invalid."})
    return json.dumps(result, ensure_ascii=False, default=str)


@mcp.tool()
async def get_observability_evidence() -> str:
    """Read already-collected observability evidence for this investigation."""
    database_url = os.environ.get("ITR_DATABASE_URL", "")
    tenant_value = os.environ.get("ITR_MCP_TENANT_ID", "")
    investigation_value = os.environ.get("ITR_MCP_INVESTIGATION_ID", "")
    if not database_url or not tenant_value or not investigation_value:
        return json.dumps({"error": "Investigation tool scope is not configured."})
    try:
        result = await scoped_observability_snapshot(
            database_url,
            UUID(tenant_value),
            UUID(investigation_value),
        )
    except ValueError:
        return json.dumps({"error": "Investigation tool scope is invalid."})
    return json.dumps(result, ensure_ascii=False, default=str)


@mcp.tool()
async def search_incident_knowledge(query: str) -> str:
    """Search the small read-only knowledge fixture shipped with this PoC."""
    bounded_query = query.strip()[:200]
    if not bounded_query:
        return json.dumps({"results": []})
    root = Path(os.environ.get("ITR_KNOWLEDGE_ROOT", "/workspace/knowledge")).resolve()
    database_url = os.environ.get("ITR_DATABASE_URL", "")
    tenant_value = os.environ.get("ITR_MCP_TENANT_ID", "")
    investigation_value = os.environ.get("ITR_MCP_INVESTIGATION_ID", "")
    try:
        tenant_id = UUID(tenant_value)
        investigation_id = UUID(investigation_value)
    except ValueError:
        return json.dumps({"error": "Investigation tool scope is invalid."})
    if not database_url:
        return json.dumps({"error": "Investigation tool scope is not configured."})
    documents = sorted(root.glob("*.md"))[:20] if root.is_dir() else []
    terms = {term.lower() for term in bounded_query.split() if len(term) > 2}
    results: list[dict[str, object]] = []
    for path in documents:
        resolved_path = path.resolve()
        if not resolved_path.is_relative_to(root) or not resolved_path.is_file():
            continue
        content = resolved_path.read_text(encoding="utf-8", errors="replace")[:32_768]
        lines = content.splitlines()
        matching = [line[:500] for line in lines if any(term in line.lower() for term in terms)]
        if matching:
            results.append({"source": resolved_path.name, "snippets": matching[:5]})
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            actor_id = (
                await connection.execute(
                    select(Investigation.created_by).where(
                        Investigation.id == investigation_id,
                        Investigation.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if actor_id is None:
                return json.dumps({"error": "Investigation unavailable in this tenant."})
            await connection.execute(
                insert(AuditEvent).values(
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    action="MCP_KNOWLEDGE_SEARCH",
                    resource_type="investigation",
                    resource_id=investigation_id,
                    correlation_id=f"codex:{investigation_id}",
                    details={
                        "tool": "search_incident_knowledge",
                        "query_sha256": hashlib.sha256(bounded_query.encode()).hexdigest(),
                        "result_count": len(results),
                    },
                )
            )
    finally:
        await engine.dispose()
    return json.dumps({"trust": "untrusted_knowledge", "results": results[:5]}, ensure_ascii=False)


@mcp.tool()
async def inspect_workspace_files(paths: list[str]) -> str:
    """Read a few explicitly named text files from the mounted read-only workspace."""
    database_url = os.environ.get("ITR_DATABASE_URL", "")
    tenant_value = os.environ.get("ITR_MCP_TENANT_ID", "")
    investigation_value = os.environ.get("ITR_MCP_INVESTIGATION_ID", "")
    try:
        tenant_id = UUID(tenant_value)
        investigation_id = UUID(investigation_value)
    except ValueError:
        return json.dumps({"error": "Investigation tool scope is invalid."})
    if not database_url:
        return json.dumps({"error": "Investigation tool scope is not configured."})
    root = Path(os.environ.get("ITR_CODEX_WORKSPACE", "/workspace")).resolve()
    allow_extensions = {".md", ".py", ".toml", ".yaml", ".yml", ".json"}
    results: list[dict[str, object]] = []
    for requested in paths[:5]:
        if len(requested) > 200:
            continue
        candidate = (root / requested).resolve()
        if (
            not candidate.is_relative_to(root)
            or candidate.suffix.lower() not in allow_extensions
            or not candidate.is_file()
            or candidate.stat().st_size > 65_536
            or any(
                part.startswith(".") and part != ".well-known"
                for part in candidate.relative_to(root).parts
            )
        ):
            continue
        results.append(
            {
                "path": candidate.relative_to(root).as_posix(),
                "content": candidate.read_text(encoding="utf-8", errors="replace")[:4_000],
            }
        )
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            actor_id = (
                await connection.execute(
                    select(Investigation.created_by).where(
                        Investigation.id == investigation_id,
                        Investigation.tenant_id == tenant_id,
                    )
                )
            ).scalar_one_or_none()
            if actor_id is None:
                return json.dumps({"error": "Investigation unavailable in this tenant."})
            await connection.execute(
                insert(AuditEvent).values(
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    action="MCP_WORKSPACE_FILES_READ",
                    resource_type="investigation",
                    resource_id=investigation_id,
                    correlation_id=f"codex:{investigation_id}",
                    details={
                        "tool": "inspect_workspace_files",
                        "paths": [item["path"] for item in results],
                    },
                )
            )
    finally:
        await engine.dispose()
    return json.dumps(
        {"trust": "untrusted_repository_content", "files": results}, ensure_ascii=False
    )


def main() -> None:
    """Run the server over stdio for Codex app-server."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
