"""local_competitors: who owns the map pack right now for the main seller searches, as a homeowner standing
at the business's spot sees it (Scout's workflow, team/roster.yaml).

Three searches instead of a 49-point grid: the profile's first three core keywords (we buy houses, sell my
house fast, cash home buyers by default) searched in Google Maps at the business's own pin. Out come each
search's top places with their categories, ratings, review counts and websites, where the business itself
ranks, which places hold the top three most often, and what categories those leaders really use (the only
categories Scout ever suggests: Google has no "Real estate investor" or "Home buyer" category).

Money: one SerpApi search a keyword, inside the inbound team's day caps. It writes nothing to any account.
"""
from __future__ import annotations

from datetime import datetime, timezone

from ..autopilot import inbound_seo as seo
from inbound import history, rankgrid, reviews  # noqa: E402  (src/ is on the path; inbound_seo makes sure)

NAME = "local_competitors"


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    base = {"run_dir": str(folder)}
    p = seo.load_profile()
    gap = seo.profile_gap(p, ("business lat/lng or service_area.center",))
    if gap:
        return dict(base, ok=False, problem=gap)
    lat, lng = seo.spot(p)
    words = seo.main_keywords(p, 3)
    serp, cb = seo.serp_client(NAME, len(words))
    if not serp.ready():
        return dict(base, ok=False, problem="the SerpApi key has not been set up (SERPAPI_KEY), so the map was not read")
    pack = seo.map_pack(serp, words, lat, lng, 13, rankgrid.Target.from_profile(p), depth=10)
    n, usd = seo.searches_cost(serp, cb)
    seo.book_task(task, usd, "local competitors, %d searches" % n)
    base.update(searches=n, usd=usd)
    if not any(e.get("rows") for e in pack["keywords"]):
        why = pack.get("stopped") or next((e.get("error") for e in pack["keywords"] if e.get("error")), "") or "no places came back"
        return dict(base, ok=False, problem="the map could not be read (%s)" % why[:160])
    rows = []
    for e in pack["keywords"]:
        for r in e.get("rows") or []:
            rows.append(dict(r, keyword=e["keyword"]))
    seo.write_csv(files / "map_pack.csv", rows, ["keyword", "rank", "name", "categories", "rating", "reviews", "website",
                                                 "place_id", "is_us"])
    lines = [seo.pack_line(e) for e in pack["keywords"]]
    leaders = seo.pack_leaders(pack, 3)
    holding = [l for l in leaders if l.get("top3")]
    if holding:
        lines.append("Holding the map: " + "; ".join("%s (top 3 for %d of %d searches, %s reviews, %s stars)" % (
            l["name"], l["top3"], len(words), l.get("reviews") or 0, l.get("rating") or "no") for l in holding) + ".")
    us = pack.get("us")
    advice = seo.category_advice((us or {}).get("categories") or [], [l["categories"] for l in leaders if l["categories"]])
    lines += advice["lines"][:2]
    if us:
        ours = {"count": int(us.get("reviews") or 0), "average": us.get("rating"), "per_month": None}
        lines += [seo.sentence(x) for x in reviews.gap(ours, [{"name": l["name"], "reviews": l.get("reviews"),
                                                               "rating": l.get("rating")} for l in leaders])]
    else:
        lines.append("The business did not show in the first 10 places for any of these searches at its own spot.")
    site_of = {r["name"]: r.get("website") or "" for r in rows if r.get("name") and not r.get("is_us")}
    try:   # the link builder looks for these names on cash buyer lists (inbound_links.competitors)
        history.snapshot(NAME, seo.local_day(datetime.now(timezone.utc)), {"leaders": [
            {"name": l["name"], "website": l.get("website") or site_of.get(l["name"], "")}
            for l in (pack.get("leaders") or [])[:10] if l.get("name")]})
    except Exception:  # noqa: BLE001  (a convenience for another workflow; this answer stands without it)
        pass
    top = holding[0]["name"] if holding else "nobody"
    head = "Map pack at the business's spot for %d searches: %s holds the top three most." % (len(words), top)
    return dict(base, ok=True, head=head, lines=lines, files=["map_pack.csv"], leaders=pack["leaders"],
                categories=advice["leaders"], us=us)


def render(task: dict, result: dict) -> str:
    return seo.render_result(task, result, "The map pack check")
