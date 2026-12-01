# Project Plan — Real-Time Flight & Weather Dashboard (BLR)

## Objective
Acquire flight movements, schedules and weather data for Kempegowda International Airport
(BLR / VOBL), transform and stream it through Kafka, and expose key real-time metrics through
a dashboard for (a) the general public and (b) flight operations. Demonstrate the complete
system live, including Apache Flink runway metrics.

## Deliverables
| Assignment item | Where it is satisfied |
|---|---|
| Project plan | This document |
| System architecture diagram | `docs/ARCHITECTURE.md` |
| Data transformation | `common/airport_transform.py`, `common/consumer_common.py`; documented in `docs/METRICS_AND_TRANSFORMATIONS.md` |
| Metric definitions | `docs/METRICS_AND_TRANSFORMATIONS.md`, SQL views in `db/setup_airport_db.py` |
| End-to-end system | `docker-compose.yml`, `producers/`, `consumers/`, `flink_runway_job.py`, `web/web_dashboard.py` |
| Final presentation with live dashboard | `docs/PRESENTATION.md`; run commands below |
| Code orientation | `docs/CODE_MAP.md` (folders, responsibilities, where to look) |

## Phases
1. **Requirements & design** — audiences, metric catalogue, architecture, acceptance criteria.
2. **Environment & infrastructure** — Python dependencies, PostgreSQL 16, Kafka 3.9 (KRaft).
3. **Transformation & storage** — validation, IST/time and unit normalization, derived fields,
   idempotent upserts, DLQ, tables and 22 SQL views, read-only dashboard role.
4. **Streaming & Flink** — three producers, two consumer groups, Flink job with per-flight keyed
   state and JDBC upsert sinks.
5. **Dashboard** — public board `/`, operations `/ops`, live map `/map` with 30 s / 30 s / 5 s refresh.
6. **Verification & presentation** — pytest, API checks, pipeline health, DLQ test, live demo.

## Acceptance criteria
- Public sees arrivals/departures, expected times, gates, status, on-time %, weather and advisory.
- Operations sees runway and airport utilisation, busy level, capacity vs demand, delays, runway
  sequence, aviation weather and the Flink rolling load.
- All three pages and their JSON endpoints refresh automatically and show live database values.
- Duplicate/late events do not change results; invalid messages are sent to `airport.dlq`.
- Flink hourly counts reconcile with SQL counts (`v_flink_check`).

## Run book (Windows PowerShell)
```powershell
python -m pip install -r requirements.txt
# Start Docker Desktop if the engine is not running.
$env:PG_HOST_PORT = '5434'          # only needed if host port 5432 is occupied
docker compose up -d
$env:PG_DSN = 'postgresql://flight:flight@localhost:5434/flight_db'
python -m db.setup_airport_db

python -m producers.weather_producer --loop
python -m producers.flight_producer --loop   # AVIATIONSTACK_KEY in .env -> live-only flights
python -m producers.positions_producer --loop
python -m consumers.consumer_public
python -m consumers.consumer_ops

docker compose --profile flink up -d --build   # Flink UI: http://localhost:8081
$env:DASHBOARD_DSN = 'postgresql://dashboard_ro:dashboard_ro@localhost:5434/flight_db'
python -m web.web_dashboard        # http://localhost:5000

python -m pytest -v
```
`docker-compose.yml` maps `${PG_HOST_PORT:-5432}:5432`; with no override the project uses
the default 5432. The 5434 override was used in this environment because a pre-existing
native PostgreSQL process owns host port 5432.

## Verification performed
- `pytest -v`: 32 passed, 1 skipped (the Flink test requires local PyFlink + Java).
- Final live run: 211 rows in each consumer flight store, 48 live METAR reports, 20 ADS-B
  aircraft; `pipeline_events` contains only `source='live'` rows (flights, weather, positions).
- `/`, `/ops`, `/map`, `/api/public`, `/api/ops`, `/api/positions` all returned HTTP 200.
- Live sources: AviationStack flights (key in `.env`), aviationweather.gov METAR and adsb.lol
  ADS-B. A failed fetch retries or skips the cycle; no simulator data is mixed into the live
  pipeline (`--offline` is the only simulator path).
- Flink: image built, job RUNNING (`http://localhost:8081`), and `v_flink_check` showed zero
  Flink-vs-SQL difference.
- Dead-letter path: two deliberately invalid events produced four DLQ records (public + ops).
- Environment note: host port 5432 was occupied by a pre-existing native PostgreSQL, so
  `${PG_HOST_PORT}=5434` and the matching Python DSNs were used. Docker's WSL data was moved to
  `D:\DockerData\wsl` with a junction at the original C: path because C: was nearly full.
