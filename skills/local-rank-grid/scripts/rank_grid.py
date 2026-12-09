#!/usr/bin/env python3
"""Local rank grid (geogrid): where the business ranks in Google Maps for a keyword, as a searcher standing
at each point of a grid around the service area sees it, with ARP, ATRP and share of local voice (SoLV) for
the business and every competitor seen, a heatmap, and what moved since the last scan.

    python rank_grid.py doctor --example
    python rank_grid.py plan --example --keyword "we buy houses" [--size 7 --spacing 1]
    python rank_grid.py scan --profile me.json --keyword "we buy houses" [--keyword "sell my house fast"] [--commit]
    python rank_grid.py report --file ~/SiftStack/inbound/rank_grid/we-buy-houses/scan_20261204-150000.json
    python rank_grid.py compare --keyword "we buy houses"
    python rank_grid.py history --keyword "we buy houses"
    python rank_grid.py rivals --profile me.json --keyword "we buy houses" [--rivals "A, b.example"] [--commit]

A scan costs one SerpApi search per point per keyword (a 7 by 7 grid is 49). It prints the cost and stops
unless --commit is given, never spends past that quote, and caches every answer so a re-run is free. It
reads Google Maps results through SerpApi's API; it never scrapes Google itself. Scans are saved as JSON
(plus an SVG heatmap, and a PNG when Pillow is installed) so the next scan can be compared with this one.

rivals is the map gap: the three businesses above you on Google Maps, compared with you on about thirty
checks, the steps all three share and you don't, a dashboard and what moved since the last run. About 13
SerpApi searches without DataForSEO, or 5 searches and about $0.27 of DataForSEO with it (DATAFORSEO_LOGIN
and DATAFORSEO_PASSWORD), which adds links, name searches and directories.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
EXAMPLE = SKILL_DIR / "data" / "example_profile.json"
sys.path.insert(0, str(HERE))

from inbound import geo, nap, rankgrid  # noqa: E402
from inbound import serp as serp_mod  # noqa: E402
from inbound.serp import SearchBudget, SerpApi  # noqa: E402

AREA = "rank_grid"
AIVIS_MODEL = "openai/gpt-6.1-terra:online"   # the AI answers model, as in local_seo.py and the team's model file


# ---------------------------------------------------------------------- plumbing every command shares
def die(msg: str, code: int = 2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def load_env_file() -> None:
    """A .env in the current folder fills keys the shell has not set. Values are never printed."""
    f = Path.cwd() / ".env"
    if not f.is_file():
        return
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k.startswith("export "):
            k = k[7:].strip()
        v = v.strip().strip('"').strip("'")
        if k and v:
            os.environ.setdefault(k, v)


def normal(p: dict) -> dict:
    p = dict(p or {})
    for k in ("business", "service_area", "keywords", "ads", "voice", "tracking_numbers"):
        if not isinstance(p.get(k), dict):
            p[k] = {}
    if not isinstance(p.get("competitors"), list):
        p["competitors"] = []
    p["business"].setdefault("service_area_business", True)
    return p


def load_profile(args) -> dict:
    """--example, else --profile, else the file INBOUND_PROFILE names. The profile must name the business."""
    if getattr(args, "example", False):
        path = EXAMPLE
    else:
        raw = getattr(args, "profile", None) or os.environ.get("INBOUND_PROFILE") or ""
        if not raw:
            die("no business profile: pass --profile your_profile.json (copy %s and fill it in), or --example "
                "to try the invented business" % EXAMPLE)
        path = Path(raw).expanduser()
    if not path.is_file():
        die("no profile file at %s" % path)
    try:
        p = normal(json.loads(path.read_text(encoding="utf-8")))
    except ValueError as exc:
        die("%s is not valid JSON: %s" % (path, exc))
    if not p["business"].get("name"):
        die("%s has no business.name; the grid matches results against the business's real name" % path)
    if p["business"].get("example"):
        print("Note: this is the invented example business. Use your own profile before acting on anything.\n")
    return p


def out_root(args) -> Path:
    if getattr(args, "out", None):
        d = Path(args.out).expanduser()
    else:
        d = Path(os.environ.get("INBOUND_OUT") or (Path.home() / "SiftStack" / "inbound")).expanduser() / AREA
    d.mkdir(parents=True, exist_ok=True)
    return d


def cache_dir() -> Path:
    return Path(os.environ.get("INBOUND_CACHE") or (Path.home() / "SiftStack" / "cache" / "serpapi")).expanduser()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:60] or "keyword"


def search_price() -> float:
    return float(os.environ.get("SERPAPI_USD") or serp_mod.USD_PER_SEARCH)


# ---------------------------------------------------------------------- the grid
def center_of(p: dict) -> tuple[float, float]:
    b, area = p["business"], p["service_area"]
    c = area.get("center") or {}
    lat, lng = b.get("lat") or c.get("lat"), b.get("lng") or c.get("lng")
    if lat is None or lng is None:
        die("the profile needs business.lat and business.lng (or service_area.center) to place the grid; a "
            "service area business centers it on its verified address, where Maps still ranks it from")
    return float(lat), float(lng)


def points_for(p: dict, args) -> list:
    lat, lng = center_of(p)
    if args.shape == "circle":
        radius = args.radius or (args.size // 2) * args.spacing
        return geo.circle_grid(lat, lng, radius, args.spacing)
    return geo.square_grid(lat, lng, args.size, args.spacing)


def describe(points: list, args, zoom: int) -> str:
    rows = max(pt.row for pt in points) + 1
    if args.shape == "circle":
        return "%d points in a circle (spacing %.2f miles), zoom %d" % (len(points), args.spacing, zoom)
    return "%d by %d grid, %d points, %.2f miles apart (about %.1f miles across), zoom %d" % (
        rows, rows, len(points), args.spacing, (rows - 1) * args.spacing, zoom)


def keywords_of(args, p: dict) -> list[str]:
    kws = [k.strip() for k in (args.keyword or []) if k.strip()]
    if not kws:
        kws = [k for k in ((p.get("keywords") or {}).get("core") or [])[:1]]
    if not kws:
        die("pass --keyword (repeat it for more than one), or set keywords.core in the profile")
    return kws


def weak_match_note(t: rankgrid.Target) -> str:
    if t.place_id or t.cid:
        return ""
    if nap.phone_digits(t.phone) or nap.domain(t.website):
        return ("No business.place_id: results are matched on the phone or the website. Add the place id for "
                "a sure match.")
    return ("Warning: no place id, phone or website in the profile, so results are matched on the name alone, "
            "which is weak (a same-named business would count as you).")


# ---------------------------------------------------------------------- saving and reading scans
def save_scan(folder: Path, result: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stem = "scan_%s" % datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = folder / ("%s.json" % stem)
    rankgrid.save(result, str(path))
    return path


def scans_in(folder: Path) -> list[Path]:
    return sorted(folder.glob("scan_*.json")) if folder.is_dir() else []


def load_scan(path: Path) -> dict:
    try:
        r = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        die("cannot read %s: %s" % (path, exc))
    if not isinstance(r, dict) or "cells" not in r:
        die("%s is not a saved rank grid scan" % path)
    r.setdefault("metrics", rankgrid.metrics(r))
    return r


def heatmaps(result: dict, json_path: Path) -> list[str]:
    svg = json_path.with_suffix(".svg")
    svg.write_text(rankgrid.heatmap_svg(result), encoding="utf-8")
    made = [str(svg)]
    png = rankgrid.heatmap_png(result, str(json_path.with_suffix(".png")))
    if png:
        made.append(png)
    else:
        made.append("(no PNG: Pillow is not installed; pip install pillow for one)")
    return made


def print_result(result: dict, top: int) -> None:
    for line in rankgrid.summary_lines(result, top=0):
        print("  %s" % line)
    comps = rankgrid.competitors(result, top)
    if comps:
        print("  Who owns the map (best share of local voice first):")
        for c in comps:
            print("    %-36s SoLV %5.1f%%  ATRP %5s  found at %2d points  %s reviews" % (
                str(c.get("name"))[:36], c["solv"], c["atrp"], c["found"], c.get("reviews") or 0))


# ---------------------------------------------------------------------- commands
def cmd_doctor(args) -> int:
    p = load_profile(args)
    b, area = p["business"], p["service_area"]
    c = area.get("center") or {}
    checks = [
        ("business.lat / lng or service_area.center", bool((b.get("lat") and b.get("lng")) or c.get("lat")),
         "where the grid stands"),
        ("business.place_id or cid", bool(b.get("place_id") or b.get("cid")), "a sure match (strongest key)"),
        ("business.phone", bool(nap.phone_digits(b.get("phone", ""))), "a strong match when there is no place id"),
        ("business.site", bool(b.get("site")), "a strong match by website domain"),
        ("keywords.core", bool((p.get("keywords") or {}).get("core")), "the default keyword"),
    ]
    print("Profile: %s" % b.get("name"))
    for name, ok, what in checks:
        print("  %-42s %-8s %s" % (name, "set" if ok else "missing", what))
    print("Keys (values are never printed):")
    print("  %-14s %-8s every scan (one search a point)" % ("SERPAPI_KEY", "set" if os.environ.get("SERPAPI_KEY") else "not set"))
    print("  %-14s %-8s optional: your plan's price a search (default $%.2f)" % (
        "SERPAPI_USD", "set" if os.environ.get("SERPAPI_USD") else "not set", serp_mod.USD_PER_SEARCH))
    dfs = bool(os.environ.get("DATAFORSEO_LOGIN") and os.environ.get("DATAFORSEO_PASSWORD"))
    print("  %-14s %-8s optional for rivals: links, name searches and directories (DATAFORSEO_LOGIN and "
          "DATAFORSEO_PASSWORD)" % ("DATAFORSEO", "set" if dfs else "not set"))
    print("  %-14s %-8s optional for rivals: a model's answers beside Google's AI Mode (INBOUND_AIVIS_MODEL picks "
          "it)" % ("OPENROUTER", "set" if os.environ.get("OPENROUTER_API_KEY") else "not set"))
    try:
        import PIL  # noqa: F401
        print("  Pillow         installed (PNG heatmaps)")
    except ImportError:
        print("  Pillow         not installed (SVG heatmaps only; pip install pillow for PNG)")
    print("Free with no key: plan, report, compare, history.")
    return 0


def cmd_plan(args) -> int:
    p = load_profile(args)
    pts = points_for(p, args)
    zoom = args.zoom or geo.zoom_for_spacing(args.spacing)
    kws = keywords_of(args, p)
    per = len(pts) * (2 if args.depth > 20 else 1)
    print("Grid: %s" % describe(pts, args, zoom))
    print("Keywords: %s" % ", ".join(kws))
    print("Cost: %d SerpApi searches a keyword%s, %d in all, about $%.2f at $%.3f a search." % (
        per, " (at most; a second page only where the first is full)" if args.depth > 20 else "",
        per * len(kws), per * len(kws) * search_price(), search_price()))
    note = weak_match_note(rankgrid.Target.from_profile(p))
    if note:
        print(note)
    s, w, n, e = geo.bounds(pts)
    print("Covers %.4f,%.4f to %.4f,%.4f. Run 'scan' with the same settings and --commit." % (s, w, n, e))
    return 0


def cmd_scan(args) -> int:
    p = load_profile(args)
    pts = points_for(p, args)
    zoom = args.zoom or geo.zoom_for_spacing(args.spacing)
    kws = keywords_of(args, p)
    per = len(pts) * (2 if args.depth > 20 else 1)
    quote = per * len(kws)
    cap = args.max_searches or quote
    print("Grid: %s" % describe(pts, args, zoom))
    print("Rank grid for %s: up to %d SerpApi searches, about $%.2f at $%.3f a search (SERPAPI_USD sets the price)."
          % (", ".join("'%s'" % k for k in kws), cap, cap * search_price(), search_price()))
    note = weak_match_note(rankgrid.Target.from_profile(p))
    if note:
        print(note)
    if not args.commit:
        print("Nothing was searched. Add --commit to run it%s." % ("" if os.environ.get("SERPAPI_KEY")
                                                                 else " (and set SERPAPI_KEY first, from serpapi.com)"))
        return 0
    if not os.environ.get("SERPAPI_KEY"):
        die("SERPAPI_KEY is not set. Get a key at serpapi.com, export it (or put it in a .env in this folder) "
            "and run again.")
    used = [0]

    def on_search(engine: str, usd: float) -> None:
        if used[0] >= cap:
            raise SearchBudget("reached the %d searches this run was quoted (--max-searches raises it)" % cap)
        used[0] += 1
    serp = SerpApi(cache_dir=cache_dir(), on_search=on_search)
    target = rankgrid.Target.from_profile(p)
    root = out_root(args)
    for kw in kws:
        print("\n'%s'" % kw)
        result = rankgrid.scan(serp, kw, pts, target, zoom=zoom, depth=args.depth,
                               progress=lambda i, n: print("  point %d of %d" % (i, n), end="\r"))
        print()
        folder = root / slug(kw)
        prev_files = scans_in(folder)
        prev = load_scan(prev_files[-1]) if prev_files else None
        path = save_scan(folder, result)
        print_result(result, args.top)
        for line in rankgrid.compare(prev, result):
            print("  Since the last scan: %s" % line)
        print("  Saved: %s" % path)
        for h in heatmaps(result, path):
            print("  Heatmap: %s" % h)
    print("\nPaid %d searches, %d from cache." % (serp.paid, serp.cached))
    return 0


def cmd_report(args) -> int:
    path = Path(args.file).expanduser()
    result = load_scan(path)
    print("'%s', scanned %s at zoom %s, %d points deep %s" % (result.get("keyword"), result.get("at"),
                                                               result.get("zoom"), len(result["cells"]),
                                                               result.get("depth")))
    print_result(result, args.top)
    if args.previous:
        for line in rankgrid.compare(load_scan(Path(args.previous).expanduser()), result):
            print("  Since %s: %s" % (Path(args.previous).name, line))
    for h in heatmaps(result, path):
        print("  Heatmap: %s" % h)
    return 0


def cmd_compare(args) -> int:
    if args.files:
        if len(args.files) != 2:
            die("--files takes two saved scans: the earlier one, then the later one")
        prev, cur = (load_scan(Path(f).expanduser()) for f in args.files)
    else:
        if not args.keyword:
            die("pass --keyword (compares its two latest saved scans) or --files EARLIER LATER")
        files = scans_in(out_root(args) / slug(args.keyword[0]))
        if len(files) < 2:
            die("fewer than two saved scans of '%s' in %s" % (args.keyword[0], out_root(args) / slug(args.keyword[0])))
        prev, cur = load_scan(files[-2]), load_scan(files[-1])
    print("'%s': %s against %s" % (cur.get("keyword"), cur.get("at"), prev.get("at")))
    for line in rankgrid.compare(prev, cur):
        print("  %s" % line)
    return 0


def cmd_history(args) -> int:
    if not args.keyword:
        die("pass --keyword")
    folder = out_root(args) / slug(args.keyword[0])
    files = scans_in(folder)
    if not files:
        print("No saved scans of '%s' in %s yet." % (args.keyword[0], folder))
        return 0
    print("%-22s %8s %8s %8s %8s" % ("scanned", "points", "found", "ATRP", "SoLV %"))
    for f in files:
        r = load_scan(f)
        m = r["metrics"]
        print("%-22s %8s %8s %8s %8s" % (r.get("at", f.stem)[:22], m["points"], m["found"], m["atrp"], m["solv"]))
    return 0


def gap_root(args) -> Path:
    """Where the map gap keeps its runs: <out>/map_gap/<date>/, beside the rank grid's saved scans."""
    return out_root(args) / "map_gap"


def cmd_rivals(args) -> int:
    """The map gap. The logic lives in inbound/mapgap.py; this command picks the keys, the caps and the files."""
    from inbound import mapgap
    p = load_profile(args)
    center_of(p)
    kws = [k.strip() for k in (args.keyword or []) if k and k.strip()][:5] or mapgap.money_keywords(p, 3)
    named = mapgap.parse_rivals(args.rivals or "")
    serp_ok = bool(os.environ.get("SERPAPI_KEY"))
    dfs_ok = bool(os.environ.get("DATAFORSEO_LOGIN") and os.environ.get("DATAFORSEO_PASSWORD"))
    if not serp_ok and not dfs_ok:
        die("The map gap needs SERPAPI_KEY (serpapi.com: the map searches, listing lookups, review reads and Google's "
            "AI Mode). DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD (dataforseo.com) are optional and add links, name "
            "searches and directories. Export them, or put them in a .env in this folder, and run again.")
    model = ((args.ai_model or os.environ.get("INBOUND_AIVIS_MODEL") or AIVIS_MODEL).strip()
             if os.environ.get("OPENROUTER_API_KEY") else "")
    root = gap_root(args)
    today = datetime.now(timezone.utc).date().isoformat()
    saved = mapgap.previous_from_dir(root)
    if saved and not args.refresh and saved.get("date") == today and mapgap.reusable(saved, kws, named):
        print("Answered from the run saved today at %s (nothing searched; --refresh searches again)." % saved.get("at"))
        print_gap(saved, root / saved["date"], mapgap)
        return 0
    near = mapgap.nearby_places(p, not args.no_nearby)
    pl = mapgap.plan(p, keywords=kws, dfs_ready=dfs_ok, serp_ready=serp_ok, ai_model=bool(model),
                     directories=not args.no_directories, ai_check=not args.no_ai, nearby=len(near),
                     nearby_points=any(x.get("point") for x in near), usd_per_search=search_price(),
                     max_searches=args.max_searches)
    print("Map gap for %s: %s." % (", ".join("'%s'" % k for k in kws), mapgap.plan_head(pl)))
    for line in pl["lines"]:
        print("  %s" % line)
    if dfs_ok:
        print("  DataForSEO is capped at $%.2f for this run (--max-usd)." % args.max_usd)
    if not args.commit:
        print("Nothing was searched. Add --commit to run it.")
        return 0
    used = [0]

    def on_search(engine: str, usd: float) -> None:
        if used[0] >= args.max_searches:
            raise SearchBudget("reached this run's %d SerpApi searches (--max-searches raises it)" % args.max_searches)
        used[0] += 1
    serp = SerpApi(cache_dir=cache_dir(), on_search=on_search) if serp_ok else None
    dfs = None
    if dfs_ok:
        from inbound import dataforseo
        dfs = dataforseo.client(max_usd=args.max_usd)
    prev = mapgap.previous_from_dir(root, before=today)
    print("Searching the map and reading the four businesses (their sites politely, up to %d pages each); this "
          "takes a minute or two." % mapgap.PAGES)
    try:
        run = mapgap.run(p, serp=serp, dfs=dfs, keywords=kws, rivals=named or None, nearby=not args.no_nearby,
                         directories=not args.no_directories, ai_check=not args.no_ai, ai_model=model,
                         fresh=args.refresh, prev=prev, max_searches=args.max_searches)
    except ValueError as exc:
        die(str(exc))
    if not any(m.get("rows") for m in run["map"]):
        why = next(iter((run.get("search_errors") or {}).values()), "") or "no places came back"
        die("The map could not be read (%s)." % str(why)[:200])
    folder = root / run["date"]
    grid_files = scans_in(out_root(args) / slug(run["main_keyword"]))
    grid = load_scan(grid_files[-1]) if grid_files else None
    mapgap.write_files(run, folder, grid)
    print_gap(run, folder, mapgap)
    return 0


def print_gap(run: dict, folder: Path, mapgap) -> None:
    print("\n%s" % run["verdict"])
    for kw in run["keywords"]:
        where = ("not searched" if kw in (run.get("search_errors") or {})
                 else mapgap.position_text(run["positions"].get(kw)))
        print("  '%s': %s" % (kw, where))
    top = mapgap.top_actions(run)
    if top:
        print("First steps:")
        for i, a in enumerate(top, 1):
            print("  %d. %s Done when: %s." % (i, a["text"], a["done_when"]))
    for m in run.get("moved") or []:
        print("  Since the last run: %s" % m)
    for u in list(run.get("notes") or []) + list(run.get("unmeasured") or []):
        print("  Not measured: %s" % u)
    for name in ("map_gap.html", "checks.csv", "actions.csv", "map_gap.json"):
        print("  Saved: %s" % (folder / name))
    print(("%s %s" % (mapgap.cost_line(run.get("cost") or {}), mapgap.next_line(run))).strip())


# ---------------------------------------------------------------------- argument parsing
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--profile", help="your business profile JSON (default: the file INBOUND_PROFILE names)")
    common.add_argument("--example", action="store_true", help="use the invented example business")
    common.add_argument("--out", help="folder for saved scans (default ~/SiftStack/inbound/rank_grid)")
    grid = argparse.ArgumentParser(add_help=False)
    grid.add_argument("--keyword", action="append", help="a search phrase (repeat for more than one)")
    grid.add_argument("--size", type=int, default=7, help="points a side for a square grid (made odd)")
    grid.add_argument("--spacing", type=float, default=1.0, help="miles between points")
    grid.add_argument("--zoom", type=int, default=0, help="maps zoom (default: picked from the spacing)")
    grid.add_argument("--shape", choices=("square", "circle"), default="square")
    grid.add_argument("--radius", type=float, default=0.0, help="miles from center for --shape circle")
    grid.add_argument("--depth", type=int, default=20, help="results read a point (over 20 costs a second page)")
    grid.add_argument("--top", type=int, default=8, help="competitors to list")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", parents=[common], help="what the profile and the keys allow")
    sub.add_parser("plan", parents=[common, grid], help="the grid and its cost, without searching")
    s = sub.add_parser("scan", parents=[common, grid], help="run the grid (paid, needs --commit)")
    s.add_argument("--commit", action="store_true", help="run the searches")
    s.add_argument("--max-searches", type=int, default=0, help="stop after this many searches (default: the quote)")
    r = sub.add_parser("report", parents=[common], help="metrics, competitors and heatmaps from a saved scan")
    r.add_argument("--file", required=True)
    r.add_argument("--previous", help="an earlier saved scan to compare with")
    r.add_argument("--top", type=int, default=8)
    c = sub.add_parser("compare", parents=[common], help="what moved between two saved scans")
    c.add_argument("--keyword", action="append")
    c.add_argument("--files", nargs="+")
    h = sub.add_parser("history", parents=[common], help="every saved scan of a keyword")
    h.add_argument("--keyword", action="append")
    g = sub.add_parser("rivals", parents=[common], help="the map gap: the three above you, compared (paid, needs --commit)")
    g.add_argument("--keyword", action="append", help="a search phrase (repeat, up to 5; default: keywords.core)")
    g.add_argument("--rivals", default="", help="up to 3 names or websites to compare with, comma separated")
    g.add_argument("--commit", action="store_true", help="run the searches")
    g.add_argument("--max-usd", type=float, default=0.50, help="most DataForSEO this run may spend (default 0.50)")
    g.add_argument("--max-searches", type=int, default=16, help="most SerpApi searches this run may make (default 16)")
    g.add_argument("--refresh", action="store_true", help="search again even if today's run can answer")
    g.add_argument("--ai-model", default="", help="a web-searching OpenRouter model for the AI answers check "
                                                  "(default INBOUND_AIVIS_MODEL, then %s; needs "
                                                  "OPENROUTER_API_KEY)" % AIVIS_MODEL)
    g.add_argument("--no-ai", action="store_true", help="skip the AI answers check")
    g.add_argument("--no-directories", action="store_true", help="skip the directory checks")
    g.add_argument("--no-nearby", action="store_true", help="skip the nearby place searches")
    return ap


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_env_file()
    args = build_parser().parse_args(argv)
    return {"doctor": cmd_doctor, "plan": cmd_plan, "scan": cmd_scan, "report": cmd_report,
            "compare": cmd_compare, "history": cmd_history, "rivals": cmd_rivals}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
