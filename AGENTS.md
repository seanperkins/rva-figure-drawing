# AGENTS.md

Guidance for working in this repository.

## Project Overview

RVA Figure Drawing Calendar is a static site aggregating figure drawing sessions in Richmond, VA. Its scraping, validation, geocoding, ICS/RSS generation, and health reporting run through the shared `rva_calendar_core` package (resolved from sibling `../rva-arts-hub` or `RVA_CALENDAR_CORE_PATH` via `scripts/_core_bootstrap.py`), committing normalized JSON and feeds to `site/data/` for GitHub Pages.

## Development Commands

```bash
# Local development server
cd site && python3 -m http.server 8000
# Visit http://localhost:8000

# Run full pipeline (scrape -> merge -> validate -> geocode -> ICS/RSS/health -> commit & push)
./scripts/update.sh

# Run pipeline directly without git commit/push
python3 scripts/run_pipeline.py

# Refresh specific sources only (locked; preserves all other sources)
python3 scripts/scrape.py --sources visarts,vmfa

# Validate events.json
python3 scripts/validate.py site/data/events.json

# Run unit tests
RVA_CALENDAR_CORE_PATH=../rva-arts-hub python3 -m unittest discover -s tests -v
```

## Architecture

```
Claude CLI + agent-browser  -->  rva_calendar_core pipeline  -->  site/data/  -->  Static Site
(sandboxed, per-source cache)    (validate, merge, geocode,       (events.json,    (GitHub Pages)
                                  ICS/RSS, health, atomic write)   venues.json,
                                                                   calendar.ics,
                                                                   feed.xml,
                                                                   health.json)
```

**Data Flow:**
1. `scripts/update.sh` runs `scripts/run_pipeline.py` under `PipelineLock`.
2. `rva_calendar_core`'s `ClaudeBrowserDriver` invokes Claude CLI with a policy-hardened `agent-browser` sandbox for stale sources from `scripts/sources.json`, with 14-day `cached-fallback` on scrape errors or blocked pages.
3. Events are validated (schema, safe URLs, source domain allowlist, active-window 50% regression guard), deduplicated, geocoded into `site/data/venues.json`, and published atomically with `calendar.ics`, `feed.xml`, and `health.json`.
4. `scripts/update.sh` commits and pushes only the generated `site/data/` files when changed.

**Key Files:**
- `scripts/_core_bootstrap.py` - Resolves `rva_calendar_core`
- `scripts/calendar_config.py` - Vertical configuration (`VerticalConfig`)
- `scripts/sources.json` - Configurable source definitions and domain allowlists
- `scripts/run_pipeline.py` - Locked full pipeline entry point
- `scripts/scrape.py` - Manual refresh (`--force`, `--sources`, `--stats`, `--clear-cache`)
- `scripts/update.sh` - Automation: pipeline -> commit -> push -> notify
- `scripts/validate.py`, `scripts/generate-ics.py`, `scripts/generate-rss.py`, `scripts/geocode.py` - Core CLI shims
- `site/app.js` - Frontend rendering (List, Calendar, and Leaflet Map views)

## Event Data Schema

Each event in `site/data/events.json` has:
- `source`: Source identifier (`visarts`, `studio23`, `artspace`, `artworks`, `vmfa`, `eventbrite`)
- `date`: `YYYY-MM-DD` format (optional `endDate` for multi-day/overnight events)
- `startTime`/`endTime`: `HH:MM` (24-hour Eastern)
- `costValue`: Numeric cost for filtering (`null` if free/unknown)
- `tags`: Array of `["open-session", "instructed", "costumed", "nude"]`
- `status`: `"confirmed"` | `"tentative"` | `"cancelled"`
- `registrationStatus`: `"available"` | `"waitlist"` | `"closed"` | `"sold-out"` | `"unknown"`

## Frontend

Zero-build vanilla JS/HTML/CSS with three views:
- **List view**: Filterable event cards with Google Calendar & single-event ICS export
- **Calendar view**: Monthly grid with event indicators
- **Map view**: Leaflet map pinned with SRI, reading `site/data/venues.json`

Filters: cost (free/paid), type (open-session/instructed), location dropdown.
