#!/usr/bin/env python3
"""
Location Trip Dummy (Oslo -> Trondheim by car)

Sends location packets to a key-value token using a fixed route from Oslo to
Trondheim. The next data point is sent after N hours (`--step-hours`).

Examples:
    # Real timing: send next point every 2 hours
    python location_trip_dummy.py --token kv.location.no.route.oslo-trondheim-car --step-hours 2

    # Fast test: send full route immediately (no waiting)
    python location_trip_dummy.py --token kv.location.no.route.oslo-trondheim-car --no-sleep

    # Dry run: print payloads only, no API calls
    python location_trip_dummy.py --token kv.location.no.route.oslo-trondheim-car --dry-run
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List

from keyvalue import KeyValueClient

API_URL = os.environ.get("API_URL", "https://key-value.co")

# Approximate route along E6, south -> north
ROUTE_POINTS: List[Dict[str, Any]] = [
    {"name": "Oslo", "latitude": 59.9139, "longitude": 10.7522},
    {"name": "Oslo Airport", "latitude": 60.1939, "longitude": 11.1004},
    {"name": "Hamar", "latitude": 60.7945, "longitude": 11.0680},
    {"name": "Lillehammer", "latitude": 61.1153, "longitude": 10.4662},
    {"name": "Ringebu", "latitude": 61.5298, "longitude": 10.1940},
    {"name": "Dombas", "latitude": 62.0758, "longitude": 9.1272},
    {"name": "Oppdal", "latitude": 62.5946, "longitude": 9.6925},
    {"name": "Berkak", "latitude": 62.8246, "longitude": 10.0013},
    {"name": "Storen", "latitude": 63.0394, "longitude": 10.2865},
    {"name": "Trondheim", "latitude": 63.4305, "longitude": 10.3951},
]

TOTAL_DISTANCE_KM_EST = 497.0


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_start_time(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)

    normalized = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "Invalid --start-at value. Use ISO format, e.g. 2026-03-05T09:00:00Z"
        ) from exc

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed.astimezone(timezone.utc)


def positive_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Must be a number") from exc

    if parsed < 0:
        raise argparse.ArgumentTypeError("Must be >= 0")

    return parsed


def build_payload(index: int, step_hours: float, trip_start: datetime) -> Dict[str, Any]:
    point = ROUTE_POINTS[index]
    observed_at = trip_start + timedelta(hours=step_hours * index)
    progress = 100.0 if len(ROUTE_POINTS) <= 1 else (index / (len(ROUTE_POINTS) - 1)) * 100.0

    prev_stop = ROUTE_POINTS[index - 1]["name"] if index > 0 else None
    next_stop = ROUTE_POINTS[index + 1]["name"] if index < len(ROUTE_POINTS) - 1 else None

    return {
        "kind": "kv.location.v1",
        "provider": "sdk.dummy.route",
        "route": {
            "name": "oslo-to-trondheim-by-car",
            "vehicle": "car",
            "from": ROUTE_POINTS[0]["name"],
            "to": ROUTE_POINTS[-1]["name"],
            "step_index": index,
            "step_number": index + 1,
            "step_count": len(ROUTE_POINTS),
            "hours_between_points": step_hours,
            "previous_stop": prev_stop,
            "current_stop": point["name"],
            "next_stop": next_stop,
            "progress_pct": round(progress, 2),
            "distance_km_est": round((progress / 100.0) * TOTAL_DISTANCE_KM_EST, 1),
        },
        "location": {
            "name": point["name"],
            "country_code": "NO",
            "latitude": point["latitude"],
            "longitude": point["longitude"],
            # GeoJSON order [lon, lat]
            "coordinates": [point["longitude"], point["latitude"]],
        },
        "observed_at": iso_utc(observed_at),
        "sent_at": iso_utc(datetime.now(timezone.utc)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Dummy route publisher: Oslo -> Trondheim",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--token", default=os.environ.get("KV_TOKEN"), help="KV token or kv.* key")
    parser.add_argument("--url", default=API_URL, help="Base URL (default: https://key-value.co)")
    parser.add_argument(
        "--step-hours",
        type=positive_float,
        default=1.0,
        help="Hours between consecutive route points (default: 1.0)",
    )
    parser.add_argument(
        "--start-at",
        default=None,
        help="Virtual start timestamp (ISO). Default: now UTC",
    )
    parser.add_argument(
        "--ttl",
        type=int,
        default=None,
        help="Optional TTL in seconds for each stored packet",
    )
    parser.add_argument(
        "--repeat",
        action="store_true",
        help="Loop route forever (Oslo -> Trondheim -> Oslo -> ...)",
    )
    parser.add_argument(
        "--no-sleep",
        action="store_true",
        help="Do not wait between points (for quick tests)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print payloads without sending to API",
    )

    args = parser.parse_args()

    if not args.token:
        print("Error: token is required (use --token or KV_TOKEN environment variable)", file=sys.stderr)
        return 1

    if args.step_hours == 0 and not args.no_sleep:
        print("Warning: --step-hours is 0, forcing --no-sleep behavior")
        args.no_sleep = True

    trip_start = parse_start_time(args.start_at)
    client = KeyValueClient(base_url=args.url, token=args.token, timeout=30)

    print("=== Location Trip Dummy ===")
    print(f"Token: {args.token}")
    print(f"URL: {args.url}")
    print(f"Route: {ROUTE_POINTS[0]['name']} -> {ROUTE_POINTS[-1]['name']}")
    print(f"Points: {len(ROUTE_POINTS)}")
    print(f"Step hours: {args.step_hours}")
    print(f"Mode: {'dry-run' if args.dry_run else 'live'}")
    print(f"Sleep: {'disabled' if args.no_sleep else 'enabled'}")
    print()

    trip_number = 0

    try:
        while True:
            trip_number += 1
            print(f"--- Trip {trip_number} ---")

            for idx, point in enumerate(ROUTE_POINTS):
                payload = build_payload(idx, args.step_hours, trip_start)

                if args.dry_run:
                    print(
                        f"[{idx + 1}/{len(ROUTE_POINTS)}] DRY-RUN {point['name']} "
                        f"({point['latitude']:.4f}, {point['longitude']:.4f}) "
                        f"observed_at={payload['observed_at']}"
                    )
                else:
                    result = client.store(payload, ttl=args.ttl)
                    version = result.get("version", "n/a")
                    print(
                        f"[{idx + 1}/{len(ROUTE_POINTS)}] Sent {point['name']} "
                        f"({point['latitude']:.4f}, {point['longitude']:.4f}) "
                        f"version={version}"
                    )

                is_last = idx == len(ROUTE_POINTS) - 1
                if not is_last and not args.no_sleep:
                    sleep_seconds = args.step_hours * 3600.0
                    next_stop = ROUTE_POINTS[idx + 1]["name"]
                    print(f"  waiting {args.step_hours}h before next point ({next_stop})...")
                    time.sleep(sleep_seconds)

            if not args.repeat:
                break

            # Start next loop after previous route ends.
            trip_start = trip_start + timedelta(hours=args.step_hours * len(ROUTE_POINTS))
            print()

    except KeyboardInterrupt:
        print("\nStopped by user")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
