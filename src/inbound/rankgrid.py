"""Local rank grid (geogrid): where the business ranks in Google Maps for a keyword, as a searcher
standing at each point of a grid around the service area sees it.

Portable: standard library plus requests, no SiftStack imports (the community skills carry this file).

The metrics are the ones every geogrid tool reports:
- ARP, average rank position: the mean rank over the points where the business shows up at all.
- ATRP, average total rank position: the mean over every point scanned, a point where it does not show
  counted as depth + 1 (21 for a 20-deep scan). The honest number: ARP flatters a business that ranks
  well in the three points around its office and nowhere else.
- SoLV, share of local voice: the share of points where it ranks in the top 3, the map pack.
The same three numbers are worked out for every competitor seen on the grid, which is what tells you
who owns the map and where.

Cost: one SerpApi search per point per keyword (a 7 by 7 grid is 49 searches). The scan stops cleanly
when the budget says no and reports the points it never reached; it never guesses them.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import geo, nap
from .serp import SearchBudget, SearchError, local_results

DEPTH = 20


@dataclass
class Target:
    name: str = ""
    phone: str = ""
    website: str = ""
    place_id: str = ""
    cid: str = ""

    @classmethod
    def from_profile(cls, profile: dict) -> "Target":
        b = profile.get("business") or {}
        return cls(b.get("name", ""), b.get("phone", ""), b.get("site", ""), b.get("place_id", ""),
                   str(b.get("cid", "") or ""))

    def as_truth(self) -> dict:
        return {"name": self.name, "phone": self.phone, "website": self.website,
                "place_id": self.place_id, "cid": self.cid}


@dataclass
class Cell:
    point: dict
    rank: int | None = None
    matched_by: str = ""
    scanned: bool = False
    error: str = ""
    top: list[dict] = field(default_factory=list)       # the first three places at this point
    ranks: dict[str, int] = field(default_factory=dict)  # competitor key -> rank at this point


def _key(row: dict) -> str:
    return str(row.get("place_id") or row.get("data_cid") or nap.name_key(row.get("title", "")))


def listing(row: dict) -> dict:
    return {"name": row.get("title", ""), "phone": row.get("phone", ""), "website": row.get("website", ""),
            "place_id": row.get("place_id", ""), "cid": str(row.get("data_cid", "") or "")}


def find_rank(rows: list[dict], target: Target) -> tuple[int | None, str]:
    """The business's rank in one result list and the key that proved it ('' when absent). A weak
    name-only match counts only when the target gives no strong key to check against."""
    truth = target.as_truth()
    strong_known = bool(target.place_id or target.cid or nap.phone_digits(target.phone) or nap.domain(target.website))
    for i, row in enumerate(rows):
        m = nap.match(listing(row), truth)
        if m["is_us"] and (m["strength"] == "strong" or not strong_known):
            return int(row.get("position") or i + 1), m["by"]
    return None, ""


def scan(serp, keyword: str, points: list, target: Target, *, zoom: int = 13, depth: int = DEPTH,
         progress=None) -> dict:
    """Scan one keyword across the grid. serp is a serp.SerpApi. Returns a result dict that metrics(),
    competitors(), heatmap_svg() and compare() read, and that is safe to save as JSON."""
    cells: list[Cell] = []
    stopped = ""
    names: dict[str, dict] = {}
    for i, p in enumerate(points):
        pd = p.as_dict() if hasattr(p, "as_dict") else dict(p)
        cell = Cell(point=pd)
        if stopped:
            cells.append(cell)
            continue
        try:
            answer = serp.maps(keyword, pd["lat"], pd["lng"], zoom=zoom)
            rows = local_results(answer)[:depth]
            if depth > 20 and len(rows) == 20:
                rows += local_results(serp.maps(keyword, pd["lat"], pd["lng"], zoom=zoom, start=20))[:depth - 20]
        except SearchBudget as exc:
            stopped = "budget: %s" % str(exc)[:120]
            cells.append(cell)
            continue
        except SearchError as exc:
            cell.error = str(exc)[:160]
            cells.append(cell)
            continue
        cell.scanned = True
        cell.rank, cell.matched_by = find_rank(rows, target)
        for j, row in enumerate(rows):
            k = _key(row)
            if not k:
                continue
            rk = int(row.get("position") or j + 1)
            cell.ranks.setdefault(k, rk)
            if k not in names:
                names[k] = {"name": row.get("title", ""), "place_id": row.get("place_id", ""),
                            "rating": row.get("rating"), "reviews": row.get("reviews"),
                            "type": row.get("type", ""), "website": nap.domain(row.get("website", ""))}
        cell.top = [{"name": r.get("title", ""), "rating": r.get("rating"), "reviews": r.get("reviews")}
                    for r in rows[:3]]
        cells.append(cell)
        if progress:
            progress(i + 1, len(points))
    result = {"keyword": keyword, "zoom": zoom, "depth": depth, "target": target.as_truth(),
              "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "cells": [c.__dict__ for c in cells], "places": names, "stopped": stopped}
    result["metrics"] = metrics(result)
    return result


def _ranks(result: dict, key: str | None = None) -> list[int | None]:
    out = []
    for c in result["cells"]:
        if not c.get("scanned"):
            continue
        out.append(c.get("rank") if key is None else c.get("ranks", {}).get(key))
    return out


def metrics(result: dict, key: str | None = None) -> dict:
    """ARP, ATRP and SoLV for the business (key None) or one competitor (its key in result['places'])."""
    depth = int(result.get("depth") or DEPTH)
    ranks = _ranks(result, key)
    found = [r for r in ranks if r]
    n = len(ranks)
    return {"points": n, "found": len(found),
            "arp": round(sum(found) / len(found), 2) if found else None,
            "atrp": round(sum(r if r else depth + 1 for r in ranks) / n, 2) if n else None,
            "solv": round(100.0 * sum(1 for r in found if r <= 3) / n, 1) if n else 0.0,
            "top3": sum(1 for r in found if r <= 3), "top10": sum(1 for r in found if r <= 10),
            "not_scanned": sum(1 for c in result["cells"] if not c.get("scanned"))}


def competitors(result: dict, top: int = 10) -> list[dict]:
    """Every place seen on the grid with its own ARP, ATRP and SoLV, best share of voice first."""
    rows = []
    truth = result.get("target") or {}
    for k, info in result.get("places", {}).items():
        mine = nap.match({"name": info.get("name", ""), "place_id": info.get("place_id", ""),
                          "website": info.get("website", "")}, truth)
        if mine["is_us"]:
            continue
        m = metrics(result, k)
        if m["found"]:
            rows.append(dict(info, key=k, **m))
    rows.sort(key=lambda d: (-d["solv"], d["atrp"] or 99))
    return rows[:top]


def compare(prev: dict | None, cur: dict) -> list[str]:
    """What moved since the last scan of the same keyword, in plain words."""
    if not prev:
        return ["first scan of '%s'" % cur.get("keyword")]
    a, b = prev.get("metrics") or metrics(prev), cur.get("metrics") or metrics(cur)
    out = []
    if a.get("solv") is not None and b.get("solv") is not None and a["solv"] != b["solv"]:
        out.append("share of local voice %s from %.0f%% to %.0f%%" % ("up" if b["solv"] > a["solv"] else "down",
                                                                    a["solv"], b["solv"]))
    if a.get("atrp") and b.get("atrp") and abs(a["atrp"] - b["atrp"]) >= 0.5:
        out.append("average total rank %s from %.1f to %.1f" % ("improved" if b["atrp"] < a["atrp"] else "slipped",
                                                              a["atrp"], b["atrp"]))
    if a.get("found") != b.get("found"):
        out.append("showing at %d of %d points (was %d)" % (b["found"], b["points"], a["found"]))
    return out or ["no change worth noting for '%s'" % cur.get("keyword")]


def color(rank: int | None, depth: int = DEPTH) -> str:
    """Green for the map pack, amber for page one, red below it, gray where it does not show at all
    (a niche search often returns fewer than 20 places, so "20+" on the map means not shown)."""
    if not rank:
        return "#9AA3B2"
    if rank <= 3:
        return "#1B9E5A"
    if rank <= 10:
        return "#C9A227"
    return "#D1453B"


def _luminance(hexcolor: str) -> float:
    h = hexcolor.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ink(fill: str) -> str:
    """The label color with the higher contrast on a fill, navy or white, so a rank printed on a green,
    amber or gray dot stays readable (WCAG AA); white stays on the red dot."""
    lum = _luminance(fill)
    white = 1.05 / (lum + 0.05)
    navy = (lum + 0.05) / (_luminance("#0A1130") + 0.05)
    return "#FFFFFF" if white >= navy else "#0A1130"


def heatmap_svg(result: dict, cell: int = 52) -> str:
    """The grid as an SVG of numbered dots (north up). Plain, flat, readable in light and dark."""
    cells = result["cells"]
    rows = max(c["point"]["row"] for c in cells) + 1
    cols = max(c["point"]["col"] for c in cells) + 1
    w, h = cols * cell + 24, rows * cell + 64
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
             'font-family="system-ui, -apple-system, Segoe UI, sans-serif">' % (w, h, w, h),
             '<rect width="100%" height="100%" fill="#FFFFFF"/>',
             '<text x="12" y="22" font-size="14" fill="#0A1130">%s</text>' % _esc(result.get("keyword", ""))]
    m = result.get("metrics") or metrics(result)
    parts.append('<text x="12" y="40" font-size="11" fill="#4A5468">ATRP %s, SoLV %s%%, found at %s of %s points</text>'
                 % (m.get("atrp"), m.get("solv"), m.get("found"), m.get("points")))
    for c in cells:
        x = 12 + c["point"]["col"] * cell + cell / 2
        y = 52 + c["point"]["row"] * cell + cell / 2
        r = c.get("rank") if c.get("scanned") else None
        fill = color(r) if c.get("scanned") else "#E4E7EC"
        label = str(r) if r else ("20+" if c.get("scanned") else "?")
        parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s"/>' % (x, y, cell * 0.38, fill))
        parts.append('<text x="%.1f" y="%.1f" font-size="12" text-anchor="middle" fill="%s" '
                     'font-weight="600">%s</text>' % (x, y + 4, ink(fill), label))
    parts.append("</svg>")
    return "".join(parts)


def _font(size: int):
    """A real font where one exists (DejaVu on Linux, Arial or Segoe on Windows), else Pillow's own."""
    from PIL import ImageFont
    for name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "arial.ttf", "segoeui.ttf", "Helvetica.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def heatmap_png(result: dict, path: str, cell: int = 64) -> str | None:
    """The same picture as a PNG (Slack previews PNGs, not SVGs), with a legend. Needs Pillow; None
    without it."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    cells = result["cells"]
    rows = max(c["point"]["row"] for c in cells) + 1
    cols = max(c["point"]["col"] for c in cells) + 1
    width = max(cols * cell + 24, 420)
    img = Image.new("RGB", (width, rows * cell + 112), "#FFFFFF")
    d = ImageDraw.Draw(img)
    big, small, num = _font(17), _font(12), _font(15)
    m = result.get("metrics") or metrics(result)
    d.text((12, 8), str(result.get("keyword", ""))[:60], fill="#0A1130", font=big)
    d.text((12, 32), "ATRP %s   SoLV %s%%   in the map pack at %s of %s points"
           % (m.get("atrp"), m.get("solv"), m.get("top3"), m.get("points")), fill="#4A5468", font=small)
    top = 58
    for c in cells:
        cx = 12 + c["point"]["col"] * cell + cell // 2
        cy = top + c["point"]["row"] * cell + cell // 2
        r = c.get("rank") if c.get("scanned") else None
        fill = color(r) if c.get("scanned") else "#E4E7EC"
        rad = int(cell * 0.38)
        d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=fill)
        label = str(r) if r else ("20+" if c.get("scanned") else "?")
        box = d.textbbox((0, 0), label, font=num) if hasattr(d, "textbbox") else (0, 0, len(label) * 7, 12)
        d.text((cx - (box[2] - box[0]) / 2, cy - (box[3] - box[1]) / 2 - 2), label, fill=ink(fill), font=num)
    y = top + rows * cell + 14
    x = 12
    for fill, words in (("#1B9E5A", "1-3 map pack"), ("#C9A227", "4-10"), ("#D1453B", "11-20"),
                        ("#9AA3B2", "not shown"), ("#E4E7EC", "not scanned")):
        d.ellipse((x, y, x + 12, y + 12), fill=fill)
        d.text((x + 17, y - 1), words, fill="#4A5468", font=small)
        x += 30 + int(d.textlength(words, font=small) if hasattr(d, "textlength") else len(words) * 7)
    img.save(path)
    return path


def summary_lines(result: dict, top: int = 3) -> list[str]:
    m = result.get("metrics") or metrics(result)
    lines = ["'%s': showing at %d of %d points, %d in the map pack (SoLV %.0f%%), ATRP %s"
             % (result.get("keyword"), m["found"], m["points"], m["top3"], m["solv"] or 0, m["atrp"])]
    for c in competitors(result, top):
        lines.append("%s: SoLV %.0f%%, ATRP %s, %s reviews" % (c["name"], c["solv"], c["atrp"], c.get("reviews") or 0))
    if result.get("stopped"):
        lines.append("stopped early (%s); %d points not scanned" % (result["stopped"], m["not_scanned"]))
    return lines


def save(result: dict, path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def grid_points(profile: dict, size: int = 7, spacing_mi: float = 1.0) -> list:
    """The grid for a profile: centered on the business's map spot, else the service area's center."""
    b = profile.get("business") or {}
    area = profile.get("service_area") or {}
    center = area.get("center") or {}
    lat = b.get("lat") or center.get("lat")
    lng = b.get("lng") or center.get("lng")
    if lat is None or lng is None:
        raise ValueError("the profile needs business lat/lng or service_area.center to place a grid")
    return geo.square_grid(float(lat), float(lng), size, spacing_mi)
