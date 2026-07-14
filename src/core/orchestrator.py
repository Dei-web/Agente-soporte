"""Batch orchestrator and thread-safe accumulator."""

from __future__ import annotations

from collections import Counter
from threading import Lock
from typing import TYPE_CHECKING

from app_logging import bind_correlation, get_logger
from models import (
    AgendadoEntry,
    AtrasadoEntry,
    PipelineOutcome,
    SinDocEntry,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from clients.freshservice import FreshserviceClient, TicketSummary
    from clients.postgres import PostgresTicketRepository
    from core.pipelines import Registry

logger = get_logger(__name__)

_FILTER_QUERY = "Documentacion:'False'"
_INCIDENT_TYPE = "Incident"


class BatchAccumulator:
    def __init__(self) -> None:
        self._lock = Lock()
        self._atrasados: dict[int, AtrasadoEntry] = {}
        self._sin_doc: dict[int, SinDocEntry] = {}
        self._agendados: dict[int, AgendadoEntry] = {}

    def push_atrasado(self, entry: AtrasadoEntry) -> bool:
        with self._lock:
            if entry.ticket_id in self._atrasados:
                return False
            self._atrasados[entry.ticket_id] = entry
            return True

    def push_sin_doc(self, entry: SinDocEntry) -> bool:
        with self._lock:
            if entry.ticket_id in self._sin_doc:
                return False
            self._sin_doc[entry.ticket_id] = entry
            return True

    def push_agendado(self, entry: AgendadoEntry) -> bool:
        with self._lock:
            if entry.ticket_id in self._agendados:
                return False
            self._agendados[entry.ticket_id] = entry
            return True

    def atrasados(self) -> tuple[AtrasadoEntry, ...]:
        with self._lock:
            return tuple(self._atrasados.values())

    def sin_doc(self) -> tuple[SinDocEntry, ...]:
        with self._lock:
            return tuple(self._sin_doc.values())

    def agendados(self) -> tuple[AgendadoEntry, ...]:
        with self._lock:
            return tuple(self._agendados.values())

    def totals(self) -> dict[str, int]:
        with self._lock:
            return {
                "atrasados": len(self._atrasados),
                "sin_doc": len(self._sin_doc),
                "agendados": len(self._agendados),
            }


class ProcessBatch:
    def __init__(
        self,
        *,
        freshservice: FreshserviceClient,
        repo: PostgresTicketRepository,
        registry: Registry,
        accumulator: BatchAccumulator,
    ) -> None:
        self._freshservice = freshservice
        self._repo = repo
        self._registry = registry
        self._accumulator = accumulator

    def run(self) -> dict[str, int]:
        already_processed = self._repo.select_processed_ids()
        logger.info("batch_start", already_processed=len(already_processed))

        metrics: Counter[str] = Counter()
        for ticket in self._iterate_candidates(already_processed):
            outcome = self._dispatch(ticket)
            metrics[outcome.value] += 1
            metrics["processed"] += 1

        totals = self._accumulator.totals()
        logger.info(
            "batch_end",
            processed=metrics["processed"],
            atrasados=totals["atrasados"],
            sin_doc=totals["sin_doc"],
            agendados=totals["agendados"],
            **{k: v for k, v in metrics.items() if k != "processed"},
        )
        return dict(metrics)

    def _iterate_candidates(
        self, already_processed: set[int]
    ) -> Iterator[TicketSummary]:
        page = 1
        while True:
            tickets, has_more = self._freshservice.list_by_filter(
                _FILTER_QUERY, page=page
            )
            for t in tickets:
                if t.type != _INCIDENT_TYPE:
                    continue
                if t.ticket_id in already_processed:
                    continue
                yield t
            if not has_more:
                return
            page += 1

    def _dispatch(self, ticket: TicketSummary) -> PipelineOutcome:
        strategy = self._registry.get(ticket.status)
        if strategy is None:
            logger.warning(
                "ticket_no_route",
                ticket_id=ticket.ticket_id,
                status=ticket.status,
            )
            return PipelineOutcome.SKIPPED_NO_ROUTE

        with bind_correlation(f"ticket-{ticket.ticket_id}"):
            return strategy.run(ticket)
