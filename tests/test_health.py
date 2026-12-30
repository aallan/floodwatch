"""What /api/health says when data is fresh, late, stopped, damaged, or missing."""

import json
import re
import sqlite3
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from unittest import mock

from monitor import health
from tests.support import NOW, DBTestCase

MINUTE, HOUR, DAY = 60, 3600, 86400


class HealthTestCase(DBTestCase):
    """A Floodwatch where everything has just arrived; each test then breaks something."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.archived = NOW - 9 * HOUR
        for name, value in (("DATA", self.data), ("archive_time", lambda now: self.archived),
                            ("disk_free_share", lambda: 0.8)):
            patcher = mock.patch.object(health, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.add_readings(self.add_station("A"), [(NOW - 20 * MINUTE, 0.5)])
        self.add_overflow("SBB1")
        self.seen(NOW - 15 * MINUTE)
        self.write("live", stations=[
            {"id": str(i), "kind": "level", "ts": NOW - 20 * MINUTE, "state": "normal", "trend": "steady"}
            for i in range(10)])
        self.write("overflows", overflows=[{"id": "SBB1", "state": "quiet"}])
        self.write("warnings", warnings=[])
        self.write("weather", warnings=[])
        self.write("powercuts", updated=None, power_cuts=[])
        self.write("radar", frames=[{"time": NOW - 10 * MINUTE, "path": "/v2/radar/x"}])
        self.write("drought", age=5 * HOUR)
        (self.data / "meta.json").write_text(json.dumps({"generated": "2026-10-25T04:40:00Z"}))

    def write(self, name, age=2 * MINUTE, **fields):
        (self.data / f"{name}.json").write_text(json.dumps({"generated": NOW - age, **fields}))

    def edit(self, name, **fields):
        path = self.data / f"{name}.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **fields}))

    def seen(self, ts):
        self.con.execute("UPDATE overflows SET last_seen = ?", (ts,))
        self.con.commit()

    def report(self, now=NOW):
        r = health.report(now)
        self.checks = {c["name"]: c for c in r["checks"]}
        self.numbers = {n["name"]: n for n in r["numbers"]}
        return r

    def faults(self, now=NOW):
        self.report(now)
        return {name: c["status"] for name, c in self.checks.items() if c["status"] != "ok"}


class Healthy(HealthTestCase):
    def test_all_well(self):
        r = self.report()
        self.assertEqual((r["app"], r["status"], self.faults()), ("Floodwatch", "ok", {}))
        self.assertEqual(datetime.fromisoformat(r["time"]).timestamp(), NOW)
        self.assertEqual(r["time"][-6:], "+00:00")
        self.assertFalse(any("why" in c for c in r["checks"]))
        self.assertFalse(any(n["stale"] for n in r["numbers"]))
        self.assertEqual(r["notes"], [])

    def test_times_carry_summer_time(self):
        self.assertEqual(health.iso(1_782_900_000)[-6:], "+01:00")

    def test_numbers(self):
        self.write("live", stations=[
            {"id": "1", "kind": "level", "ts": NOW, "state": "high", "trend": "rising"},
            {"id": "2", "kind": "level", "ts": NOW, "state": "normal", "trend": "rising"},
            {"id": "3", "kind": "tidal", "ts": NOW, "state": "tidal", "trend": "rising"}])
        self.write("overflows", overflows=[{"state": "spilling"}, {"state": "spilling"}, {"state": "recent"}])
        self.write("powercuts", updated=NOW - 5 * MINUTE, power_cuts=[{"off": 40}, {"off": 2}])
        r = self.report()
        self.assertEqual([(n["name"], n["text"]) for n in r["numbers"]], [
            ("Rivers high", "1 gauge"), ("Flood warnings and alerts in force", "0 warnings"),
            ("Storm overflows spilling", "2 overflows"), ("Rivers rising", "2 gauges"),
            ("Weather warnings for Devon", "0 warnings"), ("Without power", "42 customers")])
        self.assertEqual(len(r["notes"]), 1)

    def test_nothing_is_late_before_it_is_due(self):
        self.write("drought", age=6 * HOUR + 10 * MINUTE)
        self.archived = NOW - 24 * HOUR - 20 * MINUTE
        self.edit("meta", generated="2026-10-23T05:05:00Z")
        self.assertEqual(self.faults(), {})


class Stopped(HealthTestCase):
    def test_the_poller_stopping_is_bad(self):
        self.assertEqual(self.faults(NOW + 17 * MINUTE), {})
        self.assertEqual(self.faults(NOW + 20 * MINUTE)["Floodwatch's updates"], "warn")
        r = self.report(NOW + 29 * MINUTE)
        self.assertEqual((r["status"], self.checks["Floodwatch's updates"]["status"]), ("bad", "bad"))
        self.assertIn("31 minutes", self.checks["Floodwatch's updates"]["why"])

    def test_it_stays_bad_until_data_arrives(self):
        self.assertEqual(self.report(NOW + 10 * DAY)["status"], "bad")
        self.assertTrue(all(n["stale"] for n in self.report(NOW + 10 * DAY)["numbers"]))

    def test_one_feed_still_arriving_shows_the_poller_is_running(self):
        for name in ("live", "overflows", "warnings", "powercuts", "radar"):
            self.edit(name, generated=NOW - 5 * HOUR)
        self.report()
        self.assertEqual(self.checks["Floodwatch's updates"]["status"], "ok")
        self.assertNotIn("bad", [c["status"] for c in self.checks.values()])


class Late(HealthTestCase):
    def only(self, name):
        self.assertEqual(self.faults(), {name: "warn"})
        self.assertEqual(self.report()["status"], "warn")
        self.assertTrue(self.checks[name]["why"].endswith("."))

    def test_gauges(self):
        self.edit("live", stations=[{"id": "1", "kind": "level", "ts": NOW - 2 * HOUR, "state": "normal"}])
        self.only("River, tide, and rain gauges")
        self.assertTrue(self.numbers["Rivers high"]["stale"])
        self.assertFalse(self.numbers["Storm overflows spilling"]["stale"])

    def test_flood_warnings(self):
        self.write("warnings", age=40 * MINUTE, warnings=[])
        self.only("Flood warnings")

    def test_overflow_feed_that_answers_with_old_data(self):
        # South West Water's feed did this on 30 December 2026: it answered every poll
        # for more than twelve hours without a single overflow being updated.
        self.seen(NOW - 12 * HOUR)
        self.only("Storm overflows")
        self.assertEqual(self.checks["Storm overflows"]["last_good"], health.iso(NOW - 12 * HOUR))
        self.assertTrue(self.numbers["Storm overflows spilling"]["stale"])

    def test_overflow_feed_that_does_not_answer(self):
        self.write("overflows", age=3 * HOUR, overflows=[])
        self.only("Storm overflows")

    def test_weather(self):
        self.write("weather", age=HOUR, warnings=[])
        self.only("Weather warnings")

    def test_power_cuts_with_an_old_file(self):
        self.write("powercuts", updated=NOW - 3 * HOUR, power_cuts=[])
        self.only("Power cuts")

    def test_radar_with_old_frames(self):
        self.write("radar", frames=[{"time": NOW - HOUR}])
        self.only("Rain radar")

    def test_drought(self):
        self.write("drought", age=9 * HOUR)
        self.only("Drought report")

    def test_archive(self):
        self.archived = NOW - 27 * HOUR
        self.only("Nightly archive")

    def test_overlays(self):
        self.edit("meta", generated="2026-10-18T04:40:00Z")
        self.only("Map overlays")

    def test_low_disk(self):
        with mock.patch.object(health, "disk_free_share", lambda: 0.05):
            self.only("Room for new data")
            self.assertEqual(self.checks["Room for new data"]["value"], "low")

    def test_many_gauges_out(self):
        stations = json.loads((self.data / "live.json").read_text())["stations"]
        for s in stations[:2]:
            s.update(state="stale", ts=NOW - 5 * HOUR)
        self.edit("live", stations=stations)
        self.assertEqual(self.faults(), {})
        self.assertIn("2 of 10 gauges", self.report()["notes"][0])
        stations[2].update(state="stale", ts=NOW - 5 * HOUR)
        self.edit("live", stations=stations)
        self.only("Gauges reporting")


class CannotTell(HealthTestCase):
    def test_a_time_in_the_future_is_not_believed(self):
        self.edit("live", stations=[{"id": "1", "kind": "level", "ts": NOW + DAY, "state": "normal"}])
        self.write("weather", age=-DAY, warnings=[])
        faults = self.faults()
        self.assertEqual(faults, {"River, tide, and rain gauges": "unknown", "Weather warnings": "unknown"})

    def test_missing_files(self):
        for path in self.data.iterdir():
            path.unlink()
        r = self.report()
        self.assertEqual(r["status"], "warn")
        self.assertEqual(self.checks["Floodwatch's updates"]["status"], "unknown")
        self.assertEqual(self.checks["Gauges reporting"]["status"], "unknown")
        self.assertEqual(r["numbers"], [])
        ok = {c["name"] for c in r["checks"] if c["status"] == "ok"}
        self.assertEqual(ok, {"Reading history", "Nightly archive", "Room for new data"})

    def test_damaged_files(self):
        for damage in ("", "{", "[]", "null", '{"generated": "soon"}', '{"generated": true}',
                       '{"generated": null, "stations": [1], "warnings": {}, "overflows": "x", "frames": [null]}'):
            for path in self.data.iterdir():
                path.write_text(damage)
            with self.subTest(damage):
                self.assertEqual(self.report()["status"], "warn")
                self.assertEqual(self.checks["Floodwatch's updates"]["status"], "unknown")

    def test_archive_and_disk_unknown(self):
        self.archived = None
        with mock.patch.object(health, "disk_free_share", lambda: None):
            self.assertEqual(self.faults(), {"Nightly archive": "unknown", "Room for new data": "unknown"})

    def test_unreadable_database(self):
        with mock.patch.object(health, "read_database", side_effect=sqlite3.OperationalError("disk I/O /srv/x")):
            r = self.report()
        self.assertEqual(self.checks["Reading history"]["status"], "warn")
        self.assertEqual(self.checks["Storm overflows"]["status"], "unknown")
        self.assertNotIn("/srv", json.dumps(r))


class Sources(HealthTestCase):
    def test_the_database_is_read_only_and_not_created(self):
        missing = self.data / "none.db"
        with mock.patch.object(health.db, "DB_PATH", missing), self.assertRaises(sqlite3.Error):
            health.read_database()
        self.assertFalse(missing.exists())

    def test_a_locked_database_answers_quickly(self):
        self.con.execute("BEGIN IMMEDIATE")
        self.assertEqual(self.faults(), {})   # readers don't wait for a writer
        self.con.rollback()


class ArchiveTime(DBTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(health._archive, checked=None, ts=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_git_is_asked_once_in_five_minutes(self):
        done = subprocess.CompletedProcess([], 0, stdout=f"{NOW - HOUR}\n")
        with mock.patch.object(health.subprocess, "run", return_value=done) as run:
            for later in (0, 60, 299):
                self.assertEqual(health.archive_time(NOW + later), NOW - HOUR)
            self.assertEqual(run.call_count, 1)
            health.archive_time(NOW + 300)
            self.assertEqual(run.call_count, 2)

    def test_git_failing_is_unknown(self):
        for result in ({"return_value": subprocess.CompletedProcess([], 128, stdout="")},
                       {"return_value": subprocess.CompletedProcess([], 0, stdout="")},
                       {"side_effect": subprocess.TimeoutExpired("git", 1)}, {"side_effect": OSError}):
            health._archive.update(checked=None)
            with mock.patch.object(health.subprocess, "run", **result):
                self.assertIsNone(health.archive_time(NOW))


class Public(HealthTestCase):
    """The endpoint is public: only the agreed fields, and nothing about the server."""

    def test_shape_and_disclosure(self):
        for now in (NOW, NOW + 2 * HOUR, NOW + 30 * DAY):
            r = self.report(now)
            self.assertEqual(set(r), {"app", "time", "status", "checks", "numbers", "notes"})
            for c in r["checks"]:
                self.assertLessEqual(set(c), {"name", "status", "last_good", "value", "warn_when", "bad_when", "why"})
                self.assertIn(c["status"], ("ok", "warn", "bad", "unknown"))
                self.assertEqual("why" in c, c["status"] != "ok", c)
            for n in r["numbers"]:
                self.assertEqual(set(n), {"text", "name", "stale"})
            text = json.dumps(r)
            self.assertIsNone(re.search(r"/|\\\\|sqlite|python|\.json|\.db|Error|Traceback|%|\b(?:\d+\.){3}\d+", text), text)
