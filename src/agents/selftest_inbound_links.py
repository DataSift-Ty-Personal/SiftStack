"""Scout's link building (the inbound team, round 3): the two link workflows (link_prospects, link_outreach), the
two stage kinds (linkreplies, linkwatch) and the release of a link_outreach batch (autopilot/inbound_links.py),
driven end to end through fakes. Zero network: SerpApi, every web page, the model, Instantly and ZeroBounce are
stand-ins, and nothing is emailed.

Its own database, run folder, inbound history, cold email state folder and environment, set before anything
touches them and put back after, so a run on its own never writes the real agents.db or the real link ledger.
Every business, person, street, domain and number here is invented; phones sit on the 555 exchange.

Round 4: the sweep's new sources (the links three rivals share through a fake DataForSEO client, the pages AI
answers cite, local sponsor pages with both pages, contributor sites capped at 2 a month), authority and spam
scores, robots.txt, the dry box that pays for nothing, the copy for the new kinds, and the linkprospects stage,
whose plan mode makes no searcher and no DataForSEO client.
"""
from __future__ import annotations

import copy
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config

NOW = datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc)       # Monday 11am Eastern
SITE = "https://www.samplehomebuyers.example.com"
GUIDE = SITE + "/guides/inherited-house"
INBOX = "pat@samplelinks.example.com"
ENV = ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR", "INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_DRAFTS",
       "INBOUND_SERPAPI_DAILY", "INBOUND_DAILY_USD", "SERPAPI_USD", "COLD_EMAIL_STATE_DIR", "COLD_EMAIL_INSTALL",
       "INBOUND_LINK_ACCOUNTS", "INBOUND_LINK_SENDER", "COLD_EMAIL_ADDRESS", "COLD_EMAIL_SENDER_FIRST",
       "COLD_EMAIL_SENDER_LAST", "INSTANTLY_API_KEY", "ZEROBOUNCE_API_KEY", "SERPAPI_KEY", "INBOUND_SPEND_WHEN_DRY",
       "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD", "INBOUND_DATAFORSEO_DAILY_USD")
STAGES = {"linkreplies": "inbound_link_replies", "linkwatch": "inbound_link_watch",
          "linkprospects": "inbound_link_prospects"}
ASKED: list = []
RIVALS3 = [{"name": "Rival House Buyers", "site": "https://rivalbuyers.example.org"},
           {"name": "Quick Cash Homes", "site": "https://quickcash.example.net"},
           {"name": "Hometown Offers", "site": "https://hometownoffers.example.com"}]


# ---------------------------------------------------------------------- the business
def profile(**over) -> dict:
    p = {"business": {"name": "Sample Home Buyers", "site": SITE, "phone": "(865) 555-0142",
                      "address": {"city": "Knoxville", "state": "TN"},
                      "postal_address": "100 Example Ave, Knoxville, TN 37902"},
         "service_area": {"state": "TN", "counties": ["Knox"], "cities": ["Knoxville"]},
         "keywords": {"core": ["we buy houses"]},
         "competitors": [{"name": "Rival House Buyers", "site": "https://rivalbuyers.example.org"}],
         "links": {"sender_name": "Pat Sample", "sending_accounts": [INBOX],
                   "assets": [{"url": GUIDE, "title": "What to do with an inherited house in Knox County",
                               "kind": "guide", "topics": ["probate", "estate"], "avatar": "inherited"}]}}
    for k, v in over.items():
        if k == "business":
            p["business"].update(v)
        elif k == "links":
            p["links"].update(v)
        else:
            p[k] = v
    return p


# ---------------------------------------------------------------------- the web pages
def page(title, body, extra="") -> str:
    return "<html><head><title>%s</title></head><body><h1>%s</h1>%s%s</body></html>" % (
        title, title.split("|")[0].strip(), body, extra)


PAGES = {
    "https://sample-estate-law.example.net/probate": page(
        "Estate Planning and Probate | Sample Estate Law",
        "<p>We help families in Knoxville and Knox County with wills, trusts and probate.</p>"
        "<p>Contact Pat Sample, Attorney: pat@sample-estate-law.example.net</p>"),
    "https://samplelibrary.example.org/probate": page(
        "Probate and estate resources | Sample County Library",
        "<p>Helpful links for families settling an estate in Knox County.</p>"
        "<p>Contact Jamie Sample, Librarian: jamie.sample@samplelibrary.example.org</p>",
        '<a href="https://court.example.gov/probate">Probate court</a>'),
    "https://friendly.example.org/links": page(
        "Local help for homeowners | Friendly Neighbors",
        "<p>Local companies in Knoxville.</p><p>Editor: editor@friendly.example.org</p>",
        '<a href="%s/">Sample Home Buyers</a>' % SITE),
    "https://bestlists.example.net/cash-buyers": page(
        "Best cash home buyers in Knoxville | Best Lists",
        "<p>Rival House Buyers and others buy houses in Knoxville.</p><p>Editor: Lee Example, Editor: "
        "lee@bestlists.example.net</p>"),
    "https://seo-blog.example.net/write-for-us": page(
        "Write for us | Home Blog", "<p>Sponsored posts are $75 per post.</p><p>Email: sales@seo-blog.example.net</p>"),
    "https://neighbors.example.org/news": page(
        "Knoxville neighborhood news | Neighbors", "<p>Sample Home Buyers sponsored the cleanup in Knoxville.</p>"
        "<p>Send news to: news@neighbors.example.org</p>"),
    "https://news.example.org/housing": page(
        "Housing market news for Knox County | Sample News", "<p>Reporter: Sam Example, Reporter: sam@news.example.org</p>"),
    "https://knoxpod.example.com/": page(
        "Knox Real Estate Podcast | Episodes", "<p>Host: Robin Example, Host: robin@knoxpod.example.com</p>"),
    "https://knoxchamber.example.org/join": page("Join the chamber | Sample Chamber", "<p>Membership in Knoxville.</p>"),
}
SEARCH = {"partner": "https://sample-estate-law.example.net/probate", "resource_page": "https://samplelibrary.example.org/probate",
          "list_inclusion": "https://bestlists.example.net/cash-buyers", "unlinked_mention": "https://neighbors.example.org/news",
          "data_story": "https://news.example.org/housing", "podcast": "https://knoxpod.example.com/",
          "association": "https://knoxchamber.example.org/join"}


def _a(href, words) -> str:
    return '<a href="%s">%s</a>' % (href, words)


# Round 4's pages: rivals' shared links, sponsor groups, contributor sites, pages AI answers cite, a blocked site.
RIVAL_LINKS = _a("https://rivalbuyers.example.org/", "Rival House Buyers") + _a("https://quickcash.example.net/", "Quick Cash Homes")
PAGES4 = {
    "https://kidsleague.example.org/": page(
        "Knoxville Youth Baseball League | Kids League", "<p>Baseball for children and families in Knoxville.</p>",
        _a("/sponsors", "Our Sponsors") + _a("/donate", "Donate")),
    "https://kidsleague.example.org/sponsors": page(
        "Our Sponsors | Kids League", "<p>Thank you to our sponsors.</p><p>Contact: board@kidsleague.example.org</p>",
        RIVAL_LINKS + _a("https://bakery.example.com/", "Sample Bakery")),
    "https://buyerlist.example.net/": page(
        "Best cash home buyers in Knoxville | Buyer List",
        "<p>Local buyers who purchase houses in Knoxville.</p><p>Editor: Morgan Example, Editor: "
        "morgan@buyerlist.example.net</p>", RIVAL_LINKS),
    "https://sponsoredposts.example.net/": page(
        "Home tips | Sponsored Posts", "<p>Sponsored posts are $50 per post. Write for us.</p>", RIVAL_LINKS),
    "https://knoxfoodbank.example.org/": page(
        "Knox County Food Bank | Feeding families in Knoxville",
        "<p>We serve families and seniors across Knox County.</p>", _a("/donate", "Donate") + _a("/sponsors", "Our Sponsors")),
    "https://knoxfoodbank.example.org/sitemap.xml":
        "<urlset><url><loc>https://knoxfoodbank.example.org/donate</loc></url>"
        "<url><loc>https://knoxfoodbank.example.org/sponsors</loc></url></urlset>",
    "https://knoxfoodbank.example.org/sponsors": page(
        "Our Sponsors | Knox County Food Bank", "<p>Thank you to our sponsors.</p>",
        _a("https://bakery.example.com/", "Sample Bakery") + _a("https://grocer.example.net/", "Sample Grocer")
        + _a("https://bank.example.org/", "Sample Bank")),
    "https://seniorcenter.example.org/": page(
        "Farragut Senior Center | Seniors in Knoxville", "<p>Programs for older adults.</p>", _a("/give", "Ways to give")),
    "https://knoxhomeblog.example.com/write-for-us": page(
        "Write for us | Knox Home Blog",
        "<p>We publish articles from local experts on selling a house, estates, probate and moving in Knoxville.</p>"
        "<p>Contributor guidelines: plain, useful articles. Editor: Dana Example, Editor: dana@knoxhomeblog.example.com</p>"),
    "https://seniorliving.example.org/write-for-us": page(
        "Write for us | Senior Living Guide",
        "<p>We accept articles about seniors, downsizing, moving and homes in Tennessee.</p>"
        "<p>Editor: Casey Example, Editor: casey@seniorliving.example.org</p>"),
    "https://landlordnews.example.net/contribute": page(
        "Contribute an article | Landlord News",
        "<p>Become a contributor: articles for landlords on rentals, tenants and selling property.</p>"
        "<p>Editor: Riley Example, Editor: riley@landlordnews.example.net</p>"),
    "https://paidblog.example.net/write-for-us": page(
        "Write for us | Paid Blog", "<p>Write for us. Guest post price list: $100 per post for homes and estates.</p>"
        "<p>Email: ads@paidblog.example.net</p>"),
    "https://probateguide.example.org/selling-inherited-homes": page(
        "Selling an inherited home | Probate Guide",
        "<p>A guide for families in Knox County on probate, estates and selling the house. Updated March 3, 2026.</p>"
        "<p>Questions: Jordan Example, Editor: jordan@probateguide.example.org</p>"),
    "https://oldnews.example.org/2019-story": page(
        "Selling a house in probate | Old News", "<p>Published June 5, 2019. Probate and estates in Knox County.</p>"
        "<p>Reporter: Pat Example, Reporter: pat@oldnews.example.org</p>"),
    "https://toplist.example.net/best-buyers": page(
        "Top 5 cash home buyers in Knoxville | Toplist Home Buyers",
        "<p>Our picks for selling a house fast in Knoxville.</p><ol><li>1. Toplist Home Buyers: that is us</li>"
        "<li>2. Rival House Buyers</li></ol><p>Contact: hello@toplist.example.net</p>"),
    "https://namesus.example.org/guide": page(
        "How to sell a house as is | Names Us",
        "<p>Local buyers such as Sample Home Buyers buy houses as is in Knoxville. Updated 2026-10-01.</p>"
        "<p>Editor: editor@namesus.example.org</p>"),
    "https://blockedsite.example.org/robots.txt": "User-agent: *\nDisallow: /",
    "https://blockedsite.example.org/help": page("Help for sellers | Blocked Site", "<p>Never read.</p>"),
}
SEARCH4 = {"community": ["https://knoxfoodbank.example.org/", "https://seniorcenter.example.org/"],
           "contributor": ["https://knoxhomeblog.example.com/write-for-us", "https://seniorliving.example.org/write-for-us",
                           "https://landlordnews.example.net/contribute", "https://paidblog.example.net/write-for-us"]}
CITED = ["https://probateguide.example.org/selling-inherited-homes", "https://rivalbuyers.example.org/blog/top-buyers",
         "https://oldnews.example.org/2019-story", "https://toplist.example.net/best-buyers",
         "https://www.yelp.com/search/cash-buyers", "https://namesus.example.org/guide", "https://blockedsite.example.org/help"]


class FakeDFS:
    """DataForSEO's backlinks helpers, the shapes inbound/dataforseo.py returns; every call recorded and priced."""

    def __init__(self):
        self.calls: list = []
        self.spent = 0.0
        self.max_usd = None

    def _pay(self, path, rows):
        usd = round(0.024 + 0.000036 * rows, 6)
        self.spent += usd
        self.calls.append({"path": path, "usd": usd})

    def domain_intersection(self, targets, exclude=(), limit=100):
        a, b = targets
        self._pay("backlinks/domain_intersection/live", limit)
        both = {a: 2, b: 1}
        rows = {("rivalbuyers.example.org", "quickcash.example.net"): [
                    {"domain": "kidsleague.example.org", "rank": 18, "spam_score": 2, "backlinks": both},
                    {"domain": "buyerlist.example.net", "rank": 35, "spam_score": 4, "backlinks": both},
                    {"domain": "yelp.com", "rank": 90, "spam_score": 1, "backlinks": both},
                    {"domain": "spammy.example.xyz", "rank": 5, "spam_score": 10, "backlinks": both},
                    {"domain": "linkseller.example.com", "rank": 30, "spam_score": 45, "backlinks": both},
                    {"domain": "sponsoredposts.example.net", "rank": 22, "spam_score": 8, "backlinks": both}],
                ("rivalbuyers.example.org", "hometownoffers.example.com"): [
                    {"domain": "kidsleague.example.org", "rank": 18, "spam_score": 2, "backlinks": {a: 1, b: 1}},
                    {"domain": "onerival.example.net", "rank": 12, "spam_score": 3, "backlinks": {a: 3, b: 0}}],
                ("quickcash.example.net", "hometownoffers.example.com"): [
                    {"domain": "nofollowhub.example.org", "rank": 40, "spam_score": 5, "backlinks": {a: 4, b: 4},
                     "nofollow_share": 0.9},
                    {"domain": "rivalbuyers.example.org", "rank": 25, "spam_score": 3, "backlinks": {a: 1, b: 1}}]}
        return [dict(r) for r in rows.get((a, b), [])]

    def bulk_ranks(self, domains):
        self._pay("backlinks/bulk_ranks/live", len(domains))
        return {d: (40 if d == "sample-estate-law.example.net" else 18 if d == "kidsleague.example.org" else 20)
                for d in domains if d != "knoxpod.example.com"}

    def bulk_spam_scores(self, domains):
        self._pay("backlinks/bulk_spam_score/live", len(domains))
        return {d: (55 if d == "knoxpod.example.com" else 3) for d in domains}


class FakeSerp:
    usd = 0.01

    def __init__(self, round4=False):
        self.on_search = None
        self.paid = 0
        self.calls = []
        self.round4 = round4
        self.ai_mode = 0

    def ready(self):
        return True

    def search(self, params, fresh=False):
        """Google AI Mode (aivis.ask_google_ai_mode): the pages the answer cites, in round 4 only."""
        if self.on_search:
            self.on_search(params.get("engine", ""), self.usd)
        self.paid += 1
        self.ai_mode += 1
        self.calls.append(params.get("q", ""))
        refs = [{"title": "", "link": u, "index": i} for i, u in enumerate(CITED)] if self.round4 else []
        return {"text_blocks": [{"type": "paragraph", "snippet": "Rival House Buyers buys houses here."}],
                "references": refs}

    def google(self, q, location="", num=10, **kw):
        if self.on_search:
            self.on_search("google", self.usd)        # may raise SearchBudget: nothing is paid
        self.paid += 1
        self.calls.append(q)
        from inbound import links
        kind = next((x["kind"] for x in links.queries(profile()) + links.queries(profile(competitors=RIVALS3))
                     if x["q"] == q), "")
        rows = []
        if self.round4:
            for i, u in enumerate(SEARCH4.get(kind) or []):
                rows.append({"link": u, "title": "", "snippet": "", "position": i + 1})
        if kind in SEARCH:
            rows.append({"link": SEARCH[kind], "title": "", "snippet": "", "position": 1})
        if kind == "resource_page":
            rows.append({"link": "https://friendly.example.org/links", "title": "", "snippet": "", "position": 2})
            rows.append({"link": "https://www.facebook.com/samplelibrary", "title": "", "snippet": "", "position": 3})
        if kind == "list_inclusion":
            rows.append({"link": "https://seo-blog.example.net/write-for-us", "title": "", "snippet": "", "position": 2})
            rows.append({"link": "https://rivalbuyers.example.org/", "title": "", "snippet": "", "position": 3})
        return {"organic_results": rows}


class Web:
    def __init__(self, pages):
        self.pages = dict(pages)
        self.calls = []

    def known(self, url) -> str:
        """The page's key: a site's front page is the same with or without its last slash."""
        for u in (url, url.rstrip("/"), url.rstrip("/") + "/"):
            if u in self.pages:
                return u
        return ""

    def __call__(self, url):
        self.calls.append(url)
        k = self.known(url)
        if k:
            return 200, self.pages[k], url
        return 404, "", url


def fake_ask(system, user):
    ASKED.append((system, user))
    if "Sample Estate Law" in user or "Estate Planning and Probate" in user:
        return 'Your page "Estate Planning and Probate" lists help for families in Knoxville.', 400, 30
    return "What a great list, with 40 amazing links.", 400, 20     # praise and a number the page lacks


# ---------------------------------------------------------------------- Instantly and ZeroBounce
class FakeInstantly:
    made = 0                                  # campaign ids stay unique across fakes, as Instantly's are

    def __init__(self, homeowner_inbox=INBOX, strip=False):
        self.home = {"id": "hc1", "name": "Agency queue email 1", "status": 1, "email_list": [homeowner_inbox]}
        self.stored: dict = {}
        self.leads: list = []
        self.activated: list = []
        self.emails: list = []
        self.blocked: list = []
        self.calls: list = []
        self.strip = strip

    def campaigns(self):
        out = [dict(self.home)]
        for cid, c in self.stored.items():
            out.append({"id": cid, "name": c["name"], "status": c["status"], "email_list": c["email_list"],
                        "timestamp_created": "2026-12-07T16:00:00.000Z"})
        return out

    def create_campaign(self, body):
        FakeInstantly.made += 1
        cid = "lc%d" % FakeInstantly.made
        self.stored[cid] = dict(copy.deepcopy(body), status=0)
        return {"id": cid, "name": body["name"], "status": 0}

    def call(self, method, path, params=None, json=None, **kw):
        self.calls.append((method, path, dict(params or {}), json))
        if path == "/emails":
            since = (params or {}).get("min_timestamp_created") or ""
            cid = (params or {}).get("campaign_id")
            return {"items": [dict(e) for e in self.emails if e["timestamp_created"] >= since
                              and (not cid or e.get("campaign_id") == cid)]}
        if path.startswith("/campaigns/"):
            cid = path.split("/")[2]
            c = self.stored.get(cid)
            if c is None:
                return dict(self.home)
            if method == "PATCH":
                c.update(copy.deepcopy(json or {}))
            got = copy.deepcopy(c)
            if self.strip:
                got["sequences"][0]["steps"][1]["variants"][0]["body"] = "<div>Hi {{first_name}},</div>"
            return got
        raise AssertionError("an Instantly call the fake does not know: %s %s" % (method, path))

    def add_leads(self, leads, campaign_id=None, **kw):
        self.leads.append((campaign_id, copy.deepcopy(leads), dict(kw)))
        return {"leads_uploaded": len(leads)}

    def activate(self, cid):
        self.activated.append(cid)
        self.stored[cid]["status"] = 1
        return {}

    def block(self, values):
        self.blocked += list(values)
        return {}


class FakeZeroBounce:
    def __init__(self, bad=()):
        self.bad = set(bad)
        self.asked: list = []

    def validate_batch(self, emails):
        self.asked += list(emails)
        return [{"address": e, "status": "invalid" if e in self.bad else "valid"} for e in emails]


# ---------------------------------------------------------------------- registration until the lines are merged
def _register():
    from .autopilot import inbound_links as il
    from .autopilot import policy, registry, sweep
    added = [k for k in il.KINDS if k not in registry.EXTRA]
    saved = (policy.KINDS, dict(policy.SPEND_BY_KIND), policy.NO_PRESETS, set(sweep.REPORT_KINDS))
    for k in added:
        registry.EXTRA[k] = il.KINDS[k]
    if added:
        policy.KINDS = policy.KINDS + tuple(added)
        policy.SPEND_BY_KIND.update({k: il.KINDS[k][2] for k in added})
        policy.NO_PRESETS = policy.NO_PRESETS + tuple(k for k in added if not il.KINDS[k][3])
        sweep.REPORT_KINDS.update(k for k in added if il.KINDS[k][4])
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
        block = {"kind": kind, "owner": "seo", "mode": mode, "schedule": ["Mon 05:30"]}
        block.update(blocks.get(kind) or {})
        stages[sid] = block
    pb = {"business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
          "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": []}, "stages": stages}
    return policy.parse(pb, EMPLOYEES)


def _task(i, workflow, inputs=None):
    return {"id": i, "workflow": workflow, "source": "agent:seo",
            "payload": json.dumps({"inputs": inputs or {}, "details": "", "requested_by": "Scout"})}


def channels_setup(problem: str) -> bool:
    from . import channels
    return channels.classify(problem, "linkreplies") == "setup"


def _no_dash(value) -> bool:
    t = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)
    return chr(0x2014) not in t and chr(0x2013) not in t and chr(0x2026) not in t


# ---------------------------------------------------------------------- the run
def run(check, tmp: Path) -> None:
    from . import store
    from .autopilot import inbound_links as il
    from .autopilot import inbound_seo as seo
    from inbound import drafts
    root = Path(tmp) / "inbound_links"
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE)
    env = {k: os.environ.get(k) for k in ENV}
    hooks = (il.INSTANTLY, il.ZEROBOUNCE, il.FETCH, il.PROFILE, il.TZ, seo.SERP, seo.PROFILE, drafts.ASK, il.DFS)
    config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE = root, root / "agents.db", root / "runs", "dry"
    for k in ENV:
        os.environ.pop(k, None)
    os.environ["INBOUND_DATA_DIR"] = str(root / "inbound")
    os.environ["AGENTS_DATA_DIR"] = str(root)
    os.environ["COLD_EMAIL_STATE_DIR"] = str(root / "cold")
    os.environ["COLD_EMAIL_INSTALL"] = "selftest-box"
    os.environ["INBOUND_DRAFTS"] = "on"
    for k in ("INBOUND_LINK_ACCOUNTS", "INBOUND_LINK_SENDER", "COLD_EMAIL_ADDRESS", "COLD_EMAIL_SENDER_FIRST",
              "COLD_EMAIL_SENDER_LAST", "INSTANTLY_API_KEY", "ZEROBOUNCE_API_KEY", "SERPAPI_KEY",
              "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"):
        os.environ[k] = ""
    # The round 3 checks ask in Slack and expect the searches to be paid for: on a dry box that takes
    # INBOUND_SPEND_WHEN_DRY (round 4's rule for a paid workflow); _dry_checks runs without it.
    os.environ["INBOUND_SPEND_WHEN_DRY"] = "1"
    (root / "cold").mkdir(parents=True, exist_ok=True)
    store.init()
    il.cold()[0].claim("selftest-box", root / "cold")
    il.FETCH = Web(PAGES)
    il.TZ = "America/New_York"
    il.DFS = None
    drafts.ASK = fake_ask
    added, saved = _register()
    try:
        _block_checks(check)
        bid = _workflow_checks(check)
        _release_checks(check, bid)
        _stage_checks(check)
        _dry_checks(check)
        _round4_checks(check)
        _sweep_stage_checks(check)
    finally:
        _unregister(added, saved)
        (il.INSTANTLY, il.ZEROBOUNCE, il.FETCH, il.PROFILE, il.TZ, seo.SERP, seo.PROFILE, drafts.ASK, il.DFS) = hooks
        config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE = keep
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------------- the playbook blocks
def _block_checks(check) -> None:
    from .autopilot import inbound_links as il
    pol = playbook("plan")
    st = pol.stage(STAGES["linkwatch"])
    check(il.block_problems(st) == [] and il.settings(st)["max_checks"] == 60,
          "link blocks: the defaults pass and read back")
    from .autopilot import policy
    try:
        playbook("plan", linkwatch={"max_check": 10, "sent_days": 30, "window_days": 20}, linkreplies={"max_campaigns": 12})
        said = ""
    except policy.PolicyError as exc:
        said = str(exc)
    check("did you mean max_checks" in said, "link blocks: a near-miss setting name stops the playbook loading")
    check("window_days must be longer" in said and "max_campaigns must be a whole number" in said,
          "link blocks: a window shorter than the wait and too many campaigns a pass are refused")


# ---------------------------------------------------------------------- the workflows
def _workflow_checks(check) -> int:
    from .autopilot import inbound_links as il
    from .autopilot import inbound_seo as seo
    from .autopilot import ledger
    from .workflows import link_outreach, link_prospects
    from inbound import linkoutreach as lo

    il.PROFILE = seo.PROFILE = profile(business={"site": ""})
    seo.SERP = FakeSerp()
    r = link_prospects.run(_task(901, "link_prospects"))
    check(not r["ok"] and "has not been set up" in r["problem"] and seo.SERP.paid == 0,
          "link_prospects: no site in the profile says what to set up and searches nothing")
    il.PROFILE = seo.PROFILE = profile()

    seo.SERP = FakeSerp()
    r = link_prospects.run(_task(902, "link_prospects", {"max_searches": 5}))
    check(r["ok"] and seo.SERP.paid == 5 and r["searches"] == 5, "link_prospects: max_searches caps the paid searches")

    seo.SERP = FakeSerp()
    il.FETCH = Web(PAGES)
    r = link_prospects.run(_task(903, "link_prospects"))
    text = link_prospects.render(_task(903, "link_prospects"), r)
    files = Path(r["run_dir"]) / "files"
    check(r["ok"] and (files / "link_prospects.csv").is_file() and (files / "link_prospects.md").is_file()
          and il.prospects_file().is_file(), "link_prospects: the CSV, the playbook page and the saved list for outreach")
    check(seo.SERP.paid == len(seo.SERP.calls) <= 30 and r["usd"] == round(seo.SERP.paid * 0.01, 4),
          "link_prospects: every search is counted and priced")
    saved = il.read_prospects()["prospects"]
    by = {p["domain"]: p for p in saved}
    check("friendly.example.org" in r["already"] and by["friendly.example.org"]["excluded"] == "already links",
          "link_prospects: a site that already links to us is said, never pitched")
    check(by["seo-blog.example.net"]["excluded"].startswith("it sells posts"),
          "link_prospects: a site that sells posts with prices is left out")
    check("rivalbuyers.example.org" not in by and "facebook.com" not in by,
          "link_prospects: a competitor's own site and a platform page are dropped before reading")
    check(by["sample-estate-law.example.net"]["asset"]["url"] == GUIDE and by["sample-estate-law.example.net"]["contact"]["email"]
          == "pat@sample-estate-law.example.net", "link_prospects: the estate attorney is offered the inherited house guide")
    check(by["news.example.org"]["asset"] is None and "links.data_stories" in by["news.example.org"]["needs"],
          "link_prospects: a reporter waits for a finding typed with its source, never an invented one")
    check(any(x.startswith("To price") and "knoxchamber.example.org" in x for x in r["lines"]),
          "link_prospects: an association that costs money is listed for the owner to price, never emailed")
    check(any(x.startswith("Would unlock") for x in r["lines"]) and "Link prospects for Knoxville" in text,
          "link_prospects: the page that would unlock waiting prospects is named, and the answer renders")
    led = il.read_ledger()["prospects"]
    check(led["pat@sample-estate-law.example.net"]["status"] == "found" and led["sam@news.example.org"]["status"] == "needs_asset"
          and "sales@seo-blog.example.net" not in led, "link_prospects: the ledger notes who was found and who waits")
    check(all(_no_dash(x) for x in r["lines"]) and _no_dash((files / "link_prospects.md").read_text(encoding="utf-8")),
          "link_prospects: no dash in what it says or writes")
    from inbound import links
    reads = [u for u in il.FETCH.calls if not links.is_robots_url(u)]
    robots = [u for u in il.FETCH.calls if links.is_robots_url(u)]
    check(reads and all(il.FETCH.known(u) for u in reads),
          "link_prospects: only the pages the searches named were read, each once")
    check(len(reads) == len(set(reads)) and robots and len(robots) == len(set(robots)),
          "link_prospects: no page is read twice, and each site's robots.txt is read once before its pages")

    # --- outreach with the sending settings missing: drafts shown, nothing staged
    il.PROFILE = seo.PROFILE = profile(business={"postal_address": ""}, links={"sending_accounts": []})
    ASKED.clear()
    r = link_outreach.run(_task(910, "link_outreach", {"picks": "1-4"}))
    check(r["ok"] and r["batch"] == 0 and r["drafted"] >= 2 and any("postal address" in p for p in r["problems"])
          and any("sending inboxes" in p for p in r["problems"]),
          "link_outreach: no postal address or link inboxes, so nothing stages, and it says which settings")
    check(r["problems"] and all("not been set up" in p and channels_setup(p) for p in r["problems"]),
          "link_outreach: the missing settings read as settings a person makes (the board's setup list)")
    check(r["drafted"] >= 2 and "to read" in r["head"], "link_outreach: the drafts are still written for a person to read")

    # --- outreach ready: a batch for a person to release
    il.PROFILE = seo.PROFILE = profile()
    ASKED.clear()
    r = link_outreach.run(_task(911, "link_outreach"))
    b = ledger.batch(r["batch"]) if r["batch"] else {}
    items = {it["domain"]: it for it in b.get("items") or []}
    check(r["ok"] and b.get("kind") == "link_outreach" and b.get("stage") == il.OUTREACH_STAGE and b.get("status") == "staged",
          "link_outreach: the emails are staged as one link_outreach batch")
    check({"sample-estate-law.example.net", "bestlists.example.net", "neighbors.example.org"} <= set(items)
          and "news.example.org" not in items and "knoxchamber.example.org" not in items,
          "link_outreach: only prospects with a printed address and a live page to offer; never a paid kind")
    check(items["sample-estate-law.example.net"]["first_line_source"] == "model"
          and items["bestlists.example.net"]["first_line_source"] == "template",
          "link_outreach: the model's first line is used when it passes, the template's when it praises or invents")
    check(all(lo.problems(il._email_of(it, profile())) == [] for it in items.values())
          and all(_no_dash(it["body"]) for it in items.values()), "link_outreach: every staged email passes every rule")
    check(all(it["campaign"] == "Links | Knoxville | %s" % it["kind"] for it in items.values()),
          "link_outreach: each email names its kind's campaign")
    led = il.read_ledger()["prospects"]
    check(led["pat@sample-estate-law.example.net"]["status"] == "staged" and int(led["pat@sample-estate-law.example.net"]["batch"]) == r["batch"],
          "link_outreach: the ledger marks each address staged in its batch")
    again = link_outreach.run(_task(912, "link_outreach"))
    check(again["ok"] and again["batch"] == 0 and any("already staged" in k for k in again["held"]),
          "link_outreach: a second ask stages nobody twice")
    return int(r["batch"] or 0)


# ---------------------------------------------------------------------- the release
def _release_checks(check, bid: int) -> None:
    from .autopilot import inbound_links as il
    from .autopilot import ledger
    from inbound import linkoutreach as lo
    if not bid:
        check(False, "link release: there is no staged batch to release")
        return
    n = len(ledger.batch(bid)["items"])
    il.INSTANTLY = FakeInstantly(homeowner_inbox=INBOX)
    il.ZEROBOUNCE = FakeZeroBounce(bad={"news@neighbors.example.org"})
    dry = il.release(bid, commit=False, now=NOW)
    check(dry["dry"] and dry["sent"] == n and any("would refuse" in p for p in dry["problems"])
          and not il.INSTANTLY.stored and not il.INSTANTLY.leads,
          "link release, dry: what it would send, a warning that a link inbox sends a homeowner campaign, nothing written")
    config.MODE = "free"
    r = il.release(bid, commit=True, now=NOW)
    check(r["sent"] == 0 and "live box only" in r["problems"][0] and ledger.batch(bid)["status"] == "staged",
          "link release: a free box never sends link outreach; the batch stays staged")
    config.MODE = "live"
    try:
        r = il.release(bid, commit=True, now=NOW)
        check(r["sent"] == 0 and r["problems"][0].startswith("refused: a link inbox also sends an active homeowner campaign")
              and not il.INSTANTLY.stored and ledger.batch(bid)["status"] == "staged",
              "link release, live: refused while a link inbox also sends a homeowner campaign")
        il.INSTANTLY = FakeInstantly(homeowner_inbox="cold1@sampleoffers.example.com")
        state = Path(os.environ["COLD_EMAIL_STATE_DIR"])
        il.cold()[0].claim("another-box", state)
        r = il.release(bid, commit=True, now=NOW)
        il.cold()[0].claim("selftest-box", state)
        check(r["sent"] == 0 and "only on the install that runs cold email" in r["problems"][0] and not il.INSTANTLY.stored,
              "link release, live: refused on an install that does not run cold email, where its replies would be misread")
        r = il.release(bid, commit=True, now=NOW)
        api = il.INSTANTLY
        sent = n - 1
        check(r["sent"] == sent and r["held"].get("ZeroBounce said invalid") == 1 and r["usd"] == round(n * il.ZB_USD, 4),
              "link release, live: each address verified first, a bad one held back")
        bodies = list(api.stored.values())
        check(bodies and all(c["text_only"] and not c["open_tracking"] and not c["link_tracking"] and c["stop_on_reply"]
                             and c["email_list"] == [INBOX] and len(c["sequences"][0]["steps"]) == 2
                             and c["campaign_schedule"]["schedules"][0]["timezone"] == "America/Detroit" for c in bodies),
              "link release, live: one campaign a kind, text only, no tracking, stop on reply, the link inbox, one follow-up")
        check(len(api.activated) == len(api.stored) and all(c["status"] == 1 for c in api.stored.values()),
              "link release, live: each campaign is turned on only after its copy reads back")
        leads = [(cid, ld[0], kw) for cid, ld, kw in api.leads]
        check(len(leads) == sent and all(kw.get("idempotency_key", "").startswith("links-%d-" % bid)
                                         and set(ld["custom_variables"]) >= set(lo.VARIABLES) for _c, ld, kw in leads),
              "link release, live: one lead each, its custom variables carried, an idempotency key per lead")
        led = il.read_ledger()
        rows = led["prospects"]
        check(rows["pat@sample-estate-law.example.net"]["status"] == "sent" and rows["news@neighbors.example.org"]["status"] == "bounced"
              and set(led["campaigns"]) == set(api.stored), "link release, live: the ledger has each campaign and each address")
        b = ledger.batch(bid)
        check(b["status"] == "sent" and b["result"]["sent"] == sent, "link release, live: the batch is marked sent")
        try:
            il.release(bid, commit=True, now=NOW)
            check(False, "link release: a released batch cannot be released twice")
        except SystemExit:
            check(True, "link release: a released batch cannot be released twice")

        # --- a campaign whose copy does not stick is never turned on
        item = dict(b["items"][0], email="kim@second.example.org", domain="second.example.org", prospect_id="lp_second",
                    page_url="https://second.example.org/help", kind="resource_page",
                    campaign="Links | Knoxville | resource_page")
        e = il._email_of(item, profile())
        if lo.problems(e):
            item = dict(b["items"][0], email="kim@second.example.org", domain="second.example.org", prospect_id="lp_second")
        bid2 = il.stage([item])
        il.INSTANTLY = FakeInstantly(homeowner_inbox="cold1@sampleoffers.example.com", strip=True)
        r = il.release(bid2, commit=True, now=NOW)
        check(r["sent"] == 0 and any("was not activated" in p for p in r["problems"]) and not il.INSTANTLY.activated
              and not il.INSTANTLY.leads and ledger.batch(bid2)["status"] == "staged" and "still staged" in r["next"],
              "link release, live: a campaign whose stored copy lost its words is never activated, no lead added, "
              "and the batch stays staged to release again")
        check(il.read_ledger()["prospects"]["kim@second.example.org"]["status"] == "staged",
              "link release, live: an address that did not go out is not marked sent")
        il.INSTANTLY.strip = False
        r = il.release(bid2, commit=True, now=NOW)
        check(r["sent"] == 1 and ledger.batch(bid2)["status"] == "sent" and len(il.INSTANTLY.activated) == 1,
              "link release, live: released again once the copy sticks, it goes out")

        # --- a campaign a person paused is never turned back on from here
        item3 = dict(item, email="ash@third.example.org", domain="third.example.org", prospect_id="lp_third")
        bid3 = il.stage([item3])
        api3 = il.INSTANTLY
        for c in api3.stored.values():
            c["status"] = 2
        n_act = len(api3.activated)
        r = il.release(bid3, commit=True, now=NOW)
        check(r["sent"] == 1 and len(api3.activated) == n_act and any("paused in Instantly" in p for p in r["problems"]),
              "link release, live: a lead added to a paused campaign waits for a person to resume it")
    finally:
        config.MODE = "dry"
        il.INSTANTLY = FakeInstantly(homeowner_inbox="cold1@sampleoffers.example.com")


# ---------------------------------------------------------------------- the stages
def _stage_checks(check) -> None:
    from . import channels
    from .autopilot import inbound_links as il
    from .autopilot import sweep
    from inbound import linkoutreach as lo

    def go(kind, pol, now=NOW):
        return sweep.run(STAGES[kind], crm=object(), now=now, pol=pol, sources={}, scorer=object())

    led = il.read_ledger()
    cids = sorted(led["campaigns"])
    if not cids:
        check(False, "link stages: no campaign in the ledger to read replies for")
        return
    by_kind = {v["kind"]: k for k, v in led["campaigns"].items()}
    api = il.INSTANTLY
    api.emails = [
        {"id": "r1", "lead": "pat@sample-estate-law.example.net", "campaign_id": by_kind.get("partner", cids[0]),
         "timestamp_created": "2026-12-08T15:00:00.000Z", "body": {"text": "Sure, send it over. I couldn't find it."}},
        {"id": "r2", "lead": "lee@bestlists.example.net", "campaign_id": by_kind.get("list_inclusion", cids[0]),
         "timestamp_created": "2026-12-08T15:30:00.000Z", "body": {"text": "Please remove me from your list."}},
        {"id": "r3", "lead": "lee@bestlists.example.net", "campaign_id": by_kind.get("list_inclusion", cids[0]),
         "timestamp_created": "2026-12-08T15:31:00.000Z", "body": {"text": "Out of office."}, "is_auto_reply": True}]
    plan, live = playbook("plan"), playbook("live")
    before = il.ledger_file().read_bytes()
    out = go("linkreplies", plan, now=NOW + timedelta(days=1))
    check(not out.live and out.found == 2 and out.head.startswith("2 link replies") and il.ledger_file().read_bytes() == before
          and api.blocked == [], "link replies, plan: says what it read and would do, writes nothing, blocks nobody")
    check(len(out.problems) == 1 and "replied: for a person to answer" in out.problems[0]
          and channels.classify(out.problems[0], "linkreplies") == "finding" and "couldn't" not in out.problems[0],
          "link replies: a reply for a person is the team's work on the board, said without the person's own words")
    check(any("couldn't" in x for x in out.lines), "link replies: the person's words are in the lines")
    config.MODE = "free"
    try:
        out = go("linkreplies", live, now=NOW + timedelta(days=1))
        rows = il.read_ledger()["prospects"]
        check(out.live and out.acted == 2 and api.blocked == ["lee@bestlists.example.net"]
              and rows["lee@bestlists.example.net"]["status"] == "unsubscribed" and rows["pat@sample-estate-law.example.net"]["status"] == "interested",
              "link replies, live: the unsubscribe on the block list and the ledger, the yes marked interested")
        again = go("linkreplies", live, now=NOW + timedelta(days=1))
        check(again.found == 0 and api.blocked == ["lee@bestlists.example.net"], "link replies: each reply is read once")
    finally:
        config.MODE = "dry"

    # --- the weekly link check: a page that now links to us is a win, written to the ledger in plan mode too
    il.FETCH = Web(dict(PAGES, **{"https://sample-estate-law.example.net/probate": PAGES["https://sample-estate-law.example.net/probate"]
                                  .replace("</body>", '<a href="%s/guides/inherited-house">Sample Home Buyers guide</a></body>' % SITE)}))
    out = go("linkwatch", plan, now=NOW + timedelta(days=20))
    rows = il.read_ledger()["prospects"]
    wins = [p for p in out.problems if p.startswith("New link won")]
    check(wins and "sample-estate-law.example.net" in wins[0] and rows["pat@sample-estate-law.example.net"]["status"] == "won"
          and rows["pat@sample-estate-law.example.net"]["link_rel"] == "none", "link check: a new link is found and recorded as won")
    check(channels.classify(wins[0], "linkwatch") == "finding" and "http" not in wins[0],
          "link check: a win is the team's news on the board, named by its site only")
    il.FETCH = Web(PAGES)
    out = go("linkwatch", plan, now=NOW + timedelta(days=27))
    rows = il.read_ledger()["prospects"]
    check(any(p.startswith("A won link is gone") for p in out.problems) and rows["pat@sample-estate-law.example.net"]["status"] == "lost",
          "link check: a won link that disappears is said and marked lost")
    check(lo.due_for_check(rows["pat@sample-estate-law.example.net"], NOW + timedelta(days=30)),
          "link check: a lost link is looked at again, so one that comes back is noticed")

    # --- only the install cold email calls home runs either stage
    il.cold()[0].claim("another-box", Path(os.environ["COLD_EMAIL_STATE_DIR"]))
    out = go("linkwatch", plan, now=NOW + timedelta(days=34))
    check(out.tally.get("not this install's job") == 1 and out.head.startswith("Cold email runs on another-box"),
          "link stages: an install that is not cold email's home does nothing and says why")
    il.cold()[0].claim("selftest-box", Path(os.environ["COLD_EMAIL_STATE_DIR"]))
    check(all(_no_dash(x) for x in out.lines + out.problems), "link stages: no dash in what they say")
    check(not re.search(r"\b(dofollow|anchor text)\b", json.dumps(il.read_ledger())),
          "link stages: nothing asks for a followed link or chosen words, anywhere in the record")


# ---------------------------------------------------------------------- round 4: the dry box, the new sources, the stage
def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _seed_cited(day: str) -> None:
    """The AI visibility check's cited pages, kept as inbound/aivis.py summarize() keeps them."""
    from inbound import history
    history.snapshot("aivis", day, {"answers": 8, "named": 2, "cited_pages": [
        {"url": u, "count": len(CITED) - i, "prompts": ["Who buys inherited houses in Knoxville, TN?"],
         "avatars": ["inherited"], "engines": ["Google AI Mode"]} for i, u in enumerate(CITED)]})


def _dry_checks(check) -> None:
    """A dry box without INBOUND_SPEND_WHEN_DRY: an ask pays for no search and no DataForSEO call."""
    from .autopilot import inbound_links as il
    from .autopilot import inbound_seo as seo
    from .workflows import link_prospects

    os.environ.pop("INBOUND_SPEND_WHEN_DRY", None)
    config.MODE = "dry"
    il.PROFILE = seo.PROFILE = profile(competitors=RIVALS3)
    seo.SERP = FakeSerp(round4=True)
    il.DFS = dfs = FakeDFS()
    il.FETCH = Web(dict(PAGES, **PAGES4))
    r = link_prospects.run(_task(950, "link_prospects"))
    check(r.get("ok") and str(r.get("head", "")).startswith("Nothing to read without spending.") and seo.SERP.paid == 0
          and dfs.calls == [] and r.get("usd") == 0 and il.FETCH.calls == [],
          "dry box: with nothing cached and no AI check yet, an ask pays for nothing, reads nothing, and says so")
    check(r.get("lines") and "would run 30 searches (about $0.30) and 5 DataForSEO calls (about $0.14)" in r["lines"][0],
          "dry box: it says what the sweep would search and spend on a box that may spend")

    _seed_cited(_today())
    seo.SERP = FakeSerp(round4=True)
    il.FETCH = Web(dict(PAGES, **PAGES4))
    r = link_prospects.run(_task(951, "link_prospects"))
    saved = {x["domain"]: x for x in il.read_prospects()["prospects"]}
    pg = saved.get("probateguide.example.org") or {}
    check(r.get("ok") and seo.SERP.paid == 0 and dfs.calls == [] and r.get("usd") == 0 and pg,
          "dry box: the pages the AI check cited are read for free; still no search and no DataForSEO call")
    check(pg.get("authority") is None and pg.get("spam_score") is None and int(pg.get("score") or 0) > 0
          and "authority" not in str(pg.get("why") or ""),
          "without DataForSEO a prospect's authority is no data, and it is still scored on the free hints")
    csv_text = (Path(r["run_dir"]) / "files" / "link_prospects.csv").read_text(encoding="utf-8")
    lines = r.get("lines") or []
    check("no data" in csv_text and any(x.startswith("Authority and spam score: no data") for x in lines),
          "without DataForSEO the CSV and the answer say no data, never a made-up number")
    check(any("does not spend on an ask (dry)" in x for x in lines)
          and any(x.startswith("The links the rivals share were not read") for x in lines),
          "dry box: the answer says the searches and the rivals' links wait for a box that may spend")


def _round4_checks(check) -> None:
    """The sweep's new sources on a box that may spend (INBOUND_SPEND_WHEN_DRY): the links the rivals share through
    a fake DataForSEO, local sponsor pages, contributor sites, the pages AI answers cite; then link_outreach."""
    from inbound import history, links, nap
    from inbound import linkoutreach as lo
    from .autopilot import inbound_links as il
    from .autopilot import inbound_seo as seo
    from .autopilot import ledger
    from .workflows import link_outreach, link_prospects

    os.environ["INBOUND_SPEND_WHEN_DRY"] = "1"
    p = profile(competitors=RIVALS3)
    il.PROFILE = seo.PROFILE = p
    _seed_cited(_today())
    seo.SERP = FakeSerp(round4=True)
    il.DFS = dfs = FakeDFS()
    il.FETCH = Web(dict(PAGES, **PAGES4))
    r = link_prospects.run(_task(960, "link_prospects"))
    if not r.get("ok"):
        check(False, "round 4 sweep: link_prospects did not run (%s)" % r.get("problem"))
        return
    md = (Path(r["run_dir"]) / "files" / "link_prospects.md").read_text(encoding="utf-8")
    saved = il.read_prospects()["prospects"]
    by = {x["domain"]: x for x in saved}
    lines = r.get("lines") or []
    reads = [u for u in il.FETCH.calls if not links.is_robots_url(u)]
    robots = [u for u in il.FETCH.calls if links.is_robots_url(u)]

    paths = [c["path"] for c in dfs.calls]
    check(paths.count("backlinks/domain_intersection/live") == 3 and len(paths) == 5 and r.get("dfs_calls") == 5
          and dfs.spent <= 0.5, "rivals' links: one domain intersection a rival pair, then one bulk rank and one bulk "
                                "spam score call, inside the $0.50 cap")
    check(seo.SERP.paid == 30 and r.get("searches") == 30 and abs(r["usd"] - (seo.SERP.paid * 0.01 + dfs.spent)) < 0.0002,
          "the sweep counts and prices every search and every DataForSEO call")
    kl = by.get("kidsleague.example.org") or {}
    check(kl.get("source") == "rivals" and kl.get("kind") == "community" and not kl.get("excluded")
          and len(kl.get("rivals") or []) == 3 and str((kl.get("evidence") or {}).get("page", "")).endswith("/sponsors")
          and str(kl.get("donate_page") or "").endswith("/donate"),
          "rivals' links: a youth league thanking all three rivals is a local sponsor page, with the page that carries "
          "their links as the evidence")
    bl = by.get("buyerlist.example.net") or {}
    check(bl.get("kind") == "list_inclusion" and not bl.get("excluded")
          and (bl.get("contact") or {}).get("email") == "morgan@buyerlist.example.net"
          and (bl.get("asset") or {}).get("url") == SITE,
          "rivals' links: a buyers list naming two rivals is a list to ask to join, with its editor and our site")
    check(str((by.get("sponsoredposts.example.net") or {}).get("excluded") or "").startswith("a paid placement"),
          "rivals' links: a site that sells posts is skipped as a paid placement, with its reason")
    check(any(x.startswith("Links the rivals share: 3 sites that link to two or more of them and not to us, 2 to work")
              for x in lines), "rivals' links: the answer counts the shared sites and the ones to work")
    left = {"linkseller.example.com": "spam score 45 (over 30)", "spammy.example.xyz": "a spammy domain ending (.xyz)",
            "onerival.example.net": "links to only one rival",
            "nofollowhub.example.org": "90% of its links are nofollow (over 70%)",
            "rivalbuyers.example.org": "a rival's own site", "knoxpod.example.com": "spam score 55 (over 30)"}
    check(all("- %s: %s" % (d, why) in md for d, why in left.items()) and not any(d in by for d in left),
          "left out with the reason: spam scores over 30 (DataForSEO's and the intersection's), a spammy ending, one "
          "rival only, mostly nofollow, a rival's own site")
    check(not any(nap.domain(u) in left for u in il.FETCH.calls), "a site left out by its numbers is never read")
    check(any(x.startswith("Directories two rivals use") and "yelp.com" in x for x in lines) and "yelp.com" not in by,
          "rivals' links: a directory two rivals use goes to the citation audit, never an email")
    se = by.get("sample-estate-law.example.net") or {}
    check(se.get("authority") == 40 and "authority 40 of 100" in str(se.get("why") or "")
          and (kl.get("parts") or {}).get("authority") == 0,
          "authority is DataForSEO's rank, said as N of 100; a sponsor page is never scored on it")

    fb = by.get("knoxfoodbank.example.org") or {}
    parts = fb.get("parts") or {}
    check(fb.get("kind") == "community" and not fb.get("excluded") and str(fb.get("donate_page") or "").endswith("/donate")
          and str(fb.get("supporters_page") or "").endswith("/sponsors") and parts.get("local") == 25
          and parts.get("authority") == 0 and parts.get("outbound") == 0
          and fb.get("score") == parts.get("local", 0) + parts.get("topic", 0) + parts.get("kind", 0),
          "local sponsor pages: a food bank with a donate page and a public sponsors page is kept, scored by nearness "
          "and fit only")
    check((by.get("seniorcenter.example.org") or {}).get("excluded") == "no public page listing its business supporters",
          "local sponsor pages: a group with a donate page and no public list of its supporters is left out")
    spons = [x for x in lines if x.startswith("Local sponsor pages, the owner's call")]
    check(spons and "knoxfoodbank.example.org" in spons[0] and "kidsleague.example.org" in spons[0] and r.get("sponsors") == 2,
          "local sponsor pages: listed for the owner to price, never emailed")

    contrib = [x for x in saved if x.get("kind") == "contributor"]
    kept = sorted(x["domain"] for x in contrib if not x.get("excluded"))
    waits = [x for x in contrib if str(x.get("excluded") or "").startswith("waits for next month: 2 contributor sites")]
    month = json.loads(history.kv_get("links:contributors:%s" % datetime.now(timezone.utc).strftime("%Y-%m"), "[]"))
    check(len(kept) == 2 and len(waits) == 1 and sorted(month) == kept and sorted(r.get("contributors") or []) == kept,
          "contributor sites: two new a month (the playbook's contributor_per_month), the third waits for next month")
    check("sells posts" in str((by.get("paidblog.example.net") or {}).get("excluded") or ""),
          "contributor sites: one that prices its posts is left out")

    pg = by.get("probateguide.example.org") or {}
    check(pg.get("kind") == "ai_citation" and pg.get("source") == "ai answers" and pg.get("route") == "pitch_addition"
          and not pg.get("excluded") and (pg.get("asset") or {}).get("url") == GUIDE and pg.get("question"),
          "pages AI answers cite: a guide the answers lean on is a prospect, with its seller question and a guide to offer")
    old = str((by.get("oldnews.example.org") or {}).get("excluded") or "")
    top = str((by.get("toplist.example.net") or {}).get("excluded") or "")
    us = by.get("namesus.example.org") or {}
    check(old.startswith("stale: the newest date on the page is 2019-06-05") and top.startswith(
          "a list that ranks its own author first") and not us.get("excluded") and us.get("kind") == "unlinked_mention"
          and us.get("route") == "ask_for_link" and "Sample Home Buyers" in str(us.get("on_it") or ""),
          "pages AI answers cite: a stale page and a list ranking its own author first are left out; a page that "
          "names us without a link is asked for the link")
    check((by.get("blockedsite.example.org") or {}).get("excluded")
          == "the site's robots.txt asks automated readers to stay off this page"
          and "https://blockedsite.example.org/help" not in il.FETCH.calls
          and "https://blockedsite.example.org/robots.txt" in il.FETCH.calls,
          "robots.txt: a site that asks automated readers to stay off is never read past its robots.txt")
    check(any(x.startswith("Pages AI answers cite: 7 from the check of") and "1 already name us" in x for x in lines)
          and any(x.startswith("Directories AI answers cite") and "yelp.com" in x for x in lines),
          "pages AI answers cite: the answer counts them and hands the directories to the citation audit")
    check(r.get("pages") == len(reads) <= 60 and len(reads) == len(set(reads)) and len(robots) == len(set(robots)),
          "every page is read once and counted, each robots.txt once a site, inside max_pages")
    check(all(_no_dash(x) for x in lines) and _no_dash(md), "round 4 sweep: no dash in what it says or writes")

    # --- link_outreach on the new kinds
    picks = ["probateguide.example.org", "buyerlist.example.net"] + kept
    ASKED.clear()
    r2 = link_outreach.run(_task(961, "link_outreach", {"picks": ", ".join(picks)}))
    b = ledger.batch(r2["batch"]) if r2.get("batch") else {}
    items = {it["domain"]: it for it in b.get("items") or []}
    check(r2.get("ok") and set(items) == set(picks),
          "link_outreach: the page AI answers cite, the list and the two contributor sites are staged")
    ai = items.get("probateguide.example.org") or {}
    check(ai.get("kind") == "ai_citation" and ai.get("route") == "pitch_addition"
          and ai.get("campaign") == "Links | Knoxville | ai_citation"
          and "who buys inherited houses in Knoxville, TN" in str(ai.get("body") or ""),
          "link_outreach: a page AI answers cite gets its route's copy, naming the seller question it answers")
    cs = [items[d] for d in kept if d in items]
    check(len(cs) == 2 and all(it["kind"] == "contributor" and it.get("idea") and it["idea"][:40] in it["body"]
                               and not lo.LINK_ASK_RX.search(it["body"] + " " + it["followup"])
                               and not lo.ANCHOR_RX.search(it["body"] + " " + it["followup"]) for it in cs),
          "link_outreach: a contributor pitch offers one article idea and asks for no link and no chosen words")
    check(all(lo.problems(il._email_of(it, p)) == [] and _no_dash(it["body"]) and _no_dash(it["followup"])
              for it in items.values()),
          "link_outreach: every round 4 email passes every rule, rebuilt the way the release rebuilds it")

    # --- a third contributor pitch in the same month is held at the cap
    wait_dom = waits[0]["domain"] if waits else ""
    data = il.read_prospects()
    third = next((x for x in data["prospects"] if x.get("domain") == wait_dom), None) if wait_dom else None
    if third is not None:
        third["excluded"] = ""
        third["asset"] = {"url": GUIDE, "title": "What to do with an inherited house in Knox County", "kind": "guide"}
        il.write_prospects(data)
    r3 = link_outreach.run(_task(962, "link_outreach", {"picks": (third or {}).get("domain") or "none.example.org"}))
    check(r3.get("ok") and not r3.get("batch")
          and any(k.startswith("past this month's 2 contributor pitches") for k in r3.get("held") or {}),
          "link_outreach: a third contributor pitch in one month is held (the playbook's contributor_per_month)")


def _sweep_stage_checks(check) -> None:
    """The linkprospects stage: plan mode makes no searcher and no DataForSEO client; a live run pays inside the
    stage's own budget and books both vendors in the autopilot ledger."""
    from . import channels
    from .autopilot import inbound_links as il
    from .autopilot import inbound_seo as seo
    from .autopilot import ledger, sweep

    def go(pol, now=NOW):
        return sweep.run(STAGES["linkprospects"], crm=object(), now=now, pol=pol, sources={}, scorer=object())

    il.PROFILE = seo.PROFILE = profile(competitors=RIVALS3)
    seo.SERP = FakeSerp(round4=True)
    il.DFS = dfs = FakeDFS()
    il.FETCH = Web(dict(PAGES, **PAGES4))
    out = go(playbook("plan"))
    check(not out.live and out.head.startswith(
          "Would look for link prospects: 30 searches (about $0.30), up to 60 pages read (free), and 5 DataForSEO "
          "calls (about $0.14, cap $0.50)") and abs(out.would_usd - 0.438) < 0.001,
          "link prospect stage, plan: says the searches, the reads and the DataForSEO calls it would pay for")
    check(seo.SERP.on_search is None and seo.SERP.paid == 0 and dfs.calls == [] and il.FETCH.calls == [],
          "link prospect stage, plan: no searcher is made, no DataForSEO call, no page read")
    check(any(x.startswith("Rivals from the profile's competitors: Rival House Buyers, Quick Cash Homes, Hometown Offers")
              for x in out.lines)
          and any(x.startswith("Pages AI answers cite: 7 from the AI visibility check of") for x in out.lines),
          "link prospect stage, plan: names the rivals and the AI check its cited pages come from")

    config.MODE = "live"
    try:
        out = go(playbook("live"))
    finally:
        config.MODE = "dry"
    paid = seo.SERP.paid * 0.01 + dfs.spent
    check(out.live and out.head.startswith("Link prospects for Knoxville") and seo.SERP.paid == 30 and len(dfs.calls) == 5
          and abs(out.usd - paid) < 0.001,
          "link prospect stage, live: the sweep runs, and its cost is what the searches and DataForSEO billed")
    d = ledger.day(NOW, "America/New_York")
    check(abs(ledger.spent(d, STAGES["linkprospects"]) - paid) < 0.001,
          "link prospect stage, live: both vendors' spend is in the autopilot ledger, so the day caps see it")
    sp = [x for x in out.problems if "local sponsor page" in x]
    check(sp and all(channels.classify(x, "linkprospects") == "finding" for x in sp),
          "link prospect stage: the sponsor pages to price are the team's work on the board, never a breakage")
    check(all(_no_dash(x) for x in [out.head] + out.lines + out.problems), "link prospect stage: no dash in what it says")

    # Live 2026-12-08: one page's malformed link ("http://[site:url-brief]/...") raised inside the reader and ended a
    # paid sweep with nothing booked. One page that trips the reader is set aside; the sweep finishes and pays.
    from inbound import links as links_mod
    real = links_mod.find_rival_link
    tripped = {"n": 0}

    def trips_once(html, base, rivals):
        if not tripped["n"]:
            tripped["n"] += 1
            raise ValueError("'site:url-brief' does not appear to be an IPv4 or IPv6 address")
        return real(html, base, rivals)

    seo.SERP = FakeSerp(round4=True)
    il.DFS = FakeDFS()
    il.FETCH = Web(dict(PAGES, **PAGES4))
    links_mod.find_rival_link = trips_once
    real_sweep, got = il.sweep, {}

    def kept(*a, **k):
        got.update(real_sweep(*a, **k))
        return got
    il.sweep = kept
    config.MODE = "live"
    try:
        out = go(playbook("live"), now=NOW + timedelta(days=1))
    finally:
        config.MODE = "dry"
        links_mod.find_rival_link, il.sweep = real, real_sweep
    check(tripped["n"] == 1 and out.live and out.head.startswith("Link prospects for Knoxville")
          and got.get("page_errors") == 1 and got.get("searches") == 30
          and any(x.startswith("1 page could not be read and was set aside") for x in got.get("notes") or []),
          "link prospect stage: a page the reader trips on is set aside and the paid sweep still finishes")
    check(links_mod._join("https://example.org/a", "http://[site:url-brief]/b") == ""
          and links_mod.outbound('<a href="http://[site:url-brief]/b">x</a><a href="https://other.example/">y</a>',
                                 "https://example.org/a") == 1,
          "links: an address Python cannot read is skipped, never raised")
