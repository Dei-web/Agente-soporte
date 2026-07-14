"""Unit tests for :class:`ProcessBatch`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from core.orchestrator import ProcessBatch
from core.pipelines import PipelineStrategy, Registry
from models import PipelineOutcome
from tests.unit.app.conftest import FakeFreshservice, FakeRepo, make_ticket

if TYPE_CHECKING:
    from clients.freshservice import TicketSummary
    from core.orchestrator import BatchAccumulator


class StubStrategy(PipelineStrategy):
    def __init__(self, outcome: PipelineOutcome) -> None:
        self.outcome = outcome
        self.calls: list[int] = []

    def run(self, ticket: TicketSummary) -> PipelineOutcome:
        self.calls.append(ticket.ticket_id)
        return self.outcome


class TestProcessBatch:
    def test_runs_one_page_and_dispatches_by_status(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
    ) -> None:
        t1 = make_ticket(ticket_id=1, status=2)
        t2 = make_ticket(ticket_id=2, status=4)
        freshservice.pages = [([t1, t2], False)]

        conv_stub = StubStrategy(PipelineOutcome.ATRASADO)
        ia_stub = StubStrategy(PipelineOutcome.DOCUMENTADO)
        reg = Registry()
        reg.register(2, conv_stub)
        reg.register(4, ia_stub)

        batch = ProcessBatch(
            freshservice=freshservice, repo=repo,
            registry=reg, accumulator=accumulator,
        )
        metrics = batch.run()

        assert conv_stub.calls == [1]
        assert ia_stub.calls == [2]
        assert metrics["processed"] == 2
        assert metrics["atrasado"] == 1
        assert metrics["documentado"] == 1

    def test_subtracts_already_processed_ids(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
    ) -> None:
        t1 = make_ticket(ticket_id=1, status=2)
        t2 = make_ticket(ticket_id=2, status=2)
        freshservice.pages = [([t1, t2], False)]
        repo.processed = {1}  # already processed

        stub = StubStrategy(PipelineOutcome.EN_TIEMPO)
        reg = Registry()
        reg.register(2, stub)

        batch = ProcessBatch(
            freshservice=freshservice, repo=repo,
            registry=reg, accumulator=accumulator,
        )
        batch.run()
        assert stub.calls == [2]

    def test_filters_out_non_incident_types(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
    ) -> None:
        t1 = make_ticket(ticket_id=1, status=2, type="Incident")
        t2 = make_ticket(ticket_id=2, status=2, type="Service Request")
        freshservice.pages = [([t1, t2], False)]

        stub = StubStrategy(PipelineOutcome.EN_TIEMPO)
        reg = Registry()
        reg.register(2, stub)

        batch = ProcessBatch(
            freshservice=freshservice, repo=repo,
            registry=reg, accumulator=accumulator,
        )
        batch.run()
        assert stub.calls == [1]

    def test_skips_status_without_strategy(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
    ) -> None:
        t1 = make_ticket(ticket_id=1, status=99)
        freshservice.pages = [([t1], False)]
        reg = Registry()

        batch = ProcessBatch(
            freshservice=freshservice, repo=repo,
            registry=reg, accumulator=accumulator,
        )
        metrics = batch.run()
        assert metrics["skipped_no_route"] == 1
        assert metrics["processed"] == 1

    def test_paginates_until_has_more_false(
        self,
        freshservice: FakeFreshservice,
        repo: FakeRepo,
        accumulator: BatchAccumulator,
    ) -> None:
        page1 = [make_ticket(ticket_id=i, status=2) for i in range(1, 4)]
        page2 = [make_ticket(ticket_id=i, status=2) for i in range(4, 6)]
        freshservice.pages = [(page1, True), (page2, False)]

        stub = StubStrategy(PipelineOutcome.EN_TIEMPO)
        reg = Registry()
        reg.register(2, stub)

        batch = ProcessBatch(
            freshservice=freshservice, repo=repo,
            registry=reg, accumulator=accumulator,
        )
        batch.run()
        assert stub.calls == [1, 2, 3, 4, 5]
