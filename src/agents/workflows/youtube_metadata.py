"""youtube_metadata: packaging for a finished video, from its transcript (Remy's workflow, team/roster.yaml).

The video's captions come from a caption or transcript file posted in the thread (VTT, SRT, SBV, or the
transcript panel's text copied into a .txt), or from a YouTube link through yt-dlp when it is installed (it is
not in the brain image; without it the answer says how to download the caption file from YouTube Studio). Out
come inbound/content.metadata_from_transcript's three place-led titles, a description led by a tracked link,
chapters YouTube accepts (timed captions only), 10 to 15 tags and a thumbnail brief, every line checked.

What the video is about is read from what was said, or from "topic: ..." in the ask. The model drafts the
description's search paragraph and the chapter names when it is on; each must pass the copy rules and state no
number the video does not say, or the template stands. Read only and free.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .. import config, slack, store

NAME = "youtube_metadata"
DESC_SYSTEM = ("You write the search paragraph of a YouTube description for a local home buyer's finished video: 3 "
               "to 5 plain sentences, from what the video says. Name the place and the topic in the first sentence. "
               "Use only facts and numbers the transcript says. No links, no phone numbers, no prices.")


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def topic_from(details: str) -> str:
    m = re.search(r"(?im)^\s*(?:topic|about|subject)\s*:\s*(.{4,160})$", str(details or ""))
    return m.group(1).strip() if m else ""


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
        return {"ok": False, "problem": cap.get("why") or "no caption text was found", "run_dir": str(folder),
                "video": video}
    topic = topic_from(details)
    cues, plain = content.parse_captions(cap["text"])
    meta = content.metadata_from_transcript(cues or cap["text"], p, topic=topic)
    user = ("Place: %s. Business: %s. What the video says (transcript):\n%s" % (
        meta["place"], (p.get("business") or {}).get("name") or "the business", plain[:6000]))
    d = ic.draft_prose(int(task["id"]), system=DESC_SYSTEM, user=user, channel="social_post", fallback=meta["summary"],
                       ground=plain, facts=content.facts_of(p), what="video description")
    names, usd_names = ic.draft_names(int(task["id"]), meta.get("segments") or [], meta["place"]) \
        if meta.get("segments") else (None, 0.0)
    if d["source"] == "model" or names:
        meta = content.metadata_from_transcript(cues or cap["text"], p, topic=topic,
                                                summary=d["text"] if d["source"] == "model" else None,
                                                chapter_names=names)
    files = folder / "files"
    (files / "description.txt").write_text(meta["description"] + "\n", encoding="utf-8")
    (files / "metadata.json").write_text(json.dumps(dict(meta, source=cap["name"]), indent=1, default=str),
                                         encoding="utf-8")
    titles_txt = "\n".join("%d. %s" % (i, t) for i, t in enumerate(meta["titles"], 1))
    (files / "titles_and_tags.txt").write_text("Titles (pick one, keep two as alternates):\n%s\n\nTags: %s\n\nThumbnail "
                                               "text: %s\n" % (titles_txt, ", ".join(meta["tags"]),
                                                               meta["thumbnail"].get("text") or ""), encoding="utf-8")
    made = ["description.txt", "titles_and_tags.txt", "metadata.json"]
    checks = content.split_checks(meta["checks"])
    return {"ok": True, "run_dir": str(folder), "source": cap["name"], "source_note": cap.get("note") or "",
            "subject": meta["subject"], "place": meta["place"], "seconds": meta["seconds"], "titles": meta["titles"],
            "chapters": [[content.stamp(t), n] for t, n in meta["chapters"]], "tags": len(meta["tags"]),
            "thumbnail": meta["thumbnail"].get("text") or "", "blocking": checks["block"], "warnings": len(checks["warn"]),
            "advice": checks["advice"],
            "notes": meta["notes"] + ([d["why"]] if d.get("why") and "drafting is off" not in d["why"] else []),
            "drafted": [w for w, ok in (("the description", d["source"] == "model"), ("the chapter names", bool(names)))
                        if ok],
            "usd": round(float(d.get("usd") or 0) + float(usd_names or 0), 4), "example": prof.is_example(p),
            "files": made}


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "No packaging yet: %s" % (result.get("problem") or "no reason given")
    mins = result.get("seconds") or 0
    lines = ["Packaging for %s (%s, %s):" % (result["source"], ("%d min" % round(mins / 60.0)) if mins else "no times",
                                             result["place"])]
    if result.get("source_note"):
        lines.append("Note: %s." % result["source_note"])
    for i, t in enumerate(result.get("titles") or [], 1):
        lines.append("Title %d: %s" % (i, t))
    ch = result.get("chapters") or []
    if ch:
        lines.append("Chapters (%d): %s" % (len(ch), "; ".join("%s %s" % (a, b) for a, b in ch[:8])))
    thumb = result.get("thumbnail") or "pick one"
    lines.append("Tags: %d. Thumbnail text: %s" % (result.get("tags") or 0, thumb if thumb[-1:] in ".?!" else thumb + "."))
    if result.get("blocking"):
        lines.append("Fix before publishing: %s" % "; ".join(result["blocking"][:3]))
    elif result.get("advice"):
        lines.append("Packaging: %s" % "; ".join(result["advice"][:2]))
    else:
        lines.append("Checks: clean.")
    for n in (result.get("notes") or [])[:3]:
        lines.append("Note: %s." % str(n).rstrip("."))
    if result.get("drafted"):
        lines.append("Drafted by the model and checked: %s." % " and ".join(result["drafted"]))
    shown = [("%s: %s" % (n, u)) if u else n for n, u in
             [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    return "\n".join(lines)
