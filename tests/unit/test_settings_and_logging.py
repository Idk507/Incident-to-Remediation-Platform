"""Configuration and logging safety tests."""

import json
import logging

import pytest
from itr_api.logging_config import JsonFormatter
from itr_api.schemas import IncidentCreate
from itr_api.settings import Settings
from pydantic import ValidationError


def test_settings_accept_explicit_values() -> None:
    """Settings can be constructed directly for isolated application instances."""
    settings = Settings(env="test", database_url="sqlite+aiosqlite:///:memory:")

    assert settings.env == "test"
    assert settings.cors_origins == []


def test_settings_fail_closed_without_development_opt_in() -> None:
    """Unconfigured processes do not accept development tenant headers."""
    assert Settings(_env_file=None).env == "production"


def test_incident_metadata_has_a_size_limit() -> None:
    """Incoming metadata is bounded before persistence."""
    with pytest.raises(ValidationError):
        IncidentCreate(
            source="test",
            external_id="external-1",
            title="large metadata",
            severity="HIGH",
            environment="test",
            detected_at="2026-12-21T00:00:00Z",
            metadata={"payload": "x" * 17_000},
        )


def test_json_formatter_redacts_common_secrets() -> None:
    """Credential-like values are redacted from formatted log messages."""
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='token=abc123 authorization: Bearer actual-token "api_key":"quoted-secret"',
        args=(),
        exc_info=None,
    )

    output = json.loads(JsonFormatter().format(record))

    assert "abc123" not in output["message"]
    assert "actual-token" not in output["message"]
    assert "quoted-secret" not in output["message"]
