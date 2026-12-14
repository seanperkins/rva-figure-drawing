#!/usr/bin/env python3
"""Write feed.xml: ``generate-rss.py [<events.json> <feed.xml>]``."""

import sys

from calendar_config import CONFIG
from rva_calendar_core.cli import main

if __name__ == "__main__":
    sys.exit(main(["rss", *sys.argv[1:]], config=CONFIG))
