"""Scout's link building (the inbound team, 2026-12-07): three stage kinds, the release of the link_outreach batch,
and the helpers Scout's two link workflows share (agents/workflows/link_prospects.py, link_outreach.py).

    kind           stage id (team/autopilot.yaml)   what one run does
    linkreplies    inbound_link_replies             new replies to the link campaigns read from Instantly, sorted by
                                                    word rules, written to the link ledger, said on the board
    linkwatch      inbound_link_watch               each prospect that said yes, replied, won, or was written to
                                                    more than 14 days ago: its page read once for a link to us
    linkprospects  inbound_link_prospects           the link prospect sweep (round 4, sweep() below, the same one
                                                    link_prospects runs on an ask): Google searches for every
                                                    searched kind (local sponsor pages and contributor sites
                                                    among them), the pages AI answers cite, and the links the
                                                    three rivals share (DataForSEO); plan mode spends nothing and
                                                    says what it would search and spend

Rules that cut across them:
  * Nothing leaves this module on its own. The outreach emails are a link_outreach batch the link_outreach
    workflow stages; a named person releases it, on a live box only (release() below refuses anywhere else),
    and only then does Instantly get a campaign, leads and an activation. Inboxes come only from the profile's
    links.sending_accounts or INBOUND_LINK_ACCOUNTS, never the homeowner campaign's, and a release refuses when
    a link inbox also sends an active homeowner campaign (unless links.share_inboxes). No postal address in
    the profile or COLD_EMAIL_ADDRESS: nothing stages (CAN-SPAM).
  * Replies come to Scout's board (marketing), never to the text leads channel and never to DataSift: the
    homeowner reply watcher (cold_email/replies.py) passes over every link reply (cold_email/linkreplies.py).
  * The link ledger (inbound/linkoutreach.py) is the team's own record, like the autopilot's facts: the link
    check writes it in plan mode too. Every other write waits for a live run. Both kinds run only on the
    install home.json names as cold email's home (coldstate.py).
  * A prospect is offered one real, live page and never money, a product, a service or a swap for a link
    (Google's spam policies). Sponsorships and associations cost money: they are the owner's call.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .. import config, store
from . import ledger
from .stages import Ctx

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
_COLD_EMAIL = SRC / "cold_email"

from inbound import aivis, history, links, nap, spendcap  # noqa: E402
from inbound import linkoutreach as lo  # noqa: E402
from inbound import profile as prof  # noqa: E402
from inbound.serp import SearchBudget, SearchError  # noqa: E402

# Stand-ins the tests set. None means the real thing, built from the environment.
INSTANTLY = None      # an Instantly client (cold_email/instantly.py's shape)
ZEROBOUNCE = None     # a ZeroBounce client (cold_email/zerobounce.py's shape)
FETCH = None          # fetch(url) -> (status, html, final url)
PROFILE = None        # the business profile
TZ = None             # the business's time zone (the playbook's otherwise)
DFS = None            # a DataForSEO client (inbound/dataforseo.py's shape); None: the real one when it is set up

# The registry lines this module hands back (agents/autopilot/registry.py EXTRA). The selftest registers them
# itself until they are merged.
KINDS = {
    "linkreplies": ("inbound_links", "run_linkreplies", "free", False, False),
    "linkwatch": ("inbound_links", "run_linkwatch", "free", False, False),
    "linkprospects": ("inbound_links", "run_linkprospects", "paid", False, True),
}
STAGE_IDS = {"linkreplies": "inbound_link_replies", "linkwatch": "inbound_link_watch",
             "linkprospects": "inbound_link_prospects"}
PROSPECT_STAGE = "inbound_link_prospects"      # its block holds the sweep's settings for an ask too
OUTREACH_STAGE = "inbound_link_outreach"       # the stage a link_outreach batch is stamped with (no such stage runs)
BATCH_KIND = "link_outreach"
ZB_USD = 0.008                                  # ZeroBounce, a check
ZB_DROP = {"invalid", "spamtrap", "abuse"}
ZB_ROLE_OK = {"role_based", "role_based_catch_all"}
SOURCES = ("search", "rivals", "citations")    # search covers every searched kind, sponsors and contributors too
DFS_TASK_USD, DFS_ROW_USD = 0.024, 0.000036     # DataForSEO Backlinks, a live task and a row (COSTS.md, 2026-12-07)
INTERSECTION_ROWS = 100                         # rows asked of each rival pair's domain intersection
SHARED_READS, CITED_READS = 15, 12              # at most this many rival-shared sites and cited pages read a run

DEFAULTS = {"linkreplies": {"max_campaigns": 8},
            "linkwatch": {"max_checks": 60, "sent_days": 14, "window_days": 180},
            "linkprospects": {"max_searches": 30, "max_pages": 60, "max_usd": 0.5, "contributor_per_month": 2,
                              "sources": list(SOURCES), "citation_days": 30, "ai_mode_questions": 3}}
GENERIC = {"daily_usd", "max_records", "lane", "gate_allow", "fast_lane", "slack", "covers", "read_fields"}
INTS = {"max_campaigns": (1, 8), "max_checks": (1, 500), "sent_days": (1, 90), "window_days": (15, 730),
        "max_searches": (1, 200), "max_pages": (1, 400), "contributor_per_month": (0, 10), "citation_days": (1, 120),
        "ai_mode_questions": (0, 10)}
FLOATS = {"max_usd": (0.0, 5.0)}


def settings(st, kind: str = "") -> dict:
    kind = kind or str(getattr(st, "kind", "") or "")
    out = dict(DEFAULTS.get(kind) or {})
    for k in list(out):
        v = st.get(k) if st is not None and hasattr(st, "get") else None
        if v is not None:
            out[k] = v
    return out


def block_problems(st) -> list[str]:
    """What is wrong with a block, in the playbook checker's words (a near-miss typo fails)."""
    kind = str(getattr(st, "kind", "") or "")
    if kind not in DEFAULTS:
        return []
    sid = getattr(st, "id", "") or "this stage"
    out: list[str] = []
    known = set(DEFAULTS[kind])
    params = dict(getattr(st, "params", {}) or {})
    for k in params:
        if k in known or k in GENERIC:
            continue
        near = difflib.get_close_matches(k, sorted(known | GENERIC), n=1, cutoff=0.8)
        if near:
            out.append("stage %s: %r is not a setting; did you mean %s?" % (sid, k, near[0]))
    for k, v in params.items():
        if k in INTS and v is not None:
            lo_, hi = INTS[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo_ <= v <= hi:
                out.append("stage %s: %s must be a whole number from %d to %d" % (sid, k, lo_, hi))
        if k in FLOATS and v is not None:
            lo_, hi = FLOATS[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo_ <= float(v) <= hi:
                out.append("stage %s: %s must be a number from %s to %s" % (sid, k, lo_, hi))
    if kind == "linkprospects" and params.get("sources") is not None:
        bad = [s for s in words_list(params.get("sources")) if s not in SOURCES]
        if bad or not words_list(params.get("sources")):
            out.append("stage %s: sources must name some of %s" % (sid, ", ".join(SOURCES)))
    if kind == "linkwatch":
        a, b = params.get("sent_days", 14), params.get("window_days", 180)
        if isinstance(a, int) and isinstance(b, int) and not isinstance(a, bool) and not isinstance(b, bool) and b <= a:
            out.append("stage %s: window_days must be longer than sent_days" % sid)
    return out


# ---------------------------------------------------------------------- the clients and the ledger
def cold():
    """(coldstate, linkreplies, instantly, zerobounce): the cold email modules, imported by folder the way their
    own command lines import them, so there is one copy of each in the process."""
    if str(_COLD_EMAIL) not in sys.path:
        sys.path.insert(0, str(_COLD_EMAIL))
    import coldstate
    import instantly
    import linkreplies
    import zerobounce
    return coldstate, linkreplies, instantly, zerobounce


def load_profile() -> dict:
    return PROFILE if PROFILE is not None else prof.load()


def business_tz() -> str:
    if TZ:
        return TZ
    try:
        from . import policy as policy_mod
        pol = policy_mod.load()
        return str(getattr(pol, "tz", "") or "America/New_York")
    except Exception:  # noqa: BLE001  (no playbook: Eastern, the business's own)
        return "America/New_York"


def ledger_dir() -> Path:
    return Path(cold()[0].state_dir())


def ledger_file() -> Path:
    return lo.ledger_path(ledger_dir())


def read_ledger() -> dict:
    return lo.read_ledger(ledger_file())


def update_ledger(change):
    """Read, change and write the link ledger under its lock (the reply pass and the link check share it)."""
    coldstate = cold()[0]
    lock = coldstate.RunLock("links_ledger", ledger_dir())
    if not lock.acquire(wait_s=30):
        raise RuntimeError("the link ledger is busy (another run holds it)")
    try:
        led = lo.read_ledger(ledger_file())
        out = change(led)
        lo.write_ledger(led, ledger_file())
        return out
    finally:
        lock.release()


def fetch(url: str) -> tuple[int, str, str]:
    return (FETCH or links.fetch)(url)


def instantly():
    if INSTANTLY is not None:
        return INSTANTLY
    return cold()[2].Instantly()


def zerobounce():
    """A ZeroBounce client when ZEROBOUNCE_API_KEY is set, else None."""
    if ZEROBOUNCE is not None:
        return ZEROBOUNCE
    zb = cold()[3]
    try:
        zb.api_key()
    except RuntimeError:
        return None
    return zb.ZeroBounce()


def prospects_file() -> Path:
    """The newest link_prospects result, which link_outreach picks from by rank or domain."""
    return history.files_dir("links") / "prospects_latest.json"


def assets(p: dict) -> list[dict]:
    """Every live page the business can offer: the video posts and blog posts builder F's videoblog.assets()
    lists (when that module is here), then the profile's own links.assets."""
    found: list[dict] = []
    try:
        from inbound import videoblog
        found = list(videoblog.assets() or [])
    except Exception:  # noqa: BLE001  (no video-to-blog module yet: the profile's list stands alone)
        found = []
    return links.merge_assets(found, links.profile_assets(p))


def competitors(p: dict) -> list:
    """The competitors to look for on buyers lists: the newest local_competitors result in the inbound history,
    else the places the last rank grid saw, else the profile's own list."""
    try:
        snaps = history.snapshots("local_competitors")
    except Exception:  # noqa: BLE001
        snaps = []
    if snaps:
        newest = snaps[-1]
        rows = newest.get("leaders") or newest.get("competitors") or []
        got = [{"name": r.get("name"), "site": r.get("website") or r.get("site") or ""} if isinstance(r, dict) else r
               for r in rows]
        if got:
            return got
    names: list = []
    try:
        for kw in ((p.get("keywords") or {}).get("core") or [])[:2]:
            g = history.last_grid(kw)
            for v in ((g or {}).get("places") or {}).values():
                if v.get("name") and v.get("name") not in [n.get("name") for n in names]:
                    names.append({"name": v.get("name"), "site": v.get("website") or ""})
    except Exception:  # noqa: BLE001
        names = []
    return names or list(p.get("competitors") or [])


# ---------------------------------------------------------------------- the link prospect sweep (round 4)
def rivals_for(p: dict) -> tuple[list[dict], str]:
    """(the three businesses above us on the map, where they came from): the map gap (inbound.mapgap
    .latest_rivals), else the newest local_competitors snapshot, else the profile's competitors."""
    try:
        from inbound import mapgap
        rows = [r for r in (mapgap.latest_rivals() or []) if isinstance(r, dict)]
        rows.sort(key=lambda r: (links.known_number(r.get("rank")) is None, links.known_number(r.get("rank")) or 0))
    except Exception:  # noqa: BLE001  (no map gap module yet, or no run: the next source)
        rows = []
    got = [{"name": str(r.get("name") or ""), "site": str(r.get("website") or r.get("domain") or "")}
           for r in rows if isinstance(r, dict)]
    if got:
        return got[:3], "the map gap"
    try:
        snaps = history.snapshots("local_competitors")
    except Exception:  # noqa: BLE001
        snaps = []
    if snaps:
        rows = snaps[-1].get("leaders") or snaps[-1].get("competitors") or []
        got = [{"name": str(r.get("name") or ""), "site": str(r.get("website") or r.get("site") or "")}
               for r in rows if isinstance(r, dict)]
        if got:
            return got[:3], "the newest local competitors check"
    got = [c if isinstance(c, dict) else {"name": str(c), "site": ""} for c in (p.get("competitors") or [])]
    if got:
        return [{"name": str(c.get("name") or ""), "site": str(c.get("site") or c.get("website") or "")}
                for c in got][:3], "the profile's competitors"
    return [], "no rivals known yet"


def sweep_settings(block=None, inputs: dict | None = None, profile: dict | None = None) -> dict:
    """The sweep's settings: an ask's inputs, then the inbound_link_prospects block, then the profile's links block
    (max_searches, max_pages), then the defaults, each kept inside its range."""
    st = dict(DEFAULTS["linkprospects"])
    lb = (profile or {}).get("links") if isinstance((profile or {}).get("links"), dict) else {}
    for k in ("max_searches", "max_pages"):
        if lb.get(k) not in (None, ""):
            st[k] = lb[k]
    for k in DEFAULTS["linkprospects"]:
        v = block.get(k) if block is not None and hasattr(block, "get") else None
        if v is not None:
            st[k] = v
    for k, v in (inputs or {}).items():
        if k in st and v not in (None, ""):
            st[k] = v
    out = {k: number(st[k], DEFAULTS["linkprospects"][k], *INTS[k]) for k in INTS if k in st}
    try:
        out["max_usd"] = max(0.0, min(FLOATS["max_usd"][1], float(st["max_usd"])))
    except (TypeError, ValueError):
        out["max_usd"] = DEFAULTS["linkprospects"]["max_usd"]
    out["sources"] = [s for s in words_list(st["sources"]) if s in SOURCES] or list(SOURCES)
    out["kinds"] = [k for k in words_list((inputs or {}).get("kinds")) if k in links.SEARCH_KINDS]
    return out


def dfs_estimate(pairs: int, domains: int = 100) -> float:
    """DataForSEO's price for a sweep before it runs: one domain intersection a rival pair (INTERSECTION_ROWS
    rows) and one bulk rank and one bulk spam score call over the prospects' domains."""
    if not pairs and not domains:
        return 0.0
    return round(pairs * (DFS_TASK_USD + DFS_ROW_USD * INTERSECTION_ROWS)
                 + (2 * (DFS_TASK_USD + DFS_ROW_USD * max(1, domains)) if domains else 0.0), 4)


def dfs_client(label: str, max_usd: float):
    """A DataForSEO client that books every call to the inbound caps, or None when it is not set up."""
    if DFS is not None:
        return DFS
    from inbound import dataforseo
    on_call, on_cost = spendcap.dataforseo_hooks(label)
    return dataforseo.client(max_usd=max_usd, on_call=on_call, on_cost=on_cost)


def dfs_ready() -> bool:
    if DFS is not None:
        return True
    from inbound import dataforseo
    return dataforseo.ready()


def cited_from_history(now: datetime, days: int = 30) -> tuple[list[dict], str]:
    """The pages the newest AI visibility check saw cited (its summary's cited_pages) and that check's day, when
    it ran in the last `days`; ([], '') otherwise."""
    since = (now - timedelta(days=int(days))).date().isoformat()
    try:
        snaps = history.snapshots("aivis", since)
    except Exception:  # noqa: BLE001
        snaps = []
    for s in reversed(snaps):
        if s.get("cited_pages"):
            return list(s["cited_pages"]), str(s.get("day") or "")
    return [], ""


def sweep_plan(p: dict, st: dict, now: datetime | None = None) -> dict:
    """What a sweep would search, read and spend, from the playbook and the profile alone: no searcher and no
    DataForSEO client is made."""
    now = now or datetime.now(timezone.utc)
    rivals, rsrc = rivals_for(p)
    comps = competitors(p) + rivals
    qs = links.queries(p, st["kinds"] or None, competitors=comps) if "search" in st["sources"] else []
    cited, cited_day = cited_from_history(now, st["citation_days"]) if "citations" in st["sources"] else ([], "")
    ai_asks = min(st["ai_mode_questions"], st["max_searches"]) if "citations" in st["sources"] and not cited else 0
    searches = ai_asks + min(len(qs), max(0, st["max_searches"] - ai_asks))
    pairs = len(links.rival_pairs(rivals)) if "rivals" in st["sources"] else 0
    from . import inbound_seo as seo
    search_usd = round(searches * seo.usd_per_search(), 4)
    dfs_usd = min(st["max_usd"], dfs_estimate(pairs, 100)) if dfs_ready() else 0.0
    return {"searches": searches, "ai_mode_questions": ai_asks, "google_searches": searches - ai_asks,
            "search_usd": search_usd, "dfs_usd": round(dfs_usd, 4), "dfs_ready": dfs_ready(), "pairs": pairs,
            "rivals": rivals, "rival_source": rsrc, "cited": len(cited), "cited_day": cited_day,
            "max_pages": st["max_pages"], "max_usd": st["max_usd"], "usd": round(search_usd + dfs_usd, 4)}


def plan_lines(plan: dict, st: dict) -> tuple[str, list[str]]:
    """(the head, the lines) a plan-mode run or a dry ask says."""
    head = ("Would look for link prospects: %d searches (about $%.2f), up to %d pages read (free)%s." % (
        plan["searches"], plan["search_usd"], plan["max_pages"],
        (", and %d DataForSEO calls (about $%.2f, cap $%.2f)" % (plan["pairs"] + 2, plan["dfs_usd"], plan["max_usd"])
         if plan["dfs_ready"] else "")))
    lines = []
    if plan["rivals"]:
        lines.append("Rivals from %s: %s." % (plan["rival_source"], ", ".join(
            r["name"] or nap.domain(r["site"]) for r in plan["rivals"])))
    else:
        lines.append("No rivals known yet (no map gap, no local competitors check, none in the profile).")
    if "rivals" in st["sources"]:
        if not plan["dfs_ready"]:
            lines.append("The links the rivals share need DataForSEO (DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD); "
                         "every other source runs without it, and authority reads as no data.")
        elif not plan["pairs"]:
            lines.append("Fewer than two rivals have a website, so the links they share cannot be read.")
        else:
            lines.append("Links the rivals share: %d domain intersection%s, then one bulk rank and one bulk spam score "
                         "call for every prospect." % (plan["pairs"], "" if plan["pairs"] == 1 else "s"))
    if "citations" in st["sources"]:
        if plan["cited"]:
            lines.append("Pages AI answers cite: %d from the AI visibility check of %s (free)." % (
                plan["cited"], plan["cited_day"]))
        else:
            lines.append("Pages AI answers cite: no AI visibility check in the last %d days, so %d Google AI Mode "
                         "questions are asked inside the search cap." % (st["citation_days"], plan["ai_mode_questions"]))
    if "search" in st["sources"]:
        lines.append("Google searches: %d of the searched kinds, local sponsor pages and contributor sites among them "
                     "(contributors capped at %d new a month)." % (plan["google_searches"], st["contributor_per_month"]))
    return head, lines


def _ask_ai_mode(p: dict, serp, n: int) -> tuple[list[dict], int]:
    """Cited pages from Google AI Mode for the first n seller questions, inside the run's search cap."""
    rows = []
    where = aivis.location_of(p)
    own = links.our_domain(p)
    for pr in aivis.prompt_rows(p, n):
        try:
            a = aivis.ask_google_ai_mode(pr["prompt"], where, serp=serp)
        except SearchBudget:
            break
        except Exception:  # noqa: BLE001  (one question that does not answer never stops the rest)
            continue
        urls = list(dict.fromkeys(str(u).split("#", 1)[0].rstrip("/") for u in a.get("urls") or []))
        rows.append({"prompt": pr["prompt"], "avatar": pr["avatar"], "model": aivis.GOOGLE_AI_MODE, "named": False,
                     "cited": [u for u in urls if u.startswith("http") and nap.domain(u) != own]})
    return aivis.cited_pages(rows), len(rows)


def _month_key(now: datetime) -> str:
    return "links:contributors:%s" % now.strftime("%Y-%m")


def contributors_taken(now: datetime) -> list[str]:
    try:
        return list(json.loads(history.kv_get(_month_key(now), "[]") or "[]"))
    except (ValueError, TypeError):
        return []


def sweep(p: dict, st: dict, *, serp, cb, dfs=None, now: datetime | None = None, dry: bool = False,
          label: str = "link_prospects") -> dict:
    """One link prospect sweep: the searches, the pages AI answers cite, the links the rivals share, each page read
    once (robots respected), scored, one prospect a site, an asset matched, the ledger noted. dry: the searcher
    answers from its cache only (a refused search is passed over, never paid) and no DataForSEO call is made.
    Returns everything the workflow and the stage say and write."""
    now = now or datetime.now(timezone.utc)
    today = now.date()
    sources = st["sources"]
    comps = competitors(p)
    rivals, rival_source = rivals_for(p)
    exclude = comps + rivals
    own = links.our_domain(p)
    notes: list[str] = []
    problems: list[str] = []
    robots: dict = {}
    get = FETCH or links.fetch

    # --- the pages AI answers cite (free from the AI visibility check; else a few AI Mode questions)
    cited, cited_day, ai_asks = [], "", 0
    if "citations" in sources:
        cited, cited_day = cited_from_history(now, st["citation_days"])
        if not cited and st["ai_mode_questions"] > 0 and not dry and serp.ready():
            cited, ai_asks = _ask_ai_mode(p, serp, min(st["ai_mode_questions"], st["max_searches"]))
    # --- the searches
    qs = links.queries(p, st["kinds"] or None, competitors=exclude) if "search" in sources else []
    where = links.search_location(p)
    answers, stopped, errors, uncached = [], "", [], 0
    for q in qs[:max(0, st["max_searches"] - ai_asks)]:
        try:
            answers.append((q, serp.google(q["q"], location=where, num=10)))
        except SearchBudget as exc:
            if dry:
                uncached += 1
                continue
            stopped = str(exc)
            break
        except SearchError as exc:
            errors.append(str(exc)[:120])
    from . import inbound_seo as seo
    n, search_usd = seo.searches_cost(serp, cb)
    cands, dropped = links.candidates(answers, p, competitors=exclude)
    cites, cite_dirs, cite_dropped = links.citation_candidates(cited, p, competitors=exclude)
    dropped += cite_dropped
    # --- the links the rivals share, and every prospect's authority (DataForSEO)
    shared, shared_dirs, pairs = [], [], links.rival_pairs(rivals)
    dfs_note = ""
    if "rivals" in sources:
        if dfs is None:
            dfs_note = ("The links the rivals share need DataForSEO (DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD); "
                        "the rest ran without it." if not dry else
                        "The links the rivals share were not read: this box does not spend on an ask (dry).")
        elif not pairs:
            dfs_note = "Fewer than two rivals have a website, so the links they share could not be read."
        else:
            pair_rows = []
            for a, b in pairs:
                try:
                    pair_rows.append(((a, b), dfs.domain_intersection([a, b], exclude=[own] if own else [],
                                                                      limit=INTERSECTION_ROWS)))
                except Exception as exc:  # noqa: BLE001  (Budget or DataForSEOError: what was read stands)
                    notes.append("DataForSEO stopped the rival comparison (%s)." % str(exc)[:120])
                    break
            shared, shared_dirs, s_dropped = links.shared_candidates(pair_rows, rivals, p, competitors=comps)
            dropped += s_dropped
            if pair_rows and not any(r.get("nofollow_share") is not None for r in shared + s_dropped):
                notes.append("The nofollow share could not be measured (the domain intersection does not report it); "
                             "the rel of each link found on a page is shown instead.")
    every = cands + cites + shared
    authority_note = "" if dfs is not None else (
        "no data (a dry ask makes no DataForSEO call)" if dry else "no data (DataForSEO is not set up)")
    if dfs is not None and every:
        doms = sorted({r["domain"] for r in every if r.get("domain")})[:1000]
        ranks, spam = {}, {}
        try:
            ranks = dfs.bulk_ranks(doms)
            spam = dfs.bulk_spam_scores(doms)
        except Exception as exc:  # noqa: BLE001
            notes.append("DataForSEO did not give every authority (%s); those read as no data." % str(exc)[:120])
        links.set_authority(every, ranks, spam)
    for group in (cands, cites, shared):
        for r in list(group):
            s = links.known_number(r.get("spam_score"))
            if s is not None and s > links.SPAM_SCORE_MAX:
                r["excluded"] = "spam score %d (over %d)" % (s, links.SPAM_SCORE_MAX)
                dropped.append(r)
                group.remove(r)
    # --- the reads: one queue a source, taken in turn, inside the page cap
    pages = {"n": 0}
    unread = 0
    read: list[dict] = []
    page_errors: list[str] = []

    def page(url: str) -> tuple[int, str, str, str]:
        status, html, final, why = links.polite_fetch(url, get, robots)
        if not why:
            pages["n"] += 1                   # a page robots.txt keeps us off is never read, so never counted
        return status, html, final, why

    def contacts(c: dict, html: str, final: str) -> None:
        if c.get("excluded") or c.get("kind") not in links.EMAIL_KINDS or c.get("contacts") or pages["n"] >= st["max_pages"]:
            return
        cp = links.contact_page(html, final or c["url"])
        if cp:
            s2, h2, f2, _why = page(cp)
            if s2 and s2 < 400:
                for ct in links.contacts_from(h2, f2 or cp, own_domain=own):
                    ct["on_page"] = False
                    c["contacts"].append(ct)

    def read_search(c: dict) -> None:
        status, html, final, why = page(c["url"])
        if why:
            c["fetched"], c["excluded"] = True, why
            return
        links.screen(c, html, p, status=status, final_url=final, competitors=exclude)
        if c["kind"] == "community" and not c["excluded"]:
            _sponsor(c, html, final or c["url"])
        contacts(c, html, final)

    def _sponsor(c: dict, html: str, url: str) -> None:
        home = "%s://%s/" % (urlsplit(url).scheme or "https", urlsplit(url).netloc)
        home_html = html
        if links._norm_url(url) != links._norm_url(home) and pages["n"] < st["max_pages"]:
            s1, h1, _f1, _w1 = page(home)
            home_html = h1 if s1 and s1 < 400 else ""
        sitemap = []
        if pages["n"] < st["max_pages"]:
            s2, h2, _f2, _w2 = page(home + "sitemap.xml")
            sitemap = links.sitemap_urls(h2) if s2 and s2 < 400 else []
        found = links.sponsor_pages(home_html, home, sitemap)
        if not found["donate"] and links.DONATE_RX.search(links.parse(html).text):
            found["donate"] = c["url"]
        ok = None
        if found["supporters"]:
            if links._norm_url(found["supporters"]) == links._norm_url(c["url"]):
                ok = links.supporters_listed(html, c["url"])
            elif pages["n"] < st["max_pages"]:
                s3, h3, f3, _w3 = page(found["supporters"])
                ok = bool(s3 and s3 < 400) and links.supporters_listed(h3, f3 or found["supporters"])
                if ok and not found["donate"] and links.DONATE_RX.search(links.parse(h3).text):
                    found["donate"] = found["supporters"]
        c["donate_page"], c["supporters_page"] = found["donate"], found["supporters"]
        c["excluded"] = links.sponsor_verdict(found, ok)

    def read_cited(c: dict) -> None:
        status, html, final, why = page(c["url"])
        if why:
            c["fetched"], c["excluded"] = True, why
            return
        links.screen(c, html, p, status=status, final_url=final, competitors=exclude)
        links.citation_screen(c, html, p, today=today)
        contacts(c, html, final)

    def read_shared(c: dict) -> None:
        status, html, final, why = page(c["url"])
        if why or not status or status >= 400:
            c["fetched"], c["excluded"] = True, why or ("the site did not load (status %d)" % status if status
                                                        else "the site did not answer")
            return
        base = final or c["url"]
        home = links.parse(html)
        c["title"] = home.title[:200]          # what a search result would show: the site's own front page
        c["snippet"] = home.text[:400]
        hit = links.find_rival_link(html, base, c["rival_domains"])
        carry_html, carry_url = html, base
        if not hit and pages["n"] < st["max_pages"]:
            for u in links.likely_pages(html, base, limit=1):
                s2, h2, f2, w2 = page(u)
                if w2 or not s2 or s2 >= 400:
                    continue
                hit = links.find_rival_link(h2, f2 or u, c["rival_domains"])
                if hit:
                    carry_html, carry_url = h2, f2 or u
        c["evidence_page"] = carry_url if hit else ""
        c["evidence"] = {"rivals": c["rivals"], "page": carry_url if hit else "",
                         "rel": (hit or {}).get("rel", ""), "words": (hit or {}).get("anchor", "")}
        kind, skip = links.type_shared(c, carry_html, rel=(hit or {}).get("rel", ""),
                                       link_words=(hit or {}).get("anchor", ""))
        c["kind"] = kind or "resource_page"
        links.screen(c, carry_html, p, status=200, final_url=carry_url, competitors=exclude)
        if skip:
            c["excluded"] = skip
        if kind == "community" and not c["excluded"]:
            # The page that carries the rivals' links is the supporters page; a sponsor page still needs its
            # donate or sponsor page too, from the front page's own links.
            found = dict(links.sponsor_pages(html, base, []), supporters=carry_url)
            c["donate_page"], c["supporters_page"] = found["donate"], carry_url
            c["excluded"] = links.sponsor_verdict(found, links.supporters_listed(carry_html, carry_url))
        contacts(c, carry_html, carry_url)

    queues = [(cands, read_search), (shared[:SHARED_READS], read_shared), (cites[:CITED_READS], read_cited)]
    unread += max(0, len(shared) - SHARED_READS) + max(0, len(cites) - CITED_READS)
    idx = [0, 0, 0]
    while any(idx[i] < len(q) for i, (q, _f) in enumerate(queues)):
        for i, (q, fn) in enumerate(queues):
            if idx[i] >= len(q):
                continue
            c = q[idx[i]]
            idx[i] += 1
            if pages["n"] >= st["max_pages"]:
                unread += 1
                continue
            try:
                fn(c)
                c.update(links.score(c, p))
            except Exception as exc:  # noqa: BLE001  (one page the reader trips on never ends a sweep whose searches are paid)
                c["excluded"] = "the page could not be read (%s)" % type(exc).__name__
                page_errors.append("%s: %s" % (c.get("domain") or c.get("url") or "a page", str(exc)[:80]))
                c.setdefault("score", 0)
            read.append(c)
    # --- contributors past this month's cap wait; one prospect a site; an asset each
    taken = contributors_taken(now)
    new_contrib = links.cap_contributors(read, taken=taken, cap=st["contributor_per_month"])
    if new_contrib:
        try:
            history.kv_set(_month_key(now), json.dumps(sorted(set(taken + new_contrib))))
        except Exception:  # noqa: BLE001
            pass
    kept = links.per_domain(read)
    offer = assets(p)
    try:
        led = read_ledger()
        ledger_problem = ""
    except lo.LedgerError as exc:
        led, ledger_problem = lo.empty_ledger(), str(exc)
    for c in kept:
        if c.get("excluded"):
            c["why"] = links.why_line(c)
            continue
        c["asset"], c["needs"] = links.match_asset(c, offer, p)
        c["why"] = links.why_line(c)
        block = lo.domain_block(led, c.get("domain") or "", now)
        if block:
            c["why"] += "; %s" % block
    ranked = links.rank(kept)
    workable = [c for c in ranked if not c.get("excluded")]
    to_note = [c for c in workable if c.get("kind") in links.EMAIL_KINDS and c.get("contact")]
    if ledger_problem:
        problems.append("could not read the link ledger, so nothing was written to it (%s)" % ledger_problem[:120])
    elif to_note:
        def change(led2: dict) -> None:
            for c in to_note:
                lo.note(led2, c["contact"]["email"], status="needs_asset" if c.get("needs") else "found",
                        prospect_id=c["id"], domain=c["domain"], url=c.get("final_url") or c["url"], kind=c["kind"],
                        asset_url=(c.get("asset") or {}).get("url") or "", name=c["contact"].get("name") or "",
                        found_at=lo.now_iso(now))
        try:
            update_ledger(change)
        except Exception as exc:  # noqa: BLE001  (the list still stands; the ledger catches up next run)
            problems.append("could not write the link ledger (%s)" % str(exc)[:120])
    if page_errors:
        one = len(page_errors) == 1
        notes.append("%d page%s could not be read and %s set aside (%s)." % (
            len(page_errors), "" if one else "s", "was" if one else "were", "; ".join(page_errors[:3])))
    if stopped:
        problems.append("the searches stopped early: %s" % stopped[:160])
    if qs and not answers and not dry and (errors or stopped):
        problems.append("the searches could not be read (%s)" % (stopped or errors[0])[:160])
    dfs_calls = len(getattr(dfs, "calls", []) or []) if dfs is not None else 0
    dfs_usd = round(float(getattr(dfs, "spent", 0.0) or 0.0), 4) if dfs is not None else 0.0
    return {"ranked": ranked, "workable": workable, "dropped": dropped, "pages": pages["n"], "unread": unread,
            "searches": n, "search_usd": search_usd, "dfs_calls": dfs_calls, "dfs_usd": dfs_usd,
            "usd": round(search_usd + dfs_usd, 4), "uncached": uncached, "ai_asks": ai_asks, "cited": len(cited),
            "cited_day": cited_day, "rivals": rivals, "rival_source": rival_source, "pairs": len(pairs),
            "shared": shared, "shared_dirs": shared_dirs, "cite_dirs": cite_dirs, "dfs_note": dfs_note,
            "authority_note": authority_note, "notes": notes, "problems": problems, "errors": errors,
            "page_errors": len(page_errors), "new_contributors": new_contrib, "contributors_this_month": sorted(set(taken + new_contrib)),
            "dry": dry, "answers": len(answers)}


FIELDS = ["rank", "kind", "score", "site", "page", "contact", "asset", "why", "source", "authority", "spam_score",
          "route", "evidence"]


def _contact_text(c: dict | None) -> str:
    if not c:
        return ""
    who = c.get("name") or ""
    role = c.get("role") or ""
    return "%s%s%s" % (("%s, " % who) if who else "", c["email"], (" (%s)" % role) if role else "")


def _evidence_text(c: dict) -> str:
    ev = c.get("evidence") or {}
    bits = []
    if c.get("kind") == "community":
        bits.append("donate page %s; supporters page %s" % (c.get("donate_page") or "not found",
                                                            c.get("supporters_page") or "not found"))
    if c.get("source") == "rivals":
        page = ev.get("page") or "the page carrying the link was not found on its home page or one sponsor or resource page"
        bits.append("links to %s on %s%s" % (links.and_list(c.get("rivals") or []), page,
                                            (" (%s)" % ev["rel"]) if ev.get("rel") and ev.get("rel") != "none" else ""))
    if c.get("source") == "ai answers":
        if c.get("question"):
            bits.append('cited for "%s"' % c["question"])
        if c.get("on_it"):
            bits.append('names us: "%s"' % c["on_it"][:160])
    return "; ".join(bits)


def _sponsor_text(c: dict) -> str:
    """A local sponsor page in a few words: the place it names, what it serves, the rivals it already thanks."""
    bits = [c.get("near") or "", ("serves %s" % links.and_list(c.get("fit") or [])) if c.get("fit") else ""]
    if c.get("rivals"):
        bits.append("already thanks %s" % links.and_list(c["rivals"]))
    return ", ".join(b for b in bits if b) or links.LABEL["community"]


def _row(c: dict) -> dict:
    a = c.get("asset") or {}
    return {"rank": c.get("rank"), "kind": c.get("kind"), "score": c.get("score"), "site": c.get("domain"),
            "page": c.get("final_url") or c.get("url"), "contact": _contact_text(c.get("contact")),
            "asset": a.get("url") or (("needs: %s" % c["needs"]) if c.get("needs") else ""), "why": c.get("why") or "",
            "source": c.get("source") or "search", "authority": links.data_word(c.get("authority")),
            "spam_score": links.data_word(c.get("spam_score")), "route": links.ROUTES.get(c.get("route") or "", ""),
            "evidence": _evidence_text(c)}


def slim(c: dict) -> dict:
    """What link_outreach needs later from a prospect (the page text is kept for the first line's facts check)."""
    keep = ("id", "rank", "kind", "partner", "url", "final_url", "domain", "title", "snippet", "page_title", "h1",
            "text", "score", "parts", "excluded", "contact", "asset", "needs", "why", "outbound", "source",
            "authority", "spam_score", "route", "question", "questions", "avatar", "engines", "rivals", "evidence",
            "on_it", "donate_page", "supporters_page", "newest_date", "fit", "near")
    return {k: c.get(k) for k in keep}


def _plural(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def sweep_report(p: dict, res: dict, st: dict, files: Path, now: datetime, task_id: int = 0) -> dict:
    """The sweep's CSV, its page, the list link_outreach picks from, and what to say: {"head", "lines", "files",
    "emailable", "waiting", "already"}."""
    from . import inbound_seo as seo
    ranked, workable = res["ranked"], res["workable"]
    seo.write_csv(files / "link_prospects.csv", [_row(c) for c in ranked], FIELDS)
    already = [c for c in ranked if c.get("excluded") == "already links"]
    paid = [c for c in workable if c.get("kind") == "association"]
    sponsors = sorted([c for c in workable if c.get("kind") == "community"], key=lambda c: -int(c.get("score") or 0))
    waiting = Counter(c["needs"] for c in workable if c.get("needs"))
    emailable = [c for c in workable if c.get("kind") in links.EMAIL_KINDS and c.get("contact") and c.get("asset")]
    (files / "link_prospects.md").write_text(sweep_markdown(p, res, st), encoding="utf-8")
    write_prospects({"at": now.isoformat(timespec="seconds"), "task": int(task_id or 0), "market": lo.market_name(p),
                     "prospects": [slim(c) for c in ranked]})
    lines: list[str] = []
    for c in emailable[:8]:
        lines.append("%d. %s, %s: %s, \"%s\" (write to %s; offer %s)" % (
            c["rank"], c["score"], links.LABEL.get(c["kind"], c["kind"]), c["domain"],
            lo.clean_title(c.get("page_title") or c.get("title") or "")[:70] or c["url"], c["contact"]["email"],
            (c.get("asset") or {}).get("title") or (c.get("asset") or {}).get("url")))
    by_kind = Counter(c["kind"] for c in workable)
    if by_kind:
        lines.append("By kind: " + ", ".join("%d %s" % (k_n, links.LABEL.get(k, k)) for k, k_n in by_kind.most_common()) + ".")
    if res["rivals"]:
        lines.append("Rivals from %s: %s." % (res["rival_source"], ", ".join(
            r["name"] or nap.domain(r["site"]) for r in res["rivals"])))
    if res["dfs_note"]:
        lines.append(res["dfs_note"])
    elif res["pairs"]:
        work = [c for c in res["shared"] if not c.get("excluded")]
        lines.append("Links the rivals share: %s that link to two or more of them and not to us, %d to work." % (
            _plural(len(res["shared"]), "site"), len(work)))
    if res["shared_dirs"]:
        lines.append("Directories two rivals use (for the citation audit, not an email): %s." % ", ".join(
            c["domain"] for c in res["shared_dirs"][:6]))
    cites = [c for c in ranked if c.get("source") == "ai answers"]
    if "citations" in st["sources"]:
        if res["cited"]:
            on_it = [c for c in cites if c.get("on_it")]
            asks = [c for c in on_it if c.get("cited_mention")]
            lines.append("Pages AI answers cite: %d from %s, %d to write to, %d already name us%s." % (
                res["cited"], ("the check of %s" % res["cited_day"]) if res["cited_day"] else "%d AI Mode questions"
                % res["ai_asks"], sum(1 for c in cites if c in emailable), len(on_it),
                (" (%d without a link, so we ask them for it)" % len(asks)) if asks else ""))
        else:
            lines.append("Pages AI answers cite: none yet (ask Scout for ai_visibility; its cited pages feed this list).")
    if res["cite_dirs"]:
        lines.append("Directories AI answers cite (for the citation audit): %s." % ", ".join(
            sorted({c["domain"] for c in res["cite_dirs"]})[:6]))
    if sponsors:
        lines.append("Local sponsor pages, the owner's call (ranked by fit and nearness, never emailed, never a "
                     "donation for a link): " + "; ".join("%s (%s)" % (c["domain"], _sponsor_text(c))
                                                         for c in sponsors[:3]) + ".")
    if paid:
        lines.append("To price (they cost money, the owner's call, never emailed): " + "; ".join(
            "%s (%s)" % (lo.clean_title(c.get("page_title") or c.get("title") or "") or c["domain"], c["domain"])
            for c in paid[:4]) + ".")
    if res["contributors_this_month"]:
        lines.append("Contributor sites this month: %s (%d a month, never paid, no link asked)." % (
            ", ".join(res["contributors_this_month"]), st["contributor_per_month"]))
    for need, k_n in waiting.most_common(2):
        lines.append("Would unlock %s: %s." % (_plural(k_n, "waiting prospect"), need))
    if already:
        lines.append("Already linking to us: " + ", ".join(c["domain"] for c in already[:5]) + ".")
    if res["unread"]:
        lines.append("%s not read (the run's limit of %d page reads); ask again with a higher max_pages to read them."
                     % (_plural(res["unread"], "page"), st["max_pages"]))
    if res["authority_note"]:
        lines.append("Authority and spam score: %s." % res["authority_note"])
    lines += res["notes"]
    head = "Link prospects for %s: %d to write to now, %d waiting for a page to offer, %d already link to us." % (
        lo.market_name(p), len(emailable), sum(waiting.values()), len(already))
    return {"head": head, "lines": lines, "files": ["link_prospects.csv", "link_prospects.md"],
            "emailable": len(emailable), "waiting": dict(waiting), "already": [c["domain"] for c in already],
            "sponsors": len(sponsors)}


def sweep_markdown(p: dict, res: dict, st: dict) -> str:
    ranked = res["ranked"]
    out = ["# Link prospects for %s" % lo.market_name(p), "",
           "%d searches and %d DataForSEO calls (about $%.2f), %d pages read%s. Ranked by score: local, on topic, "
           "the kind's value, authority (DataForSEO's rank when it is set up, else free hints) and fewer outbound "
           "links; a local sponsor page by fit and nearness only. Nothing here has been emailed." % (
               res["searches"], res["dfs_calls"], res["usd"], res["pages"],
               (", %d not read (the page limit)" % res["unread"]) if res["unread"] else ""), ""]
    if res["rivals"]:
        out += ["Rivals from %s: %s." % (res["rival_source"], ", ".join(
            "%s (%s)" % (r["name"], nap.domain(r["site"]) or "no site") for r in res["rivals"])), ""]
    out.append("## To write to")
    for c in ranked:
        if c.get("excluded") or c.get("kind") in links.PAID_KINDS:
            continue
        a = c.get("asset") or {}
        out.append("%d. **%s** (%s, score %s) %s" % (c["rank"], c["domain"], links.LABEL.get(c["kind"], c["kind"]),
                                                    c["score"], c.get("final_url") or c["url"]))
        out.append("   - Page: %s" % (lo.clean_title(c.get("page_title") or c.get("title") or "") or "(no title)"))
        out.append("   - Write to: %s" % (_contact_text(c.get("contact")) or "no address printed on the site"))
        out.append("   - Offer: %s" % (a.get("url") or ("waits for %s" % c["needs"] if c.get("needs") else "nothing yet")))
        out.append("   - Authority %s, spam score %s" % (links.data_word(c.get("authority")), links.data_word(c.get("spam_score"))))
        if _evidence_text(c):
            out.append("   - Evidence: %s" % _evidence_text(c))
        out.append("   - Why: %s" % (c.get("why") or ""))
    shared = [c for c in ranked if c.get("source") == "rivals"]
    if shared or res["shared_dirs"] or res["dfs_note"]:
        out += ["", "## Links the rivals share"]
        if res["dfs_note"]:
            out.append(res["dfs_note"])
        for c in shared:
            out.append("- %s: %s; %s" % (c["domain"], _evidence_text(c), c.get("excluded") or links.LABEL.get(c["kind"], "")))
        if res["shared_dirs"]:
            out.append("- Directories two rivals use (a hand-off to the citation audit, not an email): %s" % ", ".join(
                c["domain"] for c in res["shared_dirs"]))
    cites = [c for c in ranked if c.get("source") == "ai answers"]
    if cites or res["cite_dirs"]:
        out += ["", "## Pages AI answers cite"]
        for c in cites:
            out.append("- %s (%s): %s%s" % (c.get("final_url") or c["url"], links.ROUTES.get(c.get("route") or "", "not read"),
                                            _evidence_text(c), ("; " + c["excluded"]) if c.get("excluded") else ""))
        for c in res["cite_dirs"]:
            out.append("- %s: a directory, for the citation audit" % c["url"])
    sponsors = [c for c in ranked if c.get("kind") == "community"]
    if sponsors:
        out += ["", "## Local sponsor pages (the owner's call, never emailed)",
                "Ranked by fit (housing, seniors, families, neighborhoods) and nearness, never by authority. Find out "
                "what sponsoring costs from each group; a sponsorship is never asked for or given for a link."]
        for c in sorted(sponsors, key=lambda c: (1 if c.get("excluded") else 0, -int(c.get("score") or 0))):
            out.append("- %s (score %s): %s%s" % (c["domain"], c.get("score"), _evidence_text(c),
                                                 ("; left out: " + c["excluded"]) if c.get("excluded") else ""))
    paid = [c for c in ranked if c.get("kind") == "association" and not c.get("excluded")]
    if paid:
        out += ["", "## Costs money (the owner's call, never emailed)"]
        for c in paid:
            out.append("- %s: %s (%s)" % (links.LABEL.get(c["kind"], c["kind"]), c.get("final_url") or c["url"],
                                          lo.clean_title(c.get("page_title") or c.get("title") or "")))
    waiting = Counter(c["needs"] for c in ranked if not c.get("excluded") and c.get("needs"))
    if waiting:
        out += ["", "## Pages that would unlock waiting prospects"]
        for need, n in waiting.most_common():
            out.append("- %s (%d waiting)" % (need, n))
    already = [c for c in ranked if c.get("excluded") == "already links"]
    if already:
        out += ["", "## Already linking to us"]
        for c in already:
            first = (c.get("already_links") or [{}])[0]
            out.append("- %s links to %s (%s)" % (c.get("final_url") or c["url"], first.get("href", ""), first.get("rel", "")))
    left = [c for c in ranked if c.get("excluded") and c.get("excluded") != "already links"] + list(res["dropped"])
    said = list(dict.fromkeys("- %s: %s" % (c.get("domain") or c.get("url"), c.get("excluded")) for c in left))
    if said:
        out += ["", "## Left out"] + said[:60]
    return "\n".join(out) + "\n"


def run_linkprospects(ctx: Ctx) -> None:
    """The link prospect sweep on its schedule. Plan mode makes no searcher and no DataForSEO client: it says what
    it would search and spend. A live run pays only through ctx (budget, reserve, settle)."""
    if _not_home(ctx):
        return
    from . import inbound_seo as seo
    out = ctx.out
    p = load_profile()
    gap = seo.profile_gap(p, ("business.site", "service_area.counties or cities"))
    if gap:
        out.problem("no link prospect sweep: %s" % gap)
        return
    st = sweep_settings(ctx.stage, None, p)
    plan = sweep_plan(p, st, ctx.now)
    if not ctx.live:
        out.would_usd = plan["usd"]
        out.head, lines = plan_lines(plan, st)
        for line in lines:
            out.line(line)
        return
    ok, why = ctx.budget(plan["usd"])
    if not ok:
        out.problem("no link prospect sweep this run: it would pass the %s" % why)
        return
    ctx.reserve(plan["usd"])
    serp, cb = seo.serp_client(ctx.stage.id, st["max_searches"])
    if not serp.ready():
        out.problem("the SerpApi key has not been set up (SERPAPI_KEY), so nothing was searched")
        st = dict(st, sources=[s for s in st["sources"] if s != "search"], ai_mode_questions=0)
    dfs = dfs_client(ctx.stage.id, st["max_usd"])        # the rivals' links and every prospect's authority
    res = sweep(p, st, serp=serp, cb=cb, dfs=dfs, now=ctx.now, label=ctx.stage.id)
    ctx.settle(plan["usd"], res["usd"], "link prospects, %d searches and %d DataForSEO calls" % (
        res["searches"], res["dfs_calls"]))
    seo._ledger(ctx, "serpapi", res["search_usd"], {"searches": res["searches"]})
    seo._ledger(ctx, "dataforseo", res["dfs_usd"], {"calls": res["dfs_calls"]})
    rep = sweep_report(p, res, st, seo.stage_files(ctx), ctx.now, task_id=ctx.task_id)
    out.found = len(res["ranked"])
    out.acted = rep["emailable"]
    out.head = rep["head"]
    for line in rep["lines"]:
        out.line(line)
    for pr in res["problems"]:
        out.problem(pr)
    if rep["sponsors"]:
        out.problem("%s to price, the owner's call (for a person; never emailed)." % _plural(rep["sponsors"], "local sponsor page"))


def _not_home(ctx: Ctx) -> bool:
    ok, why = cold()[0].owns()
    if ok:
        return False
    ctx.out.tally["not this install's job"] += 1
    ctx.out.head = why[:1].upper() + why[1:] + "."
    return True


# ---------------------------------------------------------------------- linkreplies
def run_linkreplies(ctx: Ctx) -> None:
    if _not_home(ctx):
        return
    lr = cold()[1]
    st = settings(ctx.stage, "linkreplies")
    try:
        api = instantly()
    except RuntimeError:
        api = None
    try:
        if api is None and (lr.campaign_ids() or lr.senders()):
            ctx.out.problem("the Instantly key has not been set up (INSTANTLY_API_KEY), so the link replies were not read")
            return
        r = lr.run_pass(ctx.live, api=api, now=ctx.now, max_campaigns=int(st["max_campaigns"]))
    except lr.LinkLedgerError as exc:
        ctx.out.problem("could not read the link replies: %s" % exc)
        return
    except RuntimeError as exc:
        ctx.out.problem("could not read the link replies (%s)" % str(exc)[:160])
        return
    for p in r["problems"]:
        ctx.out.problem(p)
    if r["skipped"]:
        ctx.out.tally["skipped: %s" % r["skipped"]] += 1
        return
    ctx.out.found = max(0, r["read"] - r["auto"])
    ctx.out.acted = r["handled"]
    if r["kinds"]:
        said = lr.summary(r)
        ctx.out.head = said[:1].upper() + said[1:] + ("." if ctx.live else " (plan: nothing written).")
    # A reply a person must answer is the team's work: said without the person's own words, which the board
    # would otherwise sort by (a reply saying "couldn't find it" is not our code failing). The words are lines.
    for ask in r.get("asks") or []:
        ctx.out.problem(ask)
    for line in r["for_a_person"] + r["lines"]:
        ctx.out.line(line)


# ---------------------------------------------------------------------- linkwatch
def run_linkwatch(ctx: Ctx) -> None:
    if _not_home(ctx):
        return
    p = load_profile()
    dom = links.our_domain(p)
    if not dom:
        ctx.out.problem("the business site has not been set up in the inbound profile (business.site), so a link "
                        "to it cannot be looked for")
        return
    st = settings(ctx.stage, "linkwatch")
    try:
        led = read_ledger()
    except lo.LedgerError as exc:
        ctx.out.problem("could not read the link ledger: %s" % exc)
        return
    due = [(email, row) for email, row in (led.get("prospects") or {}).items()
           if row.get("url") and lo.due_for_check(row, ctx.now, int(st["sent_days"]), int(st["window_days"]))]
    due.sort(key=lambda er: (er[1].get("checked") or "", er[0]))
    due = due[:int(st["max_checks"])]
    if not due:
        return
    results = {}
    for email, row in due:
        status, html, final = fetch(row["url"])
        found = links.find_link(html, final or row["url"], dom) if status and status < 400 else None
        results[email] = (int(status or 0), found, final or row["url"])
    stamp = lo.now_iso(ctx.now)
    wins, losses = [], []

    def change(led2: dict) -> None:
        for email, (status, found, final) in results.items():
            row = (led2.get("prospects") or {}).get(email)
            if not row:
                continue
            row["checked"] = stamp
            row["checked_status"] = status
            if found:
                row.update({"link_href": found["href"], "link_rel": found["rel"], "link_anchor": found["anchor"]})
                if row.get("status") != "won":
                    lo.note(led2, email, status="won", force=True, now=ctx.now, won_url=final, won_at=stamp)
                    wins.append((row, found, final))
            elif row.get("status") == "won" and ((200 <= status < 400) or status in (404, 410)):
                lo.note(led2, email, status="lost", force=True, now=ctx.now, lost_at=stamp)
                losses.append((row, status, final))

    try:
        update_ledger(change)
    except Exception as exc:  # noqa: BLE001
        ctx.out.problem("could not write the link ledger after the link check (%s)" % str(exc)[:160])
        return
    ctx.out.found = len(due)
    ctx.out.acted = len(wins) + len(losses)
    # The problem names the site only (the board sorts a problem by its words, and a page address or link
    # words like "crash course" must not read as our code failing); the page and the words are a line.
    for row, found, final in wins:
        site = row.get("domain") or nap.domain(final)
        ctx.out.problem("New link won: %s links to us (%s); a thank-you note is for a person to send, if wanted."
                        % (site, _rel_words(found["rel"])))
        ctx.out.line('%s links to %s from %s, the words "%s".' % (site, found["href"], final, found["anchor"] or "no words"))
    for row, status, final in losses:
        site = row.get("domain") or nap.domain(final)
        gone = "the page is gone" if status in (404, 410) else "the page no longer carries it"
        ctx.out.problem("A won link is gone: %s, %s; for a person to ask about, if wanted." % (site, gone))
        ctx.out.line("%s: %s (status %d)." % (site, final, status))
    if wins or losses:
        ctx.out.head = "Read %d page%s that may link to us: %d new link%s won, %d lost." % (
            len(due), "" if len(due) == 1 else "s", len(wins), "" if len(wins) == 1 else "s", len(losses))


def _rel_words(rel: str) -> str:
    return {"none": "a plain link", "nofollow": "marked nofollow", "sponsored": "marked sponsored",
            "ugc": "marked as user content"}.get(rel, rel)


# ---------------------------------------------------------------------- the release
def release(batch_id, *, commit: bool = False, now: datetime | None = None, **kw) -> dict:
    """agents/release.py's entry for a link_outreach batch: dry unless commit, and a commit acts only on a live
    box (a free box never sends link outreach, whatever the stage says)."""
    if commit and not config.live():
        b = ledger.batch(int(batch_id)) or {}
        return {"batch": int(batch_id), "sent": 0, "of": len(b.get("items") or []),
                "problems": ["link outreach is released on a live box only, so nothing was sent; it is still staged"],
                "next": "release it again once the brain runs live"}
    return release_outreach(batch_id, live=bool(commit) and config.live(), now=now)


def _held_by_ledger(led: dict, it: dict, batch_id: int, now: datetime) -> str:
    """Why an item may not go now, from the ledger; this batch's own staging is not a reason."""
    email, dom = it.get("email") or "", it.get("domain") or ""
    row = (led.get("prospects") or {}).get(email.lower()) or {}
    if not (row.get("status") == "staged" and int(row.get("batch") or 0) == int(batch_id)):
        why = lo.email_block(led, email)
        if why:
            return why
    view = {"prospects": {k: v for k, v in (led.get("prospects") or {}).items()
                          if not (v.get("status") == "staged" and int(v.get("batch") or 0) == int(batch_id))}}
    return lo.domain_block(view, dom, now)


def _email_of(it: dict, p: dict) -> dict:
    """The item's email rebuilt with today's profile, so a changed address or signature is checked again."""
    prospect = {"kind": it.get("kind"), "url": it.get("page_url") or it.get("url"), "page_title": it.get("page_title"),
                "title": it.get("page_title"), "text": it.get("page_text") or "", "final_url": it.get("page_url"),
                "question": it.get("question") or "", "idea": it.get("idea") or "", "route": it.get("route") or ""}
    asset = {"url": it.get("asset_url"), "title": it.get("asset_title"), "finding": it.get("finding_raw"),
             "source": it.get("source")}
    return lo.email(prospect, asset, it.get("first_line") or "", p, {"email": it.get("email"), "name": it.get("name")})


def overlap(api, inbox_list: list[str]) -> list[str]:
    """Active homeowner campaigns that send from a link inbox, as "<campaign> (<inboxes>)"."""
    out = []
    want = {x.lower() for x in inbox_list}
    for c in api.campaigns():
        name = str(c.get("name") or "")
        if name.startswith(lo.CAMPAIGN_PREFIX) or c.get("status") not in (1, 4):
            continue
        emails = c.get("email_list")
        if emails is None:
            emails = (api.call("GET", "/campaigns/%s" % c["id"]) or {}).get("email_list") or []
        both = sorted({str(x).lower() for x in emails} & want)
        if both:
            out.append("%s (%s)" % (name, ", ".join(both[:3])))
    return out


def _verify(items: list[dict], held: Counter) -> tuple[list[dict], dict, float, list[str]]:
    """ZeroBounce each address when the key is set: (kept, {email: ledger status for a dropped one}, usd, notes)."""
    zb = zerobounce()
    if zb is None or not items:
        return items, {}, 0.0, ([] if zb else ["ZeroBounce is not set up (ZEROBOUNCE_API_KEY), so the addresses "
                                                "were not verified before sending"])
    emails = [it["email"] for it in items]
    try:
        rows = zb.validate_batch(emails)
    except Exception as exc:  # noqa: BLE001  (unverified addresses wait: a bounce hurts the inboxes)
        for it in items:
            held["could not be verified (ZeroBounce: %s)" % str(exc)[:60]] += 1
        return [], {}, 0.0, ["ZeroBounce did not answer, so nothing was sent; release again later"]
    usd = round(len(emails) * ZB_USD, 4)
    spendcap.book(usd)
    by = {str(r.get("address") or r.get("email_address") or "").lower(): r for r in rows}
    kept, drop = [], {}
    for it in items:
        r = by.get(it["email"].lower()) or {}
        status = str(r.get("status") or "unknown").lower().replace("_", "-")
        sub = str(r.get("sub_status") or "").lower()
        if status == "valid":
            kept.append(it)
        elif status == "catch-all" and it.get("printed", True):
            kept.append(it)
        elif status == "do-not-mail" and sub in ZB_ROLE_OK:
            kept.append(it)
        elif status in ZB_DROP or status == "do-not-mail":
            held["ZeroBounce said %s" % status] += 1
            drop[it["email"].lower()] = "bounced" if status == "invalid" else "declined"
        else:
            held["ZeroBounce could not tell (%s); it waits" % status] += 1
    return kept, drop, usd, []


def release_outreach(batch, *, live: bool, now: datetime | None = None) -> dict:
    """Release one link_outreach batch. live=False says exactly what a release would do and does nothing.
    live=True (a commit on a live box): every email checked again, the addresses verified, each campaign created
    or reused and read back, the leads added with their custom variables, the campaign activated, the ledger
    written. A campaign whose stored copy does not hold the words is never activated."""
    b = batch if isinstance(batch, dict) else ledger.batch(int(batch))
    if not b:
        raise SystemExit("no batch %s" % batch)
    if b.get("kind") != BATCH_KIND:
        raise SystemExit("batch %s is a %s batch" % (b.get("id"), b.get("kind")))
    if b.get("status") != "staged":
        raise SystemExit("batch %s is %s, not staged" % (b.get("id"), b.get("status")))
    now = now or datetime.now(timezone.utc)
    items = list(b.get("items") or [])
    n = len(items)
    p = load_profile()
    tz_name = business_tz()
    missing = lo.ready(p, tz_name)
    if missing:
        return {"batch": b["id"], "sent": 0, "of": n, "problems": missing, "next": "set those up, then release again"}
    home, why = cold()[0].owns()
    if live and not home:
        # The replies are read where cold email runs; released anywhere else, they would land in a reply watcher
        # with no link ledger and be read as homeowner replies.
        return {"batch": b["id"], "sent": 0, "of": n,
                "problems": ["link outreach is released only on the install that runs cold email (%s)" % why],
                "next": "nothing was sent; it is still staged"}
    try:
        led = read_ledger()
    except lo.LedgerError as exc:
        return {"batch": b["id"], "sent": 0, "of": n, "problems": [str(exc)], "next": "fix the ledger, then release again"}
    held: Counter = Counter()
    kept = []
    for it in items:
        bad = lo.problems(_email_of(it, p))
        if bad:
            held["no longer passes the copy rules (%s)" % bad[0][:70]] += 1
            continue
        why = _held_by_ledger(led, it, b["id"], now)
        if why:
            held[why if len(why) < 80 else why[:77] + "..."] += 1
            continue
        kept.append(it)
    inbox_list = lo.inboxes(p)
    by_campaign: dict[str, list[dict]] = {}
    for it in kept:
        by_campaign.setdefault(it.get("campaign") or lo.campaign_name(lo.market_name(p), it["kind"]), []).append(it)
    if not live:
        notes = [] if home else ["a live release here would refuse: %s" % why]
        try:
            clash = overlap(instantly(), inbox_list) if not lo.share_inboxes(p) else []
            if clash:
                notes.append("a live release would refuse: a link inbox also sends an active homeowner campaign "
                             "(%s)" % "; ".join(clash[:3]))
        except Exception as exc:  # noqa: BLE001  (a dry release never needs Instantly; say what it would check)
            notes.append("a live release first checks that no link inbox sends an active homeowner campaign "
                         "(Instantly not read now: %s)" % str(exc)[:80])
        return {"batch": b["id"], "dry": True, "sent": len(kept), "of": n, "would_hold": dict(held),
                "campaigns": {k: len(v) for k, v in by_campaign.items()}, "problems": notes,
                "next": ("a live release verifies each address with ZeroBounce when it is set up, creates or reuses "
                         "each campaign, reads it back, adds the leads and activates it")}
    api = instantly()
    if not lo.share_inboxes(p):
        clash = overlap(api, inbox_list)
        if clash:
            return {"batch": b["id"], "sent": 0, "of": n,
                    "problems": ["refused: a link inbox also sends an active homeowner campaign (%s); keep the link "
                                 "inboxes apart, or set links.share_inboxes to true" % "; ".join(clash[:3])],
                    "next": "nothing was sent; it is still staged"}
    kept, dropped, usd, problems = _verify(kept, held)
    itz = lo.instantly_tz(tz_name, p)
    stamp = lo.now_iso(now)
    sent: list[tuple[dict, str]] = []
    made: dict[str, dict] = {}
    camps = {str(c.get("name") or ""): c for c in api.campaigns()}
    for name, group in by_campaign.items():
        group = [it for it in group if it in kept]
        if not group:
            continue
        kind = group[0]["kind"]
        market = name.split("|")[1].strip() if name.count("|") == 2 else lo.market_name(p)
        body = lo.campaign_body(kind, market, profile=p, inbox_list=inbox_list, tz=itz)
        c = camps.get(name)
        try:
            if c is None:
                c = api.create_campaign(body)
                c.setdefault("status", 0)
            cid = str(c["id"])
            got = api.call("GET", "/campaigns/%s" % cid)
            status = got.get("status", c.get("status"))
            bad = lo.copy_problems(got, body)
            if bad and status in (0, 2):
                api.call("PATCH", "/campaigns/%s" % cid, json={"sequences": body["sequences"]})
                got = api.call("GET", "/campaigns/%s" % cid)
                bad = lo.copy_problems(got, body)
            if bad:
                if status in (1, 4):
                    problems.append("campaign %s is running with copy that differs from today's (%s), so no lead was "
                                    "added; pause it in Instantly and release again to rewrite it"
                                    % (name, "; ".join(bad[:2])))
                else:
                    problems.append("campaign %s was not activated: its stored copy does not hold the words (%s)"
                                    % (name, "; ".join(bad[:2])))
                held["the campaign's copy did not stick"] += len(group)
                made[cid] = {"name": name, "kind": kind, "created": stamp}
                continue
            made[cid] = {"name": name, "kind": kind, "created": (camps.get(name) or {}).get("timestamp_created") or stamp}
            added = []
            for it in group:
                r = api.add_leads([lo.lead_payload(it)], campaign_id=cid, skip_if_in_workspace=True,
                                  idempotency_key="links-%s-%s" % (b["id"], it.get("prospect_id") or it["email"]))
                if int(r.get("leads_uploaded") or 0) >= 1:
                    added.append(it)
                elif int(r.get("in_blocklist") or 0):
                    held["on Instantly's block list"] += 1
                    dropped[it["email"].lower()] = "declined"
                else:
                    held["already in the Instantly workspace, so Instantly skipped it"] += 1
            status = got.get("status")
            if added and status in (0, None):
                api.activate(cid)
                after = api.call("GET", "/campaigns/%s" % cid)
                if after.get("status") not in (1, 4):
                    problems.append("campaign %s did not turn on (status %s); check it in Instantly" % (name, after.get("status")))
            elif added and status in (2, 3):
                # A person paused it (or it finished): never turned back on from here.
                problems.append("campaign %s is %s in Instantly, so its %d new lead%s wait until a person resumes it"
                                % (name, "paused" if status == 2 else "completed", len(added), "" if len(added) == 1 else "s"))
            sent += [(it, cid) for it in added]
        except Exception as exc:  # noqa: BLE001  (one campaign failing leaves the others released)
            problems.append("could not release campaign %s (%s)" % (name, str(exc)[:160]))
            held["the campaign could not be released"] += len(group)

    sent_emails = {it["email"].lower() for it, _cid in sent}
    # With something sent the batch is done, and an address it did not send (a campaign whose copy did not stick,
    # ZeroBounce unsure) goes back to found, so a later link_outreach can stage it again. With nothing sent the
    # batch stays staged, its addresses with it, and can be released again once the cause is fixed.
    back = [it["email"].lower() for it in items
            if sent and it["email"].lower() not in sent_emails and it["email"].lower() not in dropped]

    def change(led2: dict) -> None:
        for cid, info in made.items():
            led2.setdefault("campaigns", {}).setdefault(cid, info)
        for it, cid in sent:
            lo.note(led2, it["email"], status="sent", now=now, sent=stamp, campaign_id=cid, batch=b["id"],
                    prospect_id=it.get("prospect_id"), domain=it.get("domain"), url=it.get("page_url"),
                    kind=it.get("kind"), asset_url=it.get("asset_url"))
        for email, status in dropped.items():
            lo.note(led2, email, status=status, now=now, note="not sent: %s" % status)
        for email in back:
            row = (led2.get("prospects") or {}).get(email) or {}
            if row.get("status") == "staged" and int(row.get("batch") or 0) == int(b["id"]):
                lo.note(led2, email, status="found", force=True, now=now, note="not sent in batch %d" % b["id"])

    if made or sent or dropped or back:
        try:
            update_ledger(change)
        except Exception as exc:  # noqa: BLE001
            if sent:
                problems.append("the emails went out but the link ledger could not be written (%s); replies to them "
                                "may be read as homeowner replies until it is" % str(exc)[:120])
            else:
                problems.append("the link ledger could not be written after the release (%s)" % str(exc)[:120])
    result = {"sent": len(sent), "held": dict(held), "campaigns": {v["name"]: k for k, v in made.items()},
              "usd": usd, "problems": problems}
    if sent:
        ledger.batch_set(b["id"], "sent", result)
    else:
        ledger.batch_result(b["id"], result)          # still staged: release it again once the cause is fixed
    return {"batch": b["id"], "sent": len(sent), "of": n, "usd": usd,
            "results": {"emails added to Instantly": len(sent), "campaigns": len(made)}, "held": dict(held),
            "problems": problems,
            "next": ("each lead gets the email in the campaign's Monday to Friday hours and one follow-up 5 business "
                     "days later; replies come back to Scout's board, and the weekly link check confirms each link")
            if sent else "nothing went out; the batch is still staged, so release it again once the cause is fixed"}


# ---------------------------------------------------------------------- what a workflow stages
class StagedButNotMarked(RuntimeError):
    """The batch was staged but the ledger could not mark its addresses (the batch itself still guards them)."""

    def __init__(self, bid: int, why: str):
        super().__init__(why)
        self.bid = bid


def stage(items: list[dict]) -> int:
    """Stage a link_outreach batch and mark its addresses staged in the ledger. Returns the batch id; raises
    StagedButNotMarked (carrying the id) when the batch was made but the ledger could not be written."""
    usd = round(len(items) * ZB_USD, 2)
    bid = ledger.batch_create(OUTREACH_STAGE, BATCH_KIND, items, usd)
    stamp = lo.now_iso()

    def change(led: dict) -> None:
        for it in items:
            lo.note(led, it["email"], status="staged", batch=bid, staged_at=stamp, prospect_id=it.get("prospect_id"),
                    domain=it.get("domain"), url=it.get("page_url"), kind=it.get("kind"), asset_url=it.get("asset_url"),
                    name=it.get("name") or "")
    try:
        update_ledger(change)
    except Exception as exc:  # noqa: BLE001
        raise StagedButNotMarked(bid, str(exc)[:160])
    return bid


def staged_emails() -> set[str]:
    """Addresses already waiting in a staged link_outreach batch."""
    out = set()
    for row in ledger.batches(status="staged"):
        if row.get("kind") != BATCH_KIND:
            continue
        for it in (ledger.batch(row["id"]) or {}).get("items") or []:
            out.add(str(it.get("email") or "").lower())
    return out - {""}


def read_prospects() -> dict:
    """The newest link_prospects result ({"at", "prospects": [...]}) or {} when there is none."""
    try:
        d = json.loads(prospects_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_prospects(data: dict) -> Path:
    path = prospects_file()
    tmp = path.with_name(path.name + ".tmp-%d" % os.getpid())
    tmp.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)
    return path


def task_inputs(task: dict) -> dict:
    return dict(store.payload_of(task).get("inputs") or {})


def number(value, default: int, lo_: int, hi: int) -> int:
    """A whole number from an input or the profile, kept inside lo_ to hi."""
    try:
        n = int(float(str(value).strip())) if value not in (None, "") else default
    except ValueError:
        n = default
    return max(lo_, min(hi, n))


def words_list(value) -> list[str]:
    """A comma list (or a list) as clean words."""
    if isinstance(value, (list, tuple)):
        raw = [str(x) for x in value]
    else:
        raw = re.split(r"[,\n]+", str(value or ""))
    return [x.strip() for x in raw if x.strip()]
