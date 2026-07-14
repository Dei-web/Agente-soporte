"""Report dispatcher — assemble buckets, build Excel, notify per agent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from app_logging import bind_correlation, get_logger
from clients.excel import (
    AgentBucket,
    OpenpyxlReportBuilder,
    group_by_agent,
)
from clients.outlook import (
    BodyType,
    EmailAttachment,
    EmailMessage,
)

if TYPE_CHECKING:
    from clients.clock import SystemClock
    from clients.outlook import GraphOutlookNotifier
    from core.orchestrator import BatchAccumulator

logger = get_logger(__name__)

_SUBJECT_TEMPLATE: Final[str] = (
    "[AI AGENT] \U0001f7e1 Auditoría diaria de tickets - Cierre de jornada {day} "
)
_FILENAME_TEMPLATE: Final[str] = "Auditoria ticket atrasados {day}.xlsx"
_BODY_TEMPLATE: Final[str] = """\
Estimado {nombre},

En la revisión de cierre del día se identificaron tickets con novedades que requieren atención:

* Tickets sin documentación completa
* Tickets con atraso en gestión o seguimiento
* Posibles riesgos de incumplimiento de SLA

Adjunto encontrarán el consolidado en Excel con el detalle para su respectiva
validación y actualización.

Por favor, revisar y normalizar los casos lo antes posible para mantener la
trazabilidad y calidad del servicio.

Agente IA - DomiSoporte \U0001f916 """


@dataclass
class DispatchResult:
    agents_total: int
    emails_sent: int
    emails_failed: int
    skipped_no_email: int


class ReportDispatcher:
    def __init__(
        self,
        *,
        builder: OpenpyxlReportBuilder,
        notifier: GraphOutlookNotifier,
        clock: SystemClock,
        cc_recipients: tuple[str, ...] = (),
    ) -> None:
        self._builder = builder
        self._notifier = notifier
        self._clock = clock
        self._cc = cc_recipients

    def dispatch(self, accumulator: BatchAccumulator) -> DispatchResult:
        buckets = group_by_agent(
            atrasados=accumulator.atrasados(),
            sin_doc=accumulator.sin_doc(),
            agendados=accumulator.agendados(),
        )
        day = self._clock.now().strftime("%d-%m")
        logger.info("dispatch_start", agents=len(buckets), day=day)

        sent = 0
        failed = 0
        skipped = 0
        for bucket in buckets:
            if not bucket.agente_email:
                skipped += 1
                logger.warning(
                    "dispatch_skip_no_email",
                    rows=bucket.total,
                    nombre=bucket.agente_nombre,
                )
                continue
            with bind_correlation(f"agent-{bucket.agente_email}"):
                if self._send_one(bucket, day=day):
                    sent += 1
                else:
                    failed += 1

        result = DispatchResult(
            agents_total=len(buckets),
            emails_sent=sent,
            emails_failed=failed,
            skipped_no_email=skipped,
        )
        logger.info(
            "dispatch_end",
            agents=result.agents_total,
            sent=result.emails_sent,
            failed=result.emails_failed,
            skipped=result.skipped_no_email,
        )
        return result

    def _send_one(self, bucket: AgentBucket, *, day: str) -> bool:
        try:
            xlsx = self._builder.build(bucket)
        except Exception as err:
            logger.exception(
                "dispatch_build_error",
                email=bucket.agente_email,
                rows=bucket.total,
                error=str(err),
            )
            return False

        message = EmailMessage(
            to=(bucket.agente_email,),
            cc=self._cc,
            subject=_SUBJECT_TEMPLATE.format(day=day),
            body=_BODY_TEMPLATE.format(nombre=bucket.agente_nombre or "agente"),
            body_type=BodyType.TEXT,
            attachments=(
                EmailAttachment(
                    filename=_FILENAME_TEMPLATE.format(day=day),
                    content=xlsx,
                ),
            ),
        )
        try:
            self._notifier.send(message)
        except Exception as err:
            logger.exception(
                "dispatch_send_error",
                email=bucket.agente_email,
                rows=bucket.total,
                error=str(err),
            )
            return False
        return True
