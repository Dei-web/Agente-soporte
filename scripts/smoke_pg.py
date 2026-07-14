"""Read-only smoke test against Supabase Postgres."""

from __future__ import annotations

from agente_documentador.adapters.postgres.pool import make_pool
from agente_documentador.adapters.postgres.tickets_repo import PostgresTicketRepository
from agente_documentador.platform.config import get_settings


def main() -> None:
    s = get_settings()
    pool = make_pool(s.pg_dsn.get_secret_value(), min_size=1, max_size=2, timeout=10.0)
    pool.open()
    print("--- Connection OK ---")
    try:
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT column_name, data_type "
                "FROM information_schema.columns "
                "WHERE table_name = 'tickets_doc' "
                "ORDER BY ordinal_position"
            )
            cols = cur.fetchall()
            if not cols:
                print("tickets_doc NOT FOUND in current schema")
                return
            print("--- tickets_doc columns ---")
            for name, dtype in cols:
                print(f"  {name:<20} {dtype}")

            cur.execute("SELECT COUNT(*) FROM tickets_doc")
            total = cur.fetchone()[0]
            print(f"--- Total rows: {total} ---")

            cur.execute(
                "SELECT id_estado, COUNT(*) FROM tickets_doc "
                "GROUP BY id_estado ORDER BY id_estado"
            )
            for row in cur.fetchall():
                print(f"  id_estado={row[0]:>3}: {row[1]} ticket(s)")

        repo = PostgresTicketRepository(pool)
        ids = repo.select_processed_ids()
        print(f"--- select_processed_ids() returned: {len(ids)} tickets ---")
        if ids:
            sample = sorted(ids)[:10]
            print(f"  First 10 IDs: {sample}")
    finally:
        pool.close()
    print("--- Done ---")


if __name__ == "__main__":
    main()
