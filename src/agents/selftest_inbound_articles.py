"""Remy's article writer (round 5): the workflow article_writer, the weekly stage kind `articles` and its release.
Zero network: a fake profile and site, a fake model, a fake DataForSEO and SerpApi, fake page reads; its own agents
database, runs folder and inbound data dir. Every person, street, domain and number is invented (865-555-01xx).
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from . import config

NOW = datetime(2026, 12, 9, 15, 15, tzinfo=timezone.utc)        # Wednesday 10:15am Eastern
ROW = ("articles", ("inbound_articles", "run_articles", "paid", False, True))
SITE = "https://sample-street-buyers.example"
STAGE_BLOCK = {"kind": "articles", "owner": "content", "mode": "plan", "schedule": "Wed 10:15", "slack": "marketing",
               "covers": ["ibarticles"], "per_run": 1, "max_usd": 0.5, "research": True,
               "summary": "One full article a week, checked in code and staged for a named person."}

POOLS = {
    "papers": [
        "Start by finding the papers that show who owns the house now.",
        "Look for the deed, the will and any letters from the court.",
        "Keep the power and the water on while the family decides.",
        "Talk with the family before anyone signs a paper.",
        "Ask the estate's lawyer what the sale needs before you list it.",
        "A title company checks the deed before the sale can close.",
        "Take the photos and the keepsakes out of the house first.",
        "Keep every receipt in one folder so the family can see it.",
        "Ask the family who will sign the papers at the closing.",
        "Plan how the money will be shared before the sale.",
        "A clear plan keeps the family on the same page.",
        "Tell the insurance company that nobody lives in the house now.",
        "Pay the bills that keep the house safe and dry.",
        "The closing is the day the deed changes hands and the money moves.",
        "Your lawyer can tell you what the court still needs.",
    ],
    "repairs": [
        "Walk through each room and write down what needs work.",
        "Some houses need a new roof, and some need only paint.",
        "A soft floor near the tub often means a slow leak below it.",
        "Old wiring is worth a look by a licensed electrician.",
        "A cracked wall can be small or can point to a deeper problem.",
        "Get a written bid before you pay for any big repair.",
        "Fixing a house up takes time, and the bills add up fast.",
        "Selling it as it is can save you the work and the wait.",
        "Photos of each problem help a buyer judge the house.",
        "A buyer who pays cash does not need a bank to say yes.",
        "Ask the city what a notice on the house asks you to do.",
        "Mold, rot and pests all change what a house is worth.",
        "Keep the gutters clear so the rain runs away from the walls.",
        "A furnace that will not start is a common winter surprise.",
        "Write down when each repair was done and who did it.",
    ],
    "tenants": [
        "A lease stays in force when the rental house changes owners.",
        "Give the tenant the notice the lease asks for before a showing.",
        "Collect the rent the same way until the closing day.",
        "Keep the deposit records in one place for the next owner.",
        "A tenant who pays on time can be a plus for some buyers.",
        "Some buyers want the house empty and some want the tenant to stay.",
        "Ask the tenant about any repairs they have asked for before.",
        "Fix what keeps the house safe, even while it is for sale.",
        "Read the lease again before you talk with any buyer.",
        "Hand the keys and the lease to the new owner at closing.",
        "A short walk through with the tenant clears up surprises.",
        "Be kind and clear with the tenant about each step.",
        "Write down which appliances stay with the rental house.",
        "Check that the smoke alarms work before anyone tours it.",
        "Move out dates belong in writing, signed by both sides.",
    ],
    "guest": [
        "Begin with the deed so you know whose name is on the house.",
        "Gather the will, the death certificate and the court letters.",
        "Agree as a family on who speaks for the house.",
        "Keep the utilities on so the pipes do not freeze.",
        "Walk the house with a notebook and list what each room needs.",
        "Decide whether to sell as it is or to make repairs first.",
        "Ask more than one buyer or agent for a written number.",
        "Read every line of an offer before anyone signs it.",
        "A title company makes sure the deed is clean at closing.",
        "Set aside the things the family wants to keep.",
        "Keep a folder of receipts for the estate's records.",
        "Lock the doors and visit the house each week.",
        "Ask a lawyer when a step is not clear to you.",
        "Share the plan in writing so nobody is surprised.",
        "Give yourself time, and take each step in order.",
    ],
}
QUESTIONS = {
    "papers": [("What papers do you need first?", "You need the deed, the will and any letters from the court."),
               ("Who signs when the house is sold?", "The person the court names for the estate signs for it."),
               ("How do you keep the house safe while you decide?", "Keep the power on, lock it and visit it each week."),
               ("How do you choose a path for the house?", "Compare the work, the time and the money each path takes."),
               ("What happens on the closing day?", "The deed changes hands and the money moves to the estate.")],
    "repairs": [("What repairs matter most to a buyer?", "The roof, the wiring and the water lines matter most."),
                ("Do you have to fix the house before you sell it?", "No, you can sell the house as it is."),
                ("How do you price the repairs?", "Get a written bid for each big job before you decide."),
                ("What if the city sent a notice?", "Read what the notice asks and keep a copy for the buyer."),
                ("How do photos help the sale?", "They show the buyer each problem before a visit.")],
    "tenants": [("Does the lease end when the house sells?", "No, the lease stays in force for the new owner."),
                ("How do you show a house with a tenant?", "Give the notice the lease asks for, then set a time."),
                ("What happens to the deposit?", "The deposit records go to the new owner at closing."),
                ("Should the tenant stay or leave?", "It depends on the buyer, so ask each one early."),
                ("What do you hand over at closing?", "You hand over the keys, the lease and the deposit records.")],
}
TABLE = ["| Path | What you do | What to watch |", "| --- | --- | --- |",
         "| Sell it as it is | Sign and close | The offer you take |",
         "| Fix it up and list it | Repair it, then list it | The cost of the repairs |",
         "| Keep it for now | Pay the bills each month | The upkeep and the taxes |"]


def _pool_for(kw: str) -> str:
    k = kw.lower()
    if "tenant" in k or "rental" in k:
        return "tenants"
    if "repair" in k or "code" in k or "fix" in k or "roof" in k:
        return "repairs"
    return "papers"


def _paras(pool: list[str], start: int, n: int, size: int = 5) -> list[str]:
    return [" ".join(pool[(start + p * size + i) % len(pool)] for i in range(size)) for p in range(n)]


def blog_answer(kw: str, money: str, *, tables: int = 1) -> str:
    name = _pool_for(kw)
    pool, qs = POOLS[name], QUESTIONS[name]
    lines = ["TITLE: %s, a plain guide" % (kw[:1].upper() + kw[1:]),
             "META: A plain guide to %s: the papers, the people and the choices, one step at a time for any owner." % kw,
             "SLUG: %s" % "-".join(re.findall(r"[a-z0-9]+", kw.lower())), "---",
             "This guide covers %s, one step at a time. It explains the papers, the people and the choices." % kw, ""]
    for i, (q, a) in enumerate(qs):
        lines += ["## %s" % q, "", a + " " + pool[(i * 2) % len(pool)], ""]
        for para in _paras(pool, i * 4, 4):
            lines += [para, ""]
        if i == 0 and money:
            lines += ["You can read more on [our page about it](%s) before you decide." % money, ""]
        if i == 2:
            for _t in range(tables):
                lines += TABLE + [""]
    lines += ["## Frequently asked questions", "", "### Can you sell before every paper is found?", "",
              "Often you can start, but the closing waits for the papers. Ask the title company.", "",
              "### Do you need to clean out the house?", "", "No, you can take what you want and leave the rest.", "",
              "## Your next step", "", "Take your time and gather what you can. When you are ready, I can walk you "
              "through a plain offer.", "", "[[CTA]]", "", "## Sources", "", "None"]
    return "\n".join(lines)


def guest_answer() -> str:
    pool = POOLS["guest"]
    heads = ["Where should a family start?", "Who speaks for the house?", "Should you fix it or sell it as it is?",
             "What happens at closing?"]
    lines = ["TITLE: What to Know Before You Sell a Family House", "---",
             "Selling a house that came to you from family takes a few clear steps. This guide walks through them.", ""]
    for i, h in enumerate(heads):
        lines += ["## %s" % h, ""]
        for para in _paras(pool, i * 3, 4, 6):
            lines += [para, ""]
    lines += ["Gather the papers first, talk with the family, and take each step in order.", "", "## Sources", "",
              "None"]
    return "\n".join(lines)


class FakeModel:
    def __init__(self):
        self.calls = []

    def __call__(self, system, user):
        self.calls.append((system, user))
        if "The host site:" in user:
            return guest_answer(), 3000, 1800
        kw = re.search(r"(?m)^Main search: (.+)$", user).group(1).strip()
        m = re.search(r"to this page on the business's site: (\S+) \(", system)
        money = m.group(1) if m and m.group(1) != "(none)" else ""
        return blog_answer(kw, money), 5200, 3100


class FakeDFS:
    def __init__(self):
        self.calls, self.spent = [], 0.0

    def location_code(self, name):
        return 1026036

    def organic(self, keyword, *, location_code=None, depth=10, paa_clicks=0, **kw):
        self.calls.append(keyword)
        self.spent += 0.002 + 0.0006 * paa_clicks
        rows = [{"rank": i, "url": "https://rival-%d.example/" % i, "domain": "www.rival-%d.example" % i,
                 "title": "Rival guide %d" % i, "url_exact": False} for i in (1, 2, 3)]
        return {"organic": rows, "paa": [{"question": "Can you sell a house with a tenant in it?", "url_exact": False}],
                "related": []}


class FakeSerp:
    usd = 0.01

    def __init__(self):
        self.paid, self.queries, self.on_search = 0, [], None

    def ready(self):
        return True

    def google(self, q, location="", num=10, **kw):
        if self.on_search:
            self.on_search("google", self.usd)
        self.paid += 1
        self.queries.append(q)
        return {"organic_results": [
            {"position": 1, "link": "https://rival-1.example/guides/tenants", "title": "Rival guide 1"},
            {"position": 2, "link": "https://rival-2.example/blog/rentals", "title": "Rival guide 2"},
            {"position": 3, "link": "https://www.sample-county.gov/housing", "title": "Housing"}]}


def _fetch(url):
    if ".gov" in url:
        return {"status": 200, "title": "Housing", "h2": ["Leases"], "h3": [],
                "body_text": "A lease stays with the house when it changes hands, and the tenant keeps the rights the "
                             "lease gives. " * 8}
    if url.rstrip("/").count("/") <= 2:
        raise AssertionError("a hidden result's home page was fetched: %s" % url)
    return {"status": 200, "title": "A rival guide", "h2": ["The lease", "The deposit"], "h3": [],
            "body_text": "A rival page. " * 40}


def _pages() -> list[dict]:
    def pg(path, title, h1, paras, links=None):
        return {"url": SITE + path, "status": 200, "title": title, "h1": [h1], "h2": [], "h3": [],
                "paragraphs": paras, "paragraph_links": links or [[] for _ in paras], "internal": [],
                "body_text": " ".join(paras)}
    old = ("When a family member leaves a home behind, many people who need to sell an inherited house start by "
           "cleaning it out, one room at a time, with the whole family helping.")
    return [pg("/", "Sample Street Home Buyers | We buy houses", "We buy houses in Knoxville",
               ["A local home buyer for houses in any condition, with a plain offer."]),
            pg("/sell-inherited-house/", "Sell an inherited house | Sample Street Home Buyers", "Sell an inherited house",
               ["Selling a house that came through an estate, step by step."]),
            pg("/sell-rental-property/", "Sell a rental property | Sample Street Home Buyers", "Sell a rental property",
               ["Selling a rental house with or without the tenant."]),
            pg("/blog/cleaning-out-a-family-house/", "Cleaning out a family house", "Cleaning out a family house",
               [old, "Keep a box for the papers and a box for the photos, and label each one before it leaves."]),
            pg("/contact/", "Contact us", "Contact us", ["Call or text us."])]


def _profile(repo: Path) -> dict:
    return {"business": {"name": "Sample Street Home Buyers", "site": SITE, "phone": "865-555-0123",
                         "address": {"city": "Knoxville", "state": "TN"},
                         "description": "A local home buyer for houses in any condition."},
            "service_area": {"state": "TN", "counties": ["Knox"], "cities": ["Knoxville", "Farragut"]},
            "voice": {"sender_first_name": "Pat", "brand_line": "a local home buyer"},
            "blog": {"base_url": SITE + "/blog/", "landing_url": SITE + "/get-offer/", "format": "astro",
                     "author": "Sample Street Home Buyers", "repo_path": str(repo)}}


def _task(i: int, inputs: dict | None = None, details: str = "") -> dict:
    return {"id": i, "workflow": "article_writer", "agent": "content", "source": "agent:content",
            "thread_id": "th-%d" % i, "slack_channel": "C-REMY", "slack_thread": "1700000000.%04d" % i,
            "payload": json.dumps({"inputs": inputs or {}, "details": details, "requested_by": "Remy"})}


def _register() -> bool:
    from .autopilot import policy, registry
    kind, row = ROW
    if kind in registry.EXTRA:
        return False
    registry.EXTRA[kind] = row
    policy.KINDS = tuple(policy.KINDS) + (kind,)
    policy.SPEND_BY_KIND[kind] = row[2]
    policy.NO_PRESETS = tuple(policy.NO_PRESETS) + (kind,)
    return True


def _unregister(added: bool) -> None:
    if not added:
        return
    from .autopilot import policy, registry
    kind = ROW[0]
    registry.EXTRA.pop(kind, None)
    policy.KINDS = tuple(k for k in policy.KINDS if k != kind)
    policy.SPEND_BY_KIND.pop(kind, None)
    policy.NO_PRESETS = tuple(k for k in policy.NO_PRESETS if k != kind)


def run(check, tmp: Path) -> None:
    from inbound import articles, drafts
    from . import store
    from .autopilot import inbound_content as ic
    from .workflows import article_writer as aw
    base = Path(tmp) / "inbound_articles"
    base.mkdir(parents=True, exist_ok=True)
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.PUBLIC_URL, config.WEBHOOK_SECRET)
    names = ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR", "INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_DRAFTS",
             "INBOUND_DAILY_USD", "INBOUND_SPEND_WHEN_DRY", "INBOUND_ARTICLE_MAX_USD", "SERPAPI_KEY",
             "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD", "INBOUND_WP_URL", "INBOUND_WP_USER", "INBOUND_WP_APP_PASSWORD")
    env_keep = {k: os.environ.get(k) for k in names}
    config.DATA_DIR, config.DB_PATH, config.RUNS_DIR = base, base / "agents.db", base / "runs"
    config.PUBLIC_URL, config.WEBHOOK_SECRET = "https://agents.example.test", "test-secret"
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound")
    os.environ["AGENTS_DATA_DIR"] = str(base)
    for k in names[2:]:
        os.environ.pop(k, None)
    os.environ["INBOUND_DRAFTS"] = "off"
    os.environ["INBOUND_DAILY_USD"] = "10"
    store.init()
    saved_ic = {n: getattr(ic, n) for n in ("PROFILE", "KEYWORD_MAP", "CONTENT_GAPS", "TODAY")}
    saved_aw = {n: getattr(aw, n) for n in ("DFS", "SERP", "FETCH", "PAGES", "SITEMAP")}
    saved_ask = (drafts.ASK, articles.ASK)
    added = _register()
    try:
        _checks(check, base)
    finally:
        _unregister(added)
        for n, v in saved_ic.items():
            setattr(ic, n, v)
        for n, v in saved_aw.items():
            setattr(aw, n, v)
        drafts.ASK, articles.ASK = saved_ask
        config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.PUBLIC_URL, config.WEBHOOK_SECRET = keep
        for k, v in env_keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _checks(check, base: Path) -> None:
    from datetime import date
    from inbound import articles, drafts, history, spendcap, videoblog
    from . import channels, scheduler
    from .autopilot import inbound_articles as ia, inbound_content as ic, ledger, policy, stages, sweep
    from .selftest_autopilot import EMPLOYEES
    from .workflows import article_writer as aw

    repo = base / "site_repo"
    (repo / "src" / "content" / "blog").mkdir(parents=True, exist_ok=True)
    p = _profile(repo)
    ic.PROFILE = p
    ic.KEYWORD_MAP = [{"keyword": "sell rental house with tenants knoxville", "page_type": "post", "status": "missing",
                       "priority": 50, "main": True, "cluster": "landlord"}]
    ic.CONTENT_GAPS = []
    ic.TODAY = date(2026, 12, 9)
    aw.PAGES = lambda prof: _pages()
    aw.SITEMAP = lambda site: [SITE + "/blog/cleaning-out-a-family-house/", SITE + "/sell-inherited-house/"]
    aw.FETCH = _fetch
    dfs, serp = FakeDFS(), FakeSerp()
    aw.DFS = lambda allow: dfs if allow else None
    aw.SERP = serp
    model = FakeModel()
    drafts.ASK = model

    # ---- a blog post asked for by name, on a dry box: no paid research, written, checked, staged
    r = aw.run(_task(1, {"topic": "sell inherited house knoxville"}))
    check(r.get("ok") and not r.get("needs_person"), "the asked-for post is written and every check passes (%s)" % (
        "; ".join(r.get("problems") or []) or r.get("problem") or "ok")[:300])
    if not r.get("ok"):
        return
    files = Path(r["run_dir"]) / "files"
    check(all((files / n).is_file() for n in r["files"]), "the post, the pack and the check file are in the run folder")
    post_text = (files / r["files"][0]).read_text(encoding="utf-8")
    check(articles.astro_problems(post_text) == [] and post_text.startswith("---\ntitle: "),
          "the post carries the Astro blog collection's frontmatter")
    check("[Get my offer](%s/get-offer/" % SITE in post_text and "utm_campaign=%s" % r["slug"] in post_text,
          "the one button goes to the landing page, tagged with the post's slug")
    check(SITE + "/sell-inherited-house/" in post_text, "the post links to the matching situation page")
    check(dfs.calls == [] and serp.paid == 0, "a dry box buys no research")
    check(r["research"]["used"] == "none" and "not researched" in r["research"]["notes"][0],
          "the answer says what was not researched")
    b = ledger.batch(int(r["batch"]))
    check(b and b["kind"] == "article" and b["stage"] == ia.STAGE and b["status"] == "staged",
          "the post is staged as an article batch for a named person")
    it = (b or {}).get("items", [{}])[0]
    check(it.get("format") == "astro" and it.get("sha256") == articles.file_sha(it.get("file")),
          "the batch item names the file, its format and its fingerprint")
    pack = (files / "article_pack.md").read_text(encoding="utf-8")
    check("cleaning-out-a-family-house" in pack and "sell an inherited house" in pack,
          "the pack suggests a link to the new post from an existing post, on its own words")
    check("Hero image:" in pack and "never runs git" in pack, "the pack carries the image brief and the release rule")
    drafts_now = history.drafts("article")
    check(len(drafts_now) == 1 and drafts_now[0]["body"]["keyword"] == "sell inherited house knoxville",
          "the article is kept as a draft in the inbound history")
    check(any(x.get("slug") == r["slug"] for x in videoblog.records()), "the post is in the post record")
    text = aw.render(_task(1), r)
    check("Blog post written" in text and "Staged as batch %s" % r["batch"] in text and "Nothing is published" in text,
          "the answer names the post, the batch and that nothing is published")
    check(not any(ch in text for ch in (chr(0x2014), chr(0x2013))), "the answer carries no dash")

    # ---- the same topic again is refused, naming what to improve
    again = aw.run(_task(2, {"topic": "sell inherited house knoxville"}))
    check(not again.get("ok") and again.get("refused") and "already covers it" in again["refused"],
          "a topic an earlier article covers is refused")
    check(len(model.calls) == 1, "a refused topic costs no model call")
    check("Not written" in aw.render(_task(2), again), "the refusal is said plainly")

    # ---- with money allowed: DataForSEO's questions, SerpApi's top pages, the hidden pages never fetched
    os.environ["INBOUND_SPEND_WHEN_DRY"] = "1"
    before_usd = spendcap.usd_today()
    r2 = aw.run(_task(3, {"topic": "sell house that needs repairs knoxville"}))
    os.environ.pop("INBOUND_SPEND_WHEN_DRY", None)
    check(r2.get("ok"), "a researched post is written (%s)" % (r2.get("problem") or "; ".join(r2.get("problems") or []))[:300])
    if r2.get("ok"):
        check(r2["research"]["used"] == "dataforseo" and r2["research"]["pages_from"] == "serpapi",
              "the results page comes from DataForSEO and the top pages from one SerpApi search")
        check(dfs.calls and serp.paid == 1, "one DataForSEO call and one SerpApi search")
        check(r2["research"]["paa"] == ["Can you sell a house with a tenant in it?"], "People Also Ask comes from DataForSEO")
        check(r2["research_usd"] > 0 and spendcap.usd_today() > before_usd, "the research and the model are booked to the day cap")
        check("rival-1.example/" not in [u.rstrip("/") + "/" for u in r2["research"]["rivals"]],
              "a hidden result's home page was never read")
        pack2 = (Path(r2["run_dir"]) / "files" / "article_pack.md").read_text(encoding="utf-8")
        check("from one SerpApi search" in pack2, "the pack says where the top pages came from")

    # ---- a contributor article: the host's guidelines, no link, the author line, the reply draft
    r3 = aw.run(_task(4, {"site": "blog.example.com", "topic": "What to know before you sell a family house"},
                      details="Guidelines: Articles run 900 to 1,300 words. No links in your bio, please."))
    check(r3.get("ok") and not r3.get("needs_person"), "the contributor article is written and passes (%s)" % (
        r3.get("problem") or "; ".join(r3.get("problems") or []))[:300])
    if r3.get("ok"):
        f3 = Path(r3["run_dir"]) / "files"
        art3 = (f3 / r3["files"][0]).read_text(encoding="utf-8")
        check("http" not in art3 and "Sample Street" not in art3, "the article carries no link and no business name")
        check((f3 / "bio_line.txt").read_text(encoding="utf-8").strip() == "Sample Street Home Buyers",
              "the author line follows the host: the name only when bios may not link")
        check((f3 / "cover_note.txt").is_file() and (f3 / "reply_draft.txt").is_file(),
              "the pack holds a cover note and a reply draft")
        check(history.drafts("link_reply") and history.drafts("link_reply")[0]["subject"] == "blog.example.com",
              "the reply for the link thread is kept as a draft, never sent")
        b3 = ledger.batch(int(r3["batch"]))
        check(b3 and b3["items"][0]["kind"] == "contributor", "the contributor pack is staged as an article batch")
        check("No link, no pitch, no price" in aw.render(_task(4), r3), "the answer says what the article leaves out")

    # ---- the stage: the handed-over block loads, plan mode spends nothing
    pb = {"business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
          "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": ["Casey"]},
          "stages": {ia.STAGE: dict(STAGE_BLOCK)}}
    try:
        pol, why = policy.parse(pb, EMPLOYEES), ""
    except policy.PolicyError as exc:
        pol, why = None, str(exc)
    check(pol is not None and ia.STAGE in pol.stages, "the handed-over block loads%s" % ((" (%s)" % why[:200]) if why else ""))
    if pol is None:
        return
    st = pol.stages[ia.STAGE]
    check(ia.block_problems(st) == [], "a good block has nothing wrong")
    bad = policy.Stage(id="x", kind="articles", owner="content", mode="plan", summary="", schedule=[], presets=[],
                       params={"per_rn": 1, "per_run": 9, "kinds": ["video"], "format": "pdf"})
    msgs = " | ".join(ia.block_problems(bad))
    check("did you mean per_run" in msgs and "per_run must be" in msgs and "kinds holds" in msgs and "format is" in msgs,
          "a near-miss and bad values are refused")
    check(scheduler.parse("Wed 10:15").days == frozenset({2}), "the stage fires Wednesdays")
    check(channels.department("articles", ia.STAGE, st) == "marketing", "the stage reports to marketing")
    ic.CONTENT_GAPS = [{"id": 41, "question": "Who buys a house with a tenant still living in it?", "avatar": "landlord"}]
    calls, paid, dcalls = len(model.calls), serp.paid, len(dfs.calls)
    spent, nbatches = spendcap.usd_today(), len(ledger.batches())
    out = sweep.run(ia.STAGE, crm=object(), now=NOW, pol=pol, sources={}, scorer=object())
    check(out.head.startswith("Would write the blog post 'who buys a house with a tenant still living in it' next")
          and "content gap" in out.head, "the plan names the next topic, a content gap first, and why")
    check(out.would_usd > 0 and out.usd == 0 and not out.live and out.writes == 0, "plan mode says the cost and spends nothing")
    check(len(model.calls) == calls and serp.paid == paid and len(dfs.calls) == dcalls,
          "plan mode calls no model and buys no search")
    check(spendcap.usd_today() == spent and len(ledger.batches()) == nbatches, "plan mode books nothing and stages nothing")
    check(any(ln.startswith("After that: sell rental house with tenants knoxville") for ln in out.lines),
          "the plan lists what comes after (%s)" % " | ".join(out.lines)[:200])

    # ---- the stage live (forced): a contributor yes with its pitch first (per_run 1); a yes with no pitch on file
    # is said once for a person and never guessed at
    ic.CONTENT_GAPS = []
    ledger.batch_create("inbound_link_outreach", "link_outreach", [{
        "domain": "news.example.org", "email": "lee@news.example.org", "name": "Lee", "kind": "contributor",
        "page_url": "https://news.example.org/write-for-us/",
        "idea": 'a plain answer to "what should a family do first with a house they were left". From our own work: '
                "Sample Street Home Buyers buys houses in Knoxville."}], 0.0)
    did = history.add_draft("contributor_accepted", "news.example.org", {
        "site": "news.example.org", "url": "https://news.example.org/write-for-us/", "contact": "lee@news.example.org",
        "name": "Lee", "reply": "Sure, send the article over.", "accepted": "2026-12-08T15:00:00.000Z"})
    history.add_draft("contributor_accepted", "quiet.example.net", {
        "site": "quiet.example.net", "url": "", "contact": "kim@quiet.example.net", "name": "Kim",
        "reply": "Yes, write it.", "accepted": "2026-12-08T16:00:00.000Z"})

    def live_ctx(run_id):
        return stages.Ctx(policy=pol, stage=st, crm=object(), run_id=run_id, now=NOW, live=True,
                          out=stages.Summary(stage=st.id, kind=st.kind, owner=st.owner, mode="live", live=True),
                          sources={}, scorer=object(), task_id=0)
    ctx = live_ctx("r-live-1")
    ia.run_articles(ctx)
    check(ctx.out.acted == 1 and ctx.out.batch and ctx.out.usd > 0 and
          any("contributor article for news.example.org" in ln for ln in ctx.out.lines),
          "live, the stage writes the contributor article first (%s)" % "; ".join(ctx.out.problems)[:200])
    acc = [d for d in history.drafts("contributor_accepted", status="written") if d["id"] == did]
    check(len(acc) == 1, "the contributor yes is marked written")
    nopitch = [x for x in ctx.out.problems if "quiet.example.net has no pitch idea on file" in x]
    check(bool(nopitch), "a yes with no pitch on file is said for a person, never guessed at")
    from agents import channels
    check(bool(nopitch) and channels.classify(nopitch[0], "articles") == "finding",
          "it is filed as the team's work on the board, never as breakage in the issues channel")
    check(any(e.get("action") == "article" for e in ledger.events(stage=ia.STAGE)), "the spend is in the ledger")
    b4 = ledger.batch(int(ctx.out.batch))
    check(b4 and b4["items"][0]["kind"] == "contributor" and b4["items"][0]["site"] == "news.example.org",
          "the stage's article is staged for a person like an asked one")

    # ---- the next live run writes the keyword map's post
    ctx2 = live_ctx("r-live-2")
    ia.run_articles(ctx2)
    check(ctx2.out.acted == 1 and any("sell rental house with tenants knoxville" in ln for ln in ctx2.out.lines),
          "the next run writes the keyword map's missing post (%s)" % "; ".join(ctx2.out.problems)[:200])

    # ---- a business whose blog posts come from its videos: contributor articles only, and an asked post is refused
    vf = json.loads(json.dumps(p))
    vf["blog"] = dict(vf.get("blog") or {}, posts_from="video")
    ic.PROFILE = vf
    ctx3 = live_ctx("r-live-3")
    ia.run_articles(ctx3)
    check(ctx3.out.acted == 0 and any("contributor articles only" in ln for ln in ctx3.out.lines),
          "with blog.posts_from video the stage writes no blog post (%s)" % "; ".join(ctx3.out.lines)[:200])
    rv = aw.run(_task(9, {"topic": "sell house with code violations knoxville"}))
    check(not rv.get("ok") and "video_blog" in str(rv.get("problem")) and
          aw.render(_task(9), rv).startswith("No article yet"),
          "an asked-for blog post is refused, and the answer names the video route")
    ic.PROFILE = p

    # ---- the release: dry says, commit copies the post into the repo and nowhere else
    bid = int(r["batch"])
    dry = ia.release(bid, commit=False)
    check(dry["dry"] and dry["sent"] == 1 and "src" in dry["done"][0]["would"], "a dry release says where the post goes")
    before = {q for q in repo.rglob("*") if q.is_file()}
    got = ia.release(bid, commit=True)
    after = {q for q in repo.rglob("*") if q.is_file()}
    dest = repo / "src" / "content" / "blog" / ("%s.md" % r["slug"])
    check(got["sent"] == 1 and after - before == {dest} and dest.read_bytes() == Path(it["file"]).read_bytes(),
          "the release copies the one post into src/content/blog and nowhere else")
    check(ledger.batch(bid)["status"] == "sent" and not (repo / ".git").exists(), "the batch is released; no git ran")
    check(any(d["id"] == it.get("draft_id") for d in history.drafts("article", status="released")),
          "the article draft reads released")
    try:
        ia.release(bid, commit=True)
        twice = False
    except SystemExit:
        twice = True
    check(twice, "a released batch cannot be released again")
    if r3.get("ok"):
        c = ia.release(int(r3["batch"]), commit=True)
        check(c["sent"] == 1 and "by hand" in c["next"], "a contributor pack is marked released and nothing is sent")

    # ---- the files themselves
    for rel in ("inbound/articles.py", "agents/workflows/article_writer.py", "agents/autopilot/inbound_articles.py",
                "agents/selftest_inbound_articles.py"):
        raw = (Path(__file__).resolve().parents[1] / rel).read_bytes()
        txt = raw.decode("utf-8")
        check(not any(ch in txt for ch in (chr(0x2014), chr(0x2013), chr(0x2026), chr(8))) and b"\r\n" not in raw,
              "%s carries no dash, ellipsis, backspace or CRLF" % rel)
