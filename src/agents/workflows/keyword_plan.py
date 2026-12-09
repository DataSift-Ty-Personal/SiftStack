"""keyword_plan: the seller keyword universe for the service area, by intent and place, with the negative
list and, when Google Ads is connected, Keyword Planner's monthly searches and suggested bids (Penn's
workflow, team/roster.yaml).

The universe comes from inbound/keywords.py: what sellers type ("we buy houses", "sell my house fast",
"sell house as is", and one group per seller avatar from inbound/avatars.py, such as an inherited house or a
rental with tenants), each with the cities and counties served and the "near me" form, every buyer, renter and
job search left out. An avatar's exact seeds are marked exact match only. With the install's own
Google Ads account connected (inbound/gads.py), Keyword Planner adds each keyword's average monthly searches,
competition and top-of-page bid range, plus ideas the universe did not have (still held to the negative list
and the trademark list).

Free: Keyword Planner costs nothing to ask. Nothing is written to the ad account.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from .. import config, slack, store

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import avatars, gads, keywords  # noqa: E402
from inbound import profile as profile_mod  # noqa: E402

NAME = "keyword_plan"
PROFILE = None
SEEDS = 12                  # seed phrases sent to Keyword Planner
IDEAS_KEPT = 60             # new ideas kept beyond the universe


def _profile() -> dict:
    return PROFILE if PROFILE is not None else profile_mod.load()


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _write(path: Path, rows: list[dict], cols: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def planner(p: dict, groups: dict) -> tuple[dict, list[dict], str]:
    """(keyword -> metrics, new ideas, a note). Empty with a note when Google Ads is not connected or refuses."""
    ads = gads.client(p)
    if not ads.ready():
        return {}, [], "Keyword Planner is not connected (missing: %s), so there are no volumes yet" % ", ".join(ads.missing())
    places = keywords.places_of(p)
    seeds = [kw for g in ("core", "speed", "as_is") for kw in (groups.get(g) or [])
             if any(pl in kw for pl in places[:2])][:SEEDS] or [kw for v in groups.values() for kw in v][:SEEDS]
    area = p.get("service_area") or {}
    geo = []
    try:
        names = ["%s, %s" % (c, area.get("state", "")) for c in (area.get("cities") or [])[:5]]
        geo = [g["id"] for g in gads.geo_suggest(ads, names) if g.get("id")] if names else []
    except gads.AdsError:
        geo = []
    try:
        ideas = gads.keyword_ideas(ads, seeds, geo_ids=geo or (gads.US,))
    except gads.AdsError as exc:
        return {}, [], "Keyword Planner could not be read (%s)" % str(exc)[:200]
    universe = {kw for v in groups.values() for kw in v}
    metrics = {i["keyword"]: i for i in ideas}
    new = [i for i in ideas if i["keyword"] not in universe and not keywords.negative_hit(i["keyword"])
           and not keywords.trademark_hit(i["keyword"])]
    new.sort(key=lambda i: -i["avg_monthly_searches"])
    where = "the service area" if geo else "the whole country (the cities were not found)"
    return metrics, new[:IDEAS_KEPT], "Keyword Planner volumes are for %s, %d seed phrases" % (where, len(seeds))


def run(task: dict) -> dict:
    folder = _folder(task)
    base = {"run_dir": str(folder)}
    p = _profile()
    if not (p.get("business") or {}).get("name"):
        return dict(base, ok=False, problem="no inbound business profile is set up yet",
                    missing=[m for m, _ in profile_mod.doctor(p)][:4])
    groups = keywords.universe(p)
    exact = keywords.exact_only(p)
    metrics, ideas, note = planner(p, groups)
    rows = []
    for g, words in groups.items():
        aid = avatars.avatar_for_group(g)
        for kw in words:
            m = metrics.get(kw) or {}
            only = kw in exact
            rows.append({"group": g, "avatar": "" if aid == avatars.GENERAL else aid, "keyword": kw,
                         "match": "exact only" if only else "phrase and exact", "phrase": "" if only else '"%s"' % kw,
                         "exact": "[%s]" % kw, "avg_monthly_searches": m.get("avg_monthly_searches", ""),
                         "competition": m.get("competition", ""), "low_bid": m.get("low_bid", ""),
                         "high_bid": m.get("high_bid", "")})
    files = folder / "files"
    cols = ["group", "avatar", "keyword", "match", "phrase", "exact", "avg_monthly_searches", "competition", "low_bid",
            "high_bid"]
    _write(files / "keywords.csv", rows, cols)
    negs = [{"negative": n, "match": "broad"} for n in keywords.NEGATIVES] + \
           [{"negative": n, "match": "phrase"} for n in keywords.PHRASE_NEGATIVES]
    _write(files / "negatives.csv", negs, ["negative", "match"])
    made = ["keywords.csv", "negatives.csv"]
    if ideas:
        _write(files / "ideas.csv", ideas, ["keyword", "avg_monthly_searches", "competition", "competition_index", "low_bid", "high_bid"])
        made.append("ideas.csv")
    with_volume = [r for r in rows if r["avg_monthly_searches"] not in ("", None)]
    top = sorted(with_volume, key=lambda r: -int(r["avg_monthly_searches"] or 0))[:5]
    by_avatar = [{"avatar": a, "name": avatars.name_of(a), "group": avatars.google_group(a),
                  "keywords": len(groups.get(avatars.google_group(a)) or []),
                  "exact_only": sum(1 for kw in groups.get(avatars.google_group(a)) or [] if kw in exact),
                  "sensitive": avatars.sensitive(a)} for a in avatars.ORDER if avatars.google_group(a) in groups]
    return dict(base, ok=True, groups={g: len(v) for g, v in groups.items()}, keywords=len(rows), avatars=by_avatar,
                negatives=len(negs), trademarks=list(keywords.TRADEMARKS), volumes=len(with_volume), note=note,
                top=[(r["keyword"], r["avg_monthly_searches"], r["high_bid"]) for r in top],
                ideas=[(i["keyword"], i["avg_monthly_searches"]) for i in ideas[:5]], files=made)


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        miss = result.get("missing") or []
        return "No keyword plan yet: %s.%s" % (result.get("problem") or "no reason given",
                                               (" Set up first: %s." % ", ".join(miss)) if miss else "")
    g = result.get("groups") or {}
    biggest = ", ".join("%s %d" % (k, v) for k, v in sorted(g.items(), key=lambda kv: -kv[1])[:5])
    lines = ["Seller keywords: %s across %d ad groups (%s), %d negatives." % (
        "{:,}".format(result["keywords"]), len(g), biggest, result["negatives"])]
    if result.get("avatars"):
        lines.append("One group per seller avatar: " + "; ".join(
            "%s %d (%d exact only)" % (a["name"], a["keywords"], a["exact_only"]) for a in result["avatars"]) + ".")
        sens = [a["name"] for a in result["avatars"] if a.get("sensitive")]
        if sens:
            lines.append("%s go in their own campaign with no audience lists: Google treats those searches as "
                         "sensitive." % ", ".join(sens))
    if result.get("top"):
        lines.append("Most searched: " + ", ".join("%s (%s a month, top bid $%s)" % t for t in result["top"]) + ".")
    if result.get("ideas"):
        lines.append("New ideas from Keyword Planner: " + ", ".join("%s (%s)" % i for i in result["ideas"]) + ".")
    if result.get("note"):
        lines.append(result["note"] + ".")
    lines.append("Never in an ad's text: %s (trademarks; bidding on them is legal, writing them is not)." % ", ".join(
        result.get("trademarks") or []))
    links = [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]
    shown = [("%s: %s" % (n, u)) if u else n for n, u in links]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    return "\n".join(lines)
