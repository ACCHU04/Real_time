"""Producer 2: METAR weather reports for BLR (VOBL) -> Kafka topic weather.raw.

    python -m producers.weather_producer             # last 24 h of reports, then stop
    python -m producers.weather_producer --loop      # then keep checking every WEATHER_POLL_SECONDS
    python -m producers.weather_producer --offline   # skip the API, use the offline weather model

Reports come from aviationweather.gov (no API key). A report is sent only once. The
station code is the message key, so all reports go to one partition and stay in order;
the consumers also ignore a repeated observation time. In the default live mode a
failed API fetch is retried and then the cycle is skipped; no simulator data is ever
published. Use --offline explicitly to force the offline weather model.
"""
import argparse
import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

import requests

import config
from producers.flight_producer import create_topics, make_producer
from common.offline_data import metar_at

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("producer.weather")

LIVE_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 2
STARTUP_DELIVERY_ATTEMPTS = 20
STARTUP_RETRY_DELAY_SECONDS = 5


def fetch_live(hours):
    res = requests.get(config.METAR_URL, timeout=config.API_TIMEOUT, params={
        "ids": config.AIRPORT["icao"], "format": "json", "hours": hours})
    res.raise_for_status()
    reports = res.json()
    if not reports:
        raise ValueError("no METAR returned")
    for m in reports:                                   # the API gives reportTime with ".000Z"
        m["reportTime"] = m["reportTime"].replace(".000Z", "Z")
    return sorted(reports, key=lambda m: m["reportTime"])


def fetch_offline(hours):
    now = datetime.now(timezone.utc)
    return [metar_at(now - timedelta(minutes=30 * i)) for i in range(hours * 2, -1, -1)]


def publish(producer, sent, hours, offline=False):
    if offline:
        source = "offline"
        reports = fetch_offline(hours)
    else:
        source = "live"
        reports = None
        for attempt in range(1, LIVE_ATTEMPTS + 1):
            try:
                reports = fetch_live(hours)
                break
            except (requests.RequestException, KeyError, ValueError) as e:
                log.warning("METAR fetch attempt %d/%d failed (%s)",
                            attempt, LIVE_ATTEMPTS, type(e).__name__)
                if attempt < LIVE_ATTEMPTS:
                    time.sleep(RETRY_DELAY_SECONDS)
        if reports is None:
            log.error("METAR live fetch failed after %d attempts; skipping cycle "
                      "(offline fallback disabled)", LIVE_ATTEMPTS)
            return False

    new = [m for m in reports if m["reportTime"] not in sent]
    for m in new:
        event = {
            "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"VOBL/{m['reportTime']}")),
            "emitted_at": datetime.now(timezone.utc).isoformat(),
            "source": source,
            "metar": m,
        }
        producer.produce(config.TOPIC_WEATHER, key=m["icaoId"].encode(), value=json.dumps(event).encode())
    if producer.flush(30):
        raise RuntimeError("some messages were not delivered")
    # Only mark reports sent after Kafka confirms delivery, so an outage can be retried.
    for m in new:
        sent.add(m["reportTime"])
    if new:
        log.info("published %d report(s) (%s); latest: %s", len(new), source, new[-1]["rawOb"])
    else:
        log.info("no new report (%s)", source)
    return True


def main():
    parser = argparse.ArgumentParser(description="Publish BLR METAR reports to Kafka")
    parser.add_argument("--loop", action="store_true", help="repeat every WEATHER_POLL_SECONDS")
    parser.add_argument("--offline", action="store_true", help="use the offline weather model only")
    args = parser.parse_args()

    create_topics()
    producer = make_producer()
    sent = set()
    try:
        ok = False
        last_delivery_error = None
        for attempt in range(1, STARTUP_DELIVERY_ATTEMPTS + 1):
            try:
                ok = publish(producer, sent, 24, args.offline)
                break
            except RuntimeError as e:
                last_delivery_error = e
                log.error("Kafka delivery failed at startup (attempt %d/%d: %s)",
                          attempt, STARTUP_DELIVERY_ATTEMPTS, e)
                if attempt < STARTUP_DELIVERY_ATTEMPTS:
                    time.sleep(STARTUP_RETRY_DELAY_SECONDS)
        if not ok:
            if last_delivery_error:
                raise SystemExit(f"Kafka delivery failed at startup: {last_delivery_error}")
            raise SystemExit("live METAR fetch failed; refusing offline fallback")

        while args.loop:
            time.sleep(config.WEATHER_POLL_SECONDS)
            try:
                publish(producer, sent, 2, args.offline)
            except RuntimeError as e:
                log.error("Kafka delivery failed (%s); will retry next cycle", e)
    except KeyboardInterrupt:
        log.info("stopped")


if __name__ == "__main__":
    main()
