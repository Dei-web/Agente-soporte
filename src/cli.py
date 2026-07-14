"""``agent`` CLI — composition root for the daily batch."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING, Annotated

import httpx
import typer

from app_logging import configure_logging, get_logger
from clients.clock import SystemClock
from clients.excel import OpenpyxlReportBuilder
from clients.freshservice import FreshserviceHTTPClient
from clients.openai import OpenAIDocumentAnalyzer
from clients.outlook import (
    EmailMessage,
    GraphOutlookNotifier,
    build_msal_app,
)
from clients.postgres import (
    PostgresTicketRepository,
    make_pool,
)
from config import Settings, get_settings
from core.dispatcher import (
    DispatchResult,
    ReportDispatcher,
)
from core.orchestrator import (
    BatchAccumulator,
    ProcessBatch,
)
from core.pipelines import (
    AgendadoPipeline,
    ConversationPipeline,
    IaPipeline,
    Registry,
)
from scheduler import AgentScheduler

if TYPE_CHECKING:
    from openai import OpenAI

app = typer.Typer(
    help="Agente documentador — daemon y CLI one-shot.",
    add_completion=False,
    no_args_is_help=True,
)


def _build_freshservice(settings: Settings) -> FreshserviceHTTPClient:
    return FreshserviceHTTPClient(
        base_url=settings.fresh_base_url,
        api_key=settings.fresh_api_key.get_secret_value(),
    )


def _build_repo(settings: Settings, *, dry_run: bool) -> PostgresTicketRepository | _DryRunRepo:
    if dry_run:
        return _DryRunRepo()
    pool = make_pool(dsn=settings.pg_dsn.get_secret_value())  # type: ignore[union-attr]
    return PostgresTicketRepository(pool=pool)


def _build_openai_client(settings: Settings) -> OpenAI:
    from openai import OpenAI  # noqa: PLC0415

    return OpenAI(api_key=settings.openai_api_key.get_secret_value())


def _build_notifier(settings: Settings, *, dry_run: bool) -> GraphOutlookNotifier | _DryRunNotifier:
    if dry_run or not settings.outlook_credentials_ok:
        return _DryRunNotifier()
    msal_app = build_msal_app(
        tenant_id=settings.outlook_tenant_id,
        client_id=settings.outlook_client_id,
        client_secret=settings.outlook_client_secret.get_secret_value(),
    )
    return GraphOutlookNotifier(
        msal_app=msal_app,
        sender=settings.outlook_from,
        http_client=httpx.Client(timeout=30.0),
    )


def _build_registry(
    *,
    freshservice: FreshserviceHTTPClient,
    repo: PostgresTicketRepository | _DryRunRepo,
    accumulator: BatchAccumulator,
    settings: Settings,
) -> Registry:
    clock = SystemClock()
    openai_client = _build_openai_client(settings)
    analyzer = OpenAIDocumentAnalyzer(
        client=openai_client,
        model=settings.openai_model,
        fallback_model=settings.openai_model_fallback,
    )
    conv = ConversationPipeline(
        freshservice=freshservice, repo=repo, accumulator=accumulator,  # type: ignore[arg-type]
        clock=clock, sla_horas_inactividad=settings.sla_horas_inactividad,
    )
    ia = IaPipeline(
        freshservice=freshservice, analyzer=analyzer, repo=repo,  # type: ignore[arg-type]
        accumulator=accumulator, clock=clock,
    )
    agend = AgendadoPipeline(
        freshservice=freshservice, repo=repo, accumulator=accumulator,  # type: ignore[arg-type]
        clock=clock, sla_horas_agendado=settings.sla_horas_agendado,
    )
    registry = Registry()
    registry.register_many((2, 3, 7, 8, 10, 11), conv)
    registry.register_many((4, 5, 9), ia)
    registry.register(6, agend)
    return registry


def _run_batch(*, dry_run: bool) -> dict[str, object]:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger = get_logger(__name__)
    logger.info("batch_invoked", dry_run=dry_run)

    freshservice = _build_freshservice(settings)
    repo = _build_repo(settings, dry_run=dry_run)
    accumulator = BatchAccumulator()
    registry = _build_registry(
        freshservice=freshservice, repo=repo,
        accumulator=accumulator, settings=settings,
    )

    process = ProcessBatch(
        freshservice=freshservice, repo=repo,  # type: ignore[arg-type]
        registry=registry, accumulator=accumulator,
    )
    metrics = process.run()

    notifier = _build_notifier(settings, dry_run=dry_run)
    dispatcher = ReportDispatcher(
        builder=OpenpyxlReportBuilder(),
        notifier=notifier,  # type: ignore[arg-type]
        clock=SystemClock(),
        cc_recipients=tuple(settings.outlook_cc_list),
    )
    dispatch_result: DispatchResult = dispatcher.dispatch(accumulator)

    return {
        "metrics": metrics,
        "dispatch": {
            "agents": dispatch_result.agents_total,
            "sent": dispatch_result.emails_sent,
            "failed": dispatch_result.emails_failed,
            "skipped": dispatch_result.skipped_no_email,
        },
        "totals": accumulator.totals(),
    }


@app.command(name="run-once")
def run_once(
    *,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Skip Postgres writes and Outlook sends; print the result.",
        ),
    ] = False,
) -> None:
    """Execute one batch immediately and exit."""
    result = _run_batch(dry_run=dry_run)
    typer.echo(json.dumps(result, indent=2, default=str))


@app.command()
def run() -> None:
    """Start the cron daemon (blocks until SIGINT/SIGTERM)."""
    settings = get_settings()
    configure_logging(settings.log_level)

    def _job() -> None:
        _run_batch(dry_run=False)

    scheduler = AgentScheduler(
        job=_job,
        hour=settings.scheduler_cron_hour,
        minute=settings.scheduler_cron_minute,
    )
    scheduler.start()


@app.command()
def healthcheck() -> None:
    """Verify that all adapters can be constructed; do not perform IO."""
    try:
        settings = get_settings()
        _build_freshservice(settings)
        assert settings.pg_dsn is not None
        _build_openai_client(settings)
        details: dict[str, object] = {
            "ok": True,
            "outlook_credentials_ok": settings.outlook_credentials_ok,
            "fresh_base_url": settings.fresh_base_url,
        }
    except Exception as err:
        details = {"ok": False, "error": str(err)}
    typer.echo(json.dumps(details, indent=2))
    if not details.get("ok"):
        sys.exit(1)


class _DryRunRepo:
    def select_processed_ids(self) -> set[int]:
        return set()

    def upsert(self, doc: object) -> None:
        return None

    def upsert_many(self, docs: object) -> int:
        return 0


class _DryRunNotifier:
    def send(self, message: EmailMessage) -> None:
        get_logger(__name__).info(
            "dry_run_notifier_send", message=repr(message)[:200]
        )


if __name__ == "__main__":  # pragma: no cover
    app()
