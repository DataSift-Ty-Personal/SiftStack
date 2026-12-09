"""rank_grid: where the business ranks in Google Maps for one keyword, across a grid of points over the
service area (Scout's workflow, team/roster.yaml).

A keyword in; out come the three numbers every grid tool reports (the average rank where the business
shows up, the average total rank over every point, and the share of points where it sits in the map
pack), the competitors who own each part of the map, a heatmap picture, the grid as JSON, and the change
since the last scan of the same keyword.

Money: one SerpApi search a point (a 7 by 7 grid is 49), each counted against the inbound team's own day
caps (inbound/spendcap.py) before it is made, and booked to the brain's spend ledger after. The grid's
size, spacing and per-run cap are the inbound_rank_grid stage's, so an ask and the weekly scan measure
the same thing. Answers are kept on disk for 12 hours, so asking again the same morning costs nothing.
It writes nothing to any account.
"""
from __future__ import annotations

from .. import store
from ..autopilot import inbound_seo as seo
from inbound import geo, history, rankgrid, spendcap  # noqa: E402  (src/ is on the path; inbound_seo makes sure)

NAME = "rank_grid"


def run(task: dict) -> dict:
    inputs = store.payload_of(task).get("inputs") or {}
    kw = " ".join(str(inputs.get("keyword") or "").split())[:80]
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    base = {"keyword": kw, "run_dir": str(folder)}
    if not kw:
        return dict(base, ok=False, problem="a rank grid needs a keyword, for example we buy houses knoxville")
    p = seo.load_profile()
    gap = seo.profile_gap(p, ("business lat/lng or service_area.center",))
    if gap:
        return dict(base, ok=False, problem=gap)
    st = seo.settings(seo.stage_block(seo.STAGE_IDS["rankgrid"]), "rankgrid")
    size, spacing, depth = int(st["size"]), float(st["spacing_mi"]), int(st["depth"])
    try:
        pts = rankgrid.grid_points(p, size, spacing)
    except ValueError as exc:
        return dict(base, ok=False, problem=str(exc))
    zoom = int(st["zoom"]) or geo.zoom_for_spacing(spacing)
    need = len(pts) * (2 if depth > 20 else 1)
    cap = min(int(st["max_searches"]), need)
    left = spendcap.searches_left()
    if left < len(pts):
        return dict(base, ok=False, problem="the inbound team has %d SerpApi searches left today and this grid needs %d; "
                                            "ask again tomorrow, or shrink the grid in the inbound_rank_grid stage block"
                                            % (left, len(pts)))
    serp, cb = seo.serp_client(NAME, cap)
    if not serp.ready():
        return dict(base, ok=False, problem="the SerpApi key has not been set up (SERPAPI_KEY), so no grid was scanned")
    result = rankgrid.scan(serp, kw, pts, rankgrid.Target.from_profile(p), zoom=zoom, depth=depth)
    n, usd = seo.searches_cost(serp, cb)
    seo.book_task(task, usd, "rank grid '%s', %d searches" % (kw, n))
    base.update(searches=n, usd=usd)
    if not any(c.get("scanned") for c in result["cells"]):
        why = result.get("stopped") or next((c.get("error") for c in result["cells"] if c.get("error")), "") or "no answer"
        return dict(base, ok=False, problem="no point of the grid could be scanned (%s)" % why[:160])
    gid = history.save_grid(result)
    prev = history.last_grid(kw, before_id=gid)
    stem = "grid_%s" % seo.slug(kw)
    made = []
    if rankgrid.heatmap_png(result, str(files / (stem + ".png"))):
        made.append(stem + ".png")
    rankgrid.save(result, str(files / (stem + ".json")))
    made.append(stem + ".json")
    comp = rankgrid.competitors(result, 25)
    seo.write_csv(files / (stem + "_competitors.csv"), comp,
                  ["name", "solv", "atrp", "arp", "found", "top3", "points", "rating", "reviews", "type", "website"])
    made.append(stem + "_competitors.csv")
    m = result["metrics"]
    lines = [seo.grid_line(kw, result, prev)]
    for c in comp[:4]:
        lines.append("%s: in the map pack at %d points (share %.0f%%), average total rank %s, %s reviews" % (
            c["name"], c["top3"], c["solv"], c["atrp"], c.get("reviews") or 0))
    if result.get("stopped"):
        lines.append("Stopped early (%s); %d points were not scanned and are shown gray." % (result["stopped"][:120], m["not_scanned"]))
    head = "Map rank for '%s' on a %dx%d grid, %d points %.1f miles apart: in the map pack at %d of %d points." % (
        kw, size, size, len(pts), spacing, m["top3"], m["points"])
    return dict(base, ok=True, head=head, lines=lines, files=made, metrics=m, grid_id=gid)


def render(task: dict, result: dict) -> str:
    text = seo.render_result(task, result, "The rank grid")
    if result.get("ok"):
        text += "\nPaid %d searches (about $%.2f); answers are kept 12 hours, so asking again today costs nothing." % (
            int(result.get("searches") or 0), float(result.get("usd") or 0))
    return text
