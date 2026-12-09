"""Remy's video to blog post and Scout's SEO plan: the workflows video_blog and seo_plan, the weekly stage kind
blogwatch, the blog_draft release and the calendar's blog step. Zero network: a fake profile, fake Slack files, a
fake model, a fake transcription, a fake YouTube feed and a fake WordPress; its own agents database, runs folder and
inbound data dir. Every person, street and number is invented (Example and Sample streets, the 865-555-01xx
exchange).
"""
from __future__ import annotations

import copy
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config

NOW = datetime(2026, 12, 7, 14, 10, tzinfo=timezone.utc)          # Monday 9:10am Eastern
ROW = ("blogwatch", ("inbound_blog", "run_blogwatch", "free", False, False))
TALK = [
    "Who can sell a house that is still in probate in Knox County?",
    "The short answer is that only the personal representative the court names can sign for the estate.",
    "Until the court names that person, nobody can sign a deed for the house.",
    "The court gives the personal representative a paper called letters, and the title company will ask to see them.",
    "The first step is opening the estate with the court that handles probate in Knox County.",
    "You bring the death certificate, and you bring the will if there is one.",
    "While you wait, keep the house insured and keep the utilities on.",
    "An empty house with the power off can get damaged fast in the winter.",
    "The second step is finding out whether the sale needs the court's approval.",
    "Ask the estate's attorney which rule applies before anyone signs anything.",
    "The third step is getting the family on the same page.",
    "Everyone who has to sign must agree, and that is where many sales slow down.",
    "A written offer helps here, because it gives everyone a real number to talk about.",
    "Can the house be sold before probate is finished?",
    "Often it can, once the court names the personal representative and the attorney says the sale is allowed.",
    "The fourth step is cleaning out the house, or deciding not to.",
    "You do not have to empty the house before you sell it to us.",
    "Take the photos, the papers and anything that matters to the family first.",
    "The fifth step is the closing itself.",
    "The personal representative signs at closing, not every heir.",
    "The title company checks the letters, checks the deed, and handles the money.",
    "The money from the sale goes to the estate first, then out to the heirs the way the will or the law says.",
    "Nobody should hand money to a buyer before closing.",
    "How long does the whole thing take?",
    "Once the personal representative has letters and the family agrees, we can close in about thirty days.",
    "What papers should you find before you call anyone?",
    "Find the will, find the court's letters, and find the deed to the house.",
    "Those papers answer most of the questions a buyer or an attorney will ask.",
    "If you have a house in Knox County that came through an estate, call or text us at 865-555-0100.",
]
FEED_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
 <entry><id>yt:video:AbCdEfGhIj0</id><yt:videoId>AbCdEfGhIj0</yt:videoId><title>How probate works in Knox County</title>
  <link rel="alternate" href="https://www.youtube.com/watch?v=AbCdEfGhIj0"/><published>2026-12-01T15:00:00+00:00</published></entry>
 <entry><id>yt:video:ZyXwVuTsRq9</id><yt:videoId>ZyXwVuTsRq9</yt:videoId><title>Selling a rental with tenants in Maryville</title>
  <link rel="alternate" href="https://www.youtube.com/watch?v=ZyXwVuTsRq9"/><published>2026-11-20T15:00:00+00:00</published></entry>
 <entry><id>yt:video:OldOldOld01</id><yt:videoId>OldOldOld01</yt:videoId><title>An older video</title>
  <link rel="alternate" href="https://www.youtube.com/watch?v=OldOldOld01"/><published>2026-08-01T15:00:00+00:00</published></entry>
</feed>
"""


def _vtt(rounds: int = 2) -> str:
    def st(t: float) -> str:
        return "%02d:%02d:%06.3f" % (int(t // 3600), int(t % 3600 // 60), t % 60)
    out, t = ["WEBVTT", ""], 0.0
    for r in range(rounds):
        for s in TALK:
            line = s if r == 0 else s.replace("house", "home", 1)
            d = len(line.split()) / 2.6
            out += ["%s --> %s" % (st(t), st(t + d)), line, ""]
            t += d + 0.3
    return "\n".join(out)


def _register() -> bool:
    from .autopilot import policy, registry
    kind, row = ROW
    if kind in registry.EXTRA:
        return False
    registry.EXTRA[kind] = row
    policy.KINDS = tuple(policy.KINDS) + (kind,)
    policy.SPEND_BY_KIND[kind] = row[2]
    policy.NO_PRESETS = tuple(policy.NO_PRESETS) + (kind,)
    return True


def _unregister(added: bool) -> None:
    if not added:
        return
    from .autopilot import policy, registry
    kind = ROW[0]
    registry.EXTRA.pop(kind, None)
    policy.KINDS = tuple(k for k in policy.KINDS if k != kind)
    policy.SPEND_BY_KIND.pop(kind, None)
    policy.NO_PRESETS = tuple(k for k in policy.NO_PRESETS if k != kind)


def run(check, tmp: Path) -> None:
    from . import store
    from .autopilot import inbound_blog, inbound_content as ic
    from .workflows import video_blog, walkthrough_video as wv
    base = Path(tmp) / "inbound_videoblog"
    base.mkdir(parents=True, exist_ok=True)
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.PUBLIC_URL, config.WEBHOOK_SECRET,
            config.SLACK_VOICE, config.SLACK_LAYOUT, config.PLAN_POSTS)
    names = ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR", "INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_DRAFTS",
             "INBOUND_DAILY_USD", "INBOUND_GSC_SITE", "INBOUND_WP_URL", "INBOUND_WP_USER", "INBOUND_WP_APP_PASSWORD",
             "SERPAPI_KEY", "OPENROUTER_API_KEY", "AGENTS_VIDEO_WORK_DIR")
    env_keep = {k: os.environ.get(k) for k in names}
    config.DATA_DIR, config.DB_PATH, config.RUNS_DIR = base, base / "agents.db", base / "runs"
    config.PUBLIC_URL, config.WEBHOOK_SECRET = "https://agents.example.test", "test-secret"
    config.SLACK_VOICE, config.SLACK_LAYOUT, config.PLAN_POSTS = "plain", "classic", "digest"
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound")
    os.environ["AGENTS_DATA_DIR"] = str(base)
    os.environ["AGENTS_VIDEO_WORK_DIR"] = str(base / "video_work")
    for k in ("INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_GSC_SITE", "INBOUND_WP_URL", "INBOUND_WP_USER",
              "INBOUND_WP_APP_PASSWORD", "SERPAPI_KEY", "OPENROUTER_API_KEY"):
        os.environ.pop(k, None)
    os.environ["INBOUND_DRAFTS"] = "off"
    os.environ["INBOUND_DAILY_USD"] = "10"
    store.init()
    from inbound import drafts
    saved_ic = {n: getattr(ic, n) for n in ("PROFILE", "GOOGLE", "ROWS", "FILES", "FETCH", "YTDLP", "TODAY", "LINK_ASSETS")}
    saved_blog = {n: getattr(inbound_blog, n) for n in ("FEED", "HTTP", "PROFILE", "DATA_DIR")}
    saved_vb = {n: getattr(video_blog, n) for n in ("SERP", "TRANSCRIBE")}
    saved_wv = {n: getattr(wv, n) for n in ("PROBE", "AUDIO", "SAVE", "choose", "paid_ok")}
    saved_live = config.live
    saved_ask, saved_yt = drafts.ASK, sys.modules.get("yt_dlp", "absent")
    sys.modules["yt_dlp"] = None              # never a live caption download, installed or not
    added = _register()
    try:
        _checks(check, base)
    finally:
        _unregister(added)
        for n, v in saved_ic.items():
            setattr(ic, n, v)
        for n, v in saved_blog.items():
            setattr(inbound_blog, n, v)
        for n, v in saved_vb.items():
            setattr(video_blog, n, v)
        for n, v in saved_wv.items():
            setattr(wv, n, v)
        config.live = saved_live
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


def _task(i: int, workflow: str, inputs: dict | None = None, details: str = "", agent: str = "content") -> dict:
    return {"id": i, "workflow": workflow, "agent": agent, "source": "agent:%s" % agent, "thread_id": "th-%d" % i,
            "slack_channel": "C-REMY", "slack_thread": "1700000000.%04d" % i,
            "payload": json.dumps({"inputs": inputs or {}, "details": details, "requested_by": "Remy"})}


def _checks(check, base: Path) -> None:
    from inbound import content, videoblog
    from inbound import profile as prof
    from . import channels, scheduler, store
    from .autopilot import inbound_blog, inbound_content as ic, ledger, policy, sweep
    from .workflows import content_calendar, seo_plan, video_blog, walkthrough_video as wv

    example = prof.load(example_ok=True)
    real = copy.deepcopy(example)
    real["business"]["example"] = False
    real["business"]["name"] = "Sample Street Home Buyers"
    real["business"]["owner_name"] = "Sam Sample"
    real["content"] = {"youtube_channel_id": "UCsampleSampleSample01"}

    mods = (video_blog, seo_plan, inbound_blog)
    for mod in mods[:2]:
        check(callable(getattr(mod, "run", None)) and callable(getattr(mod, "render", None)),
              "%s has run and render" % mod.__name__.rsplit(".", 1)[-1])
    raw = b"".join(Path(m.__file__).read_bytes() for m in mods + (videoblog,)) + Path(__file__).read_bytes()
    text = raw.decode("utf-8")
    check(b"\x08" not in raw and b"\r\n" not in raw and chr(0x2014) not in text and chr(0x2013) not in text,
          "no backspace byte, no CRLF and no em or en dash in any video to blog module")

    class _NoGoogle:
        def ready(self):
            return False

        def missing(self):
            return ["GOOGLE_OAUTH_REFRESH_TOKEN"]

        def request(self, *a, **k):
            raise AssertionError("no Google call in a selftest")
    ic.GOOGLE = _NoGoogle()

    # ---- no profile: plain answers
    ic.PROFILE = {}
    r = video_blog.run(_task(1, "video_blog", {"video": "talk.vtt"}))
    check(not r["ok"] and "does not exist yet" in r["problem"], "with no profile the post says the profile is missing")
    check(video_blog.render(_task(1, "x"), r).startswith("No blog post yet"), "and says so in one line")
    r = seo_plan.run(_task(2, "seo_plan", agent="seo"))
    check(not r["ok"] and seo_plan.render(_task(2, "x"), r).startswith("No SEO plan yet"), "the SEO plan too")

    # ---- a caption file on the thread
    ic.PROFILE = real
    vtt = _vtt().encode("utf-8")
    posted = {"C-REMY": [{"id": "F1", "name": "probate-video.vtt", "kind": "text", "url": "https://files.example.test/F1"}]}
    ic.FILES = lambda channel, thread: posted.get(channel, [])
    ic.FETCH = lambda f: vtt
    ic.TODAY = NOW.date()
    t = _task(3, "video_blog", {"video": "https://www.youtube.com/watch?v=AbCdEfGhIj0"},
              details="published: 2026-12-01\nFact: the Knox County Chancery Court handles probate (its web page)")
    r = video_blog.run(t)
    check(r["ok"] and r["source"] == "probate-video.vtt" and r["place"] == "Knox County",
          "a YouTube link with the captions posted on the thread: the caption file is read first")
    files = Path(r["run_dir"]) / "files"
    check(all((files / n).is_file() for n in r["files"]) and len(r["files"]) == 6,
          "the post's markdown, HTML, preview, schema, pack and JSON are written")
    html = (files / ("%s.html" % r["slug"])).read_text(encoding="utf-8")
    check("youtube-nocookie.com/embed/AbCdEfGhIj0" in html and html.count("application/ld+json") >= 3,
          "the HTML embeds the video and carries the structured data")
    rec = videoblog.record(r["slug"])
    check(rec and rec["status"] == "draft" and rec["video_id"] == "AbCdEfGhIj0", "the post is recorded as a draft")
    slug3 = r["slug"]
    check(r["batch"] is None and "not connected" in r["wp_note"] and "paste" in r["wp_note"],
          "with no WordPress settings the files are the deliverable and the answer says to paste them")
    out = video_blog.render(t, r)
    check("Blog post from probate-video.vtt" in out and "Files (" in out and "published_url" in out,
          "the Slack answer names the source, the files and how to mark it live")
    check(all(len(ln) < 600 for ln in out.splitlines()), "every Slack line stays short")
    check(r["usd"] == 0.0 and not r["drafted"] in ("model",), "drafting off: the template, at no cost")

    # ---- People Also Ask, read only when a SerpApi key and the day's budget allow
    class _Serp:
        usd = 0.01
        on_search = None

        def ready(self):
            return True

        def google(self, q, **kw):
            self.on_search("google", self.usd)
            return {"related_questions": [{"question": "Who signs at closing when a house is in probate?"},
                                          {"question": "Can the house be sold before probate is finished?"}]}
    video_blog.SERP = _Serp()
    r = video_blog.run(_task(14, "video_blog", {"video": "probate-video.vtt"}))
    check(r["ok"] and r["paa"] == 2 and store.spent(task_id=14) >= 0.01,
          "People Also Ask is one search inside the inbound caps, booked to the task")
    check(r["slug"] == slug3 + "-2" and any("neither record is lost" in n for n in r["notes"]) and
          videoblog.record(slug3)["video_id"] == "AbCdEfGhIj0",
          "a second post on the same search gets its own record and a note; the first keeps its video")
    r = video_blog.run(_task(15, "video_blog", {"video": "probate-video.vtt"}, details="no search"))
    check(r["ok"] and r["paa"] == 0 and store.spent(task_id=15) == 0, "'no search' in the ask skips it")
    video_blog.SERP = None

    # ---- a YouTube link alone: yt-dlp is not here, so it asks for the caption file
    ic.FILES = lambda channel, thread: []
    wv.choose = lambda task, inputs, details, st: ([], [], "there is no walkthrough video on this thread")
    r = video_blog.run(_task(4, "video_blog", {"video": "https://youtu.be/AbCdEfGhIj0"}))
    check(not r["ok"] and ("yt-dlp" in r["problem"] or "YouTube Studio" in r["problem"]),
          "a YouTube link with no captions says yt-dlp is not here and asks for the caption file")

    # ---- a posted video file on a dry box, then where paying is allowed
    wv.choose = lambda task, inputs, details, st: ([{"id": "V1", "name": "talk.mp4", "kind": "file"}], [], "")
    wv.paid_ok = lambda st: False
    r = video_blog.run(_task(5, "video_blog", {"video": "talk.mp4"}))
    check(not r["ok"] and "dry mode" in r["problem"] and "Download" in r["problem"],
          "a posted video on a dry box is not transcribed; the answer says how to get the captions")
    fake = base / "talk.mp4"
    fake.write_bytes(b"not a real video")
    wv.paid_ok = lambda st: True
    wv.SAVE = lambda f, work: {"path": str(fake), "name": "talk.mp4"}
    wv.PROBE = lambda path: {"seconds": 240.0, "video": True, "audio": True}
    wv.AUDIO = lambda path, start, length: b"mp3"
    said = ["TRANSCRIPT"] + ["[%d:%02d] %s" % (int(i * 7) // 60, int(i * 7) % 60, s) for i, s in enumerate(TALK * 2)]
    video_blog.TRANSCRIBE = lambda mp3, prompt: ("\n".join(said), {"cost": 0.0021})
    r = video_blog.run(_task(6, "video_blog", {"video": "talk.mp4", "keyword": "sell house in probate knox county"}))
    check(r["ok"] and r["source_kind"] == "transcribed" and r["usd"] >= 0.002,
          "a posted video is transcribed inside the video caps and its cost is on the answer")
    check(store.spent(task_id=6) >= 0.002, "the transcription is booked to the task")
    from inbound import spendcap
    check(spendcap.usd_today() >= 0.002, "and to the inbound team's day cap")
    os.environ["INBOUND_DAILY_USD"] = "0"
    r = video_blog.run(_task(19, "video_blog", {"video": "talk.mp4"}))
    check(not r["ok"] and "day budget" in r["problem"] and store.spent(task_id=19) == 0,
          "with the inbound day budget spent, a posted video is not transcribed")
    os.environ["INBOUND_DAILY_USD"] = "10"
    video_blog.TRANSCRIBE = None

    # ---- the model drafts, and the facts check holds it
    os.environ["INBOUND_DRAFTS"] = "on"
    calls = []

    def ask(system, user):
        calls.append(user)
        body = {"seo_title": "Selling a house through probate in Knox County",
                "h1": "Selling a house through probate in Knox County",
                "intro": ("Only the personal representative the court names can sign for the estate. Until the court "
                          "names that person, nobody can sign a deed for the house. The court gives that person "
                          "letters, and the title company will ask to see them before any closing in Knox County."),
                "sections": [{"h2": "Who can sell a house in probate?", "body": "Only the personal representative can "
                              "sign for the estate.", "quotes": []},
                             {"h2": "Does the sale need the court's approval?", "body": "Ask the estate's attorney which "
                              "rule applies before anyone signs anything.", "quotes": []},
                             {"h2": "How long does it take?", "body": "We close in 9 days, guaranteed." if len(calls) == 1
                              else "Once the family agrees, we can close in about thirty days.", "quotes": []}],
                "faq": [], "takeaways": []}
        return json.dumps(body), 9000, 2500
    from inbound import drafts
    drafts.ASK = ask
    ic.FILES = lambda channel, thread: posted.get(channel, [])
    r = video_blog.run(_task(7, "video_blog", {"video": "probate-video.vtt"}))
    page = (Path(r["run_dir"]) / "files" / ("%s.md" % r["slug"])).read_text(encoding="utf-8")
    check(len(calls) == 2 and "9 days" not in page and "guaranteed" not in page.lower(),
          "a drafted line with a number nobody said goes back once, and never ships")
    check(store.spent(task_id=7) > 0 and r["drafted"] in ("model", "mixed", "template"), "the model's cost is booked")
    drafts.ASK = None
    os.environ["INBOUND_DRAFTS"] = "off"

    # ---- marking a post live makes it an asset
    slug = videoblog.find_video("AbCdEfGhIj0")["slug"]
    live_url = "https://www.example.com/blog/%s/" % slug
    r = video_blog.run(_task(8, "video_blog", {"published_url": live_url, "video": ""}))
    check(r["ok"] and r.get("marked_only") and videoblog.assets()[0]["url"] == live_url,
          "published_url marks the draft published, and assets() offers it to the link builder")
    check("Marked" in video_blog.render(_task(8, "x"), r), "and says so")
    bad = video_blog.run(_task(9, "video_blog", {"published_url": "not a link"}))
    check(not bad["ok"], "a published_url that is not a live link is refused")

    # ---- WordPress: staged, dry release, refused on a dry box, made on a live box
    os.environ["INBOUND_WP_URL"] = "https://blog.example.com"
    os.environ["INBOUND_WP_USER"] = "sam"
    os.environ["INBOUND_WP_APP_PASSWORD"] = "abcd efgh ijkl mnop"
    ic.FILES = lambda channel, thread: posted.get(channel, [])
    r = video_blog.run(_task(10, "video_blog", {"video": "probate-video.vtt", "keyword": "sell house in probate knox county"}))
    check(r["ok"] and r["batch"] is None and any(x.startswith("doorway") for x in r["blocking"]) and
          "fix first" in r["wp_note"], "a second post with a live post's words is held as a doorway, and no draft is staged")
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound_wp")          # a business with no posts yet
    r = video_blog.run(_task(16, "video_blog", {"video": "https://www.youtube.com/watch?v=AbCdEfGhIj0"}))
    check(r["ok"] and r["batch"] and "staged as batch" in r["wp_note"],
          "with the WordPress settings and nothing to fix, a blog_draft batch is staged (%s)"
          % "; ".join(r.get("blocking") or []))
    if not r.get("batch"):
        return
    b = ledger.batch(r["batch"])
    check(b and b["kind"] == "blog_draft" and b["stage"] == inbound_blog.STAGE and b["status"] == "staged",
          "the batch carries the watch's stage id, so the release rule reads that stage")
    calls_http = []

    def http(method, url, headers, body):
        calls_http.append((method, url, headers, json.loads(body) if body else None))
        if method == "POST":
            return 201, {"id": 77, "status": "draft", "link": "https://blog.example.com/?p=77"}
        return 200, {"id": 77, "status": "draft", "link": "https://blog.example.com/?p=77",
                     "content": {"raw": "<p>x</p><iframe src=\"https://www.youtube-nocookie.com/embed/AbCdEfGhIj0\">"
                                        "</iframe><script type=\"application/ld+json\">{}</script>"}}
    inbound_blog.HTTP = http
    dry = inbound_blog.release(r["batch"], commit=False)
    check(dry["dry"] and dry["sent"] == 1 and "status draft" in dry["next"] and not calls_http,
          "a dry release says what it would make and calls nothing")
    config.live = lambda: False
    refused = inbound_blog.release(r["batch"], commit=True)
    check(refused["sent"] == 0 and "live box only" in refused["problems"][0] and not calls_http,
          "a commit on a box that is not live makes nothing")
    config.live = lambda: True
    done = inbound_blog.release(r["batch"], commit=True)
    post = calls_http[0]
    check(done["sent"] == 1 and post[0] == "POST" and post[1].endswith("/wp-json/wp/v2/posts")
          and post[3]["status"] == "draft" and post[2]["Authorization"].startswith("Basic "),
          "a live release POSTs a draft (never publish) with Basic auth")
    check(calls_http[1][0] == "GET" and "context=edit" in calls_http[1][1] and videoblog.record(r["slug"])["wp_id"] == 77,
          "and reads it back and records its id")
    check(ledger.batch(r["batch"])["status"] == "sent" and not done["problems"],
          "the batch is marked sent, with the embed and the structured data read back")
    config.live = lambda: False
    again = video_blog.run(_task(17, "video_blog", {"video": "https://www.youtube.com/watch?v=AbCdEfGhIj0"}))
    check(again["ok"] and again["batch"] is None and "already holds draft 77" in again["wp_note"],
          "a post WordPress already holds as a draft gets no second draft")
    videoblog.mark_published(again["slug"], "https://www.example.com/blog/%s/" % again["slug"])
    live_again = video_blog.run(_task(18, "video_blog", {"video": "https://www.youtube.com/watch?v=AbCdEfGhIj0"}))
    check(live_again["ok"] and live_again["batch"] is None and "live already" in live_again["wp_note"],
          "a re-run of a live post's video stages no second WordPress post")
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound")
    for k in ("INBOUND_WP_URL", "INBOUND_WP_USER", "INBOUND_WP_APP_PASSWORD"):
        os.environ.pop(k, None)

    # ---- an Astro site whose blog plays the video: the site file, staged as an article batch, copied on release
    from inbound import articles
    from .autopilot import inbound_articles
    site = base / "site_repo"
    (site / "src" / "content" / "blog").mkdir(parents=True, exist_ok=True)
    cfg = ('import { defineCollection, z } from "astro:content";\nconst blog = defineCollection({\n  type: "content",\n'
           '  schema: z.object({\n    title: z.string(),\n    metaTitle: z.string().optional(),\n'
           '    description: z.string(),\n    pubDate: z.coerce.date(),\n    heroImage: z.string().optional(),\n'
           '    author: z.string().default("x"),\n    tags: z.array(z.string()).default([]),\n'
           '    video: z.object({ youtubeId: z.string() }).optional(),\n  }),\n});\n'
           'export const collections = { blog };\n')
    (site / "src" / "content" / "config.ts").write_text(cfg, encoding="utf-8")
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound_astro")
    astro_prof = copy.deepcopy(real)
    astro_prof["blog"] = dict(astro_prof.get("blog") or {}, format="astro", repo_path=str(site))
    ic.PROFILE = astro_prof
    ta = _task(31, "video_blog", {"video": "https://www.youtube.com/watch?v=ZyXwVuTsRq1",
                                  "chapters": "0:00 Who signs | 0:40 The letters | 1:35 Closing day"},
               details="published: 2026-12-02")
    ra = video_blog.run(ta)
    site_md = (Path(ra["run_dir"]) / "files" / str(ra.get("site_file") or "none")) if ra.get("ok") else None
    check(ra["ok"] and ra["format"] == "astro" and site_md is not None and site_md.is_file() and ra["batch"]
          and "staged as batch" in ra["wp_note"] and not ra["site_problems"],
          "an Astro site with a video block: the site file is written and staged as an article batch (%s)"
          % (ra.get("wp_note") or ra.get("problem")))
    if site_md is not None and site_md.is_file():
        fm = articles.parse_frontmatter(site_md.read_text(encoding="utf-8"))
        check((fm.get("video") or {}).get("youtubeId") == "ZyXwVuTsRq1" and [c["start"] for c in (fm.get("video") or {}).get("chapters") or []] == [0, 40, 95],
              "the site file carries the video id and the chapters pasted from YouTube")
        check("Site:" in video_blog.render(ta, ra) and "plays the video at the top" in video_blog.render(ta, ra),
              "the answer names the site file, not WordPress")
    if ra.get("batch"):
        dry = inbound_articles.release(ra["batch"], commit=False)
        check(dry["sent"] == 1 and not list((site / "src" / "content" / "blog").iterdir()),
              "a dry release says what it would copy and copies nothing")
        done = inbound_articles.release(ra["batch"], commit=True)
        landed = site / "src" / "content" / "blog" / ("%s.md" % ra["slug"])
        check(done["sent"] == 1 and landed.is_file() and landed.read_bytes() == site_md.read_bytes(),
              "the release copies the post into the site's src/content/blog, byte for byte, and runs no git")
    (site / "src" / "content" / "config.ts").write_text(cfg.replace("    video:", "    clip:"), encoding="utf-8")
    rb = video_blog.run(_task(32, "video_blog", {"video": "https://www.youtube.com/watch?v=AbCdEfGhIj9"},
                              details="published: 2026-12-02"))
    check(rb["ok"] and rb["batch"] is None and "no video block" in rb["wp_note"],
          "a site whose blog has no video block gets nothing staged, and the answer says why")
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound")
    ic.PROFILE = real

    # ---- the weekly blog watch
    st_block = {"kind": "blogwatch", "owner": "content", "mode": "plan", "schedule": "Mon 09:10", "slack": "marketing",
                "covers": ["ibvideoblog"], "summary": "Videos with no post yet, drafts not marked published.",
                "feed_days": 60, "draft_days": 14}
    pb = {"business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
          "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": ["Casey"]},
          "stages": {inbound_blog.STAGE: st_block}}
    from .selftest_autopilot import EMPLOYEES
    try:
        pol, why = policy.parse(pb, EMPLOYEES), ""
    except policy.PolicyError as exc:
        pol, why = None, str(exc)
    check(pol is not None and inbound_blog.STAGE in pol.stages,
          "the handed-over block loads with no problems%s" % ((" (%s)" % why[:200]) if why else ""))
    if pol is None:
        return
    st = pol.stages[inbound_blog.STAGE]
    check(inbound_blog.block_problems(st) == [], "a good block has nothing wrong")
    badst = policy.Stage(id="x", kind="blogwatch", owner="content", mode="plan", summary="", schedule=[], presets=[],
                         params={"feed_day": 60, "draft_days": 400})
    msgs = " | ".join(inbound_blog.block_problems(badst))
    check("did you mean feed_days" in msgs and "draft_days must be" in msgs, "a near-miss and an out-of-range setting are refused")
    check(scheduler.parse("Mon 09:10").days == frozenset({0}), "the watch fires Mondays")
    check(channels.department("blogwatch", inbound_blog.STAGE, st) == "marketing", "the watch reports to marketing")
    inbound_blog.PROFILE = real
    inbound_blog.FEED = lambda url: FEED_XML
    videoblog.save_draft({"slug": "selling-a-rental-with-tenants", "h1": "Selling a rental with tenants",
                          "topics": ["tenants"], "avatar": "landlord", "keyword": "sell house with tenants maryville",
                          "url": "https://www.example.com/blog/selling-a-rental-with-tenants/"})
    old = videoblog._load()
    for rec_ in old["posts"].values():
        if rec_.get("status") != "published":
            rec_["created"] = (NOW - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    videoblog._save(old)
    out = sweep.run(inbound_blog.STAGE, crm=object(), now=NOW, pol=pol, sources={}, scorer=object())
    check(out.head.startswith("Blog watch: 1 video with no post yet") and any("ZyXwVuTsRq9" in ln for ln in out.lines),
          "a video from the last 60 days with no post is named, with the link to ask for it")
    check(not any("OldOldOld01" in ln for ln in out.lines) and not any("AbCdEfGhIj0" in ln for ln in out.lines),
          "a video with a post, and one older than 60 days, are not")
    check(any("not marked published" in ln for ln in out.lines), "a draft not marked published after 14 days is named")
    check(not out.live and out.writes == 0, "the watch writes nothing")
    inbound_blog.FEED = lambda url: FEED_XML.replace("ZyXwVuTsRq9", "AbCdEfGhIj0")
    old = videoblog._load()
    for rec_ in old["posts"].values():
        rec_["status"], rec_["url"] = "published", rec_.get("url") or "https://www.example.com/blog/%s/" % rec_["slug"]
    videoblog._save(old)
    quiet = sweep.run(inbound_blog.STAGE, crm=object(), now=NOW, pol=pol, sources={}, scorer=object())
    check(not quiet.head and not quiet.lines and not quiet.problems, "a week with nothing due is quiet")
    nochan = copy.deepcopy(real)
    nochan["content"] = {}
    inbound_blog.PROFILE = nochan
    miss = sweep.run(inbound_blog.STAGE, crm=object(), now=NOW, pol=pol, sources={}, scorer=object())
    check(miss.problems and "youtube_channel_id" in miss.problems[0] and
          channels.classify(miss.problems[0], "blogwatch") == "setup", "no channel id is a setting to make, on the setup list")
    inbound_blog.PROFILE = real
    inbound_blog.FEED = lambda url: (_ for _ in ()).throw(OSError("network down"))
    broke = sweep.run(inbound_blog.STAGE, crm=object(), now=NOW, pol=pol, sources={}, scorer=object())
    check(broke.problems and "could not be read" in broke.problems[0] and
          channels.classify(broke.problems[0], "blogwatch") == "breakage", "a feed that cannot be read is breakage, said once")
    check(len(inbound_blog.parse_feed(FEED_XML)) == 3, "the Atom feed parses with the standard library")

    # ---- the SEO plan
    r = seo_plan.run(_task(11, "seo_plan", agent="seo"))
    check(r["ok"] and len(r["clusters"]) == 8 and r["gap_count"] > 0, "seven avatar clusters and the general one, with gaps")
    check(all((Path(r["run_dir"]) / "files" / n).is_file() for n in r["files"]), "the plan writes markdown, CSV and JSON")
    out = seo_plan.render(_task(11, "x"), r)
    check("Inherited house:" in out and "Week of" in out and "Files:" in out, "the answer lists the clusters and the next weeks")

    # ---- the calendar's blog step, and the link push when the link builder is installed
    ic.LINK_ASSETS = []
    r = content_calendar.run(_task(12, "content_calendar"))
    check(r["ok"] and all("video_blog" in ln for ln in r["lines"][1::2][:4]), "every week's video gets its post the same week")
    ic.LINK_ASSETS = [{"url": live_url, "title": "Selling a house through probate", "kind": "guide",
                       "published": "2026-12-02"}]
    r = content_calendar.run(_task(13, "content_calendar", details="plan 6 weeks"))
    check(any("Link push for Selling a house through probate (link_outreach)" in ln for ln in r["lines"]),
          "with the link builder's assets, the month gets one link push")
    ic.LINK_ASSETS = None
    cal = content.calendar(real, weeks=2)
    check(all(w["blog"]["workflow"] == "video_blog" for w in cal["weeks"]), "the calendar itself carries the blog step")
