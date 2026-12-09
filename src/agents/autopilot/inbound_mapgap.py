"""The map gap stage (Scout, kind mapgap) and the helpers the map_gap workflow shares.

Once a month: the three businesses above us on Google Maps for the money searches, compared with us on about
thirty checks, the action plan that copies only what all three do, the dashboard, and what moved since last
month. src/inbound/mapgap.py does the work; this module picks the settings, the sources and the money.

Plan mode spends nothing: it says which searches and dollars a run would spend and when the last run was. A
live run pays only through its Ctx (the stage's and the autopilot's day caps): SerpApi through the inbound
searcher, DataForSEO through its own hooks capped at max_usd, the model booked to the inbound day cap. It
writes nothing to any account. The top three actions go out as the team's work (the board), never as a fix
anything makes on its own.
"""
from __future__ import annotations

import difflib
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import inbound_seo as seo
from . import ledger
from .stages import Ctx

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import history, mapgap, spendcap  # noqa: E402
from inbound import serp as serp_mod  # noqa: E402

STAGE_ID = "inbound_map_gap"
# The registry line this module hands back (agents/autopilot/registry.py EXTRA). The selftest registers it
# itself until it is merged.
KINDS = {"mapgap": ("inbound_mapgap", "run_mapgap", "paid", False, True)}
DEFAULTS = {"keywords": [], "max_usd": 0.50, "directories": True, "ai_check": True, "nearby": True, "max_searches": 16}

# Stand-ins the selftest sets. None means the real thing, built from the environment.
SERP = None          # a serp.SerpApi (or a fake with the same methods)
DFS = None           # a dataforseo.Client; False means "not connected"
CRAWL = None         # crawl(site) -> audit dict
SPEED = None         # speed(url) -> (score, why)
ASK = None           # ask(engine, prompt) -> {text, urls, usd}
OWN = None           # our own listing's facts; {} means "the Business Profile API is not connected"
CRAWL_DELAY = None   # seconds between crawled pages (the selftest sets 0)


def settings(st) -> dict:
    """The defaults with the block's settings laid over them; st may be None (an ask before the stage is in
    the playbook)."""
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS.items()}
    for k in list(out):
        v = st.get(k) if st is not None and hasattr(st, "get") else None
        if v is not None:
            out[k] = v
    return out


def _place_ok(x) -> bool:
    if not isinstance(x, dict) or not str(x.get("name") or "").strip():
        return False
    try:
        return -90 <= float(x.get("lat")) <= 90 and -180 <= float(x.get("lng")) <= 180
    except (TypeError, ValueError):
        return False


def block_problems(st) -> list[str]:
    """What is wrong with an inbound_map_gap block, in the playbook checker's words. A near-miss typo fails
    (a mistyped max_usd must not quietly become 0.50)."""
    if str(getattr(st, "kind", "") or "") != "mapgap":
        return []
    sid = getattr(st, "id", "") or "this stage"
    out: list[str] = []

    def say(text: str) -> None:
        out.append("stage %s: %s" % (sid, text))

    known = set(DEFAULTS)
    params = dict(getattr(st, "params", {}) or {})
    for k in params:
        if k in known or k in seo.GENERIC:
            continue
        near = difflib.get_close_matches(k, sorted(known | seo.GENERIC), n=1, cutoff=0.75)
        if near:
            say("%r is not a setting; did you mean %s?" % (k, near[0]))
    v = params.get("keywords")
    if v is not None and (not isinstance(v, list) or len(v) > 5 or any(not isinstance(x, str) or not x.strip() for x in v)):
        say("keywords must be a list of up to 5 searches (empty: the keyword map's money searches)")
    v = params.get("max_usd")
    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= float(v) <= 5):
        say("max_usd must be a number from 0 to 5 (the dollars of DataForSEO one run may spend)")
    for k in ("directories", "ai_check"):
        v = params.get(k)
        if v is not None and not isinstance(v, bool):
            say("%s must be true or false" % k)
    v = params.get("nearby")
    if v is not None and not isinstance(v, bool):
        if not isinstance(v, list) or len(v) > mapgap.MAX_NEARBY or not all(_place_ok(x) for x in v):
            say("nearby must be true, false or a list of up to 5 places, each with a name, lat and lng")
    v = params.get("max_searches")
    if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 100):
        say("max_searches must be a whole number from 1 to 100")
    return out


# ---------------------------------------------------------------------- the sources and the money
def serp_for(label: str, max_searches: int, allow: bool):
    """(a SerpApi client, its counter). allow False: saved answers only, every new search refused (a dry box)."""
    if allow:
        cb = spendcap.searcher(label, max_searches)
    else:
        def cb(engine: str, usd: float) -> None:
            raise serp_mod.SearchBudget("this box does not spend on searches (dry); only saved answers were read")
        cb.count = {"n": 0}          # type: ignore[attr-defined]
    if SERP is not None:
        SERP.on_search = cb
        return SERP, cb
    return serp_mod.SerpApi(cache_dir=history.files_dir("serp_cache"), on_search=cb), cb


def dfs_for(label: str, max_usd: float, allow: bool):
    """A DataForSEO client capped at max_usd for the run and at the team's day caps, or None (not allowed to
    spend, or not set up: the free path)."""
    if not allow:
        return None
    if DFS is not None:
        return DFS or None
    from inbound import dataforseo
    on_call, on_cost = spendcap.dataforseo_hooks(label)
    return dataforseo.client(max_usd=max_usd, on_call=on_call, on_cost=on_cost)


def dfs_ready() -> bool:
    if DFS is not None:
        return bool(DFS)
    from inbound import dataforseo
    return dataforseo.ready()


def serp_ready() -> bool:
    return SERP is not None or bool(os.environ.get("SERPAPI_KEY"))


def ai_model(allow: bool) -> str:
    """The web-searching model the AI answers check uses, when this run may pay for it."""
    if not allow or not os.environ.get("OPENROUTER_API_KEY"):
        return ""
    try:
        import model_registry
        return model_registry.model("ai_visibility")
    except Exception:  # noqa: BLE001  (no model file is no model check, never a failure)
        return ""


def own_ready(p: dict) -> bool:
    if OWN is not None:
        return bool(OWN)
    try:
        from inbound import gbp
        return bool(gbp.ready(p, seo.google())[0])
    except Exception:  # noqa: BLE001
        return False


def own_listing(p: dict) -> dict | None:
    """Our own listing from the Business Profile API when it is connected, read with gbp_audit's readers."""
    if OWN is not None:
        return OWN or None
    try:
        from inbound import gbp, reviews
        from ..workflows.gbp_audit import facts_of
        g = seo.google()
        ok, _why = gbp.ready(p, g)
        if not ok:
            return None
        acct, loc = gbp.ids(p)
        res = gbp.location(loc, google=g)
        if not res.get("ok"):
            return None
        info = gbp.describe_location(res["location"])
        rv = gbp.reviews(acct, loc, google=g, max_pages=2)
        rvd = ({"rows": reviews.from_gbp(rv["reviews"]), "count": rv.get("total"), "average": rv.get("average")}
               if rv.get("ok") else None)
        f = facts_of({"info": info, "reviews": rvd})
        return {"source": "the Business Profile API", "title": f.get("title"), "categories": f.get("categories") or [],
                "description": f.get("description"), "hours": f.get("hours"), "website": f.get("website"),
                "phone": f.get("phone"), "rating": f.get("rating"), "reviews": f.get("reviews"),
                "review_rows": f.get("review_rows"), "place_id": info.get("place_id") or ""}
    except Exception:  # noqa: BLE001  (the API down leaves the public listing to answer)
        return None


def last_grid(keyword: str) -> dict | None:
    try:
        return history.last_grid(keyword)
    except Exception:  # noqa: BLE001
        return None


def plan_for(p: dict, st: dict, keywords: list[str], allow: bool = True) -> dict:
    near = mapgap.nearby_places(p, st["nearby"])
    return mapgap.plan(p, keywords=keywords, dfs_ready=dfs_ready(), serp_ready=serp_ready(),
                       ai_model=bool(os.environ.get("OPENROUTER_API_KEY")), directories=bool(st["directories"]),
                       ai_check=bool(st["ai_check"]), nearby=len(near), nearby_points=any(x.get("point") for x in near),
                       own_api=own_ready(p), usd_per_search=seo.usd_per_search(), max_searches=int(st["max_searches"]))


def engine_run(p: dict, st: dict, keywords: list[str], *, serp, dfs, model: str, named=None, fresh: bool = False,
               now=None, allowed: bool = True, next_check: str = "") -> dict:
    """One run through the engine with this install's stand-ins and settings. next_check is the day a schedule
    runs it again; an ask leaves it empty and the run suggests a month on."""
    return mapgap.run(p, serp=serp if (serp is not None and serp.ready()) else None, dfs=dfs, keywords=keywords,
                      rivals=named or None, nearby=st["nearby"], directories=bool(st["directories"]),
                      ai_check=bool(st["ai_check"]), ai_model=model, own=own_listing(p), crawl=CRAWL, speed=SPEED,
                      ask=ASK, fresh=fresh, crawl_delay=0.6 if CRAWL_DELAY is None else float(CRAWL_DELAY), now=now,
                      prev=mapgap.latest(keywords[0]), allowed=allowed, max_searches=int(st["max_searches"]),
                      next_check=next_check or None)


def next_run(stage, now=None, tz: str = "") -> str:
    """The day this stage's own schedule runs it next (YYYY-MM-DD, business local), or "" when it has no
    schedule that parses. Read from the playbook block, so a changed schedule moves the date with it."""
    from .. import scheduler  # local: the scheduler imports store
    when = now or datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    best = None
    for s in list(getattr(stage, "schedule", None) or []):
        try:
            slots = scheduler.next_slots(scheduler.parse(str(s), tz or ""), when, 1)
        except scheduler.ScheduleError:
            continue
        if slots and (best is None or slots[0] < best):
            best = slots[0]
    return best.date().isoformat() if best else ""


def keywords_for(p: dict, st: dict) -> list[str]:
    return [str(k).strip() for k in (st.get("keywords") or []) if str(k).strip()] or mapgap.money_keywords(p, 3)


# ---------------------------------------------------------------------- the stage
def run_mapgap(ctx: Ctx) -> None:
    st = settings(ctx.stage)
    out = ctx.out
    p = seo.load_profile()
    gap = seo.profile_gap(p, ("business lat/lng or service_area.center",))
    if gap:
        out.problem("no map gap: %s" % gap)
        return
    if mapgap.spot(p) is None:
        out.problem("no map gap: the business lat and lng (or service_area.center) has not been set up in the inbound "
                    "profile, so there is no spot to search from")
        return
    keywords = keywords_for(p, st)
    pl = plan_for(p, st, keywords)
    last = mapgap.latest()
    out.found = len(keywords)
    when = ("last run %s" % mapgap.short_day(last.get("date") or "")) if last else "never run yet"
    if not ctx.live:
        out.would_usd = pl["total_usd"]
        out.head = "Would compare us with the three businesses above us on Google Maps for %s: %s." % (
            mapgap.join_list(["'%s'" % k for k in keywords]), mapgap.plan_head(pl))
        for line in pl["lines"][:9]:
            out.line(line)
        out.line("The map gap was %s." % when)
        return
    est = pl["total_usd"]
    ok, why = ctx.budget(est)
    if not ok:
        out.problem("no map gap this run: it would pass the %s" % why)
        return
    ctx.reserve(est)
    serp, _cb = serp_for(ctx.stage.id, int(st["max_searches"]), True)
    dfs = dfs_for(ctx.stage.id, float(st["max_usd"]), True)
    try:
        run_ = engine_run(p, st, keywords, serp=serp, dfs=dfs, model=ai_model(True), now=ctx.now,
                          next_check=next_run(ctx.stage, ctx.now, getattr(ctx.policy, "tz", "") or ""))
    except ValueError as exc:
        ctx.settle(est, 0.0, "map gap")
        out.problem("no map gap: %s" % exc)
        return
    cost = run_["cost"]
    if cost.get("model_usd"):
        spendcap.book(float(cost["model_usd"]))
    actual = float(cost.get("total_usd") or 0.0)
    ctx.settle(est, actual, "map gap, %d searches, $%.2f of DataForSEO" % (cost["serpapi_searches"], cost["dataforseo_usd"]))
    if ctx.live and actual > 0:
        ledger.event(ctx.run_id, ctx.stage.id, "", "map gap", {"searches": cost["serpapi_searches"],
                                                               "dataforseo_usd": cost["dataforseo_usd"],
                                                               "model_usd": cost["model_usd"]},
                     usd=actual, now=ctx.now, tz=ctx.policy.tz)
    if not any(m.get("rows") for m in run_["map"]):
        why_not = next(iter((run_.get("search_errors") or {}).values()), "") or "no places came back"
        out.problem("the map gap could not read the map (%s)" % str(why_not)[:140])
        return
    mapgap.save(run_)
    files = seo.stage_files(ctx)
    mapgap.write_files(run_, files, last_grid(run_["main_keyword"]))
    out.acted = 1
    out.head = run_["verdict"]
    for m in run_["moved"][:4]:
        out.line(m)
    top = mapgap.top_actions(run_)
    for i, a in enumerate(top, 1):
        out.problem("Map gap, step %d of %d: %s Done when: %s." % (i, len(top), a["text"], a["done_when"]))
    out.line("Dashboard: %s" % seo.link(ctx.task_id, files / "map_gap.html"))
    out.line(("%s %s" % (mapgap.cost_line(cost), mapgap.next_line(run_))).strip())
