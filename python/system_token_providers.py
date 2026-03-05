#!/usr/bin/env python3
"""
Free data-source providers for system token bot.

All providers in this module are intended to use free/public endpoints
(without paid API plans).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

import requests


class ProviderError(Exception):
    """Raised when provider fetch/parsing fails."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def weather_openmeteo(params: Dict[str, Any], timeout: int = 20) -> Dict[str, Any]:
    latitude = params.get("latitude")
    longitude = params.get("longitude")
    timezone_name = params.get("timezone", "UTC")

    if latitude is None or longitude is None:
        raise ProviderError("weather_openmeteo requires latitude and longitude")

    response = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": latitude,
            "longitude": longitude,
            "timezone": timezone_name,
            "current": ",".join(
                [
                    "temperature_2m",
                    "relative_humidity_2m",
                    "apparent_temperature",
                    "precipitation",
                    "weather_code",
                    "wind_speed_10m",
                ]
            ),
        },
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()

    current = payload.get("current") or {}

    return {
        "kind": "kv.weather.v1",
        "provider": "openmeteo",
        "fetched_at": _now_iso(),
        "location": {
            "latitude": payload.get("latitude"),
            "longitude": payload.get("longitude"),
            "timezone": payload.get("timezone"),
            "elevation": payload.get("elevation"),
        },
        "observed_at": current.get("time"),
        "data": {
            "temperature_c": current.get("temperature_2m"),
            "humidity_pct": current.get("relative_humidity_2m"),
            "apparent_temperature_c": current.get("apparent_temperature"),
            "precipitation_mm": current.get("precipitation"),
            "weather_code": current.get("weather_code"),
            "wind_speed_kmh": current.get("wind_speed_10m"),
        },
        "raw_units": payload.get("current_units"),
    }


def airquality_openmeteo(params: Dict[str, Any], timeout: int = 20) -> Dict[str, Any]:
    latitude = params.get("latitude")
    longitude = params.get("longitude")
    timezone_name = params.get("timezone", "UTC")

    if latitude is None or longitude is None:
        raise ProviderError("airquality_openmeteo requires latitude and longitude")

    response = requests.get(
        "https://air-quality-api.open-meteo.com/v1/air-quality",
        params={
            "latitude": latitude,
            "longitude": longitude,
            "timezone": timezone_name,
            "current": ",".join(
                [
                    "european_aqi",
                    "pm10",
                    "pm2_5",
                    "carbon_monoxide",
                    "nitrogen_dioxide",
                    "ozone",
                    "sulphur_dioxide",
                    "uv_index",
                ]
            ),
        },
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()

    current = payload.get("current") or {}

    return {
        "kind": "kv.airquality.v1",
        "provider": "openmeteo",
        "fetched_at": _now_iso(),
        "location": {
            "latitude": payload.get("latitude"),
            "longitude": payload.get("longitude"),
            "timezone": payload.get("timezone"),
        },
        "observed_at": current.get("time"),
        "data": {
            "european_aqi": current.get("european_aqi"),
            "pm10": current.get("pm10"),
            "pm2_5": current.get("pm2_5"),
            "carbon_monoxide": current.get("carbon_monoxide"),
            "nitrogen_dioxide": current.get("nitrogen_dioxide"),
            "ozone": current.get("ozone"),
            "sulphur_dioxide": current.get("sulphur_dioxide"),
            "uv_index": current.get("uv_index"),
        },
        "raw_units": payload.get("current_units"),
    }


def fx_frankfurter(params: Dict[str, Any], timeout: int = 20) -> Dict[str, Any]:
    base = str(params.get("base", "EUR")).upper()

    targets_param = params.get("targets")
    targets: List[str]
    if isinstance(targets_param, str):
        targets = [v.strip().upper() for v in targets_param.split(",") if v.strip()]
    elif isinstance(targets_param, list):
        targets = [str(v).strip().upper() for v in targets_param if str(v).strip()]
    else:
        targets = ["USD"]

    if not targets:
        raise ProviderError("fx_frankfurter requires at least one target currency")

    response = requests.get(
        "https://api.frankfurter.app/latest",
        params={
            "from": base,
            "to": ",".join(targets),
        },
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()

    return {
        "kind": "kv.fx.v1",
        "provider": "frankfurter",
        "fetched_at": _now_iso(),
        "base": payload.get("base", base),
        "rate_date": payload.get("date"),
        "rates": payload.get("rates") or {},
    }


def calendar_nagerdate(params: Dict[str, Any], timeout: int = 20) -> Dict[str, Any]:
    country = str(params.get("country_code", "SE")).upper()
    year = int(params.get("year", datetime.now(timezone.utc).year))
    horizon_days = int(params.get("horizon_days", 60))

    response = requests.get(
        f"https://date.nager.at/api/v3/PublicHolidays/{year}/{country}",
        timeout=timeout,
    )
    response.raise_for_status()
    holidays = response.json() or []

    today = datetime.now(timezone.utc).date()

    upcoming = []
    for holiday in holidays:
        date_value = holiday.get("date")
        if not date_value:
            continue
        try:
            holiday_date = datetime.strptime(date_value, "%Y-%m-%d").date()
        except ValueError:
            continue

        delta = (holiday_date - today).days
        if 0 <= delta <= horizon_days:
            upcoming.append(
                {
                    "date": date_value,
                    "name": holiday.get("name"),
                    "local_name": holiday.get("localName"),
                    "country_code": holiday.get("countryCode"),
                    "global": holiday.get("global"),
                    "counties": holiday.get("counties"),
                    "types": holiday.get("types"),
                }
            )

    return {
        "kind": "kv.calendar.v1",
        "provider": "nagerdate",
        "fetched_at": _now_iso(),
        "country_code": country,
        "year": year,
        "upcoming_window_days": horizon_days,
        "upcoming_holidays": upcoming,
    }


PROVIDERS = {
    "weather_openmeteo": weather_openmeteo,
    "airquality_openmeteo": airquality_openmeteo,
    "fx_frankfurter": fx_frankfurter,
    "calendar_nagerdate": calendar_nagerdate,
}
