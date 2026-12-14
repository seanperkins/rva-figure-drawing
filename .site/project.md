---
schemaVersion: 1
slug: rva-figure-drawing-calendar
title: "RVA Figure Drawing Calendar"
tagline: "Daily-updated Richmond, VA figure drawing session calendar with ICS and RSS."
why: "Open figure drawing sessions in Richmond live across small studios and community calendars that rarely publish feeds. I built a daily scraper and weekly discovery job that turns them into one clean schedule."
kind: data
tags: ["rva", "calendar", "scraper", "python"]
launched: 2026-01-28
links:
  play: https://seanperkins.github.io/rva-figure-drawing/
  repo: https://github.com/seanperkins/rva-figure-drawing
facts:
  platform: ["web", "ICS", "RSS"]
  tech: ["Python", "Leaflet", "GitHub Pages"]
  builtWith: "Python and vanilla JS, written with Claude Code"
---

- Scrapes Richmond studio and community figure drawing listings daily and normalizes them into one static calendar.
- Runs a weekly discovery job to surface newly listed local figure drawing sessions.
- Publishes subscribable ICS and RSS feeds on GitHub Pages with zero runtime backend.
- Shows upcoming sessions on a Leaflet map of Richmond studios.
- Shares one calendar core with its sibling scenes in the RVA Indie Arts Hub, keeping last good listings and per-source health data when a scrape fails.
