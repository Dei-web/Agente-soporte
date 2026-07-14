"""Shared fixtures for pipeline tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest

from clients.freshservice import (
    AgentInfo,
    ConversationMessage,
    StatusChoice,
    TicketSummary,
)
from core.orchestrator import BatchAccumulator
from models import (
    AnalyzerMetadata,
    Score,
    ValidationResult,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

    from clients.postgres import TicketDoc


def make_ticket(
    *,
    ticket_id: int = 100,
    status: int = 2,
    type: str | None = "Incident",
    subject: str = "Asunto demo",
    description_text: str = "Descripción demo",
    responder_id: int | None = 999,
    requester_id: int | None = 1,
    created_at: str = "2026-06-20T08:00:00+00:00",
    updated_at: str = "2026-06-20T08:00:00+00:00",
    custom_fields: dict[str, object] | None = None,
) -> TicketSummary:
    return TicketSummary(
        ticket_id=ticket_id,
        status=status,
        type=type,
        subject=subject,
        description_text=description_text,
        responder_id=responder_id,
        requester_id=requester_id,
        created_at=created_at,
        updated_at=updated_at,
        custom_fields=custom_fields or {},
        raw={},
    )


@dataclass
class FakeFreshservice:
    tickets: dict[int, TicketSummary] = field(default_factory=dict)
    agents: dict[int, AgentInfo] = field(default_factory=dict)
    conversations: dict[int, list[ConversationMessage]] = field(default_factory=dict)
    pages: list[tuple[list[TicketSummary], bool]] = field(default_factory=list)
    patches: list[tuple[int, str, object]] = field(default_factory=list)
    status_choices: list[StatusChoice] = field(default_factory=list)

    def get_ticket(
        self, ticket_id: int, *, include_conversations: bool = False
    ) -> TicketSummary:
        return self.tickets[ticket_id]

    def get_agent(self, agent_id: int) -> AgentInfo:
        return self.agents[agent_id]

    def get_conversations(self, ticket_id: int) -> list[ConversationMessage]:
        return list(self.conversations.get(ticket_id, ()))

    def list_by_filter(
        self,
        query: str,
        page: int,
    ) -> tuple[list[TicketSummary], bool]:
        if not self.pages:
            return ([], False)
        idx = page - 1
        if idx >= len(self.pages):
            return ([], False)
        return self.pages[idx]

    def patch_custom_field(self, ticket_id: int, field: str, value: object) -> None:
        self.patches.append((ticket_id, field, value))

    def get_status_choices(self) -> list[StatusChoice]:
        return list(self.status_choices)


@dataclass
class FakeRepo:
    processed: set[int] = field(default_factory=set)
    upserts: list[TicketDoc] = field(default_factory=list)

    def select_processed_ids(self) -> set[int]:
        return set(self.processed)

    def upsert(self, doc: TicketDoc) -> None:
        self.upserts.append(doc)

    def upsert_many(self, docs: Iterable[TicketDoc]) -> int:
        added = list(docs)
        self.upserts.extend(added)
        return len(added)


@dataclass
class FrozenClock:
    instant: datetime

    def now(self) -> datetime:
        return self.instant


@dataclass
class FakeAnalyzer:
    result: ValidationResult
    calls: list[tuple[str, AnalyzerMetadata]] = field(default_factory=list)

    def analyze(
        self, conversation: str, metadata: AnalyzerMetadata
    ) -> ValidationResult:
        self.calls.append((conversation, metadata))
        return self.result


@pytest.fixture
def freshservice() -> FakeFreshservice:
    return FakeFreshservice()


@pytest.fixture
def repo() -> FakeRepo:
    return FakeRepo()


@pytest.fixture
def accumulator() -> BatchAccumulator:
    return BatchAccumulator()


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock(instant=datetime(2026, 6, 26, 20, 0, tzinfo=UTC))


@pytest.fixture
def analyzer_valida() -> FakeAnalyzer:
    return FakeAnalyzer(
        result=ValidationResult(score=Score.VALIDA, observacion="buena")
    )


@pytest.fixture
def analyzer_sin_doc() -> FakeAnalyzer:
    return FakeAnalyzer(
        result=ValidationResult(score=Score.SIN_DOC, observacion="nada")
    )


@pytest.fixture
def analyzer_incoherente() -> FakeAnalyzer:
    return FakeAnalyzer(
        result=ValidationResult(score=Score.INCOHERENTE, observacion="meh")
    )


__all__ = [
    "AgentInfo",
    "Any",
    "ConversationMessage",
    "FakeAnalyzer",
    "FakeFreshservice",
    "FakeRepo",
    "FrozenClock",
    "make_ticket",
]
