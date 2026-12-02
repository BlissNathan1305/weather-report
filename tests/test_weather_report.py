"""Offline checks for weather_report.py -- no network, no API calls."""

import json
import os
import tempfile
import unittest
from argparse import Namespace

import weather_report as wr


def fixture_report(imperial=False):
    forecast = {
        "latitude": 5.05,
        "longitude": 7.93,
        "timezone": "Africa/Lagos",
        "timezone_abbreviation": "GMT+1",
        "current": {
            "time": "2026-12-02T14:30",
            "interval": 900,
            "temperature_2m": 33.1,
            "relative_humidity_2m": 49,
            "apparent_temperature": 37.2,
            "dew_point_2m": 20.8,
            "is_day": 1,
            "precipitation": 0.0,
            "weather_code": 0,
            "cloud_cover": 19,
            "pressure_msl": 1009.5,
            "wind_speed_10m": 4.7,
            "wind_direction_10m": 208,
            "wind_gusts_10m": 16.9,
            "visibility": 16700.0,
            "uv_index": 6.2,
        },
        "hourly": {
            "time": [
                "2026-12-02T13:00",
                "2026-12-02T14:00",
                "2026-12-02T15:00",
                "2026-12-02T16:00",
            ],
            "temperature_2m": [33.0, 33.1, 32.9, 31.8],
            "precipitation_probability": [10, 12, 32, 31],
            "precipitation": [0.0, 0.0, 0.0, 0.2],
            "wind_speed_10m": [4.0, 4.7, 5.2, 8.8],
            "weather_code": [0, 0, 1, 2],
        },
        "daily": {
            "time": ["2026-12-02", "2026-12-03", "2026-12-04"],
            "weather_code": [2, 51, 3],
            "temperature_2m_max": [33.1, 33.1, 33.2],
            "temperature_2m_min": [24.0, 24.2, 24.0],
            "precipitation_sum": [0.0, 0.7, 0.0],
            "precipitation_probability_max": [32, 22, 4],
            "wind_speed_10m_max": [13.7, 15.3, 12.9],
            "wind_gusts_10m_max": [30.6, 34.0, 25.0],
            "wind_direction_10m_dominant": [208, 200, 190],
            "sunrise": [
                "2026-12-02T06:22",
                "2026-12-03T06:22",
                "2026-12-04T06:23",
            ],
            "sunset": [
                "2026-12-02T18:13",
                "2026-12-03T18:13",
                "2026-12-04T18:13",
            ],
            "uv_index_max": [7.0, 6.0, 5.5],
        },
    }
    air = {
        "current": {
            "time": "2026-12-02T14:00",
            "pm2_5": 22.2,
            "pm10": 55.5,
            "european_aqi": 46,
        }
    }
    place = {
        "label": "Uyo, Akwa Ibom State, Nigeria",
        "latitude": 5.05,
        "longitude": 7.93,
        "elevation": 45,
    }
    return wr.Report(
        place=place,
        forecast=forecast,
        air=air,
        units=wr.Units(imperial=imperial),
    )


class TestCompass(unittest.TestCase):
    def test_cardinals(self):
        self.assertEqual(wr.compass(0), "N")
        self.assertEqual(wr.compass(90), "E")
        self.assertEqual(wr.compass(180), "S")
        self.assertEqual(wr.compass(270), "W")

    def test_rounding_to_nearest_point(self):
        self.assertEqual(wr.compass(208), "SSW")
        self.assertEqual(wr.compass(11.2), "N")
        self.assertEqual(wr.compass(22.5), "NNE")

    def test_wraps_past_360(self):
        self.assertEqual(wr.compass(360), "N")
        self.assertEqual(wr.compass(359), "N")
        self.assertEqual(wr.compass(-45), "NW")


class TestDescribe(unittest.TestCase):
    def test_known_codes(self):
        self.assertEqual(wr.describe(0), "Clear sky")
        self.assertEqual(wr.describe(95), "Thunderstorm")

    def test_unknown_code_is_labelled_not_hidden(self):
        self.assertEqual(wr.describe(123), "Code 123")
        self.assertEqual(wr.describe(None), "Unknown")


class TestBands(unittest.TestCase):
    def test_uv_boundaries(self):
        self.assertEqual(wr.uv_band(0), "low")
        self.assertEqual(wr.uv_band(2.9), "low")
        self.assertEqual(wr.uv_band(3), "moderate")
        self.assertEqual(wr.uv_band(6), "high")
        self.assertEqual(wr.uv_band(8), "very high")
        self.assertEqual(wr.uv_band(11), "extreme")

    def test_aqi_boundaries(self):
        self.assertEqual(wr.aqi_band(20), "good")
        self.assertEqual(wr.aqi_band(20.1), "fair")
        self.assertEqual(wr.aqi_band(46), "moderate")
        self.assertEqual(wr.aqi_band(61), "poor")
        self.assertEqual(wr.aqi_band(81), "very poor")
        self.assertEqual(wr.aqi_band(140), "extremely poor")


class TestUnits(unittest.TestCase):
    def test_metric(self):
        u = wr.Units()
        self.assertEqual(u.temperature(33.1), "33.1 °C")
        self.assertEqual(u.speed(4.7), "4.7 km/h")
        self.assertEqual(u.rain(0.7), "0.70 mm")
        self.assertEqual(u.visibility(16700.0), "16.7 km")

    def test_imperial(self):
        u = wr.Units(imperial=True)
        self.assertEqual(u.temperature(0), "32.0 °F")
        self.assertEqual(u.temperature(100), "212.0 °F")
        self.assertEqual(u.speed(1.609344), "1.0 mph")
        self.assertEqual(u.rain(25.4), "1.00 in")
        self.assertEqual(u.visibility(1609.344), "1.0 mi")

    def test_missing_values_do_not_crash(self):
        u = wr.Units()
        self.assertEqual(u.temperature(None), "--")
        self.assertEqual(u.speed(None), "--")
        self.assertEqual(u.rain(None), "--")
        self.assertEqual(u.visibility(None), "--")


class TestHourlySlice(unittest.TestCase):
    def test_starts_at_next_full_hour(self):
        # the report is stamped 14:30, so the next full hour is 15:00
        rows = fixture_report().hourly_slice(2)
        self.assertEqual([r["time"] for r in rows],
                         ["2026-12-02T15:00", "2026-12-02T16:00"])

    def test_clamps_to_available_data(self):
        self.assertEqual(len(fixture_report().hourly_slice(99)), 2)

    def test_zero_hours_is_empty(self):
        self.assertEqual(fixture_report().hourly_slice(0), [])


class TestTextRendering(unittest.TestCase):
    def setUp(self):
        self.text = fixture_report().as_text(hours=2, days=3)

    def test_header_carries_place_and_coordinates(self):
        self.assertIn("Uyo, Akwa Ibom State, Nigeria", self.text)
        self.assertIn("5.05°N 7.93°E", self.text)
        self.assertIn("Africa/Lagos (GMT+1)", self.text)

    def test_core_measurements_present(self):
        for needle in ("33.1 °C", "49 %", "1009.5 hPa", "SSW (208°)",
                       "16.9 km/h", "16.7 km", "6.2 (high)", "22.2 µg/m³"):
            self.assertIn(needle, self.text)

    def test_forecast_rows(self):
        self.assertIn("Thu 03 Dec", self.text)
        self.assertNotIn("Sat 05 Dec", self.text)  # only 3 days asked for

    def test_attribution_is_present(self):
        self.assertIn("Open-Meteo", self.text)

    def test_imperial_rendering(self):
        text = fixture_report(imperial=True).as_text(hours=1, days=1)
        self.assertIn("°F", text)
        self.assertIn("mph", text)
        self.assertNotIn("km/h", text)

    def test_wind_calm_short_circuits(self):
        report = fixture_report()
        report.forecast["current"]["wind_speed_10m"] = 0.2
        self.assertIn("calm", report.as_text(hours=0, days=0))

    def test_night_flag(self):
        report = fixture_report()
        report.forecast["current"]["is_day"] = 0
        self.assertIn("(night)", report.as_text(hours=0, days=0))

    def test_missing_air_quality_is_omitted(self):
        report = fixture_report()
        report.air = None
        self.assertNotIn("Air quality", report.as_text(hours=0, days=0))


class TestMarkdown(unittest.TestCase):
    def test_tables_and_heading(self):
        md = fixture_report().as_markdown(hours=2, days=2)
        self.assertTrue(md.startswith("# Weather in Uyo"))
        self.assertIn("| Temperature | 33.1 °C |", md)
        self.assertIn("| Wed 02 Dec |", md)
        self.assertIn("Open-Meteo", md)


class TestJson(unittest.TestCase):
    def test_round_trips_and_keeps_types(self):
        payload = json.loads(json.dumps(fixture_report().as_dict()))
        self.assertEqual(payload["units"], "metric")
        self.assertAlmostEqual(payload["current"]["temperature"], 33.1)
        self.assertEqual(payload["current"]["wind_direction"], "SSW")
        self.assertTrue(payload["current"]["is_day"])
        self.assertEqual(len(payload["daily"]), 3)

    def test_imperial_converts_numbers(self):
        payload = fixture_report(imperial=True).as_dict()
        self.assertEqual(payload["units"], "imperial")
        self.assertAlmostEqual(payload["current"]["temperature"], 91.6, places=1)
        self.assertAlmostEqual(payload["current"]["wind_speed"], 2.9, places=1)

    def test_missing_air_quality_is_null(self):
        report = fixture_report()
        report.air = None
        self.assertIsNone(report.as_dict()["air_quality"])


class TestCli(unittest.TestCase):
    def test_defaults(self):
        args = wr.parse_args([])
        self.assertEqual(args.units, "metric")
        self.assertEqual(args.days, 5)
        self.assertEqual(args.hours, 6)

    def test_lat_needs_lon(self):
        with self.assertRaises(SystemExit):
            wr.parse_args(["--lat", "5"])

    def test_lat_range_checked(self):
        with self.assertRaises(SystemExit):
            wr.parse_args(["--lat", "120", "--lon", "0"])

    def test_bad_units_rejected(self):
        with self.assertRaises(SystemExit):
            wr.parse_args(["-u", "kelvin"])

    def test_render_json_flag(self):
        args = Namespace(json=True, hours=0, days=0)
        self.assertTrue(wr.render(fixture_report(), args).lstrip().startswith("{"))


class TestSave(unittest.TestCase):
    def _save(self, name):
        directory = tempfile.mkdtemp()
        path = os.path.join(directory, name)
        wr.save(path, fixture_report(), Namespace(json=False, hours=1, days=1))
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def test_markdown_suffix(self):
        self.assertIn("| Measure | Value |", self._save("report.md"))

    def test_json_suffix(self):
        self.assertEqual(json.loads(self._save("report.json"))["units"], "metric")

    def test_other_suffix_falls_back_to_text(self):
        self.assertIn("CONDITIONS", self._save("report.txt"))

    def test_creates_missing_directories(self):
        directory = tempfile.mkdtemp()
        path = os.path.join(directory, "nested", "deeper", "report.md")
        wr.save(path, fixture_report(), Namespace(json=False, hours=0, days=0))
        self.assertTrue(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
