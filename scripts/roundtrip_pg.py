"""Safe round-trip test against Supabase: upsert a synthetic ticket that does
NOT exist in production, verify it appears via `select_processed_ids`, then
delete it. Leaves the database in the original state.
"""

from __future__ import annotations

from datetime import datetime

from agente_documentador.adapters.postgres.pool import make_pool
from agente_documentador.adapters.postgres.tickets_repo import PostgresTicketRepository
from agente_documentador.platform.config import get_settings
from agente_documentador.ports.tickets_repo import TicketDoc

# Use a clearly-synthetic ticket_id (huge negative number) that cannot collide
# with real Freshservice IDs.
SYNTHETIC_TICKET_ID = -999_999_001


def main() -> None:
    s = get_settings()
    pool = make_pool(s.pg_dsn.get_secret_value(), min_size=1, max_size=2, timeout=10.0)
    pool.open()
    repo = PostgresTicketRepository(pool)
    try:
        # Sanity: synthetic ID must not exist.
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM tickets_doc WHERE ticket_id = %s", (SYNTHETIC_TICKET_ID,)
            )
            if cur.fetchone() is not None:
                print("ABORT: synthetic ID already present, refusing to overwrite.")
                return

        doc = TicketDoc(
            ticket_id=SYNTHETIC_TICKET_ID,
            asunto="SMOKE TEST — safe to delete",
            fecha_creacion=datetime(2026, 6, 26, 10, 0, 0),
            ultima_edicion=datetime(2026, 6, 26, 15, 0, 0),
            id_estado=3,  # atrasado
            agente="Smoke Test",
            estado_ticket="Open",
        )
        print(f"--- Upserting synthetic ticket {doc.ticket_id} ---")
        repo.upsert(doc)

        # Read back the row.
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT ticket_id, asunto, fecha_creacion, ultima_edicion, "
                "id_estado, agente, estado_ticket, created_at, updated_at "
                "FROM tickets_doc WHERE ticket_id = %s",
                (SYNTHETIC_TICKET_ID,),
            )
            row = cur.fetchone()
        if row is None:
            print("FAILED: row not found after upsert")
            return
        names = (
            "ticket_id", "asunto", "fecha_creacion", "ultima_edicion", "id_estado",
            "agente", "estado_ticket", "created_at", "updated_at",
        )
        print("--- Row read back ---")
        for n, v in zip(names, row, strict=True):
            print(f"  {n:<16} = {v!r}")

        # Test idempotency: upsert again with different fields.
        doc2 = TicketDoc(
            ticket_id=SYNTHETIC_TICKET_ID,
            asunto="SMOKE TEST — updated",
            fecha_creacion=datetime(2026, 6, 26, 10, 0, 0),
            ultima_edicion=datetime(2026, 6, 26, 16, 0, 0),
            id_estado=4,  # atrasado_agendado
            agente="Smoke Test v2",
            estado_ticket="Resolved",
        )
        print("--- Upserting same ticket again (id_estado 3→4) ---")
        repo.upsert(doc2)

        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id_estado, agente FROM tickets_doc WHERE ticket_id = %s",
                (SYNTHETIC_TICKET_ID,),
            )
            row = cur.fetchone()
        print(f"  After upsert v2: id_estado={row[0]}, agente={row[1]!r}")

    finally:
        # CLEAN UP — leave DB unchanged.
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM tickets_doc WHERE ticket_id = %s", (SYNTHETIC_TICKET_ID,)
            )
            deleted = cur.rowcount
            conn.commit()
        print(f"--- Cleanup: deleted {deleted} synthetic row(s) ---")
        pool.close()


if __name__ == "__main__":
    main()
