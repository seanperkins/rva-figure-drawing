"""The shared sandboxed Claude driver, narrowed to figure drawing."""

import _core_bootstrap  # noqa: F401
from rva_calendar_core.drivers.claude_browser import SCRAPE_PROMPT, ClaudeBrowserDriver

PROMPT = SCRAPE_PROMPT + (
    "\nThis calendar lists figure drawing and life drawing sessions only. "
    "Leave out every other event.\n"
)


def create_driver(**options) -> ClaudeBrowserDriver:
    return ClaudeBrowserDriver(prompt_template=PROMPT, **options)
