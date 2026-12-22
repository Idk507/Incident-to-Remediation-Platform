"""Allowlisted projection of app-server events into durable product events."""

from collections.abc import Mapping
from typing import Any


def _mapping(value: object) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        dumped = model_dump(mode="json", by_alias=True, exclude_none=True)
        return dumped if isinstance(dumped, dict) else {}
    return {}


def project_notification(notification: object) -> tuple[str, dict[str, object]] | None:
    """Drop hidden reasoning, tool arguments, and tool output from stored events."""
    method = getattr(notification, "method", None)
    payload = _mapping(getattr(notification, "payload", None))
    if not isinstance(method, str):
        return None

    if method == "item/agentMessage/delta":
        delta = payload.get("delta")
        item_id = payload.get("itemId", payload.get("item_id"))
        if isinstance(delta, str) and delta:
            return method, {"delta": delta[:4_000], "item_id": str(item_id or "")[:128]}
        return None
    if method in {"turn/started", "item/started", "item/completed", "turn/completed"}:
        item = _mapping(payload.get("item"))
        turn = _mapping(payload.get("turn"))
        result: dict[str, object] = {}
        for key in ("threadId", "turnId", "itemId"):
            value = payload.get(key, payload.get(_snake(key)))
            if isinstance(value, (str, int, float, bool)):
                result[_snake(key)] = value
        if item:
            item_id = item.get("id")
            item_type = item.get("type")
            if isinstance(item_id, str):
                result["item_id"] = item_id[:128]
            if isinstance(item_type, str):
                result["item_type"] = item_type[:80]
        if turn:
            status = turn.get("status")
            turn_id = turn.get("id")
            if isinstance(status, str):
                result["status"] = status[:40]
            if isinstance(turn_id, str):
                result["turn_id"] = turn_id[:128]
        return method, result
    return None


def _snake(value: str) -> str:
    """Convert the small protocol key set from camelCase to snake_case."""
    return "".join(f"_{char.lower()}" if char.isupper() else char for char in value)
