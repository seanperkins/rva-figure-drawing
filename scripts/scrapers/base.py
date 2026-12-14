"""Base scraper and JSON-LD helpers from the shared core."""

import _core_bootstrap  # noqa: F401
from rva_calendar_core.drivers.base import (
    BaseScraper, Event, FetchResult, JsonLdExtractor, extract_json_ld,
    find_events_in_json_ld, parse_json_ld_event,
)

from . import cache  # noqa: F401  (binds the default cache to this project)

__all__ = [
    "BaseScraper", "Event", "FetchResult", "JsonLdExtractor", "extract_json_ld",
    "find_events_in_json_ld", "parse_json_ld_event",
]
