# weather-report

A terminal weather report for any town: temperature, wind, humidity, rain,
pressure, visibility, UV, air quality, plus the next few hours and the next
few days. One file, standard library only, no API key.

```bash
python3 weather_report.py -c "Uyo"
```

```
Uyo, Akwa Ibom State, Nigeria
5.05°N 7.93°E · 45 m elevation · Africa/Lagos (GMT+1)
Wednesday, 02 December 2026, 14:30 local

  CONDITIONS
  --------------------------------------------------------------
  Weather                 Clear sky
  Temperature             33.1 °C
  Feels like              37.2 °C
  Humidity                49 %
  Dew point               20.8 °C
  Pressure (sea level)    1009.5 hPa
  Wind                    4.7 km/h from SSW (208°), gusts 16.9 km/h
  Cloud cover             19 %
  Rain (last hour)        0.00 mm
  Visibility              16.7 km
  UV index                6.2 (high)
  Air quality             PM2.5 22.2 µg/m³ · PM10 55.5 µg/m³ · EAQI 46 (moderate)

  Sun                     rises 06:22, sets 18:13

  NEXT 6 HOURS
  --------------------------------------------------------------
  Time       Temp     Rain  Chance      Wind  Sky
  15:00   32.9 °C  0.00 mm    32 %  5.2 km/h  Mainly clear
  16:00   31.8 °C  0.00 mm    31 %  8.8 km/h  Partly cloudy
  ...

  FORECAST
  --------------------------------------------------------------
  Day               Min     Max     Rain  Chance      Wind  Sky
  Wed 02 Dec    24.0 °C 33.1 °C  0.00 mm    32 % 13.7 km/h  Partly cloudy
  Thu 03 Dec    24.2 °C 33.1 °C  0.70 mm    22 % 15.3 km/h  Light drizzle
  ...
```

## Quick start

Nothing to install. Python 3.9 or newer:

```bash
python3 weather_report.py                      # Uyo, Nigeria
python3 weather_report.py -c "Lagos"
python3 weather_report.py -c "London" -u imperial --days 7 --hours 12
python3 weather_report.py -c "Abuja" --json
python3 weather_report.py -c "Accra" --save accra.md
```

The default place is `Uyo, Nigeria`. Override it per run with `-c`, or set it
once:

```bash
export WEATHER_CITY="Port Harcourt"
```

## Options

| Flag | What it does |
| --- | --- |
| `-c`, `--city NAME` | place to report on (default `Uyo, Nigeria`) |
| `--lat`, `--lon` | coordinates, to skip geocoding (give both) |
| `-u`, `--units` | `metric` (default) or `imperial` |
| `--hours N` | hours of hourly detail, `0` to hide (default 6) |
| `--days N` | days of daily forecast, 1–16 (default 5) |
| `--json` | print JSON instead of a table |
| `--save PATH` | also write the report; `.txt`, `.md` or `.json` |
| `--version` | print the version |

`--save` picks the format from the file extension: `.md` gives a Markdown
document with tables, `.json` gives machine-readable output, anything else
gives the same plain text the terminal shows.

## What is measured

Current conditions: temperature, apparent ("feels like") temperature, humidity,
dew point, sea-level pressure, wind speed, direction, gusts, cloud cover,
rainfall, visibility, UV index and air quality (PM2.5, PM10, European AQI).
Hourly detail: temperature, rainfall, chance of rain, wind. Daily: minimum and
maximum temperature, total rain, chance of rain, maximum wind, sunrise and
sunset.

Wind direction is given both as a bearing and as a 16-point compass direction,
so `208°` reads as `SSW`. Air quality is fetched separately and simply left out
if that service is unreachable; it never blocks the report.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

34 checks, no network: compass rounding and wrap-around, unit conversion, UV
and AQI banding, hourly slicing, text/Markdown/JSON rendering, argument
validation and file saving.

## Data

Weather and air quality come from [Open-Meteo](https://open-meteo.com), which
is free for non-commercial use and needs no key. Place lookup uses their
geocoding API. Open-Meteo data is licensed CC BY 4.0, so the attribution line
is printed with every report — keep it there.

Forecasts are model output, not observations, so treat them as guidance
rather than measurement.
