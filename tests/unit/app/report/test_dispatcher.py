"""Unit tests for :class:`ReportDispatcher`."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from core.dispatcher import ReportDispatcher
from core.orchestrator import BatchAccumulator
from models import (
    AgendadoEntry,
    AtrasadoEntry,
    SinDocEntry,
)

if TYPE_CHECKING:
    from clients.excel import AgentBucket
    from clients.outlook import EmailMessage


@dataclass
class FakeBuilder:
    calls: list[AgentBucket] = field(default_factory=list)
    body: bytes = b"fake-xlsx"

    def build(self, bucket: AgentBucket) -> bytes:
        self.calls.append(bucket)
        return self.body


@dataclass
class FakeNotifier:
    sent: list[EmailMessage] = field(default_factory=list)

    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


@dataclass
class BrokenNotifier:
    def send(self, message: EmailMessage) -> None:
        raise RuntimeError("network down")


@dataclass
class BrokenBuilder:
    def build(self, bucket: AgentBucket) -> bytes:
        raise RuntimeError("openpyxl boom")


@dataclass
class FrozenClock:
    instant: datetime

    def now(self) -> datetime:
        return self.instant


@pytest.fixture
def clock() -> FrozenClock:
    # 2026-06-26 15:00 Bogotá == 20:00 UTC
    return FrozenClock(instant=datetime(2026, 6, 26, 20, 0, tzinfo=UTC))


def _atrasado(ticket_id: int = 1, agente_email: str = "ada@x.com") -> AtrasadoEntry:
    return AtrasadoEntry(
        ticket_id=ticket_id,
        asunto="x", tipo_caso="Incident", nombre="Ada L",
        responder_id=99, agente_email=agente_email,
        horas_de_atraso_laborales=18.5, tiempo_formateado="18h 30min",
        fecha_inicio=datetime(2026, 6, 20, 13, 0, tzinfo=UTC),
        fecha_ultima_edicion=datetime(2026, 6, 22, 14, 30, tzinfo=UTC),
        estado_ticket="Open",
    )


def _sin_doc(ticket_id: int = 2, agente_email: str = "bo@x.com") -> SinDocEntry:
    return SinDocEntry(
        ticket_id=ticket_id,
        asunto="x", tipo="Incident", nombre="Bo",
        responder_id=99, agente_email=agente_email,
        fecha_creacion=datetime(2026, 6, 20, 13, 0, tzinfo=UTC),
        ultima_modificacion=datetime(2026, 6, 22, 14, 0, tzinfo=UTC),
        tiempo_abierto="2d 1h 0m", estado_ticket="Resolved",
    )


def _agendado(ticket_id: int = 3, agente_email: str = "ce@x.com") -> AgendadoEntry:
    return AgendadoEntry(
        ticket_id=ticket_id,
        asunto="x", tipo_caso="Incident", nombre="Ce",
        responder_id=99, agente_email=agente_email,
        horas_de_atraso_laborales=12.0, tiempo_formateado="0d 12h 0m",
        fecha_inicio=datetime(2026, 6, 20, 13, 0, tzinfo=UTC),
        fecha_ultima_edicion=datetime(2026, 6, 21, 18, 0, tzinfo=UTC),
        estado_ticket="Agendado",
    )


class TestReportDispatcher:
    def test_empty_accumulator_zero_emails(self, clock: FrozenClock) -> None:
        d = ReportDispatcher(
            builder=FakeBuilder(), notifier=FakeNotifier(), clock=clock,
        )
        result = d.dispatch(BatchAccumulator())
        assert result.agents_total == 0
        assert result.emails_sent == 0

    def test_one_email_per_agent_with_attachment(self, clock: FrozenClock) -> None:
        acc = BatchAccumulator()
        acc.push_atrasado(_atrasado(1, "ada@x.com"))
        acc.push_sin_doc(_sin_doc(2, "ada@x.com"))
        acc.push_agendado(_agendado(3, "bo@x.com"))

        builder = FakeBuilder()
        notifier = FakeNotifier()
        d = ReportDispatcher(
            builder=builder, notifier=notifier, clock=clock,
            cc_recipients=("c1@x.com", "c2@x.com"),
        )
        result = d.dispatch(acc)

        assert result.agents_total == 2
        assert result.emails_sent == 2
        assert result.emails_failed == 0
        assert len(notifier.sent) == 2

        ada = next(m for m in notifier.sent if m.to == ("ada@x.com",))
        assert "Estimado Ada L," in ada.body
        assert "26-06" in ada.subject
        assert ada.cc == ("c1@x.com", "c2@x.com")
        assert len(ada.attachments) == 1
        att = ada.attachments[0]
        assert att.filename == "Auditoria ticket atrasados 26-06.xlsx"
        assert att.content == b"fake-xlsx"

    def test_subject_uses_clock_day(self, clock: FrozenClock) -> None:
        acc = BatchAccumulator()
        acc.push_atrasado(_atrasado(1))
        notifier = FakeNotifier()
        d = ReportDispatcher(
            builder=FakeBuilder(), notifier=notifier, clock=clock,
        )
        d.dispatch(acc)
        assert "Cierre de jornada 26-06" in notifier.sent[0].subject

    def test_bucket_without_email_is_skipped(self, clock: FrozenClock) -> None:
        acc = BatchAccumulator()
        acc.push_atrasado(_atrasado(1, agente_email=""))
        notifier = FakeNotifier()
        result = ReportDispatcher(
            builder=FakeBuilder(), notifier=notifier, clock=clock,
        ).dispatch(acc)
        assert result.skipped_no_email == 1
        assert result.emails_sent == 0
        assert notifier.sent == []

    def test_notifier_error_counts_as_failed_continues(
        self, clock: FrozenClock
    ) -> None:
        acc = BatchAccumulator()
        acc.push_atrasado(_atrasado(1, "ada@x.com"))
        acc.push_atrasado(_atrasado(2, "bo@x.com"))
        d = ReportDispatcher(
            builder=FakeBuilder(), notifier=BrokenNotifier(), clock=clock,
        )
        result = d.dispatch(acc)
        assert result.agents_total == 2
        assert result.emails_sent == 0
        assert result.emails_failed == 2

    def test_builder_error_counts_as_failed_does_not_send(
        self, clock: FrozenClock
    ) -> None:
        acc = BatchAccumulator()
        acc.push_atrasado(_atrasado(1, "ada@x.com"))
        notifier = FakeNotifier()
        d = ReportDispatcher(
            builder=BrokenBuilder(), notifier=notifier, clock=clock,
        )
        result = d.dispatch(acc)
        assert result.emails_failed == 1
        assert notifier.sent == []
