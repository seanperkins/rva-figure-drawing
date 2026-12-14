#!/usr/bin/env python3
"""Refresh the calendar (same as run_pipeline.py), or inspect the scrape cache.

Usage:
    python3 scrape.py                  # normal run with caching
    python3 scrape.py --force          # ignore the cache
    python3 scrape.py --sources a,b    # refresh these sources now
    python3 scrape.py --stats          # show cache statistics
    python3 scrape.py --clear-cache    # drop all cached data
"""

import argparse
import sys

from run_pipeline import run
from scrapers import get_cache


def expire(source_ids: list) -> None:
    """Make these sources stale while keeping their last good events for fallback."""
    cache = get_cache()
    for source_id in source_ids:
        if source_id in cache.cache:
            cache.cache[source_id].scraped_at = ""
    cache.save()


def main() -> int:
    parser = argparse.ArgumentParser(description="Scrape figure drawing events")
    parser.add_argument("--force", action="store_true", help="ignore the cache")
    parser.add_argument("--sources", "-s", help="comma-separated source ids to refresh now")
    parser.add_argument("--stats", action="store_true", help="show cache statistics")
    parser.add_argument("--clear-cache", action="store_true", help="clear all cached data")
    args = parser.parse_args()

    if args.stats:
        stats = get_cache().get_stats()
        print(f"Total sources cached: {stats['total_sources']}")
        for source, info in stats["sources"].items():
            state = "EXPIRED" if info["expired"] else "valid"
            print(f"  - {source}: {info['event_count']} events, "
                  f"{info['age_minutes']} min old ({state})")
        return 0
    if args.clear_cache:
        get_cache().invalidate_all()
        print("Cache cleared")
        return 0
    if args.sources:
        expire([source_id.strip() for source_id in args.sources.split(",")])
    return run(["--force"] if args.force else [])


if __name__ == "__main__":
    sys.exit(main())
