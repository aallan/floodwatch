"""scripts/level_chart.py: one gauge's level today, as SVG."""

import sys
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import level_chart  # noqa: E402


def ts(*args):
    return int(datetime(*args, tzinfo=timezone.utc).timestamp())


def readings(start, n, step=900, level=0.7, rise=0.005):
    return [[start + i * step, round(level + i * rise, 3)] for i in range(n)]


class Window(unittest.TestCase):
    def test_from_midnight_uk_time(self):
        start, points = level_chart.window(readings(ts(2026, 12, 1, 0, 0) - 6 * 3600, 80))
        self.assertEqual((start.hour, start.minute, start.day), (0, 0, 1))
        self.assertTrue(all(t >= start for t, _ in points))

    def test_before_three_in_the_morning_it_starts_the_midnight_before(self):
        start, points = level_chart.window(readings(ts(2026, 12, 1, 1, 0) - 26 * 3600, 105))
        self.assertEqual(start.day, 30)
        self.assertGreater(len(points), 90)

    def test_no_readings_is_an_error(self):
        with self.assertRaises(ValueError):
            level_chart.window([])


class Chart(unittest.TestCase):
    DATA = {"id": "50132", "name": "River Taw at Newnham Bridge", "typical": [0.207, 2.5],
            "readings": readings(ts(2026, 12, 1, 0, 0), 60, level=1.2, rise=0.01)}

    def test_is_valid_svg_with_its_title_and_lines(self):
        chart = level_chart.svg(self.DATA, lines=[1.5, 2.0])
        root = ET.fromstring(chart)
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertIn("River Taw at Newnham Bridge", chart)
        self.assertIn("1.5 m", chart)
        self.assertIn("2 m", chart)
        self.assertIn("now 1.79 m", chart)

    def test_a_peak_at_the_latest_reading_is_labelled_once(self):
        chart = level_chart.svg(self.DATA)
        self.assertEqual(chart.count(">1.79 m</text>"), 1)

    def test_names_are_escaped(self):
        chart = level_chart.svg({**self.DATA, "name": "Taw & <Mole>"})
        ET.fromstring(chart)
        self.assertIn("Taw &amp; &lt;Mole&gt;", chart)


class FromMCP(unittest.TestCase):
    def test_a_station_history_result_is_read(self):
        import json
        import tempfile
        result = {"station": {"id": "50132", "name": "Newnham Bridge", "kind": "level"}, "typical_range_m": [0.207, 2.5],
                  "readings": [{"time": "2026-12-01T00:15:00+00:00", "level_m": 0.713},
                               {"time": "2026-12-01T13:00:00+00:00", "level_m": 1.015}]}
        for wrapped in (result, {"structuredContent": result}):
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
                json.dump(wrapped, f)
            data = level_chart.load(f.name)
            self.assertEqual(data["name"], "Newnham Bridge")
            self.assertEqual(data["typical"], [0.207, 2.5])
            self.assertEqual(data["readings"], [[ts(2026, 12, 1, 0, 15), 0.713], [ts(2026, 12, 1, 13, 0), 1.015]])
            self.assertIn("now 1.01 m", level_chart.svg(data))
            Path(f.name).unlink()


if __name__ == "__main__":
    unittest.main()
