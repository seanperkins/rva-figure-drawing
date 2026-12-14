#!/usr/bin/env python3
"""Refresh the calendar, refresh selected sources, or inspect/clear the scrape cache.

Usage:
    python3 scrape.py                  # normal run with caching
    python3 scrape.py --force          # ignore the cache for all sources
    python3 scrape.py --sources a,b    # refresh only these sources (locked, preserves others)
    python3 scrape.py --stats          # show cache statistics
    python3 scrape.py --clear-cache    # drop all cached data (locked)
"""

import argparse
import sys

from calendar_config import CONFIG
from rva_calendar_core import clear_cache, run_pipeline
from rva_calendar_core.cache import read_json
from rva_calendar_core.geocode import Geocoder
from scrapers import get_cache
from scrapers.claude_scraper import create_driver


def main(argv=None, *, config=None, scrape=None, now_utc=None, geocoder=None) -> int:
    parser = argparse.ArgumentParser(description="Scrape figure drawing events")
    parser.add_argument("--force", action="store_true", help="ignore the cache")
    parser.add_argument("--sources", "-s", help="comma-separated source ids to refresh now")
    parser.add_argument("--stats", action="store_true", help="show cache statistics")
    parser.add_argument("--clear-cache", action="store_true", help="clear all cached data")
    parser.add_argument("--allow-regression", action="store_true",
                        help="allow an active-event count drop over 50%%")
    args = parser.parse_args(argv)

    cfg = config or CONFIG
    if args.stats:
        cache = get_cache() if config is None else None
        if cache is None:
            from rva_calendar_core.cache import ScraperCache
            cache = ScraperCache(cfg.cache_dir / "scraper_cache.json")
        stats = cache.get_stats()
        print(f"Total sources cached: {stats['total_sources']}")
        for source, info in stats["sources"].items():
            state = "EXPIRED" if info["expired"] else "valid"
            print(f"  - {source}: {info['event_count']} events, "
                  f"{info['age_minutes']} min old ({state})")
        return 0
    if args.clear_cache:
        clear_cache(cfg)
        print("Cache cleared")
        return 0

    sources = read_json(cfg.sources_path)
    if not isinstance(sources, list):
        print(f"ERROR: {cfg.sources_path} is not a JSON list of sources", file=sys.stderr)
        return 1

    only_sources = None
    if args.sources is not None:
        only_sources = [s.strip() for s in args.sources.split(",") if s.strip()]
        if not only_sources:
            print("ERROR: --sources requires at least one source id", file=sys.stderr)
            return 1

    scraper = scrape or create_driver().scrape
    geo = Geocoder() if geocoder is None else geocoder
    try:
        result = run_pipeline(
            cfg,
            sources,
            scraper,
            now_utc=now_utc,
            geocoder=geo,
            force=args.force or bool(only_sources),
            allow_regression=args.allow_regression,
            only_sources=only_sources,
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    for entry in result.sources:
        detail = f" ({entry['error']})" if entry.get("error") else ""
        print(f"  [{entry['id']}] {entry['status']}: {entry['eventCount']} events{detail}")
    if not result.ok:
        for err in result.errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
