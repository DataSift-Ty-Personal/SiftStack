"""Scout's six-month page checks (stage kind pagechecks, stage inbound_page_checks; round 4, 2026-12-07).

Each week (the playbook block: Wednesdays 09:30, mode plan) the site's money pages (home, service, area,
situation) and posts whose last check is `days` (182) old or more, or never checked, are checked again, oldest
first, `per_run` (4) a run. Each page is fetched fresh (robots.txt obeyed, the crawl's user agent) and run through
the page tune-up's checks for its type (inbound/onpage.py), with the sibling pages and the links in from the last
crawl, its Search Console searches for the main keyword, and Google's URL Inspection for the real index status
when the inbound Google sign-in is set up. Each page's result and date go in the inbound history (snapshot
"page_check"), and the failed items are posted in priority order: the team's work, for a person to fix on the
website (its findings are FINDER work on the boards).

Plan mode does the checks too, by choice: every read is free (plain page fetches, the crawl, Search Console and
URL Inspection, which Google does not charge for) and nothing is written but the inbound team's own history and
the run's files, the same as the weekly site check. A plan-mode check is kept with a plan mark, and a live run's
due list counts only live checks (the separate-marks rule the revocation stage uses), so going live checks every
page again instead of trusting plan runs.
"""
from __future__ import annotations

import difflib
import json
from datetime import date, timedelta

from . import inbound_seo as seo
from inbound import gsc, history, onpage, siteaudit  # noqa: E402  (src/ is on the path; inbound_seo makes sure)

KIND = "pagechecks"
STAGE_ID = "inbound_page_checks"
SNAPSHOT = "page_check"
# The registry line this module hands back (agents/autopilot/registry.py EXTRA): module, run function, spend class,
# needs a preset, always reports. A quiet week (nothing due) posts nothing.
KINDS = {KIND: ("inbound_pagechecks", "run_pagechecks", "free", False, False)}
DEFAULTS = {"site": "", "per_run": 4, "days": 182, "max_pages": 60, "delay_s": 0.6, "inspect": True, "crawl_days": 14}
INTS = {"per_run": (1, 25), "days": (30, 730), "max_pages": (1, 1000), "crawl_days": (1, 90)}
FLOATS = {"delay_s": (0.0, 10.0)}
BOOLS = {"inspect"}


def settings(st) -> dict:
    out = json.loads(json.dumps(DEFAULTS))
    for k in list(out):
        v = st.get(k) if st is not None and hasattr(st, "get") else None
        if v is not None:
            out[k] = v
    return out


def block_problems(st) -> list[str]:
    """What is wrong with a pagechecks block, in the playbook checker's words: a near-miss of a setting is refused,
    and each setting must be in range."""
    sid = getattr(st, "id", "") or "this stage"
    out: list[str] = []
    params = dict(getattr(st, "params", {}) or {})
    known = set(DEFAULTS)
    for k in params:
        if k in known or k in seo.GENERIC:
            continue
        near = difflib.get_close_matches(str(k), sorted(known | seo.GENERIC), n=1, cutoff=0.8)
        if near:
            out.append("stage %s: %r is not a setting; did you mean %s?" % (sid, k, near[0]))
    for k, v in params.items():
        if k not in known or v is None:
            continue
        if k in INTS:
            lo, hi = INTS[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                out.append("stage %s: %s must be a whole number from %d to %d" % (sid, k, lo, hi))
        elif k in FLOATS:
            lo, hi = FLOATS[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= float(v) <= hi:
                out.append("stage %s: %s must be a number from %s to %s" % (sid, k, lo, hi))
        elif k in BOOLS:
            if not isinstance(v, bool):
                out.append("stage %s: %s must be true or false" % (sid, k))
        elif k == "site" and not isinstance(v, str):
            out.append("stage %s: site must be text" % sid)
    return out


# ---------------------------------------------------------------------- what is due
def checked(live_only: bool) -> dict[str, str]:
    """{page key: the day it was last checked}. A live run counts only live checks; a plan run counts both."""
    out: dict[str, str] = {}
    for snap in history.snapshots(SNAPSHOT):
        for k, e in (snap.get("pages") or {}).items():
            if not isinstance(e, dict) or (live_only and e.get("mode") != "live"):
                continue
            d = str(e.get("checked") or snap.get("day") or "")
            if d > out.get(k, ""):
                out[k] = d
    return out


def candidates(pages: list[dict], profile: dict) -> list[tuple[dict, str]]:
    """The crawl's money pages and posts, one per page, each with its type."""
    seen, out = set(), []
    for pg in pages or []:
        if not pg.get("url") or not 0 < int(pg.get("status") or 0) < 400:
            continue
        k = siteaudit.url_key(pg["url"])
        if k in seen:
            continue
        seen.add(k)
        t = onpage.page_type(pg, profile)
        if t in onpage.RANKING_TYPES:
            out.append((pg, t))
    return out


def due(cands: list[tuple[dict, str]], marks: dict[str, str], today: date, days: int) -> list[tuple[dict, str, str]]:
    """(page, type, last checked or '') for every page whose last check is `days` old or more, or never, oldest
    first: never checked before any date, then money pages before posts, then by address."""
    out = []
    for pg, t in cands:
        last = marks.get(siteaudit.url_key(pg["url"]), "")
        try:
            age = (today - date.fromisoformat(last)).days if last else None
        except ValueError:
            age = None
        if age is None or age >= int(days):
            out.append((pg, t, last))
    out.sort(key=lambda x: (x[2], 0 if x[1] in onpage.MONEY_TYPES else 1, x[0]["url"]))
    return out


def _keep(day: str, entries: dict[str, dict]) -> None:
    """Merge this run's page entries into the day's snapshot (a second run the same day adds, never erases)."""
    have = next((s for s in history.snapshots(SNAPSHOT, since=day) if s.get("day") == day), None) or {}
    pages = dict(have.get("pages") or {})
    pages.update(entries)
    history.snapshot(SNAPSHOT, day, {"pages": pages})


# ---------------------------------------------------------------------- the stage
def run_pagechecks(ctx) -> None:
    st = settings(ctx.stage)
    out = ctx.out
    p = seo.load_profile()
    site = str(st["site"] or ((p or {}).get("business") or {}).get("site") or "")
    gap = "" if (st["site"] and seo.business_name(p)) else seo.profile_gap(p, ("business.site",))
    if gap or not site:
        out.problem("no page checks: %s" % (gap or "business.site has not been set up in the inbound profile"))
        return
    day = seo.local_day(ctx.now, ctx.policy.tz)
    today = date.fromisoformat(day)
    crawl = seo.last_crawl(site)
    fresh = False
    if crawl and any(isinstance(x.get("internal"), list) for x in crawl.get("pages") or []):
        try:
            fresh = (today - date.fromisoformat(str(crawl.get("day")))).days <= int(st["crawl_days"])
        except ValueError:
            fresh = False
    if fresh:
        pages = crawl["pages"]
    else:
        delay = float(seo.CRAWL_DELAY) if seo.CRAWL_DELAY is not None else float(st["delay_s"])
        try:
            audit = siteaudit.crawl(site, max_pages=int(st["max_pages"]), delay_s=delay, session=seo.http(), profile=p)
        except Exception as exc:  # noqa: BLE001  (a crawl that cannot start is said, not raised)
            out.problem("no page checks: the site could not be crawled (%s)" % str(exc)[:120])
            return
        pages = audit["pages"]
        seo.save_crawl(audit, site, day)
    cands = candidates(pages, p)
    marks = checked(live_only=bool(ctx.live))
    waiting = due(cands, marks, today, int(st["days"]))
    out.found = len(waiting)
    take = waiting[:int(st["per_run"])]
    if not take:
        nxt = []
        for pg, _t in cands:
            last = marks.get(siteaudit.url_key(pg["url"]), "")
            if last:
                try:
                    nxt.append((date.fromisoformat(last) + timedelta(days=int(st["days"])), pg["url"]))
                except ValueError:
                    pass
        if nxt:
            when, url = min(nxt)
            path = onpage.path_of(url)
            out.head = "Page checks: nothing due; the next is %s on %s." % (
                "the home page" if path == "/" else path, seo._short(when.isoformat()))
        else:
            out.head = "Page checks: no money page or post was found on %s to check." % seo.nap.domain(site)
        return
    g = seo.google()
    signed = not seo.gsc_gap(p, g)
    prop = gsc.site_of(p)
    rows = None
    if signed:
        try:
            start, end = gsc.window(28, end=today)
            rows = gsc.query(g, prop, start, end, ("query", "page"), row_limit=5000)
        except Exception as exc:  # noqa: BLE001  (the checks still run on the page's own words)
            out.tally["Search Console was not read (%s)" % str(exc)[:60]] += 1
    map_rows = onpage.load_keyword_map()
    mode = "live" if ctx.live else "plan"
    results, entries = [], {}
    for pg, t, last in take:
        page = siteaudit.fetch_page(pg["url"], session=seo.http(), profile=p)
        if page.get("blocked") or not int(page.get("status") or 0):
            out.tally["a page was not read this week (%s)" % "; ".join(page.get("issues") or [])[:60]] += 1
            continue
        insp = gsc.inspect(g, prop, page["url"]) if signed and st["inspect"] else None
        me = siteaudit.url_key(page["url"])
        mine = [r for r in rows or [] if siteaudit.url_key(str(r.get("page") or "")) == me]
        a = onpage.audit(page, p, keyword_map=map_rows, gsc_rows=mine or None, siblings=pages, inspection=insp)
        results.append((page, a, last))
        entries[siteaudit.url_key(pg["url"])] = {
            "url": page["url"], "type": a["type"], "keyword": a["keyword"], "source": a["keyword_source"], "checked": day,
            "mode": mode, "fixes": len(a["findings"]), "fix_first": sum(1 for f in a["findings"] if f["severity"] == "fix first"),
            "top": (a["findings"][0]["what"] if a["findings"] else ""), "ids": [f["id"] for f in a["findings"]][:20],
            "index": (insp or {}).get("coverage") or (insp or {}).get("error") or ""}
    if entries:
        _keep(day, entries)
    files = seo.stage_files(ctx)
    csv_rows = []
    for page, a, _last in results:
        csv_rows += [dict(r, type=a["type"], keyword=a["keyword"]) for r in onpage.rows(a["findings"], page["url"])] or [
            {"url": page["url"], "order": 0, "severity": "", "id": "", "what": "nothing to fix", "current": "",
             "suggestion": "", "done_when": "", "type": a["type"], "keyword": a["keyword"]}]
    seo.write_csv(files / "page_checks.csv", csv_rows, onpage.ROW_FIELDS + ["type", "keyword"])
    total = sum(len(a["findings"]) for _p, a, _l in results)
    first = sum(1 for _p, a, _l in results for f in a["findings"] if f["severity"] == "fix first")
    out.acted = len(results)
    out.head = "Page checks: %d page%s checked of %d due (money pages and posts, each every %d days)%s." % (
        len(results), "" if len(results) == 1 else "s", len(waiting), int(st["days"]),
        (", %d fix%s, %d to fix first" % (total, "" if total == 1 else "es", first)) if total else ", nothing to fix")
    order = {s: i for i, s in enumerate(onpage.SEVERITY)}
    ranked = sorted(results, key=lambda r: (min([order[f["severity"]] for f in r[1]["findings"]] or [9]), r[0]["url"]))
    rest = len(waiting) - len(take)
    tail = (["%d more page%s due; the next run takes the oldest." % (rest, " is" if rest == 1 else "s are")] if rest > 0 else [])
    if not ctx.live:
        tail.append("Plan mode: kept as plan checks in the team's history; a live run checks every page again.")
    tail.append("Every finding: %s" % seo.link(ctx.task_id, files / "page_checks.csv"))
    # The file link is never the line the 12-line cap drops: a long run shows its worst pages and counts the rest.
    room = max(1, seo.MAX_LINES - len(out.lines) - len(tail) - (1 if len(ranked) > 1 else 0))
    for i, (page, a, _last) in enumerate(ranked):
        f = a["findings"]
        if i < room:
            bits = ["%s: %s" % (x["severity"], x["what"].rstrip(".")) for x in f[:2]]
            out.line("%s (%s%s)%s%s" % (onpage.path_of(page["url"]), onpage.TYPE_WORDS.get(a["type"], a["type"]),
                                        (", '%s'" % a["keyword"]) if a["keyword"] else "",
                                        (": " + "; ".join(bits)) if bits else ": nothing to fix",
                                        ("; and %d more" % (len(f) - 2)) if len(f) > 2 else ""))
        if f and f[0]["severity"] in ("fix first", "fix"):
            out.problem("%s (%s): %s (%d fix%s in page_checks.csv), for a person to fix on the website" % (
                onpage.path_of(page["url"]), onpage.TYPE_WORDS.get(a["type"], a["type"]), f[0]["what"].rstrip("."),
                len(f), "" if len(f) == 1 else "es"))
    if len(ranked) > room:
        out.line("And %d more page%s checked; each is in the file." % (len(ranked) - room, "" if len(ranked) - room == 1 else "s"))
    for x in tail:
        out.line(x)
