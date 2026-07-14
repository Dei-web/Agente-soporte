"""Unit tests for the ``agent`` CLI composition root."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from cli import app
from config import get_settings

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def fake_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("FRESH_API_KEY", "fresh-test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("PG_DSN", "postgresql://u:p@h:5432/d?sslmode=disable")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    monkeypatch.setenv("OUTLOOK_TENANT_ID", "")
    monkeypatch.setenv("OUTLOOK_CLIENT_ID", "")
    monkeypatch.setenv("OUTLOOK_CLIENT_SECRET", "")
    monkeypatch.setenv("OUTLOOK_FROM", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class TestHealthcheck:
    def test_returns_ok_json(
        self,
        runner: CliRunner,
        fake_env: None,
    ) -> None:
        result = runner.invoke(app, ["healthcheck"])
        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert payload["ok"] is True
        assert payload["outlook_credentials_ok"] is False
        assert payload["fresh_base_url"].endswith("/api/v2")

    def test_missing_required_setting_exits_1(
        self, runner: CliRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        get_settings.cache_clear()
        for name in (
            "FRESH_API_KEY", "OPENAI_API_KEY", "PG_DSN",
            "SUPABASE_HOST", "SUPABASE_USER", "SUPABASE_PASSWORD",
        ):
            monkeypatch.delenv(name, raising=False)
        result = runner.invoke(app, ["healthcheck"])
        assert result.exit_code == 1
        payload = json.loads(result.output)
        assert payload["ok"] is False
        assert "error" in payload
        get_settings.cache_clear()


class TestRunOnceDryRun:
    def test_runs_and_prints_json_without_postgres_or_outlook(
        self,
        runner: CliRunner,
        fake_env: None,
    ) -> None:
        fake_process = MagicMock()
        fake_process.return_value.run.return_value = {"processed": 0}

        fake_dispatcher = MagicMock()
        fake_dispatcher.return_value.dispatch.return_value = MagicMock(
            agents_total=0, emails_sent=0, emails_failed=0, skipped_no_email=0,
        )

        with (
            patch(
                "cli.ProcessBatch", fake_process
            ),
            patch(
                "cli.ReportDispatcher", fake_dispatcher
            ),
            patch(
                "cli._build_registry",
                return_value=MagicMock(),
            ),
            patch(
                "cli._build_openai_client",
                return_value=MagicMock(),
            ),
        ):
            result = runner.invoke(app, ["run-once", "--dry-run"])

        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert payload["metrics"] == {"processed": 0}
        assert payload["dispatch"]["sent"] == 0
