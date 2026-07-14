"""Shared pytest fixtures."""

from __future__ import annotations

import os

import pytest

from config import get_settings


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide deterministic env vars so Settings() can be instantiated in tests
    without depending on a real .env file."""
    defaults = {
        "FRESH_SUBDOMAIN": "test",
        "FRESH_API_KEY": "test-key",
        "OPENAI_API_KEY": "test-openai",
        "PG_DSN": "postgresql://test:test@localhost:5432/test",
        "OUTLOOK_TENANT_ID": "test-tenant",
        "OUTLOOK_CLIENT_ID": "test-client",
        "OUTLOOK_CLIENT_SECRET": "test-secret",
        "OUTLOOK_FROM": "test@example.com",
    }
    for k, v in defaults.items():
        if not os.getenv(k):
            monkeypatch.setenv(k, v)

    get_settings.cache_clear()
