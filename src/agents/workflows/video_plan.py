"""video_plan: one local YouTube video planned end to end on paper (Remy's workflow, team/roster.yaml).

A topic in ("how probate works in Knox County"); out comes inbound/content.video_plan: a 6 to 12 minute outline
in the house skeleton (hook, promise with the soft push, the steps, the local specifics with a source slot for
every figure, the objections, one ask), the two-table run of show, the shot list and b-roll, three titles that
name the place, a description led by a tracked link, the chapter plan, 10 to 15 tags, a thumbnail brief, and the
Shorts it should yield.

The description's search paragraph and the opening line are drafted by the model (inbound/drafts.py) when it is
on and inside the inbound team's day cap; each passes the copy rules and may state no number the plan does not,
or the template's line stands. A person films, edits, approves and publishes; nothing here posts or writes.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .. import config, slack, store

NAME = "video_plan"
DESC_SYSTEM = ("You write the search paragraph of a YouTube description for a local home buyer's video: 3 to 5 "
               "plain sentences. Name the place and the topic in the first sentence. Say what the video covers and "
               "who it is from; promise no outcome. No links, no phone numbers, no prices, no dates.")
HOOK_SYSTEM = ("You write the first spoken line of a local YouTube video for homeowners: one or two sentences, under "
               "30 words, that name the place and say what the viewer will learn. Never say the viewer is in a hard "
               "situation.")


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def run(task: dict) -> dict:
    from inbound import content
    from inbound import profile as prof
    from ..autopilot import inbound_content as ic
    folder = _folder(task)
    payload = store.payload_of(task)
    topic = str((payload.get("inputs") or {}).get("topic") or "").strip() or str(payload.get("details") or "").strip()[:200]
    if not topic:
        return {"ok": False, "problem": "name the video's topic, for example how probate works in Knox County",
                "run_dir": str(folder)}
    p = ic.profile_now()
    why = ic.profile_problem(p)
    if why:
        return {"ok": False, "problem": why, "run_dir": str(folder)}
    plan = content.video_plan(topic, p)
    ground = content.plan_ground(plan)
    steps = [ln["step_name"] for s in plan["outline"] for ln in s["lines"] if ln.get("step_name")]
    user = ("Topic: %s. Place: %s, %s. Business: %s. The video covers, in order: %s. Write the paragraph." % (
        plan["subject"], plan["place"], plan["state"], (p.get("business") or {}).get("name") or "the business",
        "; ".join(steps)))
    d1 = ic.draft_prose(int(task["id"]), system=DESC_SYSTEM, user=user, channel="social_post",
                        fallback=plan["summary"], ground=ground, facts=content.facts_of(p), what="video description")
    opening = plan["outline"][0]["lines"][0]["line"]
    d2 = ic.draft_prose(int(task["id"]), system=HOOK_SYSTEM,
                        user="Topic: %s. Place: %s. The template's line: %s" % (plan["subject"], plan["place"], opening),
                        channel="social_post", fallback=opening, ground=ground, what="opening line")
    drafted = []
    if d1["source"] == "model" or d2["source"] == "model":
        plan = content.video_plan(topic, p, summary=d1["text"] if d1["source"] == "model" else None,
                                  hook=d2["text"] if d2["source"] == "model" else None)
        drafted = [w for w, d in (("the description", d1), ("the opening line", d2)) if d["source"] == "model"]
    files = folder / "files"
    (files / "video_plan.md").write_text(content.video_markdown(plan), encoding="utf-8")
    (files / "description.txt").write_text(plan["description"] + "\n", encoding="utf-8")
    (files / "video_plan.json").write_text(json.dumps(plan, indent=1, default=str), encoding="utf-8")
    _csv(files / "run_of_show.csv", plan["run_of_show"], ["n", "section", "line", "mode", "sees"])
    _csv(files / "assets.csv", plan["assets"], ["id", "kind", "what", "maker", "file", "status", "privacy"])
    checks = content.split_checks(plan["checks"])
    usd = round(float(d1.get("usd") or 0) + float(d2.get("usd") or 0), 4)
    return {"ok": True, "run_dir": str(folder), "subject": plan["subject"], "place": plan["place"],
            "minutes": plan["minutes"], "sections": len(plan["outline"]), "chapters": len(plan["chapters"]),
            "figures": len(plan["figures"]), "titles": plan["titles"], "thumbnail": plan["thumbnail"].get("text") or "",
            "shorts": [s["hook"] for s in plan["shorts"]], "blocking": checks["block"], "warnings": len(checks["warn"]),
            "advice": checks["advice"], "needs": plan["needs"], "care_notes": plan["care_notes"], "drafted": drafted,
            "draft_notes": [d["why"] for d in (d1, d2) if d.get("why")] + plan.get("notes", []), "usd": usd,
            "example": prof.is_example(p),
            "files": ["video_plan.md", "run_of_show.csv", "assets.csv", "description.txt", "video_plan.json"]}


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "No video plan yet: %s." % (result.get("problem") or "no reason given").rstrip(".")
    lines = ["Video plan: %s in %s, about %d minutes (%d sections, %d chapters, %d local facts to source)." % (
        result["subject"], result["place"], result["minutes"], result["sections"], result["chapters"], result["figures"])]
    for i, t in enumerate(result.get("titles") or [], 1):
        lines.append("Title %d: %s" % (i, t))
    if result.get("thumbnail"):
        thumb = result["thumbnail"] if result["thumbnail"][-1:] in ".?!" else result["thumbnail"] + "."
        lines.append("Thumbnail text: %s Shorts it should yield: %d." % (thumb, len(result.get("shorts") or [])))
    for n in result.get("care_notes") or []:
        lines.append("Care: %s" % n)
    if result.get("blocking"):
        lines.append("Fix before filming: %s" % "; ".join(result["blocking"][:3]))
    elif result.get("advice"):
        lines.append("Packaging: %s" % "; ".join(result["advice"][:2]))
    else:
        lines.append("Checks: clean%s." % (" (%d copy notes for a person in the file)" % result["warnings"]
                                            if result.get("warnings") else ""))
    if result.get("drafted"):
        lines.append("Drafted by the model and checked: %s." % " and ".join(result["drafted"]))
    for n in result.get("needs") or []:
        lines.append("Missing: %s." % n)
    if result.get("example"):
        lines.append("This uses the invented example business; set up the real profile first.")
    lines.append("Needs a person: filming, consent, the privacy check at full size, music, the title pick, the publish go.")
    shown = [("%s: %s" % (n, u)) if u else n for n, u in
             [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    return "\n".join(lines)
