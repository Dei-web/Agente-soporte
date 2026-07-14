"""CLI: audit-states — compares Freshservice live catalogue vs M1/M2/M3."""

from __future__ import annotations

import json
import sys
from typing import Annotated

import typer

from app_logging import configure_logging, get_logger
from audit import (
    AuditReport,
    AuditStates,
    MapAudit,
)
from clients.freshservice import FreshserviceHTTPClient
from config import get_settings
from models import DomainError

app = typer.Typer(
    no_args_is_help=False,
    help="Auditoría de los maps de estado (M1/M2/M3) contra el catálogo real de Freshservice.",
    add_completion=False,
)


@app.callback(invoke_without_command=True)
def main(
    json_output: Annotated[
        bool, typer.Option("--json", help="Salida en JSON estructurado.")
    ] = False,
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Logs DEBUG.")] = False,
) -> None:
    """Run the state-maps audit and print a report."""
    settings = get_settings()
    configure_logging(
        level="DEBUG" if verbose else settings.log_level,
        json_output=False,
    )
    logger = get_logger("audit_states")

    try:
        with FreshserviceHTTPClient(
            base_url=settings.fresh_base_url,
            api_key=settings.fresh_api_key.get_secret_value(),
        ) as fs:
            auditor = AuditStates(fs)
            report = auditor.run()
    except DomainError as exc:
        logger.exception("audit_failed", error=str(exc))
        typer.secho(f"Error de dominio: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        logger.exception("audit_unexpected_error")
        typer.secho(f"Error inesperado: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    if json_output:
        sys.stdout.write(_to_json(report) + "\n")
    else:
        _print_table(report)

    raise typer.Exit(code=1 if report.has_issues else 0)


def _print_table(report: AuditReport) -> None:
    typer.secho(
        "\n── Catálogo de status en Freshservice ──",
        fg=typer.colors.BRIGHT_BLUE,
        bold=True,
    )
    if not report.freshservice_choices:
        typer.secho("  (sin choices recuperados)", fg=typer.colors.YELLOW)
    else:
        typer.echo(f"  {'ID':<6}{'Label (value)':<28}{'Display (requester)':<38}{'Default':<8}")
        typer.echo(f"  {'-' * 80}")
        for c in report.freshservice_choices:
            default = "✓" if c.is_default else ""
            typer.echo(f"  {c.status_id:<6}{c.label:<28}{c.display_label:<38}{default:<8}")

    for audit in report.audits:
        _print_audit(audit)

    if report.warnings:
        typer.secho("\n── Advertencias ──", fg=typer.colors.YELLOW, bold=True)
        for w in report.warnings:
            typer.secho(f"  ⚠ {w}", fg=typer.colors.YELLOW)

    typer.echo()
    if report.has_issues:
        typer.secho("Se detectaron inconsistencias.", fg=typer.colors.RED, bold=True)
    else:
        typer.secho("Todos los maps coinciden con Freshservice.", fg=typer.colors.GREEN, bold=True)


def _print_audit(audit: MapAudit) -> None:
    typer.secho(f"\n── {audit.map_name} ──", fg=typer.colors.BRIGHT_BLUE, bold=True)
    if audit.diff.is_empty:
        typer.secho("  ✓ Sin diferencias.", fg=typer.colors.GREEN)
        return
    if audit.extra_in_our_map:
        typer.secho(
            f"  IDs en nuestro map pero NO en Freshservice: {sorted(audit.extra_in_our_map)}",
            fg=typer.colors.RED,
        )
    if audit.missing_in_our_map:
        typer.secho(
            f"  IDs en Freshservice pero NO en este map: {sorted(audit.missing_in_our_map)}",
            fg=typer.colors.YELLOW,
        )
    if audit.label_mismatches:
        typer.secho("  Etiquetas diferentes:", fg=typer.colors.YELLOW)
        for sid, ours, theirs in audit.label_mismatches:
            typer.echo(f"    {sid:>4}: nuestro={ours!r:<30}  freshservice={theirs!r}")


def _to_json(report: AuditReport) -> str:
    payload = {
        "freshservice_choices": [
            {
                "status_id": c.status_id,
                "label": c.label,
                "display_label": c.display_label,
                "is_default": c.is_default,
            }
            for c in report.freshservice_choices
        ],
        "audits": [
            {
                "map_name": a.map_name,
                "only_in_our_map": sorted(a.extra_in_our_map),
                "only_in_freshservice": sorted(a.missing_in_our_map),
                "label_mismatches": [
                    {"status_id": sid, "ours": ours, "freshservice": theirs}
                    for sid, ours, theirs in a.label_mismatches
                ],
            }
            for a in report.audits
        ],
        "warnings": list(report.warnings),
        "has_issues": report.has_issues,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    app()
