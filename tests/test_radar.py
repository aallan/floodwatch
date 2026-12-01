"""Rain radar: reading RainViewer's list of radar frames.

The fixture is the shape of RainViewer's weather-maps.json as published on
1 December 2026, cut to three frames and with the paths shortened.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from monitor import radar

API = {
    "version": "2.0", "generated": 1796096595, "host": "https://tilecache.rainviewer.com",
    "radar": {
        "past": [
            {"time": 1796095200, "path": "/v2/radar/1a2b3c4d5e6f"},
            {"time": 1796095800, "path": "/v2/radar/2b3c4d5e6f7a"},
            {"time": 1796096400, "path": "/v2/radar/21d9e6a40fa3"},
        ],
        "nowcast": [],
    },
}


class Parse(unittest.TestCase):
    def test_keeps_the_frames_oldest_first(self):
        frames = radar.parse(API)
        self.assertEqual([f["time"] for f in frames], [1796095200, 1796095800, 1796096400])
        self.assertEqual(frames[-1]["path"], "/v2/radar/21d9e6a40fa3")

    def test_only_rainviewers_own_tile_host_is_trusted(self):
        # The page may load images only from the host its Content Security
        # Policy names, so a list pointing anywhere else is refused.
        with self.assertRaises(ValueError):
            radar.parse({**API, "host": "https://tiles.example.com"})

    def test_frames_with_odd_paths_or_times_are_dropped(self):
        past = API["radar"]["past"] + [
            {"time": 1796097000, "path": "/v2/radar/../../evil"},
            {"time": "soon", "path": "/v2/radar/3c4d5e6f7a8b"},
            {"time": 1796097600},
        ]
        frames = radar.parse({**API, "radar": {"past": past}})
        self.assertEqual(len(frames), 3)

    def test_no_usable_frames_is_an_error(self):
        with self.assertRaises(ValueError):
            radar.parse({**API, "radar": {"past": []}})
        with self.assertRaises(ValueError):
            radar.parse({"host": radar.HOST})

    def test_keeps_two_hours_at_most(self):
        past = [{"time": 1796000000 + 600 * i, "path": f"/v2/radar/{i:012x}"} for i in range(20)]
        frames = radar.parse({**API, "radar": {"past": past}})
        self.assertEqual(len(frames), radar.FRAMES)
        self.assertEqual(frames[-1]["time"], 1796000000 + 600 * 19)


class Poll(unittest.TestCase):
    def test_writes_the_summary(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(radar, "SUMMARY", Path(d) / "radar.json"), \
                mock.patch.object(radar.net, "fetch", return_value=json.dumps(API).encode()):
            frames = radar.poll(now=1796096600)
            summary = json.loads((Path(d) / "radar.json").read_text())
        self.assertEqual(len(frames), 3)
        self.assertEqual(summary["generated"], 1796096600)
        self.assertEqual(summary["host"], "https://tilecache.rainviewer.com")
        self.assertEqual(summary["source"], radar.SOURCE)
        self.assertEqual(summary["frames"][-1], {"time": 1796096400, "path": "/v2/radar/21d9e6a40fa3"})

    def test_a_failed_fetch_leaves_the_last_summary(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "radar.json"
            path.write_text('{"frames":[]}')
            with mock.patch.object(radar, "SUMMARY", path), \
                    mock.patch.object(radar.net, "fetch", side_effect=TimeoutError("timed out")):
                with self.assertRaises(TimeoutError):
                    radar.poll()
            self.assertEqual(path.read_text(), '{"frames":[]}')

    def test_a_bad_list_leaves_the_last_summary(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "radar.json"
            path.write_text('{"frames":[]}')
            with mock.patch.object(radar, "SUMMARY", path), \
                    mock.patch.object(radar.net, "fetch", return_value=b"<html>busy</html>"):
                with self.assertRaises(ValueError):
                    radar.poll()
            self.assertEqual(path.read_text(), '{"frames":[]}')


if __name__ == "__main__":
    unittest.main()
