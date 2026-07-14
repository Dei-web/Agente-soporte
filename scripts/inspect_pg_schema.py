"""Inspect constraints/indexes on tickets_doc to verify ON CONFLICT target."""

from __future__ import annotations

from agente_documentador.adapters.postgres.pool import make_pool
from agente_documentador.platform.config import get_settings


def main() -> None:
    s = get_settings()
    pool = make_pool(s.pg_dsn.get_secret_value(), min_size=1, max_size=2, timeout=10.0)
    pool.open()
    try:
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT conname, contype, pg_get_constraintdef(c.oid) "
                "FROM pg_constraint c "
                "JOIN pg_class t ON t.oid = c.conrelid "
                "WHERE t.relname = 'tickets_doc'"
            )
            print("--- Constraints on tickets_doc ---")
            for name, ctype, defn in cur.fetchall():
                print(f"  {ctype}  {name}: {defn}")

            cur.execute(
                "SELECT i.relname, idx.indisunique, idx.indisprimary, "
                "pg_get_indexdef(idx.indexrelid) "
                "FROM pg_index idx "
                "JOIN pg_class i ON i.oid = idx.indexrelid "
                "JOIN pg_class t ON t.oid = idx.indrelid "
                "WHERE t.relname = 'tickets_doc'"
            )
            print("--- Indexes on tickets_doc ---")
            for name, is_unique, is_pk, defn in cur.fetchall():
                tags = []
                if is_pk:
                    tags.append("PK")
                if is_unique:
                    tags.append("UNIQUE")
                print(f"  [{' '.join(tags) or 'idx'}] {name}: {defn}")

            cur.execute(
                "SELECT column_name, data_type, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE table_name = 'tickets_doc' ORDER BY ordinal_position"
            )
            print("--- Columns (with nullability + defaults) ---")
            for name, dtype, nullable, default in cur.fetchall():
                null_tag = "NULL" if nullable == "YES" else "NOT NULL"
                default_tag = f" DEFAULT {default}" if default else ""
                print(f"  {name:<20} {dtype:<30} {null_tag}{default_tag}")

            print("--- Sample row ---")
            cur.execute(
                "SELECT id, ticket_id, asunto, fecha_creacion, ultima_edicion, "
                "id_estado, created_at, updated_at, agente, estado_ticket "
                "FROM tickets_doc LIMIT 1"
            )
            row = cur.fetchone()
            if row:
                names = [
                    "id", "ticket_id", "asunto", "fecha_creacion", "ultima_edicion",
                    "id_estado", "created_at", "updated_at", "agente", "estado_ticket",
                ]
                for n, v in zip(names, row, strict=True):
                    print(f"  {n:<20} = {v!r}")
    finally:
        pool.close()


if __name__ == "__main__":
    main()
