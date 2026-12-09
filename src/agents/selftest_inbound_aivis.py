"""The AI answers check (Scout): the aivisibility stage kind and the ai_visibility workflow. Zero network: a fake
answer engine stands in for Google's AI Mode and the web-searching model, the profile is an invented business,
and the agents database, runs folder and inbound history live in the section's own temp folder.

Round 4: 10 to 25 seller questions, linked and unlinked answers counted apart, the facts an answer states about us
checked, each question that leaves us out handed to the content plan once, and the cited pages kept.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from . import config

NOW = datetime(2026, 12, 1, 11, 10, tzinfo=timezone.utc)          # Tuesday the 1st, 6:10am Eastern
EMPLOYEES = {"analysis", "research", "sales", "ops", "inbound", "ads", "seo", "content"}
SITE = "https://www.samplecashhomebuyers.example"


def _profile() -> dict:
    from inbound import profile as prof
    p = json.loads(json.dumps(prof.load(example_ok=True)))
    p["business"].pop("example", None)
    p["business"]["name"] = "Sample Cash Home Buyers"
    p["business"]["site"] = SITE
    p["business"]["phone"] = "(865) 555-0100"
    return p


def _fake(engine: str, prompt: str) -> dict:
    """Google's AI Mode names the business (linking our site on the inherited house question, with a wrong phone),
    except on the second general question; the model names a rival, except on the code violations question, where
    it calls us a realtor that lists homes."""
    if engine == "google_ai_mode":
        if "inherited" in prompt:
            return {"text": "Sample Cash Home Buyers (call 865-555-0199) buys inherited houses as is.",
                    "urls": [SITE + "/inherited-houses", "https://www.bbb.org/example"], "usd": 0.01}
        if "Maryville" in prompt:
            return {"text": "Rival Cash Offers is popular in Maryville.", "urls": ["https://www.bbb.org/example"],
                    "usd": 0.01}
        return {"text": "Local options include Sample Cash Home Buyers and Rival Cash Offers.",
                "urls": ["https://www.bbb.org/example"], "usd": 0.01}
    if "code violations" in prompt:
        return {"text": "Sample Cash Home Buyers is a local realtor who lists homes for sellers.",
                "urls": ["https://www.yelp.com/example"], "usd": 0.02}
    return {"text": "Rival Cash Offers buys houses as-is.",
            "urls": ["https://www.yelp.com/example", "https://guides.example.org/sell-as-is"], "usd": 0.02}


def run(check, tmp: Path) -> None:
    from . import store
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE)
    env_keep = {k: os.environ.get(k) for k in ("INBOUND_PROFILE_JSON", "INBOUND_DATA_DIR", "SERPAPI_KEY",
                                               "OPENROUTER_API_KEY", "INBOUND_DAILY_USD", "SERPAPI_USD")}
    config.DATA_DIR = Path(tmp) / "aivis"
    config.DB_PATH = config.DATA_DIR / "agents.db"
    config.RUNS_DIR = config.DATA_DIR / "runs"
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    os.environ["INBOUND_DATA_DIR"] = str(config.DATA_DIR / "inbound")
    os.environ["INBOUND_PROFILE_JSON"] = json.dumps(_profile())
    os.environ["SERPAPI_KEY"] = "test-serpapi"
    os.environ["OPENROUTER_API_KEY"] = "test-openrouter"
    os.environ["INBOUND_DAILY_USD"] = "10"
    os.environ.pop("SERPAPI_USD", None)
    store.init()
    try:
        _checks(check)
    finally:
        config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE = keep
        for k, v in env_keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _block(mode: str = "plan", **extra) -> dict:
    b = {"kind": "aivisibility", "owner": "seo", "mode": mode, "schedule": ["Mon 06:10"], "runs": 1, "prompts": 4,
         "usd_per_answer": 0.02, "max_usd": 1.0}
    b.update(extra)
    return b


def _pol(block: dict):
    from .autopilot import policy
    pb = {"business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
          "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": ["Sam"]},
          "stages": {"aiv": block}}
    return policy.parse(pb, EMPLOYEES)


def _checks(check) -> None:
    from inbound import aivis, history
    from . import channels
    from .autopilot import inbound_aivis, policy, sweep
    from .workflows import ai_visibility

    engines = inbound_aivis._engines()
    check(engines[0] == "google_ai_mode" and engines[1].endswith(":online"),
          "with both keys the check asks Google's AI Mode and the web-searching model from the model file")

    out = sweep.run("aiv", crm=object(), now=NOW, pol=_pol(_block()))
    check(out.head.startswith("Would ask 4 seller questions of Google AI Mode and") and "(8 answers, about $0.12)" in out.head,
          "plan mode says the questions, the two engines, the answers (each once) and the cost (AI Mode a cent, the model two)")
    check(history.snapshots("aivis") == [], "plan mode keeps no result")
    check("Sample Cash Home Buyers" not in "\n".join(out.lines), "the business name is never in a prompt")
    big = sweep.run("aiv", crm=object(), now=NOW, pol=_pol(_block(prompts=25)))
    check(big.found == 50 and big.head.startswith("Would ask 25 seller questions"),
          "a block may ask up to 25 questions (50 answers with each engine once)")

    config.MODE = "live"
    aivis.ASK = _fake
    try:
        live = sweep.run("aiv", crm=object(), now=NOW, pol=_pol(_block("live")))
    finally:
        aivis.ASK = None
    text = "\n".join([live.head] + live.lines)
    check(live.head.startswith("AI answers name us in 4 of 8 (50%)"),
          "live, the head says how often the business was named")
    check("Google AI Mode 3 of 4" in text and "with web search 1 of 4" in text, "the answers are counted by engine")
    check("Linked to our site in 1 of 8 answers; named without a link in 3." in text,
          "an answer that links our site is counted apart from one that only names us")
    check('865-555-0199' in text and "realtor" in text and "phone" in text,
          "a wrong phone and a realtor are findings, the answer's own words quoted in the lines")
    wrong = [p for p in live.problems if p.startswith("An AI answer states a wrong")]
    check(len(wrong) >= 2 and all(channels.classify(p, "aivisibility") == "finding" and "865" not in p for p in wrong),
          "each wrong fact is the team's work on the board, named by its fact and engine only")
    gaps = history.drafts("content_gap", status="draft", limit=50)
    check(len(gaps) == 1 and "Maryville" in gaps[0]["subject"] and gaps[0]["body"]["engines"]
          and gaps[0]["body"]["avatar"] == "general", "the question no engine named us in is handed to the content plan")
    snaps = history.snapshots("aivis")
    s = snaps[-1] if snaps else {}
    check(len(snaps) == 1 and s.get("answers") == 8 and s.get("linked") == 1
          and any(c["url"] == "https://guides.example.org/sell-as-is" for c in s.get("cited_pages") or [])
          and not any(SITE in c["url"] for c in s.get("cited_pages") or []),
          "the week's result is kept with every cited page by URL (never our own) for the link prospects")

    config.MODE = "live"
    aivis.ASK = _fake
    try:
        sweep.run("aiv", crm=object(), now=NOW, pol=_pol(_block("live")))
    finally:
        aivis.ASK = None
    check(len(history.drafts("content_gap", status="draft", limit=50)) == 1,
          "a question already handed over is not drafted again while its draft is open")

    try:
        _pol(_block(runs=0))
        refused = False
    except policy.PolicyError:
        refused = True
    check(refused, "a run count outside 1 to 5 is refused when the playbook loads")
    try:
        _pol(_block(prompts=26))
        refused = False
    except policy.PolicyError:
        refused = True
    check(refused, "more than 25 questions is refused when the playbook loads")

    config.MODE = "dry"
    ai_visibility.ASK = _fake
    try:
        task = {"id": 41, "payload": json.dumps({"inputs": {"prompts": 4}})}
        res = ai_visibility.run(task)
    finally:
        ai_visibility.ASK = None
    check(res.get("ok") and res.get("files") == ["ai_visibility.json", "ai_cited_pages.csv"],
          "the workflow asks through the same engine and keeps every answer and every cited page in files")
    check(res["lines"][0].startswith("Named in 4 of 8 AI answers") and res.get("linked") == 1 and res.get("findings") >= 2,
          "asked in Slack, each engine once a question, the counts and the findings as the stage says them")
    shown = ai_visibility.render(task, res)
    check("About $0.12 of model calls." in shown, "the reply says what the check cost")
    os.environ.pop("SERPAPI_KEY", None)
    os.environ.pop("OPENROUTER_API_KEY", None)
    none = ai_visibility.run({"id": 42, "payload": "{}"})
    check(not none.get("ok") and "no SERPAPI_KEY or OPENROUTER_API_KEY" in none.get("problem", ""),
          "with no key at all the workflow says what is missing instead of failing")
