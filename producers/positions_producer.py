"""Producer 3: live aircraft positions around BLR -> Kafka topic positions.raw.

    python -m producers.positions_producer            # one snapshot
    python -m producers.positions_producer --loop     # a snapshot every POSITIONS_POLL_SECONDS (10 s)
    python -m producers.positions_producer --offline  # skip adsb.lol, use the position simulator

Positions come from adsb.lol (community ADS-B receivers, no API key): every aircraft
within POSITIONS_RADIUS_NM of the airport. Each message is one snapshot of all of them.
In the default live mode a failed fetch skips the snapshot; no simulator data is ever
published. Use --offline explicitly to place simulated flights on their approach and
climb-out paths.
"""
import argparse
import json
import logging
import time
import uuid
from datetime import datetime, timezone

import requests

import config
from producers.flight_producer import create_topics, make_producer
from common.offline_data import positions_at

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("producer.positions")


def fetch_live():
    url = config.ADSB_URL.format(lat=config.AIRPORT["lat"], lon=config.AIRPORT["lon"],
                                 radius=config.POSITIONS_RADIUS_NM)
    res = requests.get(url, timeout=config.API_TIMEOUT)
    res.raise_for_status()
    body = res.json()
    # keep only aircraft that report a position
    return [a for a in body.get("ac", []) if "lat" in a and "lon" in a]


def publish(producer, use_api):
    now = datetime.now(timezone.utc)
    if not use_api:
        source = "offline"
        aircraft = positions_at(now)
    else:
        try:
            aircraft, source = fetch_live(), "live"
        except (requests.RequestException, ValueError) as e:
            log.error("adsb.lol fetch failed (%s); skipping snapshot "
                      "(offline fallback disabled)", type(e).__name__)
            return False
    event = {
        "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"BLR-positions/{now.isoformat()}")),
        "emitted_at": now.isoformat(),
        "snapshot_time": now.isoformat(),
        "source": source,
        "aircraft": aircraft,
    }
    producer.produce(config.TOPIC_POSITIONS, key=b"BLR", value=json.dumps(event).encode())
    if producer.flush(10):
        raise RuntimeError("snapshot was not delivered")
    log.info("snapshot (%s): %d aircraft near %s", source, len(aircraft), config.AIRPORT["iata"])
    return source == "live"


def main():
    parser = argparse.ArgumentParser(description="Publish aircraft positions around BLR to Kafka")
    parser.add_argument("--loop", action="store_true", help="repeat every POSITIONS_POLL_SECONDS")
    parser.add_argument("--offline", action="store_true", help="use the position simulator only")
    args = parser.parse_args()

    create_topics()
    producer = make_producer()
    try:
        while True:
            try:
                live = publish(producer, not args.offline)
            except RuntimeError as e:
                log.error("Kafka delivery failed (%s); skipping snapshot", e)
                live = False
                if not args.loop:
                    raise
            if not live and not args.loop:
                raise SystemExit("live ADS-B fetch failed; refusing offline fallback")
            if not args.loop:
                break
            time.sleep(config.POSITIONS_POLL_SECONDS)
    except KeyboardInterrupt:
        log.info("stopped")


if __name__ == "__main__":
    main()
