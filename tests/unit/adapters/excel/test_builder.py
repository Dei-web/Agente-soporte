"""Unit tests for :mod:`adapters.excel.builder`."""

from __future__ import annotations

from io import BytesIO

from openpyxl import load_workbook

from clients.excel import COLUMNS, AgentBucket, OpenpyxlReportBuilder, ReportRow


def _bucket(rows: tuple[ReportRow, ...]) -> AgentBucket:
    return AgentBucket(agente_email="ada@x.com", agente_nombre="Ada", rows=rows)


def _row(ticket_id: int = 1, agente: str = "Ada") -> ReportRow:
    return ReportRow(
        agente=agente,
        ticket_id=ticket_id,
        tipo="Incident",
        asunto="x",
        creado_el="20/06/2026",
        ultima_edicion="22/06/2026",
        estado_auditoria="Atrasado",
        tiempo_abierto="2d 1h 30m",
        horas_atraso="18.5h",
        estado_ticket="Open",
    )


class TestOpenpyxlReportBuilder:
    def test_produces_valid_xlsx_bytes(self) -> None:
        out = OpenpyxlReportBuilder().build(_bucket((_row(),)))
        assert isinstance(out, bytes)
        assert out[:2] == b"PK"  # ZIP magic — xlsx is a zip archive

    def test_header_matches_columns(self) -> None:
        out = OpenpyxlReportBuilder().build(_bucket((_row(),)))
        wb = load_workbook(BytesIO(out))
        ws = wb.active
        assert ws is not None
        header = tuple(cell.value for cell in next(ws.iter_rows(min_row=1, max_row=1)))
        assert header == COLUMNS

    def test_data_rows_match_input_in_order(self) -> None:
        rows = (_row(1, "Ada"), _row(2, "Bo"))
        out = OpenpyxlReportBuilder().build(_bucket(rows))
        wb = load_workbook(BytesIO(out))
        ws = wb.active
        assert ws is not None
        body = [
            tuple(cell.value for cell in row)
            for row in ws.iter_rows(min_row=2, values_only=False)
        ]
        assert body[0][0] == "Ada"
        assert body[1][0] == "Bo"
        assert body[0][1] == 1
        assert body[1][1] == 2

    def test_empty_bucket_produces_header_only(self) -> None:
        out = OpenpyxlReportBuilder().build(_bucket(()))
        wb = load_workbook(BytesIO(out))
        ws = wb.active
        assert ws is not None
        assert ws.max_row == 1  # only header

    def test_sheet_name(self) -> None:
        out = OpenpyxlReportBuilder().build(_bucket((_row(),)))
        wb = load_workbook(BytesIO(out))
        assert wb.sheetnames == ["Tickets"]

    def test_header_is_frozen(self) -> None:
        out = OpenpyxlReportBuilder().build(_bucket((_row(),)))
        wb = load_workbook(BytesIO(out))
        ws = wb.active
        assert ws is not None
        assert ws.freeze_panes == "A2"
