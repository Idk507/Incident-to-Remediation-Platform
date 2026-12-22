"""Structured logging with basic secret redaction."""

import json
import logging
import re
from datetime import UTC, datetime

_SECRET = re.compile(
    r"(?i)([\"']?(?:authorization|password|secret|token|api[_-]?key)[\"']?\s*[:=]\s*[\"']?)"
    r"(?:bearer\s+)?([^\"'\s,;}]+)"
)


class JsonFormatter(logging.Formatter):
    """Format log records as compact JSON and redact common credential fields."""

    def format(self, record: logging.LogRecord) -> str:
        message = _SECRET.sub(r"\1[REDACTED]", record.getMessage())
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str) -> None:
    """Configure the root logger with a JSON stream handler."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
