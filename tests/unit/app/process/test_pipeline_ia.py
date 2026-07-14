"""Unit tests for :class:`IaPipeline`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from clients.freshservice import AgentInfo, ConversationMessage
from core.pipelines import IaPipeline
from models import PipelineOutcome
from tests.unit.app.conftest import (
    FakeAnalyzer,
    FakeFreshservice,
    FakeRepo,
    FrozenClock,
    make_ticket,
)

if TYPE_CHECKING:
    from core.orchestrator import BatchAccumulator


def _msg(incoming: bool = False, body: str = "hola") -> ConversationMessage:
    return ConversationMessage(
        conversation_id=1,
        user_id=999,
        incoming=incoming,
        from_email="x@y.com",
        to_emails=("a@b.com",),
        body_text=body,
        created_at="2026-06-20T08:00:00+00:00",
        updated_at="2026-06-20T08:00:00+00:00",
    )


def _build_pipeline(
    *,
    freshservice: FakeFreshservice,
    repo: FakeRepo,
    accumulator: BatchAccumulator,
    clock: FrozenClock,
    analyzer: FakeAnalyzer,
) -> IaPipeline:
    return IaPipeline(
        freshservice=freshservice,
        analyzer=analyzer,
        repo=repo,
        accumulator=accumulator,
        clock=clock,
    )


class TestIaPipeline:
    def test_skipped_when_no_responder(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
        analyzer_valida: FakeAnalyzer,
    ) -> None:
        pipe = _build_pipeline(
            freshservice=freshservice, repo=repo, accumulator=accumulator,
            clock=clock, analyzer=analyzer_valida,
        )
        ticket = make_ticket(ticket_id=1, status=4, responder_id=None)
        assert pipe.run(ticket) is PipelineOutcome.SKIPPED_NO_AGENT
        assert analyzer_valida.calls == []
        assert freshservice.patches == []
        assert repo.upserts == []

    def test_valida_patches_and_upserts_id_estado_1(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
        analyzer_valida: FakeAnalyzer,
    ) -> None:
        ticket = make_ticket(ticket_id=10, status=4, responder_id=99)
        freshservice.conversations[10] = [_msg()]
        freshservice.agents[99] = AgentInfo(99, "Ada", "L", "ada@x")
        pipe = _build_pipeline(
            freshservice=freshservice, repo=repo, accumulator=accumulator,
            clock=clock, analyzer=analyzer_valida,
        )
        assert pipe.run(ticket) is PipelineOutcome.DOCUMENTADO
        assert freshservice.patches == [(10, "documentacion", "True")]
        assert len(repo.upserts) == 1
        assert repo.upserts[0].id_estado == 1
        assert accumulator.totals()["sin_doc"] == 0

    def test_incoherente_patches_and_upserts_id_estado_2(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
        analyzer_incoherente: FakeAnalyzer,
    ) -> None:
        ticket = make_ticket(ticket_id=11, status=4, responder_id=99)
        freshservice.conversations[11] = [_msg()]
        freshservice.agents[99] = AgentInfo(99, "Ada", "L", "ada@x")
        pipe = _build_pipeline(
            freshservice=freshservice, repo=repo, accumulator=accumulator,
            clock=clock, analyzer=analyzer_incoherente,
        )
        assert pipe.run(ticket) is PipelineOutcome.INCOHERENTE
        assert freshservice.patches == [(11, "documentacion", "True")]
        assert repo.upserts[0].id_estado == 2

    def test_sin_doc_pushes_entry_and_upserts_id_estado_3(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
        analyzer_sin_doc: FakeAnalyzer,
    ) -> None:
        ticket = make_ticket(
            ticket_id=12,
            status=4,
            responder_id=99,
            created_at="2026-06-20T13:00:00+00:00",
            type="Incident",
        )
        freshservice.conversations[12] = [_msg()]
        freshservice.agents[99] = AgentInfo(99, "Ada", "L", "ada@x")
        pipe = _build_pipeline(
            freshservice=freshservice, repo=repo, accumulator=accumulator,
            clock=clock, analyzer=analyzer_sin_doc,
        )
        outcome = pipe.run(ticket)
        assert outcome is PipelineOutcome.SIN_DOC
        # NO PATCH for sin_doc.
        assert freshservice.patches == []
        # Repo upsert with id_estado=3.
        assert repo.upserts[0].id_estado == 3
        # Accumulator pushed a SinDocEntry.
        sin_doc = accumulator.sin_doc()
        assert len(sin_doc) == 1
        entry = sin_doc[0]
        assert entry.ticket_id == 12
        assert entry.tipo == "Incident"
        assert entry.nombre == "Ada L"
        assert entry.responder_id == 99
        assert "d " in entry.tiempo_abierto and "h " in entry.tiempo_abierto
        assert entry.estado == "sin documentacion"

    def test_analyzer_receives_metadata_and_conversation_text(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
        clock: FrozenClock,
        analyzer_valida: FakeAnalyzer,
    ) -> None:
        ticket = make_ticket(
            ticket_id=20,
            status=4,
            responder_id=99,
            subject="Asunto X",
            description_text="Desc X",
        )
        freshservice.conversations[20] = [_msg(incoming=True, body="cliente")]
        freshservice.agents[99] = AgentInfo(99, "A", "B", "a@b")
        pipe = _build_pipeline(
            freshservice=freshservice, repo=repo, accumulator=accumulator,
            clock=clock, analyzer=analyzer_valida,
        )
        pipe.run(ticket)
        assert len(analyzer_valida.calls) == 1
        text, meta = analyzer_valida.calls[0]
        assert meta.asunto == "Asunto X"
        assert meta.descripcion == "Desc X"
        assert "cliente" in text
