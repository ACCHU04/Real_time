![BLR Flight Operations — Real-Time Streaming & Analytics](assets/branding/title-banner.svg)

# BLR Flight Operations — Real-Time Streaming & Analytics

> An end-to-end real-time analytics system for Kempegowda International Airport, Bengaluru (BLR / VOBL): live flight, weather and ADS-B data streamed through Kafka, processed with Apache Flink, stored in PostgreSQL, and presented through Flask and Apache Superset dashboards.

**Stack:** `Apache Kafka` · `Apache Flink` · `PostgreSQL` · `Flask` · `Apache Superset` · `Docker Compose`  
**Assignment:** 4 — Real-Time Analytics · **Airport:** BLR / VOBL

---

## Table of Contents

- [Overview](#overview)
- [Key Features](#key-features)
- [Architecture](#architecture)
  - [End-to-End Data Flow](#end-to-end-data-flow)
  - [Streaming Guarantees](#streaming-guarantees)
- [Technology Stack](#technology-stack)
- [Dashboards](#dashboards)
  - [Public Board](#public-board)
  - [Flight Operations](#flight-operations)
  - [Live Map](#live-map)
  - [Apache Superset](#apache-superset)
- [Getting Started](#getting-started)
  - [Prerequisites](#prerequisites)
  - [Configuration](#configuration)
  - [Infrastructure Setup](#infrastructure-setup)
  - [Running the Pipeline](#running-the-pipeline)
  - [Offline Demo and DLQ Test](#offline-demo-and-dlq-test)
  - [Flink Without Docker](#flink-without-docker)
- [Data Sources and Reliability](#data-sources-and-reliability)
- [Metrics and Definitions](#metrics-and-definitions)
- [Project Structure](#project-structure)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Documentation](#documentation)
- [Screenshots](#screenshots)
- [Acknowledgements](#acknowledgements)

---

## Overview

This project turns live flight schedules, aviation weather and aircraft positions into operational dashboards for Kempegowda International Airport, Bengaluru. Three producers publish to dedicated Kafka topics; two independent consumer groups build the public and operations datasets; a third consumer group runs an Apache Flink job for rolling runway load; and PostgreSQL serves 22 read-only views to a Flask web application and a seeded Superset BI dashboard.

The implementation demonstrates the complete streaming pipeline expected in Assignment 4:

1. Ingest from real external APIs (with an explicit simulator for demos).
2. Validate and transform events before storage.
3. Route invalid messages to a dead-letter queue.
4. Process streams independently with multiple consumer groups.
5. Add stateful windowed analytics with Apache Flink.
6. Serve the same curated views to two different presentation layers.

Live sources are never silently replaced with simulated data. Simulation is used only when `--offline` is passed explicitly, or when no AviationStack key is configured for the flight producer.

## Key Features

- **Three live Flask pages:** a public flight board, an operations control view, and a Leaflet live map.
- **Three Kafka producers:** flights, METAR weather, and ADS-B aircraft positions near BLR.
- **Independent consumer groups:** the public and operations consumers both receive every message; Flink is a third reader of `flights.raw`.
- **Stateful stream processing:** Flink keeps one row of state per flight, so repeated or late events are counted once.
- **Delivery-focused design:** offsets are committed after the database write, writes are idempotent upserts, and failed validation goes to `airport.dlq`.
- **Secure serving layer:** the web dashboard and Superset both read through the read-only `dashboard_ro` PostgreSQL role.
- **Resilient map:** OpenStreetMap tiles are used when online, with a bundled offline base map when tiles cannot load.
- **Assignment-ready evidence:** architecture and metric documentation, code map, presentation outline, terminal screenshots, and 31 tests.

---

## Architecture

### End-to-End Data Flow

```text
Sources              Producers                     Kafka topics          Consumers / processing             PostgreSQL
───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
AviationStack   ──▶  flight_producer.py     ──▶   flights.raw    ──┬──▶  consumer_public.py  ──┐
                                                                    ├──▶  consumer_ops.py     ──┤
                                                                    └──▶  flink_runway_job.py ──┼──▶ flink_* tables ──┐
aviationweather ──▶  weather_producer.py    ──▶   weather.raw    ──┬──▶  consumer_public.py  ──┤                     │
                                                                    └──▶  consumer_ops.py     ──┤                     │
adsb.lol        ──▶  positions_producer.py  ──▶   positions.raw  ─────▶  consumer_public.py   ──┤                     │
                                                                                                 ├──▶ 22 views ───────┴──▶ Flask (/, /ops, /map)
                                                                                                 │                      └──▶ Superset BI
Invalid messages ──────────────────────────────────────────────────▶   airport.dlq     ─────────▶ dlq_events ──────────┘
```

All Python commands are run from the project root with the `python -m <package>.<module>` form so sibling imports resolve. `flink_runway_job.py` remains at the root because Docker submits it as `/opt/job/flink_runway_job.py`.

### Streaming Guarantees

- **Consumer isolation:** `public_board_group`, `ops_control_group` and `flink_runway_group` are separate Kafka consumer groups, so each processing stage receives its own copy of every relevant event.
- **At-least-once delivery:** offsets are committed only after the database transaction succeeds. A restart can replay a message, but cannot skip one.
- **Idempotent writes:** records are upserted by flight id, observation time or aircraft identity, and an older event never overwrites a newer one.
- **Dead-lettering:** messages that fail validation are published to `airport.dlq` and stored in `dlq_events` for inspection.
- **Flink deduplication:** the job keeps one state row per flight, counts each movement once, and writes 5-minute and hourly runway aggregates through the JDBC upsert sink.
- **Read-only serving:** the Flask dashboard logs in as `dashboard_ro`, and Superset uses the same role. Superset metadata lives in a separate `superset_meta` database.

---

## Technology Stack

| Layer | Technology | Purpose in this project |
|---|---|---|
| Data sources | AviationStack, aviationweather.gov METAR, adsb.lol | Live flight status, aviation weather, ADS-B positions |
| Ingestion | Apache Kafka 3.9 (KRaft) | `flights.raw`, `weather.raw`, `positions.raw`, `airport.dlq` |
| Stream processing | Apache Flink 1.20.1 (PyFlink SQL) | Rolling 60-minute runway load, hourly movements and late flights |
| Storage | PostgreSQL 16 | Normalised tables, 22 analytical views, read-only serving role |
| Web dashboard | Flask, Chart.js, Leaflet, Barlow font | Public board, operations view and live map with bundled assets |
| Business intelligence | Apache Superset 4.1.2, ECharts | Seeded 17-chart dashboard over the same read-only views |
| Infrastructure | Docker Compose | PostgreSQL, Kafka, optional Flink cluster, Superset |
| Validation | pytest | 31 unit, transformation, web-render and Flink tests |

---

## Dashboards

### Public Board

`http://localhost:5000/` · refreshes every 30 seconds.

- Arrivals and departures boards with scheduled and expected times, status and gate.
- Flights expected in the next hour, on-time percentage, delayed and cancelled flights.
- Plain-language weather with a travel advisory.
- Count of aircraft currently in the sky around BLR.

### Flight Operations

`http://localhost:5000/ops` · refreshes every 30 seconds.

- Runway movements in the last hour against capacity, with utilisation and a busy level (`Low`, `Moderate`, `High`, `Saturated`).
- Runways in use, aviation weather, hourly demand versus capacity, and delays by hour and airline.
- Runway sequence for the next two hours and pipeline health.
- Rolling runway load computed by Apache Flink.

### Live Map

`http://localhost:5000/map` · refreshes every 5 seconds.

- Aircraft within 60 km of BLR, classified as arriving, departing or overflying.
- Flight number, altitude and a 5-minute position trail.
- Both runways at their published threshold positions, range rings, and approaching/just-departed tables.
- Automatic fallback to `web/static/vendor/blr_basemap.js` when OpenStreetMap tiles are unavailable offline.

### Apache Superset

Superset runs at `http://localhost:8088`. Fresh setups are seeded with the **BLR Live Flight Analytics** dashboard:

```text
http://localhost:8088/superset/dashboard/blr-live-flight-analytics/
```

It contains 17 charts: KPI snapshots, passenger boards, status and delay bars, demand versus capacity, runway utilisation, Flink movements and reconciliation, weather trends, aircraft near BLR, and pipeline health. Markdown section headings group the panels into an operations report.

Time charts use explicit ISO IST label columns (`hour_label`, `obs_label`) as categorical ECharts axes, ordered oldest to newest. This avoids Superset interpreting IST wall-clock values as UTC and shifting the x-axis; the numbers still come directly from the same read-only views. Reload the page for the latest snapshot.

Generated Superset credentials are stored in `.env` and never printed. To reset the seeded content, rerun `python -m scripts.setup_superset`.

---

## Getting Started

All commands below are run from the project root. Long-running commands should be opened in separate terminals.

### Prerequisites

- Docker Desktop with Docker Compose.
- Python 3 with `pip`.
- An AviationStack API key for live flights, or no key to use the explicit flight simulator.
- Java 11 or 17 only if you want to run Apache Flink locally instead of in Docker.

### Configuration

Copy the example environment file and fill in your own values:

```powershell
copy .env.example .env
```

`config.py` loads `.env` automatically; real environment variables take precedence. Docker Compose also reads it for `${PG_HOST_PORT}` and the Superset secrets. The `.env` file is gitignored — never commit real keys or passwords.

| Variable | Purpose |
|---|---|
| `PG_HOST_PORT` | Host port published for PostgreSQL; the example uses `5434` to avoid conflicts with `5432` |
| `PG_DSN`, `DASHBOARD_DSN` | Write and read-only PostgreSQL connection strings |
| `KAFKA_BROKER` | Broker address for the Python processes (`localhost:9094` in Compose) |
| `AVIATIONSTACK_KEY`, `FLIGHT_POLL_SECONDS` | Live flight key and polite polling interval for the free tier |
| `POSITIONS_POLL_SECONDS`, `WEATHER_POLL_SECONDS` | ADS-B and METAR polling intervals |
| `SUPERSET_SECRET_KEY`, `SUPERSET_META_*`, `SUPERSET_ADMIN_*` | Superset secrets and metadata database settings |
| `FLINK_KAFKA_BROKER`, `FLINK_JDBC_URL`, `FLINK_JDBC_*` | Flink connector settings, including the in-Docker overrides |

### Infrastructure Setup

```powershell
docker compose --profile flink up -d --build   # PostgreSQL, Kafka, Flink and Superset
python -m pip install -r requirements.txt
python -m db.setup_airport_db                  # tables, 22 views, read-only role
python -m scripts.setup_superset_db            # one-time Superset metadata DB and role
python -m scripts.setup_superset               # connection, datasets, 17 charts, dashboard
```

Superset's first boot can take a couple of minutes. The Flink job is submitted by Compose and retries until the Kafka topic and database tables exist; its web UI is at `http://localhost:8081`.

If you are not using `.env`, set the connection strings to match your chosen `PG_HOST_PORT` before starting the Python processes:

```powershell
$env:PG_DSN = "postgresql://flight:flight@localhost:5434/flight_db"
$env:DASHBOARD_DSN = "postgresql://dashboard_ro:dashboard_ro@localhost:5434/flight_db"
```

With no overrides, the default PostgreSQL mapping is `5432`.

### Running the Pipeline

| Terminal | Command | Result |
|---|---|---|
| 1 | `python -m producers.weather_producer --loop` | METAR observations → `weather.raw` |
| 2 | `python -m producers.flight_producer --loop` | Flight status events → `flights.raw` |
| 3 | `python -m producers.positions_producer --loop` | ADS-B positions → `positions.raw` |
| 4 | `python -m consumers.consumer_public` | Public board, weather and live position tables |
| 5 | `python -m consumers.consumer_ops` | Operations, runway, delay and weather tables |
| 6 | `python -m web.web_dashboard` | Flask dashboard at `http://localhost:5000` |

Use exactly one process per producer, consumer and dashboard. Duplicate consumers in the same group cause Kafka rebalances.

### Offline Demo and DLQ Test

Add `--offline` to any producer to force its simulator:

```powershell
python -m producers.weather_producer --loop --offline
python -m producers.flight_producer --loop --offline
python -m producers.positions_producer --loop --offline
```

To exercise the dead-letter queue, start the consumers first, then run:

```powershell
python -m scripts.send_bad_messages
python -m scripts.read_dlq
```

### Flink Without Docker

Install Java 11 or 17, then:

```powershell
python -m pip install -r requirements-flink.txt
```

Place `flink-sql-connector-kafka-3.3.0-1.20.jar`, `flink-connector-jdbc-3.3.0-1.20.jar` and `postgresql-42.7.4.jar` (from Maven Central) in a `flink_jars/` folder, then run:

```powershell
python flink_runway_job.py
python flink_runway_job.py --source-file events.jsonl --print   # file mode with printed changelog
```

---

## Data Sources and Reliability

| Source | Data | API key | Behaviour |
|---|---|---|---|
| AviationStack | Flight schedules and status, 24 h back and 12 h ahead | Free key | Live-only with a key; a failed fetch skips the cycle. Without a key, the producer uses the offline schedule simulator |
| aviationweather.gov METAR | Aviation weather and flight category | None | Live-only; a failed fetch is retried or skipped, never replaced by simulator data |
| adsb.lol | ADS-B positions within about 60 km (32 NM), every 10 s | None | Live-only; a failed fetch is retried or skipped, never replaced by simulator data |

Producers wait for Kafka at startup and treat a failed `flush()` as a failed cycle. Dedupe state (flight fingerprints and weather observation times) advances only after Kafka confirms delivery, so a broker outage never injects stale duplicates as fresh events.

Consumers also survive outages: librdkafka reconnects to the broker automatically, and a lost PostgreSQL connection is retried before the current message is processed again. Kafka offsets are committed only after the database transaction succeeds, so a restart can only replay a message, never skip one.

---

## Metrics and Definitions

| Area | Metric | Definition |
|---|---|---|
| Public | Arrivals / departures next 60 min | Not yet landed/departed or cancelled, expected within 60 minutes |
| Public | On-time % (24 h) | Completed flights less than 15 minutes late / completed flights |
| Public | Delayed now, cancelled | Status `Delayed`; status `Cancelled` (last 24 h and next 12 h) |
| Public | Weather now | Temperature, feels-like, humidity, wind km/h, visibility km, condition, advisory |
| Ops | Runway movements last 60 min | Takeoffs + landings with runway time in the last 60 minutes |
| Ops | Utilisation % and busy level | Movements last 60 min / capacity; Low < 50 ≤ Moderate < 75 ≤ High < 90 ≤ Saturated |
| Ops | Capacity | 30 movements per runway per hour × weather factor (VFR 1.0, MVFR 0.9, IFR 0.75, LIFR 0.6, × 0.7 in thunderstorms) |
| Ops | Hourly demand vs capacity | Scheduled and actual movements per hour, last 24 h and next 6 h |
| Ops | Delays | Average delay by hour, delay bands, airline on-time %, runway sequence next 2 h |
| Ops | Weather | Flight category, ceiling, visibility, head/crosswind on the runway in use (alert above 20 kt) |
| Ops (Flink) | Rolling 60-min runway load | Movements per runway per 5-min bucket, summed over the last 12 buckets; utilisation vs capacity |
| Ops (Flink) | Hourly movements and late flights | Per hour and ARR/DEP, from Flink's per-flight state; checked against SQL in `v_flink_check` |
| Map | Aircraft near BLR | Aircraft within 60 km by phase: Arriving (descending / heading in), Departing (climbing), Overflying |
| Map | Approaching / just departed | Distance, altitude, minutes to landing (distance / ground speed), climb rate |

The capacity of 30 movements per runway per hour and the arrivals/departures runway split are planning assumptions set in `config.py`, not the airport's declared figures.

---

## Project Structure

| Path | Purpose |
|---|---|
| `config.py` | Airport, runways, capacity and metric thresholds; Kafka, PostgreSQL, Flink and dashboard settings |
| `common/airport_transform.py` | Shared validation and transformation: times, delays, units, flight category, wind, capacity, distance/bearing, flight phase |
| `common/offline_data.py` | Offline schedule simulator, METAR model and position simulator |
| `common/consumer_common.py` | Kafka loop shared by both consumers: validate, transform, store, commit, DLQ |
| `producers/flight_producer.py` | Flight status events (AviationStack or simulator) → `flights.raw`; sends only changes and creates Kafka topics |
| `producers/weather_producer.py` | METAR reports → `weather.raw` |
| `producers/positions_producer.py` | Aircraft positions within ~60 km (adsb.lol or simulator) → `positions.raw`, every 10 s |
| `consumers/consumer_public.py` | Consumer 1: public flight board, weather and live positions |
| `consumers/consumer_ops.py` | Consumer 2: runway movements, delays, aviation weather |
| `db/setup_airport_db.py` | Tables, 22 views and the read-only dashboard user |
| `flink_runway_job.py` | Apache Flink job (PyFlink SQL) for rolling runway load and hourly delays |
| `web/web_dashboard.py`, `web/templates/`, `web/static/` | Flask web dashboard: three pages and JSON endpoints, with Chart.js, Leaflet, offline base map and Barlow font bundled locally |
| `scripts/setup_superset_db.py` | Creates the dedicated Superset metadata database and role once (idempotent) |
| `scripts/setup_superset.py` | Seeds the Superset connection, datasets, 17 charts and dashboard (idempotent) |
| `docker/superset/` | Superset Dockerfile, configuration and entrypoint (pinned 4.1.2, PostgreSQL metadata store) |
| `docker/flink/` | Flink 1.20.1 image with PyFlink and Kafka/JDBC connectors |
| `scripts/send_bad_messages.py`, `scripts/read_dlq.py` | Dead-letter queue demonstration |
| `scripts/build_guide_pdf.py` | Builds the project guide PDF from the documentation |
| `tests/test_airport.py` | 31 tests; the Flink test runs only where PyFlink and Java are installed |
| `docker-compose.yml` | PostgreSQL, Kafka, optional Flink profile and Superset |
| `docs/` | Project plan, architecture, transformation/metric dictionary, code map and presentation outline |
| `assets/screenshots/` | Screenshots of dashboard pages and a test run |
| `assets/branding/title-banner.svg` | 3D-style title banner used at the top of this README |

See `docs/CODE_MAP.md` for a topic-by-topic guide to the code.

---

## Testing

```powershell
python -m pytest -v
```

The suite covers validation and transformation rules, METAR units and flight category, wind components, capacity and busy levels, offline data, producer live-only behaviour, web page rendering, and Flink movement deduplication. The Flink case is skipped automatically when PyFlink or Java is unavailable.

---

## Troubleshooting

| Symptom | Check |
|---|---|
| PostgreSQL connection refused on `5432` | Set `PG_HOST_PORT` in `.env` (the example uses `5434`) and make `PG_DSN` / `DASHBOARD_DSN` use the same port |
| Producers wait at startup | Kafka is still starting; `docker compose ps kafka` should show it healthy |
| Consumer rebalances repeatedly | Only one process per consumer group should be running |
| Superset cannot log in | Ensure `SUPERSET_SECRET_KEY`, metadata password and admin password are set in `.env`, then recreate the seeding with `python -m scripts.setup_superset` |
| Superset charts show a shifted time axis | Time charts use the `hour_label` / `obs_label` categorical columns; reload the dashboard after fresh data arrives |
| Live map shows a plain base map | Internet tiles are unavailable; the bundled offline BLR base map is active |
| Flink job restarts in Docker | It retries until `flights.raw` and the database tables exist; confirm `db/setup_airport_db.py` and the flight producer have run |

Superset health check:

```powershell
docker compose ps superset
Invoke-RestMethod http://localhost:8088/health
```

---

## Documentation

| Document | Contents |
|---|---|
| [`docs/PROJECT_PLAN.md`](docs/PROJECT_PLAN.md) | Scope, deliverables and implementation plan |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System architecture and design decisions |
| [`docs/architecture_diagram.png`](docs/architecture_diagram.png) | Architecture diagram |
| [`docs/METRICS_AND_TRANSFORMATIONS.md`](docs/METRICS_AND_TRANSFORMATIONS.md) | Transformation and metric dictionary |
| [`docs/CODE_MAP.md`](docs/CODE_MAP.md) | Topic-by-topic guide to the code |
| [`docs/PRESENTATION.md`](docs/PRESENTATION.md) | Presentation outline |
| [`docs/SIMPLE_GUIDE.md`](docs/SIMPLE_GUIDE.md) | Simplified project guide |
| [`docs/BLR_Flight_Streaming_Guide.pdf`](docs/BLR_Flight_Streaming_Guide.pdf) | Generated full guide |

---

## Screenshots

**Public board**

![Public flight board](<assets/screenshots/dashboard/01 Public board.png>)

**Flight operations**

![Flight operations dashboard](<assets/screenshots/dashboard/02 Flight operations.png>)

**Live map**

![Live aircraft map](<assets/screenshots/dashboard/03 Live map.png>)

Terminal-session screenshots for database setup, producers, consumers, Flink, DLQ and tests are in [`assets/screenshots/terminal/`](assets/screenshots/terminal/).

---

## Acknowledgements

- Flight data by [AviationStack](https://aviationstack.com/); METAR by the [Aviation Weather Center](https://aviationweather.gov/); live aircraft positions by [adsb.lol](https://adsb.lol/).
- Mapping with [Leaflet](https://leafletjs.com/) and OpenStreetMap contributors; the offline base map includes Natural Earth features and Bengaluru city-limit data from DataMeet.
- Charts with [Chart.js](https://www.chartjs.org/) and Apache Superset ECharts; typography with Barlow (SIL Open Font License).
- Capacity values and the arrivals/departures runway split are documented planning assumptions in `config.py`, not official airport figures.
- Prepared for Assignment 4 — Real-Time Analytics.
