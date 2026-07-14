"""Pipeline strategies, registry and the three concrete pipelines."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import TYPE_CHECKING, Final

from app_logging import get_logger
from audit import m3_corto
from clients.postgres import TicketDoc
from models import (
    AgendadoEntry,
    AnalyzerMetadata,
    AtrasadoEntry,
    PipelineOutcome,
    Score,
    SinDocEntry,
    format_conversation,
)
from models import (
    ConversationMessage as DomainConversationMessage,
)
from work_calendar import business_minutes_between, format_dhm, format_hm

if TYPE_CHECKING:
    from collections.abc import Iterable

    from clients.clock import SystemClock
    from clients.freshservice import (
        ConversationMessage as FSConversationMessage,
    )
    from clients.freshservice import (
        FreshserviceClient,
        TicketSummary,
    )
    from clients.openai import OpenAIDocumentAnalyzer
    from clients.postgres import PostgresTicketRepository
    from core.orchestrator import BatchAccumulator

logger = get_logger(__name__)

_DOCUMENTACION_FIELD: Final[str] = "documentacion"
_DOCUMENTACION_TRUE: Final[str] = "True"
_ID_ESTADO_DOCUMENTADO = 1
_ID_ESTADO_NO_DOCUMENTADO = 2
_ID_ESTADO_ATRASADO = 3
_ID_ESTADO_AGENDADO_RETRASADO = 4
_FECHA_INICIAL_FIELD = "fecha_inicial"


# ─────────────────────────── strategy ABC + registry ───────────────────────────


class PipelineStrategy(ABC):
    @abstractmethod
    def run(self, ticket: TicketSummary) -> PipelineOutcome:
        ...


class Registry:
    def __init__(self) -> None:
        self._by_status: dict[int, PipelineStrategy] = {}

    def register(self, status_id: int, strategy: PipelineStrategy) -> None:
        if status_id in self._by_status:
            existing = type(self._by_status[status_id]).__name__
            raise ValueError(f"status {status_id} already registered to {existing}")
        self._by_status[status_id] = strategy

    def register_many(self, status_ids: Iterable[int], strategy: PipelineStrategy) -> None:
        for sid in status_ids:
            self.register(sid, strategy)

    def get(self, status_id: int) -> PipelineStrategy | None:
        return self._by_status.get(status_id)

    def statuses(self) -> frozenset[int]:
        return frozenset(self._by_status.keys())


# ─────────────────────────── conversation pipeline ───────────────────────────


class ConversationPipeline(PipelineStrategy):
    def __init__(
        self,
        *,
        freshservice: FreshserviceClient,
        repo: PostgresTicketRepository,
        accumulator: BatchAccumulator,
        clock: SystemClock,
        sla_horas_inactividad: int = 16,
    ) -> None:
        self._freshservice = freshservice
        self._repo = repo
        self._accumulator = accumulator
        self._clock = clock
        self._sla_horas = sla_horas_inactividad

    def run(self, ticket: TicketSummary) -> PipelineOutcome:
        if ticket.responder_id is None:
            logger.info("conv_skip_no_agent", ticket_id=ticket.ticket_id)
            return PipelineOutcome.SKIPPED_NO_AGENT

        conversations = self._freshservice.get_conversations(ticket.ticket_id)
        last_activity = self._last_agent_activity(conversations, ticket)
        now = self._clock.now()
        minutes = business_minutes_between(last_activity, now)
        hours = round(minutes / 60.0, 2)

        if hours < self._sla_horas:
            logger.debug(
                "conv_en_tiempo",
                ticket_id=ticket.ticket_id,
                business_hours=hours,
                threshold=self._sla_horas,
            )
            return PipelineOutcome.EN_TIEMPO

        agent = self._freshservice.get_agent(ticket.responder_id)
        estado_ticket = m3_corto().label_or_unknown(ticket.status)
        created_at = _parse_iso(ticket.created_at)
        updated_at = _parse_iso(ticket.updated_at)

        self._accumulator.push_atrasado(
            AtrasadoEntry(
                ticket_id=ticket.ticket_id,
                asunto=ticket.subject,
                tipo_caso=ticket.type or "",
                nombre=agent.full_name,
                responder_id=ticket.responder_id,
                agente_email=agent.email,
                horas_de_atraso_laborales=hours,
                tiempo_formateado=format_hm(minutes=minutes),
                fecha_inicio=created_at,
                fecha_ultima_edicion=updated_at,
                estado_ticket=estado_ticket,
            )
        )

        self._repo.upsert(
            TicketDoc(
                ticket_id=ticket.ticket_id,
                asunto=ticket.subject,
                fecha_creacion=created_at,
                ultima_edicion=updated_at,
                id_estado=_ID_ESTADO_ATRASADO,
                agente=agent.full_name,
                estado_ticket=estado_ticket,
            )
        )

        logger.info(
            "conv_atrasado",
            ticket_id=ticket.ticket_id,
            business_hours=hours,
            agent=agent.full_name,
        )
        return PipelineOutcome.ATRASADO

    @staticmethod
    def _last_agent_activity(
        conversations: list[FSConversationMessage],
        ticket: TicketSummary,
    ) -> datetime:
        agent_msgs = [
            c
            for c in conversations
            if c.user_id == ticket.responder_id and c.incoming is False
        ]
        if not agent_msgs:
            return _parse_iso(ticket.created_at)
        latest = max(agent_msgs, key=lambda c: c.updated_at)
        return _parse_iso(latest.updated_at)


# ─────────────────────────── IA pipeline ───────────────────────────


class IaPipeline(PipelineStrategy):
    def __init__(
        self,
        *,
        freshservice: FreshserviceClient,
        analyzer: OpenAIDocumentAnalyzer,
        repo: PostgresTicketRepository,
        accumulator: BatchAccumulator,
        clock: SystemClock,
    ) -> None:
        self._freshservice = freshservice
        self._analyzer = analyzer
        self._repo = repo
        self._accumulator = accumulator
        self._clock = clock

    def run(self, ticket: TicketSummary) -> PipelineOutcome:
        if ticket.responder_id is None:
            logger.info("ia_skip_no_agent", ticket_id=ticket.ticket_id)
            return PipelineOutcome.SKIPPED_NO_AGENT

        conversations = self._freshservice.get_conversations(ticket.ticket_id)
        conv_text = format_conversation(_to_domain(c) for c in conversations)
        metadata = AnalyzerMetadata(
            asunto=ticket.subject,
            descripcion=ticket.description_text,
        )
        result = self._analyzer.analyze(conv_text, metadata)

        agent = self._freshservice.get_agent(ticket.responder_id)
        estado_ticket = m3_corto().label_or_unknown(ticket.status)
        created_at = _parse_iso(ticket.created_at)
        updated_at = _parse_iso(ticket.updated_at)

        if result.score is Score.VALIDA:
            self._freshservice.patch_custom_field(
                ticket.ticket_id, _DOCUMENTACION_FIELD, _DOCUMENTACION_TRUE
            )
            self._repo.upsert(
                TicketDoc(
                    ticket_id=ticket.ticket_id,
                    asunto=ticket.subject,
                    fecha_creacion=created_at,
                    ultima_edicion=updated_at,
                    id_estado=_ID_ESTADO_DOCUMENTADO,
                    agente=agent.full_name,
                    estado_ticket=estado_ticket,
                )
            )
            logger.info(
                "ia_documentado",
                ticket_id=ticket.ticket_id,
                observacion=result.observacion,
            )
            return PipelineOutcome.DOCUMENTADO

        if result.score is Score.INCOHERENTE:
            self._freshservice.patch_custom_field(
                ticket.ticket_id, _DOCUMENTACION_FIELD, _DOCUMENTACION_TRUE
            )
            self._repo.upsert(
                TicketDoc(
                    ticket_id=ticket.ticket_id,
                    asunto=ticket.subject,
                    fecha_creacion=created_at,
                    ultima_edicion=updated_at,
                    id_estado=_ID_ESTADO_NO_DOCUMENTADO,
                    agente=agent.full_name,
                    estado_ticket=estado_ticket,
                )
            )
            logger.info(
                "ia_incoherente",
                ticket_id=ticket.ticket_id,
                observacion=result.observacion,
            )
            return PipelineOutcome.INCOHERENTE

        tiempo_abierto = format_dhm(
            minutes=int((self._clock.now() - created_at).total_seconds() // 60)
        )
        self._accumulator.push_sin_doc(
            SinDocEntry(
                ticket_id=ticket.ticket_id,
                asunto=ticket.subject,
                tipo=ticket.type or "",
                nombre=agent.full_name,
                responder_id=ticket.responder_id,
                agente_email=agent.email,
                fecha_creacion=created_at,
                ultima_modificacion=updated_at,
                tiempo_abierto=tiempo_abierto,
                estado_ticket=estado_ticket,
            )
        )
        self._repo.upsert(
            TicketDoc(
                ticket_id=ticket.ticket_id,
                asunto=ticket.subject,
                fecha_creacion=created_at,
                ultima_edicion=updated_at,
                id_estado=_ID_ESTADO_ATRASADO,
                agente=agent.full_name,
                estado_ticket=estado_ticket,
            )
        )
        logger.info(
            "ia_sin_doc",
            ticket_id=ticket.ticket_id,
            observacion=result.observacion,
            agent=agent.full_name,
        )
        return PipelineOutcome.SIN_DOC


# ─────────────────────────── agendado pipeline ───────────────────────────


class AgendadoPipeline(PipelineStrategy):
    def __init__(
        self,
        *,
        freshservice: FreshserviceClient,
        repo: PostgresTicketRepository,
        accumulator: BatchAccumulator,
        clock: SystemClock,
        sla_horas_agendado: int = 8,
    ) -> None:
        self._freshservice = freshservice
        self._repo = repo
        self._accumulator = accumulator
        self._clock = clock
        self._sla_horas = sla_horas_agendado

    def run(self, ticket: TicketSummary) -> PipelineOutcome:
        if ticket.responder_id is None:
            logger.info("agend_skip_no_agent", ticket_id=ticket.ticket_id)
            return PipelineOutcome.SKIPPED_NO_AGENT

        fecha_inicial_raw = ticket.custom_fields.get(_FECHA_INICIAL_FIELD)
        if not isinstance(fecha_inicial_raw, str) or not fecha_inicial_raw:
            logger.info(
                "agend_skip_no_fecha_inicial",
                ticket_id=ticket.ticket_id,
            )
            return PipelineOutcome.SKIPPED_NO_FECHA_INICIAL

        fecha_inicial = _parse_iso(fecha_inicial_raw)
        now = self._clock.now()
        minutes = business_minutes_between(fecha_inicial, now)
        hours = round(minutes / 60.0, 2)

        if hours <= self._sla_horas:
            logger.debug(
                "agend_en_tiempo",
                ticket_id=ticket.ticket_id,
                business_hours=hours,
                threshold=self._sla_horas,
            )
            return PipelineOutcome.EN_TIEMPO

        agent = self._freshservice.get_agent(ticket.responder_id)
        estado_ticket = m3_corto().label_or_unknown(ticket.status)
        created_at = _parse_iso(ticket.created_at)
        updated_at = _parse_iso(ticket.updated_at)

        self._accumulator.push_agendado(
            AgendadoEntry(
                ticket_id=ticket.ticket_id,
                asunto=ticket.subject,
                tipo_caso=ticket.type or "",
                nombre=agent.full_name,
                responder_id=ticket.responder_id,
                agente_email=agent.email,
                horas_de_atraso_laborales=hours,
                tiempo_formateado=format_dhm(minutes=minutes),
                fecha_inicio=created_at,
                fecha_ultima_edicion=updated_at,
                estado_ticket=estado_ticket,
            )
        )

        self._repo.upsert(
            TicketDoc(
                ticket_id=ticket.ticket_id,
                asunto=ticket.subject,
                fecha_creacion=created_at,
                ultima_edicion=updated_at,
                id_estado=_ID_ESTADO_AGENDADO_RETRASADO,
                agente=agent.full_name,
                estado_ticket=estado_ticket,
            )
        )

        logger.info(
            "agend_atrasado",
            ticket_id=ticket.ticket_id,
            business_hours=hours,
            agent=agent.full_name,
        )
        return PipelineOutcome.AGENDADO_RETRASADO


# ─────────────────────────── helpers ───────────────────────────


def _to_domain(c: FSConversationMessage) -> DomainConversationMessage:
    return DomainConversationMessage(
        incoming=c.incoming,
        from_email=c.from_email or "",
        to_emails=c.to_emails,
        body_text=c.body_text,
    )


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)
