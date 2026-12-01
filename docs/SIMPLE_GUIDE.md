# BLR Flight Streaming — Simple Guide

Real-time flight, weather and aircraft-position dashboards for Kempegowda International Airport (BLR / VOBL).

Generated: 28 November 2026

> **Live-only rule:** flights come from AviationStack, weather from aviationweather.gov METAR and aircraft positions from adsb.lol. Simulator data is available only with an explicit `--offline` flag (or no flight API key) and is never mixed into the live dashboard.

---

## 1. The idea in one paragraph

We build a small streaming pipeline. Three **producers** fetch live data from public APIs and publish events to **Kafka**. Two **consumers** validate the events, convert them into useful business fields and store them in **PostgreSQL**. A third consumer, an **Apache Flink** job, counts runway movements in rolling 5-minute and hourly windows. A **Flask web app** reads PostgreSQL through read-only views and shows three pages: a public board, an operations board and a live map.

---

## 2. Project plan

### What we deliver

| Assignment item | Simple meaning | Where it lives |
|---|---|---|
| Project plan | What we build, in what order, and how we check it | `docs/PROJECT_PLAN.md` |
| System architecture diagram | Picture of sources → Kafka → processing → dashboard | `docs/ARCHITECTURE.md`, `docs/architecture_diagram.png` |
| Data transformation | Rules that clean and enrich raw events | `common/airport_transform.py` |
| Metric definitions | Exact meaning of every number on the dashboards | `docs/METRICS_AND_TRANSFORMATIONS.md` |
| End-to-end system | Producers, Kafka, consumers, Flink, PostgreSQL, Flask | `docker-compose.yml`, `producers/`, `consumers/`, `flink_runway_job.py`, `web/` |
| Final presentation | Slide flow and live demo commands | `docs/PRESENTATION.md` |

### Six phases

| Phase | What happens | Output |
|---|---|---|
| 1. Design | Decide audiences, metrics and rules | Plan and metric dictionary |
| 2. Infrastructure | Start PostgreSQL, Kafka and Flink with Docker | Working local platform |
| 3. Transformation | Validate, convert units/time, derive delay, weather category and flight phase | Shared Python rules |
| 4. Streaming | Run three producers and two consumers; add Flink job | Live events in PostgreSQL |
| 5. Dashboard | Build `/`, `/ops` and `/map` pages | Auto-refreshing dashboards |
| 6. Verify & present | Run tests, check API endpoints, show live demo | Final presentation |

### Acceptance criteria

- Public board shows arrivals, departures, expected times, gates, status, on-time %, weather and travel advice.
- Operations board shows runway use, busy level, capacity vs demand, delays, crosswind alerts and Flink rolling load.
- All three pages and their JSON endpoints refresh automatically.
- Duplicate or late events do not change results; invalid events go to `airport.dlq`.
- Flink hourly counts match the SQL counts (`v_flink_check` difference is 0).

---

## 3. System architecture

![System architecture](architecture_diagram.png)

The data moves in one direction. Live APIs feed producers; producers publish to Kafka topics; consumers and Flink transform and store the data; Flask reads it back through views.

### Ports

| Service | Host port |
|---|---|
| PostgreSQL | `5434` |
| Kafka broker | `9094` |
| Flink UI | `8081` |
| Dashboard | `5000` |
| Apache Superset | `8088` |

### Reliability notes

- Each consumer has its own group, so public and ops both receive all flight and weather events.
- Kafka offsets are committed only after the database write succeeds (at-least-once).
- Writes are upserts keyed by flight id, observation time or aircraft id; older events cannot overwrite newer ones.
- Invalid messages are written to `airport.dlq` and `dlq_events`.
- `pipeline_events` records validation, transformation and storage timings.
- Apache Superset reads the same views through `dashboard_ro` and stores its own charts/dashboard
  metadata in a separate `superset_meta` database. Its dashboard has KPI tables, demand/delay/runway
  bars, a status breakdown, three weather trend lines and data-quality panels. Hourly and weather
  charts use ISO IST label columns so their axes show real airport-local times in chronological order.

---

## 4. Data transformation

All transformations live in `common/airport_transform.py`. Both consumers import the same functions, so public and operations views always agree.

### Flights

| Stage | Simple rule |
|---|---|
| Validate | Required fields present; movement is `ARR` or `DEP`; status matches movement; all times parse |
| Normalise | ISO time converted to IST (Asia/Kolkata); naive times treated as airport local time |
| Derive | `delay_min = (actual or est) - sched`; negative means early; `on_time` if delay < 15 min |
| Delay band | `<15`, `15–29`, `30–59`, `60+`, or `Cancelled` |
| Complete | `Departed`, `Landed` or `Arrived` counts as a runway movement |
| Store | Upsert by `flight_id`; stale events ignored; public and ops fields kept in separate tables |

### Weather (METAR)

| Stage | Simple rule |
|---|---|
| Validate | ICAO id, time, temperature, dew point, wind, visibility and QNH present and in range |
| Convert | knots → km/h, miles → km, `6+` → 10 km; ceiling = lowest broken/overcast layer |
| Derive | humidity, feels-like temperature, condition text, FAA category (VFR/MVFR/IFR/LIFR) |
| Runway | Active end chosen from wind; headwind/crosswind computed with cos/sin |
| Alert | Crosswind above 20 kt triggers an operations alert |
| Capacity | 30 movements/runway/hour × weather factor × 0.7 if thunderstorm |

### Aircraft positions (ADS-B)

| Stage | Simple rule |
|---|---|
| Validate | Snapshot time, aircraft list, hex id and valid latitude/longitude |
| Convert | Distance and bearing from BLR using haversine; callsign mapped to IATA flight |
| Filter | Keep aircraft within 60 km |
| Phase | `Arriving`, `Departing`, `Overflying` or `On ground` from altitude, climb rate and track |
| Store | Latest row per aircraft plus 15 minutes of history for map trails |

### Data quality

- Bad messages go to the dead-letter topic instead of stopping the pipeline.
- Processing time and lag are recorded for every event.
- A failed live API fetch retries and then skips the cycle; no simulator data is injected.
- Producers wait for Kafka at startup; a failed delivery leaves dedupe state unchanged and the
  looping producers skip that cycle and continue instead of exiting.
- Consumers survive Docker/Kafka outages too: they reconnect to PostgreSQL and retry the
  current message without committing its Kafka offset early.

---

## 5. Metric definitions

### Public dashboard metrics

| Metric | Meaning | View |
|---|---|---|
| Arrivals / departures next 60 min | Not completed, not cancelled, expected time within the next hour | `v_public_summary` |
| On-time % (24 h) | Completed flights with delay < 15 min ÷ all completed flights | `v_public_summary` |
| Avg delay (24 h) | Average positive delay of completed flights | `v_public_summary` |
| Delayed / cancelled now | Status `Delayed`; cancelled flights in the schedule window | `v_public_summary` |
| Arrival/departure boards | Time, city, airline, status, terminal, gate and delay remark | `v_public_arrivals`, `v_public_departures` |
| Status mix next 3 h | Counts by status for flights scheduled in the next 3 hours | `v_public_status_next3h` |
| Weather now | Temperature, feels-like, humidity, wind, visibility and condition | `v_public_weather_now` |
| Travel advisory | Thunderstorm, IFR/LIFR, strong crosswind or rain changes the advice | `advisory()` |
| Aircraft near BLR | Airborne count split into arriving, departing and overflying | `v_positions_summary` |

### Operations dashboard metrics

| Metric | Meaning | View |
|---|---|---|
| Runway movements last 60 min | Takeoffs and landings by runway in the last hour | `v_ops_runways` |
| Utilisation % | Movements ÷ weather-adjusted capacity | `v_ops_now` |
| Busy level | Low < 50, Moderate < 75, High < 90, otherwise Saturated | `v_ops_now` |
| Capacity | 30 per runway/hour × VFR/MVFR/IFR/LIFR factor | `ops_weather` |
| Demand vs capacity | Scheduled and actual movements by hour | `v_ops_hourly` |
| Delays | Average delay by hour, delay bands, airline on-time %, runway sequence | `v_ops_*` |
| Aviation weather | Category, ceiling, visibility, wind, active runway, headwind/crosswind | `v_ops_weather_history` |
| Flink rolling load | Movements per runway in 5-minute buckets summed over 60 minutes | `v_flink_runway_rolling` |
| Flink reconciliation | Flink hourly counts compared with SQL counts | `v_flink_check` |
| Pipeline health | Event counts, lag, stage timings and dead letters | `v_pipeline_health` |

### Assumptions

- Runways are segregated: arrivals on the north runway, departures on the south.
- Capacity of 30 movements/runway/hour is a planning assumption, not an airport-declared figure.
- All these values are configurable in `config.py`.

---

## 6. End-to-end system build

### Step 1 — Install and configure

```powershell
cd "D:\hhhhh\Assignment_4_Flight_Streaming\Realtime analytics Assignment 04\Assignment_4_Flight_Streaming"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

if (-not (Test-Path .env)) {
@'
PG_HOST_PORT=5434
PG_DSN=postgresql://flight:flight@localhost:5434/flight_db
DASHBOARD_DSN=postgresql://dashboard_ro:dashboard_ro@localhost:5434/flight_db
DASHBOARD_PORT=5000
KAFKA_BROKER=localhost:9094
AVIATIONSTACK_KEY=PASTE_YOUR_KEY_HERE
FLIGHT_POLL_SECONDS=900
WEATHER_POLL_SECONDS=600
POSITIONS_POLL_SECONDS=10
'@ | Set-Content .env
}
```

Replace `PASTE_YOUR_KEY_HERE` with your AviationStack key. Keep `.env` private; it is gitignored.

### Step 2 — Start Docker and services

```powershell
$exe = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
if ($null -eq (docker info 2>$null)) { Start-Process $exe }
while ($null -eq (docker info 2>$null)) { Start-Sleep -Seconds 5 }

docker compose --profile flink up -d --build
docker compose ps
python -m db.setup_airport_db

# One-time Superset metadata DB/role, then seed the starter dashboard
python -m scripts.setup_superset_db
python -m scripts.setup_superset
```

The first `up -d --build` also builds the pinned Superset image. Superset is ready at
`http://localhost:8088` once its health check passes.

### Step 3 — Run six terminals

Activate the venv in each terminal, then run one command per terminal:

```powershell
# Terminal 1 - live flights
python -m producers.flight_producer --loop

# Terminal 2 - live METAR weather
python -m producers.weather_producer --loop

# Terminal 3 - live ADS-B positions
python -m producers.positions_producer --loop

# Terminal 4 - public consumer
python -m consumers.consumer_public

# Terminal 5 - operations consumer
python -m consumers.consumer_ops

# Terminal 6 - Flask dashboard
python -m web.web_dashboard
```

Do not add `--offline` to any of these commands.

### Step 4 — Open the dashboards

- Public board: `http://localhost:5000/`
- Operations board: `http://localhost:5000/ops`
- Live map: `http://localhost:5000/map`
- Flink UI: `http://localhost:8081/`
- Superset BI: `http://localhost:8088/` → **BLR Live Flight Analytics** dashboard

### Step 5 — Check the system

```powershell
python -m pytest -q
```

```powershell
@'
import config, psycopg, requests
from psycopg.rows import dict_row

with psycopg.connect(config.PG_DSN, row_factory=dict_row) as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT source, topic, count(*) n FROM pipeline_events GROUP BY 1,2 ORDER BY 1,2")
        print("pipeline_events:", [dict(r) for r in cur.fetchall()])
        cur.execute("SELECT count(*) n FROM dlq_events")
        print("dlq_events:", cur.fetchone()["n"])
        cur.execute("SELECT COALESCE(sum(difference),0) d FROM v_flink_check")
        print("v_flink_check difference:", cur.fetchone()["d"])

for path in ("/", "/ops", "/map", "/api/public", "/api/ops", "/api/positions"):
    print(path, requests.get("http://localhost:5000" + path, timeout=10).status_code)

print("superset /health", requests.get("http://localhost:8088/health", timeout=10).status_code)

jobs = requests.get("http://localhost:8081/jobs", timeout=10).json()
print("flink jobs:", [(j["id"], j["status"]) for j in jobs.get("jobs", [])])
'@ | python -
```

---

## 7. Final presentation

### Suggested 10 slides

1. Title and problem: public awareness vs flight-control awareness at BLR.
2. Architecture: sources → Kafka → consumers + Flink → views → dashboard.
3. Data acquisition: AviationStack, METAR and ADS-B; all live-only.
4. Transformation and quality: validation, IST conversion, unit conversion, derived fields, DLQ.
5. Public demo: boards, expected times, gates, on-time %, weather, advisory and alerts.
6. Operations demo: runway utilisation, busy level, capacity vs demand, delays, crosswind, Flink.
7. Live map demo: satellite/light/offline layers, altitude view, corridors, aircraft and trails.
8. Flink slide: 5-minute buckets, hourly counts and zero difference against SQL.
9. Quality checks: pytest, pipeline health, DLQ demonstration.
10. Superset BI: seeded **BLR Live Flight Analytics** dashboard, read-only views, 17 charts
    including weather trend lines, status bars, runway bars and passenger boards.
11. Assumptions and Q&A: segregated runways, planning capacity, API limits.

### What to say during the demo

- Point to the producer terminals and say which live source each one uses.
- Emphasise that a failed fetch is skipped, not replaced with fake data.
- On `/`, click **Enable alerts** to show toast, sound and browser notification.
- On `/map`, switch Satellite / Light / Offline and toggle **Altitude view**.
- On `/ops`, show utilisation, busy level and the Flink rolling-load chart.
- Finish with `v_flink_check` showing zero difference.
- Open Superset and show that the same views power an independent BI dashboard without any write access.

### Optional DLQ demonstration

This deliberately sends bad messages, so run it only for the DLQ slide:

```powershell
python -m scripts.send_bad_messages
python -m scripts.read_dlq
```

---

## 8. What “good” looks like

| Check | Expected result |
|---|---|
| `python -m pytest -q` | 32 passed, 1 skipped |
| `pipeline_events` source | Only `live` |
| `dlq_events` | 0 during the normal live run |
| Pages and APIs | All return HTTP 200 |
| Flink job | `RUNNING` in `http://localhost:8081` |
| `v_flink_check` difference | 0 |
| Superset | `/health` returns 200; dashboard has 17 charts with data |
| Flights / weather / positions | Live values from AviationStack / METAR / ADS-B |

---

## 9. Where to look in the code

| Topic | File |
|---|---|
| Settings and ports | `config.py` |
| Live source rules | `common/airport_transform.py` |
| Producers | `producers/flight_producer.py`, `weather_producer.py`, `positions_producer.py` |
| Consumers | `consumers/consumer_public.py`, `consumer_ops.py` |
| Shared Kafka loop and DLQ | `common/consumer_common.py` |
| Tables and views | `db/setup_airport_db.py` |
| Flink job | `flink_runway_job.py` |
| Web app | `web/web_dashboard.py` |
| Front-end pages | `web/templates/`, `web/static/` |
| Superset service | `docker/superset/`, `docker-compose.yml` |
| Superset setup | `scripts/setup_superset_db.py`, `scripts/setup_superset.py` |
| Tests | `tests/test_airport.py` |
