# Final Presentation — Live Dashboard Walkthrough

## Suggested slides
1. **Title & problem** — public flight awareness vs. flight-control awareness at BLR.
2. **Architecture** — show `docs/ARCHITECTURE.md`: sources → Kafka → consumers + Flink → views → dashboard.
3. **Data acquisition** — AviationStack flights (API key), aviationweather.gov METAR and
   adsb.lol ADS-B (no keys); all three sources are live-only in the demo, with polling intervals.
4. **Transformation & data quality** — validation, IST conversion, METAR unit conversion,
   derived fields, idempotent upserts, DLQ and at-least-once offsets.
5. **Public metrics demo (`http://localhost:5000/`)** — arrivals/departures boards, expected
   times, gates, on-time %, delayed/cancelled counts, current weather, travel advisory, and
   the top-bar **Enable alerts** control (toast + optional sound + browser notification).
6. **Operations demo (`/ops`)** — runway/airport utilisation and busy level, capacity vs
   demand, delays by hour and airline, aviation weather/crosswind alerts, Flink rolling load
   and Flink-vs-SQL reconciliation.
7. **Live map demo (`/map`)** — satellite / light / offline layer switcher, Altitude view with
   altitude lift and shadow, arrival/departure corridors, aircraft within 60 km, flight phase,
   5-minute trails, approaching / just-departed tables, minutes to landing.
8. **Quality checks** — `pytest -v` results, pipeline-health panel, DLQ demonstration.
9. **Assumptions & limitations** — runway segregation, planning capacity model, API quotas,
   offline map fallback, Flink build requirements.
10. **Q&A** — commands in `README.md`/`docs/CODE_MAP.md` and screenshots in `assets/screenshots/dashboard/` and `assets/screenshots/terminal/`.

## Live demo script
```powershell
# Presenter terminal 1 (infrastructure)
$env:PG_HOST_PORT = '5434'
docker compose up -d
$env:PG_DSN = 'postgresql://flight:flight@localhost:5434/flight_db'
python -m db.setup_airport_db

# Presenter terminal 2-6 (streaming)
python -m producers.weather_producer --loop
python -m producers.flight_producer --loop
python -m producers.positions_producer --loop
python -m consumers.consumer_public
python -m consumers.consumer_ops

# Presenter terminal 7 (Flink, optional but recommended)
docker compose --profile flink up -d --build      # http://localhost:8081

# Presenter terminal 8 (dashboard)
$env:DASHBOARD_DSN = 'postgresql://dashboard_ro:dashboard_ro@localhost:5434/flight_db'
python -m web.web_dashboard                        # http://localhost:5000
```

During the demo:
- Point out that `/` refreshes every 30 s, `/ops` every 30 s and `/map` every 5 s.
- On `/map`, switch between Satellite / Light / Offline and toggle `Altitude view` to show altitude
  lift, ground shadow, arrival/departure corridors and pulsing final-approach markers.
- On `/`, click **Enable alerts** to show the top banner and chime. Browser sound requires this
  click; the sound toggle and toast can be used without granting desktop notification permission.
- Show live AviationStack, METAR and ADS-B source lines in the producer terminals; point out
  that a failed fetch is retried or skipped rather than replaced by simulator data. The
  simulator exists only for explicit `--offline` demos and never enters the live dashboard.
- Run `python -m scripts.send_bad_messages` then `python -m scripts.read_dlq` to show dead-letter handling.
- Show `v_pipeline_health` in the ops page and `v_flink_check` for Flink/SQL agreement.

## Cleanup
```powershell
docker compose --profile flink down
```
Keep the `pgdata` volume if the demo should be repeatable with existing data.
