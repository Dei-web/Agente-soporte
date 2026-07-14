"""Unit tests for :class:`AgendadoPipeline`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from clients.freshservice import AgentInfo
from core.pipelines import AgendadoPipeline
from models import PipelineOutcome
from tests.unit.app.conftest import (
    FakeFreshservice,
    FakeRepo,
    FrozenClock,
    make_ticket,
)

if TYPE_CHECKING:
    from core.orchestrator import BatchAccumulator


class TestAgendadoPipeline:
    def test_skipped_when_no_responder(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
    ) -> None:
        pipe = AgendadoPipeline(
            freshservice=freshservice, repo=repo,
            accumulator=accumulator, clock=clock,
        )
        ticket = make_ticket(ticket_id=1, status=6, responder_id=None)
        assert pipe.run(ticket) is PipelineOutcome.SKIPPED_NO_AGENT

    def test_skipped_when_no_fecha_inicial(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
    ) -> None:
        pipe = AgendadoPipeline(
            freshservice=freshservice, repo=repo,
            accumulator=accumulator, clock=clock,
        )
        ticket = make_ticket(
            ticket_id=1, status=6, responder_id=99, custom_fields={}
        )
        assert pipe.run(ticket) is PipelineOutcome.SKIPPED_NO_FECHA_INICIAL
        assert repo.upserts == []

    def test_en_tiempo_within_sla(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
    ) -> None:
        ticket = make_ticket(
            ticket_id=1, status=6, responder_id=99,
            custom_fields={"fecha_inicial": "2026-06-26T19:00:00+00:00"},  # 1h ago
        )
        pipe = AgendadoPipeline(
            freshservice=freshservice, repo=repo, accumulator=accumulator,
            clock=clock, sla_horas_agendado=8,
        )
        assert pipe.run(ticket) is PipelineOutcome.EN_TIEMPO
        assert repo.upserts == []

    def test_atrasado_pushes_entry_and_upserts_id_estado_4(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
    ) -> None:
        ticket = make_ticket(
            ticket_id=77, status=6, responder_id=99,
            subject="Reunión X",
            type="Incident",
            custom_fields={"fecha_inicial": "2026-06-15T13:00:00+00:00"},
        )
        freshservice.agents[99] = AgentInfo(99, "Ada", "L", "ada@x")
        pipe = AgendadoPipeline(
            freshservice=freshservice, repo=repo, accumulator=accumulator,
            clock=clock, sla_horas_agendado=8,
        )
        outcome = pipe.run(ticket)
        assert outcome is PipelineOutcome.AGENDADO_RETRASADO

        # Entry pushed.
        entries = accumulator.agendados()
        assert len(entries) == 1
        e = entries[0]
        assert e.ticket_id == 77
        assert e.asunto == "Reunión X"
        assert e.tipo_caso == "Incident"
        assert e.responder_id == 99
        assert e.agente_email == "ada@x"
        assert e.estado == "Atrasado Agendado"
        assert e.horas_de_atraso_laborales > 8.0
        assert "d " in e.tiempo_formateado and "h " in e.tiempo_formateado

        # Repo upsert id_estado=4.
        assert repo.upserts[0].id_estado == 4
        assert repo.upserts[0].agente == "Ada L"
