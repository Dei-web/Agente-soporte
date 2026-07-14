"""PostgreSQL adapter — ticket repository and connection pool."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from psycopg import sql
from psycopg_pool import ConnectionPool

from app_logging import get_logger

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime

logger = get_logger(__name__)


@dataclass(frozen=True)
class TicketDoc:
    """Row written to ``tickets_doc``."""

    ticket_id: int
    asunto: str
    fecha_creacion: datetime
    id_estado: int
    agente: str
    estado_ticket: str
    ultima_edicion: datetime | None = None


_PROCESSED_STATES: tuple[int, int] = (1, 2)

_SELECT_PROCESSED = sql.SQL("SELECT ticket_id FROM tickets_doc WHERE id_estado = ANY(%s)")

_UPSERT = sql.SQL(
    """
    INSERT INTO tickets_doc (
        ticket_id,
        asunto,
        fecha_creacion,
        ultima_edicion,
        id_estado,
        agente,
        estado_ticket
    )
    VALUES (
        %(ticket_id)s,
        %(asunto)s,
        %(fecha_creacion)s,
        %(ultima_edicion)s,
        %(id_estado)s,
        %(agente)s,
        %(estado_ticket)s
    )
    ON CONFLICT (ticket_id) DO UPDATE SET
        asunto = EXCLUDED.asunto,
        fecha_creacion = EXCLUDED.fecha_creacion,
        ultima_edicion = EXCLUDED.ultima_edicion,
        id_estado = EXCLUDED.id_estado,
        agente = EXCLUDED.agente,
        estado_ticket = EXCLUDED.estado_ticket,
        updated_at = CURRENT_TIMESTAMP
    """
)


def make_pool(
    dsn: str,
    *,
    min_size: int = 1,
    max_size: int = 4,
    timeout: float = 30.0,
) -> ConnectionPool:
    return ConnectionPool(
        conninfo=dsn,
        min_size=min_size,
        max_size=max_size,
        timeout=timeout,
        kwargs={"autocommit": False},
        open=False,
    )


class PostgresTicketRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def select_processed_ids(self) -> set[int]:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(_SELECT_PROCESSED, (list(_PROCESSED_STATES),))
            rows = cur.fetchall()
        ids = {int(r[0]) for r in rows}
        logger.debug("select_processed_ids", count=len(ids))
        return ids

    def upsert(self, doc: TicketDoc) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(_UPSERT, _doc_to_params(doc))
            conn.commit()
        logger.info(
            "ticket_upsert",
            ticket_id=doc.ticket_id,
            id_estado=doc.id_estado,
            agente=doc.agente,
        )

    def upsert_many(self, docs: Iterable[TicketDoc]) -> int:
        payload = [_doc_to_params(d) for d in docs]
        if not payload:
            return 0
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(_UPSERT, payload)
            conn.commit()
        logger.info("ticket_upsert_many", count=len(payload))
        return len(payload)


def _doc_to_params(doc: TicketDoc) -> dict[str, object]:
    return {
        "ticket_id": doc.ticket_id,
        "asunto": doc.asunto,
        "fecha_creacion": doc.fecha_creacion,
        "ultima_edicion": doc.ultima_edicion,
        "id_estado": doc.id_estado,
        "agente": doc.agente,
        "estado_ticket": doc.estado_ticket,
    }
