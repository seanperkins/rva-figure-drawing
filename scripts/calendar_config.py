"""Figure Drawing settings for the shared calendar core."""

import _core_bootstrap
from rva_calendar_core import VerticalConfig

SITE_URL = "https://seanperkins.github.io/rva-figure-drawing/"

CONFIG = VerticalConfig(
    profile="figure-drawing",
    root=_core_bootstrap.PROJECT_ROOT,
    uid_domain="rvafiguredrawing",
    prodid="-//RVA Figure Drawing//Calendar//EN",
    calendar_name="RVA Figure Drawing",
    calendar_description="Figure drawing sessions in Richmond, VA",
    site_url=SITE_URL,
    feed_url=SITE_URL + "data/feed.xml",
    rss_file="feed.xml",
    future_only=True,
)
