"""Unit tests for :mod:`app.process.accumulator`."""

from __future__ import annotations

import threading
from datetime import UTC, datetime

import pytest

from core.orchestrator import BatchAccumulator
from models import (
    AgendadoEntry,
    AtrasadoEntry,
    SinDocEntry,
)


def _atrasado(ticket_id: int = 1) -> AtrasadoEntry:
    return AtrasadoEntry(
        ticket_id=ticket_id,
        asunto="A",
        tipo_caso="Incident",
        nombre="Ada",
        responder_id=10,
        agente_email="ada@x",
        horas_de_atraso_laborales=20.0,
        tiempo_formateado="20h 0min",
        fecha_inicio=datetime(2026, 6, 1, tzinfo=UTC),
        fecha_ultima_edicion=datetime(2026, 6, 2, tzinfo=UTC),
        estado_ticket="Open",
    )


def _sin_doc(ticket_id: int = 2) -> SinDocEntry:
    return SinDocEntry(
        ticket_id=ticket_id,
        asunto="B",
        tipo="Incident",
        nombre="Bo",
        responder_id=11,
        agente_email="bo@x",
        fecha_creacion=datetime(2026, 6, 1, tzinfo=UTC),
        ultima_modificacion=datetime(2026, 6, 2, tzinfo=UTC),
        tiempo_abierto="1d 0h 0m",
        estado_ticket="Resolved",
    )


def _agendado(ticket_id: int = 3) -> AgendadoEntry:
    return AgendadoEntry(
        ticket_id=ticket_id,
        asunto="C",
        tipo_caso="Incident",
        nombre="Ce",
        responder_id=12,
        agente_email="ce@x",
        horas_de_atraso_laborales=12.0,
        tiempo_formateado="0d 12h 0m",
        fecha_inicio=datetime(2026, 6, 1, tzinfo=UTC),
        fecha_ultima_edicion=datetime(2026, 6, 2, tzinfo=UTC),
        estado_ticket="Agendado",
    )


class TestBatchAccumulator:
    def test_push_returns_true_for_new_entries(self) -> None:
        acc = BatchAccumulator()
        assert acc.push_atrasado(_atrasado(1)) is True
        assert acc.push_sin_doc(_sin_doc(2)) is True
        assert acc.push_agendado(_agendado(3)) is True
        assert acc.totals() == {"atrasados": 1, "sin_doc": 1, "agendados": 1}

    def test_push_dedupes_by_ticket_id(self) -> None:
        acc = BatchAccumulator()
        assert acc.push_atrasado(_atrasado(1)) is True
        assert acc.push_atrasado(_atrasado(1)) is False
        assert acc.totals()["atrasados"] == 1

    def test_buckets_are_independent(self) -> None:
        acc = BatchAccumulator()
        acc.push_atrasado(_atrasado(1))
        acc.push_sin_doc(_sin_doc(1))  # same id but different bucket → OK
        acc.push_agendado(_agendado(1))
        assert acc.totals() == {"atrasados": 1, "sin_doc": 1, "agendados": 1}

    def test_snapshot_returns_immutable_tuples(self) -> None:
        acc = BatchAccumulator()
        acc.push_atrasado(_atrasado(1))
        snapshot = acc.atrasados()
        assert isinstance(snapshot, tuple)
        with pytest.raises((AttributeError, TypeError)):
            snapshot.append(_atrasado(2))  # type: ignore[attr-defined]

    def test_thread_safety_smoke(self) -> None:
        """Push from N threads; total must equal N."""
        acc = BatchAccumulator()
        n_threads = 200

        def _push(i: int) -> None:
            acc.push_atrasado(_atrasado(i))

        threads = [
            threading.Thread(target=_push, args=(i,)) for i in range(n_threads)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert acc.totals()["atrasados"] == n_threads
