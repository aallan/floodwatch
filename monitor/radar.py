"""Rain radar over the south west, from RainViewer.

RainViewer publishes a composite of weather radar networks, the UK's among
them, as map tiles, free for personal, educational and community use, with
credit. Its weather-maps.json lists the radar frames of the past two hours,
one every ten minutes; each frame's tiles are fetched by visitors' browsers
from RainViewer's tile host, and only when they switch the radar layer on.
Free tiles go no closer than zoom level 7, a pixel about 0.8 km across here,
which is finer than the 1 km grid the UK's radar works at.

The poller reads the list every cycle and keeps the frames in
site/data/radar.json, so the page never calls RainViewer's API itself. The
page loads images only from the hosts its Content Security Policy names, so a
list pointing at any host but RainViewer's own is refused.
"""

import json
import re
import time
import urllib.request
from pathlib import Path

from . import ea, net

API_URL = "https://api.rainviewer.com/public/weather-maps.json"
HOST = "https://tilecache.rainviewer.com"
SOURCE = "https://www.rainviewer.com/api.html"
FRAMES = 13  # two hours, every ten minutes

ROOT = Path(__file__).resolve().parent.parent
SUMMARY = ROOT / "site" / "data" / "radar.json"

PATH = re.compile(r"^/v2/radar/[A-Za-z0-9]{1,40}$")


def parse(data):
    """The frames worth showing, oldest first: those on RainViewer's own host,
    with a plain path and a whole-number time. ValueError if there are none."""
    if not isinstance(data, dict) or data.get("host") != HOST:
        raise ValueError(f"radar tiles are not on {HOST}")
    past = (data.get("radar") or {}).get("past") or []
    frames = [{"time": f["time"], "path": f["path"]} for f in past
              if isinstance(f, dict) and isinstance(f.get("time"), int) and not isinstance(f.get("time"), bool)
              and isinstance(f.get("path"), str) and PATH.match(f["path"])]
    if not frames:
        raise ValueError("no radar frames")
    return sorted(frames, key=lambda f: f["time"])[-FRAMES:]


def fetch():
    req = urllib.request.Request(API_URL, headers={"User-Agent": ea.USER_AGENT})
    return json.loads(net.fetch(req))


def write_summary(frames, now=None):
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    tmp = SUMMARY.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"generated": int(now or time.time()), "host": HOST, "source": SOURCE, "frames": frames},
                              separators=(",", ":")))
    tmp.replace(SUMMARY)


def poll(now=None):
    frames = parse(fetch())
    write_summary(frames, now)
    return frames
