#!/usr/bin/env python3
"""Draw one gauge's level today, from midnight to its latest reading, as SVG.

    python3 scripts/level_chart.py 50132                   # Newnham Bridge, to level-50132.svg
    python3 scripts/level_chart.py 50132 -o taw.svg --line 1.5 --line 2
    python3 scripts/level_chart.py 50132 --url http://localhost:8090
    python3 scripts/level_chart.py 50132 --data history.json   # an MCP station_history result, saved

It reads the gauge's readings from Floodwatch's own API, so it needs nothing
but the network and the standard library, and runs as a single file. With
--data it reads them from a file instead: the API's answer, or the result of
the MCP server's station_history tool, saved as JSON, for where the site
can't be reached. The
chart starts at midnight UK time; before 3 am it starts at the previous
midnight, so there is something to see. Lines given with --line are drawn
across it, dashed and labelled, with the top of the gauge's typical range.
Each chart carries its own light background, so it reads the same anywhere.
"""

import argparse
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from html import escape

try:
    from zoneinfo import ZoneInfo
    UK = ZoneInfo("Europe/London")
except Exception:  # no time zone data: show UTC, and say so
    UK = None

SITE = "https://tawriver.watch"
USER_AGENT = "floodwatch-level-chart/1.0 (+https://github.com/aallan/floodwatch)"
W, H = 1200, 750
LEFT, RIGHT, TOP, BOTTOM = 110, 50, 150, 110
BLUE, INK, SECONDARY, MUTED, GRID, BG = "#2a78d6", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#fcfcfb"
AMBER, RED = "#ba7517", "#c0392b"


def local(t):
    return t.astimezone(UK) if UK else t


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch(url, station_id):
    """The gauge's last two days of readings, named with its river where live.json gives one."""
    base = url.rstrip("/")
    data = get(f"{base}/api/stations/{station_id}/readings?days=2")
    try:
        river = next((s.get("river") for s in get(f"{base}/data/live.json")["stations"] if s["id"] == station_id), None)
    except Exception:  # noqa: BLE001 - the name alone will do
        river = None
    if river:
        data["name"] = f"{river} at {data.get('name', station_id)}"
    return data


def from_mcp(result):
    """The API's shape, from an MCP station_history result."""
    station = result.get("station") or {}
    return {
        "id": station.get("id"), "name": station.get("name", "Gauge"),
        "typical": result.get("typical_range_m"),
        "readings": [[int(datetime.fromisoformat(r["time"]).timestamp()), r.get("level_m", r.get("rain_mm"))]
                     for r in result.get("readings", [])],
    }


def load(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "structuredContent" in data:
        data = data["structuredContent"]
    return from_mcp(data) if isinstance(data, dict) and "station" in data else data


def window(readings, now=None):
    """The readings from midnight UK time (or the midnight before, before 3 am) to the last one."""
    points = [(datetime.fromtimestamp(ts, timezone.utc), v) for ts, v in readings if v is not None]
    if not points:
        raise ValueError("no readings")
    last = local(points[-1][0])
    start = last.replace(hour=0, minute=0, second=0, microsecond=0)
    if last - start < timedelta(hours=3):
        start -= timedelta(days=1)
    return start, [(t, v) for t, v in points if t >= start]


def svg(data, lines=(), now=None):
    name = data.get("name", data.get("id", "Gauge"))
    start, points = window(data["readings"], now)
    end = points[-1][0]
    typical_top = (data.get("typical") or [None, None])[1]
    rules = [(v, f"{v:g} m") for v in lines]
    if typical_top is not None:
        rules.append((typical_top, f"Top of typical range, {typical_top:.2f} m"))
    values = [v for _, v in points]
    lo = min(values + [r for r, _ in rules if r <= max(values) + 0.5])
    hi = max(values + [r for r, _ in rules if r <= max(values) + 0.5])
    pad = max(0.05, (hi - lo) * 0.1)
    ymin, ymax = max(0.0, lo - pad), hi + pad
    span = (end - start).total_seconds() or 1

    def x(t):
        return LEFT + (t - start).total_seconds() / span * (W - LEFT - RIGHT)

    def y(v):
        return TOP + (ymax - v) / (ymax - ymin) * (H - TOP - BOTTOM)

    peak = max(points, key=lambda p: p[1])
    last = points[-1]
    hhmm = lambda t: local(t).strftime("%H:%M")  # noqa: E731
    zone = "UK time" if UK else "UTC"
    day = local(end).strftime("%-d %B %Y")
    since = "midnight" if local(start).date() == local(end).date() else "midnight yesterday"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           'font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Helvetica, Arial, sans-serif" role="img">',
           f'<title>{escape(name)}: {last[1]:.2f} m at {hhmm(last[0])}, peak {peak[1]:.2f} m at {hhmm(peak[0])}</title>',
           f'<rect width="{W}" height="{H}" fill="{BG}"/>',
           f'<text x="{LEFT}" y="62" font-size="34" font-weight="600" fill="{INK}">{escape(name)}</text>',
           f'<text x="{LEFT}" y="104" font-size="24" fill="{SECONDARY}">{day}, {since} to {hhmm(last[0])}. '
           f'Peak {peak[1]:.2f} m at {hhmm(peak[0])}; now {last[1]:.2f} m.</text>']
    # Grid: about five steps, at a round interval.
    step = next(s for s in (0.05, 0.1, 0.2, 0.25, 0.5, 1.0, 2.0) if (ymax - ymin) / s <= 6)
    v = (int(ymin / step) + 1) * step
    while v < ymax:
        out.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{y(v):.1f}" y2="{y(v):.1f}" '
                   f'stroke="{GRID}" stroke-width="1.5"/>')
        out.append(f'<text x="{LEFT - 14}" y="{y(v) + 8:.1f}" font-size="22" text-anchor="end" '
                   f'fill="{MUTED}">{v:.2f} m</text>')
        v += step
    # Hours along the bottom, every 2 or 4.
    every = 2 if span <= 16 * 3600 else 4
    t = local(start)
    while t <= local(end):
        out.append(f'<text x="{x(t):.1f}" y="{H - BOTTOM + 40}" font-size="22" text-anchor="middle" '
                   f'fill="{MUTED}">{t:%H:%M}</text>')
        t += timedelta(hours=every)
    for value, label in rules:
        if ymin <= value <= ymax:
            colour = RED if value >= (typical_top or 99) else AMBER
            out.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{y(value):.1f}" y2="{y(value):.1f}" stroke="{colour}" '
                       'stroke-width="2" stroke-dasharray="10 8"/>')
            out.append(f'<text x="{W - RIGHT - 8}" y="{y(value) - 10:.1f}" font-size="20" text-anchor="end" '
                       f'fill="{colour}">{escape(label)}</text>')
    path = " ".join(f'{"M" if i == 0 else "L"}{x(t):.1f},{y(v):.1f}' for i, (t, v) in enumerate(points))
    floor = f"L{x(last[0]):.1f},{y(ymin):.1f} L{x(points[0][0]):.1f},{y(ymin):.1f} Z"
    out.append(f'<path d="{path} {floor}" fill="{BLUE}" fill-opacity="0.10"/>')
    out.append(f'<path d="{path}" fill="none" stroke="{BLUE}" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>')
    # The peak and the latest reading, labelled; one label if they are the same or close.
    marks = [(last, "end")]
    if x(last[0]) - x(peak[0]) > 120:
        marks.insert(0, (peak, "middle"))
    for (t, v), anchor in marks:
        out.append(f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="7" fill="{BLUE}" stroke="{BG}" stroke-width="3"/>')
        out.append(f'<text x="{x(t):.1f}" y="{y(v) - 18:.1f}" font-size="24" font-weight="600" '
                   f'text-anchor="{anchor}" fill="{INK}">{v:.2f} m</text>')
    out.append(f'<text x="{LEFT}" y="{H - 24}" font-size="18" fill="{MUTED}">Environment Agency readings every 15 minutes, {zone}, '
               'via Floodwatch (tawriver.watch). Open Government Licence v3.0.</text>')
    out.append("</svg>")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("station", help="the gauge's ID, as list_stations or the map's popups give it (Newnham Bridge is 50132)")
    ap.add_argument("-o", "--out", help="where to write the SVG (default level-<station>.svg)")
    ap.add_argument("--line", type=float, action="append", default=[], help="a level to draw across the chart, in metres")
    ap.add_argument("--url", default=SITE, help=f"the Floodwatch server to read from (default {SITE})")
    ap.add_argument("--data", help="read the readings from this JSON file instead: the API's answer or a station_history result")
    ap.add_argument("--title", help="the chart's title (default the river and gauge, where known)")
    args = ap.parse_args()
    try:
        data = load(args.data) if args.data else fetch(args.url, args.station)
        if args.title:
            data["name"] = args.title
        chart = svg(data, args.line)
    except Exception as e:  # noqa: BLE001 - one line for whoever ran it
        sys.exit(f"level_chart: {e}")
    out = args.out or f"level-{args.station}.svg"
    with open(out, "w", encoding="utf-8") as f:
        f.write(chart)
    print(out)


if __name__ == "__main__":
    main()
