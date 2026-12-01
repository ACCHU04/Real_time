# Data Transformation & Metric Definitions

All transformations live in `common/airport_transform.py`; both consumers import the same functions so
public and operations views agree.

## 1. Transformation rules

### Flights
| Stage | Rule |
|---|---|
| Validate | required fields (`flight_id`, flight/flight iata, airline, movement, origin/dest, status, schedule); movement is `ARR` or `DEP`; status belongs to that movement; all time fields parse |
| Normalise | ISO-8601 to timezone-aware **IST (Asia/Kolkata)**; naive values are treated as airport local time |
| Derive | `delay_min = (actual or est) - sched` in minutes (negative = early); `on_time = delay < 15`; delay band (`<15`, `15–29`, `30–59`, `60+`, `Cancelled`); `completed` from `Departed` / `Landed` / `Arrived` |
| Store | Upsert on `flight_id`; `WHERE existing.emitted_at <= EXCLUDED.emitted_at` prevents stale updates; public fields (gate, city, status) and ops fields (runway, aircraft, runway time, delay band) are separated |

### Weather (METAR)
| Stage | Rule |
|---|---|
| Validate | ICAO id, report time, temp, dew point, wind, visibility, QNH present; temp −30…55 °C; dew ≤ temp + 0.5; QNH 900–1100 hPa |
| Convert | knots → km/h (×1.852); statute miles → km (×1.609344); `6+` → 10 km; ceiling = lowest BKN/OVC/VV layer |
| Derive | relative humidity (Magnus), feels-like (BoM), condition text, FAA flight category (worse of visibility and ceiling), active runway end from wind, headwind/tailwind and crosswind via cos/sin, crosswind alert above 20 kt, capacity factor = category factor × 0.7 in thunderstorm, capacity = 30 × factor per runway |
| Store | Upsert keyed by observation time (`ON CONFLICT DO NOTHING`) |

### Aircraft positions (ADS-B)
| Stage | Rule |
|---|---|
| Validate | snapshot time, aircraft list, hex id, latitude/longitude in range |
| Convert | haversine distance and bearing from BLR; ICAO callsign → IATA flight number; ground/altitude/vertical-rate extraction |
| Filter & derive | keep aircraft within 60 km; phase `Arriving`, `Departing`, `Overflying` or `On ground` from altitude, climb rate and track relative to the airport bearing |
| Store | latest row per aircraft with a freshness guard; 15-minute history for 5-minute map trails |

### Quality and reliability
Invalid messages are written to `airport.dlq` and `dlq_events`; timings per stage go to
`pipeline_events`. Kafka offsets are committed only after the database transaction succeeds.

## 2. Metric dictionary

### General public
| Metric | Definition | View |
|---|---|---|
| Arrivals / departures next 60 min | not completed, not cancelled, expected time (est else sched) in `[now, now+60m]` | `v_public_summary` |
| On-time % (24 h) | completed flights with delay < 15 min ÷ completed flights in last 24 h | `v_public_summary` |
| Avg delay (24 h) | average of `greatest(delay_min,0)` for completed flights in last 24 h | `v_public_summary` |
| Delayed now / cancelled | status `Delayed`; cancelled with sched in `[now−24h, now+12h]` | `v_public_summary` |
| Arrivals / departures board | scheduled and expected time, origin/destination city, airline, status, terminal, gate, delay remark | `v_public_arrivals`, `v_public_departures` |
| Status mix next 3 h | counts by status for flights scheduled in the next 3 hours | `v_public_status_next3h` |
| Weather now | temperature, feels-like, humidity, wind km/h and compass, visibility, condition | `v_public_weather_now` |
| Travel advisory | thunderstorm → delays likely; IFR/LIFR → low visibility; crosswind > 20 kt → strong winds; rain → allow extra time; otherwise no disruption | `advisory()` |
| Aircraft near BLR | airborne count split into arriving / departing / overflying; minutes to landing = distance ÷ ground speed | `v_positions_summary`, `v_positions_now` |

### Flight operations
| Metric | Definition | View |
|---|---|---|
| Runway movements last 60 min | takeoffs + landings whose runway time is in the last hour, per runway and total | `v_ops_runways`, `v_ops_now` |
| Utilisation % and busy level | movements ÷ weather-adjusted capacity; Low < 50 ≤ Moderate < 75 ≤ High < 90 ≤ Saturated | `v_ops_runways`, `v_ops_now` |
| Capacity | 30 movements/runway/hour × category factor (VFR 1.0, MVFR 0.9, IFR 0.75, LIFR 0.6) × 0.7 with thunderstorm; airport = runways × per-runway | `ops_weather` |
| Hourly demand vs capacity | scheduled and actual movements per hour over the last 24 h and next 6 h | `v_ops_hourly` |
| Delays | average arrival/departure delay by hour, delay bands, airline on-time % and average delay, runway sequence next 2 h | `v_ops_hourly`, `v_ops_delay_buckets`, `v_ops_airlines`, `v_ops_upcoming` |
| Aviation weather | flight category, ceiling, visibility, wind/gust, active runway direction, headwind/crosswind with alert, QNH, raw METAR | `v_ops_now`, `v_ops_weather_history` |
| Flink rolling load | movements per runway in 5-minute buckets summed over trailing 60 minutes, shown over 12 hours with utilisation | `v_flink_runway_rolling`, `v_flink_now` |
| Flink hourly counts & reconciliation | movements, average delay and late flights per hour; Flink vs SQL difference | `v_flink_hourly`, `v_flink_check` |
| Pipeline health | events, average/max lag, processing ms and dead letters by consumer/topic/source | `v_pipeline_health` |

**Assumptions:** segregated runway use (arrivals north, departures south) and a planning capacity
of 30 movements per runway per hour; these are configurable in `config.py` and are not
airport-declared figures.
