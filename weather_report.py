#!/usr/bin/env python3
"""weather_report.py -- current weather and a short forecast, from the terminal.

Data comes from Open-Meteo (https://open-meteo.com), which asks for no API key
and no account, so the script runs on a bare Python 3.9+ with nothing installed.

    python3 weather_report.py                    # Uyo, Nigeria
    python3 weather_report.py -c "Lagos"
    python3 weather_report.py -c "London" -u imperial --days 7 --hours 12
    python3 weather_report.py -c "Abuja" --json
    python3 weather_report.py -c "Accra" --save accra.md
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Any

__version__ = "1.0.0"

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

USER_AGENT = f"weather-report/{__version__} (terminal script)"
DEFAULT_CITY = os.environ.get("WEATHER_CITY", "Uyo, Nigeria")
RULE = "-" * 62

CURRENT_FIELDS = (
    "temperature_2m",
    "relative_humidity_2m",
    "apparent_temperature",
    "dew_point_2m",
    "is_day",
    "precipitation",
    "weather_code",
    "cloud_cover",
    "pressure_msl",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "visibility",
    "uv_index",
)

HOURLY_FIELDS = (
    "temperature_2m",
    "precipitation_probability",
    "precipitation",
    "wind_speed_10m",
    "weather_code",
)

DAILY_FIELDS = (
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "precipitation_probability_max",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "wind_direction_10m_dominant",
    "sunrise",
    "sunset",
    "uv_index_max",
)

# WMO 4677 weather codes, as published by Open-Meteo.
WMO_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Rime fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    56: "Freezing drizzle",
    57: "Heavy freezing drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    66: "Freezing rain",
    67: "Heavy freezing rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Light showers",
    81: "Showers",
    82: "Violent showers",
    85: "Light snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Thunderstorm with heavy hail",
}

COMPASS = (
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
)


class WeatherError(RuntimeError):
    """Anything that stops a report from being produced."""


# --------------------------------------------------------------------------
# small pure helpers
# --------------------------------------------------------------------------

def compass(degrees: float) -> str:
    """Turn a bearing into the nearest 16-point compass direction."""
    return COMPASS[int((degrees % 360) / 22.5 + 0.5) % 16]


def describe(code: int | None) -> str:
    """Plain-English name for a WMO weather code."""
    if code is None:
        return "Unknown"
    return WMO_CODES.get(int(code), f"Code {code}")


def uv_band(index: float) -> str:
    if index < 3:
        return "low"
    if index < 6:
        return "moderate"
    if index < 8:
        return "high"
    if index < 11:
        return "very high"
    return "extreme"


def aqi_band(value: float) -> str:
    """European AQI bands, from the Copernicus/Open-Meteo scale."""
    if value <= 20:
        return "good"
    if value <= 40:
        return "fair"
    if value <= 60:
        return "moderate"
    if value <= 80:
        return "poor"
    if value <= 100:
        return "very poor"
    return "extremely poor"


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


class Units:
    """Metric everywhere internally; imperial only at the edge."""

    def __init__(self, imperial: bool = False) -> None:
        self.imperial = imperial
        self.name = "imperial" if imperial else "metric"

    def temperature(self, celsius: float | None) -> str:
        if celsius is None:
            return "--"
        value = celsius * 9 / 5 + 32 if self.imperial else celsius
        return f"{value:.1f} °{'F' if self.imperial else 'C'}"

    def speed(self, kmh: float | None) -> str:
        if kmh is None:
            return "--"
        value = kmh / 1.609344 if self.imperial else kmh
        return f"{value:.1f} {'mph' if self.imperial else 'km/h'}"

    def rain(self, mm: float | None) -> str:
        if mm is None:
            return "--"
        value = mm / 25.4 if self.imperial else mm
        return f"{value:.2f} {'in' if self.imperial else 'mm'}"

    def visibility(self, metres: float | None) -> str:
        if metres is None:
            return "--"
        km = metres / 1000
        return f"{km / 1.609344:.1f} mi" if self.imperial else f"{km:.1f} km"


# --------------------------------------------------------------------------
# talking to Open-Meteo
# --------------------------------------------------------------------------

def _get_json(url: str, params: dict[str, Any], timeout: float = 25) -> dict:
    query = urllib.parse.urlencode(
        {key: value for key, value in params.items() if value is not None}
    )
    request = urllib.request.Request(
        f"{url}?{query}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    host = urllib.parse.urlsplit(url).netloc
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise WeatherError(f"{host} returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise WeatherError(f"cannot reach {host}: {exc.reason}") from exc
    except (TimeoutError, ValueError) as exc:
        raise WeatherError(f"unreadable reply from {host}: {exc}") from exc


def geocode(place: str) -> dict:
    """Find a place by name and return its coordinates."""
    data = _get_json(
        GEOCODE_URL, {"name": place, "count": 1, "language": "en", "format": "json"}
    )
    hits = data.get("results") or []
    if not hits:
        raise WeatherError(f"no place called {place!r}; try a larger nearby town")
    hit = hits[0]
    parts: list[str] = []
    for part in (hit.get("name"), hit.get("admin1"), hit.get("country")):
        if part and part not in parts:
            parts.append(part)
    return {
        "label": ", ".join(parts),
        "latitude": hit["latitude"],
        "longitude": hit["longitude"],
        "timezone": hit.get("timezone") or "auto",
        "elevation": hit.get("elevation"),
        "country_code": hit.get("country_code"),
    }


def fetch_forecast(latitude: float, longitude: float, days: int) -> dict:
    return _get_json(
        FORECAST_URL,
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": ",".join(CURRENT_FIELDS),
            "hourly": ",".join(HOURLY_FIELDS),
            "daily": ",".join(DAILY_FIELDS),
            "timezone": "auto",
            "forecast_days": max(1, min(days, 16)),
            "wind_speed_unit": "kmh",
        },
    )


def fetch_air_quality(latitude: float, longitude: float) -> dict | None:
    """Air quality is a nice extra, never a reason to fail the report."""
    try:
        return _get_json(
            AIR_URL,
            {
                "latitude": latitude,
                "longitude": longitude,
                "current": "pm2_5,pm10,european_aqi",
                "timezone": "auto",
            },
        )
    except WeatherError:
        return None


# --------------------------------------------------------------------------
# the report itself
# --------------------------------------------------------------------------

@dataclass
class Report:
    place: dict
    forecast: dict
    air: dict | None
    units: Units

    # -- shortcuts ---------------------------------------------------------
    @property
    def current(self) -> dict:
        return self.forecast.get("current", {})

    @property
    def daily(self) -> dict:
        return self.forecast.get("daily", {})

    @property
    def hourly(self) -> dict:
        return self.forecast.get("hourly", {})

    @property
    def air_now(self) -> dict:
        return (self.air or {}).get("current", {})

    def hourly_slice(self, hours: int) -> list[dict]:
        """The next `hours` hourly entries, starting from the current hour."""
        times = self.hourly.get("time") or []
        if not times or hours <= 0:
            return []
        now = self.current.get("time") or times[0]
        start = next((i for i, t in enumerate(times) if t >= now), 0)
        rows = []
        for i in range(start, min(start + hours, len(times))):
            rows.append(
                {
                    "time": times[i],
                    "temperature_2m": self._at(self.hourly, "temperature_2m", i),
                    "precipitation_probability": self._at(
                        self.hourly, "precipitation_probability", i
                    ),
                    "precipitation": self._at(self.hourly, "precipitation", i),
                    "wind_speed_10m": self._at(self.hourly, "wind_speed_10m", i),
                    "weather_code": self._at(self.hourly, "weather_code", i),
                }
            )
        return rows

    @staticmethod
    def _at(block: dict, key: str, index: int):
        values = block.get(key) or []
        return values[index] if index < len(values) else None

    # -- renderers ---------------------------------------------------------
    def as_text(self, hours: int = 6, days: int = 5) -> str:
        u = self.units
        cur = self.current
        place = self.place
        lines: list[str] = []

        # header
        lines.append(place["label"])
        coord = f"{abs(place['latitude']):.2f}°{'N' if place['latitude'] >= 0 else 'S'} "
        coord += f"{abs(place['longitude']):.2f}°{'E' if place['longitude'] >= 0 else 'W'}"
        bits = [coord]
        if place.get("elevation") is not None:
            bits.append(f"{place['elevation']:.0f} m elevation")
        tz = self.forecast.get("timezone") or ""
        abbr = self.forecast.get("timezone_abbreviation") or ""
        if tz:
            bits.append(f"{tz} ({abbr})" if abbr else tz)
        lines.append(" · ".join(bits))

        observed = parse_time(cur["time"]) if cur.get("time") else None
        if observed:
            lines.append(observed.strftime("%A, %d %B %Y, %H:%M local"))
        lines.append("")

        # current conditions
        lines.append("  CONDITIONS")
        lines.append(f"  {RULE}")
        rows: list[tuple[str, str]] = []

        sky = describe(cur.get("weather_code"))
        if cur.get("is_day") == 0:
            sky += " (night)"
        rows.append(("Weather", sky))
        rows.append(("Temperature", u.temperature(cur.get("temperature_2m"))))
        rows.append(("Feels like", u.temperature(cur.get("apparent_temperature"))))
        rows.append(("Humidity", _pct(cur.get("relative_humidity_2m"))))
        rows.append(("Dew point", u.temperature(cur.get("dew_point_2m"))))
        rows.append(("Pressure (sea level)", _hpa(cur.get("pressure_msl"))))
        rows.append(("Wind", self._wind(cur)))
        rows.append(("Cloud cover", _pct(cur.get("cloud_cover"))))
        rows.append(("Rain (last hour)", u.rain(cur.get("precipitation"))))
        rows.append(("Visibility", u.visibility(cur.get("visibility"))))
        if cur.get("uv_index") is not None:
            rows.append(
                ("UV index", f"{cur['uv_index']:.1f} ({uv_band(cur['uv_index'])})")
            )
        air = self._air_line()
        if air:
            rows.append(("Air quality", air))

        for label, value in rows:
            lines.append(f"  {label:<24}{value}")

        sun = self._sun_line()
        if sun:
            lines.append("")
            lines.append(f"  {'Sun':<24}{sun}")

        # next hours
        upcoming = self.hourly_slice(hours)
        if upcoming:
            lines.append("")
            lines.append(f"  {'NEXT ' + str(len(upcoming)) + ' HOURS'}")
            lines.append(f"  {RULE}")
            lines.append(
                f"  {'Time':<7}{'Temp':>8}{'Rain':>9}{'Chance':>8}{'Wind':>10}  Sky"
            )
            for row in upcoming:
                lines.append(
                    f"  {row['time'][11:16]:<7}"
                    f"{u.temperature(row['temperature_2m']):>8}"
                    f"{u.rain(row['precipitation']):>9}"
                    f"{_pct(row['precipitation_probability']):>8}"
                    f"{u.speed(row['wind_speed_10m']):>10}"
                    f"  {describe(row['weather_code'])}"
                )

        # daily forecast
        daily = self.daily
        count = min(days, len(daily.get("time") or []))
        if count:
            lines.append("")
            lines.append(f"  {'FORECAST'}")
            lines.append(f"  {RULE}")
            lines.append(
                f"  {'Day':<13}{'Min':>8}{'Max':>8}{'Rain':>9}{'Chance':>8}"
                f"{'Wind':>10}  Sky"
            )
            for i in range(count):
                stamp = parse_time(daily["time"][i])
                lines.append(
                    f"  {stamp.strftime('%a %d %b'):<13}"
                    f"{u.temperature(self._at(daily, 'temperature_2m_min', i)):>8}"
                    f"{u.temperature(self._at(daily, 'temperature_2m_max', i)):>8}"
                    f"{u.rain(self._at(daily, 'precipitation_sum', i)):>9}"
                    f"{_pct(self._at(daily, 'precipitation_probability_max', i)):>8}"
                    f"{u.speed(self._at(daily, 'wind_speed_10m_max', i)):>10}"
                    f"  {describe(self._at(daily, 'weather_code', i))}"
                )

        lines.append("")
        lines.append("  Source: Open-Meteo (CC BY 4.0) · https://open-meteo.com")
        return "\n".join(lines)

    def _wind(self, cur: dict) -> str:
        speed = cur.get("wind_speed_10m")
        if speed is None:
            return "--"
        if speed < 1:
            text = "calm"
        else:
            bearing = cur.get("wind_direction_10m")
            if bearing is None:
                text = self.units.speed(speed)
            else:
                text = (
                    f"{self.units.speed(speed)} from {compass(bearing)} "
                    f"({bearing:.0f}°)"
                )
        gust = cur.get("wind_gusts_10m")
        if gust is not None and gust > (speed or 0) + 0.5:
            text += f", gusts {self.units.speed(gust)}"
        return text

    def _air_line(self) -> str:
        air = self.air_now
        if not air:
            return ""
        parts = []
        if air.get("pm2_5") is not None:
            parts.append(f"PM2.5 {air['pm2_5']:.1f} µg/m³")
        if air.get("pm10") is not None:
            parts.append(f"PM10 {air['pm10']:.1f} µg/m³")
        aqi = air.get("european_aqi")
        if aqi is not None:
            parts.append(f"EAQI {aqi:.0f} ({aqi_band(aqi)})")
        return " · ".join(parts)

    def _sun_line(self) -> str:
        daily = self.daily
        if not daily.get("sunrise"):
            return ""
        try:
            rise = parse_time(daily["sunrise"][0]).strftime("%H:%M")
            sets = parse_time(daily["sunset"][0]).strftime("%H:%M")
        except (KeyError, IndexError, ValueError):
            return ""
        return f"rises {rise}, sets {sets}"

    def as_markdown(self, hours: int = 6, days: int = 5) -> str:
        u = self.units
        cur = self.current
        place = self.place
        observed = parse_time(cur["time"]).strftime("%A, %d %B %Y, %H:%M") if cur.get("time") else ""
        lines = [f"# Weather in {place['label']}", ""]
        if observed:
            lines.append(f"*{observed} local · {u.name} units*")
            lines.append("")

        lines += ["## Now", "", "| Measure | Value |", "| --- | --- |"]
        lines.append(f"| Weather | {describe(cur.get('weather_code'))} |")
        lines.append(f"| Temperature | {u.temperature(cur.get('temperature_2m'))} |")
        lines.append(f"| Feels like | {u.temperature(cur.get('apparent_temperature'))} |")
        lines.append(f"| Humidity | {_pct(cur.get('relative_humidity_2m'))} |")
        lines.append(f"| Dew point | {u.temperature(cur.get('dew_point_2m'))} |")
        lines.append(f"| Pressure (sea level) | {_hpa(cur.get('pressure_msl'))} |")
        lines.append(f"| Wind | {self._wind(cur)} |")
        lines.append(f"| Cloud cover | {_pct(cur.get('cloud_cover'))} |")
        lines.append(f"| Rain (last hour) | {u.rain(cur.get('precipitation'))} |")
        lines.append(f"| Visibility | {u.visibility(cur.get('visibility'))} |")
        if cur.get("uv_index") is not None:
            lines.append(
                f"| UV index | {cur['uv_index']:.1f} ({uv_band(cur['uv_index'])}) |"
            )
        air = self._air_line()
        if air:
            lines.append(f"| Air quality | {air} |")

        upcoming = self.hourly_slice(hours)
        if upcoming:
            lines += ["", f"## Next {len(upcoming)} hours", ""]
            lines.append("| Time | Temp | Rain | Chance | Wind | Sky |")
            lines.append("| --- | --- | --- | --- | --- | --- |")
            for row in upcoming:
                lines.append(
                    f"| {row['time'][11:16]} "
                    f"| {u.temperature(row['temperature_2m'])} "
                    f"| {u.rain(row['precipitation'])} "
                    f"| {_pct(row['precipitation_probability'])} "
                    f"| {u.speed(row['wind_speed_10m'])} "
                    f"| {describe(row['weather_code'])} |"
                )

        daily = self.daily
        count = min(days, len(daily.get("time") or []))
        if count:
            lines += ["", f"## {count}-day forecast", ""]
            lines.append("| Day | Min | Max | Rain | Chance | Wind | Sky |")
            lines.append("| --- | --- | --- | --- | --- | --- | --- |")
            for i in range(count):
                stamp = parse_time(daily["time"][i])
                lines.append(
                    f"| {stamp.strftime('%a %d %b')} "
                    f"| {u.temperature(self._at(daily, 'temperature_2m_min', i))} "
                    f"| {u.temperature(self._at(daily, 'temperature_2m_max', i))} "
                    f"| {u.rain(self._at(daily, 'precipitation_sum', i))} "
                    f"| {_pct(self._at(daily, 'precipitation_probability_max', i))} "
                    f"| {u.speed(self._at(daily, 'wind_speed_10m_max', i))} "
                    f"| {describe(self._at(daily, 'weather_code', i))} |"
                )

        lines += ["", "---", "", "*Source: Open-Meteo (CC BY 4.0), https://open-meteo.com*", ""]
        return "\n".join(lines)

    def as_dict(self) -> dict:
        u = self.units
        cur = self.current
        factor = 9 / 5 if u.imperial else 1.0

        def temp(value):
            if value is None:
                return None
            return round(value * factor + (32 if u.imperial else 0), 1)

        def speed(value):
            if value is None:
                return None
            return round(value / 1.609344 if u.imperial else value, 1)

        def rain(value):
            if value is None:
                return None
            return round(value / 25.4 if u.imperial else value, 2)

        daily = self.daily
        days = [
            {
                "date": daily["time"][i],
                "min_temperature": temp(self._at(daily, "temperature_2m_min", i)),
                "max_temperature": temp(self._at(daily, "temperature_2m_max", i)),
                "precipitation": rain(self._at(daily, "precipitation_sum", i)),
                "precipitation_chance": self._at(
                    daily, "precipitation_probability_max", i
                ),
                "max_wind_speed": speed(self._at(daily, "wind_speed_10m_max", i)),
                "max_wind_gust": speed(self._at(daily, "wind_gusts_10m_max", i)),
                "wind_direction": (
                    compass(self._at(daily, "wind_direction_10m_dominant", i))
                    if self._at(daily, "wind_direction_10m_dominant", i) is not None
                    else None
                ),
                "sunrise": self._at(daily, "sunrise", i),
                "sunset": self._at(daily, "sunset", i),
                "conditions": describe(self._at(daily, "weather_code", i)),
            }
            for i in range(len(daily.get("time") or []))
        ]

        return {
            "place": self.place["label"],
            "latitude": self.place["latitude"],
            "longitude": self.place["longitude"],
            "timezone": self.forecast.get("timezone"),
            "observed_at": cur.get("time"),
            "units": u.name,
            "current": {
                "temperature": temp(cur.get("temperature_2m")),
                "feels_like": temp(cur.get("apparent_temperature")),
                "humidity": cur.get("relative_humidity_2m"),
                "dew_point": temp(cur.get("dew_point_2m")),
                "pressure_msl": cur.get("pressure_msl"),
                "wind_speed": speed(cur.get("wind_speed_10m")),
                "wind_gust": speed(cur.get("wind_gusts_10m")),
                "wind_direction": (
                    compass(cur["wind_direction_10m"])
                    if cur.get("wind_direction_10m") is not None
                    else None
                ),
                "cloud_cover": cur.get("cloud_cover"),
                "precipitation": rain(cur.get("precipitation")),
                "visibility": (
                    round(cur["visibility"] / 1000, 1)
                    if cur.get("visibility") is not None
                    else None
                ),
                "uv_index": cur.get("uv_index"),
                "conditions": describe(cur.get("weather_code")),
                "is_day": bool(cur.get("is_day", 1)),
            },
            "air_quality": {
                "pm2_5": self.air_now.get("pm2_5"),
                "pm10": self.air_now.get("pm10"),
                "european_aqi": self.air_now.get("european_aqi"),
                "band": (
                    aqi_band(self.air_now["european_aqi"])
                    if self.air_now.get("european_aqi") is not None
                    else None
                ),
            }
            if self.air_now
            else None,
            "daily": days,
            "source": "Open-Meteo (CC BY 4.0)",
        }


def _pct(value: float | None) -> str:
    return f"{value:.0f} %" if value is not None else "--"


def _hpa(value: float | None) -> str:
    return f"{value:.1f} hPa" if value is not None else "--"


def build_report(
    place: str | None,
    latitude: float | None,
    longitude: float | None,
    days: int,
    units: Units,
) -> Report:
    if latitude is not None and longitude is not None:
        spot = {
            "label": place or f"{latitude:.2f}, {longitude:.2f}",
            "latitude": latitude,
            "longitude": longitude,
        }
    else:
        spot = geocode(place or DEFAULT_CITY)

    forecast = fetch_forecast(spot["latitude"], spot["longitude"], days)
    air = fetch_air_quality(spot["latitude"], spot["longitude"])
    return Report(place=spot, forecast=forecast, air=air, units=units)


# --------------------------------------------------------------------------
# command line
# --------------------------------------------------------------------------

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="weather_report.py",
        description="Current weather and a short forecast, without an API key.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  weather_report.py\n"
            "  weather_report.py -c London -u imperial\n"
            "  weather_report.py -c Abuja --hours 12 --days 7\n"
            "  weather_report.py -c Accra --save accra.md\n"
        ),
    )
    parser.add_argument("-c", "--city", default=None,
                        help=f"place name (default: {DEFAULT_CITY!r})")
    parser.add_argument("--lat", type=float, default=None,
                        help="latitude, used with --lon to skip geocoding")
    parser.add_argument("--lon", type=float, default=None,
                        help="longitude, used with --lat")
    parser.add_argument("-u", "--units", choices=("metric", "imperial"),
                        default="metric", help="units to report (default: metric)")
    parser.add_argument("--hours", type=int, default=6,
                        help="hours of hourly detail, 0 to hide (default: 6)")
    parser.add_argument("--days", type=int, default=5,
                        help="days of daily forecast, 1-16 (default: 5)")
    parser.add_argument("--json", action="store_true",
                        help="print JSON instead of a table")
    parser.add_argument("--save", metavar="PATH", default=None,
                        help="also write the report (.txt, .md or .json)")
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    if (args.lat is None) != (args.lon is None):
        parser.error("--lat and --lon must be given together")
    if args.lat is not None and not -90 <= args.lat <= 90:
        parser.error("--lat must be between -90 and 90")
    if args.lon is not None and not -180 <= args.lon <= 180:
        parser.error("--lon must be between -180 and 180")
    if args.days < 1:
        parser.error("--days must be at least 1")
    if args.hours < 0:
        parser.error("--hours cannot be negative")
    return args


def render(report: Report, args: argparse.Namespace) -> str:
    if args.json:
        return json.dumps(report.as_dict(), indent=2, ensure_ascii=False)
    return report.as_text(hours=args.hours, days=args.days)


def save(path: str, report: Report, args: argparse.Namespace) -> None:
    suffix = os.path.splitext(path)[1].lower()
    if suffix == ".json":
        body = json.dumps(report.as_dict(), indent=2, ensure_ascii=False)
    elif suffix in (".md", ".markdown"):
        body = report.as_markdown(hours=args.hours, days=args.days)
    else:
        body = report.as_text(hours=args.hours, days=args.days)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(body if body.endswith("\n") else body + "\n")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = build_report(
            place=args.city,
            latitude=args.lat,
            longitude=args.lon,
            days=args.days,
            units=Units(imperial=args.units == "imperial"),
        )
    except WeatherError as exc:
        print(f"weather_report: {exc}", file=sys.stderr)
        return 1

    print(render(report, args))

    if args.save:
        try:
            save(args.save, report, args)
        except OSError as exc:
            print(f"weather_report: could not save {args.save}: {exc}", file=sys.stderr)
            return 1
        print(f"\nSaved to {os.path.abspath(args.save)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
