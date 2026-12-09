"""seo_plan: the SEO content plan, one cluster per seller avatar (Scout's workflow, team/roster.yaml).

inbound/seoplan.py builds it: for each of the seven seller avatars in the market's order (the seller seed's shares
when Penn has run one, else the default launch order), then the general questions, the pillar page (the avatar's
landing page and keyword) and its spokes (the avatar's own video topics, the seller topic bank, its keyword seeds
and, when the inbound Google sign-in reads Search Console, the searches the site already shows up for), each spoke
marked have, draft or missing against the posts Remy has recorded (inbound/videoblog.records()). When Scout's
keyword map exists (keyword_map), its missing and weak question pages lead each cluster's spokes in priority order,
with the questions AI answers leave the business out of beside them (labelled so). Then the gaps in
order, the next 90 days (one video a week with its post the same week, its Business Profile post and Shorts, one
link push a month for the best published post, a refresh of the top posts each quarter), the internal links each
cluster needs, and the posts due a refresh.

Read only and free: Search Console is read when connected, nothing is written anywhere but the run folder.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from .. import config, slack, store

NAME = "seo_plan"


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _pace(payload: dict) -> int:
    inputs = payload.get("inputs") or {}
    raw = "%s %s" % (inputs.get("pace") or "", payload.get("details") or "")
    m = re.search(r"\b([123])\s*(?:videos?\s*)?(?:a|per)\s*week\b", raw, re.I) or re.match(r"\s*([123])\s*$",
                                                                                        str(inputs.get("pace") or ""))
    return int(m.group(1)) if m else 1


def run(task: dict) -> dict:
    from inbound import seoplan, videoblog
    from inbound import profile as prof
    from ..autopilot import inbound_content as ic
    from . import seller_avatars
    folder = _folder(task)
    payload = store.payload_of(task)
    p = ic.profile_now()
    why = ic.profile_problem(p)
    if why:
        return {"ok": False, "problem": why, "run_dir": str(folder)}
    market = str((payload.get("inputs") or {}).get("market") or "").strip()
    sizing = seller_avatars.sizing(market)
    from inbound import avatars
    basis = avatars.rank_basis(sizing)
    rows, note, failed = ic.search_rows(p, 90)
    written = videoblog.records()
    # The site's own posts count as written too, read from its last crawl (without them a site with 16 posts
    # read "0 have" in every cluster).
    from ..autopilot import inbound_seo as seo
    site = str(((p or {}).get("business") or {}).get("site") or "")
    crawl = (seo.last_crawl(site) or {}) if site else {}
    mine = {str(r.get("url") or "").rstrip("/").lower() for r in written}
    on_site = [r for r in seoplan.site_posts(crawl.get("pages") or [], p) if r["url"].rstrip("/").lower() not in mine]
    have = written + on_site
    # The keyword map (keyword_map) and the questions AI answers leave the business out of lead each cluster's
    # spokes when they exist; with neither, the clusters come from the avatars, the bank and Search Console.
    kmap, cgaps = ic.keyword_map_rows(), ic.content_gap_rows()
    cls = seoplan.clusters(p, have, sizing=sizing, gsc_rows=rows, keyword_map=kmap, content_gaps=cgaps)
    plan = seoplan.plan_90(p, have, _pace(payload), start=None, clusters=cls, gsc_rows=rows, today=ic.business_today())
    gaps = seoplan.gaps(cls)
    files = folder / "files"
    (files / "seo_plan.md").write_bytes(seoplan.markdown(p, cls, plan, basis=basis).encode("utf-8"))
    (files / "seo_plan.json").write_bytes(json.dumps({"clusters": cls, "plan": plan, "gaps": gaps,
                                                      "link_map": seoplan.link_map(cls), "basis": basis},
                                                     indent=1, default=str).encode("utf-8"))
    out_rows = seoplan.rows(cls)
    with (files / "seo_plan.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["rank", "avatar", "kind", "status", "keyword", "title", "url", "source"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(out_rows)
    published = sum(1 for r in written if r.get("status") == "published")
    return {"ok": True, "run_dir": str(folder), "files": ["seo_plan.md", "seo_plan.csv", "seo_plan.json"],
            "basis": basis, "clusters": [{"name": c["name"], "counts": c["counts"], "pillar": c["pillar"]["status"]}
                                         for c in cls],
            "gaps": [{"name": g["name"], "video": g["video"], "source": g["source"]} for g in gaps[:5]],
            "gap_count": len(gaps), "weeks": [{"starts": w["starts_text"], "video": w["video"],
                                               "push": (w.get("link_push") or {}).get("asset", ""),
                                               "refresh": bool(w.get("refresh"))} for w in plan["weeks"][:4]],
            "refresh": [d["title"] for d in plan["refresh_due"][:3]], "best": (plan.get("best_asset") or {}).get("title"),
            "posts": len(written), "published": published, "site_posts": len(on_site), "crawled": bool(crawl),
            "search_note": note, "search_failed": failed,
            "search_rows": len(rows or []), "notes": plan["notes"], "example": prof.is_example(p),
            "map_rows": len(kmap), "map_spokes": sum(1 for c in cls for s in c["spokes"] if s["source"] == "map"),
            "gap_spokes": sum(1 for c in cls for s in c["spokes"] if s["source"] == "gap")}


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "No SEO plan yet: %s." % str(result.get("problem") or "no reason given").rstrip(".")
    on_site = "%d on the site, " % result["site_posts"] if result.get("crawled") else ""
    lines = ["SEO content plan: %d clusters, posts %s%d written here (%d published), %d gaps (%s)." % (
        len(result["clusters"]), on_site, result["posts"], result["published"], result["gap_count"],
        result["basis"])]
    if result.get("example"):
        lines.append("This uses the invented example business; set up the real profile before acting on it.")
    if result.get("map_rows"):
        lines.append("Spokes from the keyword map: %d; from questions AI answers leave you out of: %d." % (
            result.get("map_spokes", 0), result.get("gap_spokes", 0)))
    elif result.get("gap_spokes"):
        lines.append("Spokes from questions AI answers leave you out of: %d (no keyword map yet: run keyword_map)." %
                     result["gap_spokes"])
    for c in result["clusters"]:
        n = c["counts"]
        pillar = {"have": "pillar page set", "stand-in": "pillar is the landing variant",
                  "missing": "no pillar yet"}.get(c["pillar"], c["pillar"])
        weak = (", %d weak" % n["weak"]) if n.get("weak") else ""
        lines.append("%s: %d have, %d draft, %d missing%s; %s." % (c["name"], n["have"], n["draft"], n["missing"], weak,
                                                                 pillar))
    if result.get("gaps"):
        lines.append("Film next: %s." % "; ".join("%s (%s)" % (g["video"], g["name"].lower()) for g in result["gaps"][:3]))
    for w in result.get("weeks") or []:
        extra = (" Link push for %s." % w["push"]) if w.get("push") else ""
        extra += " Refresh the top posts." if w.get("refresh") else ""
        lines.append("Week of %s: %s, its post the same week.%s" % (w["starts"], w["video"], extra))
    if result.get("refresh"):
        lines.append("Due a refresh: %s." % "; ".join(result["refresh"]))
    note = result.get("search_note") or ""
    if note and not result.get("search_rows"):
        lines.append("%s." % (note[:1].upper() + note[1:]).rstrip("."))
    for n in (result.get("notes") or [])[:2]:
        lines.append(n)
    shown = [("%s: %s" % (n, u)) if u else n for n, u in
             [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    return "\n".join(lines)
