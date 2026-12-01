"""Superset configuration for the BLR flight streaming assignment.

All secrets come from environment variables supplied by docker-compose from .env.
The metadata store is a dedicated PostgreSQL database, not SQLite.
"""
import os

from superset.config import FEATURE_FLAGS as DEFAULT_FEATURE_FLAGS

SQLALCHEMY_DATABASE_URI = "postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}".format(
    user=os.environ["SUPERSET_META_USER"],
    password=os.environ["SUPERSET_META_PASSWORD"],
    host=os.getenv("SUPERSET_META_HOST", "postgres"),
    port=os.getenv("SUPERSET_META_PORT", "5432"),
    db=os.environ["SUPERSET_META_DB"],
)

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]

SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
ROW_LIMIT = 10000

FEATURE_FLAGS = {
    **DEFAULT_FEATURE_FLAGS,
    "ENABLE_TEMPLATE_PROCESSING": True,
    "DASHBOARD_NATIVE_FILTERS": True,
    "DASHBOARD_CROSS_FILTERS": True,
    "GLOBAL_ASYNC_QUERIES": False,
    # Time labels are explicit IST strings, not database timestamps, so the
    # ECharts axes can stay categorical and show exactly what the views store.
    "GENERIC_CHART_AXES": True,
}
