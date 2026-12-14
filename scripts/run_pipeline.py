#!/usr/bin/env python3
"""Scrape, merge, validate and publish site/data (``--force``, ``--allow-regression``)."""

import sys

from calendar_config import CONFIG
from rva_calendar_core.cli import main
from scrapers.claude_scraper import create_driver


def run(argv: list) -> int:
    return main(["run", *argv], config=CONFIG, scrape=create_driver().scrape)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
