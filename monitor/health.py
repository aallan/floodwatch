"""What /api/health says: whether Floodwatch is doing its job, judged when asked.

The endpoint is public, so it gives only what the site already shows or the
repository already holds, and conclusions about the rest: no paths, versions,
sizes, or error text. Everything comes from the files and database on this
machine; nothing here makes a network request.

Each check looks at the age of the data, not at whether a job ran. Only the
poller stopping is "bad": a late source is a "warn", because the rest of the
map still works.
"""

import json
import shutil
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo

from . import db

DATA = db.ROOT / "site" / "data"
LONDON = ZoneInfo("Europe/London")
MINUTE, HOUR, DAY = 60, 3600, 86400
CLOCK_SLACK = 5 * MINUTE    # a time further ahead than this is a mistake, not news

# The files the poller rewrites every five minutes, each only when its own feed answers.
POLLED = ("live", "overflows", "warnings", "weather", "powercuts", "radar")
POLLER_WARN, POLLER_BAD = 20 * MINUTE, 30 * MINUTE

REPORTING_SHARE = 0.75      # a few gauges are always out; fewer than this reporting is a fault
DISK_FREE_SHARE = 0.1
ARCHIVE_CACHE = 5 * MINUTE  # so that requests can't each start a git process
GIT_TIMEOUT = 0.5
DB_TIMEOUT = 0.2

RANK = {"ok": 0, "warn": 1, "unknown": 1, "bad": 2}

_archive_lock = threading.Lock()
_archive = {"checked": None, "ts": None}


def iso(ts):
    return datetime.fromtimestamp(ts, LONDON).isoformat(timespec="seconds")


def span(seconds):
    """A length of time in words: '20 minutes', '3 hours', '8 days'."""
    for size, unit in ((DAY, "day"), (HOUR, "hour"), (MINUTE, "minute")):
        if seconds == size or seconds >= 2 * size or size == MINUTE:
            n = int(seconds // size)
            return f"{n} {unit}{'' if n == 1 else 's'}"


def count(n, one, many=None):
    return f"{n} {one if n == 1 else many or one + 's'}"


def newest(times, now):
    """The latest believable time, or None. A time in the future would hide a feed that has stopped."""
    return max((t for t in times if isinstance(t, (int, float)) and not isinstance(t, bool)
                and 0 < t <= now + CLOCK_SLACK), default=None)


def oldest_of(*times):
    """The older of several times that must all be recent; None if any is missing."""
    return None if None in times else min(times)


def load(name):
    """One of the site's own data files, or None if it's missing or damaged."""
    try:
        data = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def items(data, key):
    """The list of objects under `key`, or None if there isn't one."""
    found = data.get(key) if data else None
    return found if isinstance(found, list) and all(isinstance(x, dict) for x in found) else None


def generated(data, now):
    return newest([data.get("generated")], now) if data else None


# ---------------------------------------------------------------- what isn't in the site's files

def read_database():
    """The newest reading stored for each gauge, and South West Water's own
    last update to each overflow. Raises sqlite3.Error. It opens the database
    read-only with a short wait, unlike db.connect(), which creates the schema
    and waits ten seconds."""
    with closing(sqlite3.connect(f"{db.DB_PATH.absolute().as_uri()}?mode=ro", uri=True, timeout=DB_TIMEOUT)) as con:
        readings = con.execute("SELECT (SELECT MAX(ts) FROM readings r WHERE r.measure = s.measure) "
                               "FROM stations s WHERE s.active = 1").fetchall()
        seen = con.execute("SELECT last_seen FROM overflows WHERE active = 1").fetchall()
    return [r[0] for r in readings], [r[0] for r in seen]


def archive_time(now):
    """When the newest archive commit on GitHub's main was made, as far as
    this checkout knows: a push moves origin/main only if GitHub accepts it."""
    with _archive_lock:
        checked = _archive["checked"]
        if checked is None or not 0 <= now - checked < ARCHIVE_CACHE:
            try:
                out = subprocess.run(["git", "log", "-1", "--format=%ct", "origin/main", "--", "archive"],
                                     cwd=db.ROOT, capture_output=True, text=True, timeout=GIT_TIMEOUT)
                ts = int(out.stdout) if out.returncode == 0 else None
            except (OSError, ValueError, subprocess.SubprocessError):
                ts = None
            _archive.update(checked=now, ts=ts)
        return _archive["ts"]


def disk_free_share():
    try:
        usage = shutil.disk_usage(db.DB_PATH.parent)
        return usage.free / usage.total
    except (OSError, ZeroDivisionError):
        return None


# ---------------------------------------------------------------- checks

def by_age(name, last_good, now, warn, late, bad=None):
    """A check on when good data last arrived. `late` starts the sentence that says it's late."""
    check = {"name": name, "status": "ok", "warn_when": f"nothing new for {span(warn)}"}
    if bad:
        check["bad_when"] = f"nothing new for {span(bad)}"
    if last_good is None:
        check.update(status="unknown", why="Floodwatch can't tell when this last arrived.")
        return check
    check["last_good"] = iso(last_good)
    age = now - last_good
    if age > warn:
        check["status"] = "bad" if bad and age > bad else "warn"
        check["why"] = f"{late} for {span(age)}."
    return check


def by_value(name, ok, value, warn_when, why):
    """A check that isn't about age; `ok` is None if it can't be told."""
    check = {"name": name, "status": "ok" if ok else "warn", "warn_when": warn_when}
    if ok is None:
        check.update(status="unknown", why="Floodwatch can't tell at the moment.")
        return check
    check["value"] = value
    if not ok:
        check["why"] = why
    return check


def report(now=None):
    """The whole answer, as a dict ready for JSON."""
    now = int(now or time.time())
    files = {name: load(name) for name in (*POLLED, "drought", "meta")}
    made = {name: generated(data, now) for name, data in files.items()}
    stations, spills = items(files["live"], "stations"), items(files["overflows"], "overflows")
    warnings, weather = items(files["warnings"], "warnings"), items(files["weather"], "warnings")
    cuts, frames = items(files["powercuts"], "power_cuts"), items(files["radar"], "frames")

    try:
        stored, seen = read_database()
        database = newest(stored, now) is not None
    except sqlite3.Error:
        seen, database = [], False

    reporting = [s for s in stations or [] if isinstance(s.get("ts"), int) and s.get("state") != "stale"]
    enough = len(reporting) >= REPORTING_SHARE * len(stations) if stations else None
    # A cut's upload time is there only while there are cuts to list.
    cuts_updated = (files["powercuts"] or {}).get("updated")
    cuts_time = made["powercuts"] if cuts_updated is None else oldest_of(made["powercuts"], newest([cuts_updated], now))
    free = disk_free_share()

    gauges = by_age("River, tide, and rain gauges", newest([s.get("ts") for s in stations or []], now), now,
                    HOUR, "No new readings from the Environment Agency")
    floods = by_age("Flood warnings", made["warnings"] if warnings is not None else None, now,
                    30 * MINUTE, "No answer from the Environment Agency's flood warnings")
    overflows = by_age("Storm overflows", oldest_of(made["overflows"], newest(seen, now)), now,
                       2 * HOUR, "No new data from South West Water")
    met = by_age("Weather warnings", made["weather"] if weather is not None else None, now,
                 30 * MINUTE, "No answer from the Met Office's warnings")
    power = by_age("Power cuts", cuts_time if cuts is not None else None, now,
                   HOUR, "No new data from National Grid")
    checks = [
        by_age("Floodwatch's updates", newest([made[n] for n in POLLED], now), now,
               POLLER_WARN, "Floodwatch hasn't updated any of its data", bad=POLLER_BAD),
        gauges,
        by_value("Gauges reporting", enough, f"{len(reporting)} of {len(stations or [])}",
                 "fewer than three quarters are reporting", "Many gauges have had no reading for three hours or more."),
        floods, overflows, met, power,
        by_age("Rain radar", newest([f.get("time") for f in frames or []], now), now,
               45 * MINUTE, "No new radar image from RainViewer"),
        by_age("Drought report", made["drought"], now, 8 * HOUR, "The drought report hasn't been checked"),
        by_value("Reading history", database, "readable", "it can't be read",
                 "Floodwatch can't read its stored readings, so charts may not load."),
        by_age("Nightly archive", newest([archive_time(now)], now), now, 26 * HOUR,
               "No archive has reached GitHub"),
        by_age("Map overlays", overlay_time(files["meta"], now), now, 8 * DAY, "The map overlays haven't been rebuilt"),
        by_value("Room for new data", None if free is None else free >= DISK_FREE_SHARE,
                 "enough" if free is None or free >= DISK_FREE_SHARE else "low",
                 "it runs low", "The server is running low on space for new readings."),
    ]

    numbers = []

    def number(found, name, check, text):
        if found is not None:
            numbers.append({"text": text(found), "name": name, "stale": check["status"] != "ok"})

    levels = None if stations is None else [s for s in stations if s.get("kind") == "level"]
    number(None if levels is None else sum(s.get("state") == "high" for s in levels),
           "Rivers high", gauges, lambda n: count(n, "gauge"))
    number(None if warnings is None else len(warnings),
           "Flood warnings and alerts in force", floods, lambda n: count(n, "warning"))
    spilling = None if spills is None else sum(o.get("state") == "spilling" for o in spills)
    number(spilling, "Storm overflows spilling", overflows, lambda n: count(n, "overflow"))
    number(None if levels is None else sum(s.get("trend") == "rising" and s.get("state") != "stale" for s in levels),
           "Rivers rising", gauges, lambda n: count(n, "gauge"))
    number(None if weather is None else len(weather),
           "Weather warnings for Devon", met, lambda n: count(n, "warning"))
    number(None if cuts is None else sum(c["off"] for c in cuts if isinstance(c.get("off"), int)),
           "Without power", power, lambda n: count(n, "customer"))

    notes = []
    if stations and enough and len(reporting) < len(stations):
        notes.append(f"{len(stations) - len(reporting)} of {len(stations)} gauges have no recent reading; "
                     "a few usually don't.")
    if spilling:
        notes.append("Storm overflows spilling after rain are news, not a fault in Floodwatch.")
    if "warn" in (gauges["status"], floods["status"]):
        notes.append("The Environment Agency's service often fails for up to half an hour just after midnight.")

    return {"app": "Floodwatch", "time": iso(now), "status": worst(checks),
            "checks": checks, "numbers": numbers, "notes": notes}


def overlay_time(meta, now):
    """When the map overlays were last rebuilt; their file gives it in ISO 8601."""
    try:
        return newest([int(datetime.fromisoformat(meta["generated"].replace("Z", "+00:00")).timestamp())], now)
    except (TypeError, KeyError, AttributeError, ValueError):
        return None


def worst(checks):
    """The status of the worst check, with "unknown" counting as "warn"."""
    top = max((c["status"] for c in checks), key=RANK.get)
    return "warn" if top == "unknown" else top


def unavailable():
    """The answer if the report itself fails: nothing can be told."""
    return {"app": "Floodwatch", "time": iso(time.time()), "status": "unknown", "checks": [], "numbers": [], "notes": []}
