"""Unit tests for :class:`ConversationPipeline`."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from clients.freshservice import AgentInfo, ConversationMessage
from core.pipelines import ConversationPipeline
from models import PipelineOutcome
from tests.unit.app.conftest import (
    FakeFreshservice,
    FakeRepo,
    FrozenClock,
    make_ticket,
)

if TYPE_CHECKING:
    from core.orchestrator import BatchAccumulator


def _msg(
    *,
    user_id: int | None = None,
    incoming: bool = False,
    updated_at: str = "2026-06-20T08:00:00+00:00",
    conv_id: int = 1,
) -> ConversationMessage:
    return ConversationMessage(
        conversation_id=conv_id,
        user_id=user_id,
        incoming=incoming,
        from_email="x@y.com",
        to_emails=("a@b.com",),
        body_text="hola",
        created_at=updated_at,
        updated_at=updated_at,
    )


class TestConversationPipeline:
    def test_skipped_when_no_responder(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
    ) -> None:
        pipe = ConversationPipeline(
            freshservice=freshservice,
            repo=repo,
            accumulator=accumulator,
            clock=clock,
        )
        ticket = make_ticket(ticket_id=1, status=2, responder_id=None)
        assert pipe.run(ticket) is PipelineOutcome.SKIPPED_NO_AGENT
        assert repo.upserts == []
        assert accumulator.totals()["atrasados"] == 0

    def test_en_tiempo_no_side_effects(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
    ) -> None:
        ticket = make_ticket(
            ticket_id=1,
            status=2,
            responder_id=99,
            created_at="2026-06-26T13:00:00+00:00",  # 1h before clock (20:00 UTC)
        )
        freshservice.conversations[1] = [
            _msg(user_id=99, incoming=False, updated_at="2026-06-26T19:00:00+00:00"),
        ]
        pipe = ConversationPipeline(
            freshservice=freshservice,
            repo=repo,
            accumulator=accumulator,
            clock=clock,
            sla_horas_inactividad=16,
        )
        assert pipe.run(ticket) is PipelineOutcome.EN_TIEMPO
        assert repo.upserts == []
        assert accumulator.totals()["atrasados"] == 0

    def test_atrasado_pushes_entry_and_upserts(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
    ) -> None:
        # No agent replies → last activity is created_at, way back.
        ticket = make_ticket(
            ticket_id=42,
            status=2,
            responder_id=99,
            created_at="2026-06-15T13:00:00+00:00",  # business days ago
            updated_at="2026-06-15T13:00:00+00:00",
            subject="Solicito reset",
            type="Incident",
        )
        freshservice.conversations[42] = []  # no replies
        freshservice.agents[99] = AgentInfo(
            agent_id=99, first_name="Ada", last_name="Lovelace", email="ada@x.com"
        )

        pipe = ConversationPipeline(
            freshservice=freshservice,
            repo=repo,
            accumulator=accumulator,
            clock=clock,
            sla_horas_inactividad=16,
        )
        outcome = pipe.run(ticket)
        assert outcome is PipelineOutcome.ATRASADO

        # Accumulator received an AtrasadoEntry.
        atrasados = accumulator.atrasados()
        assert len(atrasados) == 1
        entry = atrasados[0]
        assert entry.ticket_id == 42
        assert entry.asunto == "Solicito reset"
        assert entry.tipo_caso == "Incident"
        assert entry.nombre == "Ada Lovelace"
        assert entry.responder_id == 99
        assert entry.agente_email == "ada@x.com"
        assert entry.estado == "Atrasado"
        assert entry.horas_de_atraso_laborales > 16.0
        assert "h " in entry.tiempo_formateado and "min" in entry.tiempo_formateado

        # Repo upsert with id_estado=3.
        assert len(repo.upserts) == 1
        doc = repo.upserts[0]
        assert doc.ticket_id == 42
        assert doc.id_estado == 3
        assert doc.agente == "Ada Lovelace"
        assert isinstance(doc.fecha_creacion, datetime)

    def test_picks_latest_agent_reply_not_oldest(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
    ) -> None:
        ticket = make_ticket(
            ticket_id=10,
            status=2,
            responder_id=99,
            created_at="2026-06-01T13:00:00+00:00",
        )
        # Old agent reply + recent agent reply + customer reply.
        freshservice.conversations[10] = [
            _msg(
                user_id=99, incoming=False,
                updated_at="2026-06-02T13:00:00+00:00", conv_id=1,
            ),
            _msg(  # customer — must be ignored
                user_id=500, incoming=True,
                updated_at="2026-06-26T19:00:00+00:00", conv_id=2,
            ),
            _msg(
                user_id=99, incoming=False,
                updated_at="2026-06-26T19:00:00+00:00", conv_id=3,
            ),
        ]
        freshservice.agents[99] = AgentInfo(99, "Ada", "L", "ada@x")
        pipe = ConversationPipeline(
            freshservice=freshservice,
            repo=repo,
            accumulator=accumulator,
            clock=clock,
            sla_horas_inactividad=16,
        )
        # latest agent activity is 2026-06-26 19:00, only 1 hour ago → en tiempo
        assert pipe.run(ticket) is PipelineOutcome.EN_TIEMPO
