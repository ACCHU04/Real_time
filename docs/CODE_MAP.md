# Code Map — where to look for each topic

Use this as a quick index while explaining the project. Everything is run from the project root
with `python -m <package>.<module>`, so imports resolve from any terminal.

## Folder tree

```
Assignment_4_Flight_Streaming/
├── config.py                     shared settings (one place to change thresholds/ports)
├── flink_runway_job.py            PyFlink job (kept at root: Docker submits /opt/job/... file)
├── docker-compose.yml             PostgreSQL + Kafka + optional Flink profile
├── docker/flink/Dockerfile        Java 17 + apache-flink + Kafka/JDBC connectors
├── requirements.txt               local Python dependencies
├── requirements-flink.txt         PyFlink dependencies for local (non-Docker) runs
│
├── common/                        SHARED LOGIC — no I/O to the outside world
│   ├── airport_transform.py       validation + all transformation/metric rules
│   ├── offline_data.py            deterministic simulator (schedules, METAR, ADS-B)
│   └── consumer_common.py         the Kafka -> validate -> store -> commit loop + DLQ
│
├── producers/                     SOURCE CONNECTORS — external API -> Kafka
│   ├── flight_producer.py         AviationStack / simulator -> flights.raw; creates topics
│   ├── weather_producer.py        aviationweather.gov METAR / simulator -> weather.raw
│   └── positions_producer.py      adsb.lol / simulator -> positions.raw (every 10 s)
│
├── consumers/                     SINK CONNECTORS — Kafka -> PostgreSQL
│   ├── consumer_public.py         public board + weather + aircraft positions
│   └── consumer_ops.py            runway movements, delays, ops weather
│
├── db/
│   └── setup_airport_db.py         tables, 22 views, read-only dashboard_ro user
│
├── web/                           FLASK DASHBOARD
│   ├── web_dashboard.py           pages + JSON endpoints (/, /ops, /map)
│   ├── templates/                 base.html, public.html, ops.html, map.html
│   └── static/                    common.js, public.js, ops.js, map.js, notify.js,
│                                  style.css, fonts/, vendor/ (Chart.js, Leaflet,
│                                  offline base map)
│
├── scripts/
│   ├── send_bad_messages.py       publish two deliberately invalid events
│   └── read_dlq.py                print the dead-letter topic
│
├── tests/
│   └── test_airport.py            33 tests (transform, simulators, consumers, web, Flink)
│
├── docs/                          assignment deliverables
│   ├── PROJECT_PLAN.md
│   ├── ARCHITECTURE.md
│   ├── METRICS_AND_TRANSFORMATIONS.md
│   ├── CODE_MAP.md                this file
│   └── PRESENTATION.md
│
└── assets/screenshots/
    ├── dashboard/                 screenshots of /, /ops, /map
    └── terminal/                  screenshots of each terminal and the Flink check
```

## Folder responsibilities in one line each

| Folder | Role |
|---|---|
| `config.py` | The single settings file: airport/runways, thresholds, Kafka topics/groups, DSNs, poll intervals |
| `common/` | Pure rules and the shared consumer engine; both consumers and all producers import it |
| `producers/` | Poll one source, normalise into an event, publish to a Kafka topic; live-only by default, `--offline` forces `common/offline_data.py` |
| `consumers/` | Subscribe with their own group, call `common/` rules, upsert into their own tables, commit offsets last |
| `db/` | One-time schema setup: tables, 22 SQL views, `dashboard_ro` SELECT-only role |
| `web/` | Read the views as `dashboard_ro` and serve HTML + JSON; no business logic here |
| `scripts/` | Small proof-of-concept tools for the DLQ demo |
| `tests/` | Pytest suite; the one Flink test is skipped without local PyFlink + Java |
| `docs/` / `assets/` | Written deliverables and evidence |

## "Open this file when you are asked about…"

| Topic | File | Function / place to point at |
|---|---|---|
| Airport, runways, capacity, thresholds | `config.py` | `AIRPORT`, `RUNWAYS`, `RUNWAY_CAPACITY_PER_HOUR`, `ON_TIME_MINUTES` |
| Validation rules | `common/airport_transform.py` | `validate_flight`, `validate_metar`, `validate_positions`, `ValidationError` |
| Time / delay / status derivation | `common/airport_transform.py` | `parse_time`, `delay_minutes`, `is_on_time`, `delay_bucket`, `transform_flight` |
| METAR units, flight category, wind | `common/airport_transform.py` | `visibility_km`, `ceiling_ft`, `flight_category`, `wind_components`, `active_end`, `capacity_factor`, `transform_metar` |
| Busy level and on-time % | `common/airport_transform.py` | `busy_level`, `is_on_time` |
| Distance, bearing, flight phase | `common/airport_transform.py` | `distance_km`, `bearing_deg`, `flight_from_callsign`, `flight_phase`, `transform_positions` |
| "What happens if the API is down?" | `producers/flight_producer.py`, `producers/weather_producer.py`, `producers/positions_producer.py` | live fetch retries then skips the cycle; simulator data only with explicit `--offline` (or no flight key) |
| Offline simulator details | `common/offline_data.py` | `schedule_for`, `flight_state`, `metar_at`, `positions_at`; seeded via `hash_str` / `make_rng` so reruns match |
| Kafka loop, at-least-once, DLQ | `common/consumer_common.py` | `run`, `send_to_dlq`, `log_event` (offset commit happens after the DB write) |
| Topic creation / producer config | `producers/flight_producer.py` | `create_topics`, `make_producer` |
| Flight source and change detection | `producers/flight_producer.py` | `fetch_live`, `fetch_offline`, `fingerprint`, `publish_cycle` |
| Weather source | `producers/weather_producer.py` | `fetch_live`, `publish` |
| ADS-B source | `producers/positions_producer.py` | `fetch_live`, `publish` |
| Public board fields and advisory | `consumers/consumer_public.py` | `public_flight_view`, `public_weather_view`, `advisory`, `save_positions` |
| Ops fields and runway choice | `consumers/consumer_ops.py` | `ops_flight_view`, `ops_weather_view`, `save_flight`, `save_weather` |
| Tables, views, dashboard role | `db/setup_airport_db.py` | `main` (CREATE TABLE / CREATE VIEW / GRANT) |
| Metric SQL | `db/setup_airport_db.py` | `v_public_*`, `v_ops_*`, `v_positions_*`, `v_flink_*`, `v_pipeline_health` |
| Flask pages and JSON endpoints | `web/web_dashboard.py` | `public_page`, `ops_page`, `map_page`, `api_public`, `api_ops`, `api_positions` |
| Public page behaviour / alerts | `web/static/public.js`, `web/static/notify.js` | refresh loop, `Enable alerts`, toast + sound + Notification |
| Ops charts | `web/static/ops.js` | Chart.js charts reading `/api/ops` |
| Map layers, 2.5D aircraft, corridors | `web/static/map.js`, `web/templates/map.html` | satellite / light / offline switcher, Altitude view toggle, runway geometry |
| Offline map when tiles are blocked | `web/static/vendor/blr_basemap.js` | bundled Natural Earth / DataMeet geometry |
| Flink state, windows, JDBC sinks | `flink_runway_job.py` | `kafka_source`, `sink`, `main` (per-flight dedup, 5-min buckets, hourly aggregates) |
| Flink cluster image | `docker/flink/Dockerfile`, `docker-compose.yml` | profile `flink`, ports 8081, connector JARs |
| DLQ demonstration | `scripts/send_bad_messages.py`, `scripts/read_dlq.py` | publish invalid events, consume `airport.dlq` |
| Tests / proof of correctness | `tests/test_airport.py` | `python -m pytest -v` |

## Five-minute explanation (follow one record)

1. **Settings** — `config.py` defines the airport, the three topics, the two consumer groups and all thresholds. Nothing else hard-codes a port or a limit.
2. **Ingest** — a producer in `producers/` polls its API once per interval. `flight_producer.fingerprint` sends only *changes*; the other two send snapshots. A failed live fetch retries or skips the cycle; `common/offline_data.py` is used only with explicit `--offline` (or no flight API key).
3. **Transport** — Kafka topics `flights.raw`, `weather.raw`, `positions.raw` are created in `create_topics()`. Invalid messages later go to `airport.dlq`.
4. **Rules** — `common/airport_transform.py` is called by both consumers, so public and ops views agree: validate → convert to IST → derive delay/category/wind/capacity/phase.
5. **Store** — `common/consumer_common.run` orchestrates: validate, transform, DB upsert, *then* commit the Kafka offset. Failure routes the raw message to the DLQ. `consumer_public` writes public fields and positions; `consumer_ops` writes runway/delay fields.
6. **Serve** — `db/setup_airport_db.py` created 22 views over those tables. `web/web_dashboard.py` reads them as `dashboard_ro` and returns JSON; the browser JS polls those endpoints every 30/30/5 seconds.
7. **Flink** — independently reads `flights.raw` in its own group, keeps one state row per flight so duplicates count once, and writes `flink_*` tables; `v_flink_check` compares them with SQL.
8. **Verification** — `python -m pytest -v` covers the rules and views; the DLQ scripts prove bad messages are isolated without stopping the stream.

## Command cheat sheet

```powershell
# infrastructure
$env:PG_HOST_PORT = '5434'          # omit if 5432 is free
docker compose up -d
docker compose --profile flink up -d --build

# database + streaming (one terminal each)
python -m db.setup_airport_db
python -m producers.weather_producer --loop
python -m producers.flight_producer --loop
python -m producers.positions_producer --loop
python -m consumers.consumer_public
python -m consumers.consumer_ops

# dashboard
$env:DASHBOARD_DSN = 'postgresql://dashboard_ro:dashboard_ro@localhost:5434/flight_db'
python -m web.web_dashboard

# checks
python -m pytest -v
python -m scripts.send_bad_messages
python -m scripts.read_dlq
```

DSN overrides for the consumers: `$env:PG_DSN = 'postgresql://flight:flight@localhost:5434/flight_db'`.
Add `--offline` to any producer to force the simulator; add `--max N` to a consumer to stop after N messages.

## Why two files stay at the project root

- `config.py` is imported by every Python file. Keeping it at the root means every module can simply `import config`.
- `flink_runway_job.py` is mounted into the Flink container at `/opt/job/flink_runway_job.py` and submitted with `-py`; moving it would require changing `docker-compose.yml`.

Everything else lives in a role-based package, which is why the run commands use `python -m`.
