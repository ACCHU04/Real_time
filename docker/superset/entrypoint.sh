#!/usr/bin/env bash
set -euo pipefail

# Wait until the dedicated Superset metadata database is reachable.
python - <<'PY'
import os
import time

import psycopg2

params = {
    "host": os.getenv("SUPERSET_META_HOST", "postgres"),
    "port": int(os.getenv("SUPERSET_META_PORT", "5432")),
    "dbname": os.environ["SUPERSET_META_DB"],
    "user": os.environ["SUPERSET_META_USER"],
    "password": os.environ["SUPERSET_META_PASSWORD"],
}

for attempt in range(1, 61):
    try:
        conn = psycopg2.connect(**params)
        conn.close()
        print("Superset metadata database is ready.")
        break
    except Exception as exc:
        if attempt == 60:
            raise SystemExit(f"Superset metadata database not ready: {exc}")
        time.sleep(2)
PY

superset db upgrade

superset fab create-admin \
  --username "${SUPERSET_ADMIN_USERNAME:-admin}" \
  --firstname "${SUPERSET_ADMIN_FIRSTNAME:-Super}" \
  --lastname "${SUPERSET_ADMIN_LASTNAME:-User}" \
  --email "${SUPERSET_ADMIN_EMAIL:-admin@example.com}" \
  --password "${SUPERSET_ADMIN_PASSWORD}" || true

superset init

exec superset run -h 0.0.0.0 -p 8088 --with-threads
