# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/), and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- `storm_overflows` on the MCP server gives `updated`, South West Water's own latest update, and `delayed`, true when that is more than two hours old.
- `/api/health`, which says whether each feed's data is arriving, whether the nightly archive and weekly map rebuild are up to date, and the headline figures, for a status page to read. It goes by the age of the data, so it notices a feed that still answers but has stopped updating.
- `make data-refresh`, which downloads the map overlays' sources again where the cached copy is more than a day old, as `make data` used to. The weekly `floodwatch-data` service runs it.
- `scripts/level_chart.py`, which draws one gauge's level today, from midnight to its latest reading, as an SVG chart from the live site, with levels of your choice marked across it. It uses only the standard library and stands alone, so it can be downloaded and run by itself.
- Rain radar over the map, from RainViewer, switched on from the legend, with the latest frame's time, blended into the basemap so the coast and roads show through. It is off until switched on, because its images come from RainViewer's servers.

### Changed
- `make data` rebuilds the map overlays from the downloads cached in `.cache/overpass/`, however old, and downloads only what is missing, so a rebuild after a code change takes seconds rather than as long as twenty minutes when Overpass is busy.
- The MCP server's design moves to `docs/mcp-server-design.md`, rewritten as a record of how the server is built and why, and linked from the README. The build plan that sat beside it is gone; it served the build, not readers.

### Fixed
- Storm overflows are no longer shown as spilling now when South West Water's feed has stopped updating, as it did on 30 December 2026 while still answering. After two hours without an update the map fades them, the legend says since when, popups give the state as last reported, and an open spill's length stops growing.
- The legend's entry for tidal gauges reads "Tidal level", not "Tidal level (m AOD)": Braunton reads in metres at the gauge, and each popup gives the gauge's own unit.
- Braunton, on the River Caen, is drawn as a tidal gauge. The Environment Agency publishes its readings as river stage rather than tidal level, but they rise and fall with each tide, and the Agency names the river "River Caen (Tidal)". A stage gauge on a river named as tidal is now a tidal gauge.
- The gauge at North Tawton North Street sits on water OpenStreetMap doesn't map, most likely a culvert under the town, so no stream was drawn for it. A gauge with no mapped water within 50 m now takes the nearest stream within 300 m, provided no river is that close, and the unnamed stream above North Tawton is drawn with the rivers.
- In a short window, such as one with a weather warning banner, the map opened with Barnstaple and the estuary behind the legend: where the catchment only fits a zoom level out, the map stays at the closer zoom and now centres the catchment beside the legend, not in the middle of the whole map.
- The MCP server counts an IPv6 client's requests by its /64, not its single address, so one host cannot step through its /64 to use the whole budget.
- A connection over the MCP server's cap is answered with a 503 and `Retry-After` before it closes, so Caddy passes on a 503 rather than a 502.
- The MCP server escapes control characters in every line it logs, those for malformed requests included, on every Python it supports, not only 3.12 and later.
- A tool that returns NaN, infinity, or something other than an object is a tool failure, not invalid JSON or a malformed result.
- `conditions` given a gauge and a kind that doesn't match it says what kind the gauge is, rather than returning nothing.
- `drought` gives the report's publication date as GOV.UK wrote it when it can't be read, rather than failing.
- Two rate-limit tests no longer depend on how fast the machine runs them: `make_server` takes the rate limiter's clock.

## [2.1.0] - 2026-11-27

AI assistants can now answer questions about the Taw from the same data as the map, through Floodwatch's read-only MCP server.

### Added
- An MCP server at `https://tawriver.watch/mcp`, with nine read-only tools reading the site's own data.
- Limits on the MCP server: 300 requests a minute per address, 600 overall, 8 at once, and 24 connections open.
- A systemd unit that confines the MCP server to loopback, with Caddy routes to it.
- `stdmcp/`, a standard-library MCP transport that imports nothing from Floodwatch, with its own tests and README.
- An Agents tab that says how to connect an assistant, including from Dispatch, and lists the tools.
- A server card at `/mcp/server-card`, an AI Catalog at `/.well-known/ai-catalog.json`, `llms.txt`, and `robots.txt`.
- The River Bray in its own colour, raspberry, with its own entry in the legend.
- Dartmoor and Exmoor national parks, shaded pale green and named on the map, with a legend entry to hide them.
- The four streams the Environment Agency gauges, such as Landkey Brook, drawn with the rivers.
- Diagrams in the READMEs of how the site, the server, and the MCP server work.
- Figures drawn by `make figures`: the catchment's outline, the flow forecast's scaling, and what turns a gauge amber or red.

### Changed
- The server works out each gauge's state and the scaled flow forecast, so the map and the MCP server agree.
- A stale gauge loses its trend on the server as well as on the map.
- A gauge's popup says when its level is near the top of its typical range.
- The A30 and Tarka Line names sit clear of the gauges at the opening zoom.
- The Taw runs on through its tidal reach to Barnstaple's Long Bridge instead of stopping at Bishops Tawton.
- A new README screenshot, with the Agents tab, captured with no basemap tiles missing.
- The documentation and the About page match the server as deployed, MCP server included.
- The first nightly export rewrote v1's archive files once, in v2's format, without changing any reading or spill.

### Fixed
- `.ssh/` is ignored because on the server the checkout is the `floodwatch` user's home, with the deploy key in it.
- The tests no longer overwrite the map's `site/data/live.json`.

## [2.0.0] — 2026-11-23

Floodwatch is rewritten from scratch, keeping only v1's data. The site moves from DigitalOcean's App Platform, where an hourly GitHub Actions job committed CSVs that the page downloaded and parsed on every visit, to its own server, which polls every feed every five minutes, keeps the readings in SQLite and sends the page about 10 KB of current readings, with each gauge's history fetched only when its popup opens.

### Added
- Readings every 5 minutes rather than every hour, for gauges, storm overflows, flood warnings, Met Office warnings and power cuts.
- Gauge markers with the reading printed on them, a rising, falling or steady badge, and amber and red as a river nears and passes the top of its typical range, sized for phones.
- Clustering of gauges, and of storm overflows, that would overlap, with the most urgent state among them shown on the cluster.
- An "All time" range on every chart, with hourly or longer buckets that keep the highest level and the total rain, and "Download as CSV" with every reading a gauge has.
- Met Office weather warnings for Devon, as a banner in the warning's colour.
- National Grid Electricity Distribution's live power cuts in the catchment.
- The Environment Agency's drought status and South West Water's hosepipe bans, as a tag in the header.
- The next 48 hours of forecast rain at each rain gauge, and a fortnight's river flow forecast for the Taw at Umberleigh, from GloFAS through Open-Meteo, scaled to the measured flow.
- The Tarka and Dartmoor lines into Exeter, the A377 and the A30 west of Exeter, the catchment's other rivers and, from zoom 12, its streams.
- A catchment outline built from the Environment Agency's WFD operational catchment and river water bodies, and one test of which gauges, overflows, flood areas and power cuts belong to it.
- `archive/`, every reading since 13 January 2026 and every spill since 3 June 2026 in v1's CSV format, pushed nightly from the server and loaded by a new server's first poll.
- A dark theme, following the system setting, with a toggle.
- systemd units and a Caddyfile for running on an Ubuntu server, in `deploy/`.
- 195 Python tests and 26 JavaScript tests, run on every pull request.

### Changed
- The server, the poller and the overlay builder use only the Python standard library; the page uses Leaflet and Leaflet.markercluster, served from the site and checked against pinned checksums, and loads nothing else from outside but Esri's map tiles.
- The flood warning banner lists each warning with its message and a "Show on map" button.
- Storm overflows spilling now are shown when the page opens; those that spilled in the last 48 hours, are quiet or are offline can be switched on from the legend.
- The legend moves to the bottom left, and the opening view fits the whole catchment beside it.

### Removed
- The App Platform app, `refresh.php`, and the hourly data workflow.
- Chart.js and PapaParse.
- The 16 storm overflows v1 listed that are outside the Taw catchment, in the Torridge estuary and on the Exmoor coast.

## [1.5.1] — 2026-09-10

### Changed
- Switched basemap tiles from CartoDB Positron to Esri World Light Gray (Base + Reference layers) — CARTO began watermarking unauthenticated tile requests in late Aug 2026, requiring an API key to remove the watermark. Esri's raster tiles remain free without a key and match Positron's muted aesthetic. Maximum zoom drops from 19 to 16, sufficient for catchment monitoring at street-detail.

## [1.5.0] — 2026-06-03

### Added
- Storm overflow (CSO) layer covering ~75 South West Water sites in the Taw catchment, sourced live from SWW's contribution to Water UK's National Storm Overflow Hub (open ArcGIS REST FeatureServer)
- Per-site event log accumulator: `process_cso()` in `fetch_data.py` polls the live feed each hour, detects state transitions, and appends new events to `data/cso_<permit_id>.csv`. Idempotent — re-running with no upstream changes is a no-op
- CSO frontend layer: purple-shaded circle markers (status-driven colours), Tier-A markers (active or recent <48h) visible at all zoom levels, Tier-B markers (quiet, offline) fade in at zoom ≥ 11 to avoid catchment-overview clutter
- CSO popups with current state, asset type, permit ID, EDM last-ping, "This month" + "Last 30 days" spill totals, an adaptive recent-activity panel (event list for ≤3 events, daily-totals histogram for >3), and a multi-year annual hours bar chart
- "(monitoring started 3rd Jun 2026)" subtitle next to the "Last 30 days" heading so users understand the chart fills out as polling accumulates history
- One-off historical backfill (`fetch_cso_history.py`): pulls 2021–2025 annual returns from Water UK's All-Years FeatureServer, joins old WaSC permit refs to new DEFRA IDs, writes `data/cso_sites_meta.csv` + `data/cso_annual_history.csv`
- Marker hierarchy by asset type: 22px circles for major facilities (wastewater treatment works sites — Inlet SO at WwTW, Storm tank at WwTW); 14px for minor (sewer-network overflows, pumping stations)
- Hover tooltips on every CSO marker with the expanded site name ("Chulmleigh Wastewater Treatment Works Settled Storm Overflow" rather than the compressed "Chulmleigh WWTW SSO") so users unfamiliar with water-industry acronyms can identify markers at a glance
- Hover tooltips on every EA station marker (river-level, tidal, rainfall) showing the station name — complements the value already shown in-marker
- `expandAcronyms` helper expands water-industry shorthand (WWTW, STW, SSO, CSO, PS, etc.) in popup titles and tooltips
- 27 new Python tests covering the CSO event-log state machine (`tests/test_fetch_cso.py`)
- 50 new JavaScript tests covering CSO marker rendering, visual-state mapping, asset-type classification, acronym expansion, stats computation, overlap detection, and zoom-fade behaviour (`js-tests/floodwatch-cso.test.js`)
- New CSS variable `--accent-cso: #b48ed4` (bright lavender, readable on the dark popup background)

### Changed
- Legend reorganised into two columns on desktop (Monitoring Stations + Trend + Storm Overflow on the left; Rivers + Railway on the right) — halves the legend height and stops it overlapping Leaflet's zoom controls
- Test count: 104 → 181 (91 Python + 90 JavaScript)
- README "Data Source" section renamed to "Data Sources" and expanded with SWW + Annual Returns endpoints
- README hero image updated to show the deployed CSO layer alongside the existing marker types

## [1.4.1] — 2026-03-04

### Fixed
- Red console errors on static deployment — switched `detectBackend()` from POST to GET and `fetchFloodWarnings()` from `fetch()` to XHR so CORS failures are silent
- CSV fallback warning disappearing too quickly — added persistent "No live data fetched" line to refresh summary, extended display time

## [1.4.0] — 2026-03-04

### Added
- CORS fallback for Refresh Data — tries EA API first, falls back to cached CSV data (updated hourly by GitHub Actions) if CORS-blocked, auto-recovers when EA restores headers
- Explicit log messages distinguishing live EA API data from cached data during refresh

### Fixed
- `detectBackend()` false positive on static deployments — `refresh.php` exists as a static file, HEAD returned 200; switched to POST + JSON parse check
- Flood status bar not shown when EA API is unreachable — now displays default green status dot

## [1.3.1] — 2026-02-22

### Fixed
- Version tag and GitHub link not left-aligned on mobile — compound padding from `.header-meta` and `.github-link` overrides

## [1.3.0] — 2026-02-22

### Added
- Version tag displayed in site header next to "View on GitHub" link — shows git tag on releases, commit hash between releases
- `version.json` auto-updated by pre-commit hook via `git describe --tags --always`
- Pre-commit hook (`version-json`) in `.pre-commit-config.yaml` to keep version in sync

### Fixed
- Dartmoor Line GeoJSON trim adjusted — previous cut was too aggressive, leaving a visible gap near Colebrooke

### Changed
- Atomic file writes for all CSV operations (`fetch_data.py`, `serve.py`, `refresh.php`) — write to temp file, fsync, rename
- API retry with exponential backoff and jitter in `serve.py` (3 attempts, `2^n + random` delay)
- Bind warning when dev server listens on all interfaces (`::` or `0.0.0.0`)
- Added jitter to `fetch_data.py` backoff for consistency
- Test count: 95 → 104 (64 Python + 40 JavaScript)

## [1.2.0] — 2026-02-21

### Added
- Ruff linting and format checks in CI (`ruff check .`, `ruff format --check .`)
- Expanded ruff lint rules: `UP` (pyupgrade), `B` (bugbear), `SIM` (simplify), `RUF`
- ARIA attributes: `aria-live="polite"` on flood status, `aria-busy` on refresh button, `role="button"` and `aria-expanded` on flood warnings summary
- `prefers-reduced-motion` media query — disables spinner, warning pulse, and log slide-in animations
- Response validation (`if (!resp.ok)`) on all `fetch()` calls (GeoJSON overlays, EA API, flood warnings, backend sync)

### Fixed
- Red console error (`OPTIONS 405`) on every page load from backend detection — switched to silent `XMLHttpRequest`
- Data freshness timestamp and flood status delayed ~2s on load — show timestamp immediately after markers, run network probes non-blocking

### Changed
- Synced `pyproject.toml` version to `1.2.0`
- Pre-commit hooks now filter to Python files only (skip JS/CSS/JSON/GeoJSON)
- Expanded `.gitignore` with standard exclusions (`.env`, `venv/`, IDE dirs, `*.log`)
- Applied ruff auto-fixes: `timezone.utc` → `UTC` alias, removed redundant `"r"` mode args

## [1.1.0] — 2026-02-21

### Fixed
- Popup buttons (time range, forecast, tidal/discharge tabs) not responding to clicks after the v1.0.0 refactor — event delegation listener was registered after the popup had already opened
- Canvas loading text ("Loading forecast…", "Loading discharge data…") stretched and distorted — intrinsic canvas size was not synced to CSS display size before drawing

### Added
- 15 UI integration tests for `floodwatch.js` covering event delegation, canvas coordinate handling, popup HTML generation, init() wiring, and marker construction
- `sizeCanvasToDisplay()` helper that syncs canvas resolution to CSS display size with DPR scaling
- Test harness (`setup-ui.js`) that loads `floodwatch.js` into jsdom with mocked Leaflet, Chart.js, and Papa Parse

### Changed
- Test count: 80 → 95 (55 Python + 40 JavaScript)
- Updated project structure in README.md and CONTRIBUTING.md to reflect external CSS/JS files

## [1.0.0] — 2026-02-21

### Changed
- Extracted inline `<style>` (1,105 lines) to `css/floodwatch.css`
- Extracted inline `<script>` (1,662 lines) to `js/floodwatch.js`
- Replaced all `onclick` handlers with `addEventListener` event delegation
- Replaced inline `style` attributes with CSS classes or CSSOM
- Tightened CSP: removed `'unsafe-inline'` from `script-src`
- Added CDN domains to `connect-src` for source map loading
- `index.html` reduced from 2,842 lines to 75 lines

## [0.6.0] — 2026-02-21

### Added
- Pre-commit hooks with ruff (linting and formatting on every commit)
- Content-Security-Policy headers on all `serve.py` responses
- Python type hints on all function signatures in `fetch_data.py` and `serve.py`
- Prerequisites section in README, CONTRIBUTING.md, and TESTING.md
- Governance files: CONTRIBUTING.md, CODE_OF_CONDUCT.md, SECURITY.md, CHANGELOG.md
- Issue templates (bug report, feature request) and pull request template
- `.editorconfig` for consistent formatting across editors
- `.github/dependabot.yml` for automated dependency updates (pip, npm, GitHub Actions)
- Branch protection on `main` requiring CI to pass before merge

### Changed
- Python code reformatted by ruff (consistent style across all `.py` files)
- Removed 19 unused imports across Python source and test files
- `pyproject.toml` now includes ruff configuration (line length, lint rules, quote style)

## [0.5.0] — 2026-02-21

### Added
- Test suite with 80 tests: 55 Python (pytest) and 25 JavaScript (Vitest)
- CI workflow running Python and JS tests on push and pull request
- TESTING.md with full test documentation
- INSTALL.md with deployment guides for all four methods

### Changed
- README.md restructured — deployment and test documentation split into dedicated files

## [0.4.0] — 2026-02-20

### Added
- Security audit fixes: HTML escaping, input validation, Content-Security-Policy considerations
- Linked back to live site from README

### Fixed
- Tidal data corrected — all historical CSV rows now use mAOD instead of m

## [0.3.0] — 2026-02-13

### Added
- Open-Meteo rainfall forecast (48-hour) in station popups with Fcst toggle button
- River discharge forecast tab on Barnstaple (Tidal) popup — 7 days hindcast + 14 days forecast from GloFAS v4
- Normal flow and high flow (Q10) reference lines on discharge chart from NRFA 66-year record
- Catchment area display for discharge context

### Fixed
- Bug in catchment area calculation for river discharge

## [0.2.0] — 2026-02-12

### Added
- EA flood warnings and alerts banner — monitors 15 flood area IDs across the Taw catchment
- Tarka Line and Dartmoor Line railway overlays with station markers
- Dartmoor Line spur and Hollocombe Water tributary
- Warnings vs Alerts documentation in README

### Fixed
- Trend indicator calculation
- CSS popover styling

## [0.1.0] — 2026-02-11

### Added
- Interactive flood monitoring dashboard for the River Taw catchment
- 19 monitoring stations: 11 river level, 1 tidal, 8 rainfall (all from the EA Flood Monitoring API)
- Leaflet map with CartoDB Positron basemap and Chart.js time-series popups
- River overlays (Taw, Mole, Little Dart, Yeo, Lapford Yeo, Crooked Oak) with flow direction arrows
- Trend indicators (rising/falling/steady) via linear regression over last hour of readings
- High water level warning — markers turn red above 70% of typical range
- Mobile-responsive layout with two breakpoints (768px tablets, 480px phones)
- `fetch_data.py` — bulk historical data fetcher with 28-day chunking
- `serve.py` — local Python dev server with refresh proxy and rate limiting
- `refresh.php` — PHP refresh endpoint for LAMP deployments
- GitHub Actions workflow for hourly CSV data updates
- Digital Ocean App Platform deployment config (`.do/app.yaml`)
- Open Graph social media preview image

### Fixed
- Legend positioning on mobile (multiple iterations)
- Safari address bar overlap after refresh
- Text overflow in popup boxes
- GitHub Actions deprecation warning

[Unreleased]: https://github.com/aallan/floodwatch/compare/v2.1.0...HEAD
[2.1.0]: https://github.com/aallan/floodwatch/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/aallan/floodwatch/compare/v1.5.1...v2.0.0
[1.5.1]: https://github.com/aallan/floodwatch/compare/v1.5.0...v1.5.1
[1.5.0]: https://github.com/aallan/floodwatch/compare/v1.4.1...v1.5.0
[1.4.1]: https://github.com/aallan/floodwatch/compare/v1.4.0...v1.4.1
[1.4.0]: https://github.com/aallan/floodwatch/compare/v1.3.1...v1.4.0
[1.3.1]: https://github.com/aallan/floodwatch/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/aallan/floodwatch/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/aallan/floodwatch/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/aallan/floodwatch/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/aallan/floodwatch/compare/v0.6.0...v1.0.0
[0.6.0]: https://github.com/aallan/floodwatch/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/aallan/floodwatch/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/aallan/floodwatch/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/aallan/floodwatch/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/aallan/floodwatch/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/aallan/floodwatch/releases/tag/v0.1.0
