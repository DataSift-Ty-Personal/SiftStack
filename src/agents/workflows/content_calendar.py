"""content_calendar: the next four weeks of content (Remy's workflow, team/roster.yaml).

One local YouTube video a week, the Shorts it should yield, one Business Profile post topic a week and one page
update, from inbound/content.calendar. Each video's blog post goes up the same week (video_blog), and when the link
builder is installed the month gets one link push for the best published post (link_outreach). The videos come first from what people already search: Search Console's
queries sitting on page two and the queries that name a place in the service area, when the inbound Google
sign-in and the property exist. Then, in turn, the keyword map's missing and weak pages that a video answers
(keyword_map, best priority first) and the questions AI answers leave the business out of (the saved content
gaps). The seller topic bank fills the rest (probate and inherited houses, tenants,
repairs and as-is, closing costs, timelines, how a cash offer is worked out, selling or listing, liens, divorce
and moves handled with care, foreclosure explained and never promised away). Each week's Business Profile post is
the post made from its video, handed to the post stage when that post is marked published; the bank's post topic
stays as the backup.

Read only and free: it writes nothing to any account and saves nothing for the post stage. The weekly stage
inbound_content_week plans the coming week on Fridays and is what hands the post topics to Scout. "6 weeks" in
the ask plans six instead of four (at most twelve).
"""
from __future__ import annotations

import csv
import json
import re
from datetime import timedelta
from pathlib import Path

from .. import config, slack, store

NAME = "content_calendar"


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _weeks(payload: dict) -> int:
    inputs = payload.get("inputs") or {}
    raw = "%s %s" % (inputs.get("weeks") or "", payload.get("details") or "")
    m = re.search(r"\b(\d{1,2})\s*weeks?\b", raw, re.I) or re.match(r"\s*(\d{1,2})\s*$", str(inputs.get("weeks") or ""))
    return max(1, min(int(m.group(1)), 12)) if m else 4


def run(task: dict) -> dict:
    from inbound import content
    from inbound import profile as prof
    from ..autopilot import inbound_content as ic
    folder = _folder(task)
    p = ic.profile_now()
    why = ic.profile_problem(p)
    if why:
        return {"ok": False, "problem": why, "run_dir": str(folder)}
    weeks = _weeks(store.payload_of(task))
    rows, note, failed = ic.search_rows(p, 28)
    start = content.next_monday(ic.business_today())
    # The weekly stage may already have planned the coming week (and handed its posts to Scout): that week stands
    # as planned, and the rest of the month carries on from topics not made recently.
    stored = ic.planned_week(start)
    skip = ic.recent_topics(start) + ([stored["video"]["topic"]] if stored else [])
    # Each week's video gets its post the same week (video_blog); with the link builder installed, the month also
    # gets one link push for the best published post (link_outreach).
    links = ic.link_assets()
    # The keyword map's missing and weak pages and the questions AI answers leave the business out of pick the
    # weeks after Search Console; with neither, the plan is what it was before.
    more = {"link_assets": links, "keyword_map": ic.keyword_map_rows(), "content_gaps": ic.content_gap_rows()}
    if stored and weeks == 1:
        cal = content.calendar(p, weeks=1, gsc_rows=rows, start=start, exclude=skip, **more)
        cal["weeks"] = [stored]
    elif stored:
        cal = content.calendar(p, weeks=weeks - 1, gsc_rows=rows, start=start + timedelta(days=7), exclude=skip,
                               **more)
        for w in cal["weeks"]:
            w["week"] += 1
        cal["weeks"] = [stored] + cal["weeks"]
        cal["start"] = start.isoformat()
    else:
        cal = content.calendar(p, weeks=weeks, gsc_rows=rows, start=start, exclude=skip, **more)
    if stored:
        cal.setdefault("notes", []).append("Week 1 is the plan the weekly stage already made (its posts are with Scout).")
    files = folder / "files"
    business = (p.get("business") or {}).get("name") or ""
    (files / "content_calendar.md").write_text(content.calendar_markdown(cal, business), encoding="utf-8")
    (files / "content_calendar.json").write_text(json.dumps(cal, indent=1), encoding="utf-8")
    rows_out = content.calendar_rows(cal)
    with (files / "content_calendar.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["week", "starts", "type", "topic", "place", "why"])
        w.writeheader()
        for r in rows_out:
            w.writerow(r)
    return {"ok": True, "run_dir": str(folder), "files": ["content_calendar.md", "content_calendar.csv",
                                                          "content_calendar.json"],
            "weeks": len(cal["weeks"]), "start": cal["start"], "source": cal["source"], "lines": content.calendar_lines(cal),
            "search_note": note, "search_failed": failed, "picks": cal["search"]["picks"],
            "sources": cal.get("sources") or [], "map_picks": (cal.get("map") or {}).get("picks", 0),
            "gap_picks": (cal.get("gaps") or {}).get("picks", 0),
            "example": prof.is_example(p), "notes": cal.get("notes") or []}


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "No content plan yet: %s." % (result.get("problem") or "no reason given").rstrip(".")
    if result.get("sources"):
        from inbound import content
        source = "from %s" % content.source_words(result["sources"])
    else:
        source = {"search": "from Search Console", "mixed": "from Search Console and the seller topic bank"}.get(
            result.get("source"), "from the seller topic bank")
    lines = ["Content plan, %d weeks from %s (%s):" % (result["weeks"], result["start"], source)]
    if result.get("example"):
        lines.append("This uses the invented example business; set up the real profile before any of it is filmed.")
    lines += list(result.get("lines") or [])
    note = result.get("search_note") or ""
    if note and result.get("source") == "bank":
        lines.append("%s." % (note[:1].upper() + note[1:]).rstrip("."))
    for n in result.get("notes") or []:
        if not n.startswith("No Search Console rows"):
            lines.append(n)
    shown = [("%s: %s" % (n, u)) if u else n for n, u in
             [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    return "\n".join(lines)
