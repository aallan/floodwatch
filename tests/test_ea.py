"""Environment Agency client: choosing a station's series, and storing readings."""

import time
import unittest
from unittest import mock

from monitor import ea
from tests.support import DBTestCase, measure_item


class PickMeasure(unittest.TestCase):
    def test_prefers_the_series_still_reporting(self):
        # A station can list an old stage series beside the one that replaced it.
        station = {"measures": [measure_item("50140-level-stage-i-15_min-m", unit="m"),
                                measure_item("50140-level-stage-i-15_min-mASD", unit="mASD")]}
        self.assertEqual(ea.pick_measure(station, "level", frozenset({"50140-level-stage-i-15_min-mASD"})),
                         ("level", "50140-level-stage-i-15_min-mASD", "mASD"))

    def test_falls_back_to_unit_order_when_nothing_is_known_to_report(self):
        station = {"measures": [measure_item("x-mAOD", unit="mAOD"), measure_item("x-m", unit="m")]}
        self.assertEqual(ea.pick_measure(station, "level"), ("level", "x-m", "m"))

    def test_tidal_gauge(self):
        station = {"measures": [measure_item("w-m", "Tidal Level", "m"),
                                measure_item("w-mAOD", "Tidal Level", "mAOD")]}
        self.assertEqual(ea.pick_measure(station, "level"), ("tidal", "w-mAOD", "mAOD"))
        self.assertEqual(ea.pick_measure(station, "level", frozenset({"w-m"})), ("tidal", "w-m", "m"))

    def test_stage_wins_over_tidal(self):
        station = {"measures": [measure_item("t", "Tidal Level", "mAOD"), measure_item("s", "Stage", "m")]}
        self.assertEqual(ea.pick_measure(station, "level")[0], "level")

    def test_a_stage_gauge_on_a_tidal_river_is_tidal(self):
        # Braunton (50124) measures the tide in the Caen as Stage, not Tidal Level.
        station = {"riverName": "River Caen (Tidal)", "measures": [measure_item("b", unit="m")]}
        self.assertEqual(ea.pick_measure(station, "level"), ("tidal", "b", "m"))
        station = {"riverName": "River Taw", "measures": [measure_item("u", unit="m")]}
        self.assertEqual(ea.pick_measure(station, "level")[0], "level")

    def test_ignores_other_periods_and_qualifiers(self):
        station = {"measures": [measure_item("hourly", period=3600),
                                measure_item("sump", qualifier="Sump Level")]}
        self.assertIsNone(ea.pick_measure(station, "level"))

    def test_rain_gauge(self):
        station = {"measures": measure_item("r-15", qualifier=None, unit="mm", parameter="rainfall")}
        self.assertEqual(ea.pick_measure(station, "rainfall"), ("rain", "r-15", "mm"))


class ReportingMeasures(unittest.TestCase):
    def test_keeps_series_with_a_reading_in_the_last_week(self):
        recent = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        items = [
            {"measure": "http://x/id/measures/live", "dateTime": recent},
            {"measure": "http://x/id/measures/dead", "dateTime": "2026-06-16T08:30:00Z"},
            {"measure": "http://x/id/measures/undated"},
            {"dateTime": recent},
        ]
        with mock.patch.object(ea, "get", return_value={"items": items}):
            self.assertEqual(ea.reporting_measures("level"), frozenset({"live"}))


class Helpers(unittest.TestCase):
    def test_in_service(self):
        self.assertTrue(ea.in_service({"status": "http://x/def/core/statusActive"}))
        self.assertTrue(ea.in_service({}))
        self.assertFalse(ea.in_service({"status": "http://x/def/core/statusClosed"}))
        self.assertFalse(ea.in_service({"status": "http://x/def/core/statusSuspended"}))

    def test_coords(self):
        self.assertEqual(ea.coords({"lat": 50.5, "long": -4.2}), (50.5, -4.2))
        self.assertEqual(ea.coords({"lat": [50.5, 50.6], "long": [-4.2, -4.3]}), (50.5, -4.2))
        self.assertIsNone(ea.coords({"lat": 54.0, "long": -2.0}))      # Cumbria
        self.assertIsNone(ea.coords({"lat": None, "long": None}))

    def test_tidy_name(self):
        self.assertEqual(ea.tidy_name("CANWORTHY  WATER BRIDGE"), "Canworthy Water Bridge")
        self.assertEqual(ea.tidy_name("St Erth"), "St Erth")

    def test_number(self):
        self.assertEqual(ea.number(1.5), 1.5)
        self.assertEqual(ea.number([None, 2, 3]), 2.0)
        self.assertIsNone(ea.number("1.5"))
        self.assertIsNone(ea.number([]))

    def test_timestamps_round_trip(self):
        self.assertEqual(ea.to_iso(ea.to_ts("2026-10-30T12:30:00Z")), "2026-10-30T12:30:00Z")

    def test_nearest_place_prefers_villages_over_close_hamlets(self):
        places = [{"name": "Village", "place": "village", "lat": 50.40, "lon": -4.90},
                  {"name": "Hamlet", "place": "hamlet", "lat": 50.4045, "lon": -4.90}]
        # The hamlet is a little nearer, but not twice as near.
        self.assertEqual(ea.nearest_place(50.4025, -4.90, places), "Village")
        self.assertEqual(ea.nearest_place(50.4045, -4.90, places), "Hamlet")
        self.assertIsNone(ea.nearest_place(50.4, -4.9, []))


class RefreshStations(DBTestCase):
    def station(self, ref, label, lat, lon, parameter="level"):
        if parameter == "level":
            measures = [measure_item(f"{ref}-level-stage-i-15_min-m")]
        else:
            measures = [measure_item(f"{ref}-rainfall-tipping_bucket_raingauge-t-15_min-mm", qualifier="Tipping Bucket Raingauge",
                                     unit="mm", parameter="rainfall")]
        return {"stationReference": ref, "label": label, "lat": lat, "long": lon, "measures": measures}

    def refresh(self, level, rain, level_belongs, rain_keeps):
        def get(path, params=None):
            if path == "/data/readings":
                return {"items": []}
            if path == "/id/stations":
                return {"items": level if params["parameter"] == "level" else rain}
            return {"items": {}}  # a station with no stage scale
        land = mock.Mock(keep=lambda p: rain_keeps(*p))
        with mock.patch.object(ea, "get", side_effect=get), \
                mock.patch.object(ea.region, "membership", return_value=level_belongs), \
                mock.patch.object(ea, "load_land", return_value=land), \
                mock.patch.object(ea, "load_places", return_value=[{"name": "Chulmleigh", "place": "town",
                                                                   "lat": 50.91, "lon": -3.87}]), \
                mock.patch.object(ea.time, "sleep"):
            ea.refresh_stations(self.con)
        return {r["id"]: r["name"] for r in self.con.execute("SELECT id, name FROM stations WHERE active = 1")}

    def test_river_gauges_take_the_catchment_test_and_rain_gauges_the_wider_one(self):
        level = [self.station("50140", "UMBERLEIGH", 50.995, -3.985),
                 self.station("50129", "Kenwith Valley", 51.02, -4.22)]       # the Torridge's
        rain = [self.station("45183", "Rainfall station", 51.11, -3.80, "rainfall"),   # just over the watershed
                self.station("E82840", "Rainfall station", 50.67, -3.84, "rainfall")]       # too far over
        kept = self.refresh(level, rain, level_belongs=lambda lon, lat: lon > -4.1,
                            rain_keeps=lambda lon, lat: lat > 50.7)
        self.assertEqual(kept, {"50140": "Umberleigh", "45183": "Kinsford Gate"})

    def test_rain_gauges_are_named_after_the_nearest_place_or_their_old_name(self):
        rain = [self.station("50199", "Rainfall station", 50.87, -3.80, "rainfall"),
                self.station("50110", "Rainfall station", 50.90, -3.86, "rainfall")]
        kept = self.refresh([], rain, level_belongs=lambda lon, lat: True, rain_keeps=lambda lon, lat: True)
        self.assertEqual(kept, {"50199": "Lapford Bowerthy", "50110": "Chulmleigh"})


class StoreLatest(DBTestCase):
    def test_stores_only_our_stations(self):
        ours = self.add_station("A")
        items = [
            {"measure": f"http://x/id/measures/{ours}", "dateTime": "2026-10-30T12:00:00Z", "value": [0.41, 0.41]},
            {"measure": "http://x/id/measures/someone-else", "dateTime": "2026-10-30T12:00:00Z", "value": 9.9},
            {"measure": f"http://x/id/measures/{ours}", "dateTime": None, "value": 1.0},
        ]
        with mock.patch.object(ea, "get", side_effect=[{"items": items}, {"items": []}]):
            latest, held = ea.store_latest(self.con)
        self.assertEqual(latest, {ours: ea.to_ts("2026-10-30T12:00:00Z")})
        self.assertEqual(held, {})
        rows = self.con.execute("SELECT measure, value FROM readings").fetchall()
        self.assertEqual([tuple(r) for r in rows], [(ours, 0.41)])


class Retries(unittest.TestCase):
    def test_a_reset_connection_or_truncated_answer_is_tried_again(self):
        import http.client
        for failure in (ConnectionResetError(54, "Connection reset by peer"), http.client.IncompleteRead(b"{")):
            with self.subTest(failure=type(failure).__name__), \
                    mock.patch.object(ea.net, "fetch", side_effect=[failure, b'{"items": []}']) as fetch, \
                    mock.patch.object(ea.time, "sleep"), mock.patch.object(ea, "log"):
                self.assertEqual(ea.get("/id/stations"), {"items": []})
                self.assertEqual(fetch.call_count, 2)

    def test_gives_up_after_the_last_try(self):
        with mock.patch.object(ea.net, "fetch", side_effect=ConnectionResetError(54, "reset")), \
                mock.patch.object(ea.time, "sleep"), mock.patch.object(ea, "log"):
            with self.assertRaises(ConnectionResetError):
                ea.get("/id/stations", retries=2)


if __name__ == "__main__":
    unittest.main()
