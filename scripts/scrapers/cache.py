"""The shared TTL cache, bound to this project's ``.cache`` directory."""

import _core_bootstrap
from rva_calendar_core.cache import (
    DEFAULT_TTL_HOURS, CacheEntry, ScraperCache, configure_default_cache, get_cache, read_json,
)

CACHE_FILE = _core_bootstrap.PROJECT_ROOT / ".cache" / "scraper_cache.json"
SOURCES_FILE = _core_bootstrap.PROJECT_ROOT / "scripts" / "sources.json"
SOURCE_TTLS = {
    source["id"]: source.get("cacheTtlHours", DEFAULT_TTL_HOURS)
    for source in read_json(SOURCES_FILE, [])
}

configure_default_cache(CACHE_FILE, SOURCE_TTLS)

__all__ = ["CacheEntry", "ScraperCache", "SOURCE_TTLS", "get_cache"]
