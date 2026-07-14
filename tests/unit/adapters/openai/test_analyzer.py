"""Unit tests for the OpenAI analyzer adapter.

Mocks the ``openai.OpenAI`` client with a tiny fake that returns pre-canned
responses (or raises) per call, so retry / fallback / parsing logic can be
exercised without an API key.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from openai import APIConnectionError, NotFoundError, RateLimitError

from clients.openai import (
    OpenAIDocumentAnalyzer,
    _parse_response,
)
from models import (
    AnalyzerInvalidOutputError,
    AnalyzerMetadata,
    ExternalServiceError,
    Score,
)

# ─────────────────────────── helpers ───────────────────────────


def _completion(content: str) -> SimpleNamespace:
    """Mimic the shape of an ``openai.types.chat.ChatCompletion``."""
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


def _http_response(status: int) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request("POST", "https://test.openai"))


class _FakeChatCompletions:
    """Replays a queue of side effects on each ``.create(**kwargs)`` call."""

    def __init__(self, side_effects: list[Any]) -> None:
        self._queue: list[Any] = list(side_effects)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        if not self._queue:
            raise AssertionError("no more queued responses")
        item = self._queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item  # type: ignore[no-any-return]


class _FakeOpenAI:
    """Minimal stand-in for ``openai.OpenAI`` exposing only what we use."""

    def __init__(self, side_effects: list[Any]) -> None:
        self._completions = _FakeChatCompletions(side_effects)
        self.chat = SimpleNamespace(completions=self._completions)

    @property
    def completions(self) -> _FakeChatCompletions:
        return self._completions


def _analyzer(client: Any, **kwargs: Any) -> OpenAIDocumentAnalyzer:
    return OpenAIDocumentAnalyzer(
        client=client,
        model=kwargs.pop("model", "gpt-test"),
        fallback_model=kwargs.pop("fallback_model", None),
        max_attempts=kwargs.pop("max_attempts", 5),
        backoff_initial=kwargs.pop("backoff_initial", 0),  # no sleep in tests
    )


_META = AnalyzerMetadata(asunto="A", descripcion="D")


# ─────────────────────────── parser tests ───────────────────────────


class TestParseResponse:
    def test_direct_format(self) -> None:
        out = _parse_response('{"validacion": 1, "observacion": "buena"}')
        assert out.score is Score.VALIDA
        assert out.observacion == "buena"

    def test_wrapped_output_dict(self) -> None:
        raw = '{"output": {"validacion": 0.5, "observacion": "incoherente"}}'
        out = _parse_response(raw)
        assert out.score is Score.INCOHERENTE
        assert out.observacion == "incoherente"

    def test_list_wrapped_output_dict(self) -> None:
        """The exact format the n8n ``Agen_Doc`` prompt requests."""
        raw = '[{"output": {"validacion": 0, "observacion": "falta doc"}}]'
        out = _parse_response(raw)
        assert out.score is Score.SIN_DOC
        assert out.observacion == "falta doc"

    def test_strips_whitespace_around_response(self) -> None:
        raw = '\n\n  {"validacion": 1, "observacion": "x"}  \n'
        assert _parse_response(raw).score is Score.VALIDA

    def test_observacion_is_trimmed(self) -> None:
        raw = '{"validacion": 1, "observacion": "  hola  "}'
        assert _parse_response(raw).observacion == "hola"

    def test_empty_raises(self) -> None:
        with pytest.raises(AnalyzerInvalidOutputError, match="empty content"):
            _parse_response("")

    def test_empty_list_raises(self) -> None:
        with pytest.raises(AnalyzerInvalidOutputError, match="empty JSON array"):
            _parse_response("[]")

    def test_invalid_json_raises(self) -> None:
        with pytest.raises(AnalyzerInvalidOutputError, match="invalid JSON"):
            _parse_response("not json")

    def test_unexpected_root_type_raises(self) -> None:
        with pytest.raises(AnalyzerInvalidOutputError, match="expected JSON object"):
            _parse_response('"a string"')

    def test_missing_validacion_raises(self) -> None:
        with pytest.raises(AnalyzerInvalidOutputError, match="schema mismatch"):
            _parse_response('{"observacion": "x"}')

    def test_unknown_score_raises(self) -> None:
        with pytest.raises(AnalyzerInvalidOutputError, match="is not one of"):
            _parse_response('{"validacion": 0.7, "observacion": "x"}')


# ─────────────────────────── analyzer tests ───────────────────────────


class TestAnalyzeHappyPath:
    def test_direct_payload_returns_valida(self) -> None:
        client = _FakeOpenAI(
            [_completion('{"validacion": 1, "observacion": "ok"}')]
        )
        result = _analyzer(client).analyze("conv", _META)
        assert result.score is Score.VALIDA
        assert result.observacion == "ok"
        assert len(client.completions.calls) == 1

    def test_wrapped_payload_returns_sin_doc(self) -> None:
        client = _FakeOpenAI(
            [_completion('[{"output": {"validacion": 0, "observacion": "nada"}}]')]
        )
        result = _analyzer(client).analyze("conv", _META)
        assert result.score is Score.SIN_DOC

    def test_call_uses_json_object_response_format_and_zero_temperature(self) -> None:
        client = _FakeOpenAI(
            [_completion('{"validacion": 0.5, "observacion": "meh"}')]
        )
        _analyzer(client).analyze("conv", _META)
        kwargs = client.completions.calls[0]
        assert kwargs["response_format"] == {"type": "json_object"}
        assert kwargs["temperature"] == 0
        assert kwargs["model"] == "gpt-test"

    def test_prompt_includes_metadata(self) -> None:
        client = _FakeOpenAI(
            [_completion('{"validacion": 1, "observacion": "ok"}')]
        )
        meta = AnalyzerMetadata(
            asunto="Asunto Importante", descripcion="Desc detallada"
        )
        _analyzer(client).analyze("conversation-body", meta)
        msgs = client.completions.calls[0]["messages"]
        assert msgs[0]["role"] == "system"
        assert "Contexto:" in msgs[0]["content"]
        assert msgs[1]["role"] == "user"
        user = msgs[1]["content"]
        assert 'Historial conversaciones: "conversation-body"' in user
        assert 'Asunto: "Asunto Importante"' in user
        assert 'Descripción: "Desc detallada"' in user


class TestRetryBehavior:
    def test_retries_on_rate_limit_then_succeeds(self) -> None:
        client = _FakeOpenAI(
            [
                RateLimitError(
                    "throttled", response=_http_response(429), body=None
                ),
                _completion('{"validacion": 1, "observacion": "ok"}'),
            ]
        )
        result = _analyzer(client).analyze("conv", _META)
        assert result.score is Score.VALIDA
        assert len(client.completions.calls) == 2

    def test_retries_on_api_connection_error(self) -> None:
        client = _FakeOpenAI(
            [
                APIConnectionError(request=httpx.Request("POST", "https://x")),
                _completion('{"validacion": 0, "observacion": "x"}'),
            ]
        )
        _analyzer(client).analyze("conv", _META)
        assert len(client.completions.calls) == 2

    def test_retries_on_invalid_output_then_succeeds(self) -> None:
        client = _FakeOpenAI(
            [
                _completion("garbage"),  # triggers AnalyzerInvalidOutputError
                _completion('{"validacion": 0.5, "observacion": "ok"}'),
            ]
        )
        result = _analyzer(client).analyze("conv", _META)
        assert result.score is Score.INCOHERENTE
        assert len(client.completions.calls) == 2

    def test_exhausting_retries_raises_external_service_error(self) -> None:
        client = _FakeOpenAI(
            [
                RateLimitError(
                    "throttled", response=_http_response(429), body=None
                )
            ]
            * 3
        )
        with pytest.raises(ExternalServiceError, match="exhausted retries"):
            _analyzer(client, max_attempts=3).analyze("conv", _META)
        assert len(client.completions.calls) == 3


class TestFallback:
    def test_not_found_triggers_fallback_model(self) -> None:
        client = _FakeOpenAI(
            [
                NotFoundError(
                    "model not found", response=_http_response(404), body=None
                ),
                _completion('{"validacion": 1, "observacion": "ok"}'),
            ]
        )
        analyzer = _analyzer(
            client, model="primary", fallback_model="secondary"
        )
        result = analyzer.analyze("conv", _META)
        assert result.score is Score.VALIDA
        assert client.completions.calls[0]["model"] == "primary"
        assert client.completions.calls[1]["model"] == "secondary"

    def test_not_found_without_fallback_raises(self) -> None:
        client = _FakeOpenAI(
            [
                NotFoundError(
                    "model not found", response=_http_response(404), body=None
                )
            ]
        )
        with pytest.raises(ExternalServiceError, match="not found"):
            _analyzer(client, fallback_model=None).analyze("conv", _META)

    def test_fallback_failure_raises_external_service_error(self) -> None:
        client = _FakeOpenAI(
            [
                NotFoundError(
                    "primary missing", response=_http_response(404), body=None
                ),
                # Fallback exhausts its retry budget.
                RateLimitError(
                    "throttled", response=_http_response(429), body=None
                ),
                RateLimitError(
                    "throttled", response=_http_response(429), body=None
                ),
            ]
        )
        with pytest.raises(ExternalServiceError, match="fallback model"):
            _analyzer(
                client,
                model="primary",
                fallback_model="secondary",
                max_attempts=2,
            ).analyze("conv", _META)
