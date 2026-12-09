"""gbp_audit: the Google Business Profile checked against the map pack, with what to change first (Scout's
workflow, team/roster.yaml).

Where the facts come from: the Business Profile API when it is connected (the location's categories,
services, description, hours, service area, the last posts, the reviews, the last 28 days of views and
calls, last month's search terms), else the public listing through SerpApi by the place id, else the
business's own row in the map pack. The leaders come from one map search at the business's own spot.

What it checks, from the local SEO playbook (output/inbound_research/local_seo_playbook, sections 1 and
11): the name is the real name with no place or sales phrase (an owner decision when it is not); the
primary category is one the leaders really use and never a risky one (Foreclosure service implies the
rescue services state law regulates, Real estate agency needs a license; Google has no Real estate
investor or Home buyer category, so none is ever suggested); the description has no link, phone, price or
discount; hours are the hours a person answers (24 hours with nobody there is a suspension risk); a service
area business hides its street; services are listed; a post goes up every week; reviews keep pace with
the leaders; the website link is tagged so a visit from the profile is credited to it.

Identity changes (name, address, primary category, primary phone) are always marked the owner's decision,
one at a time with the old value written down. Money: up to three SerpApi searches. It writes nothing.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..autopilot import inbound_seo as seo
from inbound import compliance, gbp, nap, profile as prof, rankgrid, reviews, ytmeta  # noqa: E402
from inbound.serp import SearchBudget, SearchError  # noqa: E402

NAME = "gbp_audit"
MAX_SEARCHES = 3
NOW = None          # the selftest pins the clock


def _now() -> datetime:
    return NOW or datetime.now(timezone.utc)


def _hours_public(place: dict) -> int:
    h = place.get("operating_hours") or place.get("hours") or {}
    if isinstance(h, dict):
        return len(h)
    return len(h) if isinstance(h, list) else 0


def _all_day_public(place: dict) -> bool:
    h = place.get("operating_hours") or {}
    vals = list(h.values()) if isinstance(h, dict) else []
    return bool(vals) and all("24" in str(v) for v in vals)


def gather(p: dict, g, serp) -> dict:
    """Every fact the audit reads, from the best source that answered, plus where each came from."""
    acct, loc = gbp.ids(p)
    notes: list[str] = []
    out = {"source": "", "info": None, "public": None, "pack": None, "posts": None, "reviews": None,
           "performance": None, "keywords": None, "notes": notes}
    api, why = gbp.ready(p, g)
    if api:
        res = gbp.location(loc, google=g)
        if res["ok"]:
            out["info"], out["source"] = gbp.describe_location(res["location"]), "the Business Profile API"
            posts = gbp.local_posts(acct, loc, google=g, max_pages=1)
            out["posts"] = posts["posts"] if posts["ok"] else None
            rv = gbp.reviews(acct, loc, google=g, max_pages=2)
            if rv["ok"]:
                out["reviews"] = {"rows": reviews.from_gbp(rv["reviews"]), "count": rv.get("total"), "average": rv.get("average")}
            today = _now().date()
            perf = gbp.performance(loc, today - timedelta(days=30), today - timedelta(days=3), google=g)
            out["performance"] = perf if perf["ok"] else None
            last_month = (today.replace(day=1) - timedelta(days=1))
            kw = gbp.search_keywords(loc, last_month, last_month, google=g)
            out["keywords"] = kw["keywords"] if kw["ok"] else None
        else:
            notes.append("the Business Profile API did not answer (%s), so the public listing was read" % res["reason"])
    else:
        notes.append(why)
    pid = str(((p or {}).get("business") or {}).get("place_id") or (out["info"] or {}).get("place_id") or "")
    if serp is not None and serp.ready():
        if pid:
            try:
                out["public"] = (serp.place(pid) or {}).get("place_results") or None
                if out["public"] and not out["source"]:
                    out["source"] = "the public listing"
            except (SearchBudget, SearchError) as exc:
                notes.append("the public listing could not be read (%s)" % str(exc)[:100])
        where = seo.spot(p)
        if where:
            out["pack"] = seo.map_pack(serp, seo.main_keywords(p, 1), where[0], where[1], 13,
                                       rankgrid.Target.from_profile(p), depth=10)
            if not out["source"] and out["pack"].get("us"):
                out["source"] = "the business's own row in the map results"
    return out


def facts_of(g: dict) -> dict:
    """One set of facts, the API's first, then the public listing's, then the map row's."""
    info, pub, us = g.get("info") or {}, g.get("public") or {}, ((g.get("pack") or {}).get("us") or {})
    cats = info.get("categories") or seo.categories_of(pub) or us.get("categories") or []
    rv = g.get("reviews") or {}
    return {"title": info.get("title") or pub.get("title") or us.get("name") or "",
            "categories": cats, "phone": info.get("phone") or pub.get("phone") or "",
            "website": info.get("website") or pub.get("website") or "",
            "description": info.get("description") if info else (pub.get("description") or None),
            "hours": info.get("hours_periods") if info else (_hours_public(pub) if pub else None),
            "all_day": info.get("all_day") if info else _all_day_public(pub),
            "shows_address": info.get("shows_address") if info else None,
            "service_areas": info.get("service_areas") if info else None,
            "services": info.get("services") if info else None, "custom_services": info.get("custom_services") or [],
            "rating": rv.get("average") or pub.get("rating") or us.get("rating"),
            "reviews": rv.get("count") or pub.get("reviews") or us.get("reviews"),
            "review_rows": rv.get("rows"), "open_status": info.get("open_status") or "",
            "google_updated": info.get("google_updated"), "pending_edits": info.get("pending_edits"),
            "duplicate": info.get("duplicate")}


def checks_of(p: dict, f: dict, g: dict, now: datetime) -> list[dict]:
    """Each finding with its fix, its order and whether it is the owner's decision."""
    b = (p or {}).get("business") or {}
    out: list[dict] = []

    def add(rank: int, area: str, finding: str, fix: str, owner: bool = False) -> None:
        out.append({"rank": rank, "area": area, "finding": finding, "fix": fix, "owner_decision": owner})

    title = f["title"]
    if title:
        for x in compliance.check(title, "gbp_name", extra={"places": prof.places(p)}):
            add(1, "name", "the profile name '%s' carries %s" % (title, x.matched or "a sales phrase"),
                "use the real business name exactly as on the signs and papers; keep the DBA paperwork ready", True)
        if b.get("name") and nap.name_similarity(title, b["name"]) < 0.85:
            add(2, "name", "the profile name reads '%s' and the inbound profile says '%s'" % (title, b["name"]),
                "make the two match, one way or the other", True)
    if f.get("duplicate"):
        add(1, "profile", "Google marks this profile as a duplicate", "keep one profile for the business; never make a new one", True)
    if f.get("google_updated") or f.get("pending_edits"):
        add(2, "profile", "Google or the public changed something on the profile", "check it by hand and put back anything wrong", True)
    if f.get("open_status") and f["open_status"] != "OPEN":
        add(1, "profile", "the profile reads %s" % f["open_status"].lower().replace("_", " "), "fix the open status", True)
    pack = g.get("pack") or {}
    top = seo.pack_leaders(pack, 3)
    advice = seo.category_advice(f["categories"], [l["categories"] for l in top if l.get("categories")])
    for c, why in advice["risky"]:
        add(1, "category", "the profile carries the category %s" % c, "%s; the owner decides, one change at a time" % why, True)
    primary = (f["categories"] or [""])[0]
    if primary and primary.lower() != advice["suggest"].lower() and primary.lower() not in {
            c.lower() for c, _ in advice["leaders"]} and primary.lower() not in seo.RISKY:
        add(3, "category", "the primary category %s is not one the map-pack leaders use" % primary,
            "consider %s if it is true for the business; change one thing, then watch the grid for 3 to 4 weeks"
            % advice["suggest"], True)
    if not primary:
        theirs = ", ".join(c for c, _ in advice["leaders"][:3])
        add(3, "category", "the primary category could not be read",
            ("check it on the profile against the leaders' (%s)" % theirs) if theirs else "check it on the profile")
    if f.get("all_day"):
        add(1, "hours", "the profile says open 24 hours", "list the hours a person answers (24 hours with nobody there is a suspension risk)")
    elif f.get("hours") == 0:
        add(4, "hours", "no hours are listed", "list the hours a person answers")
    if f.get("shows_address") and b.get("service_area_business", True):
        add(1, "address", "the profile shows a street address while the business works as a service area business",
            "hide the street unless the office is staffed with a sign during the posted hours", True)
    if (f.get("service_areas") or 0) > 20:
        add(4, "service area", "%d service areas are listed (Google allows 20)" % f["service_areas"], "keep the 20 that matter")
    desc = f.get("description")
    if desc is not None:
        if not str(desc).strip():
            add(4, "description", "there is no description",
                "write about 750 characters on what the company does, where and how; no links, phone, prices or discounts")
        else:
            for x in compliance.blocking(compliance.check(str(desc), "gbp_description")):
                add(2, "description", "the description has %s" % x.message.split(" in the")[0], "take it out (Google rejects it)")
    if f.get("services") == 0:
        add(4, "services", "no services are listed",
            "add Google's predefined services, then your own: buying as-is, a rental with tenants, a house that needs repairs")
    for s in f.get("custom_services") or []:
        for x in compliance.blocking(compliance.check("%s %s" % (s["name"], s["description"]), "gbp_description")):
            add(3, "services", "the service '%s' has %s" % (s["name"], x.message.split(" in the")[0]), "take it out (Google rejects it)")
    phone = f.get("phone") or ""
    if phone and b.get("phone") and nap.phone_digits(phone) != nap.phone_digits(b["phone"]):
        add(2, "phone", "the profile phone %s is not the business phone %s" % (nap.pretty_phone(phone), nap.pretty_phone(b["phone"])),
            "use one main number everywhere (a tracking number only as the profile's primary, the real one as additional)", True)
    site = f.get("website") or ""
    if site and b.get("site") and nap.domain(site) != nap.domain(b["site"]):
        add(2, "website", "the profile links to %s, not %s" % (nap.domain(site), nap.domain(b["site"])), "link the business's own site")
    if site and "utm_" not in site:
        add(5, "website", "the profile's website link carries no tracking tags",
            "link %s so a visit from the profile is credited to it" % ytmeta.utm(site, source="google", medium="organic",
                                                                                  campaign="gbp-profile"))
    posts = g.get("posts")
    if posts is not None:
        stamps = sorted((str(x.get("createTime") or x.get("updateTime") or "") for x in posts), reverse=True)
        last = seo._when(stamps[0]) if stamps and stamps[0] else None
        if not last:
            add(4, "posts", "no posts yet", "post one update a week (posts older than six months archive)")
        elif (now - last).days > 7:
            add(4, "posts", "the last post went up %d days ago" % (now - last).days, "post one update a week")
    else:
        add(5, "posts", "posts are not readable without the Business Profile API", "post one update a week")
    count = int(f.get("reviews") or 0)
    rows = f.get("review_rows")
    stats = reviews.stats(rows, now=now) if rows else {"count": count, "average": f.get("rating"), "per_month": None,
                                                      "unreplied_low": 0}
    theirs = [{"name": l["name"], "reviews": l.get("reviews"), "rating": l.get("rating")} for l in top]
    for x in reviews.gap({"count": count, "average": f.get("rating"), "per_month": stats.get("per_month")}, theirs):
        add(3, "reviews", x, "ask every seller who closed (inbound_review_asks does), and reply to every review")
    if stats.get("unreplied_low"):
        n = int(stats["unreplied_low"])
        add(2, "reviews", "%d review%s of 1 to 3 stars %s no reply" % (n, "" if n == 1 else "s", "has" if n == 1 else "have"),
            "review_desk drafts the replies for a person to release")
    out.sort(key=lambda c: (c["rank"], c["area"]))
    return out


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    base = {"run_dir": str(folder)}
    p = seo.load_profile()
    gap = seo.profile_gap(p)
    if gap:
        return dict(base, ok=False, problem=gap)
    g = seo.google()
    serp, cb = seo.serp_client(NAME, MAX_SEARCHES)
    got = gather(p, g, serp)
    n, usd = seo.searches_cost(serp, cb)
    seo.book_task(task, usd, "Business Profile audit, %d searches" % n)
    base.update(searches=n, usd=usd)
    if not got["source"]:
        return dict(base, ok=False, problem="the profile could not be read: connect the Business Profile API (%s) or set "
                                            "business.place_id and SERPAPI_KEY. %s" % (gbp.CONNECT, "; ".join(got["notes"])[:200]))
    f = facts_of(got)
    now = _now()
    checks = checks_of(p, f, got, now)
    advice = seo.category_advice(f["categories"], [l["categories"] for l in seo.pack_leaders(got.get("pack"), 3)
                                                   if l.get("categories")])
    seo.write_json(files / "gbp_audit.json", {"source": got["source"], "facts": {k: v for k, v in f.items() if k != "review_rows"},
                                              "checks": checks, "categories": advice, "notes": got["notes"],
                                              "performance": got.get("performance"), "keywords": got.get("keywords")})
    seo.write_csv(files / "gbp_fixes.csv", checks, ["rank", "area", "finding", "fix", "owner_decision"])
    owner = sum(1 for c in checks if c["owner_decision"])
    lines = ["%d. %s: %s; %s%s" % (i, c["area"], c["finding"], c["fix"], " (the owner's decision)" if c["owner_decision"] else "")
             for i, c in enumerate(checks[:8], 1)] or ["Nothing to change: the profile matches what the playbook checks."]
    lines += advice["lines"][:1]
    perf = got.get("performance")
    if perf:
        t = perf["totals"]
        lines.append("Last four weeks: %d profile views, %d calls, %d website clicks, %d direction requests." % (
            perf["views"], t.get("CALL_CLICKS", 0), t.get("WEBSITE_CLICKS", 0), t.get("BUSINESS_DIRECTION_REQUESTS", 0)))
    kws = [k for k in (got.get("keywords") or []) if k.get("value")]
    if kws:
        lines.append("Searches that found the profile last month: %s." % ", ".join(
            "'%s' (%d)" % (k["keyword"], k["value"]) for k in kws[:5]))
    for note in got["notes"][:2]:
        lines.append("Note: %s." % note.rstrip("."))
    head = "Business Profile audit, read from %s: %d thing%s to change, %d of them the owner's decision." % (
        got["source"], len(checks), "" if len(checks) == 1 else "s", owner)
    return dict(base, ok=True, head=head, lines=lines, files=["gbp_fixes.csv", "gbp_audit.json"], checks=checks,
                categories=advice, source=got["source"])


def render(task: dict, result: dict) -> str:
    return seo.render_result(task, result, "The Business Profile audit")
