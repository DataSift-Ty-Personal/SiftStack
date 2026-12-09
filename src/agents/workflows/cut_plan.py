"""cut_plan: a long video or a recorded call cut into Shorts on paper (Remy's workflow, team/roster.yaml).

The captions come the same way as for youtube_metadata: a caption or transcript file posted in the thread, or a
YouTube link through yt-dlp when it is installed. A cut plan needs times, so a transcript with none is answered
with how to get the VTT or SRT. Out come inbound/content.shorts_from_cues's self-contained 25 to 60 second
windows (a hook in the first sentence, a real payoff, never a start that leans on what came before), each with
its in and out times, a hook card of 6 to 12 words, captions re-timed to the clip (four words a card, checked
for bad stamps), post copy, and the filler words an editor may cut (suggestions, never automatic).

The model rewrites each clip's post text when it is on; it must pass the social post rules and use only numbers
the clip says, or the clip's own sentences stand. This only plans: cutting the video is a person's job (or a
render worker's), from the plan. "4 Shorts" in the ask finds four instead of six (at most ten).
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from pathlib import Path

from .. import config, slack, store

NAME = "cut_plan"
COPY_SYSTEM = ("You write the post text for a Short cut from a local home buyer's video: 2 to 4 plain sentences that "
               "carry the clip's payoff in its own words, then one line inviting a call or text. Use only facts and "
               "numbers the clip says. No links, no phone numbers, no prices.")
NO_TIMES = ("this transcript has no times, so the Shorts cannot be placed; post the video's caption file (VTT or SRT) "
            "instead. In YouTube Studio: Subtitles, the video, the three-dot menu on the English row, Download.")


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _count(text: str) -> int:
    m = re.search(r"\b(\d{1,2})\s*(?:shorts?|clips?|reels?)\b", str(text or ""), re.I)
    return max(1, min(int(m.group(1)), 10)) if m else 6


def _csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _markdown(res: dict, source: str) -> str:
    from inbound import content
    out = ["# Cut plan: %s" % source, "", "%d Shorts found in %s of talk. Place: %s." % (
        len(res["clips"]), content.stamp(res["seconds"]), res["place"]), "",
        "Cut each one from its in time to its out time, burn in its captions, and put the hook card on screen in the "
        "first second. Read every frame at full size for house numbers, documents and faces before it posts.", ""]
    for c in res["clips"]:
        out += ["## Short %d: %s to %s (%s s)" % (c["n"], content.stamp(c["start"]), content.stamp(c["end"]), c["seconds"]),
                "", "Hook card: **%s**" % c["hook"], "", "Opens on: %s" % c["opening"], "",
                "Why: %s." % (", ".join(c["why"]) or "it stands on its own"), "",
                "Lead: %s" % c["copy"]["lead"], "", "Post text: %s" % c["copy"]["body"], "",
                "YouTube title: %s" % c["copy"]["youtube_title"], "", "Tags: %s" % ", ".join(c["copy"]["tags"]),
                "", "Captions: clip_%02d.srt%s" % (c["n"], (" (problems: %s)" % "; ".join(c["srt_problems"]))
                                                   if c["srt_problems"] else ""), ""]
    out += ["## Filler cuts (suggestions for the editor)", "",
            "%d found, %d certain (um, uh). Like and actually are often real words: listen before cutting." % (
                len(res["fillers"]), res["fillers_certain"])]
    return "\n".join(out) + "\n"


def run(task: dict) -> dict:
    from inbound import content
    from inbound import profile as prof
    from ..autopilot import inbound_content as ic
    folder = _folder(task)
    payload = store.payload_of(task)
    video = str((payload.get("inputs") or {}).get("video") or "").strip()
    details = str(payload.get("details") or "")
    p = ic.profile_now()
    why = ic.profile_problem(p)
    if why:
        return {"ok": False, "problem": why, "run_dir": str(folder)}
    cap = ic.caption_for(task, video, details)
    if not cap.get("text"):
        return {"ok": False, "problem": cap.get("why") or "no caption text was found", "run_dir": str(folder)}
    cues, _ = content.parse_captions(cap["text"])
    if not cues:
        return {"ok": False, "problem": NO_TIMES, "run_dir": str(folder)}
    res = content.shorts_from_cues(cues, p, top=_count(details))
    if not res["clips"]:
        return {"ok": False, "run_dir": str(folder),
                "problem": "no part of it stands alone as a 25 to 60 second Short (a hook, then a payoff); a longer "
                           "recording or a Q and A usually has several"}
    usd = 0.0
    drafted = 0
    for c in res["clips"]:
        d = ic.draft_prose(int(task["id"]), system=COPY_SYSTEM, user="Place: %s. The clip says:\n%s" % (
            res["place"], c["text"][:2000]), channel="social_post", fallback=c["copy"]["body"], ground=c["text"],
            facts=content.facts_of(p), what="short copy")
        usd += float(d.get("usd") or 0)
        if d["source"] == "model":
            c["copy"]["body"] = d["text"]
            c["copy"]["source"] = "model"
            drafted += 1
    files = folder / "files"
    made = ["cut_plan.md", "cut_plan.csv", "fillers.csv"]
    (files / "cut_plan.md").write_text(_markdown(res, cap["name"]), encoding="utf-8")
    rows = [{"short": c["n"], "in": content.stamp(c["start"]), "out": content.stamp(c["end"]), "in_s": c["start"],
             "out_s": c["end"], "seconds": c["seconds"], "score": c["score"], "hook_card": c["hook"],
             "opening": c["opening"], "why": "; ".join(c["why"]), "lead": c["copy"]["lead"], "post": c["copy"]["body"],
             "youtube_title": c["copy"]["youtube_title"], "captions": "clip_%02d.srt" % c["n"]} for c in res["clips"]]
    _csv(files / "cut_plan.csv", rows, list(rows[0]))
    _csv(files / "fillers.csv", [{"start": f["start"], "end": f["end"], "word": f["word"], "certain": f["certain"]}
                                 for f in res["fillers"]], ["start", "end", "word", "certain"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for c in res["clips"]:
            name = "clip_%02d.srt" % c["n"]
            (files / name).write_text(c["srt"], encoding="utf-8")
            z.writestr(name, c["srt"])
    (files / "captions.zip").write_bytes(buf.getvalue())
    made.append("captions.zip")
    (files / "cut_plan.json").write_text(json.dumps(dict(res, source=cap["name"]), indent=1, default=str),
                                         encoding="utf-8")
    problems = [x for c in res["clips"] for x in c["srt_problems"] + c["hook_checks"]]
    return {"ok": True, "run_dir": str(folder), "source": cap["name"], "source_note": cap.get("note") or "",
            "place": res["place"], "seconds": res["seconds"],
            "clips": [{"n": c["n"], "in": content.stamp(c["start"]), "out": content.stamp(c["end"]),
                       "seconds": c["seconds"], "hook": c["hook"], "why": c["why"]} for c in res["clips"]],
            "fillers": len(res["fillers"]), "fillers_certain": res["fillers_certain"], "problems": problems,
            "drafted": drafted, "usd": round(usd, 4), "example": prof.is_example(p), "files": made}


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "No cut plan yet: %s" % (result.get("problem") or "no reason given")
    from inbound import content
    lines = ["Cut plan for %s: %d Shorts in %s of talk." % (result["source"], len(result["clips"]),
                                                           content.stamp(result.get("seconds") or 0))]
    if result.get("source_note"):
        lines.append("Note: %s." % result["source_note"])
    for c in result["clips"]:
        lines.append("%d) %s to %s (%ss): %s" % (c["n"], c["in"], c["out"], c["seconds"], c["hook"]))
    lines.append("Filler cuts suggested: %d (%d certain). Captions are four words a card, one file per clip." % (
        result.get("fillers") or 0, result.get("fillers_certain") or 0))
    if result.get("problems"):
        lines.append("Look at: %s" % "; ".join(result["problems"][:3]))
    if result.get("drafted"):
        lines.append("Post text drafted by the model and checked for %d clip%s." % (
            result["drafted"], "" if result["drafted"] == 1 else "s"))
    lines.append("Before anything posts: read every frame at full size for house numbers, documents and faces.")
    shown = [("%s: %s" % (n, u)) if u else n for n, u in
             [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    return "\n".join(lines)
