"""Unit tests for :mod:`domain.report`."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from clients.excel import (
    COLUMNS,
    ESTADO_NO_DOCUMENTADO,
    AgentBucket,
    ReportRow,
    calc_diferencia,
    format_excel_date,
    group_by_agent,
    row_from_agendado,
    row_from_atrasado,
    row_from_sin_doc,
)
from models import (
    AgendadoEntry,
    AtrasadoEntry,
    SinDocEntry,
)


def _atrasado(
    ticket_id: int = 1, agente_email: str = "ada@x.com", nombre: str = "Ada L"
) -> AtrasadoEntry:
    return AtrasadoEntry(
        ticket_id=ticket_id,
        asunto="Asunto demo",
        tipo_caso="Incident",
        nombre=nombre,
        responder_id=99,
        agente_email=agente_email,
        horas_de_atraso_laborales=18.5,
        tiempo_formateado="18h 30min",
        fecha_inicio=datetime(2026, 6, 20, 13, 0, tzinfo=UTC),
        fecha_ultima_edicion=datetime(2026, 6, 22, 14, 30, tzinfo=UTC),
        estado_ticket="Open",
    )


def _sin_doc(ticket_id: int = 2, agente_email: str = "bo@x.com") -> SinDocEntry:
    return SinDocEntry(
        ticket_id=ticket_id,
        asunto="Subject 2",
        tipo="Incident",
        nombre="Bo",
        responder_id=99,
        agente_email=agente_email,
        fecha_creacion=datetime(2026, 6, 20, 13, 0, tzinfo=UTC),
        ultima_modificacion=datetime(2026, 6, 22, 14, 0, tzinfo=UTC),
        tiempo_abierto="2d 1h 0m",
        estado_ticket="Resolved",
    )


def _agendado(ticket_id: int = 3, agente_email: str = "ce@x.com") -> AgendadoEntry:
    return AgendadoEntry(
        ticket_id=ticket_id,
        asunto="Subject 3",
        tipo_caso="Incident",
        nombre="Ce",
        responder_id=99,
        agente_email=agente_email,
        horas_de_atraso_laborales=12.0,
        tiempo_formateado="0d 12h 0m",
        fecha_inicio=datetime(2026, 6, 20, 13, 0, tzinfo=UTC),
        fecha_ultima_edicion=datetime(2026, 6, 21, 18, 0, tzinfo=UTC),
        estado_ticket="Agendado",
    )


class TestColumns:
    def test_columns_have_10_elements_in_n8n_order(self) -> None:
        assert COLUMNS == (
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


class TestFormatExcelDate:
    def test_renders_bogota_dd_mm_yyyy(self) -> None:
        # 13:00 UTC == 08:00 Bogotá (UTC-5)
        value = datetime(2026, 6, 20, 13, 0, tzinfo=UTC)
        assert format_excel_date(value) == "20/06/2026"

    def test_early_utc_rolls_back_to_previous_day_bogota(self) -> None:
        # 03:00 UTC on Jun 20 == 22:00 Bogotá on Jun 19 (UTC-5)
        value = datetime(2026, 6, 20, 3, 0, tzinfo=UTC)
        assert format_excel_date(value) == "19/06/2026"


class TestCalcDiferencia:
    @pytest.mark.parametrize(
        ("start", "end", "expected"),
        [
            (
                datetime(2026, 6, 20, 0, 0, tzinfo=UTC),
                datetime(2026, 6, 20, 0, 0, tzinfo=UTC),
                "0d 0h 0m",
            ),
            (
                datetime(2026, 6, 20, 0, 0, tzinfo=UTC),
                datetime(2026, 6, 20, 1, 30, tzinfo=UTC),
                "0d 1h 30m",
            ),
            (
                datetime(2026, 6, 20, 0, 0, tzinfo=UTC),
                datetime(2026, 6, 22, 4, 15, tzinfo=UTC),
                "2d 4h 15m",
            ),
        ],
    )
    def test_basic(
        self, start: datetime, end: datetime, expected: str
    ) -> None:
        assert calc_diferencia(start, end) == expected

    def test_negative_returns_empty(self) -> None:
        end = datetime(2026, 6, 20, 0, 0, tzinfo=UTC)
        start = datetime(2026, 6, 21, 0, 0, tzinfo=UTC)
        assert calc_diferencia(start, end) == ""


class TestRowFactories:
    def test_row_from_atrasado_carries_horas_atraso(self) -> None:
        row = row_from_atrasado(_atrasado())
        assert row.agente == "Ada L"
        assert row.ticket_id == 1
        assert row.estado_auditoria == "Atrasado"
        assert row.horas_atraso == "18.5h"
        assert row.creado_el == "20/06/2026"
        assert row.ultima_edicion == "22/06/2026"
        assert row.tiempo_abierto == "2d 1h 30m"

    def test_row_from_sin_doc_uses_literal_no_documentado(self) -> None:
        row = row_from_sin_doc(_sin_doc())
        assert row.estado_auditoria == ESTADO_NO_DOCUMENTADO
        assert row.horas_atraso == ""
        # tiempo_abierto comes pre-formatted from the entry, not recomputed
        assert row.tiempo_abierto == "2d 1h 0m"

    def test_row_from_agendado_no_horas_atraso(self) -> None:
        row = row_from_agendado(_agendado())
        assert row.estado_auditoria == "Atrasado Agendado"
        assert row.horas_atraso == ""

    def test_as_tuple_preserves_column_order(self) -> None:
        row = ReportRow(
            agente="Ada",
            ticket_id=1,
            tipo="Incident",
            asunto="x",
            creado_el="20/06/2026",
            ultima_edicion="21/06/2026",
            estado_auditoria="Atrasado",
            tiempo_abierto="1d 0h 0m",
            horas_atraso="8h",
            estado_ticket="Open",
        )
        assert row.as_tuple() == (
            "Ada", 1, "Incident", "x",
            "20/06/2026", "21/06/2026", "Atrasado",
            "1d 0h 0m", "8h", "Open",
        )


class TestGroupByAgent:
    def test_groups_by_email_and_orders_alphabetically(self) -> None:
        buckets = group_by_agent(
            atrasados=[_atrasado(1, "ada@x.com")],
            sin_doc=[_sin_doc(2, "bo@x.com")],
            agendados=[_agendado(3, "ce@x.com")],
        )
        assert tuple(b.agente_email for b in buckets) == (
            "ada@x.com", "bo@x.com", "ce@x.com",
        )
        assert all(len(b.rows) == 1 for b in buckets)

    def test_same_agent_collects_all_three_types(self) -> None:
        buckets = group_by_agent(
            atrasados=[_atrasado(1, "ada@x.com")],
            sin_doc=[_sin_doc(2, "ada@x.com")],
            agendados=[_agendado(3, "ada@x.com")],
        )
        assert len(buckets) == 1
        b = buckets[0]
        assert b.agente_email == "ada@x.com"
        assert b.total == 3
        # Order: atrasados first, then sin_doc, then agendados (matches n8n).
        assert [r.estado_auditoria for r in b.rows] == [
            "Atrasado", ESTADO_NO_DOCUMENTADO, "Atrasado Agendado",
        ]

    def test_agent_name_picks_first_non_empty(self) -> None:
        atras = _atrasado(1, "ada@x.com", nombre="")
        atras2 = _atrasado(2, "ada@x.com", nombre="Ada Real")
        buckets = group_by_agent(
            atrasados=[atras, atras2], sin_doc=[], agendados=[]
        )
        assert buckets[0].agente_nombre == "Ada Real"

    def test_empty_inputs_return_empty_tuple(self) -> None:
        assert group_by_agent(atrasados=[], sin_doc=[], agendados=[]) == ()


class TestAgentBucket:
    def test_total_is_rows_length(self) -> None:
        rows = (
            ReportRow(
                agente="a", ticket_id=1, tipo="x", asunto="x",
                creado_el="", ultima_edicion="", estado_auditoria="",
                tiempo_abierto="", horas_atraso="", estado_ticket="",
            ),
        )
        bucket = AgentBucket(agente_email="a@b", agente_nombre="A", rows=rows)
        assert bucket.total == 1
