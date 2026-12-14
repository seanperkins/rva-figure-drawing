"""Offline tests for the Figure Drawing migration onto rva_calendar_core.

RVA_CALENDAR_CORE_PATH=../rva-arts-hub python3 -m unittest discover -s tests -v
"""

import dataclasses
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
DATA = ROOT / "site" / "data"
sys.path.insert(0, str(SCRIPTS))

import _core_bootstrap  # noqa: E402,F401
import rva_calendar_core  # noqa: E402
from calendar_config import CONFIG  # noqa: E402
from rva_calendar_core import build_source_allowed_domains, run_pipeline, validate_events  # noqa: E402
from rva_calendar_core import cli  # noqa: E402
from rva_calendar_core.cache import ScraperCache, parse_timestamp  # noqa: E402
from rva_calendar_core.geocode import Geocoder, normalize_address, update_venues  # noqa: E402

CORE = Path(rva_calendar_core.__file__).resolve().parents[1]
NOW = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def python(*args, core=str(CORE), cwd=ROOT):
    env = {k: v for k, v in os.environ.items() if k != "RVA_CALENDAR_CORE_PATH"}
    if core:
        env["RVA_CALENDAR_CORE_PATH"] = core
    return subprocess.run([sys.executable, *map(str, args)], cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=120)


def event(day, title="Open Session", **extra):
    return {
        "source": "visarts",
        "sourceUrl": "https://www.visarts.org/classes/",
        "title": title,
        "date": day,
        "startTime": "18:30",
        "endTime": "21:00",
        "location": "Visual Arts Center of Richmond",
        "address": "1812 W Main St, Richmond, VA 23220",
        "url": "https://app.amilia.com/shop/1",
        **extra,
    }


def vmfa_event(day="2030-01-10", title="VMFA Draw", **extra):
    return event(
        day, title, source="vmfa",
        sourceUrl="https://vmfa.museum/studio-school/",
        location="VMFA Studio School",
        address="200 N Arthur Ashe Blvd, Richmond, VA 23220",
        url="https://vmfa.museum/studio-school/e1",
        **extra,
    )


class TempProject(unittest.TestCase):
    """A throwaway copy of scripts/ so nothing under the repository is written."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data = self.root / "site" / "data"
        self.data.mkdir(parents=True)
        shutil.copytree(SCRIPTS, self.root / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__"))

    def write(self, name, value):
        path = self.data / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path


class ImportTests(unittest.TestCase):
    def test_eventbrite_scraper_imports_against_the_shared_core(self):
        code = ("import sys; sys.path.insert(0, 'scripts'); import scrapers.eventbrite as e; "
                "s = e.create_scraper(); print(s.cache.path); print(s.default_tags)")
        result = python("-c", code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         [str(ROOT / ".cache" / "scraper_cache.json"), "['open-session', 'nude']"])

    def test_core_is_found_without_the_environment_variable(self):
        result = python(SCRIPTS / "validate.py", core=None)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_wrong_core_path_fails_instead_of_falling_back(self):
        result = python(SCRIPTS / "validate.py", core=str(SCRIPTS))
        self.assertEqual(result.returncode, 1)
        self.assertIn("RVA_CALENDAR_CORE_PATH", result.stderr)

    def test_driver_is_sandboxed_and_asks_for_figure_drawing_only(self):
        from scrapers.claude_scraper import create_driver

        calls = []

        def runner(argv, **_):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, "[]", "")

        source = read_json(SCRIPTS / "sources.json")[0]
        self.assertEqual(create_driver(runner=runner, which=lambda _: None).scrape(source), [])
        self.assertIn("figure drawing and life drawing sessions only", calls[0][2])
        self.assertIn("--strict-mcp-config", calls[0])

    def test_blocked_page_falls_back_while_clean_empty_is_empty(self):
        from scrapers.claude_scraper import create_driver

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "site" / "data").mkdir(parents=True)
        shutil.copytree(SCRIPTS, root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        cfg = dataclasses.replace(CONFIG, root=root)
        sources = [s for s in read_json(SCRIPTS / "sources.json") if s["id"] in ("visarts", "vmfa")]
        vmfa_ev = vmfa_event()
        vmfa_ev2 = vmfa_event("2030-01-12", "VMFA Draw 2")

        r1 = run_pipeline(
            cfg, sources,
            lambda s: [event("2030-01-08")] if s["id"] == "visarts" else [vmfa_ev, vmfa_ev2],
            now_utc=NOW, force=True,
        )
        self.assertTrue(r1.ok)
        initial_visarts_ts = next(s["lastSuccessAt"] for s in r1.sources if s["id"] == "visarts")

        def blocked_runner(argv, **_):
            if argv[0] == "agent-browser":
                return subprocess.CompletedProcess(argv, 0, "", "")
            prompt = argv[argv.index("-p") + 1]
            if "visarts.org" in prompt:
                return subprocess.CompletedProcess(
                    argv, 0, '{"blocked": true, "reason": "cloudflare bot check"}', "")
            return subprocess.CompletedProcess(argv, 0, json.dumps([vmfa_ev, vmfa_ev2]), "")

        driver = create_driver(runner=blocked_runner, which=lambda _: None)
        r2 = run_pipeline(cfg, sources, driver.scrape, now_utc=NOW + timedelta(days=2), force=True)
        self.assertTrue(r2.ok)
        visarts_h2 = next(s for s in r2.sources if s["id"] == "visarts")
        self.assertEqual(visarts_h2["status"], "cached-fallback")
        self.assertEqual(visarts_h2["lastSuccessAt"], initial_visarts_ts)
        self.assertEqual(len([e for e in r2.events if e["source"] == "visarts"]), 1)

        def empty_runner(argv, **_):
            if argv[0] == "agent-browser":
                return subprocess.CompletedProcess(argv, 0, "", "")
            prompt = argv[argv.index("-p") + 1]
            if "visarts.org" in prompt:
                return subprocess.CompletedProcess(argv, 0, "[]", "")
            return subprocess.CompletedProcess(argv, 0, json.dumps([vmfa_ev, vmfa_ev2]), "")

        driver2 = create_driver(runner=empty_runner, which=lambda _: None)
        r3 = run_pipeline(cfg, sources, driver2.scrape, now_utc=NOW + timedelta(days=3), force=True)
        self.assertTrue(r3.ok)
        visarts_h3 = next(s for s in r3.sources if s["id"] == "visarts")
        self.assertEqual(visarts_h3["status"], "empty")
        self.assertNotEqual(visarts_h3["lastSuccessAt"], initial_visarts_ts)

    def test_targeted_sources_and_locked_clear_cache(self):
        import scrape as scrape_mod
        from rva_calendar_core.lock import PipelineLock

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "site" / "data").mkdir(parents=True)
        shutil.copytree(SCRIPTS, root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        sources = [s for s in read_json(SCRIPTS / "sources.json") if s["id"] in ("visarts", "vmfa")]
        (root / "scripts" / "sources.json").write_text(json.dumps(sources), encoding="utf-8")
        cfg = dataclasses.replace(CONFIG, root=root)
        vmfa_ev = vmfa_event()
        vmfa_ev2 = vmfa_event("2030-01-12", "VMFA Draw 2")

        visited = []
        rc = scrape_mod.main(
            ["--sources", "visarts"], config=cfg, now_utc=NOW, geocoder=False,
            scrape=lambda s: visited.append(s["id"]) or [event("2030-01-08", "VisArts 1")],
        )
        self.assertEqual(rc, 0)
        self.assertEqual(visited, ["visarts"])

        r_both = run_pipeline(
            cfg, sources,
            lambda s: [event("2030-01-08", "VisArts 1")] if s["id"] == "visarts" else [vmfa_ev, vmfa_ev2],
            now_utc=NOW, force=True,
        )
        self.assertTrue(r_both.ok)

        visited.clear()
        rc2 = scrape_mod.main(
            ["--sources", "visarts"], config=cfg, now_utc=NOW + timedelta(days=3), geocoder=False,
            scrape=lambda s: visited.append(s["id"]) or [event("2030-01-09", "VisArts 2")],
        )
        self.assertEqual(rc2, 0)
        self.assertEqual(visited, ["visarts"])
        titles = sorted(e["title"] for e in read_json(root / "site" / "data" / "events.json")["events"])
        self.assertEqual(titles, ["VMFA Draw", "VMFA Draw 2", "VisArts 2"])

        # Authoritative clean empty VisArts followed by --sources vmfa must NOT resurrect VisArts
        rc_empty = scrape_mod.main(
            ["--sources", "visarts"], config=cfg, now_utc=NOW + timedelta(days=4), geocoder=False,
            scrape=lambda s: [],
        )
        self.assertEqual(rc_empty, 0)
        visited.clear()
        rc_vmfa = scrape_mod.main(
            ["--sources", "vmfa"], config=cfg, now_utc=NOW + timedelta(days=5), geocoder=False,
            scrape=lambda s: visited.append(s["id"]) or [vmfa_ev, vmfa_ev2],
        )
        self.assertEqual(rc_vmfa, 0)
        self.assertEqual(visited, ["vmfa"])
        published = read_json(root / "site" / "data" / "events.json")["events"]
        self.assertEqual([e for e in published if e["source"] == "visarts"], [])

        before_bytes = (root / "site" / "data" / "events.json").read_bytes()
        rc_bad = scrape_mod.main(
            ["--sources", "unknown-source"], config=cfg, now_utc=NOW + timedelta(days=6),
            geocoder=False, scrape=lambda s: [],
        )
        self.assertEqual(rc_bad, 1)
        self.assertEqual((root / "site" / "data" / "events.json").read_bytes(), before_bytes)

        with PipelineLock(cfg.cache_dir / "pipeline.lock"):
            with self.assertRaises(RuntimeError):
                scrape_mod.main(["--clear-cache"], config=cfg)
        self.assertIn("vmfa", read_json(cfg.cache_dir / "scraper_cache.json"))
        self.assertEqual(scrape_mod.main(["--clear-cache"], config=cfg), 0)
        self.assertEqual(read_json(cfg.cache_dir / "scraper_cache.json"), {})

    def test_update_sh_serializes_concurrent_contenders_atomically(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "site" / "data").mkdir(parents=True)
        (root / "site" / "data" / "events.json").write_text('{"events": []}', encoding="utf-8")
        shutil.copytree(SCRIPTS, root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        (root / "scripts" / "notify.sh").write_text("notify() { :; }\nnotify_error() { :; }\n", encoding="utf-8")
        (root / "scripts" / "run_pipeline.py").write_text(
            "import time; time.sleep(0.8)\n", encoding="utf-8"
        )
        p1 = subprocess.Popen(
            ["bash", str(root / "scripts" / "update.sh")], cwd=root,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        p2 = subprocess.Popen(
            ["bash", str(root / "scripts" / "update.sh")], cwd=root,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        _, err1 = p1.communicate(timeout=15)
        _, err2 = p2.communicate(timeout=15)
        codes = sorted([p1.returncode, p2.returncode])
        self.assertEqual(codes, [0, 1], f"p1={p1.returncode} ({err1}) p2={p2.returncode} ({err2})")
        self.assertIn("Another update is already running", err1 + err2)

        import fcntl
        lock_file = root / ".cache" / "update.flock"
        with open(lock_file, "a+") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            blocked = subprocess.run(
                ["bash", str(root / "scripts" / "update.sh")], cwd=root,
                env={**os.environ, "RVA_FD_UPDATE_LOCK_PATH": str(lock_file)},
                capture_output=True, text=True, timeout=15,
            )
        self.assertEqual(blocked.returncode, 1)
        self.assertIn("Another update is already running", blocked.stderr)


class LiveDataTests(unittest.TestCase):
    def test_committed_events_pass_with_nothing_quarantined(self):
        data = read_json(DATA / "events.json")
        result = validate_events(
            data, "figure-drawing",
            source_allowed_domains=build_source_allowed_domains(read_json(SCRIPTS / "sources.json")),
            now_utc=parse_timestamp(data["lastUpdated"]))
        self.assertEqual(result.quarantined, [])
        self.assertTrue(result.ok, result.errors)

    def test_every_current_venue_has_coordinates(self):
        venues = read_json(DATA / "venues.json")
        for row in read_json(DATA / "events.json")["events"]:
            address = normalize_address(row.get("address"))
            if address:
                self.assertIsInstance(venues[address]["lat"], float, address)
                self.assertIsInstance(venues[address]["lng"], float, address)


class FeedTests(TempProject):
    def generate(self, script, events):
        output = self.root / f"{script}.out"
        result = python(self.root / "scripts" / script, events, output)
        self.assertEqual(result.returncode, 0, result.stderr)
        return output.read_bytes()

    def test_positional_arguments_keep_uids_and_are_idempotent(self):
        events = self.write("events.json", {
            "lastUpdated": "2030-01-01T12:00:00Z",
            "events": [event("2029-12-01", "Already Over"), event("2030-01-08", "Upcoming")],
        })
        ics = self.generate("generate-ics.py", events)
        rss = self.generate("generate-rss.py", events)

        uid = "2030-01-08-1830-visarts@rvafiguredrawing"
        self.assertEqual(re.findall(r"UID:(\S+)", ics.decode()), [uid])
        self.assertEqual(re.findall(r'<guid isPermaLink="false">([^<]+)<', rss.decode()), [uid])
        self.assertNotIn(b"Already Over", ics + rss)
        self.assertIn(b"PRODID:-//RVA Figure Drawing//Calendar//EN", ics)
        self.assertEqual(ics, self.generate("generate-ics.py", events))
        self.assertEqual(rss, self.generate("generate-rss.py", events))

    def test_no_arguments_write_into_site_data(self):
        events = self.write("events.json", {
            "lastUpdated": "2030-01-01T12:00:00Z", "events": [event("2030-01-08")]})
        for script, name in (("generate-ics.py", "calendar.ics"), ("generate-rss.py", "feed.xml")):
            result = python(self.root / "scripts" / script)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((self.data / name).read_bytes(), self.generate(script, events))

    def test_live_events_keep_the_published_uids(self):
        for script, name, pattern in (
            ("generate-ics.py", "calendar.ics", r"^UID:(\S+)"),
            ("generate-rss.py", "feed.xml", r'<guid isPermaLink="false">([^<]+)<'),
        ):
            published = re.findall(pattern, (DATA / name).read_text(encoding="utf-8"), re.M)
            output = self.generate(script, DATA / "events.json").decode()
            self.assertTrue(published, name)
            self.assertEqual(sorted(re.findall(pattern, output, re.M)), sorted(published), name)


class PipelineTests(TempProject):
    def setUp(self):
        super().setUp()
        self.config = dataclasses.replace(CONFIG, root=self.root)
        self.sources = [s for s in read_json(SCRIPTS / "sources.json") if s["id"] == "visarts"]
        self.previous = self.write("events.json", {
            "lastUpdated": "2029-12-31T12:00:00Z",
            "events": [event(f"2030-01-{day:02d}") for day in (8, 9, 10, 11)],
        })

    def refresh(self, scrape, **options):
        return run_pipeline(self.config, self.sources, scrape, now_utc=NOW, **options)

    def test_losing_more_than_half_of_active_events_changes_nothing(self):
        before = self.previous.read_bytes()
        result = self.refresh(lambda _: [event("2030-01-08")])
        self.assertFalse(result.ok)
        self.assertEqual(self.previous.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), ["events.json"])
        self.assertTrue(self.refresh(lambda _: [event("2030-01-08")], force=True,
                                     allow_regression=True).ok)

    def test_failed_source_falls_back_to_its_published_events(self):
        self.write("health.json", {"sources": [
            {"id": "visarts", "lastSuccessAt": "2029-12-31T12:00:00Z"}]})

        def broken(_):
            raise RuntimeError("site down")

        result = self.refresh(broken)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.sources[0]["status"], "cached-fallback")
        self.assertEqual(len(read_json(self.previous)["events"]), 4)
        for name in ("calendar.ics", "feed.xml", "health.json"):
            self.assertTrue((self.data / name).is_file(), name)

    def test_legacy_local_time_cache_is_read_as_richmond_time(self):
        path = self.root / "cache.json"
        path.write_text(json.dumps({"visarts": {
            "source": "visarts", "events": [event("2030-01-08")],
            "scraped_at": "2030-01-01T08:00:00.5"}}), encoding="utf-8")
        entry = ScraperCache(path).cache["visarts"]
        self.assertEqual(entry.scraped_at, "2030-01-01T13:00:00Z")
        self.assertEqual(entry.last_good_events, entry.events)


class GeocodeTests(TempProject):
    def test_only_unknown_addresses_are_looked_up(self):
        venues = self.data / "venues.json"
        shutil.copy(DATA / "venues.json", venues)
        queries = []

        def fetcher(url, _headers):
            queries.append(url)
            return [{"lat": "37.5", "lon": "-77.4"}]

        rows = [event("2030-01-08"), event("2030-01-09", address="1 New St, Richmond, VA")]
        stored = update_venues(rows, venues, Geocoder(fetcher=fetcher, delay=0))
        self.assertEqual(len(queries), 1)
        self.assertEqual(stored["1 New St, Richmond, VA"]["lat"], 37.5)
        self.assertEqual(stored["1812 W Main St, Richmond, VA 23220"]["lat"], 37.5515)

    def test_geocode_command_leaves_complete_venues_alone(self):
        before = (DATA / "venues.json").read_bytes()
        venues = self.data / "venues.json"
        venues.write_bytes(before)
        self.assertEqual(cli.main(["geocode", str(DATA / "events.json"), str(venues)]), 0)
        self.assertEqual(venues.read_bytes(), before)


# A minimal DOM: enough to run app.js and inspect every node it builds.
FAKE_DOM = r"""
const fs = require('fs');
const vm = require('vm');

class Node {
    constructor(tag) {
        Object.assign(this, { tag, children: [], className: '', style: {}, attrs: {},
                              listeners: {}, value: 'all', textContent: '' });
        const names = () => new Set(this.className.split(' ').filter(Boolean));
        const toggle = (name, on) => {
            const set = names();
            if (on) set.add(name); else set.delete(name);
            this.className = [...set].join(' ');
        };
        this.classList = { add: n => toggle(n, true), remove: n => toggle(n, false),
                           contains: n => names().has(n), toggle };
    }
    append(...nodes) { this.children.push(...nodes); }
    appendChild(node) { this.append(node); }
    replaceChildren(...nodes) { this.children = nodes; }
    setAttribute(key, value) { this.attrs[key] = value; }
    addEventListener(type, listener) { this.listeners[type] = listener; }
}

const byId = {};
const get = id => byId[id] ??= new Node('div');
get('events-map').className = 'hidden';
const popups = [];
const layer = { addTo() { return this; }, clearLayers() { popups.length = 0; },
                setView() { return this; }, invalidateSize() {}, fitBounds() {} };
const today = new Date().toISOString().split('T')[0];
const events = [0, 1, 2].map(i => ({
    source: 'constructor', title: '<img src=x onerror=alert(1)>', date: today,
    location: i ? null : '<b>Venue</b>', address: '1 Main St', cost: '', costValue: null,
    description: '', registrationStatus: '"><script>', tags: ['nude', '" onmouseover="x'],
    url: ['javascript:alert(1)', 'https://example.com/a', '//evil.example'][i],
}));
const venues = { '1 Main St': { lat: 37.5, lng: -77.4 } };

const context = {
    URL, URLSearchParams, Blob, TextEncoder, Intl, Date, console,
    document: { getElementById: get, createElement: tag => new Node(tag),
                querySelectorAll: () => [], addEventListener() {} },
    window: { location: { pathname: '/', origin: 'https://example.org' } },
    navigator: {},
    fetch: async path => ({ ok: true, json: async () =>
        path.endsWith('venues.json') ? venues : { events } }),
    L: { map: () => layer, tileLayer: () => layer, layerGroup: () => layer,
         marker: () => ({ bindPopup(content) { popups.push(content); return this; },
                          addTo() {} }) },
};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const settle = () => new Promise(resolve => setTimeout(resolve, 20));
(async () => {
    await settle();
    get('view-map').listeners.click();
    await settle();
    const collect = roots => {
        const list = [];
        const walk = node => { list.push(node); node.children.forEach(walk); };
        roots.forEach(walk);
        return list.map(n => ({
            tag: n.tag, className: n.className, text: String(n.textContent),
            href: n.href ?? null, rel: n.rel ?? null, target: n.target ?? null,
        }));
    };
    console.log(JSON.stringify({
        popups: popups.length,
        views: {
            list: collect([get('events-list')]),
            calendar: collect([get('cal-days')]),
            map: collect(popups),
        },
    }));
})();
"""


class FrontendTests(unittest.TestCase):
    app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")

    def node(self, *args):
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        return subprocess.run(["node", *args], capture_output=True, text=True, timeout=60,
                              env={**os.environ, "TZ": "UTC"})

    def test_app_parses_and_never_writes_markup(self):
        result = self.node("--check", str(ROOT / "site" / "app.js"))
        self.assertEqual(result.returncode, 0, result.stderr)
        for source in (self.app, self.html):
            self.assertIsNone(re.search(
                r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\bonclick\b", source))

    def test_hostile_event_data_stays_inert_in_every_view(self):
        result = self.node("-e", FAKE_DOM, str(ROOT / "site" / "app.js"))
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(output["popups"], 1)

        for view_name in ("list", "calendar", "map"):
            nodes = output["views"][view_name]
            self.assertTrue(nodes, f"{view_name} rendered no nodes")
            links = [n for n in nodes if n["href"] is not None]
            self.assertIn("https://example.com/a", [n["href"] for n in links], view_name)
            for link in links:
                self.assertRegex(link["href"], r"^https?://", view_name)
                self.assertNotIn("evil.example", link["href"].split("?")[0], view_name)
                self.assertEqual((link["rel"], link["target"]), ("noopener noreferrer", "_blank"), view_name)
            self.assertEqual({n["tag"] for n in nodes} & {"img", "script", "b"}, set(), view_name)
            self.assertNotIn("onmouseover", " ".join(n["className"] for n in nodes), view_name)
            if view_name in ("list", "map"):
                self.assertIn("<img src=x onerror=alert(1)>", [n["text"] for n in nodes], view_name)

    def test_overnight_visibility_and_shared_export_window(self):
        probe = r"""
const fs = require('fs');
const vm = require('vm');
const noop = () => {};
const node = () => ({
    classList: { add: noop, remove: noop, toggle: noop, contains: () => false },
    addEventListener: noop, append: noop, replaceChildren: noop, setAttribute: noop,
    style: {}, value: 'all', children: [],
});
const ctx = {
    URL, URLSearchParams, Blob, TextEncoder, Intl, Date, console,
    document: { getElementById: node, createElement: node, querySelectorAll: () => [], addEventListener: noop },
    window: { location: { pathname: '/', origin: 'https://example.org' } },
    navigator: {},
    fetch: () => new Promise(() => {}),
};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const overnight = {
    source: 'visarts', title: 'Late ' + 'é'.repeat(40),
    date: '2027-01-12', startTime: '23:00', endTime: '01:00',
    location: 'VisArts', address: '1812 W Main St',
    url: 'https://www.visarts.org/' + 'a'.repeat(100),
};
const cancelledEv = { ...overnight, status: 'cancelled' };
const badSameDay = { ...overnight, endDate: '2027-01-12' };
const sameDayEndNoTime = { ...overnight, endDate: '2027-01-12', endTime: null };
const multiDayNoTime = { ...overnight, startTime: '09:00', endDate: '2027-01-13', endTime: null };
const spring = { ...overnight, date: '2027-03-14', startTime: '01:30', endTime: null };
const fall = { ...overnight, date: '2027-11-07', startTime: '00:30', endTime: null };
const ics = ctx.generateICS(overnight);
const maxOctets = Math.max(...ics.split('\r\n').map(l => Buffer.byteLength(l, 'utf8')));
console.log(JSON.stringify({
    activeAt0015ET: ctx.isEventActive(overnight, Date.parse('2027-01-13T05:15:00Z')),
    inclusiveAt0100ET: ctx.isEventActive(overnight, Date.parse('2027-01-13T06:00:00Z')),
    endedAt0105ET: ctx.isEventActive(overnight, Date.parse('2027-01-13T06:05:00Z')),
    badSameDayActive: ctx.isEventActive(badSameDay, Date.parse('2027-01-13T05:00:00Z')),
    badSameDayIcs: ctx.generateICS(badSameDay),
    springActiveAt0800Z: ctx.isEventActive(spring, Date.parse('2027-03-14T08:00:00Z')),
    springInclusiveAt0830Z: ctx.isEventActive(spring, Date.parse('2027-03-14T08:30:00Z')),
    fallInclusiveAt0630Z: ctx.isEventActive(fall, Date.parse('2027-11-07T06:30:00Z')),
    fallEndedAt0700Z: ctx.isEventActive(fall, Date.parse('2027-11-07T07:00:00Z')),
    ics,
    icsCancelled: ctx.generateICS(cancelledEv),
    gcal: ctx.getGoogleCalendarUrl(overnight),
    gcalCancelled: ctx.getGoogleCalendarUrl(cancelledEv),
    icsSameDayEnd: ctx.generateICS(sameDayEndNoTime),
    gcalSameDayEnd: ctx.getGoogleCalendarUrl(sameDayEndNoTime),
    icsMultiDay: ctx.generateICS(multiDayNoTime),
    icsSpring: ctx.generateICS(spring),
    gcalSpring: ctx.getGoogleCalendarUrl(spring),
    icsFall: ctx.generateICS(fall),
    gcalFall: ctx.getGoogleCalendarUrl(fall),
    maxOctets,
}));
"""
        result = self.node("-e", probe, str(ROOT / "site" / "app.js"))
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertTrue(data["activeAt0015ET"])
        self.assertTrue(data["inclusiveAt0100ET"])
        self.assertFalse(data["endedAt0105ET"])
        self.assertFalse(data["badSameDayActive"])
        self.assertEqual(data["badSameDayIcs"], "")
        self.assertTrue(data["springActiveAt0800Z"])
        self.assertTrue(data["springInclusiveAt0830Z"])
        self.assertTrue(data["fallInclusiveAt0630Z"])
        self.assertFalse(data["fallEndedAt0700Z"])
        self.assertIn("DTSTART:20270113T040000Z", data["ics"])
        self.assertIn("DTEND:20270113T060000Z", data["ics"])
        self.assertNotIn("TZID=", data["ics"])
        self.assertNotIn("STATUS:CANCELLED", data["ics"])
        self.assertIn("STATUS:CANCELLED", data["icsCancelled"])
        self.assertIn("[CANCELLED]", data["icsCancelled"])
        from urllib.parse import parse_qs, urlsplit
        self.assertFalse(parse_qs(urlsplit(data["gcal"]).query)["text"][0].startswith("[CANCELLED]"))
        self.assertTrue(parse_qs(urlsplit(data["gcalCancelled"]).query)["text"][0].startswith("[CANCELLED] "))
        self.assertIn("dates=20270113T040000Z%2F20270113T060000Z", data["gcal"])
        self.assertIn("DTEND:20270113T060000Z", data["icsSameDayEnd"])
        self.assertIn("dates=20270113T040000Z%2F20270113T060000Z", data["gcalSameDayEnd"])
        self.assertIn("DTEND:20270114T045959Z", data["icsMultiDay"])
        self.assertIn("DTSTART:20270314T063000Z", data["icsSpring"])
        self.assertIn("DTEND:20270314T083000Z", data["icsSpring"])
        self.assertIn("dates=20270314T063000Z%2F20270314T083000Z", data["gcalSpring"])
        self.assertIn("DTSTART:20271107T043000Z", data["icsFall"])
        self.assertIn("DTEND:20271107T063000Z", data["icsFall"])
        self.assertIn("dates=20271107T043000Z%2F20271107T063000Z", data["gcalFall"])
        self.assertLessEqual(data["maxOctets"], 75)

    def test_map_assets_are_pinned_and_hub_is_linked(self):
        for needle in (
            "leaflet@1.9.4/dist/leaflet.css",
            "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=",
            "leaflet@1.9.4/dist/leaflet.js",
            "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=",
            'id="view-map" role="tab"',
            'id="map-canvas"',
            'class="hub-banner"',
            'href="https://seanperkins.github.io/rva-arts-hub/?scenes=figure-drawing"',
        ):
            self.assertIn(needle, self.html)
        self.assertIn("https://tile.openstreetmap.org/{z}/{x}/{y}.png", self.app)
        for tag in re.findall(r'<a [^>]*target="_blank"[^>]*>', self.html):
            self.assertIn('rel="noopener noreferrer"', tag)


if __name__ == "__main__":
    unittest.main()
