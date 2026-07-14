"""Excel report builder — types, formatters and openpyxl implementation."""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from typing import TYPE_CHECKING, Final

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from work_calendar import BOGOTA

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime

    from models import AgendadoEntry, AtrasadoEntry, SinDocEntry

COLUMNS: Final[tuple[str, ...]] = (
    "Agente",
    "Ticket_ID",
    "Tipo",
    "Asunto",
    "Creado_El",
    "Ultima_Edicion",
    "Estado_Auditoria",
    "Tiempo_Abierto",
    "Horas_Atraso",
    "Estado_Ticket",
)

ESTADO_NO_DOCUMENTADO: Final[str] = "No Documentado"

_SHEET_NAME: Final[str] = "Tickets"
_HEADER_FILL: Final[PatternFill] = PatternFill(fill_type="solid", fgColor="FFD9E1F2")
_HEADER_FONT: Final[Font] = Font(bold=True)
_MAX_COL_WIDTH: Final[int] = 60


def format_excel_date(value: datetime) -> str:
    return value.astimezone(BOGOTA).strftime("%d/%m/%Y")


def calc_diferencia(start: datetime, end: datetime) -> str:
    delta = end - start
    total_seconds = int(delta.total_seconds())
    if total_seconds < 0:
        return ""
    days, rem = divmod(total_seconds, 86_400)
    hours, rem = divmod(rem, 3_600)
    minutes = rem // 60
    return f"{days}d {hours}h {minutes}m"


@dataclass(frozen=True)
class ReportRow:
    agente: str
    ticket_id: int
    tipo: str
    asunto: str
    creado_el: str
    ultima_edicion: str
    estado_auditoria: str
    tiempo_abierto: str
    horas_atraso: str
    estado_ticket: str

    def as_tuple(self) -> tuple[str | int, ...]:
        return (
            self.agente,
            self.ticket_id,
            self.tipo,
            self.asunto,
            self.creado_el,
            self.ultima_edicion,
            self.estado_auditoria,
            self.tiempo_abierto,
            self.horas_atraso,
            self.estado_ticket,
        )


@dataclass(frozen=True)
class AgentBucket:
    agente_email: str
    agente_nombre: str
    rows: tuple[ReportRow, ...] = field(default_factory=tuple)

    @property
    def total(self) -> int:
        return len(self.rows)


def row_from_atrasado(entry: AtrasadoEntry) -> ReportRow:
    return ReportRow(
        agente=entry.nombre,
        ticket_id=entry.ticket_id,
        tipo=entry.tipo_caso,
        asunto=entry.asunto,
        creado_el=format_excel_date(entry.fecha_inicio),
        ultima_edicion=format_excel_date(entry.fecha_ultima_edicion),
        estado_auditoria=entry.estado,
        tiempo_abierto=calc_diferencia(entry.fecha_inicio, entry.fecha_ultima_edicion),
        horas_atraso=f"{entry.horas_de_atraso_laborales}h",
        estado_ticket=entry.estado_ticket,
    )


def row_from_sin_doc(entry: SinDocEntry) -> ReportRow:
    return ReportRow(
        agente=entry.nombre,
        ticket_id=entry.ticket_id,
        tipo=entry.tipo,
        asunto=entry.asunto,
        creado_el=format_excel_date(entry.fecha_creacion),
        ultima_edicion=format_excel_date(entry.ultima_modificacion),
        estado_auditoria=ESTADO_NO_DOCUMENTADO,
        tiempo_abierto=entry.tiempo_abierto,
        horas_atraso="",
        estado_ticket=entry.estado_ticket,
    )


def row_from_agendado(entry: AgendadoEntry) -> ReportRow:
    return ReportRow(
        agente=entry.nombre,
        ticket_id=entry.ticket_id,
        tipo=entry.tipo_caso,
        asunto=entry.asunto,
        creado_el=format_excel_date(entry.fecha_inicio),
        ultima_edicion=format_excel_date(entry.fecha_ultima_edicion),
        estado_auditoria=entry.estado,
        tiempo_abierto=calc_diferencia(entry.fecha_inicio, entry.fecha_ultima_edicion),
        horas_atraso="",
        estado_ticket=entry.estado_ticket,
    )


def group_by_agent(
    *,
    atrasados: Iterable[AtrasadoEntry],
    sin_doc: Iterable[SinDocEntry],
    agendados: Iterable[AgendadoEntry],
) -> tuple[AgentBucket, ...]:
    by_email: dict[str, list[ReportRow]] = {}
    name_by_email: dict[str, str] = {}

    def remember(email: str, nombre: str) -> None:
        if email not in name_by_email and nombre:
            name_by_email[email] = nombre

    for a in atrasados:
        by_email.setdefault(a.agente_email, []).append(row_from_atrasado(a))
        remember(a.agente_email, a.nombre)
    for s in sin_doc:
        by_email.setdefault(s.agente_email, []).append(row_from_sin_doc(s))
        remember(s.agente_email, s.nombre)
    for g in agendados:
        by_email.setdefault(g.agente_email, []).append(row_from_agendado(g))
        remember(g.agente_email, g.nombre)

    return tuple(
        AgentBucket(
            agente_email=email,
            agente_nombre=name_by_email.get(email, ""),
            rows=tuple(by_email[email]),
        )
        for email in sorted(by_email)
    )


class OpenpyxlReportBuilder:
    def build(self, bucket: AgentBucket) -> bytes:
        wb = Workbook()
        ws = wb.active
        if ws is None:
            ws = wb.create_sheet(_SHEET_NAME)
        ws.title = _SHEET_NAME

        ws.append(list(COLUMNS))
        for col_idx in range(1, len(COLUMNS) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = _HEADER_FONT
            cell.fill = _HEADER_FILL
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.freeze_panes = "A2"

        for row in bucket.rows:
            ws.append(list(row.as_tuple()))

        self._autosize(ws, header=COLUMNS, rows=tuple(r.as_tuple() for r in bucket.rows))

        buffer = BytesIO()
        wb.save(buffer)
        return buffer.getvalue()

    @staticmethod
    def _autosize(
        ws: object,
        *,
        header: tuple[str, ...],
        rows: tuple[tuple[str | int, ...], ...],
    ) -> None:
        for col_idx, name in enumerate(header, start=1):
            longest = len(name)
            for row in rows:
                longest = max(longest, len(str(row[col_idx - 1])))
            width = min(longest + 2, _MAX_COL_WIDTH)
            ws.column_dimensions[get_column_letter(col_idx)].width = width  # type: ignore[attr-defined]
