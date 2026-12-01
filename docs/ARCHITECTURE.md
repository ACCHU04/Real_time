# System Architecture

## Diagram
```mermaid
flowchart TB
  subgraph SRC["Sources"]
    AS["AviationStack API<br/>AVIATIONSTACK_KEY"]
    MW["aviationweather.gov METAR<br/>no key"]
    AD["adsb.lol ADS-B<br/>no key"]
    SIM["common/offline_data.py<br/>explicit --offline only"]
  end
  subgraph PR["Producers"]
    FP["producers/flight_producer.py --loop"]
    WP["producers/weather_producer.py --loop"]
    PP["producers/positions_producer.py --loop"]
  end
  subgraph K["Kafka · KRaft · localhost:9094"]
    T1["flights.raw"]
    T2["weather.raw"]
    T3["positions.raw"]
    DLQT["airport.dlq"]
  end
  subgraph PROC["Processing"]
    CP["consumers/consumer_public.py<br/>public_board_group"]
    CO["consumers/consumer_ops.py<br/>ops_control_group"]
    FL["flink_runway_job.py<br/>flink_runway_group"]
  end
  subgraph DB[("PostgreSQL flight_db")]
    TBL["public_* · ops_* · aircraft_positions<br/>position_history · flink_*<br/>pipeline_events · dlq_events"]
    V["22 SQL views"]
    RO["dashboard_ro<br/>SELECT-only"]
    TBL --> V --> RO
  end
  subgraph UI["Flask web/web_dashboard.py :5000"]
    PUB["/ public board · 30 s"]
    OPS["/ops operations · 30 s"]
    MAP["/map live map · 5 s"]
  end

  AS --> FP; SIM -. "--offline" .-> FP
  MW --> WP; SIM -. "--offline" .-> WP
  AD --> PP; SIM -. "--offline" .-> PP
  FP --> T1; WP --> T2; PP --> T3
  T1 --> CP; T2 --> CP; T3 --> CP
  T1 --> CO; T2 --> CO
  T1 --> FL
  CP --> TBL; CO --> TBL; FL --> TBL
  CP -. invalid .-> DLQT; CO -. invalid .-> DLQT
  DLQT --> TBL
  RO --> PUB; RO --> OPS; RO --> MAP
```

## Components and responsibilities
- **Sources / producers:** flight status events (AviationStack), METAR reports and ADS-B
  position snapshots. Topics are created by `flight_producer.create_topics()`. In the live
  run all three producers are strict: a failed API fetch retries or skips the cycle rather
  than mixing `common/offline_data.py` into the dashboard. The simulator is used only with
  an explicit `--offline` flag (or no `AVIATIONSTACK_KEY` for flights).
- **Kafka:** three event topics plus a dead-letter topic, broker at `localhost:9094`
  (`kafka:9092` inside Docker).
- **Consumers:** independent groups so both receive all flight and weather events; the public
  consumer also stores live positions. Validation, transformation, DB write and offset commit
  happen in that order (at-least-once); bad messages go to the DLQ topic and `dlq_events`.
- **Apache Flink:** a third consumer group keeps one row of state per flight, so repeated or
  late events are counted once. It writes 5-minute runway buckets and hourly movement/delay
  aggregates to PostgreSQL through JDBC upserts.
- **PostgreSQL:** raw domain tables plus 22 views; the dashboard logs in as `dashboard_ro`,
  which can only read those views.
- **Web dashboard:** Flask pages and JSON endpoints; Chart.js/Leaflet assets are bundled
  locally; a built-in base map is used when map tiles cannot be downloaded.

## Ports
| Service | Host port |
|---|---|
| PostgreSQL | `5434` here (`${PG_HOST_PORT:-5432}` in compose) |
| Kafka broker | `9094` |
| Flink UI | `8081` |
| Dashboard | `5000` |

## Reliability notes
- Upserts are keyed by flight id / observation time / aircraft and guarded by `emitted_at`
  or `seen_at`, so an older event never overwrites a newer one.
- `pipeline_events` records validate/transform/store timings and end-to-end lag.
- Map trails are pruned to 15 minutes of position history.
- Assumptions: segregated runways (arrivals on the north runway, departures on the south),
  capacity of 30 movements/runway/hour as a planning figure.
