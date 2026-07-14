"""Tipos de dominio compartidos — dataclasses, enums, errores y formatters."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime


# ─────────────────────────── errors ───────────────────────────


class DomainError(Exception):
    """Base class for all expected errors raised by the domain or use cases."""


class TicketSinAgenteError(DomainError):
    """Ticket has no responder_id assigned."""

    def __init__(self, ticket_id: int) -> None:
        super().__init__(f"ticket {ticket_id} has no responder_id assigned")
        self.ticket_id = ticket_id


class StateUnknownError(DomainError):
    """A status code is not present in the expected state map."""

    def __init__(self, status: int, map_name: str) -> None:
        super().__init__(f"status {status} not present in map {map_name!r}")
        self.status = status
        self.map_name = map_name


class AnalyzerInvalidOutputError(DomainError):
    """OpenAI returned a structure that does not match the expected schema."""


class ExternalServiceError(DomainError):
    """Wraps an irrecoverable error from an external service (Freshservice, OpenAI, ...)."""

    def __init__(self, service: str, message: str) -> None:
        super().__init__(f"{service}: {message}")
        self.service = service


# ─────────────────────────── processing ───────────────────────────


class PipelineOutcome(Enum):
    """Classification of what happened to a single ticket inside a pipeline."""

    DOCUMENTADO = "documentado"
    INCOHERENTE = "incoherente"
    SIN_DOC = "sin_doc"
    ATRASADO = "atrasado"
    AGENDADO_RETRASADO = "agendado_retrasado"
    EN_TIEMPO = "en_tiempo"
    SKIPPED_NO_AGENT = "skipped_no_agent"
    SKIPPED_NO_FECHA_INICIAL = "skipped_no_fecha_inicial"
    SKIPPED_NO_ROUTE = "skipped_no_route"


@dataclass(frozen=True)
class AtrasadoEntry:
    ticket_id: int
    asunto: str
    tipo_caso: str
    nombre: str
    responder_id: int
    agente_email: str
    horas_de_atraso_laborales: float
    tiempo_formateado: str
    fecha_inicio: datetime
    fecha_ultima_edicion: datetime
    estado_ticket: str
    estado: str = "Atrasado"


@dataclass(frozen=True)
class SinDocEntry:
    ticket_id: int
    asunto: str
    tipo: str
    nombre: str
    responder_id: int
    agente_email: str
    fecha_creacion: datetime
    ultima_modificacion: datetime
    tiempo_abierto: str
    estado_ticket: str
    estado: str = "sin documentacion"


@dataclass(frozen=True)
class AgendadoEntry:
    ticket_id: int
    asunto: str
    tipo_caso: str
    nombre: str
    responder_id: int
    agente_email: str
    horas_de_atraso_laborales: float
    tiempo_formateado: str
    fecha_inicio: datetime
    fecha_ultima_edicion: datetime
    estado_ticket: str
    estado: str = "Atrasado Agendado"


# ─────────────────────────── validation ───────────────────────────


class Score(Enum):
    """Documentation quality score emitted by the analyzer."""

    SIN_DOC = 0.0
    INCOHERENTE = 0.5
    VALIDA = 1.0

    @classmethod
    def from_value(cls, value: float) -> Self:
        for candidate in cls:
            if candidate.value == value:
                return candidate
        raise ValueError(
            f"validacion={value!r} is not one of {[s.value for s in cls]}"
        )


@dataclass(frozen=True)
class AnalyzerMetadata:
    """Ticket metadata injected into the analyzer user prompt."""

    asunto: str
    descripcion: str


@dataclass(frozen=True)
class ValidationResult:
    """Parsed answer from the OpenAI analyzer."""

    score: Score
    observacion: str


# ─────────────────────────── conversation ───────────────────────────


@dataclass(frozen=True)
class ConversationMessage:
    """Single conversation entry, normalized for the analyzer prompt."""

    incoming: bool
    from_email: str
    to_emails: tuple[str, ...]
    body_text: str


def _format_message(msg: ConversationMessage) -> str:
    autor = "- Cliente" if msg.incoming else "- Ag"
    to = ", ".join(msg.to_emails)
    cuerpo = msg.body_text.strip()
    return f'{autor} (de: {msg.from_email} \u2192 para: {to}): "{cuerpo}"'


def format_conversation(messages: Iterable[ConversationMessage]) -> str:
    """Render messages into the exact string the analyzer prompt expects."""
    body = "\n\n".join(_format_message(m) for m in messages)
    return f"{{\n{body}\n}}"


# ─────────────────────────── report ───────────────────────────
