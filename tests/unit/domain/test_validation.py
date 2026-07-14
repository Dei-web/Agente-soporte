"""Unit tests for :mod:`domain.validation`."""

from __future__ import annotations

import pytest

from models import (
    AnalyzerMetadata,
    Score,
    ValidationResult,
)


class TestScore:
    def test_three_members_only(self) -> None:
        assert {s.name for s in Score} == {"SIN_DOC", "INCOHERENTE", "VALIDA"}

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("SIN_DOC", 0.0),
            ("INCOHERENTE", 0.5),
            ("VALIDA", 1.0),
        ],
    )
    def test_values(self, name: str, expected: float) -> None:
        assert Score[name].value == expected

    @pytest.mark.parametrize(
        ("v", "expected"),
        [
            (0, Score.SIN_DOC),
            (0.0, Score.SIN_DOC),
            (0.5, Score.INCOHERENTE),
            (1, Score.VALIDA),
            (1.0, Score.VALIDA),
        ],
    )
    def test_from_value_accepts_int_and_float(
        self, v: float, expected: Score
    ) -> None:
        assert Score.from_value(v) is expected

    @pytest.mark.parametrize("v", [-1, 0.4, 0.6, 2.0, 100])
    def test_from_value_rejects_unknown(self, v: float) -> None:
        with pytest.raises(ValueError, match="is not one of"):
            Score.from_value(v)


class TestValidationResult:
    def test_is_frozen(self) -> None:
        r = ValidationResult(score=Score.VALIDA, observacion="ok")
        with pytest.raises(AttributeError):
            r.score = Score.SIN_DOC  # type: ignore[misc]

    def test_holds_score_and_observacion(self) -> None:
        r = ValidationResult(score=Score.INCOHERENTE, observacion="falta detalle")
        assert r.score is Score.INCOHERENTE
        assert r.observacion == "falta detalle"


def test_analyzer_metadata_frozen() -> None:
    m = AnalyzerMetadata(asunto="A", descripcion="B")
    with pytest.raises(AttributeError):
        m.asunto = "C"  # type: ignore[misc]
