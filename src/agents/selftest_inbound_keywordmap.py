"""Nova's business brief, Scout's keyword map and Remy's content blend (round 4): the workflows site_brief and
keyword_map, the brief in every draft, the map and the AI answer gaps in the content calendar and the SEO plan, the
question-led page, and the published post handed to the Business Profile post stage. Zero network: a fake profile,
a fake site, a fake DataForSEO client, a fake SerpApi, a fake model, no Search Console; its own agents database,
runs folder and inbound history. Every person, street and number is invented (Example and Sample streets, the
865-555-01xx exchange, example.com).
"""
from __future__ import annotations

import copy
import json
import os
from datetime import date
from pathlib import Path

from . import config

TODAY = date(2026, 12, 7)
KNOX, KNOXVILLE = 9059359, 1026036
CONTRACT = {"keyword", "volume", "volume_scope", "difficulty", "intent", "page_type", "cluster", "main", "target_url",
            "status", "priority"}
PAGES = [
    {"url": "https://www.example.com/about/", "title": "About Sample Street Home Buyers", "h1": ["About us"],
     "paragraphs": ["We are a family-owned company based on Sample Rd.",
                    "We buy houses in Knoxville, Maryville and Alcoa.",
                    "We are the best home buyers in Tennessee and we pay the highest prices."]},
    {"url": "https://www.example.com/", "title": "We Buy Houses Knoxville | Sample Street Home Buyers",
     "h1": ["We buy houses in Knoxville"], "paragraphs": ["Call 865-555-0100 for an offer on your house."]},
]


class _FakeDFS:
    """The DataForSEO helpers the keyword map calls, in the shapes inbound/dataforseo returns; it bills a little
    for each call, so the cost line has something to say."""

    def __init__(self):
        self.spent, self.calls = 0.0, []
        self.county = {"we buy houses knoxville": 320, "sell my house fast knoxville": 210, "we buy houses": 880,
                       "we buy houses near me": 9000, "sell inherited house knox county": 40,
                       "we buy houses maryville": 90}

    def _pay(self, what: str, usd: float) -> None:
        self.spent += usd
        self.calls.append({"path": what, "usd": usd})

    def location_code(self, name: str, *, kind: str = "serp"):
        key = ",".join(x.strip() for x in name.lower().split(","))
        return {"knox county,tennessee,united states": KNOX, "knoxville,tennessee,united states": KNOXVILLE}.get(key)

    def search_volume(self, keywords, *, location_code, language="en"):
        self._pay("volume", 0.09)
        src = self.county if location_code == KNOX else {}
        return {k: {"volume": src[k]} for k in keywords if k in src}

    def keyword_ideas(self, seeds, *, location_code=2840, language="en", limit=200):
        self._pay("ideas", 0.024)
        return []

    def related_keywords(self, seed, *, location_code=2840, language="en", depth=2, limit=100):
        self._pay("related", 0.024)
        return []

    def keyword_difficulty(self, keywords, *, location_code=2840, language="en"):
        self._pay("difficulty", 0.012)
        return {k: 30 for k in keywords}

    def organic(self, keyword, *, location_code=None, lat=None, lng=None, radius_m=20000, depth=10, paa_clicks=0,
                language="en"):
        self._pay("organic", 0.002)
        rows = [{"rank": i + 1, "url": "https://site%d.example/%s/" % (i, keyword.replace(" ", "-")),
                 "domain": "site%d.example" % i, "title": "%s | Site %d" % (keyword.title(), i)} for i in range(5)]
        paa = [{"question": "How long does it take to sell a house for cash in Knoxville?"}] if paa_clicks else []
        return {"organic": rows, "paa": paa, "related": []}

    def autocomplete(self, keyword, *, location_code=None, language="en"):
        self._pay("autocomplete", 0.002)
        return []


class _DrySerp:
    """A SerpApi stand-in on a box that does not spend: every search is refused the way the real one refuses."""
    paid, usd = 0, 0.01

    def ready(self):
        return True

    def google(self, q, **k):
        from inbound import serp
        raise serp.SearchBudget("this box does not spend on searches (dry)")

    def search(self, params):
        return self.google(params.get("q"))


class _NoAds:
    def ready(self):
        return False

    def missing(self):
        return ["GOOGLE_ADS_DEVELOPER_TOKEN"]


def run(check, tmp: Path) -> None:
    from . import store
    from .autopilot import inbound_content as ic
    from .workflows import keyword_map, page_draft, site_brief, video_blog
    base = Path(tmp) / "inbound_keywordmap"
    base.mkdir(parents=True, exist_ok=True)
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.PUBLIC_URL, config.WEBHOOK_SECRET,
            config.SLACK_VOICE, config.SLACK_LAYOUT)
    names = ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR", "INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_DRAFTS",
             "INBOUND_SPEND_WHEN_DRY", "KEYWORD_MAP_MAX_USD", "INBOUND_DAILY_USD", "INBOUND_GSC_SITE")
    env_keep = {k: os.environ.get(k) for k in names}
    config.DATA_DIR, config.DB_PATH, config.RUNS_DIR = base, base / "agents.db", base / "runs"
    config.PUBLIC_URL, config.WEBHOOK_SECRET = "https://agents.example.test", "test-secret"
    config.SLACK_VOICE, config.SLACK_LAYOUT = "plain", "classic"
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound")
    os.environ["AGENTS_DATA_DIR"] = str(base)
    for k in ("INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_SPEND_WHEN_DRY", "KEYWORD_MAP_MAX_USD",
              "INBOUND_GSC_SITE"):
        os.environ.pop(k, None)
    os.environ["INBOUND_DRAFTS"] = "off"
    os.environ["INBOUND_DAILY_USD"] = "10"
    store.init()
    from inbound import drafts
    stand = [(ic, n) for n in ("PROFILE", "GOOGLE", "ROWS", "SITE", "TODAY", "KEYWORD_MAP", "CONTENT_GAPS",
                               "LINK_ASSETS")]
    stand += [(keyword_map, n) for n in ("CLIENT", "SERP", "CRAWL", "ADS")]
    stand += [(site_brief, "CRAWL"), (video_blog, "BRIEF"), (video_blog, "SITE_PAGES"), (page_draft, "BRIEF")]
    saved = [(m, n, getattr(m, n)) for m, n in stand]
    saved_ask = drafts.ASK
    try:
        _checks(check, base)
    finally:
        for m, n, v in saved:
            setattr(m, n, v)
        drafts.ASK = saved_ask
        (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.PUBLIC_URL, config.WEBHOOK_SECRET,
         config.SLACK_VOICE, config.SLACK_LAYOUT) = keep
        for k, v in env_keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _task(i: int, workflow: str, inputs: dict | None = None, details: str = "", agent: str = "seo") -> dict:
    return {"id": i, "workflow": workflow, "agent": agent, "source": "agent:%s" % agent, "thread_id": "th-km-%d" % i,
            "slack_channel": "C-SCOUT", "slack_thread": "1700000100.%04d" % i,
            "payload": json.dumps({"inputs": inputs or {}, "details": details, "requested_by": "Scout"})}


def _checks(check, base: Path) -> None:
    from inbound import brief, compliance, content, drafts, fanout, history, seoplan, textrules, videoblog
    from inbound import profile as prof
    from .autopilot import inbound_content as ic
    from .workflows import content_calendar, keyword_map, page_draft, seo_plan, site_brief, video_blog

    example = prof.load(example_ok=True)
    real = copy.deepcopy(example)
    real["business"]["example"] = False
    real["business"]["name"] = "Sample Street Home Buyers"
    real["business"]["owner_name"] = "Sam Sample"
    ic.PROFILE, ic.TODAY, ic.ROWS = real, TODAY, (lambda p, days: [])
    ic.SITE = lambda p: {}

    # ---- the files load the way the workflow table loads them, and stay clean
    for mod in (site_brief, keyword_map):
        check(callable(getattr(mod, "run", None)) and callable(getattr(mod, "render", None)),
              "%s has run and render" % mod.__name__.rsplit(".", 1)[-1])
    raw = b"".join(Path(m.__file__).read_bytes() for m in (site_brief, keyword_map, brief, fanout))
    raw += Path(__file__).read_bytes()
    text = raw.decode("utf-8")
    check(b"\x08" not in raw and b"\r\n" not in raw and chr(0x2014) not in text and chr(0x2013) not in text,
          "no backspace byte, CRLF or em or en dash in the brief and map files")

    # ---- the brief: only sourced facts, a marketing claim is never one
    b = brief.build(real, pages=PAGES, answers="Fact: we have bought 140 houses since 2019\nFact: we are the best")
    said = " ".join(f["text"] for f in b["proof"])
    check("140" in said and "best" not in said.lower() and all(f.get("source") for f in b["proof"]),
          "the owner's fact enters with its source, the superlative does not")
    check(any(f["kind"] == "owned" and f["source"].startswith("https://www.example.com/about") for f in b["proof"]),
          "a plain statement on the business's own page is a fact with its URL")
    check(all(0 < len(brief.text_for(pur, b)) <= brief.CAP for pur in brief.PURPOSES),
          "every purpose's block stays under %d characters" % brief.CAP)
    check("140" not in brief.text_for("review", b) and "private facts" in brief.text_for("review", b),
          "a review reply gets the private-facts rule and none of the proof numbers")

    # ---- site_brief: the crawl, the owner's lines, the saved brief
    site_brief.CRAWL = lambda p: PAGES
    r = site_brief.run(_task(1, "site_brief", details="Fact: we have bought 140 houses since 2019", agent="inbound"))
    out = site_brief.render(_task(1, "site_brief", agent="inbound"), r)
    check(r["ok"] and r["added"] == 1 and r["facts"] >= 2 and r["missing"],
          "the brief takes the owner's line and the site's statements and asks the owner for the rest")
    check(out.startswith("Business brief saved") and "brief.md: https://agents.example.test/files/1/" in out,
          "the answer says the brief is saved and links it")
    files = Path(r["run_dir"]) / "files"
    check((files / "brief.md").is_file() and "_inputs" not in json.loads((files / "brief.json").read_text("utf-8")),
          "the brief is filed as markdown and JSON, the stored inputs left out of the JSON")
    check(any("140" in f for f in brief.facts(brief.load(profile=real))), "the saved brief keeps the owner's fact")
    site_brief.CRAWL = lambda p: (_ for _ in ()).throw(OSError("site down"))
    r = site_brief.run(_task(2, "site_brief", agent="inbound"))
    check(r["ok"] and "kept what it read before" in r["crawl_note"] and
          any(f.get("kind") == "owned" for f in brief.load(profile=real)["proof"]),
          "a site that cannot be read keeps the statements read before")

    # ---- the brief in every draft
    seen = []
    drafts.ASK = lambda s, u: (seen.append(s) or ("We buy houses in Knox County as they are.", 5, 5))
    os.environ["INBOUND_PROFILE_JSON"] = json.dumps(real)
    try:
        got = drafts.draft("Write one Business Profile post.", "topic: a sale", "gbp_post")
    finally:
        os.environ.pop("INBOUND_PROFILE_JSON", None)
        drafts.ASK = None
    check(got["source"] == "model" and seen and "About the business" in seen[0] and "Sample Street" in seen[0] and
          seen[0].index("About the business") < seen[0].index("Write one Business Profile post."),
          "the model's system prompt carries the brief between the house rules and the job")

    # ---- keyword_map on a dry box: free sources only, the paid run's price said
    fake = _FakeDFS()
    keyword_map.CLIENT = lambda allow: fake if allow else None
    keyword_map.SERP, keyword_map.CRAWL, keyword_map.ADS = _DrySerp(), (lambda p: PAGES), _NoAds()
    t = _task(3, "keyword_map")
    r = keyword_map.run(t)
    out = keyword_map.render(t, r)
    check(r["ok"] and not fake.calls and r["counts"]["keywords"] > 0, "a dry box builds the map from free sources")
    check("would cost" in r["would"] and "$" in r["would"], "and says what a paid run would cost")
    check(len(out.splitlines()) <= 12 and "keyword_map.csv: https://agents.example.test/files/3/" in out,
          "the answer stays within 12 lines and links the files")
    files = Path(r["run_dir"]) / "files"
    csv_text = (files / "keyword_map.csv").read_text("utf-8")
    check(csv_text.startswith("keyword,main,page_type") and "no data" in csv_text,
          "the CSV says no data, never 0, where nothing measured a search")
    rows = fanout.load_map()
    check(rows and all(CONTRACT <= set(x) for x in rows) and not any(x["main"] and x.get("near_me") for x in rows),
          "the saved rows carry the contract's fields and no 'near me' search is a main keyword")
    r2 = keyword_map.run(_task(4, "keyword_map"))
    check(r2["ok"] and r2["reused"], "today's map is reused unless the ask says refresh")

    # ---- keyword_map allowed to spend: the volume, the difficulty, the cost booked
    os.environ["INBOUND_SPEND_WHEN_DRY"] = "1"
    try:
        r = keyword_map.run(_task(5, "keyword_map", {"refresh": "yes", "max_serp_checks": "2"}))
    finally:
        os.environ.pop("INBOUND_SPEND_WHEN_DRY", None)
    rows = fanout.load_map()
    svc = next((x for x in rows if x["main"] and x["page_type"] == "service"), {})
    check(r["ok"] and fake.calls and r["cost"]["dataforseo_usd"] > 0 and r["checks"] == 2,
          "allowed to spend, the map pays DataForSEO and says what it cost")
    check(svc.get("keyword") == "we buy houses knoxville" and svc.get("volume_scope") == "county",
          "the home page's main keyword is the local one with its county volume")
    check(fanout.money_keywords(3) == ["we buy houses", "we buy houses knoxville", "sell my house fast knoxville"],
          "the money keywords are the map's service searches with the most local volume")
    check(any(x["volume"] is None and x["priority"] is None for x in rows),
          "a search with no volume reads None and has no priority")

    # ---- the blend: the calendar and the SEO plan read the map and the AI answer gaps
    gap = {"id": 1, "question": "Can I sell a house that needs a new roof?", "avatar": "repairs",
           "engines": ["Google AI Overviews"], "cited": []}
    km = [{"keyword": "how long does it take to sell a house knoxville", "main": True, "status": "missing",
           "page_type": "post", "cluster": "general", "priority": None, "volume": None, "volume_scope": None,
           "target_url": "", "intent": "question", "difficulty": None},
          {"keyword": "sell house with tenants maryville", "main": True, "status": "weak", "page_type": "situation",
           "cluster": "landlord", "priority": 40.0, "volume": 50, "volume_scope": "county",
           "target_url": "https://www.example.com/rentals/", "intent": "situation", "difficulty": 20}]
    ic.LINK_ASSETS = []
    ic.KEYWORD_MAP, ic.CONTENT_GAPS = [], []
    plain = content_calendar.run(_task(6, "content_calendar", agent="content"))
    check(plain["ok"] and plain["source"] == "bank" and plain["sources"] == ["bank"],
          "with no map and no gaps the calendar is the seller topic bank, as before")
    ic.KEYWORD_MAP, ic.CONTENT_GAPS = km, [gap]
    r = content_calendar.run(_task(7, "content_calendar", agent="content"))
    out = content_calendar.render(_task(7, "x", agent="content"), r)
    check(r["ok"] and {"map", "gap"} <= set(r["sources"]) and r["map_picks"] == 2 and r["gap_picks"] == 1,
          "the map's missing and weak pages and the AI answer gap pick weeks")
    check("the keyword map" in out and content.GAP_LABEL in out and "blog post once published" in out,
          "the answer says where each week came from, and that the week's post is the blog post once published")
    cal = json.loads((Path(r["run_dir"]) / "files" / "content_calendar.json").read_text("utf-8"))
    w = next(x for x in cal["weeks"] if x["video"]["topic"] == "tenants")
    check(w["page_update"]["action"] == "update" and w["page_update"]["page"] == "https://www.example.com/rentals/"
          and w["gbp_from_post"]["draft"] == "post_ready" and len(w["gbp_posts"]) == 1,
          "a weak page is updated, and the post made from the video is the week's post with the bank's as backup")
    r = seo_plan.run(_task(8, "seo_plan"))
    out = seo_plan.render(_task(8, "x"), r)
    check(r["ok"] and r["map_spokes"] >= 1 and r["gap_spokes"] == 1 and "Spokes from the keyword map" in out,
          "the SEO plan's spokes come from the map and the gaps")
    cls = seoplan.clusters(real, [], keyword_map=km, content_gaps=[gap])
    rep = next(c for c in cls if c["avatar"] == "repairs")
    check(any(s["source"] == "gap" and s.get("label") == content.GAP_LABEL for s in rep["spokes"]),
          "the gap joins its avatar's cluster, labelled")
    before = seoplan.clusters(real, [])
    check(all(s["source"] in ("avatar", "bank", "seed", "search") for c in before for s in c["spokes"]),
          "with no map the clusters are built as before")

    # ---- the Friday stage reads the same map and gaps
    from datetime import datetime, timezone
    from .autopilot import policy, sweep
    from .selftest_autopilot import EMPLOYEES
    block = {"kind": "contentplan", "owner": "content", "mode": "plan", "schedule": "Fri 09:20", "slack": "marketing",
             "covers": ["ibcalendar"], "summary": "Next week's content.", "weeks": 1, "gsc_days": 28}
    pol = policy.parse({"business": {"tz": "America/New_York", "hours": "09:00-18:00",
                                     "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
                        "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": ["Casey"]},
                        "stages": {"inbound_content_week": block}}, EMPLOYEES)
    out = sweep.run("inbound_content_week", crm=object(), now=datetime(2026, 12, 11, 14, 20, tzinfo=timezone.utc),
                    pol=pol, sources={}, scorer=object())
    week = next(Path(out.run_dir, "files").glob("content_week_*.md")).stem.rsplit("_", 1)[-1]
    planned = json.loads(history.kv_get("content:plan:%s" % week) or "{}")
    check(planned and planned["weeks"][0]["video"].get("source") in ("map", "gap") and
          any("the week's blog post once it is published" in ln for ln in out.lines) and not out.live,
          "the weekly stage picks its video from the map or the gaps and names the blog post as the week's post")

    # ---- the question-led page, with the story placeholder until the owner gives one
    page_draft.BRIEF = {}
    r = page_draft.run(_task(9, "page_draft", {"topic": "selling a house as-is in Knox County"}, agent="content"))
    out = page_draft.render(_task(9, "x", agent="content"), r)
    md = next((Path(r["run_dir"]) / "files").glob("page_*.md")).read_text("utf-8")
    heads = [ln[3:] for ln in md.splitlines() if ln.startswith("## ")]
    check(r["ok"] and heads and all(h.endswith("?") for h in heads) and content.STORY_SLOT in md,
          "every H2 is a question and the story is the visible placeholder")
    check("question with a two-sentence answer" in out and "placeholder until the owner" in out,
          "the answer says so")
    pg = content.page_draft("selling to a cash buyer or listing with an agent in Knoxville", real,
                            story="A family in Halls sold us a house they had not lived in for years, and they "
                                  "picked the closing date.")
    check(pg["page"]["story"] and content.STORY_SLOT not in pg["text"], "the owner's story replaces the placeholder")
    tb = content.page_draft("how long it takes to sell a house in Knoxville", real)
    check(tb["page"]["table"] and "<table>" in tb["html"] and "| --- |" in tb["markdown"],
          "a comparison topic carries one table")

    # ---- a published post hands its Business Profile post to the post stage, once
    art = videoblog.article(_vtt(), real, video_url="https://www.youtube.com/watch?v=AbCdEfGhIj0",
                            published="2026-12-01", today=TODAY, notes="Fact: we have bought 140 houses since 2019",
                            brief_facts=brief.facts(brief.load(profile=real)))
    check("140 houses" in art["_ground"] and art["story"]["text"] == "", "the owner's notes and the brief ground the post")
    pk = videoblog.pack(art, _vtt(), real)
    videoblog.save_draft(art, gbp_post=pk["gbp_post"])
    live = "https://www.example.com/blog/%s/" % art["slug"]
    r = video_blog.run(_task(10, "video_blog", {"published_url": live}, agent="content"))
    out = video_blog.render(_task(10, "x", agent="content"), r)
    ready = history.drafts("post_ready")
    check(r["ok"] and r.get("marked_only") and len(ready) == 1 and ready[0]["subject"] == live,
          "marking the post published saves one post_ready draft for the post stage")
    body = ready[0]["body"]
    check({"text", "url", "title", "slug"} <= set(body) and len(body["text"]) < 1500 and
          not compliance.blocking(compliance.check(body["text"], "gbp_post", extra={"has_cta_button": True})) and
          not textrules.PHONE.search(body["text"]) and "utm_source=gbp" in body["url"],
          "its text passes the Business Profile post rules, with the link on the button")
    check("went to the post stage" in out, "the answer says the post went to the post stage")
    videoblog.mark_published(art["slug"], live)
    check(len(history.drafts("post_ready")) == 1, "marking it again hands nothing over twice")


def _vtt() -> str:
    from .selftest_inbound_content import _vtt as vtt
    return vtt()
