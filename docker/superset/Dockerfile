FROM apache/superset:4.1.2

USER root

# The lean image does not ship every database driver. We need psycopg2 for the
# Superset metadata database and for the PostgreSQL analytics connection.
RUN pip install --no-cache-dir psycopg2-binary

COPY --chown=superset:superset superset_config.py /app/superset_config.py
COPY --chown=superset:superset entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

ENV SUPERSET_CONFIG_PATH=/app/superset_config.py \
    PYTHONUNBUFFERED=1

USER superset

ENTRYPOINT ["/app/entrypoint.sh"]
