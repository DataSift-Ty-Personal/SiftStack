"""Scout's scheduled work, local SEO (the inbound team, 2026-12-04): the map rank grid, the review watch,
review asks after a closing, Business Profile posts, the site's health, listings across the web and
Search Console. Seven stage kinds, every one shipped in plan mode, the release of the three batch kinds
they stage, and the helpers Scout's Slack workflows share (agents/workflows/rank_grid.py and the rest).

    kind         stage id (team/autopilot.yaml)    what one run does
    rankgrid     inbound_rank_grid                 the profile's main keywords scanned on a grid of map points
    reviewwatch  inbound_review_watch              new reviews read, a reply drafted for each, staged
    reviewasks   inbound_review_asks               each seller whose deal closed asked once, reminded once
    gbpposts     inbound_gbp_posts                 one Business Profile update drafted, staged
    sitehealth   inbound_site_health               the website crawled and set beside last week's crawl
    citations    inbound_citations                 the directories that matter checked for name, phone, website
    gscreport    inbound_search_console            the week in Search Console

Rules that cut across them:
  * Nothing public and nothing to a homeowner leaves this module. A post, a reply and a review ask are
    staged as a batch (gbp_post, review_reply, review_request) and a named person releases it (release()
    at the end), on a box allowed to act (agents/release.py). A released review ask is handed to that
    person to send: this build has no texting integration.
  * Plan mode spends nothing. A paid kind (the grid, a review read through SerpApi, the citation searches,
    model drafts) says what it would search and draft and what that costs. The free reads (the site crawl,
    PageSpeed, Search Console, the Business Profile API) run in plan mode too: they write nothing anywhere
    but the inbound team's own history (inbound/history.py), which is knowledge, not work done. A plan run
    never marks a review seen or a seller asked, so the first live run still finds them.
  * Money: SerpApi searches go through inbound.spendcap (the inbound team's own day caps, apart from the
    brain's) and each stage's own budget (ctx.budget). Every paid step a live run takes is written to the
    ledger, so the stage's daily_usd and the autopilot's cap see it; model drafts book the inbound cap too.
  * The profile (inbound/profile.py) may be missing a piece. Each kind names the piece and what it blocks,
    worded so the boards file it under "waiting on a setting" rather than as breakage.
  * What the playbook research settled (output/inbound_research/local_seo_playbook, sections 1, 3, 11):
    reviews are replied to inside two business days and a 1 to 3 star review is drafted inside one; every
    seller who closed is asked, after funding, once, with one reminder 5 to 7 days later and never again,
    at a steady pace; a text ask needs the seller's texting permission on the record (a number in the CRM
    is not consent), otherwise the ask goes by email; posts are weekly updates with a button, never a
    phone, email, handle, price or foreclosure promise in the text; there is no "Real estate investor" or
    "Home buyer" category, so a category is only ever suggested from what the map-pack leaders really use.
    Business Profile Q&A ended in November 2025: nothing here reads it.
  * Round 4 (2026-12-07): the site check also names each money page's kind with its first fix
    (inbound/onpage.py), the orphan pages and the three internal links worth adding first (inbound/linkgraph.py),
    and keeps the crawl (save_crawl, last_crawl) for the six-month page checks (inbound_pagechecks.py). The
    Search Console week turns each split search into a decision (gsc.cannibal_decisions): a sure one says what
    to do, an unsure one goes to a person. The weekly post takes a published article's own post first
    (history drafts of kind "post_ready"), then Remy's topics.
"""
from __future__ import annotations

import csv
import difflib
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from .. import config, store
from . import activity, budget, kpi, lanes, ledger
from .stages import MAX_LINES, Ctx, Summary, addr, tag_titles

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import (citations, compliance, drafts, gbp, geo, gsc, history, nap, onpage, pagespeed,  # noqa: E402
                     profile as prof, rankgrid, reviews, schema_ld, siteaudit, spendcap, textrules, ytmeta)
from inbound import serp as serp_mod  # noqa: E402
from inbound.serp import SearchBudget, SearchError, SerpApi, local_results  # noqa: E402

# Stand-ins the selftest sets. None means the real thing, built from the environment.
SERP = None          # a serp.SerpApi
GOOGLE = None        # a googleapi.Google (Search Console and, unless gbp.CLIENT is set, the Business Profile)
HTTP = None          # a requests.Session for the site crawl and PageSpeed
PROFILE = None       # the business profile (inbound.profile.load() otherwise)
CRAWL_DELAY = None   # seconds between crawled pages, overriding the stage's delay_s (the selftest sets 0)

# The registry lines this module hands back (agents/autopilot/registry.py EXTRA): module, run function,
# spend class, needs a preset, always reports. The selftest registers them itself until they are merged.
KINDS = {
    "rankgrid": ("inbound_seo", "run_rankgrid", "paid", False, True),
    "reviewwatch": ("inbound_seo", "run_reviewwatch", "paid", False, False),
    "reviewasks": ("inbound_seo", "run_reviewasks", "outreach", False, False),
    "gbpposts": ("inbound_seo", "run_gbpposts", "paid", False, False),
    "sitehealth": ("inbound_seo", "run_sitehealth", "free", False, True),
    "citations": ("inbound_seo", "run_citations", "paid", False, True),
    "gscreport": ("inbound_seo", "run_gscreport", "free", False, True),
}
STAGE_IDS = {"rankgrid": "inbound_rank_grid", "reviewwatch": "inbound_review_watch",
             "reviewasks": "inbound_review_asks", "gbpposts": "inbound_gbp_posts",
             "sitehealth": "inbound_site_health", "citations": "inbound_citations",
             "gscreport": "inbound_search_console"}
REVIEW_STAGE = STAGE_IDS["reviewwatch"]       # the stage a reply batch is stamped with, whoever drafted it
BATCH_KINDS = ("gbp_post", "review_reply", "review_request")
DEFAULT_KEYWORDS = ["we buy houses", "sell my house fast", "cash home buyers"]
MODEL_EST = 0.01           # what one draft may cost, checked against the inbound day cap before it is asked

# ---------------------------------------------------------------------- settings
DEFAULTS = {
    "rankgrid": {"keywords": [], "size": 7, "spacing_mi": 1.0, "zoom": 0, "max_searches": 150, "depth": 20},
    "reviewwatch": {"source": "auto", "max_drafts": 10, "backlog": True, "low_stars": 3, "reply_days": 2,
                    "searches": 2, "sender": ""},
    "reviewasks": {"closed_statuses": ["closed"], "lookback_days": 14, "reminder": True, "reminder_after_days": 5,
                   "reminder_by_days": 7, "max_per_run": 3, "text_consent_tags": ["Text Consent"],
                   "text_consent_fields": ["Text Consent", "Texting Consent"], "email": True, "sender": "",
                   "sync": True, "sync_calls": 60},
    "gbpposts": {"posts_per_run": 1, "topics": [], "url": "", "pages": {}, "action_type": "LEARN_MORE",
                 "story_consent_tags": ["Story Consent"], "story_consent_fields": ["Story Consent"],
                 "closed_statuses": ["closed"], "story_days": 60, "sync": True, "sync_calls": 60},
    "sitehealth": {"site": "", "max_pages": 60, "delay_s": 0.6, "pagespeed": True},
    "citations": {"max_searches": 20, "phone_search": True},
    "gscreport": {"days": 28, "top": 5},
}
# Keys the engine reads on every stage (policy.py); never a typo of one of ours.
GENERIC = {"daily_usd", "max_records", "lane", "gate_allow", "fast_lane", "slack", "covers", "read_fields"}
INTS = {"size": (3, 15), "max_searches": (1, 2000), "depth": (1, 40), "max_drafts": (1, 50), "low_stars": (1, 4),
        "reply_days": (1, 10), "searches": (1, 10), "lookback_days": (1, 60), "reminder_after_days": (1, 30),
        "reminder_by_days": (1, 60), "max_per_run": (1, 50), "sync_calls": (1, 2000), "posts_per_run": (1, 2),
        "story_days": (1, 365), "max_pages": (1, 1000), "days": (7, 480), "top": (1, 25)}
FLOATS = {"spacing_mi": (0.1, 10.0), "delay_s": (0.0, 10.0)}
BOOLS = {"backlog", "reminder", "email", "sync", "pagespeed", "phone_search"}
LISTS = {"keywords", "closed_statuses", "text_consent_tags", "text_consent_fields", "topics", "story_consent_tags",
         "story_consent_fields"}
CHOICES = {"source": ("auto", "gbp", "serpapi"), "action_type": gbp.ACTIONS}


def settings(st, kind: str = "") -> dict:
    """The kind's defaults with the block's own settings laid over them. st may be None (a workflow run
    before the stage is in the playbook): the defaults then stand."""
    kind = kind or str(getattr(st, "kind", "") or "")
    out = json.loads(json.dumps(DEFAULTS.get(kind) or {}))
    for k in list(out):
        v = st.get(k) if st is not None and hasattr(st, "get") else None
        if v is not None:
            out[k] = v
    return out


def block_problems(st) -> list[str]:
    """What is wrong with a block, in the playbook checker's words. A near-miss typo fails (a mistyped
    max_searches must not quietly become 150); a key nobody near-misses is left to the engine."""
    kind = str(getattr(st, "kind", "") or "")
    if kind not in DEFAULTS:
        return []
    sid = getattr(st, "id", "") or "this stage"
    out: list[str] = []

    def say(text: str) -> None:
        out.append("stage %s: %s" % (sid, text))

    known = set(DEFAULTS[kind])
    params = dict(getattr(st, "params", {}) or {})
    for k in params:
        if k in known or k in GENERIC:
            continue
        near = difflib.get_close_matches(k, sorted(known | GENERIC), n=1, cutoff=0.8)
        if near:
            say("%r is not a setting; did you mean %s?" % (k, near[0]))
    for k, v in params.items():
        if k not in known or v is None:
            continue
        if k in INTS:
            lo, hi = INTS[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                say("%s must be a whole number from %d to %d" % (k, lo, hi))
        elif k in FLOATS:
            lo, hi = FLOATS[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= float(v) <= hi:
                say("%s must be a number from %s to %s" % (k, lo, hi))
        elif k in BOOLS:
            if not isinstance(v, bool):
                say("%s must be true or false" % k)
        elif k in LISTS:
            if not isinstance(v, list) or any(not str(x or "").strip() for x in v):
                say("%s must be a list of words or titles" % k)
        elif k in CHOICES:
            if str(v) not in CHOICES[k]:
                say("%s must be one of %s" % (k, ", ".join(CHOICES[k])))
        elif k in ("url", "site", "sender") and not isinstance(v, str):
            say("%s must be text" % k)
    if kind == "rankgrid":
        size = params.get("size")
        if isinstance(size, int) and not isinstance(size, bool) and size % 2 == 0:
            say("size must be odd, so the grid has a center point")
        z = params.get("zoom")
        if z is not None and (isinstance(z, bool) or not isinstance(z, int) or not (z == 0 or 8 <= z <= 18)):
            say("zoom must be 0 (worked out from the spacing) or a whole number from 8 to 18")
    if kind == "reviewasks":
        a, b = params.get("reminder_after_days", 5), params.get("reminder_by_days", 7)
        if isinstance(a, int) and isinstance(b, int) and not isinstance(a, bool) and not isinstance(b, bool) and b < a:
            say("reminder_by_days must not come before reminder_after_days")
    if kind == "gbpposts":
        topics = params.get("topics")
        if isinstance(topics, list):
            bad = [str(t) for t in topics if str(t) not in POST_TOPICS]
            if bad:
                say("topics has %s (topics are %s)" % (bad, ", ".join(POST_TOPICS)))
        pages = params.get("pages")
        if pages is not None and (not isinstance(pages, dict) or any(str(k) not in POST_TOPICS for k in pages)):
            say("pages maps a topic to the page its button opens (topics are %s)" % ", ".join(POST_TOPICS))
        url = params.get("url")
        if url and not str(url).startswith(("http://", "https://", "/")):
            say("url must be a full web address or a path on the site")
    return out


# ---------------------------------------------------------------------- the profile and the clients
def load_profile() -> dict:
    return PROFILE if PROFILE is not None else prof.load()


def profile_gap(p: dict, need=()) -> str:
    """'' when the profile can carry the job; else one sentence that says what to set up and what it
    blocks, worded as a setting a person has to make."""
    b = (p or {}).get("business") or {}
    if not b.get("name"):
        return ("the inbound business profile has not been set up: copy team/inbound_profile.example.json to "
                "config/inbound_profile.json (on the box, INBOUND_PROFILE_JSON or /data/inbound/profile.json) and fill it in")
    if prof.is_example(p):
        return ("the inbound profile has not been set up for a real business: it is still the invented example, so "
                "nothing may run on it")
    for piece, blocks in prof.doctor(p):
        if piece in need:
            return "%s has not been set up in the inbound profile (it blocks %s)" % (piece, blocks)
    return ""


def stage_block(stage_id: str):
    """The playbook's block for a stage, so a Slack ask uses the same settings as the scheduled run."""
    try:
        from . import policy as policy_mod
        pol = policy_mod.load()
        return pol.stages.get(stage_id) if pol is not None else None
    except Exception:  # noqa: BLE001  (a playbook that does not load leaves the defaults)
        return None


def usd_per_search() -> float:
    if SERP is not None and getattr(SERP, "usd", None):
        return float(SERP.usd)
    try:
        return float(os.environ.get("SERPAPI_USD") or serp_mod.USD_PER_SEARCH)
    except ValueError:
        return serp_mod.USD_PER_SEARCH


def serp_client(label: str, max_searches: int | None = None):
    """(a SerpApi client whose every paid search the inbound caps count first, that callback). The
    callback's count says how many searches this run paid for."""
    cb = spendcap.searcher(label, max_searches)
    if SERP is not None:
        SERP.on_search = cb
        return SERP, cb
    return SerpApi(cache_dir=history.files_dir("serp_cache"), on_search=cb), cb


def searches_cost(serp, cb) -> tuple[int, float]:
    n = int((getattr(cb, "count", None) or {}).get("n", 0))
    return n, round(n * float(getattr(serp, "usd", None) or usd_per_search()), 4)


def google():
    if GOOGLE is not None:
        return GOOGLE
    return gbp.client()


def http():
    if HTTP is not None:
        return HTTP
    import requests
    return requests.Session()


def spot(p: dict) -> tuple[float, float] | None:
    """Where the business stands on the map: its own pin, else the service area's center."""
    b = (p or {}).get("business") or {}
    c = ((p or {}).get("service_area") or {}).get("center") or {}
    lat = b.get("lat") if b.get("lat") is not None else c.get("lat")
    lng = b.get("lng") if b.get("lng") is not None else c.get("lng")
    try:
        return float(lat), float(lng)
    except (TypeError, ValueError):
        return None


def business_name(p: dict) -> str:
    return str(((p or {}).get("business") or {}).get("name") or "").strip()


def sender_of(p: dict, st: dict | None = None) -> str:
    v = (p or {}).get("voice") or {}
    b = (p or {}).get("business") or {}
    return str((st or {}).get("sender") or v.get("sender_first_name") or b.get("owner_first_name") or "").strip()


def main_keywords(p: dict, n: int = 3) -> list[str]:
    core = [str(k).strip() for k in (((p or {}).get("keywords") or {}).get("core") or []) if str(k).strip()]
    return (core or DEFAULT_KEYWORDS)[:n]


def main_city(p: dict) -> str:
    b = (p or {}).get("business") or {}
    a = (p or {}).get("service_area") or {}
    return str(((b.get("address") or {}).get("city")) or next(iter(a.get("cities") or []), "") or "").strip()


def area_phrase(p: dict) -> str:
    """The service area as a post says it: "Knox and Blount counties", "Knox County", "Knoxville"."""
    a = (p or {}).get("service_area") or {}
    bare = []
    for c in a.get("counties") or []:
        c = str(c or "").strip()
        if c:
            bare.append(c[:-7].strip() if c.lower().endswith(" county") else c)
    if len(bare) == 1:
        return "%s County" % bare[0]
    if bare:
        return "%s and %s counties" % (", ".join(bare[:-1]), bare[-1])
    cities = [str(c).strip() for c in a.get("cities") or [] if str(c or "").strip()]
    return cities[0] if cities else "our area"


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:60] or "x"


def local_day(now: datetime, tz: str = "America/New_York") -> str:
    return now.astimezone(ZoneInfo(tz)).date().isoformat()


def _when(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00")) if v else None
    except ValueError:
        return None
    if d is not None and d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def _short(when) -> str:
    d = _when(when) if not isinstance(when, datetime) else when
    return "%s %d" % (d.strftime("%b"), d.day) if d else ""


# ---------------------------------------------------------------------- files
def run_folder(name: str, task: dict | None) -> Path:
    """RUNS_DIR/<workflow>-<task id>, holding the files/ folder the brain serves by a signed link."""
    tid = int((task or {}).get("id") or 0)
    d = Path(config.RUNS_DIR) / ("%s-%s" % (name, tid or "cli")) / "files"
    d.mkdir(parents=True, exist_ok=True)
    return d.parent


def stage_files(ctx: Ctx) -> Path:
    d = Path(config.RUNS_DIR) / ("%s-%s" % (ctx.stage.id, ctx.task_id or "cli")) / "files"
    d.mkdir(parents=True, exist_ok=True)
    ctx.out.run_dir = str(d.parent)
    return d


def link(task_id, path: Path) -> str:
    if task_id:
        from .. import slack
        u = slack.file_url(int(task_id), path.name)
        if u:
            return u
    return str(path)


def write_csv(path: Path, rows: list[dict], fields: list[str] | None = None) -> Path:
    fields = fields or (list(rows[0]) if rows else ["empty"])
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("; ".join(map(str, v)) if isinstance(v, (list, tuple)) else v) for k, v in r.items()})
    return path


def write_json(path: Path, data) -> Path:
    path.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    return path


def book_task(task: dict | None, usd: float, what: str) -> None:
    """A workflow's spend in the brain's ledger (spend_report reads it). The inbound caps were booked
    already: searches by spendcap.searcher, model drafts in _draft."""
    if usd and usd > 0 and task and task.get("id"):
        store.add_spend(int(task["id"]), float(usd), what)


def _ledger(ctx: Ctx, what: str, usd: float, detail: dict | None = None) -> None:
    """A paid step a live stage took, in the ledger, so the stage's and the autopilot's day caps see it."""
    if usd and usd > 0 and ctx.live:
        ledger.event(ctx.run_id, ctx.stage.id, "", what, detail or {}, usd=usd, now=ctx.now, tz=ctx.policy.tz)


def files_line(task: dict, result: dict) -> str:
    from .. import slack
    shown = []
    for n in result.get("files") or []:
        u = slack.file_url(int(task.get("id") or 0), n) if task.get("id") else ""
        shown.append(("%s: %s" % (n, u)) if u else n)
    return ("Files: " + "; ".join(shown)) if shown else ""


def render_result(task: dict, result: dict, title: str) -> str:
    """A workflow's answer in Slack: the head, the lines, what went wrong, the files."""
    if not result.get("ok"):
        return "%s did not run: %s" % (title, result.get("problem") or "no reason given")
    out = [result.get("head") or title]
    out += [str(x) for x in (result.get("lines") or [])][:14]
    out += [":small_orange_diamond: %s" % p for p in (result.get("problems") or [])[:3]]
    fl = files_line(task, result)
    if fl:
        out.append(fl)
    return "\n".join(out)


# ---------------------------------------------------------------------- drafts
def _draft(system: str, user: str, channel: str, fallback: str, *, allow_model: bool = True, extra=None,
           facts=None, max_tokens: int = 900) -> dict:
    """One draft held to the channel's rules: the model when it may run (a live run, a key, the inbound
    day cap not spent), else the template. Model spend is booked to the inbound cap here."""
    if allow_model and drafts.enabled() and spendcap.may_spend(MODEL_EST):
        d = drafts.draft(system, user, channel, facts=facts, extra=extra, fallback=fallback, max_tokens=max_tokens)
        if d.get("usd"):
            spendcap.book(float(d["usd"]))
        return d
    if not allow_model:
        why = "a plan run writes from the template; a live run asks the model"
    elif not spendcap.may_spend(MODEL_EST):
        why = "the inbound team's dollars for today are spent"
    else:
        why = "drafting is off or there is no model key"
    return {"text": fallback, "source": "template", "usd": 0.0, "why": why,
            "findings": [str(f) for f in compliance.check(fallback, channel, facts=facts, extra=extra)]}


def _reviewer(author) -> str:
    """The reviewer's name as a reply may greet it, or '' for an anonymous or unreadable one."""
    a = " ".join(str(author or "").split())
    first = a.split(" ")[0] if a else ""
    if not first or len(re.sub(r"[^A-Za-z]", "", first)) < 2 or any(ch.isdigit() for ch in first) \
            or a.lower() in ("a google user", "google user", "anonymous"):
        return ""
    return a


def tidy_reply(text: str) -> str:
    """The engine's safe template with no name to greet reads "Thank you, there."; say it plainly."""
    t = (text or "").replace("Thank you, there.", "Thank you.").replace("feedback, there.", "feedback.")
    if t.startswith("there, "):
        t = t[7:8].upper() + t[8:]
    return t


def reply_draft(review: dict, name: str, sender: str, *, allow_model: bool = True) -> dict:
    """A reply for one review: drafted, then held to compliance (review_reply) and the review rules in
    inbound/reviews.py. A model draft that breaks a review rule is replaced by the safe template."""
    rv = dict(review, author=_reviewer(review.get("author")))
    fallback = tidy_reply(reviews.template_reply(rv, sender))
    system, user = reviews.reply_prompt(rv, name, sender)
    d = _draft(system, user, "review_reply", fallback, allow_model=allow_model, max_tokens=600)
    extra = reviews.check_reply(d.get("text") or "", rv)
    if extra and d.get("source") == "model":
        d = {"text": fallback, "source": "template", "usd": d.get("usd", 0.0),
             "why": "the model's draft broke a review reply rule (%s)" % extra[0],
             "findings": [str(f) for f in compliance.check(fallback, "review_reply")]}
        extra = reviews.check_reply(fallback, rv)
    d["problems"] = list(extra) + [str(f) for f in compliance.blocking(compliance.check(d.get("text") or "", "review_reply"))]
    return d


def _first_word(name) -> str:
    a = _reviewer(name)
    return a.split(" ")[0] if a else ""


# ---------------------------------------------------------------------- the map
def categories_of(row: dict) -> list[str]:
    """A place's Google categories from a SerpApi row: `type` (a string on a search row, a list on a place
    answer) and `types`, in order, once each."""
    out: list[str] = []
    t = row.get("type")
    for v in ([t] if isinstance(t, str) else list(t or [])) + list(row.get("types") or []):
        v = str(v or "").strip()
        if v and v.lower() not in {x.lower() for x in out}:
            out.append(v)
    return out


# Real Google categories a home buying company is checked against (the playbook's list, checked against
# Google's US picker on 2026-11-12), and the ones that carry a legal risk.
DEFAULT_PRIMARY = "Property investment company"
RISKY = {"foreclosure service": "it implies foreclosure rescue services, which state foreclosure-rescue laws regulate "
                                "(Tennessee: Tenn. Code 47-18-5401 et seq.)",
         "real estate agency": "it needs a real estate firm license", "real estate agent": "it needs a real estate license"}
NOT_CATEGORIES = ("Real estate investor", "Home buyer", "Property buyer", "We buy houses", "Real estate investing service")


# The most literal true categories for a company that buys houses, most literal first (the playbook's order).
TRUTHFUL = (DEFAULT_PRIMARY, "Real estate consultant")
CONSULTANT_NOTE = "Real estate consultant fits only if the business truly advises sellers on their options"


def category_advice(ours: list[str], leaders: list[list[str]]) -> dict:
    """What the map-pack leaders use and what to do about ours. The suggestion is the most literal true
    category among those the leaders really carry (Property investment company, then Real estate consultant,
    then any other that carries no legal risk); with no leaders to read, Property investment company. Never
    a made-up category, and never a risky one."""
    counts: Counter = Counter()
    for cats in leaders:
        for c in dict.fromkeys(str(x) for x in cats if x):
            counts[c] += 1
    n = len(leaders)
    seen = [c for c, _ in counts.most_common()]
    lows = {s.lower(): s for s in seen}
    suggest = next((lows[t.lower()] for t in TRUTHFUL if t.lower() in lows), "") or \
        next((c for c in seen if c.lower() not in RISKY), "") or DEFAULT_PRIMARY
    primary = ours[0] if ours else ""
    lines = []
    if counts:
        lines.append("The map-pack leaders use: %s." % ", ".join("%s (%d of %d)" % (c, k, n) for c, k in counts.most_common(5)))
    risky = [(c, RISKY[c.lower()]) for c in ours if c.lower() in RISKY]
    for c, why in risky:
        lines.append("The profile carries %s: %s. Changing it is the owner's decision, one change at a time." % (c, why))
    if not primary:
        lines.append("The primary category is not readable here; check it on the profile.")
    elif primary.lower() == suggest.lower() or (primary.lower() in lows and primary.lower() not in RISKY):
        lines.append("The primary category, %s, is one the leaders use%s." % (
            primary, "; it fits only if the business truly advises sellers on their options"
            if primary.lower() == "real estate consultant" else ""))
    elif suggest.lower() == "real estate consultant":
        lines.append("The leaders use Real estate consultant, which fits only if the business truly advises sellers on their "
                     "options; otherwise %s is the most literal true category. The owner decides; change one thing, then "
                     "watch the grid for 3 to 4 weeks." % DEFAULT_PRIMARY)
    else:
        lines.append("Consider %s as the primary category if it is true for the business (it should finish the sentence "
                     "'this business is a ...'); %s. The owner decides; change one thing, then watch the grid for 3 to 4 "
                     "weeks." % (suggest, CONSULTANT_NOTE))
    lines.append("There is no %s category; never pick a category for its keywords." % ", ".join(NOT_CATEGORIES[:3]))
    return {"leaders": counts.most_common(8), "ours": ours, "risky": risky, "suggest": suggest, "lines": lines}


def map_pack(serp, keywords: list[str], lat: float, lng: float, zoom: int, target, depth: int = 10) -> dict:
    """The map results for each keyword as a searcher at the business's spot sees them, and every place
    seen, best first. One search a keyword; a refused search stops the rest (never guessed)."""
    per, stopped = [], ""
    places: dict[str, dict] = {}
    for kw in keywords:
        if stopped:
            per.append({"keyword": kw, "rows": [], "skipped": True, "us": None})
            continue
        try:
            ans = serp.maps(kw, lat, lng, zoom=zoom)
        except SearchBudget as exc:
            stopped = str(exc)[:160]
            per.append({"keyword": kw, "rows": [], "skipped": True, "us": None})
            continue
        except SearchError as exc:
            per.append({"keyword": kw, "rows": [], "error": str(exc)[:160], "us": None})
            continue
        rows = local_results(ans)[:depth]
        us, _ = rankgrid.find_rank(rows, target)
        out_rows = []
        for i, r in enumerate(rows):
            rank = int(r.get("position") or i + 1)
            d = {"rank": rank, "name": str(r.get("title") or ""), "categories": categories_of(r), "rating": r.get("rating"),
                 "reviews": r.get("reviews"), "website": nap.domain(r.get("website") or ""),
                 "place_id": str(r.get("place_id") or ""), "is_us": bool(us and rank == us)}
            out_rows.append(d)
            key = d["place_id"] or nap.name_key(d["name"])
            agg = places.setdefault(key, dict(d, keywords=0, top3=0, best=rank))
            agg["keywords"] += 1
            agg["top3"] += 1 if rank <= 3 else 0
            agg["best"] = min(agg["best"], rank)
            agg["is_us"] = agg["is_us"] or d["is_us"]
        per.append({"keyword": kw, "rows": out_rows, "us": us})
    everyone = sorted(places.values(), key=lambda d: (-d["top3"], d["best"], -(d.get("reviews") or 0)))
    return {"keywords": per, "leaders": [d for d in everyone if not d["is_us"]],
            "us": next((d for d in everyone if d["is_us"]), None), "stopped": stopped}


def pack_leaders(pack: dict | None, n: int = 3) -> list[dict]:
    """The places that really hold the map pack (in the top three for at least one search), best first;
    the first n others when none did."""
    everyone = (pack or {}).get("leaders") or []
    held = [l for l in everyone if l.get("top3")]
    return (held or everyone)[:n]


def sentence(text: str) -> str:
    t = str(text or "").strip()
    return (t[:1].upper() + t[1:]).rstrip(".") + "." if t else ""


def pack_line(entry: dict, top: int = 3) -> str:
    rows = entry.get("rows") or []
    if entry.get("skipped"):
        return "'%s': not searched (the run's searches ran out)" % entry["keyword"]
    if entry.get("error"):
        return "'%s': the search did not answer (%s)" % (entry["keyword"], entry["error"][:80])
    if not rows:
        return "'%s': no places on the map here" % entry["keyword"]
    bits = []
    for r in rows[:top]:
        cat = (r["categories"] or [""])[0]
        rev = (", %s from %s reviews" % (r["rating"], r["reviews"])) if r.get("reviews") else ""
        bits.append("%d %s%s%s" % (r["rank"], r["name"], (" (%s%s)" % (cat, rev)) if (cat or rev) else "",
                                  " [us]" if r["is_us"] else ""))
    us = entry.get("us")
    tail = ("; we rank %d" % us) if us and us > top else ("" if us else "; we are not in the first %d" % len(rows))
    return "'%s': %s%s" % (entry["keyword"], ", ".join(bits), tail)


# ---------------------------------------------------------------------- reviews
def read_reviews(p: dict, *, allow_search: bool, label: str, max_searches: int = 2, max_pages: int = 2,
                 source: str = "auto") -> dict:
    """The business's reviews: the Business Profile API when it is connected (free), else SerpApi's public
    reviews by the place id (a search a page, only when allow_search). Returns {"via": "gbp"|"serpapi"|"",
    "rows", "count", "average", "notes", "searches", "usd", "error", "place"}; via "" with no error means a
    plan run that would search."""
    notes: list[str] = []
    base = {"via": "", "rows": [], "count": 0, "average": None, "notes": notes, "searches": 0, "usd": 0.0, "error": "",
            "place": ""}
    g = google()
    acct, loc = gbp.ids(p)
    ok, why = gbp.ready(p, g)
    if source in ("auto", "gbp") and ok:
        res = gbp.reviews(acct, loc, google=g, max_pages=max(1, max_pages))
        if res["ok"]:
            rows = reviews.from_gbp(res["reviews"])
            return dict(base, via="gbp", rows=_unique(rows), count=int(res.get("total") or len(rows)),
                        average=res.get("average"), place=loc, notes=notes + ([res["note"]] if res.get("note") else []))
        notes.append("the Business Profile API did not answer (%s), so the public listing was read" % res["reason"])
        if source == "gbp":
            return dict(base, error="the Business Profile API did not answer: %s" % res["reason"])
    elif source == "gbp":
        return dict(base, error=why)
    pid = str(((p or {}).get("business") or {}).get("place_id") or "").strip()
    if not pid:
        return dict(base, error="business.place_id has not been set up in the inbound profile and the Business Profile "
                                "API is not connected, so no reviews can be read")
    if not allow_search:
        notes.append("would read the public reviews with %d SerpApi search%s" % (min(max_pages, max_searches),
                                                                                "" if min(max_pages, max_searches) == 1 else "es"))
        return dict(base, place=pid)
    serp, cb = serp_client(label, max_searches)
    if not serp.ready():
        return dict(base, error="the SerpApi key has not been set up (SERPAPI_KEY), so the public reviews were not read")
    rows, info, token, err = [], {}, "", ""
    for _ in range(max(1, min(max_pages, max_searches))):
        try:
            ans = serp.reviews(place_id=pid, next_page_token=token)
        except SearchBudget as exc:
            err = str(exc)[:160]
            break
        except SearchError as exc:
            err = str(exc)[:160]
            break
        rows += reviews.from_serpapi(ans)
        info = info or ans.get("place_info") or {}
        token = str((ans.get("serpapi_pagination") or {}).get("next_page_token") or "")
        if not token:
            break
    n, usd = searches_cost(serp, cb)
    if err and not rows:
        return dict(base, error="the public reviews could not be read (%s)" % err, searches=n, usd=usd, place=pid)
    if err:
        notes.append("stopped reading reviews early (%s)" % err)
    rows = _unique(rows)
    return dict(base, via="serpapi", rows=rows, count=int(info.get("reviews") or len(rows)), average=info.get("rating"),
                searches=n, usd=usd, place=pid, notes=notes)


def _unique(rows: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in rows:
        if r.get("id") and r["id"] not in seen:
            seen.add(r["id"])
            out.append(r)
    return out


def staged_reply(review_id: str) -> int:
    v = history.kv_get("seo:reply_staged:%s" % review_id, "")
    try:
        return int(v or 0)
    except ValueError:
        return 0


def reply_item(r: dict, d: dict, via: str, place: str) -> dict:
    """One staged reply. Only a short excerpt of the review rides along (Google's API policy keeps review
    content no longer than 30 days; the excerpt is for the person who releases it)."""
    return {"review_id": r["id"], "name": r.get("name") or "", "rating": int(r.get("rating") or 0),
            "author_first": _first_word(r.get("author")), "at": str(r.get("at") or "")[:10],
            "excerpt": str(r.get("text") or "")[:280], "reply": d.get("text") or "", "source": d.get("source") or "",
            "findings": [str(x) for x in (d.get("findings") or [])][:4], "via": via, "place": place}


def stage_replies(stage_id: str, items: list[dict]) -> int:
    """Stage drafted replies as one review_reply batch, remembered by review so nothing drafts it twice."""
    bid = ledger.batch_create(stage_id, "review_reply", items, 0.0)
    for it in items:
        history.kv_set("seo:reply_staged:%s" % it["review_id"], str(bid))
        try:
            history.set_review_draft(it["review_id"], it["reply"])
        except Exception:  # noqa: BLE001  (a review the watch has not seen yet has no row to hold the draft)
            pass
    return bid


def business_days_since(when: datetime | None, now: datetime) -> int:
    if when is None:
        return 0
    n, d = 0, when.date()
    end = now.date()
    while d < end:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def stats_line(stats: dict, count: int, average) -> str:
    avg = average if average is not None else stats.get("average")
    bits = ["average %s from %d reviews" % (("%.1f" % float(avg)) if avg is not None else "unknown", count)]
    if stats.get("per_month") is not None:
        bits.append("%.1f a month over 90 days" % float(stats["per_month"]))
    if stats.get("count"):
        bits.append("%.0f%% replied" % float(stats.get("replied_share") or 0))
    if stats.get("last_review"):
        bits.append("last %s" % _short(stats["last_review"]))
    return "Google: " + ", ".join(bits) + "."


# ---------------------------------------------------------------------- review asks
REMINDER_TEXTS = [
    "Hi {first}, a quick follow-up from {sender}. If you have a moment, an honest Google review helps other homeowners "
    "here decide: {link} Thanks either way.",
    "{first}, just following up on my last note. If you have a minute, a short, honest review of how the sale went "
    "would help other families here: {link} Thank you.",
]
_ENTITY = re.compile(r"\b(llc|inc|corp|company|trust|estate|bank|church|properties|holdings|investments?|group|partners)\b", re.I)
_YES = re.compile(r"^(y|yes|true|1|signed|granted|given|on file|ok)$", re.I)
_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})")


def first_name(owner: dict) -> str:
    """The seller's first name as an ask may greet it: never a company, an initial or all capitals."""
    o = owner or {}
    raw = str(o.get("first_name") or "").strip()
    if (o.get("company") and not raw) or not raw or _ENTITY.search("%s %s" % (raw, o.get("last_name") or "")):
        return ""
    word = re.sub(r"[^A-Za-z'-]", "", raw.split()[0])
    if len(word.replace("'", "").replace("-", "")) < 2:
        return ""
    return word.title() if word.isupper() or word.islower() else word


def emails_of(owner: dict) -> list[str]:
    out = []
    for x in (owner or {}).get("emails") or []:
        v = x.get("email") if isinstance(x, dict) else x
        if isinstance(v, str) and "@" in v:
            v = v.strip().lower()
            if v not in out:
                out.append(v)
    return out


def seller_email(owner: dict) -> str:
    """An email on the record whose name part carries the seller's own name. A skip-traced address with no
    name in it may belong to a stranger, so it is never used (the cold email program's rule)."""
    toks = [t for t in re.findall(r"[a-z]+", ("%s %s" % ((owner or {}).get("first_name") or "",
                                                       (owner or {}).get("last_name") or "")).lower()) if len(t) >= 3]
    for e in emails_of(owner):
        local = e.split("@")[0]
        if any(t in local for t in toks):
            return e
    return ""


def has_consent(rec: dict, custom: dict | None, tags, fields) -> bool:
    """Does the record carry the seller's permission: a tag, or a custom field that reads yes or a date."""
    have = {t.strip().lower() for t in tag_titles(rec)}
    if have & {str(t).strip().lower() for t in tags or []}:
        return True
    want = {str(f).strip().lower() for f in fields or []}
    for label, value in (custom or {}).items():
        if str(label).strip().lower() in want:
            v = str(value or "").strip()
            if _YES.match(v) or _DATE.match(v):
                return True
    return False


def best_number(numbers: list[dict]) -> str:
    """A number a person marked correct first, then the best tier."""
    order = {"Dial First": 0, "Dial Second": 1}
    ranked = sorted(numbers or [], key=lambda n: (0 if n.get("status") == "CORRECT" else 1, order.get(n.get("tier"), 2)))
    return ranked[0]["number"] if ranked else ""


def email_subject(business: str) -> str:
    for s in ("Thank you from %s" % business if business else "", "Thank you"):
        if s and not compliance.blocking(compliance.check(s, "email_subject")):
            return s
    return "Thank you"


def ask_text(first: str, sender: str, link: str, business: str, medium: str, step: str, key: str) -> tuple[str, str, list[str]]:
    """(the message, the email subject or '', every reason it must not ship). The same seller always gets
    the same wording, chosen by a hash, so a re-run writes the same text."""
    pick = int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16)
    who = sender or business or "us"
    if step == "reminder":
        pool = REMINDER_TEXTS if first else REMINDER_TEXTS[:1]
        text = pool[pick % len(pool)].replace("{first}", first or "there").replace("{sender}", who).replace("{link}", link)
        text = text.replace("Hi there,", "Hi,")
    else:
        text = reviews.request_text(first, who, link, pick % (len(reviews.REQUEST_TEXTS) if first else 2))
    subject = ""
    if medium == "sms":
        text = text.rstrip() + " Reply stop to opt out."
    else:
        text = text.rstrip() + "\n\nThank you,\n" + "\n".join(x for x in (sender, business) if x)
        subject = email_subject(business)
    text = textrules.clean(text)
    problems = [str(f) for f in compliance.blocking(compliance.check(text, "review_request", extra={"medium": medium}))]
    problems += reviews.check_request(text)
    if subject:
        problems += [str(f) for f in compliance.blocking(compliance.check(subject, "email_subject"))]
    return text, subject, problems


def staged_sellers(stage_id: str) -> set:
    """The sellers already holding an ask in a staged (unreleased) batch of this stage."""
    out = set()
    for b in ledger.batches(status="staged", stage=stage_id):
        if b.get("kind") != "review_request":
            continue
        for it in (ledger.batch(b["id"]) or {}).get("items") or []:
            if it.get("seller_key"):
                out.add(it["seller_key"])
    return out


def ask_state(key: str) -> dict:
    try:
        v = json.loads(history.kv_get("seo:ask:%s" % key, "") or "{}")
    except ValueError:
        v = {}
    return v if isinstance(v, dict) else {}


def _step(state: dict, closed_at: datetime, now: datetime, st: dict) -> tuple[str, str]:
    """("first" | "reminder" | "", why not). One ask after the closing, one reminder in its window, never again."""
    if not state.get("first"):
        if now - closed_at > timedelta(days=int(st["lookback_days"])):
            return "", "closed more than %d days ago with no ask yet (ask by hand if it is right)" % int(st["lookback_days"])
        return "first", ""
    if state.get("reminder") or not st["reminder"]:
        return "", ""
    first = _when(state["first"])
    age = (now - first).days if first else 0
    if age < int(st["reminder_after_days"]):
        return "", ""
    if age > int(st["reminder_by_days"]):
        return "", "the reminder window (%d to %d days after the first ask) passed" % (
            int(st["reminder_after_days"]), int(st["reminder_by_days"]))
    return "reminder", ""


def closed_set(st: dict) -> set:
    """The statuses a closed deal may read: the stage's closed statuses, and sold, which the sold guard sets
    later on a house we bought."""
    return {str(s).strip().lower() for s in st.get("closed_statuses") or ["closed"]} | {"sold"}


def _custom(crm, record_uuid: str) -> dict:
    try:
        custom = crm.custom_fields(record_uuid) or {}
    except budget.BudgetExhausted:
        raise
    except Exception:  # noqa: BLE001  (no fields read means no permission found, which holds a text back)
        return {}
    ledger.set_fact(record_uuid, "custom_fields", custom)
    return custom


def plan_ask(ctx: Ctx, rec: dict, st: dict, link: str, sender: str, business: str, step: str, key: str,
             closed_at: datetime, first_at: str = "") -> tuple[dict | None, str]:
    """(the ask, '') or (None, why not). The gate runs with the record's status set aside: the closing is
    what makes the seller someone to ask, and every other rule still holds (Do Not Market, a litigator, an
    opt-out or the DNC list, a death, mail only for a text, do not mail for an email)."""
    judged = dict(rec, status=None)
    owner = rec.get("owner") or {}
    custom = _custom(ctx.crm, rec["uuid"])
    consent = has_consent(rec, custom, st["text_consent_tags"], st["text_consent_fields"])
    text_v = ctx.verdict(judged, "text", lane="lead") if consent else None
    if text_v is not None and text_v.ok and text_v.numbers:
        medium, to = "sms", best_number(text_v.numbers)
    else:
        mail = seller_email(owner) if st["email"] else ""
        if not mail:
            if text_v is not None and not text_v.ok:
                return None, "held back: %s" % text_v.reason()
            return None, ("no texting permission on the record" if not consent else "no mobile a text may use") + \
                (" and no email that carries the seller's name" if st["email"] else "")
        ev = ctx.verdict(judged, "email", lane="lead")
        if not ev.ok:
            return None, "held back: %s" % ev.reason()
        medium, to = "email", mail
    first = first_name(owner)
    text, subject, problems = ask_text(first, sender, link, business, medium, step, key)
    if problems:
        return None, "the ask failed its copy check (%s)" % problems[0]
    item = {"record_uuid": rec["uuid"], "owner_uuid": str(owner.get("uuid") or ""), "seller_key": key, "step": step,
            "medium": medium, "to": to, "first_name": first, "subject": subject, "text": text,
            "closed_at": closed_at.isoformat(timespec="seconds"), "street": addr(rec)}
    if step == "reminder":
        item["first_asked_at"] = first_at
        fa = _when(first_at)
        if fa:
            item["send_by"] = (fa + timedelta(days=int(st["reminder_by_days"]))).isoformat(timespec="seconds")
    return item, ""


# ---------------------------------------------------------------------- posts
# topic -> (what a person reads, the brief the model writes from, the template). Every template passes the
# gbp_post rules with no model at all (a test checks each one): no phone, link, price, list word or promise.
POST_TOPICS = {
    "as_is": ("Selling as-is",
              "what selling a house as-is to a local buyer means: nothing to repair, clean or stage first",
              "Thinking about selling a house that needs work? We buy houses across {area} as they are, so there is "
              "nothing to repair, clean or stage first. We walk through the house with you, explain how we got to our "
              "number, and you pick the closing date."),
    "offer_math": ("How an offer is worked out",
                   "how a local cash buyer works out an offer: recent sales nearby, the repairs, and the costs to buy and resell",
                   "How do we decide what to offer on a house in {area}? We look at what similar homes nearby sold for, "
                   "what the repairs would cost, and our own costs to buy and resell. Then we show you the math line by "
                   "line, so you can compare it with listing."),
    "closing": ("What happens at closing",
                "what happens at closing when a homeowner sells to a local buyer, step by step",
                "What happens at closing when you sell to a local buyer? A title company or your attorney handles the "
                "paperwork, checks the title and pays off any loan on the house. You sign, and the money from the sale "
                "goes to you."),
    "tenants": ("Selling a rental with tenants",
                "selling a rental house in the area with the tenants still living in it",
                "Own a rental in {area} with tenants in it? We can buy it with the lease in place, so nobody has to move "
                "out before the sale. We talk it through with you first and plan the walk through around the tenants."),
    "compare": ("Cash sale or listing",
                "an honest comparison of selling to a cash buyer and listing with an agent, and when each one fits",
                "Selling to a cash buyer is not right for every house. If yours is in good shape and you have time, "
                "listing with an agent may bring more. We are glad to walk through both paths with you so you can choose "
                "what fits your plans."),
    "timeline": ("You pick the date",
                 "how the seller chooses the closing date when selling to a local buyer",
                 "When you sell to us, you choose the closing date. Some homeowners want to close in a few weeks, others "
                 "need a couple of months to move. We set the date around your plans, not ours."),
    "local": ("Local people",
              "who the homeowner deals with at a small local home buying company",
              "We are a local company buying houses across {area}. When you call, you talk with the people who will walk "
              "the house with you and sign the contract, not a call center."),
}
STORY = ("A house we just bought",
         "a thank you for a recent purchase in a named town, with nothing about the seller, the house or the price",
         "We just bought a house in {city}, and we are grateful to the seller for working with us. If you are thinking "
         "about selling in {area}, we would be glad to talk through your options.")
BUTTON_NAME = {"LEARN_MORE": "Learn more", "CALL": "Call", "BOOK": "Book", "SIGN_UP": "Sign up", "ORDER": "Order",
               "SHOP": "Shop"}
BUTTON_LINE = {"LEARN_MORE": "Tap Learn more for the details.", "CALL": "Tap Call to talk it through.",
               "BOOK": "Tap Book to set up a time.", "SIGN_UP": "Tap Sign up to hear from us."}
POST_GUIDE = """Write one Google Business Profile update for a local company that buys houses directly from
homeowners. One idea, 50 to 110 words, plain and warm, written to a homeowner in {area}. No phone number, email,
web address or social handle in the text: the post has a {button} button, and the last sentence points to it.
No prices, dollar figures or percentages, no promise of speed or of a highest offer, and nothing about
foreclosure, probate, an inherited house, divorce, liens, back taxes, eviction, death or anyone's hard situation.
Never say what the reader is going through. Return the post text only."""


def post_url(p: dict, st: dict, topic: str) -> str:
    """The page a post's button opens, tagged so a lead from it is credited to the profile."""
    site = str(((p or {}).get("business") or {}).get("site") or "").rstrip("/")
    base = str((st.get("pages") or {}).get(topic) or st.get("url") or site or "")
    if base.startswith("/"):
        base = site + base if site else ""
    if base and not urlparse(base).path:
        base += "/"
    return ytmeta.utm(base, source="gbp", medium="organic", campaign="gbp_post", content=topic) if base else ""


# Remy's weekly content plan saves Business Profile post topics (history drafts of kind "post_topic",
# inbound/content.py POSTS). Each maps to the template here that says the closest thing, which is the
# fallback when the model is off; Remy's topic and angle are the brief the model drafts from.
PLAN_TEMPLATE = {"post_process": "closing", "post_cash_offer": "offer_math", "post_closing_costs": "closing",
                 "post_timeline": "timeline", "post_as_is": "as_is", "post_tenants": "tenants", "post_move": "timeline",
                 "post_belongings": "as_is", "post_scams": "local", "post_compare": "compare",
                 "post_walkthrough": "as_is", "post_area": "local"}


STALE_BACKUP_DAYS = 14    # a backup topic this many days past its week is never posted (round 4)


def _days_past(week, today: date) -> int:
    """Days from a saved week's start (YYYY-MM-DD) to today; -1 when it cannot be read (never skipped)."""
    try:
        return (today - date.fromisoformat(str(week)[:10])).days
    except (TypeError, ValueError):
        return -1


def planned_topics(n: int, today: date | None = None) -> list[dict]:
    """Up to n post topics Remy's content plan saved and no post has used yet, oldest first. A backup topic
    (saved for a week whose own post was to be the published article) more than STALE_BACKUP_DAYS past its
    week is left out, so a stale one never posts weeks later."""
    if n <= 0:
        return []
    day = today or datetime.now(timezone.utc).date()
    rows = sorted(history.drafts("post_topic", status="draft", limit=50), key=lambda r: r["id"])
    out = []
    for r in rows:
        b = r.get("body") or {}
        if b.get("post_id") not in PLAN_TEMPLATE:
            continue
        if b.get("backup") and _days_past(b.get("week"), day) > STALE_BACKUP_DAYS:
            continue
        out.append(r)
    return out[:n]


def plan_post(row: dict, p: dict, st: dict, *, allow_model: bool) -> dict:
    """A post drafted from one of Remy's planned topics: his topic and angle brief the model, the closest
    template is the fallback, and the button follows his call to action."""
    b = row.get("body") or {}
    place = str(b.get("place") or main_city(p) or area_phrase(p))
    brief = "%s: %s" % (str(b.get("topic") or row.get("subject") or "").replace("{place}", place), b.get("angle") or "")
    cta = str(b.get("cta") or "").upper()
    own = dict(st, action_type=cta) if cta in ("CALL", "LEARN_MORE") else st
    post = post_draft(PLAN_TEMPLATE[b["post_id"]], p, own, allow_model=allow_model, brief=brief)
    post.update({"planned_topic": int(row["id"]), "plan_post_id": b["post_id"],
                 "title": str(b.get("topic") or post["title"]).replace("{place}", place)})
    return post


def post_draft(topic: str, p: dict, st: dict, *, allow_model: bool, city: str = "", brief: str = "") -> dict:
    """One post: the button, the page it opens, and the text drafted and held to the gbp_post rules. A
    brief given (Remy's planned topic and angle) replaces the topic's own brief for the model."""
    title, own_brief, template = STORY if topic == "story" else POST_TOPICS[topic]
    brief = brief or own_brief
    area = area_phrase(p)
    action = str(st.get("action_type") or "LEARN_MORE").upper()
    url = post_url(p, st, topic) if action != "CALL" else ""
    notes = []
    if action != "CALL" and not url:
        action, notes = "CALL", ["business.site has not been set up in the inbound profile, so the post's button calls instead"]
    line = BUTTON_LINE.get(action, "")
    fallback = (template.format(area=area, city=city or main_city(p) or area) + (" " + line if line else "")).strip()
    system = POST_GUIDE.format(area=area, button=BUTTON_NAME.get(action, "Learn more"))
    user = "Business: %s\nTopic: %s\nArea: %s%s" % (business_name(p), brief, area,
                                                   ("\nThe house we just bought is in %s; say nothing else about it." % city)
                                                   if city else "")
    d = _draft(system, user, "gbp_post", fallback, allow_model=allow_model, extra={"has_cta_button": True}, max_tokens=700)
    body, problems = gbp.post_body(d.get("text") or "", action_type=action, url=url, topic_type="STANDARD")
    return {"topic": topic, "title": title, "summary": d.get("text") or "", "action_type": action, "url": url,
            "topic_type": "STANDARD", "source": d.get("source") or "", "usd": float(d.get("usd") or 0.0),
            "findings": [str(x) for x in (d.get("findings") or [])][:4], "problems": problems, "notes": notes,
            "city": city}


def ready_posts(n: int) -> list[dict]:
    """Up to n Business Profile posts a published article left waiting (COMMON_R4 contract 6: videoblog saves
    one as a history draft of kind "post_ready" when the post is marked published), oldest first."""
    if n <= 0:
        return []
    return sorted(history.drafts("post_ready", status="draft", limit=50), key=lambda r: r["id"])[:n]


def ready_post(row: dict, p: dict, st: dict) -> dict:
    """A published article's own post, held to the gbp_post rules here again, its button opening the article
    (tagged for the profile unless it already carries tags). Shaped like post_draft's, so it stages the same."""
    b = row.get("body") or {}
    text = re.sub(r"\s+", " ", str(b.get("text") or "")).strip()
    url = str(b.get("url") or row.get("subject") or "").strip()
    if url and "utm_" not in url:
        url = ytmeta.utm(url, source="gbp", medium="organic", campaign=str(b.get("slug") or "gbp_post"), content="article")
    action = "LEARN_MORE" if url else "CALL"
    finds = compliance.check(text, "gbp_post", extra={"has_cta_button": True})
    _body, problems = gbp.post_body(text, action_type=action, url=url, topic_type="STANDARD")
    problems = ["it breaks the post rules (%s)" % str(f)[:80] for f in compliance.blocking(finds)] + problems
    title = re.sub(r"\s+", " ", str(b.get("title") or "")).strip()
    return {"topic": "article", "title": ("New article: %s" % title) if title else "New article", "summary": text,
            "action_type": action, "url": url, "topic_type": "STANDARD", "source": "article", "usd": 0.0,
            "findings": [str(f) for f in finds][:4], "problems": problems, "notes": [], "city": "",
            "post_ready": int(row["id"]), "article_url": str(row.get("subject") or b.get("url") or "")}


def next_topics(st: dict, n: int, advance: bool) -> list[str]:
    """The next n topics in turn (the stage's own list, else all), remembered only when advance."""
    pool = [t for t in (st.get("topics") or list(POST_TOPICS)) if t in POST_TOPICS] or list(POST_TOPICS)
    try:
        i = int(history.kv_get("seo:post_next", "0") or 0)
    except ValueError:
        i = 0
    out = [pool[(i + k) % len(pool)] for k in range(max(0, n))]
    if advance and n > 0:
        history.kv_set("seo:post_next", str((i + n) % len(pool)))
    return out


def find_story(ctx: Ctx, st: dict) -> dict | None:
    """A recent closing whose record says the seller agreed to a public thank-you (story consent), not
    used before: {"record_uuid", "city"}. Only the town is ever said."""
    since = ctx.now - timedelta(days=int(st["story_days"]))
    for c in sorted(kpi.status_changes(st["closed_statuses"], since=since, until=ctx.now), key=lambda c: c["when"], reverse=True):
        u = c["record"]
        if history.kv_get("seo:story_used:%s" % u, ""):
            continue
        try:
            rec = ctx.crm.record(u)
        except budget.BudgetExhausted:
            raise
        except Exception:  # noqa: BLE001  (an unreadable record tells no story)
            continue
        if not rec or not rec.get("uuid"):
            continue
        city = str(((rec.get("address") or {}).get("city")) or "").strip()
        if city and has_consent(rec, _custom(ctx.crm, u), st["story_consent_tags"], st["story_consent_fields"]):
            return {"record_uuid": u, "city": city.title() if city.isupper() else city}
    return None


# ---------------------------------------------------------------------- the site
def _mask(s) -> str:
    """An issue with its counts masked, so "3 of 5 images" and "2 of 4 images" are one problem. A digit inside
    a word (H1) is part of the word and stays."""
    return re.sub(r"\b\d[\d,.]*\b", "#", str(s or ""))


def home_schema(home: str, p: dict, session) -> dict:
    """The structured data on the home page: what it carries and what is wrong with it."""
    try:
        r = session.get(home, timeout=20)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "types": [], "problems": [], "reason": "the home page did not answer (%s)" % str(exc)[:80]}
    if int(getattr(r, "status_code", 0) or 0) >= 400:
        return {"ok": False, "types": [], "problems": [], "reason": "the home page answered %s" % r.status_code}
    nodes, errors = schema_ld.extract(getattr(r, "text", "") or "")
    return {"ok": True, "types": schema_ld.types_of(nodes), "problems": list(errors) + schema_ld.check(nodes, p),
            "nodes": nodes}


def lab_from_lighthouse(home: str, lab) -> dict | None:
    """When PageSpeed refuses (its keyless quota answers HTTP 429 often; live 2026-12-08), the same Lighthouse
    scores through DataForSEO: lab(url) -> {performance, accessibility, best_practices, seo} or None. Shaped like
    pagespeed.run's answer, with no real-user data (Lighthouse is a lab test)."""
    try:
        got = lab(home) if lab else None
    except Exception:  # noqa: BLE001  (a fallback that fails leaves PageSpeed's own error standing)
        return None
    if not got or got.get("performance") is None:
        return None
    scores = {"performance": got.get("performance"), "accessibility": got.get("accessibility"),
              "best-practices": got.get("best_practices"), "seo": got.get("seo")}
    out = {"url": home, "scores": {k: v for k, v in scores.items() if v is not None}, "lab": {}, "field": {},
           "verdicts": [], "source": "Lighthouse through DataForSEO (PageSpeed refused)"}
    if scores["performance"] < 50:
        out["verdicts"].append("mobile performance score %d of 100" % scores["performance"])
    out["verdicts"].append("real-user data was not read (PageSpeed refused); these are Lighthouse lab scores")
    return out


def dataforseo_lab(label: str = "site audit", max_usd: float = 0.02):
    """A lab(url) callable for site_check when DataForSEO is set up, else None. The caller decides whether this
    run may spend (a task on a live box, or INBOUND_SPEND_WHEN_DRY=1)."""
    from inbound import dataforseo, spendcap
    if not dataforseo.ready():
        return None
    on_call, on_cost = spendcap.dataforseo_hooks(label)
    c = dataforseo.client(max_usd=max_usd, on_call=on_call, on_cost=on_cost)
    return c.lighthouse if c else None


def site_check(site: str, p: dict, *, max_pages: int = 60, delay_s: float = 0.6, speed: bool = True,
               lab=None) -> dict:
    """Crawl the site, read PageSpeed for the home page on mobile and the home page's structured data, and
    put the fixes in order: site-wide first, then the problems most pages share, then speed and markup. lab
    (optional, see dataforseo_lab) reads Lighthouse scores when PageSpeed refuses."""
    s = http()
    delay = float(CRAWL_DELAY) if CRAWL_DELAY is not None else float(delay_s)
    try:
        audit = siteaudit.crawl(site, max_pages=int(max_pages), delay_s=delay, session=s, profile=p)
    except Exception as exc:  # noqa: BLE001  (a crawl that cannot start is said, not raised)
        return {"ok": False, "reason": "the site could not be crawled (%s)" % str(exc)[:120]}
    home = audit["site"]["start"].rstrip("/") + "/"
    sp = None
    if speed:
        try:
            sp = pagespeed.run(home, "mobile", session=s)
        except Exception as exc:  # noqa: BLE001
            sp = {"url": home, "error": "PageSpeed could not be read (%s)" % str(exc)[:80]}
        if sp and sp.get("error") and lab is not None:
            sp = lab_from_lighthouse(home, lab) or sp
    schema = home_schema(home, p, s)
    fixes = list(siteaudit.summary(audit, top=8))
    fixes += ["home page markup: %s" % x for x in schema.get("problems") or []]
    if sp and sp.get("verdicts"):
        fixes += ["speed: %s" % v for v in sp["verdicts"]]
    return {"ok": True, "audit": audit, "speed": sp, "schema": schema, "fixes": fixes, "home": home}


def site_snapshot(check: dict) -> dict:
    """The week's crawl in a form next week's can be set beside: each problem by its masked text (counts
    out), with one real wording kept to show a person."""
    audit = check["audit"]
    texts = [str(i) for pg in audit["pages"] for i in pg.get("issues") or []] + [str(i) for i in audit["site"]["issues"]]
    counts = Counter(_mask(i) for pg in audit["pages"] for i in pg.get("issues") or [])
    sp = check.get("speed") or {}
    return {"crawled": audit["crawled"], "site": [_mask(i) for i in audit["site"]["issues"]], "issues": dict(counts),
            "examples": {_mask(t): t for t in texts},
            "broken": len(audit.get("broken") or []), "perf": (sp.get("scores") or {}).get("performance"),
            "field": {k: (v or {}).get("verdict") for k, v in (sp.get("field") or {}).items()}}


def site_changes(prev: dict | None, cur: dict) -> tuple[list[str], list[str]]:
    """(problems new since the last crawl, problems fixed since then), each in a real wording."""
    if not prev:
        return [], []
    a = set(prev.get("issues") or {}) | set(prev.get("site") or [])
    b = set(cur.get("issues") or {}) | set(cur.get("site") or [])
    say_new = cur.get("examples") or {}
    say_old = prev.get("examples") or {}
    return [say_new.get(k, k) for k in sorted(b - a)], [say_old.get(k, k) for k in sorted(a - b)]


def pages_rows(audit: dict) -> list[dict]:
    return [{"url": pg.get("url"), "status": pg.get("status"), "title": pg.get("title", ""), "words": pg.get("words", ""),
             "schema": pg.get("schema_types") or [], "issues": pg.get("issues") or []} for pg in audit.get("pages") or []]


# ---------------------------------------------------------------------- the last crawl and the page review (round 4)
CRAWL_FILE = "last_crawl.json"     # one file, overwritten by each full crawl of the business's own site


def save_crawl(audit: dict, site: str, day: str) -> Path | None:
    """Keep the site's newest full crawl in the inbound history's files, for the six-month page checks, the
    Search Console decisions and the link plan to read without crawling again. The team's own knowledge, so a
    plan-mode run keeps it too."""
    try:
        path = history.files_dir("site") / CRAWL_FILE
        write_json(path, {"day": day, "site": site, "domain": nap.domain(site), "crawled": audit.get("crawled", 0),
                          "pages": audit.get("pages") or []})
        return path
    except Exception:  # noqa: BLE001  (a crawl that cannot be kept is crawled again next time)
        return None


def last_crawl(site: str = "") -> dict | None:
    """The newest full crawl kept by save_crawl ({"day", "site", "domain", "crawled", "pages"}), for this site when
    one is named; None when there is none."""
    path = history.files_dir("site") / CRAWL_FILE
    try:
        d = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get("pages"), list):
        return None
    if site and d.get("domain") and nap.domain(site) != d.get("domain"):
        return None
    return d


def page_review(pages: list[dict], p: dict, keyword_map=None) -> dict:
    """Each money page's kind and its first fix (inbound/onpage.py), and the internal links worth adding
    (inbound/linkgraph.py), from a crawl's pages. {"money": [...], "plan", "lines" (two at most), "rows"}."""
    from inbound import linkgraph, onpage
    rows_map = keyword_map if keyword_map is not None else onpage.load_keyword_map()
    money, rows = [], []
    for pg in pages or []:
        if not pg.get("url") or not 0 < int(pg.get("status") or 0) < 400:
            continue
        cls = onpage.classify(pg, p)
        kw, src = onpage.main_keyword(pg, rows_map, None, profile=p)
        ev = onpage.evaluate(pg, p, keyword=kw, siblings=pages, ptype=cls["type"])
        top = onpage.top_finding(ev["findings"])
        rows.append({"url": pg["url"], "type": cls["type"], "why": cls["evidence"], "keyword": kw, "keyword_from": src,
                     "fixes": len(ev["findings"]), "fix_first": sum(1 for f in ev["findings"] if f["severity"] == "fix first"),
                     "top_fix": top["what"] if top else "", "change": top["suggestion"] if top else ""})
        if cls["type"] in onpage.MONEY_TYPES:
            money.append(rows[-1])
    plan = linkgraph.plan(pages, rows_map, profile=p)
    lines = []
    if money:
        shown = ["%s (%s): %s" % (onpage.path_of(m["url"]), onpage.TYPE_WORDS.get(m["type"], m["type"]),
                                  (m["top_fix"].rstrip(".") if m["top_fix"] else "nothing to fix"))[:150] for m in money[:4]]
        lines.append("Money pages: %s%s." % ("; ".join(shown), "; and %d more" % (len(money) - 4) if len(money) > 4 else ""))
    links = linkgraph.lines(plan, top=3)
    if plan.get("measured"):
        orph = plan.get("orphans") or []
        best = ["on %s, link '%s' to %s" % (onpage.path_of(s["source"]), s["anchor"], onpage.path_of(s["target"]))
                for s in (plan.get("suggestions") or [])[:3]]
        lines.append("Internal links: %s%s" % (
            ("%d orphan page%s (no page links to %s from its copy)" % (len(orph), "" if len(orph) == 1 else "s",
                                                                      "it" if len(orph) == 1 else "them"))
            if orph else "no orphan pages", ("; add first: %s." % "; ".join(best)) if best else "."))
    elif links:
        lines.append(links[0])
    return {"money": money, "plan": plan, "lines": lines, "rows": rows}


PAGE_FIELDS = ["url", "type", "why", "keyword", "keyword_from", "fixes", "fix_first", "top_fix", "change"]


# ---------------------------------------------------------------------- citations
def citation_truth(p: dict) -> dict:
    b = (p or {}).get("business") or {}
    a = b.get("address") or {}
    sab = bool(b.get("service_area_business", True))
    places = onpage.places(p) + [str(a.get("city") or "").strip()]
    return {"name": b.get("name", ""), "phone": b.get("phone", ""), "website": b.get("site", ""),
            "address": "" if sab else str(a.get("street") or ""), "hide_address": sab,
            "places": [x for x in dict.fromkeys(places) if x]}


def citation_searches(truth: dict, phone_search: bool = True) -> int:
    dirs = [d for d in citations.DIRECTORIES if not d[1].startswith("google.com/maps")]
    return len(dirs) + (1 if phone_search and truth.get("phone") else 0)


# ---------------------------------------------------------------------- Search Console
def gsc_data(g, site: str, p: dict, days: int = 28, end: date | None = None, top: int = 5, *,
             crawl_pages: list[dict] | None = None) -> dict:
    """The period in Search Console beside the period before it. {"ok": False, "reason"} when it cannot
    be read; every analysis is a plain function in inbound/gsc.py. crawl_pages (the site's last crawl), when
    given, lets each split search's pages be judged by what they say, not only their address."""
    try:
        start, stop = gsc.window(int(days), end=end)
        prev_end = date.fromisoformat(start) - timedelta(days=1)
        ps, pe = gsc.window(int(days), lag=0, end=prev_end)
        rows = gsc.query(g, site, start, stop, ("query",), row_limit=5000)
        prev = gsc.query(g, site, ps, pe, ("query",), row_limit=5000)
        pages = gsc.query(g, site, start, stop, ("query", "page"), row_limit=5000)
    except Exception as exc:  # noqa: BLE001  (a refused read, a lapsed sign-in, Google down)
        return {"ok": False, "reason": "Search Console could not be read (%s)" % str(exc)[:160]}
    try:
        decisions = gsc.cannibal_decisions(pages, crawl_pages, profile=p)
    except Exception:  # noqa: BLE001  (the decisions are extra; the bare list below still stands)
        decisions = []
    return {"ok": True, "start": start, "end": stop, "rows": rows, "totals": gsc.totals(rows), "prev": gsc.totals(prev),
            "striking": gsc.striking_distance(rows)[:top], "local": gsc.local_intent(rows, prof.places(p)),
            "movers": gsc.movers(rows, prev, top=top), "split": gsc.cannibalized(pages)[:top],
            "decisions": decisions, "page_rows": pages}


def gsc_lines(d: dict, top: int = 3) -> list[str]:
    t, w = d["totals"], d["prev"]
    out = ["Search Console, %s to %s: %s clicks, %s impressions, %.1f%% click rate, average position %s "
           "(the period before: %s clicks, position %s)." % (
               _short(d["start"]), _short(d["end"]), "{:,}".format(int(t["clicks"])), "{:,}".format(int(t["impressions"])),
               float(t["ctr"] or 0), t["position"] if t["position"] is not None else "unknown",
               "{:,}".format(int(w["clicks"])), w["position"] if w["position"] is not None else "unknown")]
    if d["striking"]:
        out.append("One push from page one: " + "; ".join("'%s' (position %s, %d impressions)" % (
            r["query"], r["position"], r["impressions"]) for r in d["striking"][:top]) + ".")
    if d["local"]:
        best = sorted(d["local"], key=lambda r: -r.get("impressions", 0))[:top]
        out.append("%d searches name a place or say near me; the biggest: %s." % (
            len(d["local"]), "; ".join("'%s'" % r["query"] for r in best)))
    mv = d["movers"]
    if mv["gained"] or mv["lost"]:
        bits = []
        if mv["gained"]:
            bits.append("gained clicks on " + ", ".join("'%s' (+%d)" % (r["query"], r["clicks_change"]) for r in mv["gained"][:top]))
        if mv["lost"]:
            bits.append("lost clicks on " + ", ".join("'%s' (%d)" % (r["query"], r["clicks_change"]) for r in mv["lost"][:top]))
        out.append("Since the period before: %s." % "; ".join(bits))
    dec = d.get("decisions") or []
    if dec:
        # Each split search as a decision (inbound/gsc.py cannibal_decisions): a sure one says what to do, an
        # unsure one goes to a person with the numbers.
        sure = [x for x in dec if x.get("sure")][:top]
        unsure = [x for x in dec if not x.get("sure")][:top]
        if sure:
            out.append("Pages splitting one search, do this: " + "; ".join("'%s': %s" % (x["query"], x["fix"]) for x in sure) + ".")
        if unsure:
            out.append("Pages splitting one search, a person decides: " + "; ".join(
                "'%s' (%s)" % (x["query"], x["evidence"]) for x in unsure) + ".")
    elif d.get("split"):
        out.append("Pages splitting one search: " + "; ".join("'%s' (%d pages)" % (s["query"], len(s["pages"])) for s in d["split"][:top]) + ".")
    return out


def gsc_gap(p: dict, g) -> str:
    site = gsc.site_of(p)
    miss = ([] if site else ["INBOUND_GSC_SITE or business.gsc_site"])
    try:
        if not g.ready():
            miss += list(g.missing()) if hasattr(g, "missing") else ["the inbound Google sign-in"]
    except Exception:  # noqa: BLE001
        miss.append("the inbound Google sign-in")
    if miss:
        return ("Search Console has not been set up for the inbound team (missing %s; deploy/inbound_google_connect.py "
                "runs the Google sign-in)" % ", ".join(miss))
    return ""


# ====================================================================== the stages
def run_rankgrid(ctx: Ctx) -> None:
    st = settings(ctx.stage, "rankgrid")
    out = ctx.out
    p = load_profile()
    gap = profile_gap(p, ("business lat/lng or service_area.center",))
    if gap:
        out.problem("no rank grid: %s" % gap)
        return
    size, spacing = int(st["size"]), float(st["spacing_mi"])
    try:
        pts = rankgrid.grid_points(p, size, spacing)
    except ValueError as exc:
        out.problem("no rank grid: %s" % exc)
        return
    zoom = int(st["zoom"]) or geo.zoom_for_spacing(spacing)
    words = [str(k).strip() for k in (st["keywords"] or main_keywords(p)) if str(k).strip()]
    per, cap = len(pts), int(st["max_searches"])
    fit = cap // per if per else 0
    todo, left = words[:fit], words[fit:]
    each = usd_per_search()
    usd = round(len(todo) * per * each, 2)
    out.found = len(words)
    shape = "%dx%d grid (%d points %.1f miles apart, zoom %d)" % (size, size, per, spacing, zoom)
    if not todo:
        out.problem("no rank grid: one keyword needs %d searches and max_searches is %d; raise it in the stage block "
                    "or shrink the grid" % (per, cap))
        return
    if left:
        out.tally["keywords left for a later run (cap of %d searches)" % cap] = len(left)
    if not ctx.live:
        out.would_usd = usd
        out.head = "Would scan %d keyword%s on a %s: %d searches, about $%.2f." % (
            len(todo), "" if len(todo) == 1 else "s", shape, len(todo) * per, usd)
        for kw in todo:
            last = history.grid_trend(kw, 1)
            out.line("'%s'%s" % (kw, (": last scan %s, share of the map pack %.0f%%" % (_short(last[-1]["at"]), last[-1]["solv"] or 0))
                                    if last else ": never scanned"))
        for kw in left:
            out.line("'%s' waits: past this run's cap of %d searches" % (kw, cap))
        return
    serp, cb = serp_client(ctx.stage.id, cap)
    if not serp.ready():
        out.problem("the SerpApi key has not been set up (SERPAPI_KEY), so no rank grid was scanned")
        return
    ok, why = ctx.budget(usd)
    if not ok:
        out.problem("no rank grid this run: it would pass the %s" % why)
        return
    ctx.reserve(usd)
    files = stage_files(ctx)
    target = rankgrid.Target.from_profile(p)
    done = 0
    for kw in todo:
        result = rankgrid.scan(serp, kw, pts, target, zoom=zoom, depth=int(st["depth"]))
        if not any(c.get("scanned") for c in result["cells"]):
            why_not = result.get("stopped") or next((c.get("error") for c in result["cells"] if c.get("error")), "") or "no answer"
            out.problem("the rank grid for '%s' could not be scanned (%s)" % (kw, why_not[:120]))
            continue
        gid = history.save_grid(result)
        prev = history.last_grid(kw, before_id=gid)
        png = rankgrid.heatmap_png(result, str(files / ("grid_%s.png" % slug(kw))))
        rankgrid.save(result, str(files / ("grid_%s.json" % slug(kw))))
        out.line(grid_line(kw, result, prev))
        if png:
            out.line("Heatmap for '%s': %s" % (kw, link(ctx.task_id, Path(png))))
        m, pm = result["metrics"], (prev or {}).get("metrics") or {}
        if pm.get("atrp") and m.get("atrp") and m["atrp"] - pm["atrp"] > 3:
            out.problem("the average total rank for '%s' slipped from %.1f to %.1f in a week; check the Business Profile "
                        "for a change by Google or the public (check it by hand)" % (kw, pm["atrp"], m["atrp"]))
        if result.get("stopped"):
            out.problem("the rank grid for '%s' stopped early (%s); %d points were not scanned" % (
                kw, result["stopped"][:100], m["not_scanned"]))
        done += 1
    n, actual = searches_cost(serp, cb)
    ctx.settle(usd, actual, "rank grid, %d searches" % n)
    _ledger(ctx, "serpapi", actual, {"searches": n, "keywords": done})
    out.acted = done
    out.head = "Map rank grid: %d keyword%s on a %s, %d searches ($%.2f)." % (
        done, "" if done == 1 else "s", shape, n, actual)


def grid_line(kw: str, result: dict, prev: dict | None) -> str:
    m = result["metrics"]
    text = "'%s': in the map pack at %d of %d points (share %.0f%%), average total rank %s" % (
        kw, m["top3"], m["points"], m["solv"] or 0, m["atrp"])
    lead = rankgrid.competitors(result, 1)
    if lead:
        text += "; %s leads with a %.0f%% share" % (lead[0]["name"], lead[0]["solv"])
    return text + "; " + "; ".join(rankgrid.compare(prev, result))


def run_reviewwatch(ctx: Ctx) -> None:
    st = settings(ctx.stage, "reviewwatch")
    out = ctx.out
    p = load_profile()
    gap = profile_gap(p)
    if gap:
        out.problem("no review watch: %s" % gap)
        return
    each = usd_per_search()
    allow, refused = False, ""
    if ctx.live:
        allow, refused = ctx.budget(int(st["searches"]) * each)
    got = read_reviews(p, allow_search=allow, label=ctx.stage.id, max_searches=int(st["searches"]),
                       max_pages=1, source=str(st["source"]))
    if ctx.live and not got["via"] and not got.get("error"):
        out.problem("the public reviews were not read this run: the search would pass the %s" % (refused or "day cap"))
        return
    if got.get("usd"):
        ctx.settle(0.0, got["usd"], "review watch, %d search" % got["searches"])
        _ledger(ctx, "serpapi", got["usd"], {"searches": got["searches"]})
    if got.get("error"):
        out.problem("no review watch: %s" % got["error"])
        return
    for n in got["notes"]:
        out.line(n)
    if not got["via"]:
        out.head = "Would read the public reviews and draft a reply for each new one (%s)." % (got["notes"] or [""])[0]
        return
    rows = got["rows"]
    name, sender = business_name(p), sender_of(p, st)
    stats = reviews.stats(rows, now=ctx.now)
    count = int(got.get("count") or stats["count"])
    waiting = sorted([r for r in rows if not r.get("replied")], key=lambda r: str(r.get("at") or ""), reverse=True)
    fresh = history.new_reviews(rows, place=got.get("place") or "") if ctx.live else []
    fresh_ids = {r["id"] for r in fresh}
    todo = [r for r in waiting if not staged_reply(r["id"]) and (not ctx.live or r["id"] in fresh_ids or st["backlog"])]
    cap = int(st["max_drafts"])
    items, usd = [], 0.0
    for r in todo[:cap]:
        d = reply_draft(r, name, sender, allow_model=ctx.live)
        usd += float(d.get("usd") or 0.0)
        if d["problems"]:
            out.tally["no reply staged: no draft passed the review rules"] += 1
            continue
        items.append(reply_item(r, d, got["via"], got.get("place") or ""))
    if len(todo) > cap:
        out.tally["replies left for a later run (%d a run)" % cap] = len(todo) - cap
    if usd:
        ctx.settle(0.0, usd, "review watch, %d drafts" % len(items))
        _ledger(ctx, "drafts", usd, {"drafts": len(items)})
    bid = 0
    if ctx.live and items:
        bid = stage_replies(ctx.stage.id, items)
        out.batch = bid
    low = int(st["low_stars"])
    for r in fresh:
        if not r.get("replied") and 0 < int(r.get("rating") or 0) <= low:
            where = staged_reply(r["id"])
            out.problem("a %d star review from %s on Google needs a reply today: %s" % (
                int(r["rating"]), _first_word(r.get("author")) or "a reviewer",
                ("the draft is in batch %d for a person to release" % where) if where else
                "draft it by hand; it needs a person"))
    for r in waiting:
        if r["id"] in fresh_ids or not 0 < int(r.get("rating") or 0) <= low:
            continue
        age = business_days_since(_when(r.get("at")), ctx.now)
        if age > int(st["reply_days"]):
            where = staged_reply(r["id"])
            out.problem("the %d star review from %s (%s) still has no reply after %d business days; %s" % (
                int(r["rating"]), _first_word(r.get("author")) or "a reviewer", _short(r.get("at")), age,
                ("its draft waits in batch %d for a person to release" % where) if where else "it needs a person"))
    out.found = len(fresh) if ctx.live else len(waiting)
    out.acted = len(items) if ctx.live else 0
    out.line(stats_line(stats, count, got.get("average")))
    staged_n = sum(1 for r in waiting if staged_reply(r["id"]))
    lows = sum(1 for r in waiting if 0 < int(r.get("rating") or 0) <= low)
    if ctx.live:
        if fresh or items:
            out.head = "%d new review%s on Google%s." % (
                len(fresh), "" if len(fresh) == 1 else "s",
                (", %d repl%s drafted in batch %d for a person to release" % (len(items), "y" if len(items) == 1 else "ies", bid))
                if bid else "")
        else:
            out.head = "No new reviews on Google%s." % (
                (" (%d still wait for a reply, %d of them with a draft staged)" % (len(waiting), staged_n)) if waiting else "")
        for it in items[:6]:
            out.line("%s, %d star%s (%s): \"%s\"" % (it["author_first"] or "A reviewer", it["rating"],
                                                    "" if it["rating"] == 1 else "s", _short(it["at"]) or "no date",
                                                    it["reply"][:120]))
    elif waiting:
        bits = ["%d review%s still wait%s for a reply (%d of them 1 to %d stars)" % (
            len(waiting), "" if len(waiting) == 1 else "s", "s" if len(waiting) == 1 else "", lows, low)]
        if staged_n:
            bits.append("%d already ha%s a draft staged" % (staged_n, "s" if staged_n == 1 else "ve"))
        if items:
            bits.append("would draft %d from the template" % len(items))
        out.head = "; ".join(bits) + "."
    else:
        out.head = "Every review on Google has a reply."


def run_reviewasks(ctx: Ctx) -> None:
    st = settings(ctx.stage, "reviewasks")
    out = ctx.out
    p = load_profile()
    gap = profile_gap(p)
    if gap:
        out.problem("no review asks: %s" % gap)
        return
    link_ = gbp.review_link(p)
    if not link_:
        out.problem("there is no business.review_link field in the inbound profile (or business.place_id to build "
                    "one from), so no review ask can be staged")
        return
    if st["sync"]:
        try:
            activity.sync(ctx.crm, "state", now=ctx.now, max_calls=int(st["sync_calls"]))
        except budget.BudgetExhausted:
            raise
        except Exception as exc:  # noqa: BLE001  (a stale copy still holds the closings it already read)
            out.problem("could not read the status log before the review asks (%s)" % str(exc)[:80])
    business, sender = business_name(p), sender_of(p, st)
    closed = closed_set(st)
    since = ctx.now - timedelta(days=int(st["lookback_days"]) + int(st["reminder_by_days"]) + 3)
    closings = sorted(kpi.status_changes(st["closed_statuses"], since=since, until=ctx.now), key=lambda c: c["when"])
    staged = ledger.staged_record_uuids(ctx.stage.id)
    staged_keys = staged_sellers(ctx.stage.id)
    cap = int(st["max_per_run"])
    items, held = [], Counter()
    for c in closings:
        u, closed_at = c["record"], c["when"]
        if u in staged:
            held["already staged, waiting for a person to send it"] += 1
            continue
        known = history.kv_get("seo:ask_rec:%s" % u, "")
        if known:
            step, why = _step(ask_state(known), closed_at, ctx.now, st)
            if not step:
                if why:
                    held[why] += 1
                continue
        if len(items) >= cap:
            held["waiting for a later run (a steady pace, %d a run)" % cap] += 1
            continue
        try:
            rec = ctx.crm.record(u)
        except budget.BudgetExhausted:
            raise
        except Exception as exc:  # noqa: BLE001
            out.problem("could not read a closed deal's record (%s); it is tried again next run" % str(exc)[:80])
            continue
        if not rec or not rec.get("uuid"):
            held["the record is gone"] += 1
            continue
        if lanes.status_of(rec) not in closed:
            held["the record no longer reads closed"] += 1
            continue
        key = str((rec.get("owner") or {}).get("uuid") or "") or u
        if key in staged_keys:
            held["this seller already has an ask staged or in this run (one closing, one ask)"] += 1
            continue
        state = ask_state(key)
        step, why = _step(state, closed_at, ctx.now, st)
        if not step:
            if why:
                held[why] += 1
            continue
        item, why = plan_ask(ctx, rec, st, link_, sender, business, step, key, closed_at, state.get("first", ""))
        if item is None:
            held[why] += 1
            continue
        items.append(item)
        staged_keys.add(key)
        if ctx.live:
            history.kv_set("seo:ask_rec:%s" % u, key)
    out.found = len(items) + sum(held.values())
    for why, n in held.most_common(5):
        out.tally["no ask: %s" % why] += n
    if not items:
        out.head = "No seller to ask today (%d closing%s in the last %d days checked)." % (
            len(closings), "" if len(closings) == 1 else "s", (ctx.now - since).days)
        return
    if ctx.live:
        bid = ledger.batch_create(ctx.stage.id, "review_request", items, 0.0)
        out.batch, out.acted = bid, len(items)
        out.head = "Staged %d review ask%s for sellers whose deal closed (batch %d, for a person to release and send)." % (
            len(items), "" if len(items) == 1 else "s", bid)
    else:
        out.head = "Would stage %d review ask%s for sellers whose deal closed." % (len(items), "" if len(items) == 1 else "s")
    for it in items[:8]:
        out.line("%s (closed %s): %s ask by %s" % (it["first_name"] or "the seller", _short(it["closed_at"]),
                                                  "the first" if it["step"] == "first" else "the one reminder",
                                                  "text" if it["medium"] == "sms" else "email"))


def run_gbpposts(ctx: Ctx) -> None:
    st = settings(ctx.stage, "gbpposts")
    out = ctx.out
    p = load_profile()
    gap = profile_gap(p)
    if gap:
        out.problem("no Business Profile post: %s" % gap)
        return
    waiting = [b for b in ledger.batches(status="staged", stage=ctx.stage.id) if b.get("kind") == "gbp_post"]
    if waiting:
        out.problem("the Business Profile post in batch %d still waits for a person to release, so no new post was drafted"
                    % waiting[-1]["id"])
        return
    want = int(st["posts_per_run"])
    posts = []
    # A published article's own post goes first (COMMON_R4 contract 6), before a closing story and Remy's topics.
    # It is marked used only on a live run, when it is staged, so a plan run never spends it.
    for row in ready_posts(want):
        posts.append(ready_post(row, p, st))
    story = None
    if len(posts) < want and st["sync"]:
        try:
            activity.sync(ctx.crm, "state", now=ctx.now, max_calls=int(st["sync_calls"]))
        except budget.BudgetExhausted:
            raise
        except Exception as exc:  # noqa: BLE001  (no fresh closings means no story this week, nothing worse)
            out.tally["no story post: the status log could not be read (%s)" % str(exc)[:60]] += 1
    story = find_story(ctx, st) if len(posts) < want else None
    if story:
        posts.append(post_draft("story", p, st, allow_model=ctx.live, city=story["city"]))
        posts[-1]["record_uuid"] = story["record_uuid"]
    # Remy's planned topics go first (the week's video and posts are planned together); the stage's own
    # rotation fills the rest. A planned topic is marked used only on a live run, when its post is staged.
    for row in planned_topics(want - len(posts)):
        posts.append(plan_post(row, p, st, allow_model=ctx.live))
    for t in next_topics(st, want - len(posts), advance=ctx.live):
        posts.append(post_draft(t, p, st, allow_model=ctx.live))
    usd = round(sum(x["usd"] for x in posts), 5)
    if usd:
        ctx.settle(0.0, usd, "Business Profile post drafts")
        _ledger(ctx, "drafts", usd, {"posts": len(posts)})
    good = [x for x in posts if not x["problems"]]
    for x in posts:
        for n in x["notes"]:
            out.problem(n)
        if x["problems"]:
            out.tally["post not staged: %s" % x["problems"][0]] += 1
            if x.get("post_ready") and ctx.live:
                history.set_draft(int(x["post_ready"]), "refused")
                out.problem("the Business Profile post the article %s left was not staged (%s); the article's pack needs "
                            "a new post for a person to check" % (x.get("article_url") or "", x["problems"][0][:100]))
    out.found = len(posts)
    if not good:
        return
    items = [{k: v for k, v in x.items() if k not in ("usd", "problems", "notes")} for x in good]
    if ctx.live:
        bid = ledger.batch_create(ctx.stage.id, "gbp_post", items, 0.0)
        out.batch, out.acted = bid, len(items)
        for it in items:
            if it.get("planned_topic"):
                history.set_draft(int(it["planned_topic"]), "used")
            if it.get("post_ready"):
                history.set_draft(int(it["post_ready"]), "used")
        out.head = "Drafted %d Business Profile post%s, staged as batch %d for a person to release." % (
            len(items), "" if len(items) == 1 else "s", bid)
    elif all(it.get("post_ready") for it in items):
        out.head = "Would stage %d Business Profile post%s a published article left (plan mode stages nothing)." % (
            len(items), "" if len(items) == 1 else "s")
    else:
        out.head = "Would draft %d Business Profile post%s (from the template; a live run asks the model)." % (
            len(items), "" if len(items) == 1 else "s")
    for it in items:
        out.line("%s, button %s: \"%s\"" % (it["title"], BUTTON_NAME.get(it["action_type"], it["action_type"]),
                                           it["summary"][:160]))


def run_sitehealth(ctx: Ctx) -> None:
    st = settings(ctx.stage, "sitehealth")
    out = ctx.out
    p = load_profile()
    site = str(st["site"] or ((p or {}).get("business") or {}).get("site") or "")
    gap = "" if (st["site"] and business_name(p)) else profile_gap(p, ("business.site",))
    if gap or not site:
        out.problem("no site check: %s" % (gap or "business.site has not been set up in the inbound profile"))
        return
    check = site_check(site, p, max_pages=int(st["max_pages"]), delay_s=float(st["delay_s"]), speed=bool(st["pagespeed"]))
    if not check["ok"]:
        out.problem("no site check: %s" % check["reason"])
        return
    snap = site_snapshot(check)
    day = local_day(ctx.now, ctx.policy.tz)
    prev_rows = [s for s in history.snapshots("site_health") if s.get("day") < day]
    prev = prev_rows[-1] if prev_rows else None
    history.snapshot("site_health", day, snap)
    save_crawl(check["audit"], site, day)
    new, fixed = site_changes(prev, snap)
    files = stage_files(ctx)
    write_json(files / "site_audit.json", {k: v for k, v in check.items() if k != "schema"} | {"schema": {
        k: v for k, v in (check.get("schema") or {}).items() if k != "nodes"}})
    write_csv(files / "site_pages.csv", pages_rows(check["audit"]), ["url", "status", "title", "words", "schema", "issues"])
    # Round 4: each money page's kind and first fix, the orphans and the three links worth adding first.
    review = None
    try:
        review = page_review(check["audit"]["pages"], p)
        write_csv(files / "page_fixes.csv", review["rows"], PAGE_FIELDS)
        from inbound import linkgraph
        write_csv(files / "internal_links.csv", review["plan"]["suggestions"], linkgraph.ROW_FIELDS)
    except Exception as exc:  # noqa: BLE001  (the review is extra: the site check below still stands)
        out.problem("the page review could not run (%s); the rest of the site check stands" % str(exc)[:100])
    out.found = check["audit"]["crawled"]
    perf = snap.get("perf")
    out.head = "Site check: %d page%s of %s crawled%s%s." % (
        snap["crawled"], "" if snap["crawled"] == 1 else "s", nap.domain(site),
        (", mobile speed %d of 100" % perf) if perf is not None else "",
        (", %d new problem%s and %d fixed since %s" % (len(new), "" if len(new) == 1 else "s", len(fixed), _short(prev["day"])))
        if prev else ", the first check (next week's is set beside it)")
    for x in new[:4]:
        out.line("New: %s" % x)
    for x in fixed[:3]:
        out.line("Fixed: %s" % x)
    if prev and prev.get("perf") is not None and perf is not None and perf != prev["perf"]:
        out.line("Mobile speed %s from %d to %d." % ("up" if perf > prev["perf"] else "down", prev["perf"], perf))
    extra = list((review or {}).get("lines") or [])
    room = max(2, min(6, MAX_LINES - len(out.lines) - len(extra) - 1))
    for x in check["fixes"][:room]:
        out.line("Fix: %s" % x)
    for x in extra:
        out.line(x)
    out.line("Every page: %s" % link(ctx.task_id, files / "site_pages.csv"))
    if new:
        out.problem("%d new site problem%s since last week (the site check lists them), for a person to fix on the website" % (
            len(new), "" if len(new) == 1 else "s"))
    if prev and prev.get("perf") is not None and perf is not None and prev["perf"] - perf >= 10:
        out.problem("mobile speed dropped from %d to %d in a week, for a person to look into (a new script, video or "
                    "image on the home page is the usual cause)" % (prev["perf"], perf))


def run_citations(ctx: Ctx) -> None:
    st = settings(ctx.stage, "citations")
    out = ctx.out
    p = load_profile()
    gap = profile_gap(p, ("business.phone",))
    if gap:
        out.problem("no listings check: %s" % gap)
        return
    truth = citation_truth(p)
    cap = int(st["max_searches"])
    planned = min(citation_searches(truth, bool(st["phone_search"])), cap)
    usd = round(planned * usd_per_search(), 2)
    if not ctx.live:
        out.would_usd = usd
        out.head = "Would check %d directories and the web for the business's phone: %d searches, about $%.2f." % (
            len([d for d in citations.DIRECTORIES if not d[1].startswith("google.com/maps")]), planned, usd)
        return
    serp, cb = serp_client(ctx.stage.id, cap)
    if not serp.ready():
        out.problem("the SerpApi key has not been set up (SERPAPI_KEY), so the listings were not checked")
        return
    ok, why = ctx.budget(usd)
    if not ok:
        out.problem("no listings check this run: it would pass the %s" % why)
        return
    ctx.reserve(usd)
    result = citations.audit(serp, truth, include_phone_search=bool(st["phone_search"]))
    n, actual = searches_cost(serp, cb)
    ctx.settle(usd, actual, "listings check, %d searches" % n)
    _ledger(ctx, "serpapi", actual, {"searches": n})
    files = stage_files(ctx)
    write_csv(files / "listings.csv", result["rows"] + [dict(directory="(phone elsewhere)", status="stray", url=s["url"],
                                                            why=s["why"]) for s in result["stray"]],
              ["directory", "status", "url", "similar", "issues", "why", "error"])
    c = result["counts"]
    day = local_day(ctx.now, ctx.policy.tz)
    prev_rows = [s for s in history.snapshots("citations") if s.get("day") < day]
    history.snapshot("citations", day, dict(c, stray=len(result["stray"])))
    out.found, out.acted = len(result["rows"]), len(result["rows"])
    out.head = "Listings check: consistent on %d director%s, different on %d, not found on %d (%d searches, $%.2f)." % (
        c["listed"], "y" if c["listed"] == 1 else "ies", c["inconsistent"], c["not found"], n, actual)
    if prev_rows:
        pc = prev_rows[-1]
        out.line("Last check (%s): consistent on %d, different on %d, not found on %d." % (
            _short(pc["day"]), pc.get("listed", 0), pc.get("inconsistent", 0), pc.get("not found", 0)))
    for ln in citations.summary(result)[1:8]:
        out.line(ln)
    out.line("Every directory: %s" % link(ctx.task_id, files / "listings.csv"))
    if c["inconsistent"] or result["stray"]:
        out.problem("%d listing%s show a different name, phone or website, and %d page%s print the phone under another "
                    "name: check them by hand and fix each one (the listings file names them)" % (
                        c["inconsistent"], "" if c["inconsistent"] == 1 else "s", len(result["stray"]),
                        "" if len(result["stray"]) == 1 else "s"))
    if result.get("stopped"):
        out.problem("the listings check stopped early (%s); the rest are checked next month" % result["stopped"][:100])


def run_gscreport(ctx: Ctx) -> None:
    st = settings(ctx.stage, "gscreport")
    out = ctx.out
    p = load_profile()
    gap = profile_gap(p)
    if gap:
        out.problem("no Search Console report: %s" % gap)
        return
    g = google()
    gap = gsc_gap(p, g)
    if gap:
        out.problem(gap)
        return
    crawl = last_crawl(str(((p or {}).get("business") or {}).get("site") or ""))
    d = gsc_data(g, gsc.site_of(p), p, days=int(st["days"]), end=ctx.now.astimezone(ZoneInfo(ctx.policy.tz)).date(),
                 top=int(st["top"]), crawl_pages=(crawl or {}).get("pages"))
    if not d["ok"]:
        out.problem(d["reason"])
        return
    prev_rows = [s for s in history.snapshots("gsc") if s.get("day") < d["end"]]
    history.snapshot("gsc", d["end"], d["totals"])
    files = stage_files(ctx)
    write_csv(files / "search_queries.csv", d["rows"], ["query", "clicks", "impressions", "ctr", "position"])
    if d.get("decisions"):
        write_csv(files / "split_searches.csv", gsc.decision_rows(d["decisions"]), gsc.DECISION_FIELDS)
    out.found = out.acted = len(d["rows"])
    t = d["totals"]
    out.head = "Search Console, the last %d days: %s clicks and %s impressions." % (
        int(st["days"]), "{:,}".format(int(t["clicks"])), "{:,}".format(int(t["impressions"])))
    for ln in gsc_lines(d, top=3):
        out.line(ln)
    if prev_rows:
        pv = prev_rows[-1]
        out.line("Last report (%s): %s clicks, %s impressions." % (
            _short(pv["day"]), "{:,}".format(int(pv.get("clicks") or 0)), "{:,}".format(int(pv.get("impressions") or 0))))
    out.line("Every search: %s" % link(ctx.task_id, files / "search_queries.csv"))
    if d.get("decisions"):
        out.line("Every split search with its decision: %s" % link(ctx.task_id, files / "split_searches.csv"))


# ====================================================================== the releases
def release(batch_id: int, *, commit: bool = False, now: datetime | None = None, crm=None, pol=None,
            uploaded: bool = False, **kw) -> dict:
    """A person releases a staged gbp_post, review_reply or review_request batch (agents/release.py routes
    all three here). Every item is checked again first; dry unless commit.
      gbp_post        posted through the Business Profile API when it is connected, else handed over to
                      post by hand (the file and the answer carry the text, the button and the page)
      review_reply    posted as the owner's reply when the API is connected and the review came through
                      it, else handed over to paste by hand. Google screens owner replies before they show.
      review_request  handed to the person to send from the company's own phone or inbox (this build has
                      no texting integration), and each seller marked asked, so nobody is asked twice."""
    b = ledger.batch(int(batch_id))
    if not b:
        raise SystemExit("no batch %d" % batch_id)
    if b["kind"] not in BATCH_KINDS:
        raise SystemExit("batch %d is a %s batch" % (batch_id, b["kind"]))
    if b["status"] != "staged":
        raise SystemExit("batch %d is %s, not staged" % (batch_id, b["status"]))
    now = now or datetime.now(timezone.utc)
    if b["kind"] == "gbp_post":
        return _release_posts(b, commit=commit, now=now, crm=crm, pol=pol)
    if b["kind"] == "review_reply":
        return _release_replies(b, commit=commit, now=now)
    return _release_asks(b, commit=commit, now=now, crm=crm, pol=pol)


def _out_file(kind: str, batch_id: int, lines: list[str]) -> str:
    path = history.files_dir("releases") / ("%s_batch_%d.txt" % (kind, int(batch_id)))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def _release_policy(b: dict, pol=None):
    """(the playbook, the batch's stage). A stage missing from the playbook is stood in with its defaults,
    so a release on a live box still runs every check."""
    from . import gate as gate_mod
    from . import policy as policy_mod
    if pol is None:
        try:
            pol = policy_mod.load()
        except Exception:  # noqa: BLE001
            pol = None
    if pol is None:
        pol = policy_mod.Policy(tz="America/New_York", hours=(540, 1080), days=frozenset(range(5)), daily_usd=25.0,
                                record_usd=1.0, callers=[], stages={}, gate=gate_mod.GateConfig(), lanes=None)
    st = (getattr(pol, "stages", None) or {}).get(b.get("stage") or "")
    if st is None:
        kind = {v: k for k, v in STAGE_IDS.items()}.get(b.get("stage") or "", "reviewasks")
        st = policy_mod.Stage(id=str(b.get("stage") or ""), kind=kind if kind in DEFAULTS else "reviewasks", owner="seo",
                              mode="plan", summary="", schedule=[], presets=[], params={})
    return pol, st


def _release_replies(b: dict, *, commit: bool, now: datetime) -> dict:
    p = load_profile()
    g = google()
    api = gbp.ready(p, g)[0]
    kept, held = [], Counter()
    for it in b["items"]:
        text = it.get("reply") or ""
        review = {"author": it.get("author_first") or "", "text": it.get("excerpt") or "", "rating": it.get("rating")}
        bad = [str(f) for f in compliance.blocking(compliance.check(text, "review_reply"))] + reviews.check_reply(text, review)
        if bad:
            held["the reply no longer passes the review rules (%s)" % bad[0][:60]] += 1
            continue
        if history.kv_get("seo:reply_done:%s" % it["review_id"], ""):
            held["already replied"] += 1
            continue
        if api and it.get("name"):
            cur = gbp.review(it["name"], google=g)
            if cur["ok"] and ((cur["review"].get("reviewReply") or {}).get("comment")):
                held["it already has a reply on Google"] += 1
                continue
            if not cur["ok"] and cur.get("status") == 404:
                held["the review is gone from Google"] += 1
                continue
        kept.append(it)
    if not commit:
        return {"batch": b["id"], "dry": True, "sent": len(kept), "of": len(b["items"]), "would_hold": dict(held),
                "by_api": sum(1 for it in kept if api and it.get("name"))}
    posted, manual, problems = [], [], []
    stamp = now.isoformat(timespec="seconds")
    for it in kept:
        if api and it.get("name"):
            r = gbp.reply(it["name"], it["reply"], google=g)
            if r["ok"]:
                posted.append(dict(it, state=r.get("state") or "PENDING"))
                history.mark_replied(it["review_id"])
                history.kv_set("seo:reply_done:%s" % it["review_id"], stamp)
                continue
            problems.append("the reply to %s's review was not posted through the API (%s); it is in the file to paste by hand"
                            % (it.get("author_first") or "a reviewer", r["reason"][:120]))
        manual.append(it)
        history.kv_set("seo:reply_handed:%s" % it["review_id"], stamp)
    lines = []
    for it in posted + manual:
        lines += ["%s, %d stars, %s (%s)" % (it.get("author_first") or "a reviewer", int(it.get("rating") or 0), it.get("at", ""),
                                             "posted, Google is screening it" if it in posted else "paste this reply by hand"),
                  "Review: %s" % (it.get("excerpt") or "(stars only)"), "Reply: %s" % it["reply"], ""]
    path = _out_file("review_reply", b["id"], lines) if lines else ""
    ledger.batch_set(b["id"], "sent" if (posted or manual) else "held",
                     {"posted": len(posted), "manual": len(manual), "held": dict(held), "file": path})
    nxt = []
    if posted:
        nxt.append("Google screens owner replies before they show (usually minutes, sometimes longer)")
    if manual:
        nxt.append("paste each reply on the profile (Reviews, then Reply): the file has every one")
    return {"batch": b["id"], "sent": len(posted), "of": len(b["items"]),
            "results": {"posted on Google": len(posted), "to paste by hand": len(manual)}, "held": dict(held),
            "file": path, "problems": problems, "next": "; ".join(nxt) or "nothing passed the checks"}


def _release_posts(b: dict, *, commit: bool, now: datetime, crm=None, pol=None) -> dict:
    p = load_profile()
    g = google()
    acct, loc = gbp.ids(p)
    api = gbp.ready(p, g)[0]
    pol, st_obj = _release_policy(b, pol)
    st = settings(st_obj, "gbpposts")
    kept, held = [], Counter()
    for it in b["items"]:
        bad = [str(f) for f in compliance.blocking(compliance.check(it.get("summary") or "", "gbp_post",
                                                                   extra={"has_cta_button": bool(it.get("action_type"))}))]
        if bad:
            held["the post no longer passes the post rules (%s)" % bad[0][:60]] += 1
            continue
        body, problems = gbp.post_body(it.get("summary") or "", action_type=it.get("action_type") or "",
                                       url=it.get("url") or "", topic_type=it.get("topic_type") or "STANDARD")
        if problems:
            held[problems[0]] += 1
            continue
        if it.get("record_uuid"):
            if history.kv_get("seo:story_used:%s" % it["record_uuid"], ""):
                held["that purchase was already told"] += 1
                continue
            try:
                c = crm if crm is not None else _crm()
                rec = c.record(it["record_uuid"]) or {}
                ok = has_consent(rec, c.custom_fields(it["record_uuid"]) or {}, st["story_consent_tags"],
                                 st["story_consent_fields"])
            except Exception as exc:  # noqa: BLE001  (no proof of the seller's permission, no story)
                held["the seller's permission could not be read (%s)" % str(exc)[:40]] += 1
                continue
            if not ok:
                held["the seller's permission to mention the purchase is no longer on the record"] += 1
                continue
        kept.append((it, body))
    if not commit:
        return {"batch": b["id"], "dry": True, "sent": len(kept), "of": len(b["items"]), "would_hold": dict(held),
                "by_api": len(kept) if api else 0}
    posted, manual, problems = [], [], []
    stamp = now.isoformat(timespec="seconds")
    for it, body in kept:
        if api:
            r = gbp.create_post(acct, loc, body, google=g)
            if r["ok"]:
                posted.append(dict(it, state=r.get("state") or "", post=r.get("name") or ""))
                history.add_draft("gbp_post", it.get("title") or it.get("topic") or "post", dict(it, posted=stamp), status="posted")
                if it.get("record_uuid"):
                    history.kv_set("seo:story_used:%s" % it["record_uuid"], stamp)
                continue
            problems.append("the post '%s' was not published through the API (%s); it is in the file to post by hand" % (
                it.get("title") or it.get("topic"), r["reason"][:120]))
        manual.append(it)
        history.add_draft("gbp_post", it.get("title") or it.get("topic") or "post", dict(it, handed=stamp), status="manual")
        if it.get("record_uuid"):
            history.kv_set("seo:story_used:%s" % it["record_uuid"], stamp)
    lines = []
    for it in posted + manual:
        lines += ["%s (%s)" % (it.get("title") or it.get("topic"), "published" if it in posted else "post this by hand: Add update"),
                  it["summary"], "Button: %s%s" % (BUTTON_NAME.get(it.get("action_type") or "", it.get("action_type") or ""),
                                                   (", " + it["url"]) if it.get("url") else ""), ""]
    path = _out_file("gbp_post", b["id"], lines) if lines else ""
    ledger.batch_set(b["id"], "sent" if (posted or manual) else "held",
                     {"posted": len(posted), "manual": len(manual), "held": dict(held), "file": path})
    nxt = []
    if posted:
        nxt.append("Google reviews new posts before they go live; posts archive after six months")
    if manual:
        nxt.append("add each post on the profile by hand (Add update), with the button and page in the file")
    return {"batch": b["id"], "sent": len(posted), "of": len(b["items"]),
            "results": {"published": len(posted), "to post by hand": len(manual)}, "held": dict(held), "file": path,
            "problems": problems, "next": "; ".join(nxt) or "nothing passed the checks"}


def _crm():
    from .crm import CRM
    return CRM()


def _release_asks(b: dict, *, commit: bool, now: datetime, crm=None, pol=None) -> dict:
    crm = crm if crm is not None else _crm()
    pol, st_obj = _release_policy(b, pol)
    st = settings(st_obj, "reviewasks")
    out = Summary(stage=st_obj.id, kind=st_obj.kind, owner=st_obj.owner, mode=st_obj.mode, live=commit)
    ctx = Ctx(policy=pol, stage=st_obj, crm=crm, run_id="release-%d" % int(b["id"]), now=now, live=commit, out=out)
    closed = closed_set(st)
    kept, held = [], Counter()
    for it in b["items"]:
        state = ask_state(it.get("seller_key") or "")
        step = it.get("step") or "first"
        if state.get(step):
            held["this seller was already asked"] += 1
            continue
        if step == "first":
            closed_at = _when(it.get("closed_at"))
            if closed_at and now - closed_at > timedelta(days=int(st["lookback_days"]) + 3):
                held["too long after the closing for a first ask"] += 1
                continue
        else:
            first = _when(state.get("first"))
            if not first:
                held["the first ask was never sent"] += 1
                continue
            if now - first > timedelta(days=int(st["reminder_by_days"]) + 2):
                held["past the reminder window"] += 1
                continue
        try:
            rec = crm.record(it["record_uuid"])
        except Exception as exc:  # noqa: BLE001
            held["the record could not be read (%s)" % str(exc)[:40]] += 1
            continue
        if not rec or not rec.get("uuid"):
            held["the record is gone"] += 1
            continue
        if lanes.status_of(rec) not in closed:
            held["the record no longer reads closed"] += 1
            continue
        judged = dict(rec, status=None)
        owner = rec.get("owner") or {}
        if it.get("medium") == "sms":
            custom = _custom(crm, it["record_uuid"])
            if not has_consent(rec, custom, st["text_consent_tags"], st["text_consent_fields"]):
                held["the texting permission is no longer on the record"] += 1
                continue
            v = ctx.verdict(judged, "text", lane="lead")
            if not v.ok:
                held[v.reason()] += 1
                continue
            if it.get("to") not in {n["number"] for n in v.numbers}:
                held["the number is no longer one a text may use"] += 1
                continue
        else:
            v = ctx.verdict(judged, "email", lane="lead")
            if not v.ok:
                held[v.reason()] += 1
                continue
            if it.get("to") not in emails_of(owner):
                held["the email is no longer on the record"] += 1
                continue
        bad = [str(f) for f in compliance.blocking(compliance.check(it.get("text") or "", "review_request",
                                                                   extra={"medium": it.get("medium") or "sms"}))]
        if bad:
            held["the ask no longer passes its copy check (%s)" % bad[0][:60]] += 1
            continue
        kept.append(it)
    if not commit:
        return {"batch": b["id"], "dry": True, "sent": len(kept), "of": len(b["items"]), "would_hold": dict(held)}
    stamp = now.isoformat(timespec="seconds")
    lines, by = [], Counter()
    for it in kept:
        by["to send by text" if it["medium"] == "sms" else "to send by email"] += 1
        lines += ["%s, %s ask, by %s to %s" % (it.get("first_name") or "the seller", it["step"],
                                                "text" if it["medium"] == "sms" else "email", it["to"])]
        if it.get("subject"):
            lines.append("Subject: %s" % it["subject"])
        lines += [it["text"], ""]
        state = ask_state(it["seller_key"])
        state[it["step"]] = stamp
        state["medium"], state["record"] = it["medium"], it["record_uuid"]
        history.kv_set("seo:ask:%s" % it["seller_key"], json.dumps(state))
        history.kv_set("seo:ask_rec:%s" % it["record_uuid"], it["seller_key"])
        ledger.event(ctx.run_id, st_obj.id, it["record_uuid"], "review_request",
                     {"step": it["step"], "medium": it["medium"]}, now=now, tz=pol.tz)
    path = _out_file("review_request", b["id"], lines) if lines else ""
    ledger.batch_set(b["id"], "sent" if kept else "held", {"handed": len(kept), "held": dict(held), "file": path})
    first = kept[0] if kept else None
    if first:
        said = ("send each one from the company's own phone or inbox; nothing was sent by the team. The first: %s, by %s "
                "to the %s ending %s" % (first.get("first_name") or "the seller", "text" if first["medium"] == "sms" else "email",
                                        "number" if first["medium"] == "sms" else "address",
                                        first["to"][-4:] if first["medium"] == "sms" else first["to"].split("@")[-1]))
    else:
        said = "nothing passed the checks, so nothing was handed over"
    return {"batch": b["id"], "sent": len(kept), "of": len(b["items"]), "results": dict(by), "held": dict(held),
            "file": path, "problems": out.problems, "next": said}
