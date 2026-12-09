"""Scout's page work, round 4 (2026-12-07): the six-month page checks (autopilot/inbound_pagechecks.py), the page
tune-up and internal links workflows, the Search Console decisions in the report, the site check's page review, and
the Business Profile post stage taking a published article's post first. Driven end to end through fakes.

Zero network: the website, Google (Search Console and URL Inspection) and PageSpeed are stand-ins, drafting is off
(templates only) and no model is asked. Its own database, run folder, inbound history and environment, set before
anything touches them and put back after, so a run on its own never writes the real agents.db. Every business,
street and number is invented; the phones sit on 865-555-01xx.
"""
from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from . import config

NOW = datetime(2026, 12, 9, 14, 30, tzinfo=timezone.utc)      # Wednesday 9:30am Eastern
SITE = "https://www.example.com"
ENV = ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR", "INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_GSC_SITE",
       "INBOUND_DRAFTS", "INBOUND_SERPAPI_DAILY", "INBOUND_DAILY_USD", "SERPAPI_USD", "PAGESPEED_API_KEY")
STAGES = {"pagechecks": "inbound_page_checks", "gbpposts": "inbound_gbp_posts", "sitehealth": "inbound_site_health",
          "gscreport": "inbound_search_console"}


# ---------------------------------------------------------------------- fakes
class Resp:
    def __init__(self, status=200, body=None, text=None, ctype="application/json", url=""):
        self.status_code = status
        self._body = body
        self.text = text if text is not None else (json.dumps(body) if body is not None else "")
        self.headers = {"content-type": ctype}
        self.url = url
        self.history = []

    def json(self):
        return self._body if self._body is not None else json.loads(self.text or "null")


VOCAB = ("porch roof kitchen garage yard deed title closing walkthrough repairs movers paperwork attorney lender payoff "
         "survey inspection appraisal keys utilities furnace windows flooring siding gutters driveway basement attic "
         "carpet plumbing wiring permits estate heirs taxes insurance tenants lease deposit schedule timeline").split()


def prose(seed: int, words: int) -> str:
    """Invented copy, different for every seed, in paragraphs of about forty words."""
    out, n, x = [], 0, seed * 7919 + 13
    sent: list[str] = []
    while n < words:
        x = (x * 1103515245 + 12345) % 2147483648
        sent.append(VOCAB[x % len(VOCAB)])
        n += 1
        if len(sent) >= 10:
            out.append(" ".join(sent).capitalize() + ".")
            sent = []
    paras = [" ".join(out[i:i + 4]) for i in range(0, len(out), 4)]
    return "".join("<p>%s</p>" % p for p in paras)


NAV = ('<nav><a href="/">Home</a> <a href="/sell-my-house-fast">Sell</a> <a href="/about-us">About</a> '
       '<a href="/contact">Contact</a></nav>')
FOOT = '<footer>Example Home Buyers. Call <a href="tel:+18655550100">(865) 555-0100</a>.</footer>'
HOME_LD = {"@context": "https://schema.org", "@type": "LocalBusiness", "name": "Example Home Buyers",
           "telephone": "+1-865-555-0100", "url": SITE + "/"}


def html(title, desc, h1, body, ld=None):
    head = "<title>%s</title><meta name='viewport' content='width=device-width'>" % title
    if desc:
        head += '<meta name="description" content="%s">' % desc
    if ld:
        head += "<script type='application/ld+json'>%s</script>" % json.dumps(ld)
    return "<html lang='en'><head>%s</head><body>%s<main><h1>%s</h1>%s</main>%s</body></html>" % (head, NAV, h1, body, FOOT)


SITE_PAGES = {
    "/": html("We Buy Houses in Knoxville | Example Home Buyers",
              "We buy houses in Knoxville and across Knox County as they are, with a fair cash offer and a date you pick.",
              "We Buy Houses in Knoxville", prose(1, 320) +
              '<p>What we do, in plain words: we <a href="/sell-my-house-fast">buy houses for cash</a> in town, we also '
              '<a href="/we-buy-houses-maryville">buy in Maryville</a> and we explain '
              '<a href="/blog/how-does-a-cash-offer-work">how an offer is worked out</a> on our blog.</p>', HOME_LD),
    "/sell-my-house-fast": html("Sell My House Fast in Knoxville | Example Home Buyers",
                                "Sell my house fast in Knoxville with a fair cash offer, no repairs, no showings and a "
                                "closing date you pick.", "Sell My House Fast in Knoxville", prose(2, 340) +
                                "<p>We buy in Fountain City, Farragut and across Knox County, closing in 14 days, with "
                                "the deed recorded within 48 hours, and sellers in 37917 and 37918 ask us most.</p>"),
    "/we-buy-houses-maryville": html("We Buy Houses in Maryville | Example Home Buyers",
                                     "We buy houses in Maryville and across Blount County as they are, with a fair cash "
                                     "offer and no repairs.", "We Buy Houses in Maryville", prose(3, 330) +
                                     "<p>Many families we meet each year want to sell an inherited house in Knoxville "
                                     "without a cleanout first, and Maryville sellers close in 21 days from 37801 to "
                                     "37804.</p>"),
    "/sell-inherited-house": html("Sell an Inherited House in Knoxville | Example Home Buyers",
                                  "Sell an inherited house in Knoxville without repairs or a cleanout, with an offer that "
                                  "works with probate.", "Sell an Inherited House in Knoxville", prose(4, 330) +
                                  "<p>Heirs in Knox County deal with the probate court and the clerk and master, a case "
                                  "takes 120 days, and we bought in 37919 and 37920 while one was open.</p>"),
    "/blog/how-does-a-cash-offer-work": html("How Does a Cash Offer Work? | Example Home Buyers",
                                             "How does a cash offer work? The three numbers behind every offer we make "
                                             "in Knox County, in plain words.", "How Does a Cash Offer Work?",
                                             prose(5, 960) + "<h2>What goes into it?</h2><h2>How fast can you close?</h2>"
                                             '<p>When you are ready, see how we <a href="/sell-my-house-fast">buy houses '
                                             'for cash</a> or how we <a href="/we-buy-houses-maryville">buy in '
                                             'Maryville</a> as they are.</p>'),
    "/about-us": html("About Example Home Buyers", "Who we are.", "About Us", prose(6, 120)),
    "/contact": html("Contact Example Home Buyers", "Call or write.", "Contact Us", prose(7, 60)),
}

PS_BODY = {"lighthouseResult": {"categories": {"performance": {"score": 0.71}, "seo": {"score": 0.92},
                                               "accessibility": {"score": 0.88}},
                                "audits": {"largest-contentful-paint": {"displayValue": "2.9 s"}}},
           "loadingExperience": {"metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 2900}}}}


class FakeHTTP:
    def __init__(self, pages, disallow=()):
        self.headers = {}
        self.pages, self.disallow, self.calls = pages, list(disallow), []

    def get(self, url, timeout=None, allow_redirects=True, params=None, **kw):
        self.calls.append(url)
        if url.startswith("https://www.googleapis.com/pagespeedonline"):
            return Resp(200, PS_BODY)
        path = urlparse(url).path or "/"
        if path == "/robots.txt":
            rules = "".join("Disallow: %s\n" % d for d in self.disallow) or "Allow: /\n"
            return Resp(200, text="User-agent: *\n" + rules, ctype="text/plain", url=url)
        if path == "/sitemap.xml":
            locs = "".join("<url><loc>%s%s</loc></url>" % (SITE, p) for p in self.pages)
            return Resp(200, text="<urlset>%s</urlset>" % locs, ctype="application/xml", url=url)
        if path in self.pages:
            return Resp(200, text=self.pages[path], ctype="text/html; charset=utf-8", url=url)
        return Resp(404, text="<html><body>Not found</body></html>", ctype="text/html", url=url)


GSC_NOW = [{"keys": ["we buy houses knoxville"], "clicks": 12, "impressions": 400, "ctr": 0.03, "position": 9.4},
           {"keys": ["sell my house fast knoxville"], "clicks": 5, "impressions": 150, "ctr": 0.033, "position": 11.2}]
GSC_BEFORE = [{"keys": ["we buy houses knoxville"], "clicks": 7, "impressions": 300, "ctr": 0.023, "position": 11.0}]
GSC_PAGES = [{"keys": ["we buy houses knoxville", SITE + "/"], "clicks": 8, "impressions": 300, "position": 9.0},
             {"keys": ["we buy houses knoxville", SITE + "/sell-my-house-fast"], "clicks": 4, "impressions": 100,
              "position": 10.6},
             {"keys": ["sell my house fast knoxville", SITE + "/sell-my-house-fast"], "clicks": 5, "impressions": 150,
              "position": 11.2}]


def inspection(url: str) -> dict:
    lonely = url.rstrip("/").endswith("/sell-inherited-house")
    idx = {"verdict": "NEUTRAL" if lonely else "PASS",
           "coverageState": "Discovered - currently not indexed" if lonely else "Submitted and indexed",
           "robotsTxtState": "ALLOWED", "indexingState": "INDEXING_ALLOWED", "pageFetchState": "SUCCESSFUL",
           "lastCrawlTime": "2026-12-01T10:00:00Z", "googleCanonical": "" if lonely else url, "userCanonical": url}
    return {"inspectionResult": {"indexStatusResult": idx, "richResultsResult": {"verdict": "PASS"},
                                 "inspectionResultLink": "https://search.google.com/search-console/inspect?id=x"}}


class FakeGoogle:
    def __init__(self, ready=True):
        self._ready = ready
        self.calls = []
        self._query_calls = 0

    def ready(self):
        return self._ready

    def missing(self):
        return [] if self._ready else ["INBOUND_GOOGLE_REFRESH_TOKEN"]

    def request(self, method, url, *, params=None, json=None, retries=3, **kw):
        from inbound import gsc
        self.calls.append((method, url, json))
        if url == gsc.INSPECT_API:
            return Resp(200, inspection((json or {}).get("inspectionUrl") or ""))
        if "searchconsole" in url:
            dims = (json or {}).get("dimensions") or []
            if dims == ["query", "page"]:
                return Resp(200, {"rows": GSC_PAGES})
            self._query_calls += 1
            return Resp(200, {"rows": GSC_NOW if self._query_calls % 2 == 1 else GSC_BEFORE})
        return Resp(404, {"error": {"code": 404, "message": "Requested entity was not found.", "status": "NOT_FOUND"}})


def profile():
    from inbound import profile as prof
    p = prof.load(example_ok=True)
    p["business"].pop("example", None)
    p["business"]["gsc_site"] = "sc-domain:example.com"
    return p


def _task(i, workflow, inputs=None, details=""):
    return {"id": i, "workflow": workflow, "source": "agent:seo",
            "payload": json.dumps({"inputs": inputs or {}, "details": details, "requested_by": "Scout"})}


class FakeCRM:
    def record(self, u):
        return {}

    def custom_fields(self, u):
        return {}

    def users(self):
        return []

    def owner_records(self, owner, cap=25):
        return []


# ---------------------------------------------------------------------- registration until the lines are merged
def _register():
    """Put the pagechecks kind in the engine's tables for the run (and take it out after). Once the orchestrator
    has merged the registry line this changes nothing."""
    from .autopilot import inbound_pagechecks as pc
    from .autopilot import policy, registry, sweep
    added = [k for k in pc.KINDS if k not in registry.EXTRA]
    saved = (policy.KINDS, dict(policy.SPEND_BY_KIND), policy.NO_PRESETS, set(sweep.REPORT_KINDS))
    for k in added:
        registry.EXTRA[k] = pc.KINDS[k]
    if added:
        policy.KINDS = policy.KINDS + tuple(added)
        policy.SPEND_BY_KIND.update({k: pc.KINDS[k][2] for k in added})
        policy.NO_PRESETS = policy.NO_PRESETS + tuple(k for k in added if not pc.KINDS[k][3])
        sweep.REPORT_KINDS.update(k for k in added if pc.KINDS[k][4])
    return added, saved


def _unregister(added, saved):
    from .autopilot import policy, registry, sweep
    for k in added:
        registry.EXTRA.pop(k, None)
    policy.KINDS, spend, policy.NO_PRESETS, report = saved
    policy.SPEND_BY_KIND.clear()
    policy.SPEND_BY_KIND.update(spend)
    sweep.REPORT_KINDS.clear()
    sweep.REPORT_KINDS.update(report)


def playbook(mode="plan", **blocks):
    from .autopilot import policy
    from .selftest_autopilot import EMPLOYEES
    stages = {}
    for kind, sid in STAGES.items():
        block = {"kind": kind, "owner": "seo", "mode": mode, "schedule": ["Wed 09:30"]}
        block.update(blocks.get(kind) or {})
        stages[sid] = block
    pb = {"business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
          "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": []}, "stages": stages}
    return policy.parse(pb, EMPLOYEES)


def _rows(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _no_dash(text) -> bool:
    t = json.dumps(text, default=str, ensure_ascii=False) if not isinstance(text, str) else text
    return chr(0x2014) not in t and chr(0x2013) not in t


# ---------------------------------------------------------------------- the run
def run(check, tmp: Path) -> None:
    from . import store
    from .autopilot import inbound_seo as seo
    from inbound import drafts, onpage
    root = Path(tmp) / "inbound_pages"
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE, config.PUBLIC_URL, config.WEBHOOK_SECRET)
    env = {k: os.environ.get(k) for k in ENV}
    hooks = (seo.SERP, seo.GOOGLE, seo.HTTP, seo.PROFILE, seo.CRAWL_DELAY, drafts.ASK, onpage.load_keyword_map)
    config.DATA_DIR, config.DB_PATH, config.RUNS_DIR = root, root / "agents.db", root / "runs"
    config.PUBLIC_URL, config.WEBHOOK_SECRET, config.MODE = "https://agents.example.test", "test-secret", "dry"
    for k in ENV:
        os.environ.pop(k, None)
    os.environ["INBOUND_DATA_DIR"] = str(root / "inbound")
    os.environ["AGENTS_DATA_DIR"] = str(root)
    os.environ["INBOUND_DRAFTS"] = "off"
    root.mkdir(parents=True, exist_ok=True)
    store.init()
    seo.CRAWL_DELAY = 0
    drafts.ASK = None
    added, saved = _register()
    try:
        _block_checks(check)
        _pagecheck_checks(check)
        _post_checks(check)
        _site_and_gsc_checks(check)
        _workflow_checks(check)
    finally:
        _unregister(added, saved)
        (seo.SERP, seo.GOOGLE, seo.HTTP, seo.PROFILE, seo.CRAWL_DELAY, drafts.ASK, onpage.load_keyword_map) = hooks
        config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE, config.PUBLIC_URL, config.WEBHOOK_SECRET = keep
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------------- the block checker
def _block_checks(check) -> None:
    from .autopilot import inbound_pagechecks as pc
    from .autopilot.policy import Stage

    def st(**params):
        return Stage(id="inbound_page_checks", kind="pagechecks", owner="seo", mode="plan", summary="", schedule=[],
                     presets=[], params=params)

    check(pc.block_problems(st()) == [] and pc.block_problems(st(per_run=4, days=182, inspect=False, site=SITE)) == [],
          "page checks block: the defaults and a good block are clean")
    check(any("per_run" in x and "did you mean" in x for x in pc.block_problems(st(per_rn=3))),
          "page checks block: a near-miss setting is refused with the right name")
    bad = pc.block_problems(st(per_run=0, days=10, inspect="yes", delay_s=30, site=5))
    check(len(bad) == 5 and all(x.startswith("stage inbound_page_checks:") for x in bad),
          "page checks block: each out-of-range or wrong-type setting is said once")
    check(pc.settings(st(per_run=2))["per_run"] == 2 and pc.settings(None)["days"] == 182,
          "page checks: the block's settings over the defaults (182 days, 4 a run)")
    check(pc.KINDS == {"pagechecks": ("inbound_pagechecks", "run_pagechecks", "free", False, False)},
          "page checks: the registry line it hands back (free, no preset, quiet when nothing is due)")


# ---------------------------------------------------------------------- the six-month page checks
def _pagecheck_checks(check) -> None:
    from . import channels
    from .autopilot import inbound_pagechecks as pc, inbound_seo as seo, sweep
    from inbound import history

    def go(pol, now=NOW):
        return sweep.run(STAGES["pagechecks"], crm=FakeCRM(), now=now, pol=pol, sources={}, scorer=object())

    seo.PROFILE = profile()
    seo.GOOGLE = FakeGoogle()
    seo.HTTP = FakeHTTP(SITE_PAGES)
    plan = playbook("plan", pagechecks={"per_run": 2})
    live = playbook("live", pagechecks={"per_run": 2})
    seo.HTTP.calls.clear()
    out = go(plan)
    crawl = seo.last_crawl(SITE)
    check(crawl and len(crawl["pages"]) == 7 and any("robots.txt" in u for u in seo.HTTP.calls),
          "page checks: with no recent crawl the site is crawled once and kept")
    snaps = history.snapshots("page_check")
    marks = (snaps[-1]["pages"] if snaps else {})
    first = sorted(v["url"] for v in marks.values())
    check(out.acted == 2 and first == [SITE + "/", SITE + "/sell-inherited-house"] and out.found == 5,
          "page checks: never-checked pages first, money pages before posts, at most per_run a run")
    check(all(v["mode"] == "plan" and v["checked"] == "2026-12-09" for v in marks.values()),
          "page checks, plan: each check kept with its date and a plan mark")
    hit = [p for p in out.problems if "/sell-inherited-house" in p]
    check(hit and "not indexed" in hit[0] and channels.classify(hit[0], "pagechecks") == "finding",
          "page checks: a page Google has not indexed is the team's work (a finding), not a breakage")
    check(any(x.startswith("Plan mode:") for x in out.lines) and any("page_checks.csv" in x for x in out.lines)
          and (Path(out.run_dir) / "files" / "page_checks.csv").is_file(),
          "page checks, plan: says it kept plan checks, and every finding is in the file")
    check(any("3 more pages are due" in x for x in out.lines), "page checks: says how many more wait")
    home_entry = next((v for v in marks.values() if v["url"] == SITE + "/"), {})
    check(home_entry.get("keyword") == "we buy houses knoxville" and "Search Console" in home_entry.get("source", "")
          and home_entry.get("index") == "Submitted and indexed",
          "page checks: the main keyword from Search Console and the index status from URL Inspection")
    n_inspect = sum(1 for c in seo.GOOGLE.calls if c[1].endswith("index:inspect"))
    check(n_inspect == 2, "page checks: URL Inspection once a page checked")
    seo.HTTP.calls.clear()
    out2 = go(plan)
    marks = history.snapshots("page_check")[-1]["pages"]
    check(out2.acted == 2 and len(marks) == 4 and not any("sitemap.xml" in u for u in seo.HTTP.calls),
          "page checks: the next run reuses the fresh crawl and takes the next two, merged into the day's history")
    out3 = go(plan)
    out4 = go(plan)
    check(out3.acted == 1 and out4.acted == 0 and "nothing due" in out4.head and "Jun" in out4.head,
          "page checks: once every page is checked nothing is due, and it says when the next one is")
    config.MODE = "live"
    try:
        lv = go(live)
        snap = history.snapshots("page_check")[-1]["pages"]
        check(lv.live and lv.acted == 2 and sum(1 for v in snap.values() if v["mode"] == "live") == 2,
              "page checks, live: plan checks do not count, so a live run checks every page again")
        go(live, now=NOW + timedelta(days=1))
        go(live, now=NOW + timedelta(days=2))
        later = go(live, now=NOW + timedelta(days=183))
        taken = [v["url"] for v in history.snapshots("page_check")[-1]["pages"].values()]
        check(later.found == 4 and sorted(taken) == [SITE + "/", SITE + "/sell-inherited-house"]
              and any("2 more pages are due" in x for x in later.lines),
              "page checks: after 182 days the oldest checks are due first (the post checked a day later still waits)")
        quiet = go(live, now=NOW + timedelta(days=60))
        check(quiet.acted == 0 and not quiet.problems and "nothing due" in quiet.head,
              "page checks: a week with nothing due raises nothing")
    finally:
        config.MODE = "dry"
    seo.PROFILE = {}
    out = go(plan)
    check(out.problems and "has not been set up" in out.problems[0] and out.acted == 0,
          "page checks: no profile says what to set up and checks nothing")
    seo.PROFILE = profile()
    check(_no_dash([out.head, out.lines, out.problems, lv.lines, lv.problems]), "page checks: no em or en dash")
    check(pc.STAGE_ID == STAGES["pagechecks"], "page checks: the stage id the playbook block uses")


# ---------------------------------------------------------------------- the post stage takes an article's post first
def _post_checks(check) -> None:
    from .autopilot import inbound_seo as seo, ledger, sweep
    from inbound import history

    def go(pol, now=NOW):
        return sweep.run(STAGES["gbpposts"], crm=FakeCRM(), now=now, pol=pol, sources={}, scorer=object())

    seo.PROFILE = profile()
    seo.GOOGLE = FakeGoogle()
    article = SITE + "/blog/how-does-a-cash-offer-work"
    rid = history.add_draft("post_ready", article, {
        "text": "We wrote a plain guide to how our offers are worked out, from the walkthrough to the closing date you "
                "pick. Tap Learn more to read it.", "url": article, "title": "How Does a Cash Offer Work?",
        "slug": "how-does-a-cash-offer-work"})
    plan = playbook("plan", gbpposts={"sync": False, "posts_per_run": 1})
    live = playbook("live", gbpposts={"sync": False, "posts_per_run": 1})
    out = go(plan)
    check(out.head.startswith("Would stage 1 Business Profile post a published article left")
          and history.drafts("post_ready")[0]["id"] == rid and not out.batch,
          "post stage, plan: the article's post is shown and not spent")
    config.MODE = "live"
    try:
        out = go(live)
        b = ledger.batch(out.batch) if out.batch else {}
        it = (b.get("items") or [{}])[0]
        check(out.batch and it.get("post_ready") == rid and it.get("title") == "New article: How Does a Cash Offer Work?"
              and "utm_source=gbp" in it.get("url", "") and "utm_content=article" in it.get("url", ""),
              "post stage, live: the article's post goes first, its button opening the article tagged for the profile")
        check(not history.drafts("post_ready") and history.drafts("post_ready", status="used")[0]["id"] == rid,
              "post stage, live: the article's post is marked used once staged")
        ledger.batch_set(out.batch, "sent", {})
        out = go(live)
        b = ledger.batch(out.batch) if out.batch else {}
        it = (b.get("items") or [{}])[0]
        check(out.batch and not it.get("post_ready") and it.get("topic") in seo.POST_TOPICS,
              "post stage, live: with no article waiting it falls back to the topics")
        ledger.batch_set(out.batch, "sent", {})
        bad = history.add_draft("post_ready", article, {"text": "Call 865-555-0177 today for a cash offer.", "url": article,
                                                        "title": "Bad", "slug": "bad"})
        out = go(live)
        check(any("was not staged" in p for p in out.problems) and history.drafts("post_ready", status="refused")
              and history.drafts("post_ready", status="refused")[0]["id"] == bad,
              "post stage, live: an article post that breaks the post rules is refused and said")
    finally:
        config.MODE = "dry"


# ---------------------------------------------------------------------- the site check's page review and the report
def _site_and_gsc_checks(check) -> None:
    from .autopilot import inbound_seo as seo, sweep
    from inbound import gsc

    def go(kind, pol, now=NOW):
        return sweep.run(STAGES[kind], crm=FakeCRM(), now=now, pol=pol, sources={}, scorer=object())

    seo.PROFILE = profile()
    seo.GOOGLE = FakeGoogle()
    seo.HTTP = FakeHTTP(SITE_PAGES)
    plan = playbook("plan", sitehealth={"max_pages": 20})
    out = go("sitehealth", plan)
    files = Path(out.run_dir) / "files"
    rows = _rows(files / "page_fixes.csv") if (files / "page_fixes.csv").is_file() else []
    check(rows and {r["type"] for r in rows} >= {"home", "service", "area", "situation", "post"},
          "site check: each crawled page with its kind and its first fix, in page_fixes.csv")
    links = _rows(files / "internal_links.csv") if (files / "internal_links.csv").is_file() else []
    check(links and any(r["target"].endswith("/sell-inherited-house") and r["anchor"] in r["sentence"] for r in links),
          "site check: the links worth adding, with the exact words in their sentence")
    check(any(x.startswith("Money pages:") for x in out.lines) and any("orphan" in x for x in out.lines)
          and out.lines[-1].startswith("Every page:") and len(out.lines) <= 12,
          "site check: the money pages and the orphans in the post, the file link last, within the line cap")
    check(seo.last_crawl(SITE) and seo.last_crawl("https://competitor.example.org") is None,
          "site check: the crawl is kept for the page checks (and is never read for another site)")
    out = go("gscreport", playbook("plan"))
    files = Path(out.run_dir) / "files"
    dec = _rows(files / "split_searches.csv") if (files / "split_searches.csv").is_file() else []
    check(dec and dec[0]["query"] == "we buy houses knoxville" and dec[0]["who decides"] == "a person decides",
          "Search Console report: each split search turned into a decision, with who decides")
    check(any(x.startswith("Pages splitting one search, a person decides:") for x in out.lines)
          and any(x.startswith("Every split search with its decision:") for x in out.lines),
          "Search Console report: an unsure decision goes to a person with the numbers, and the file is linked")
    check(not any(c[1] == gsc.INSPECT_API for c in seo.GOOGLE.calls),
          "Search Console report: URL Inspection is left to the page checks")


# ---------------------------------------------------------------------- the workflows
def _workflow_checks(check) -> None:
    from .autopilot import inbound_seo as seo
    from .workflows import gsc_report, internal_links, page_tuneup, seo_audit
    from inbound import onpage
    seo.PROFILE = profile()
    seo.GOOGLE = FakeGoogle()
    seo.HTTP = FakeHTTP(SITE_PAGES, disallow=["/private"])
    rendered = []

    def show(mod, task, result):
        text = mod.render(task, result)
        rendered.append(text)
        return text

    check(onpage.load_keyword_map() == [], "page tune-up: with no keyword map saved the map reads empty")
    t = _task(901, "page_tuneup", {"url": SITE + "/sell-inherited-house"})
    r = page_tuneup.run(t)
    text = show(page_tuneup, t, r)
    ids = [f["id"] for f in r.get("findings") or []]
    check(r["ok"] and r["type"] == "situation" and r["inspected"] and "not_indexed" in ids and "links_in" in ids,
          "page_tune-up: the type, Google's index status and the missing links in, from a short crawl")
    check(ids and ids[0] == "not_indexed" and "tuneup_sell-inherited-house.md" in r["files"]
          and "https://agents.example.test/files/901/" in text,
          "page_tune-up: the fixes in order (fix first on top), the report and the CSV linked")
    check(any(x.startswith("Google: Discovered") for x in r["lines"]) and any(x.startswith("Main keyword:") for x in r["lines"]),
          "page_tune-up: Google's status and the main keyword with its source in the answer")
    t = _task(902, "page_tuneup", {"url": SITE + "/sell-my-house-fast", "keyword": "sell my house fast knoxville"})
    r = page_tuneup.run(t)
    check(r["ok"] and r["keyword"] == "sell my house fast knoxville" and r["keyword_source"] == "the ask",
          "page_tune-up: a keyword given with the ask is the one the page is checked for")
    onpage.load_keyword_map = lambda: [{"keyword": "sell inherited house knoxville", "target_url": "/sell-inherited-house",
                                        "main": True, "priority": 5}]
    try:
        r = page_tuneup.run(_task(903, "page_tuneup", {"keyword": "sell inherited house knoxville"}))
        check(r["ok"] and r["url"] == SITE + "/sell-inherited-house" and r["keyword"] == "sell inherited house knoxville",
              "page_tune-up: a keyword alone finds its page in the keyword map")
        r = page_tuneup.run(_task(904, "page_tuneup", {"keyword": "some search nobody mapped"}))
        check(not r["ok"] and "keyword map has no page" in r["problem"], "page_tune-up: an unmapped keyword says what to do")
    finally:
        onpage.load_keyword_map = lambda: []
    r = page_tuneup.run(_task(905, "page_tuneup", {}))
    check(not r["ok"] and "needs a page address" in r["problem"], "page_tune-up: no address and no keyword says what to ask")
    r = page_tuneup.run(_task(906, "page_tuneup", {"url": SITE + "/private/notes"}))
    check(not r["ok"] and "robots.txt" in r["problem"], "page_tune-up: a page robots.txt keeps us out of is not read")
    r = page_tuneup.run(_task(907, "page_tuneup", details="tune up https://rival-cash-offers.example/we-buy-houses please"))
    check(not r["ok"] or not r.get("own_site"), "page_tune-up: someone else's page is never held to our phone")
    seo.GOOGLE = FakeGoogle(ready=False)
    r = page_tuneup.run(_task(908, "page_tuneup", {"url": SITE + "/sell-my-house-fast"}))
    check(r["ok"] and not r["inspected"] and any("Not checked" in x for x in r["lines"]),
          "page_tune-up: without the Google sign-in it still checks the page and says what it left out")
    seo.GOOGLE = FakeGoogle()

    t = _task(910, "internal_links")
    r = internal_links.run(t)
    text = show(internal_links, t, r)
    orphan_file = Path(r["run_dir"]) / "files" / "orphans.csv"
    orph = _rows(orphan_file) if orphan_file.is_file() else []
    check(r["ok"] and r["orphans"] == [SITE + "/sell-inherited-house"] and r["crawled"] == 7,
          "internal_links: the page no copy links to is the one orphan")
    check(orph and orph[0]["link_from"].endswith("/we-buy-houses-maryville") and orph[0]["anchor"] in orph[0]["sentence"]
          and 2 <= len(orph[0]["anchor"].split()) <= 6 and "internal_links.csv" in text,
          "internal_links: the orphan's best page to link from, the exact words in their sentence, the files linked")
    check(any("Nothing was changed on the site" in x for x in r["lines"]),
          "internal_links: says a person places each link")

    t = _task(920, "seo_audit")
    r = seo_audit.run(t)
    text = show(seo_audit, t, r)
    check(r["ok"] and "page_fixes.csv" in r["files"] and "internal_links.csv" in r["files"]
          and SITE + "/sell-inherited-house" in r["orphans"] and {m["type"] for m in r["money_pages"]} >= {"home", "service"},
          "seo_audit: the money pages with their first fix and the orphans, in two more files")
    check(any(x.startswith("Money pages:") for x in r["lines"]) and any(x.startswith("Internal links:") for x in r["lines"]),
          "seo_audit: the page review in the answer")

    t = _task(930, "gsc_report", {"days": "28"})
    r = gsc_report.run(t)
    text = show(gsc_report, t, r)
    check(r["ok"] and "split_searches.csv" in r["files"] and r["decisions"]
          and r["decisions"][0]["query"] == "we buy houses knoxville" and not r["decisions"][0]["sure"],
          "gsc_report: the split searches as decisions, in their own file")
    check(all(_no_dash(x) for x in rendered), "no em or en dash in anything the workflows say")
