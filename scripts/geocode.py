#!/usr/bin/env python3
"""Add missing addresses to venues.json: ``geocode.py [<events.json> <venues.json>]``."""

import sys

from calendar_config import CONFIG
from rva_calendar_core.cli import main

if __name__ == "__main__":
    sys.exit(main(["geocode", *sys.argv[1:]], config=CONFIG))
