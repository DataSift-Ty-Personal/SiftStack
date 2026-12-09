"""ai_visibility: are we named when a homeowner asks an AI assistant who buys houses here? (Scout)

10 to 25 seller questions for the service area (inbound/aivis.py: the avatars' questions and the keyword map's
question rows), asked of Google's AI Mode (through SerpApi) and of a model that searches the web live (through
OpenRouter), each model once by default. Reports the share of answers naming the business, the answers that link
our site apart from those that only name us, each wrong fact an answer states about us in its own words, the
sources they cite (the next citation targets, kept by page for the link prospects) and who is named instead.
Every question no engine names us in goes to the content plan as a content gap (one open draft a question).
Reads only; it costs a few cents of model calls, inside the inbound team's own day cap (INBOUND_DAILY_USD), and
writes nothing to any account. The business name never goes into a prompt.
"""
from __future__ import annotations

import csv
import json

from .. import config, slack, store

NAME = "ai_visibility"
ASK = None         # the selftest injects a fake answer engine


def _folder(task: dict):
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _number(value, default: int, lo: int, hi: int) -> int:
    try:
        n = int(float(value)) if value not in (None, "") else default
    except (TypeError, ValueError):
        n = default
    return max(lo, min(hi, n))


def run(task: dict) -> dict:
    from inbound import aivis, history, profile, spendcap
    from ..autopilot.inbound_aivis import _brief_facts, _competitors, _engines, _questions, ai_mode_usd
    p = profile.load()
    folder = _folder(task)
    if not (p.get("business") or {}).get("name") or profile.is_example(p):
        return {"ok": False, "run_dir": str(folder),
                "problem": "there is no real inbound business profile yet (copy team/inbound_profile.example.json to "
                           "config/inbound_profile.json, or set INBOUND_PROFILE_JSON on the box)"}
    engines = _engines() or (["google_ai_mode", "fake/model:online"] if ASK else [])
    if not engines:
        return {"ok": False, "run_dir": str(folder),
                "problem": "there is no SERPAPI_KEY or OPENROUTER_API_KEY, so there is no way to ask"}
    inputs = store.payload_of(task).get("inputs") or {}
    runs = _number(inputs.get("runs"), 1, 1, 5)
    limit = _number(inputs.get("prompts"), 10, 1, aivis.MAX_PROMPTS)
    qs = _questions()
    n_q = len(aivis.prompt_rows(p, limit, questions=qs))
    est = aivis.estimate(engines, runs, n_q, ai_mode_usd=ai_mode_usd())
    if not spendcap.may_spend(est):
        return {"ok": False, "run_dir": str(folder),
                "problem": "the inbound team's spend for today is used (INBOUND_DAILY_USD); try tomorrow"}
    saved = aivis.ASK
    if ASK:
        aivis.ASK = ASK
    try:
        res = aivis.run(p, engines, runs=runs, limit=limit, competitors=_competitors(),
                        max_usd=max(round(est * 1.5, 2), 0.25), questions=qs, brief_facts=_brief_facts())
    finally:
        aivis.ASK = saved
    usd = float(res.get("usd") or 0)
    spendcap.book(usd)
    if usd:
        store.add_spend(int(task["id"]), usd, "inbound ai_visibility")
    s = res["summary"]
    history.snapshot("aivis", store.today(), s)
    made, kept = aivis.draft_content_gaps(s.get("gaps") or [], history)
    files = folder / "files"
    (files / "ai_visibility.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    with (files / "ai_cited_pages.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["url", "times cited", "questions", "engines"])
        for c in s.get("cited_pages") or []:
            w.writerow([c["url"], c["count"], " | ".join(c["prompts"][:3]), ", ".join(c["engines"])])
    lines = aivis.lines(res)
    if s.get("gaps"):
        lines.append("Content gaps handed to the content plan: %d new, %d already open." % (made, kept))
    return {"ok": True, "run_dir": str(folder), "lines": lines, "usd": round(usd, 3),
            "files": ["ai_visibility.json", "ai_cited_pages.csv"], "gaps": len(s.get("gaps") or []),
            "gaps_drafted": made, "findings": len(s.get("findings") or []), "linked": s.get("linked", 0),
            "unlinked": s.get("unlinked", 0)}


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "AI answer check did not run: %s" % result.get("problem", "no reason given")
    lines = list(result.get("lines") or [])
    url = slack.file_url(task["id"], "ai_visibility.json")
    if url:
        lines.append("Every answer: %s" % url)
    url = slack.file_url(task["id"], "ai_cited_pages.csv")
    if url:
        lines.append("Every page the answers cite: %s" % url)
    lines.append("About $%.2f of model calls." % float(result.get("usd") or 0))
    return "\n".join(lines)
