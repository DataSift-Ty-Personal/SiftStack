"""case_study: a past seller's story, told only with their written permission (Remy's workflow, team/roster.yaml).

The closed deal's street address in; the record is found in DataSift (read only), and the seller's written
permission is looked for first on the record (the Story Permission tag, INBOUND_STORY_CONSENT_TAG to rename it,
or a custom field such as Story Permission holding a yes or a date), then in the ask itself ("she signed the
permission form", "written permission on file"). With none, nothing is written: the answer is the note a person
can send the seller to ask. The answer always says where the permission came from.

The story (inbound/content.case_study) uses the first name and the town only: never the street, the house
number, the last name, the price or why they sold. Every line passes the copy rules for a Business Profile post
and a social post; a line that does not is dropped and named. The days from first call to closing ("21 days")
and the seller's own words (in quotes) come from the ask. The model may draft the story when it is on, given the
first name, the town and those two facts only (never the full name or the address); its draft must pass the same
rules or the template stands. Read only and free: to post it, Scout stages it for a person to release.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import config, slack, store

NAME = "case_study"
STORY_SYSTEM = ("You write a short story about a past seller for a local home buyer's Google Business Profile post: "
                "3 to 5 plain, warm sentences. Use the seller's first name and town only. Use only the facts given; "
                "never mention the street, the price, money, family, health or why they sold. End with one line "
                "inviting people in that town to talk.")


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _markdown(story: dict, consent: dict) -> str:
    out = ["# Story: %s in %s" % (story["first_name"], story["town"] or "(town missing)"), "",
           "Written permission: %s." % consent.get("source", ""), "", "## Business Profile post", "", story["post"], ""]
    if story.get("page_block"):
        out += ["## For a page (testimonial block)", "", story["page_block"], ""]
    if story.get("needs"):
        out += ["## Still needed", ""] + ["- %s" % n for n in story["needs"]] + [""]
    if story.get("dropped"):
        out += ["## Left out", ""] + ["- %s (%s)" % (d["line"], d["why"]) for d in story["dropped"]] + [""]
    out += ["## Rules", ""] + ["- %s" % r for r in story["rules"]]
    return "\n".join(out) + "\n"


def run(task: dict) -> dict:
    from inbound import content
    from inbound import profile as prof
    from ..autopilot import inbound_content as ic
    folder = _folder(task)
    payload = store.payload_of(task)
    address = str((payload.get("inputs") or {}).get("address") or "").strip()
    details = str(payload.get("details") or "")
    if not address:
        return {"ok": False, "problem": "name the closed deal's street address, with the city", "run_dir": str(folder)}
    p = ic.profile_now()
    why = ic.profile_problem(p)
    if why:
        return {"ok": False, "problem": why, "run_dir": str(folder)}
    try:
        rec, why = ic.find_record(address)
    except Exception as exc:  # noqa: BLE001  (a lookup that fails is said, never guessed past)
        return {"ok": False, "problem": "the DataSift lookup failed (%s)" % str(exc)[:160], "run_dir": str(folder)}
    if not rec:
        return {"ok": False, "problem": why or "no record matches %s" % address, "run_dir": str(folder)}
    consent = ic.story_consent(rec, details)
    days, quote = ic.story_details(details)
    story = content.case_study(rec, consent, p, days=days, quote=quote)
    if not story.get("ok"):
        return {"ok": False, "refused": story.get("refused") or "", "ask": story.get("ask") or "", "run_dir": str(folder),
                "consent": consent}
    facts = "First name: %s. Town: %s. Business: %s. Days from first call to closing: %s. Their own words: %s." % (
        story["first_name"], story["town"] or "unknown", (p.get("business") or {}).get("name") or "the business",
        days if days else "unknown (do not mention a timeline)", ('"%s"' % quote) if quote else "none (do not quote them)")
    d = ic.draft_prose(int(task["id"]), system=STORY_SYSTEM, user=facts, channel="gbp_post", fallback=story["post"],
                       ground=" ".join(str(x) for x in (days or "", quote)), what="seller story")
    notes = [d["why"]] if d.get("why") else []
    if d["source"] == "model":
        drafted = content.case_study(rec, consent, p, days=days, quote=quote, text=d["text"])
        if drafted.get("source") == "model":
            story = drafted
        notes += drafted.get("notes") or []
    files = folder / "files"
    (files / "story.md").write_text(_markdown(story, consent), encoding="utf-8")
    (files / "story.json").write_text(json.dumps({k: story[k] for k in ("first_name", "town", "post", "page_block",
                                                                        "lines", "dropped", "needs", "checks", "source")},
                                                 indent=1), encoding="utf-8")
    checks = content.split_checks(story["checks"])
    return {"ok": True, "run_dir": str(folder), "first_name": story["first_name"], "town": story["town"],
            "post": story["post"], "page_block": story.get("page_block") or "", "consent": consent["source"],
            "consent_where": consent.get("where") or "", "needs": story["needs"], "dropped": story["dropped"],
            "blocking": checks["block"], "warnings": checks["warn"], "source": story["source"], "notes": notes,
            "usd": round(float(d.get("usd") or 0), 4), "example": prof.is_example(p), "files": ["story.md", "story.json"]}


def render(task: dict, result: dict) -> str:
    if result.get("refused"):
        out = ["No story yet: %s." % result["refused"].rstrip(".")]
        if result.get("ask"):
            out += ["To ask the seller for written permission, send them this:", result["ask"],
                    "When they say yes in writing, put the Story Permission tag on the record and ask again."]
        return "\n".join(out)
    if not result.get("ok"):
        return "No story yet: %s." % (result.get("problem") or "no reason given").rstrip(".")
    lines = ["Story for %s in %s (written permission: %s):" % (result["first_name"], result["town"] or "the town",
                                                              result["consent"]),
             result["post"]]
    if result.get("blocking"):
        lines.append("Fix before posting: %s" % "; ".join(result["blocking"][:3]))
    else:
        lines.append("Checks: clean for a Business Profile post and a social post.")
    for d in (result.get("dropped") or [])[:2]:
        lines.append("Left out: %s (%s)." % (d["line"][:80], d["why"]))
    for n in result.get("needs") or []:
        lines.append("Still needed: %s." % n)
    if result.get("consent_where") == "ask":
        lines.append("Put the Story Permission tag on the record so the next ask finds the permission there.")
    if result.get("source") == "model":
        lines.append("Drafted by the model from the first name, the town and the facts above, then checked.")
    lines.append("To post it, ask Scout to stage it as a Business Profile post; a person releases it.")
    shown = [("%s: %s" % (n, u)) if u else n for n, u in
             [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if shown:
        lines.append("Files: " + "; ".join(shown))
    return "\n".join(lines)
