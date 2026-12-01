"""Create the dedicated Superset metadata database and role in PostgreSQL.

    python -m scripts.setup_superset_db

Safe to run more than once. Passwords are read from .env and are never printed.
"""
import os

import psycopg
from psycopg import sql

import config  # noqa: F401  - imports .env into os.environ

META_DB = os.getenv("SUPERSET_META_DB", "superset_meta")
META_USER = os.getenv("SUPERSET_META_USER", "superset")
META_PASSWORD = os.getenv("SUPERSET_META_PASSWORD", "")


def main():
    if not META_PASSWORD:
        raise SystemExit("SUPERSET_META_PASSWORD is missing from .env")

    with psycopg.connect(config.PG_DSN, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (META_USER,))
            exists = cur.fetchone() is not None
            action = "ALTER" if exists else "CREATE"
            cur.execute(
                sql.SQL("{} ROLE {} WITH LOGIN PASSWORD {}").format(
                    sql.SQL(action),
                    sql.Identifier(META_USER),
                    sql.Literal(META_PASSWORD),
                )
            )

            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (META_DB,))
            if cur.fetchone() is None:
                cur.execute(
                    sql.SQL("CREATE DATABASE {} OWNER {}").format(
                        sql.Identifier(META_DB), sql.Identifier(META_USER)
                    )
                )
            else:
                cur.execute(
                    sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                        sql.Identifier(META_DB), sql.Identifier(META_USER)
                    )
                )

    meta_dsn = config.PG_DSN.rsplit("/", 1)[0] + "/" + META_DB
    with psycopg.connect(meta_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql.SQL("GRANT ALL ON SCHEMA public TO {}").format(
                    sql.Identifier(META_USER)
                )
            )

    print(f"Superset metadata database '{META_DB}' and role '{META_USER}' are ready.")


if __name__ == "__main__":
    main()
