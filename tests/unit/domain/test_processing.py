"""Unit tests for :mod:`domain.processing`."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime

import pytest

from models import (
    AgendadoEntry,
    AtrasadoEntry,
    PipelineOutcome,
    SinDocEntry,
)


class TestPipelineOutcome:
    def test_known_members(self) -> None:
        assert {o.value for o in PipelineOutcome} == {
            "documentado",
            "incoherente",
            "sin_doc",
            "atrasado",
            "agendado_retrasado",
            "en_tiempo",
            "skipped_no_agent",
            "skipped_no_fecha_inicial",
            "skipped_no_route",
        }


def _make_atrasado() -> AtrasadoEntry:
    return AtrasadoEntry(
        ticket_id=1,
        asunto="A",
        tipo_caso="Incident",
        nombre="Ada",
        responder_id=10,
        agente_email="ada@x",
        horas_de_atraso_laborales=18.5,
        tiempo_formateado="18h 30min",
        fecha_inicio=datetime(2026, 6, 1, tzinfo=UTC),
        fecha_ultima_edicion=datetime(2026, 6, 2, tzinfo=UTC),
        estado_ticket="Open",
    )


class TestAtrasadoEntry:
    def test_default_estado(self) -> None:
        assert _make_atrasado().estado == "Atrasado"

    def test_frozen(self) -> None:
        entry = _make_atrasado()
        with pytest.raises(FrozenInstanceError):
            entry.estado_ticket = "X"  # type: ignore[misc]


class TestSinDocEntry:
    def test_default_estado(self) -> None:
        entry = SinDocEntry(
            ticket_id=1,
            asunto="A",
            tipo="Incident",
            nombre="Ada",
            responder_id=10,
            agente_email="ada@x",
            fecha_creacion=datetime(2026, 6, 1, tzinfo=UTC),
            ultima_modificacion=datetime(2026, 6, 2, tzinfo=UTC),
            tiempo_abierto="1d 0h 0m",
            estado_ticket="Resolved",
        )
        assert entry.estado == "sin documentacion"


class TestAgendadoEntry:
    def test_default_estado(self) -> None:
        entry = AgendadoEntry(
            ticket_id=1,
            asunto="A",
            tipo_caso="Incident",
            nombre="Ada",
            responder_id=10,
            agente_email="ada@x",
            horas_de_atraso_laborales=12.0,
            tiempo_formateado="0d 12h 0m",
            fecha_inicio=datetime(2026, 6, 1, tzinfo=UTC),
            fecha_ultima_edicion=datetime(2026, 6, 2, tzinfo=UTC),
            estado_ticket="Agendado",
        )
        assert entry.estado == "Atrasado Agendado"
