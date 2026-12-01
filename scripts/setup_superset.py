"""Seed Superset with the BLR Flight Analytics database, datasets and dashboard.

    python -m scripts.setup_superset

Safe to run more than once. It logs in through the Superset REST API, creates or
updates the analytics database connection, datasets, charts and dashboard.
"""
import json
import os
import sys
import time
import uuid

import requests

import config  # noqa: F401  - imports .env into os.environ

BASE = os.getenv("SUPERSET_URL", "http://localhost:8088").rstrip("/")
ADMIN_USER = os.getenv("SUPERSET_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("SUPERSET_ADMIN_PASSWORD", "admin")
DB_NAME = os.getenv("SUPERSET_DB_NAME", "BLR Flight Analytics")
DASH_TITLE = os.getenv("SUPERSET_DASHBOARD_TITLE", "BLR Live Flight Analytics")
DASH_SLUG = "blr-live-flight-analytics"
ANALYTICS_URI = os.getenv(
    "SUPERSET_ANALYTICS_URI",
    "postgresql://dashboard_ro:dashboard_ro@postgres:5432/flight_db",
)

session = requests.Session()


def log(message):
    print(message, flush=True)


def wait_for_superset():
    for attempt in range(1, 121):
        try:
            response = session.get(f"{BASE}/health", timeout=3)
            if response.ok:
                log("Superset is healthy.")
                return
        except requests.RequestException:
            pass
        if attempt % 10 == 0:
            log(f"Waiting for Superset... ({attempt * 2}s)")
        time.sleep(2)
    raise SystemExit("Superset did not become healthy at " + BASE)


def authenticate():
    response = session.post(
        f"{BASE}/api/v1/security/login",
        json={
            "username": ADMIN_USER,
            "password": ADMIN_PASSWORD,
            "provider": "db",
            "refresh": True,
        },
        timeout=30,
    )
    response.raise_for_status()
    token = response.json()["access_token"]

    csrf_url = f"{BASE}/api/v1/security/csrf_token/"
    csrf_response = session.get(
        csrf_url, headers={"Authorization": f"Bearer {token}"}, timeout=30
    )
    csrf_response.raise_for_status()
    csrf_token = csrf_response.json()["result"]

    session.headers.update(
        {
            "Authorization": f"Bearer {token}",
            "X-CSRFToken": csrf_token,
            "Referer": csrf_url,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
    )
    log("Authenticated with Superset API.")


def api(method, path, **kwargs):
    response = session.request(method, f"{BASE}{path}", timeout=60, **kwargs)
    if response.status_code >= 400:
        raise RuntimeError(
            f"{method} {path} failed: {response.status_code} {response.text[:600]}"
        )
    if response.status_code == 204 or not response.content:
        return {}
    return response.json()


def result_items(payload):
    result = payload.get("result", payload)
    if isinstance(result, dict):
        return result.get("data", [])
    return result if isinstance(result, list) else []


def extract_id(payload):
    if "id" in payload:
        return payload["id"]
    result = payload.get("result")
    if isinstance(result, dict) and "id" in result:
        return result["id"]
    return None


def ensure_database():
    for row in result_items(api("GET", "/api/v1/database/?page_size=200")):
        if row.get("database_name") == DB_NAME:
            log(f"Superset database already exists: {DB_NAME}")
            return row["id"]

    payload = {
        "database_name": DB_NAME,
        "sqlalchemy_uri": ANALYTICS_URI,
        "configuration_method": "sqlalchemy_form",
        "expose_in_sqllab": True,
        "allow_run_async": False,
        "allow_ctas": False,
        "allow_cvas": False,
        "allow_dml": False,
        "allow_csv_upload": False,
        "extra": json.dumps({"allows_virtual_table_explore": True}),
    }
    database_id = extract_id(api("POST", "/api/v1/database/", json=payload))
    if not database_id:
        raise RuntimeError("Could not create Superset database")
    log(f"Created Superset database: {DB_NAME}")
    return database_id


def ensure_dataset(database_id, view_name):
    for row in result_items(api("GET", "/api/v1/dataset/?page_size=500")):
        database = row.get("database")
        row_db_id = database.get("id") if isinstance(database, dict) else database
        if row.get("table_name") == view_name and row_db_id == database_id:
            # Views can gain columns (for example IST label columns for BI); refresh
            # the dataset metadata so Superset can use them.
            api("PUT", f"/api/v1/dataset/{row['id']}/refresh")
            return row["id"]

    get_or_create = session.post(
        f"{BASE}/api/v1/dataset/get_or_create/",
        json={
            "database_id": database_id,
            "schema": "public",
            "table_name": view_name,
        },
        timeout=60,
    )
    if get_or_create.status_code in (200, 201):
        body = get_or_create.json()
        table_id = body.get("result", {}).get("table_id")
        if table_id:
            return table_id

    created = api(
        "POST",
        "/api/v1/dataset/",
        json={
            "database": database_id,
            "schema": "public",
            "catalog": None,
            "table_name": view_name,
        },
    )
    dataset_id = extract_id(created)
    if not dataset_id:
        raise RuntimeError(f"Could not create dataset for {view_name}")
    return dataset_id


def ensure_dashboard():
    for row in result_items(api("GET", "/api/v1/dashboard/?page_size=200")):
        if row.get("slug") == DASH_SLUG or row.get("dashboard_title") == DASH_TITLE:
            log(f"Superset dashboard already exists: {DASH_TITLE}")
            return row["id"]

    created = api(
        "POST",
        "/api/v1/dashboard/",
        json={
            "dashboard_title": DASH_TITLE,
            "slug": DASH_SLUG,
            "published": True,
            "css": "",
            "json_metadata": "{}",
            "position_json": "{}",
        },
    )
    dashboard_id = extract_id(created)
    if not dashboard_id:
        raise RuntimeError("Could not create Superset dashboard")
    log(f"Created Superset dashboard: {DASH_TITLE}")
    return dashboard_id


def adhoc(aggregate, column, label):
    return {
        "expressionType": "SIMPLE",
        "aggregate": aggregate,
        "column": {"column_name": column},
        "label": label,
    }


def table_params(dataset_id, columns):
    return json.dumps(
        {
            "datasource": f"{dataset_id}__table",
            "viz_type": "table",
            "time_range": "No filter",
            "row_limit": 100,
            "all_columns": columns,
            "groupby": [],
            "metrics": [],
            "show_cell_bars": False,
            "align_pn": False,
            "color_pn": True,
        }
    )


def chart_params(dataset_id, viz_type, groupby, metrics, granularity_sqla=None,
                 order_desc=True, x_axis=None):
    """Form data for Superset charts.

    Categorical summaries use ``dist_bar``. Time charts use ECharts with an
    explicit IST label column as the x-axis: the underlying views store IST
    wall-clock times, so treating them as database timestamps would shift the
    axis by the IST offset. ``x_axis_sort_series_type`` keeps the categories
    in chronological order instead of sorting bars by their metric value.
    """
    form = {
        "datasource": f"{dataset_id}__table",
        "viz_type": viz_type,
        "time_range": "No filter",
        "row_limit": 200,
        "groupby": groupby,
        "metrics": metrics,
        "color_scheme": "supersetColors",
        "show_legend": True,
        "order_desc": order_desc,
    }
    if granularity_sqla:
        form["granularity_sqla"] = granularity_sqla
    if x_axis:
        form["x_axis"] = x_axis
        form["groupby"] = []
        form["seriesType"] = "bar" if "bar" in viz_type else "line"
        form["x_axis_sort_series_type"] = "name"
        form["x_axis_sort_series_ascending"] = True
        form["x_axis_sort_asc"] = True
        form["x_axis_label_rotation"] = 45
        form["show_value"] = "bar" in viz_type
    return json.dumps(form)


def build_query_context(dataset_id, params):
    """Build the query context Superset stores when a chart is saved in Explore."""
    form = json.loads(params)
    columns = form.get("all_columns") or form.get("groupby") or []
    x_axis = form.get("x_axis")
    if x_axis and x_axis not in columns:
        columns = [x_axis] + list(columns)
    orderby = form.get("orderby") or ([[x_axis, True]] if x_axis else [])
    query = {
        "time_range": form.get("time_range", "No filter"),
        "granularity": form.get("granularity_sqla"),
        "filters": [],
        "extras": {},
        "applied_time_extras": {},
        "columns": columns,
        "metrics": form.get("metrics", []),
        "annotation_layers": [],
        "row_limit": form.get("row_limit", 100),
        "series_limit": 0,
        "order_desc": form.get("order_desc", True),
        "orderby": orderby,
        "url_params": {},
        "custom_params": {},
        "custom_form_data": {},
    }
    return json.dumps(
        {
            "datasource": {"id": dataset_id, "type": "table"},
            "force": False,
            "queries": [query],
            "result_format": "json",
            "result_type": "full",
        }
    )


def ensure_chart(name, dataset_id, viz_type, params, dashboard_id):
    query_context = build_query_context(dataset_id, params)
    for row in result_items(api("GET", "/api/v1/chart/?page_size=500")):
        if row.get("slice_name") == name:
            chart_id = row["id"]
            try:
                api(
                    "PUT",
                    f"/api/v1/chart/{chart_id}",
                    json={
                        "slice_name": name,
                        "viz_type": viz_type,
                        "params": params,
                        "query_context": query_context,
                        "dashboards": [dashboard_id],
                        "cache_timeout": 60,
                    },
                )
            except RuntimeError:
                pass
            log(f"Chart updated: {name}")
            return chart_id

    created = api(
        "POST",
        "/api/v1/chart/",
        json={
            "slice_name": name,
            "viz_type": viz_type,
            "datasource_id": dataset_id,
            "datasource_type": "table",
            "datasource_name": name,
            "params": params,
            "query_context": query_context,
            "dashboards": [dashboard_id],
            "cache_timeout": 60,
        },
    )
    chart_id = extract_id(created)
    if not chart_id:
        raise RuntimeError(f"Could not create chart: {name}")
    log(f"Created chart: {name}")
    return chart_id


def build_position_json(items):
    """Build Superset's v2 layout: GRID -> ROW -> COLUMN -> CHART/MARKDOWN.

    Charts and markdown text blocks are never direct children of GRID_ID: Superset's
    frontend reads the width from their parent column. Two items per row keeps the BI
    dashboard readable, while full-width markdown rows act as section headings.
    """
    layout = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {
            "type": "ROOT",
            "id": "ROOT_ID",
            "children": ["GRID_ID"],
        },
        "HEADER_ID": {
            "type": "HEADER",
            "id": "HEADER_ID",
            "meta": {"text": ""},
        },
        "GRID_ID": {
            "type": "GRID",
            "id": "GRID_ID",
            "parents": ["ROOT_ID"],
            "children": [],
        },
    }

    def add_markdown(row_id, text, full_width):
        key = "MARKDOWN-" + uuid.uuid4().hex[:8]
        column_id = "COLUMN-" + uuid.uuid4().hex[:8]
        layout[key] = {
            "type": "MARKDOWN",
            "id": key,
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID", row_id, column_id],
            "meta": {"markdown": text, "width": 12},
        }
        layout[column_id] = {
            "type": "COLUMN",
            "id": column_id,
            "children": [key],
            "parents": ["ROOT_ID", "GRID_ID", row_id],
            "meta": {
                "background": "BACKGROUND_TRANSPARENT",
                "width": 12 if full_width else 6,
            },
        }
        return column_id

    def add_chart(row_id, chart_id, name):
        key = f"CHART-{chart_id}"
        column_id = "COLUMN-" + uuid.uuid4().hex[:8]
        layout[key] = {
            "type": "CHART",
            "id": key,
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID", row_id, column_id],
            "meta": {
                "chartId": chart_id,
                "uuid": str(uuid.uuid4()),
                "sliceName": name,
                "height": 42,
                "width": 12,
            },
        }
        layout[column_id] = {
            "type": "COLUMN",
            "id": column_id,
            "children": [key],
            "parents": ["ROOT_ID", "GRID_ID", row_id],
            "meta": {"background": "BACKGROUND_TRANSPARENT", "width": 6},
        }
        return column_id

    for offset in range(0, len(items), 2):
        pair = items[offset:offset + 2]
        row_id = "ROW-" + uuid.uuid4().hex[:8]
        column_keys = []
        markdown_count = sum(kind == "markdown" for kind, *_ in pair)

        for item in pair:
            if item[0] == "markdown":
                column_keys.append(add_markdown(row_id, item[1], markdown_count == 1))
            else:
                column_keys.append(add_chart(row_id, item[1], item[2]))

        layout[row_id] = {
            "type": "ROW",
            "id": row_id,
            "children": column_keys,
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        layout["GRID_ID"]["children"].append(row_id)

    return json.dumps(layout)


def main():
    wait_for_superset()
    authenticate()

    database_id = ensure_database()
    dashboard_id = ensure_dashboard()

    table_specs = [
        (
            "Public Snapshot",
            "v_public_summary",
            [
                "arrivals_next_60",
                "departures_next_60",
                "delayed_now",
                "cancelled",
                "on_time_pct_24h",
                "avg_delay_min_24h",
                "flights_completed_24h",
            ],
        ),
        (
            "Operations Snapshot",
            "v_ops_now",
            [
                "movements_last_60",
                "arrivals_last_60",
                "departures_last_60",
                "planned_next_60",
                "utilisation_pct",
                "busy_level",
                "avg_dep_delay_last_60",
                "avg_arr_delay_last_60",
                "delayed_flights",
                "otp_24h_pct",
                "flight_category",
                "crosswind_alert",
            ],
        ),
        (
            "Arrivals Board",
            "v_public_arrivals",
            ["sched_time", "flight", "airline", "city", "expected", "status", "gate", "remark"],
        ),
        (
            "Departures Board",
            "v_public_departures",
            ["sched_time", "flight", "airline", "city", "expected", "status", "gate", "remark"],
        ),
        (
            "Current Weather",
            "v_public_weather_now",
            [
                "observed",
                "temp_c",
                "feels_c",
                "rh_pct",
                "wind_kmh",
                "wind_dir",
                "vis_km",
                "condition",
                "advisory",
            ],
        ),
        (
            "Aviation Weather Now",
            "v_ops_weather_now",
            [
                "category",
                "raw_metar",
                "wind_kt",
                "gust_kt",
                "vis_km",
                "ceiling_ft",
                "crosswind_alert",
                "capacity_factor",
            ],
        ),
        (
            "Flink vs SQL Reconciliation",
            "v_flink_check",
            ["hour", "flink_movements", "sql_movements", "difference"],
        ),
        (
            "Aircraft Near BLR",
            "v_positions_summary",
            ["airborne", "arriving", "departing", "overflying", "snapshot_time"],
        ),
        (
            "Pipeline Health",
            "v_pipeline_health",
            ["consumer", "topic", "source", "events", "avg_lag_s", "max_lag_s",
             "avg_processing_ms", "last_event", "dead_letters"],
        ),
    ]

    # Categorical graphs use dist_bar. Time charts use ECharts with an explicit
    # IST label column so Superset never reinterprets IST wall-clock times as UTC.
    graph_specs = [
        (
            "Demand vs Capacity by Hour",
            "v_ops_hourly",
            "echarts_timeseries_bar",
            ["hour_label"],
            [
                adhoc("SUM", "scheduled", "Scheduled"),
                adhoc("SUM", "actual", "Actual"),
                adhoc("SUM", "capacity", "Capacity"),
            ],
            None,
        ),
        (
            "Delay Bands",
            "v_ops_delay_buckets",
            "dist_bar",
            ["delay_bucket"],
            [adhoc("SUM", "flights", "Flights")],
            None,
        ),
        (
            "Runway Utilisation",
            "v_ops_runways",
            "dist_bar",
            ["runway"],
            [adhoc("MAX", "utilisation_pct", "Utilisation %")],
            None,
        ),
        (
            "Flink Movements by Hour",
            "v_flink_hourly",
            "echarts_timeseries_bar",
            ["hour_label"],
            [adhoc("SUM", "movements", "Movements")],
            None,
        ),
        (
            "Flight Status Next 3h",
            "v_public_status_next3h",
            "dist_bar",
            ["status"],
            [adhoc("SUM", "flights", "Flights")],
            None,
        ),
    ]

    line_specs = [
        (
            "Temperature and Dew Point",
            "v_ops_weather_history",
            ["obs_label"],
            [
                adhoc("AVG", "temp_c", "Temp C"),
                adhoc("AVG", "dew_c", "Dew C"),
            ],
        ),
        (
            "Wind and Gust Trend",
            "v_ops_weather_history",
            ["obs_label"],
            [
                adhoc("AVG", "wind_kt", "Wind kt"),
                adhoc("MAX", "gust_kt", "Gust kt"),
            ],
        ),
        (
            "Visibility and Ceiling Trend",
            "v_ops_weather_history",
            ["obs_label"],
            [
                adhoc("AVG", "vis_km", "Visibility km"),
                adhoc("MAX", "ceiling_ft", "Ceiling ft"),
            ],
        ),
    ]

    charts_by_name = {}

    def seed(name, view, viz_type, params_builder):
        try:
            dataset_id = ensure_dataset(database_id, view)
            chart_id = ensure_chart(
                name, dataset_id, viz_type, params_builder(dataset_id), dashboard_id
            )
            charts_by_name[name] = (chart_id, name)
        except Exception as exc:  # keep seeding the rest if one view is unavailable
            print(f"Skipped chart '{name}': {exc}", file=sys.stderr, flush=True)

    for name, view, columns in table_specs:
        seed(name, view, "table", lambda did, cols=columns: table_params(did, cols))

    for name, view, viz_type, groupby, metrics, granularity_sqla in graph_specs:
        if viz_type.startswith("echarts_timeseries"):
            params_builder = lambda did, g=groupby, m=metrics, vt=viz_type: (
                chart_params(did, vt, [], m, x_axis=g[0])
            )
        else:
            params_builder = lambda did, g=groupby, m=metrics, vt=viz_type: (
                chart_params(did, vt, g, m)
            )
        seed(name, view, viz_type, params_builder)

    for name, view, groupby, metrics in line_specs:
        seed(
            name,
            view,
            "echarts_timeseries_line",
            lambda did, g=groupby, m=metrics: (
                chart_params(did, "echarts_timeseries_line", [], m, x_axis=g[0])
            ),
        )

    def chart_item(name):
        if name in charts_by_name:
            return ("chart", *charts_by_name[name])
        return ("markdown", f"**Chart unavailable:** {name}")

    items = [
        ("markdown", "## BLR Live Flight Analytics  \n"
                     "Live operations, demand, runway throughput, weather and data-quality "
                     "views from the same read-only PostgreSQL views used by the Flask dashboards."),
        ("markdown", "### Operational snapshot"),
        chart_item("Public Snapshot"), chart_item("Operations Snapshot"),
        chart_item("Arrivals Board"), chart_item("Departures Board"),
        chart_item("Flight Status Next 3h"), chart_item("Delay Bands"),
        ("markdown", "### Demand, runways and Flink"),
        chart_item("Demand vs Capacity by Hour"), chart_item("Runway Utilisation"),
        chart_item("Flink Movements by Hour"), chart_item("Flink vs SQL Reconciliation"),
        ("markdown", "### Weather intelligence"),
        chart_item("Temperature and Dew Point"), chart_item("Wind and Gust Trend"),
        chart_item("Visibility and Ceiling Trend"), chart_item("Current Weather"),
        chart_item("Aviation Weather Now"), chart_item("Aircraft Near BLR"),
        ("markdown", "### Data quality"),
        chart_item("Pipeline Health"),
        ("markdown", "All data is live-only. Kafka offsets are committed after the "
                     "database write succeeds; bad messages go to `airport.dlq`. Reload "
                     "the dashboard to fetch the latest view snapshot."),
    ]

    if charts_by_name:
        api(
            "PUT",
            f"/api/v1/dashboard/{dashboard_id}",
            json={
                "dashboard_title": DASH_TITLE,
                "slug": DASH_SLUG,
                "published": True,
                "json_metadata": "{}",
                "position_json": build_position_json(items),
                "css": (
                    ".dashboard .chart-container {"
                    "box-shadow: 0 2px 10px rgba(15, 23, 42, 0.08);"
                    "border-radius: 10px; overflow: hidden;"
                    "}"
                ),
            },
        )

    log(f"Superset setup complete: {len(charts_by_name)} charts")
    log(f"Dashboard: {BASE}/superset/dashboard/{DASH_SLUG}/")


if __name__ == "__main__":
    main()
