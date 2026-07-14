"""Unit tests for :mod:`app.process.strategy`."""

from __future__ import annotations

import pytest

from clients.freshservice import TicketSummary
from core.pipelines import PipelineStrategy, Registry
from models import PipelineOutcome


class StubStrategy(PipelineStrategy):
    def __init__(self, outcome: PipelineOutcome) -> None:
        self.outcome = outcome
        self.calls: list[int] = []

    def run(self, ticket: TicketSummary) -> PipelineOutcome:
        self.calls.append(ticket.ticket_id)
        return self.outcome


def _ticket(status: int) -> TicketSummary:
    return TicketSummary(
        ticket_id=1,
        status=status,
        type="Incident",
        subject="x",
        description_text="",
        responder_id=None,
        requester_id=None,
        created_at="2026-06-20T08:00:00+00:00",
        updated_at="2026-06-20T08:00:00+00:00",
        custom_fields={},
        raw={},
    )


class TestRegistry:
    def test_register_and_get(self) -> None:
        reg = Registry()
        strat = StubStrategy(PipelineOutcome.EN_TIEMPO)
        reg.register(2, strat)
        assert reg.get(2) is strat

    def test_get_unknown_returns_none(self) -> None:
        reg = Registry()
        assert reg.get(99) is None

    def test_register_many(self) -> None:
        reg = Registry()
        s = StubStrategy(PipelineOutcome.ATRASADO)
        reg.register_many((2, 3, 7, 8, 10, 11), s)
        for sid in (2, 3, 7, 8, 10, 11):
            assert reg.get(sid) is s

    def test_duplicate_registration_raises(self) -> None:
        reg = Registry()
        reg.register(2, StubStrategy(PipelineOutcome.EN_TIEMPO))
        with pytest.raises(ValueError, match=r"already registered"):
            reg.register(2, StubStrategy(PipelineOutcome.ATRASADO))

    def test_statuses_returns_registered_ids(self) -> None:
        reg = Registry()
        s = StubStrategy(PipelineOutcome.EN_TIEMPO)
        reg.register_many((2, 3), s)
        assert set(reg.statuses()) == {2, 3}
