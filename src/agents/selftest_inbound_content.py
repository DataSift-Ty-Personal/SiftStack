"""Remy, content and video: the six workflows (content_calendar, video_plan, youtube_metadata, cut_plan, case_study,
page_draft) and the weekly stage kind contentplan. Zero network: a fake profile, fake Slack files, a fake model, a
fake DataSift record and custom fields, fake Search Console rows, a fake website, and yt-dlp held out; its own
agents database, runs folder and inbound history. Every person, street and number is invented (Example and Sample
streets, the 865-555-01xx exchange).
"""
from __future__ import annotations

import copy
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import config

NOW = datetime(2026, 12, 4, 14, 20, tzinfo=timezone.utc)          # Friday 9:20am Eastern
ROW = ("contentplan", ("inbound_content", "run_contentplan", "free", False, True))
SENTS = [
    "Here's the truth about selling a house in probate in Knox County.",
    "Most people think they have to wait a year, and that is not always true.",
    "So let's walk through it step by step.",
    "Step one is finding out who the court names as the personal representative.",
    "That person is the only one who can sign for the estate.",
    "The court gives them letters, and the title company will ask for those letters.",
    "Um, step two is opening the estate with the court that handles probate in Knox County.",
    "You bring the death certificate and the will if there is one.",
    "Step three is the sale itself, and some sales need the court's approval.",
    "Ask the estate's attorney which rule applies before anyone signs.",
    "Here's what to do if the family does not agree.",
    "Everyone who has to sign must agree, so get one real offer first and talk about it together.",
    "That's why a written offer helps a family decide.",
    "Step four is closing, where the personal representative signs.",
    "The money goes to the estate first, then out to the heirs the way the will says.",
    "If you have a house in Knox County you need to sell, call or text us.",
    "Getting an offer costs nothing, and you don't have to take it.",
]


def _vtt(rounds: int = 3) -> str:
    def st(t: float) -> str:
        return "%02d:%02d:%06.3f" % (int(t // 3600), int(t % 3600 // 60), t % 60)
    out, t = ["WEBVTT", ""], 0.0
    for _ in range(rounds):
        for s in SENTS:
            d = len(s.split()) / 2.6
            out += ["%s --> %s" % (st(t), st(t + d)), s, ""]
            t += d + 0.3
    return "\n".join(out)


def _register() -> bool:
    """Put the kind where the shared registry will put it, for this section only (restored after)."""
    from .autopilot import policy, registry, sweep
    kind, row = ROW
    if kind in registry.EXTRA:
        return False
    registry.EXTRA[kind] = row
    policy.KINDS = tuple(policy.KINDS) + (kind,)
    policy.SPEND_BY_KIND[kind] = row[2]
    policy.NO_PRESETS = tuple(policy.NO_PRESETS) + (kind,)
    sweep.REPORT_KINDS = set(sweep.REPORT_KINDS) | {kind}
    return True


def _unregister(added: bool) -> None:
    if not added:
        return
    from .autopilot import policy, registry, sweep
    kind = ROW[0]
    registry.EXTRA.pop(kind, None)
    policy.KINDS = tuple(k for k in policy.KINDS if k != kind)
    policy.SPEND_BY_KIND.pop(kind, None)
    policy.NO_PRESETS = tuple(k for k in policy.NO_PRESETS if k != kind)
    sweep.REPORT_KINDS = set(sweep.REPORT_KINDS) - {kind}


def run(check, tmp: Path) -> None:
    from . import store
    from .autopilot import inbound_content as ic
    base = Path(tmp) / "inbound_content"
    base.mkdir(parents=True, exist_ok=True)
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.PUBLIC_URL, config.WEBHOOK_SECRET,
            config.SLACK_VOICE, config.SLACK_LAYOUT, config.PLAN_POSTS)
    names = ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR", "INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_DRAFTS",
             "INBOUND_PAGE_DRAFT_CRAWL", "INBOUND_STORY_CONSENT_TAG", "INBOUND_DAILY_USD", "INBOUND_GSC_SITE")
    env_keep = {k: os.environ.get(k) for k in names}
    config.DATA_DIR, config.DB_PATH, config.RUNS_DIR = base, base / "agents.db", base / "runs"
    config.PUBLIC_URL, config.WEBHOOK_SECRET = "https://agents.example.test", "test-secret"
    # The Slack voice rewrite reaches a model: this section reads the free cleanup only, in the classic layout.
    config.SLACK_VOICE, config.SLACK_LAYOUT, config.PLAN_POSTS = "plain", "classic", "digest"
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound")
    os.environ["AGENTS_DATA_DIR"] = str(base)
    for k in ("INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_STORY_CONSENT_TAG", "INBOUND_GSC_SITE"):
        os.environ.pop(k, None)
    os.environ["INBOUND_DRAFTS"] = "off"
    os.environ["INBOUND_DAILY_USD"] = "10"
    store.init()
    from inbound import drafts
    saved = {n: getattr(ic, n) for n in ("PROFILE", "GOOGLE", "ROWS", "FILES", "FETCH", "YTDLP", "SITE", "FIND", "CRM",
                                         "TODAY")}
    saved_ask, saved_yt = drafts.ASK, sys.modules.get("yt_dlp", "absent")
    sys.modules["yt_dlp"] = None              # never a live caption download, installed or not
    added = _register()
    try:
        _checks(check, base)
    finally:
        _unregister(added)
        for n, v in saved.items():
            setattr(ic, n, v)
        drafts.ASK = saved_ask
        if saved_yt == "absent":
            sys.modules.pop("yt_dlp", None)
        else:
            sys.modules["yt_dlp"] = saved_yt
        (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.PUBLIC_URL, config.WEBHOOK_SECRET,
         config.SLACK_VOICE, config.SLACK_LAYOUT, config.PLAN_POSTS) = keep
        for k, v in env_keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _task(i: int, workflow: str, inputs: dict | None = None, details: str = "") -> dict:
    return {"id": i, "workflow": workflow, "agent": "content", "source": "agent:content", "thread_id": "th-%d" % i,
            "slack_channel": "C-REMY", "slack_thread": "1700000000.%04d" % i,
            "payload": json.dumps({"inputs": inputs or {}, "details": details, "requested_by": "Remy"})}


def _checks(check, base: Path) -> None:
    from inbound import content, drafts, history
    from inbound import profile as prof
    from . import channels, scheduler, store
    from .autopilot import inbound_content as ic
    from .workflows import case_study, content_calendar, cut_plan, page_draft, video_plan, youtube_metadata

    example = prof.load(example_ok=True)
    real = copy.deepcopy(example)
    real["business"]["example"] = False
    real["business"]["name"] = "Sample Street Home Buyers"

    # ---- the modules load the way the workflow table loads them
    for mod in (content_calendar, video_plan, youtube_metadata, cut_plan, case_study, page_draft):
        check(callable(getattr(mod, "run", None)) and callable(getattr(mod, "render", None)),
              "%s has run and render" % mod.__name__.rsplit(".", 1)[-1])
    raw = b"".join(Path(m.__file__).read_bytes() for m in (content_calendar, video_plan, youtube_metadata, cut_plan,
                                                         case_study, page_draft, ic, content))
    raw += Path(__file__).read_bytes()
    text = raw.decode("utf-8")
    check(b"\x08" not in raw and chr(0x2014) not in text and chr(0x2013) not in text,
          "no backspace byte and no em or en dash in any content module")

    # ---- no profile: every workflow says what is missing instead of failing
    ic.PROFILE = {}
    r = content_calendar.run(_task(1, "content_calendar"))
    check(not r["ok"] and "does not exist yet" in r["problem"], "with no profile the calendar says the profile is missing")
    check(content_calendar.render(_task(1, "content_calendar"), r).startswith("No content plan yet"),
          "and says so in Slack in one line")

    # ---- the calendar: from the topic bank, then from Search Console
    ic.PROFILE = example
    ic.GOOGLE = _NoGoogle()
    t = _task(2, "content_calendar")
    r = content_calendar.run(t)
    check(r["ok"] and r["weeks"] == 4 and r["source"] == "bank", "four weeks from the seller topic bank with no Search Console")
    check("not connected" in r["search_note"], "the plan says Search Console is not connected and what to run")
    files = Path(r["run_dir"]) / "files"
    check(all((files / n).is_file() for n in r["files"]), "the calendar writes its markdown, CSV and JSON files")
    out = content_calendar.render(t, r)
    check("Week 1" in out and "Week 4" in out and "content_calendar.md: https://agents.example.test/files/2/" in out,
          "the Slack answer lists each week and links the files")
    check(all(len(ln) < 400 for ln in out.splitlines()), "every Slack line stays short")
    cal = json.loads((files / "content_calendar.json").read_text(encoding="utf-8"))
    check(all(len(w["gbp_posts"]) == 1 and all(p["ok"] for p in w["gbp_posts"]) for w in cal["weeks"]),
          "one Business Profile post topic a week, passing the post rules")
    check(len({w["video"]["topic"] for w in cal["weeks"]}) == 4, "four different video topics")
    check(any(w["video"]["place"].endswith("County") for w in cal["weeks"]) and
          any(not w["video"]["place"].endswith("County") for w in cal["weeks"]),
          "court topics name a county and the rest name a city")
    check(r["example"] and "invented example" in out, "a demo on the invented business is labelled as one")
    ic.ROWS = lambda p, days: [
        {"query": "sell inherited house blount county", "page": "https://www.example.com/inherited/", "clicks": 3,
         "impressions": 340, "ctr": 0.9, "position": 11.4},
        {"query": "we buy houses maryville", "page": "https://www.example.com/", "clicks": 12, "impressions": 900,
         "ctr": 1.3, "position": 6.2},
    ]
    r = content_calendar.run(_task(3, "content_calendar", details="plan 2 weeks"))
    cal = json.loads((Path(r["run_dir"]) / "files" / "content_calendar.json").read_text(encoding="utf-8"))
    w1 = cal["weeks"][0]
    check(r["weeks"] == 2 and w1["video"]["topic"] == "inherited" and w1["video"]["place"] == "Blount County",
          "a page-two Search Console query leads: the inherited house video names Blount County")
    check(w1["page_update"]["action"] == "update" and w1["page_update"]["page"].endswith("/inherited/"),
          "and the week's page update is the page already ranking for it")
    check(r["source"] in ("search", "mixed") and "Search Console" in content_calendar.render(_task(3, "x"), r),
          "the answer says the plan came from Search Console")
    ic.ROWS = None

    # ---- one video on paper
    t = _task(4, "video_plan", {"topic": "how probate works in Knox County"})
    r = video_plan.run(t)
    check(r["ok"] and r["place"] == "Knox County" and all("Knox County" in x for x in r["titles"]),
          "three titles, each naming the place")
    check(r["figures"] >= 3 and r["chapters"] >= 3 and not r["blocking"], "local facts to source, chapters, nothing that blocks")
    plan = json.loads((Path(r["run_dir"]) / "files" / "video_plan.json").read_text(encoding="utf-8"))
    check([s["key"] for s in plan["outline"]] == ["hook", "promise", "steps", "local", "objections", "ask"],
          "the outline runs hook, promise, steps, local specifics, objections, one ask")
    check(all(content.SLOT_RX.search(ln["line"]) for s in plan["outline"] if s["key"] == "local"
              for ln in s["lines"] if ln.get("figure")), "every local figure is a slot naming its source")
    sees = [row["sees"] for row in plan["run_of_show"]]
    ids = {a["id"] for a in plan["assets"]}
    check(any("Page P" in x for x in sees) and any("Motion S" in x for x in sees) and any("Footage V" in x for x in sees)
          and all(any(i in x for x in sees) for i in ids if i[0] in "SP"),
          "the run of show calls for real pages, coded cards and b-roll, and every page and card is in the asset table")
    check(plan["description"].splitlines()[0].startswith("Get a cash offer on your house in Knox County: https://")
          and "utm_source=youtube" in plan["description"], "the description leads with the tracked link")
    check(10 <= len(plan["tags"]) <= 15, "10 to 15 tags")
    out = video_plan.render(t, r)
    check("Title 1:" in out and "Needs a person" in out and "video_plan.md:" in out, "the answer lists titles, what a person does, the files")
    check(not r["drafted"], "with drafting off, the template stands")
    # the model on: a good paragraph is used; one with a number nobody gave is not; one that breaks a rule is not
    os.environ["INBOUND_DRAFTS"] = "on"
    replies = {"mode": "good"}

    def ask(system, user):
        if "first spoken line" in system:
            return ("Here is how probate works in Knox County, step by step, before you sell.", 8000, 400)
        if replies["mode"] == "number":
            return ("This video explains probate in Knox County. We close in 7 days every time.", 20000, 4000)
        if replies["mode"] == "rescue":
            return ("This video shows how we can stop your foreclosure in Knox County.", 20000, 4000)
        return ("This video explains how probate works when a house in Knox County is sold. It covers who can sign, "
                "the court steps and the closing. Example Home Buyers is a local home buyer.", 20000, 4000)
    drafts.ASK = ask
    r = video_plan.run(_task(5, "video_plan", {"topic": "how probate works in Knox County"}))
    desc = (Path(r["run_dir"]) / "files" / "description.txt").read_text(encoding="utf-8")
    check("the description" in r["drafted"] and "who can sign" in desc, "a model paragraph that passes is used")
    replies["mode"] = "number"
    r = video_plan.run(_task(6, "video_plan", {"topic": "how probate works in Knox County"}))
    desc = (Path(r["run_dir"]) / "files" / "description.txt").read_text(encoding="utf-8")
    check("7 days" not in desc and "the description" not in r["drafted"],
          "a drafted number the plan does not say sends the paragraph back to the template")
    replies["mode"] = "rescue"
    r = video_plan.run(_task(7, "video_plan", {"topic": "how foreclosure works in Blount County"}))
    desc = (Path(r["run_dir"]) / "files" / "description.txt").read_text(encoding="utf-8")
    check("stop your foreclosure" not in desc.lower() and any("never" in n.lower() for n in r["care_notes"]),
          "a draft promising to stop a foreclosure never ships, and the plan carries the care note")
    used = store.spent(task_id=5)
    check(used > 0, "the model's cost is booked to the task")
    os.environ["INBOUND_DRAFTS"] = "off"
    drafts.ASK = None
    r = video_plan.run(_task(8, "video_plan", {"topic": ""}))
    check(not r["ok"] and "topic" in r["problem"], "no topic is a plain answer, not a failure")

    # ---- captions from the thread
    vtt = _vtt().encode("utf-8")
    posted = {"C-REMY": [{"id": "F1", "name": "probate-video.vtt", "kind": "text", "url": "https://files.example.test/F1"}]}
    ic.FILES = lambda channel, thread: posted.get(channel, [])
    ic.FETCH = lambda f: vtt
    t = _task(9, "youtube_metadata", {"video": "probate-video.vtt"})
    r = youtube_metadata.run(t)
    check(r["ok"] and r["place"] == "Knox County" and len(r["chapters"]) >= 3 and r["chapters"][0][0] == "0:00",
          "packaging from a posted caption file: the place read from what was said, chapters from 0:00")
    check(all("Knox County" in x for x in r["titles"]) and not r["blocking"], "place-led titles that pass the rules")
    out = youtube_metadata.render(t, r)
    check("Chapters (" in out and "description.txt:" in out, "the answer lists the chapters and links the description")
    r = youtube_metadata.run(_task(10, "youtube_metadata", {"video": "missing.srt"}))
    check(not r["ok"] and "no caption or transcript file named missing.srt" in r["problem"],
          "a file the thread does not hold is named")
    r = youtube_metadata.run(_task(28, "youtube_metadata", {"video": "the captions I posted above"}))
    check(r["ok"] and "newest" in r["source_note"] and "Note: used probate-video.vtt" in youtube_metadata.render(
        _task(28, "x"), r), "a file described rather than named reads the newest caption file, and says so")
    r = youtube_metadata.run(_task(11, "youtube_metadata", {"video": "https://www.youtube.com/watch?v=Ex4mple0001"}))
    check(not r["ok"] and "YouTube Studio" in r["problem"], "with yt-dlp absent, a YouTube link gets the Studio steps")
    ic.YTDLP = lambda url, folder: (_vtt(2), "")
    r = youtube_metadata.run(_task(12, "youtube_metadata", {"video": "https://youtu.be/Ex4mple0002"}))
    check(r["ok"] and r["source"].startswith("https://youtu.be/"), "with yt-dlp, a YouTube link's captions are read")
    ic.YTDLP = None

    # ---- cut plan
    t = _task(13, "cut_plan", {"video": "probate-video.vtt"}, details="find 4 Shorts")
    r = cut_plan.run(t)
    check(r["ok"] and 1 <= len(r["clips"]) <= 4 and r["fillers_certain"] >= 1,
          "a cut plan of at most four Shorts, with the certain filler cuts found")
    files = Path(r["run_dir"]) / "files"
    check((files / "clip_01.srt").is_file() and (files / "captions.zip").is_file() and (files / "cut_plan.csv").is_file(),
          "captions per clip, a zip of them, and the plan as a table")
    srt = (files / "clip_01.srt").read_text(encoding="utf-8")
    check(srt.startswith("1\n00:00:00,") and content.cutplan.parse(srt)[0].start < 0.05
          and not content.cutplan.check_srt(srt),
          "each clip's captions are re-timed to start at zero and pass the stamp check")
    check(all(25 <= c["seconds"] <= 60 for c in r["clips"]), "every Short is 25 to 60 seconds")
    out = cut_plan.render(t, r)
    check("1) " in out and "full size" in out and "captions.zip:" in out, "the answer lists the Shorts, the privacy check and the files")
    posted["C-REMY"] = [{"id": "F2", "name": "notes.txt", "kind": "text", "url": "https://files.example.test/F2"}]
    ic.FETCH = lambda f: b"Just words, no times at all, from a call about selling a house."
    r = cut_plan.run(_task(14, "cut_plan", {"video": "notes.txt"}))
    check(not r["ok"] and "no times" in r["problem"], "a transcript with no times asks for the VTT or SRT")
    posted["C-REMY"] = []
    r = cut_plan.run(_task(15, "cut_plan", {"video": ""}))
    check(not r["ok"] and "no caption or transcript file" in r["problem"], "nothing posted is said plainly")

    # ---- a seller's story, only with written permission
    rec = {"uuid": "rec-1", "owner": {"first_name": "DANA M", "last_name": "Sampleton"},
           "address": {"street": "123 Example Ridge Way", "city": "Maryville", "postal_code": "37801"}, "tags": []}
    ic.FIND = lambda address: (rec, "") if "example ridge" in address.lower() else (None, "No record in this account "
                                                                                      "matches %r." % address)
    ic.CRM = _FakeCRM({})
    t = _task(16, "case_study", {"address": "123 Example Ridge Way, Maryville"})
    r = case_study.run(t)
    check(not r.get("ok") and "written permission" in r["refused"] and "Hi Dana" in r["ask"],
          "no written permission: no story, and the note to ask the seller")
    check("Story Permission tag" in case_study.render(t, r), "the answer says how to record the permission")
    r = case_study.run(_task(17, "case_study", {"address": "123 Example Ridge Way, Maryville"},
                             details="She has not signed the permission form yet."))
    check(not r.get("ok"), "a sentence that negates the permission never counts")
    rec["tags"] = [{"title": "Story Permission"}]
    t = _task(18, "case_study", {"address": "123 Example Ridge Way, Maryville"},
              details='Closed in 21 days. She said "It went smoothly from start to finish."')
    r = case_study.run(t)
    story_files = (Path(r["run_dir"]) / "files" / "story.md").read_text(encoding="utf-8") + r["post"]
    check(r["ok"] and r["first_name"] == "Dana" and r["town"] == "Maryville" and "21 days" in r["post"]
          and "smoothly" in r["post"], "with the tag: first name, town, the timeline and their own words")
    check(not any(x in story_files for x in ("Sampleton", "123 Example", "Example Ridge", "37801", "$")),
          "never the last name, the street, the house number, the ZIP or a price")
    check("Story Permission tag on the record" in r["consent"], "the answer says where the permission came from")
    rec["tags"] = []
    ic.CRM = _FakeCRM({"Story Permission": "2026-11-03"})
    r = case_study.run(_task(19, "case_study", {"address": "123 Example Ridge Way, Maryville"}))
    check(r.get("ok") and "Story Permission field" in r["consent"], "a dated Story Permission field counts as permission")
    ic.CRM = _FakeCRM({})
    r = case_study.run(_task(20, "case_study", {"address": "123 Example Ridge Way, Maryville"},
                             details='Her signed permission form is on file. "We loved the porch on Example Ridge."'))
    check(r.get("ok") and r["consent_where"] == "ask" and any("street" in d["why"] for d in r["dropped"]),
          "permission stated in the ask counts, and a quote naming the street is left out")
    rec2 = {"uuid": "rec-2", "owner": {"company": "Sample Holdings LLC"}, "address": {"city": "Alcoa"}, "tags": ["Story Permission"]}
    ic.FIND = lambda address: (rec2, "")
    r = case_study.run(_task(21, "case_study", {"address": "9 Sample Rd, Alcoa"}))
    check(not r.get("ok") and "company" in r["refused"], "a company owner has no first name to tell a story with")
    ic.FIND = lambda address: (None, "No record in this account matches %r." % address)
    r = case_study.run(_task(22, "case_study", {"address": "5 Nowhere Ln"}))
    check(not r["ok"] and "No record" in r["problem"], "an address with no record is said plainly")

    # ---- a local page, held to the doorway rule
    ic.SITE = lambda p: {}
    t = _task(23, "page_draft", {"topic": "selling an inherited house in Knox County"})
    r = page_draft.run(t)
    check(r["ok"] and r["kind"] == "situation" and r["slots"] >= 3 and "Service" in r["schema"] and "FAQPage" in r["schema"],
          "a situation page with local fact slots, a Service node and an FAQ")
    html = next((Path(r["run_dir"]) / "files").glob("page_*.html")).read_text(encoding="utf-8")
    check("Equal Housing Opportunity" in html and "application/ld+json" in html,
          "the page carries the Equal Housing Opportunity line and its structured data")
    check(len(history.drafts("page_draft")) == 1, "the passing draft is kept so the next one is held against it")
    out = page_draft.render(t, r)
    check("Doorway check: nothing to hold it against yet" in out and "Fill the" in out,
          "the answer says what the doorway check had to compare against and what to fill")
    r = page_draft.run(_task(24, "page_draft", {"topic": "selling an inherited house in Blount County"}))
    check(not r["ok"] and "place swapped" in r["refused"] and r["more_words"] > 0,
          "the same page for another county is refused as a doorway, with how much more it needs")
    out = page_draft.render(_task(24, "page_draft"), r)
    check(out.startswith("Not drafted:") and "Fact:" in out, "the refusal says how to give it real local facts")
    r = page_draft.run(_task(25, "page_draft", {"topic": "selling an inherited house in Knox County"}))
    check(r["ok"], "asking for the same page again replaces the earlier draft instead of being refused against it")
    ic.SITE = lambda p: {"https://www.example.com/we-buy-houses-alcoa/": content.page_text(
        content.page_draft("we buy houses in Alcoa", real)["page"])}
    r = page_draft.run(_task(26, "page_draft", {"topic": "we buy houses in Maryville"}))
    check(not r["ok"] and "we-buy-houses-alcoa" in r["refused"], "an area page that is the site's Alcoa page with the city swapped is refused")
    ic.SITE = lambda p: {}
    r = page_draft.run(_task(27, "page_draft", {"topic": "we buy houses in Knoxville"},
                             details="Fact: The Knox County Register of Deeds records every deed in the City County Building."))
    check(r["ok"] and r["kind"] == "area" and r["facts_used"] == 1, "an area page uses the facts a person gave")
    out = page_draft.render(_task(27, "page_draft"), r)
    check("Doorway check: clean against" in out and "earlier drafts" in out,
          "a later page is held against the earlier drafts and says how many")
    _site_pages_check(check, ic, real)

    # ---- the weekly stage
    from .autopilot import policy, sweep
    st_block = {"kind": "contentplan", "owner": "content", "mode": "plan", "schedule": "Fri 09:20", "slack": "marketing",
                "covers": ["ibcalendar"], "summary": "Next week's content.", "weeks": 1, "gsc_days": 28}
    pb = {"business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
          "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": ["Casey"]},
          "stages": {"inbound_content_week": st_block}}
    from .selftest_autopilot import EMPLOYEES
    try:
        pol, why = policy.parse(pb, EMPLOYEES), ""
    except policy.PolicyError as exc:
        pol, why = None, str(exc)
    check(pol is not None and "inbound_content_week" in pol.stages,
          "the handed-over block loads with no problems%s" % ((" (%s)" % why[:200]) if why else ""))
    if pol is None:
        return
    st = pol.stages["inbound_content_week"]
    check(ic.block_problems(st) == [], "a good block has nothing wrong")
    bad = policy.Stage(id="x", kind="contentplan", owner="content", mode="plan", summary="", schedule=[], presets=[],
                       params={"week": 1, "gsc_days": 200, "refresh": "yes"})
    msgs = " | ".join(ic.block_problems(bad))
    check("did you mean weeks" in msgs and "gsc_days must be" in msgs and "refresh must be" in msgs,
          "a near-miss setting and an out-of-range one are refused")
    check(scheduler.parse("Fri 09:20").days == frozenset({4}), "the schedule fires Fridays")
    check(channels.department("contentplan", "inbound_content_week", st) == "marketing", "the stage reports to marketing")
    ic.PROFILE = example
    out = sweep.run("inbound_content_week", crm=object(), now=NOW, pol=pol, sources={}, scorer=object())
    check(out.problems and "invented example" in out.problems[0] and
          channels.classify(out.problems[0], "contentplan") == "setup",
          "the stage never plans on the invented example, and says so as a setup to-do")
    ic.PROFILE = real
    ic.GOOGLE = _NoGoogle()
    before = len(history.drafts("post_topic"))
    out = sweep.run("inbound_content_week", crm=object(), now=NOW, pol=pol, sources={}, scorer=object(),
                    task={"id": 901, "source": "schedule"})
    saved_posts = history.drafts("post_topic")
    check(out.head.startswith("Next content (week of Mon Dec 7)") and any(ln.startswith("Video:") for ln in out.lines),
          "next week's plan: the head names the week, a line names the video")
    check(len(saved_posts) - before == 1 and all(d["body"].get("stage") == "inbound_content_week" for d in saved_posts[:1]),
          "the week's Business Profile post topic is saved for Scout's post stage, stamped with the stage")
    check(not out.live and out.writes == 0, "plan mode writes nothing to any account")
    check(any("not connected" in ln for ln in out.lines), "the report says the plan came from the bank because Search Console is not connected")
    check(Path(out.run_dir, "files", "content_week_2026-12-07.md").is_file(), "the week's plan is a file the board can link")
    again = sweep.run("inbound_content_week", crm=object(), now=NOW, pol=pol, sources={}, scorer=object())
    check(len(history.drafts("post_topic")) - before == 1 and any("Already planned" in ln for ln in again.lines),
          "a second run that week reports the same plan and saves nothing twice")
    posts = sweep.posts({"id": 902, "workflow": "inbound_content_week", "source": "schedule"}, out.as_dict())
    check(len(posts) == 1 and posts[0]["kind"] in ("chat", "pipeline"), "the weekly plan posts once, as a report")
    later = datetime(2026, 12, 11, 14, 20, tzinfo=timezone.utc)
    nxt = sweep.run("inbound_content_week", crm=object(), now=later, pol=pol, sources={}, scorer=object())
    plan1 = json.loads(history.kv_get("content:plan:2026-12-07"))
    plan2 = json.loads(history.kv_get("content:plan:2026-12-14"))
    check(plan1["weeks"][0]["video"]["topic"] != plan2["weeks"][0]["video"]["topic"] and nxt.head.startswith("Next content"),
          "the next week plans a different video (recent topics rotate to the back)")
    ic.ROWS = lambda p, days: (_ for _ in ()).throw(RuntimeError("Search Console answered HTTP 403: forbidden"))
    pol2 = policy.parse(dict(pb, stages={"inbound_content_week": dict(st_block, refresh=True)}), EMPLOYEES)
    open_before = len(history.drafts("post_topic"))
    bad_run = sweep.run("inbound_content_week", crm=object(), now=NOW, pol=pol2, sources={}, scorer=object())
    check(bad_run.problems and channels.classify(bad_run.problems[0], "contentplan") == "breakage" and bad_run.head,
          "a Search Console refusal is breakage for the issues channel, and the plan still comes from the bank")
    check(len(history.drafts("post_topic")) == open_before and len(history.drafts("post_topic", status="replaced")) == 1,
          "a refreshed week replaces its earlier post topics instead of queueing them twice")
    ic.ROWS = None
    ic.TODAY = NOW.date()
    r = content_calendar.run(_task(29, "content_calendar"))
    cal = json.loads((Path(r["run_dir"]) / "files" / "content_calendar.json").read_text(encoding="utf-8"))
    stored = json.loads(history.kv_get("content:plan:2026-12-07"))["weeks"][0]
    check(len(cal["weeks"]) == 4 and cal["weeks"][0]["video"]["title"] == stored["video"]["title"]
          and stored["video"]["topic"] not in [w["video"]["topic"] for w in cal["weeks"][1:]]
          and [w["week"] for w in cal["weeks"]] == [1, 2, 3, 4] and cal["weeks"][1]["starts"] == "2026-12-14",
          "the calendar asked in Slack keeps the week the stage already planned and carries on from there")
    check("weekly stage already made" in content_calendar.render(_task(29, "x"), r), "and says so")
    ic.TODAY = None
    ic.PROFILE = {}
    none = sweep.run("inbound_content_week", crm=object(), now=NOW, pol=pol, sources={}, scorer=object())
    check(none.problems and channels.classify(none.problems[0], "contentplan") == "setup" and not none.head,
          "no profile at all is a setup to-do and the stage plans nothing")


def _site_pages_check(check, ic, real: dict) -> None:
    """The site reader itself, on a fake web session: robots.txt obeyed, a sitemap index followed one level, and the
    place matched in the page's path only (this invented domain names a city, so every page would match on it)."""
    import time

    import requests
    host = "https://www.knoxvillecash.example"

    class Resp:
        def __init__(self, code, text, ctype="text/html"):
            self.status_code, self.text, self.headers = code, text, {"content-type": ctype}

    pages = {host + "/robots.txt": Resp(200, "User-agent: *\nDisallow: /private/", "text/plain"),
             host + "/sitemap.xml": Resp(200, "<sitemapindex><sitemap><loc>%s/pages.xml</loc></sitemap></sitemapindex>"
                                         % host, "application/xml"),
             host + "/pages.xml": Resp(200, "<urlset><url><loc>%s/sell-house-maryville/</loc></url><url><loc>%s/about/"
                                       "</loc></url><url><loc>%s/private/blount-county/</loc></url></urlset>" % (
                                           host, host, host), "application/xml"),
             host + "/sell-house-maryville/": Resp(200, "<html><body><h1>Sell your house in Maryville</h1><p>We buy "
                                                         "houses as-is.</p></body></html>")}

    class Session:
        def __init__(self):
            self.headers = {}

        def get(self, url, timeout=20):
            return pages.get(url, Resp(404, ""))

    keep = (requests.Session, time.sleep, ic.SITE)
    requests.Session, time.sleep, ic.SITE = Session, (lambda s: None), None
    try:
        got, note = ic.site_pages(dict(real, business=dict(real["business"], site=host)))
    finally:
        requests.Session, time.sleep, ic.SITE = keep
    check(list(got) == [host + "/sell-house-maryville/"] and "Maryville" in got[host + "/sell-house-maryville/"]
          and "read 1" in note, "the site reader follows the sitemap index, obeys robots.txt and matches the place in the "
                                "path only")


class _NoGoogle:
    """The inbound Google sign-in not set up: ready() says no, so nothing is ever requested."""

    def ready(self):
        return False

    def missing(self):
        return ["INBOUND_GOOGLE_REFRESH_TOKEN"]

    def request(self, *a, **k):
        raise AssertionError("the selftest tried to reach Google")


class _FakeCRM:
    def __init__(self, fields: dict):
        self.fields = fields

    def custom_fields(self, uuid):
        return dict(self.fields)
