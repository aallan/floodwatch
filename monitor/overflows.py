"""Storm overflows: South West Water's Event Duration Monitor (EDM) feed.

The live feed is South West Water's contribution to Water UK's National Storm
Overflow Hub, an open ArcGIS FeatureServer. For each overflow it reports the
current state and only the most recent spill, so the spill history here is
built up by polling and noting each new event.

Names, asset types and yearly totals come from the regulatory annual returns,
published as a second FeatureServer.
"""

import http.client
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import db, net
from .ea import USER_AGENT, log
from .geo import in_region
from .region import membership

LIVE_URL = ("https://services-eu1.arcgis.com/OMdMOtfhATJPcHe3/arcgis/rest/services/"
            "NEH_outlets_PROD/FeatureServer/0/query")
ANNUAL_URL = ("https://services1.arcgis.com/JZM7qJpmv7vJ0Hzx/arcgis/rest/services/"
              "edm_annual_returns_all_years_public/FeatureServer/0/query")

ROOT = Path(__file__).resolve().parent.parent
SUMMARY = ROOT / "site" / "data" / "overflows.json"

SPILLING, QUIET, OFFLINE = 1, 0, -1
# The catchment's outline stops at the estuary's banks, and outfalls often
# discharge into the estuary or just off a bank. One within this distance of
# the catchment, and nearer to it than to any of its neighbours (the
# Torridge, Barnstaple Bay, the Exmoor coast and the rest), counts as the Taw's.
EDGE_M = 1000
CLOCK_SLACK = 300           # an update time may run this far ahead of our clock
RECENT = 48 * 3600          # 'spilled recently' window
HISTORY_WINDOW = 30 * 86400

# Small words that stay lower case inside a name.
SMALL_WORDS = {"of", "the", "and", "to", "at", "via", "on", "in", "by"}
# Words in site names that stay in capitals.
ACRONYMS = {"CSO", "SO", "SSO", "EO", "STW", "STWS", "WTW", "WWTW", "SPS", "PS", "SWS", "TPS", "WPS", "UV"}


def post(url, params, retries=3):
    """POST a FeatureServer query (long WHERE clauses don't fit in a GET)."""
    body = urllib.parse.urlencode({**params, "f": "json"}).encode()
    delay = 2
    for attempt in range(retries):
        req = urllib.request.Request(url, data=body, headers={
            "User-Agent": USER_AGENT, "Accept-Encoding": "gzip",
            "Content-Type": "application/x-www-form-urlencoded"})
        try:
            data = json.loads(net.fetch(req))
            if "error" in data:
                raise RuntimeError(data["error"])
            return data
        except (OSError, http.client.HTTPException, json.JSONDecodeError, RuntimeError) as e:
            if attempt == retries - 1:
                raise
            log(f"overflow request failed ({e}); retrying in {delay}s")
            time.sleep(delay)
            delay *= 2


def seconds(ms):
    return int(ms / 1000) if isinstance(ms, (int, float)) else None


def tidy_site_name(raw):
    """'ALLOTMENT CSO' -> 'Allotment CSO'."""
    words = []
    parts = str(raw).split()
    for i, w in enumerate(parts):
        bare = w.strip("(),").upper()
        if bare in ACRONYMS:
            words.append(w.upper())
        elif 0 < i < len(parts) - 1 and w.lower() in SMALL_WORDS:
            words.append(w.lower())
        else:
            words.append(w.capitalize())
    return " ".join(words)


def tidy_water(raw):
    """'TAW ESTUARY (E)' -> 'Taw Estuary'. The bracketed suffixes mark the
    water's type: (E) estuarine, (C) coastal."""
    text = str(raw or "").split("(")[0].strip()
    words = [w.lower() if i and w.lower() in SMALL_WORDS else w.capitalize() for i, w in enumerate(text.split())]
    return " ".join(words) or None


# ---------------------------------------------------------------- which overflows

def fetch_live():
    data = post(LIVE_URL, {
        "where": "1=1",
        "outFields": "Id,receivingWaterCourse,status,statusStart,latestEventStart,latestEventEnd,lastUpdated,latitude,longitude",
        "returnGeometry": "false", "resultRecordCount": 4000})
    return [f["attributes"] for f in data.get("features", [])]


def fetch_annual():
    """Every South West Water row in the annual returns, a page at a time."""
    rows, offset = [], 0
    while True:
        data = post(ANNUAL_URL, {
            "where": "water_company_name='South West Water'",
            "outFields": "annual_return_year,unique_id,wasc_supplementary_permit_ref_opt,site_name_ea_condat,"
                         "storm_discharge_asset_type,total_spill_duration_hrs_calculated,"
                         "counted_spills_12_24hr_calculated",
            "returnGeometry": "false", "orderByFields": "ObjectId",
            "resultRecordCount": 1000, "resultOffset": offset})
        page = [f["attributes"] for f in data.get("features", [])]
        rows += page
        if not data.get("exceededTransferLimit") or not page:
            return rows
        offset += len(page)
        time.sleep(0.3)


def refresh_overflows(con):
    """Rebuild the list of overflows, their names and yearly totals. Daily."""
    belongs = membership(EDGE_M)
    now = int(time.time())
    seen = []
    for s in fetch_live():
        lat, lon = s.get("latitude"), s.get("longitude")
        if not s.get("Id") or not in_region(lat, lon) or not belongs(lon, lat):
            continue
        con.execute(
            """INSERT INTO overflows (id, water, lat, lon, active, updated) VALUES (?, ?, ?, ?, 1, ?)
               ON CONFLICT(id) DO UPDATE SET water=excluded.water, lat=excluded.lat,
                 lon=excluded.lon, active=1, updated=excluded.updated""",
            (s["Id"], tidy_water(s.get("receivingWaterCourse")), round(lat, 5), round(lon, 5), now))
        seen.append(s["Id"])
    if seen:
        con.execute(f"UPDATE overflows SET active = 0 WHERE id NOT IN ({','.join('?' * len(seen))})", seen)

    # Annual returns: rows from 2024 on carry the live feed's permit ID; older
    # rows are linked to it through the company's own permit reference.
    rows = fetch_annual()
    to_id = {r["wasc_supplementary_permit_ref_opt"]: r["unique_id"]
             for r in rows if r.get("unique_id") and r.get("wasc_supplementary_permit_ref_opt")}
    ours = set(seen)
    latest_year = {}
    for r in rows:
        oid = r.get("unique_id") or to_id.get(r.get("wasc_supplementary_permit_ref_opt"))
        if oid not in ours:
            continue
        try:
            year = int(r["annual_return_year"])
        except (TypeError, ValueError):
            continue
        hours, spills = r.get("total_spill_duration_hrs_calculated"), r.get("counted_spills_12_24hr_calculated")
        con.execute("INSERT OR REPLACE INTO overflow_annual (id, year, hours, spills) VALUES (?, ?, ?, ?)",
                    (oid, year, hours if isinstance(hours, (int, float)) else None,
                     int(spills) if isinstance(spills, (int, float)) else None))
        if year >= latest_year.get(oid, 0):
            latest_year[oid] = year
            con.execute("UPDATE overflows SET name = COALESCE(?, name), asset_type = COALESCE(?, asset_type) WHERE id = ?",
                        (tidy_site_name(r["site_name_ea_condat"]) if r.get("site_name_ea_condat") else None,
                         r.get("storm_discharge_asset_type"), oid))
    con.commit()
    return len(seen)


# ---------------------------------------------------------------- polling

def _record_event(con, oid, status, start, end):
    """Apply the feed's latest event for one overflow to its spill log.

    A new start time means a new spill; if the previous spill was still open,
    it ended at some point we didn't see, recorded as the new spill's start.
    The same start time with the overflow now quiet closes the open spill.
    A quiet overflow whose feed gives no usable end leaves it open; summary
    and detail then take it to have ended when the quiet status began.
    """
    if start is None:
        return
    tail = con.execute("SELECT started, ended FROM overflow_events WHERE id = ? ORDER BY started DESC LIMIT 1",
                       (oid,)).fetchone()
    finished = end if status != SPILLING and end is not None and end >= start else None
    if tail and tail["started"] == start:
        if tail["ended"] is None and finished is not None:
            con.execute("UPDATE overflow_events SET ended = ? WHERE id = ? AND started = ?", (finished, oid, start))
        return
    if tail and start < tail["started"]:
        return  # the feed went backwards; keep what we have
    if tail and tail["ended"] is None:
        con.execute("UPDATE overflow_events SET ended = ? WHERE id = ? AND started = ?", (start, oid, tail["started"]))
    con.execute("INSERT OR IGNORE INTO overflow_events (id, started, ended) VALUES (?, ?, ?)", (oid, start, finished))


def poll_overflows(con):
    ours = {r["id"] for r in con.execute("SELECT id FROM overflows WHERE active = 1")}
    n = 0
    for s in fetch_live():
        oid = s.get("Id")
        if oid not in ours:
            continue
        status = s.get("status")
        con.execute("UPDATE overflows SET status = ?, status_start = ?, last_seen = ? WHERE id = ?",
                    (status, seconds(s.get("statusStart")), seconds(s.get("lastUpdated")), oid))
        _record_event(con, oid, status, seconds(s.get("latestEventStart")), seconds(s.get("latestEventEnd")))
        n += 1
    con.commit()
    return n


# ---------------------------------------------------------------- the map's summary

def state(row, now):
    if row["status"] == OFFLINE:
        return "offline"
    if row["status"] == SPILLING:
        return "spilling"
    last_end = row["last_end"]
    if last_end is not None and now - last_end <= RECENT:
        return "recent"
    return "quiet"


def at_works(asset_type):
    """True for an overflow at a sewage treatment works: an inlet overflow or a
    storm tank, as against one on the sewer network or at a pumping station.
    The annual returns spell the works 'WwTW'."""
    return bool(asset_type) and re.search(r"\bwwtw\b", asset_type, re.I) is not None


def summary(con, now=None):
    """The overflows and their states. `updated` is the feed's own latest
    update to any of them: it can go on answering with old data, so
    `generated`, when it was read, doesn't show how old the states are."""
    now = int(now or time.time())
    rows = con.execute("""
        SELECT o.*, (SELECT MAX(COALESCE(e.ended, CASE WHEN o.status = ? THEN ?
                                                     ELSE MAX(e.started, COALESCE(o.status_start, e.started)) END))
                     FROM overflow_events e WHERE e.id = o.id) AS last_end
        FROM overflows o WHERE o.active = 1 AND o.status IS NOT NULL ORDER BY o.id""", (SPILLING, now)).fetchall()
    out = []
    for r in rows:
        entry = {"id": r["id"], "lat": r["lat"], "lon": r["lon"], "state": state(r, now)}
        if r["name"]:
            entry["name"] = r["name"]
        if r["water"]:
            entry["water"] = r["water"]
        if at_works(r["asset_type"]):
            entry["works"] = True
        if r["status_start"]:
            entry["since"] = r["status_start"]
        if r["last_end"] is not None and r["status"] != SPILLING:
            entry["last_end"] = r["last_end"]
        out.append(entry)
    # A time in the future would hide a feed that has stopped.
    updated = max((r["last_seen"] for r in rows if r["last_seen"] and r["last_seen"] <= now + CLOCK_SLACK), default=None)
    return {"generated": now, "updated": updated, "overflows": out}


def write_summary(con, now=None):
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    tmp = SUMMARY.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(summary(con, now), separators=(",", ":"), ensure_ascii=False))
    tmp.replace(SUMMARY)


def open_end(overflow, started, now):
    """When a spill the log still holds open ended. While the overflow is
    spilling it hasn't (None, which the popup draws up to now). Otherwise the
    feed reported it quiet without a usable end time, and it ended when its
    current status began, or as far as we know when it started."""
    if overflow["status"] == SPILLING:
        return None
    return max(started, overflow["status_start"] or started)


def detail(con, oid, now=None):
    """Everything an overflow's popup shows."""
    now = int(now or time.time())
    o = con.execute("SELECT * FROM overflows WHERE id = ?", (oid,)).fetchone()
    if o is None:
        return None
    since = now - HISTORY_WINDOW
    events = [[e["started"], e["ended"] if e["ended"] is not None else open_end(o, e["started"], now)]
              for e in con.execute(
                  "SELECT started, ended FROM overflow_events WHERE id = ? AND COALESCE(ended, ?) > ? ORDER BY started",
                  (oid, now, since))]
    annual = [[a["year"], round(a["hours"], 1) if a["hours"] is not None else None, a["spills"]] for a in con.execute(
        "SELECT year, hours, spills FROM overflow_annual WHERE id = ? ORDER BY year", (oid,))]
    return {
        "id": o["id"], "name": o["name"], "asset_type": o["asset_type"], "water": o["water"],
        "status": o["status"], "status_start": o["status_start"], "last_seen": o["last_seen"],
        "events": events, "annual": annual,
        "log_started": int(db.get_meta(con, "overflow_log_started", 0)) or None,
    }
