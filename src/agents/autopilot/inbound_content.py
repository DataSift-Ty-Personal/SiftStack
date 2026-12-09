"""Remy's content week (stage kind `contentplan`), plus the pieces Remy's six workflows share.

The stage, every Friday: next week's plan from inbound/content.calendar. One local YouTube video, chosen from
Search Console's page-two and local queries when the inbound Google sign-in and the property exist, else from
the seller topic bank; the Shorts it should yield; one page update; and the week's Business Profile post
topic, saved to the inbound history as drafts of kind "post_topic" for Scout's post stage to pick up. It
writes nothing to any account and posts nothing outward: the post topics are notes on the install's own disk,
and every post Scout makes from them still waits for a person's release. A plan for a week is made once; a
second run that week reports the same plan and saves nothing twice (set `refresh: true` to plan it again).

The shared pieces (the workflows import them so the selftest stands one fake in for all of them):
  profile_now, profile_problem   the install's business profile, and what is missing from it
  search_rows                    Search Console rows (query and page) for the plan, read only
  caption_for                    a caption or transcript file posted in the thread, or a YouTube link's
                                 captions through yt-dlp when it is installed (it is not in the brain image)
  draft_prose, draft_names       a model's draft held to the copy rules, grounded in its source, with the
                                 template standing when it fails; its cost booked to the task and the
                                 inbound team's own day cap
  find_record, story_consent     the closed deal's record, and the seller's written permission for a story
  site_pages, earlier_drafts     the pages a new page draft is held against (the doorway check)
"""
from __future__ import annotations

import difflib
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

KNOWN = {"weeks", "gsc_days", "rotate_weeks", "posts_per_week", "shorts_per_video", "refresh"}
CAPTION_EXT = {".vtt", ".srt", ".sbv", ".txt"}
YOUTUBE = re.compile(r"https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?[^\s<>|]*?v=|shorts/|live/|embed/)|youtu\.be/)"
                     r"([A-Za-z0-9_-]{6,})[^\s<>|]*", re.I)
STUDIO_HELP = ("yt-dlp is not installed here, so a YouTube link cannot be read on this machine. For your own video, "
               "open YouTube Studio, choose Subtitles, click the video, then on the English row open the three-dot "
               "menu and choose Download (.srt or .vtt), and post that file in this thread. For any other video, open "
               "it on YouTube, click Show transcript under the description, copy the lines with their times into a "
               "text file, and post that.")
STORY_FIELD = re.compile(r"(story|testimonial|case study).{0,20}(permission|consent|release)|(permission|consent) to share",
                         re.I)
NO_WORDS = {"", "no", "false", "0", "none", "n", "pending", "not yet"}

# Stand-ins the selftest sets, so no test reaches Google, YouTube, Slack, a website or DataSift.
PROFILE = None      # a profile dict, or a callable returning one; None reads inbound.profile.load()
GOOGLE = None       # a googleapi.Google-shaped client: ready(), missing(), request()
ROWS = None         # (profile, days) -> Search Console rows; replaces the Google read entirely
FILES = None        # (channel, thread) -> file briefs shaped like attachments.on_thread
FETCH = None        # (file brief) -> the file's bytes
YTDLP = None        # (url, folder) -> (caption text, why not)
SITE = None         # (profile) -> {url: visible text} of the site's own location pages
FIND = None         # (address) -> (record, why not)
CRM = None          # the budgeted DataSift client (agents.autopilot.crm.CRM): custom fields
TODAY = None        # a fixed business-local date for the workflows (the stage reads its own ctx.now)


# ---------------------------------------------------------------------- the profile
def profile_now() -> dict:
    from inbound import profile
    if PROFILE is not None:
        return PROFILE() if callable(PROFILE) else PROFILE
    return profile.load()


def profile_problem(p: dict, allow_example: bool = True) -> str:
    """Why nothing can be planned for this install ('' when the profile will do). The invented example runs on
    paper in a workflow (a demo), never in the stage, whose post topics go on to Scout's post stage."""
    from inbound import profile
    if not (p.get("business") or {}).get("name"):
        return ("the inbound business profile does not exist yet (copy team/inbound_profile.example.json to "
                "config/inbound_profile.json, or set INBOUND_PROFILE_JSON on the box)")
    if not (profile.places(p)):
        return "the inbound business profile's service area does not exist yet (service_area.counties or cities)"
    if profile.is_example(p) and not allow_example:
        return "the inbound business profile is still the invented example; a real one does not exist yet"
    return ""


def doctor_lines(p: dict, keys: tuple = ()) -> list[str]:
    from inbound import profile
    out = []
    for piece, blocks in profile.doctor(p):
        if not keys or piece in keys:
            out.append("%s (%s)" % (piece, blocks))
    return out


def business_today() -> date:
    if TODAY is not None:
        return TODAY
    tz = os.environ.get("AGENTS_BUSINESS_TZ") or "America/New_York"
    try:
        return datetime.now(ZoneInfo(tz)).date()
    except Exception:  # noqa: BLE001  (a zone the box does not know)
        return datetime.now(timezone.utc).date()


# ---------------------------------------------------------------------- Search Console
def search_rows(p: dict, days: int = 28) -> tuple[list | None, str, bool]:
    """(rows, note, failed). Rows carry query, page, clicks, impressions, ctr, position. None when Search Console
    is not connected (the note says what to set) or the read failed (failed is True, the note says why)."""
    if ROWS is not None:
        try:
            return list(ROWS(p, days) or []), "", False
        except Exception as exc:  # noqa: BLE001
            return None, "could not read Search Console for the content plan (%s)" % str(exc)[:160], True
    from inbound import googleapi, gsc
    site = gsc.site_of(p)
    google = GOOGLE if GOOGLE is not None else googleapi.Google()
    if not google.ready():
        return None, ("Search Console is not connected for the inbound team (%s; run "
                      "deploy/inbound_google_connect.py), so the plan comes from the seller topic bank" %
                      ", ".join(google.missing())), False
    if not site:
        return None, ("there is no Search Console property set (INBOUND_GSC_SITE or business.gsc_site in the profile), "
                      "so the plan comes from the seller topic bank"), False
    start, end = gsc.window(max(7, min(int(days or 28), 90)))
    try:
        rows = gsc.query(google, site, start, end, dimensions=("query", "page"), row_limit=5000)
    except Exception as exc:  # noqa: BLE001  (an HTTP refusal or a lapsed sign-in is said, never guessed past)
        return None, "could not read Search Console for the content plan (%s)" % str(exc)[:160], True
    return rows, "Search Console: %d query and page rows from %s to %s" % (len(rows), start, end), False


# ---------------------------------------------------------------------- captions and transcripts
def youtube_url(text: str) -> str:
    m = YOUTUBE.search(str(text or "").replace("&amp;", "&"))
    return m.group(0).rstrip(".,;:!?)>") if m else ""


def youtube_captions(url: str, folder: Path) -> tuple[str, str]:
    """(caption text, '') or ('', why not): English captions (the uploader's, else YouTube's automatic ones) read
    with yt-dlp when it imports here; the video itself is never downloaded."""
    if YTDLP is not None:
        return YTDLP(url, folder)
    try:
        import yt_dlp  # noqa: PLC0415  (optional: not in the brain image)
    except ImportError:
        return "", STUDIO_HELP
    folder.mkdir(parents=True, exist_ok=True)
    opts = {"skip_download": True, "writesubtitles": True, "writeautomaticsub": True,
            "subtitleslangs": ["en", "en-US", "en-orig"], "subtitlesformat": "vtt/srt/best",
            "outtmpl": str(folder / "captions.%(ext)s"), "quiet": True, "no_warnings": True, "noplaylist": True,
            "socket_timeout": 30}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as exc:  # noqa: BLE001
        return "", "yt-dlp could not read that video's captions (%s). %s" % (type(exc).__name__, STUDIO_HELP)
    found = sorted(folder.glob("captions*.vtt")) + sorted(folder.glob("captions*.srt"))
    if not found:
        return "", "that video has no English captions yet. " + STUDIO_HELP
    return found[0].read_text(encoding="utf-8", errors="replace"), ""


def _download(f: dict) -> tuple[bytes, str]:
    if FETCH is not None:
        try:
            return FETCH(f), ""
        except Exception as exc:  # noqa: BLE001
            return b"", "it could not be saved (%s)" % type(exc).__name__
    from .. import attachments, config, slack_app
    if not slack_app.can_read_files():
        return b"", attachments.SCOPE_HELP
    if f.get("needs_info"):
        full = slack_app.file_info(f.get("id") or "")
        if full:
            f = attachments.brief(full, f.get("user", ""), f.get("ts", ""))
    url = f.get("url") or ""
    if not url:
        return b"", "Slack gave no link to it"
    try:
        r = slack_app.fetch(url)
    except Exception as exc:  # noqa: BLE001
        return b"", "Slack could not be reached (%s)" % type(exc).__name__
    if getattr(r, "status_code", 200) != 200:
        return b"", "Slack answered %s" % getattr(r, "status_code", "?")
    if "text/html" in str((getattr(r, "headers", None) or {}).get("content-type") or "").lower():
        slack_app.forget_scopes()
        return b"", attachments.SCOPE_HELP
    data = getattr(r, "content", b"") or b""
    if len(data) > config.MAX_FILE_MB * 1024 * 1024:
        return b"", "it is larger than %d MB" % int(config.MAX_FILE_MB)
    if not data:
        return b"", "Slack sent an empty file"
    return data, ""


def _thread_files(task: dict) -> list[dict]:
    from .. import attachments
    channel, thread = task.get("slack_channel") or "", task.get("slack_thread") or ""
    briefs = (FILES or attachments.on_thread)(channel, thread) or []
    out = []
    for f in briefs:
        ext = Path(str(f.get("name") or "")).suffix.lower()
        if ext in CAPTION_EXT or (f.get("kind") == "text" and ext not in (".csv", ".json", ".kml", ".geojson")):
            out.append(f)
    return out


def caption_for(task: dict, video: str, details: str = "") -> dict:
    """The words of the video the ask names: {"text", "name", "source" (file, youtube, pasted), "why"}. A YouTube
    link is read through yt-dlp when it is here; a file posted in the thread is matched by name, else the newest
    caption or text file on the thread is used and said; a transcript pasted into the ask is the last resort."""
    from .. import config
    video = str(video or "").strip()
    url = youtube_url(video) or (youtube_url(details) if not video else "")
    if url:
        folder = config.RUNS_DIR / "youtube-captions" / ("task-%d" % int(task.get("id") or 0))
        text, why = youtube_captions(url, folder)
        return {"text": text, "name": url, "source": "youtube", "why": why}
    try:
        files = _thread_files(task)
    except Exception as exc:  # noqa: BLE001
        return {"text": "", "name": "", "source": "", "why": "the files on this thread could not be listed (%s)" %
                type(exc).__name__}
    pick, said = None, ""
    want = video.lower().strip("<> ")
    named_file = bool(re.search(r"\.(vtt|srt|sbv|txt)\b", want))
    if want and files:
        pick = next((f for f in files if want in (str(f.get("name") or "").lower(),
                                                  Path(str(f.get("name") or "")).stem.lower())), None) or \
            next((f for f in files if want and want in str(f.get("name") or "").lower()), None)
        if pick is None and named_file and "-->" not in details:
            return {"text": "", "name": video, "source": "", "why": "no caption or transcript file named %s is on this "
                                                                    "thread" % video}
    if pick is None and files:
        # The ask described the file instead of naming it ("the captions I posted"): the newest one is read, and said.
        pick = files[-1]
        if len(files) > 1 or want:
            said = "used %s, the newest of %d caption file%s on the thread" % (
                pick.get("name"), len(files), "" if len(files) == 1 else "s")
    if pick is not None:
        data, why = _download(pick)
        if why:
            return {"text": "", "name": pick.get("name") or "", "source": "file", "why": why}
        return {"text": data.decode("utf-8-sig", errors="replace"), "name": str(pick.get("name") or "file"),
                "source": "file", "why": "", "note": said}
    if "-->" in details or re.search(r"(?m)^\s*\d{1,2}:\d{2}\s*$", details or ""):
        return {"text": details, "name": "the transcript pasted in the ask", "source": "pasted", "why": ""}
    return {"text": "", "name": "", "source": "", "why": ("there is no caption or transcript file on this thread; post "
                                                          "the video's VTT or SRT here (or paste a YouTube link) and "
                                                          "ask again")}


# ---------------------------------------------------------------------- drafting, held to the rules
def draft_prose(task_id: int, *, system: str, user: str, channel: str, fallback: str, ground: str = "",
                facts: dict | None = None, extra: dict | None = None, what: str = "draft") -> dict:
    """{"text", "source" (model or template), "why", "usd"}. A model draft passes compliance for its channel inside
    inbound/drafts.py; here it must also state no number its source does not say. Anything else, and drafting
    that is off or out of budget, leaves the template standing."""
    from inbound import content, drafts, spendcap
    from .. import store
    if not drafts.enabled():
        return {"text": fallback, "source": "template", "why": "drafting is off or there is no model key", "usd": 0.0}
    if spendcap.usd_left() <= 0.0:
        return {"text": fallback, "source": "template", "why": "the inbound team's spend for today is used "
                                                              "(INBOUND_DAILY_USD)", "usd": 0.0}
    d = drafts.draft(system, user, channel, facts=facts, extra=extra, fallback=fallback)
    usd = float(d.get("usd") or 0.0)
    if usd:
        spendcap.book(usd)
        if task_id:
            store.add_spend(int(task_id), usd, "inbound content: %s" % what)
    text = d.get("text") or fallback
    if d.get("source") != "model":
        return {"text": fallback, "source": "template", "why": d.get("why") or "", "usd": usd}
    extra_nums = content.ungrounded_numbers(text, ground) if ground else []
    if extra_nums:
        return {"text": fallback, "source": "template", "usd": usd,
                "why": "the draft stated numbers its source does not say (%s)" % ", ".join(extra_nums[:3])}
    return {"text": text, "source": "model", "why": "", "usd": usd}


def draft_names(task_id: int, segments: list[str], place: str) -> tuple[list[str] | None, float]:
    """Chapter names a model drafts from what is said in each part (inbound/content.py checks each one before it
    is used, and keeps the first words of the part for any that fail)."""
    from inbound import drafts, spendcap
    from .. import store
    if not segments or not drafts.enabled() or spendcap.usd_left() <= 0.0:
        return None, 0.0
    user = ("Name each part of a video for YouTube chapters, in sentence case, 2 to 6 words each, plain words a "
            "homeowner in %s would use. Return a JSON list of strings, one per part, in order.\n\n%s" % (
                place, "\n\n".join("Part %d: %s" % (i + 1, s[:900]) for i, s in enumerate(segments))))
    data, usd = drafts.draft_json("You name video chapters for a local home buyer's YouTube channel.", user,
                                  max_tokens=600)
    if usd:
        spendcap.book(usd)
        if task_id:
            store.add_spend(int(task_id), usd, "inbound content: chapter names")
    if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
        return None, usd
    return [str(x) for x in data], usd


# ---------------------------------------------------------------------- a closed deal and its permission
def find_record(address: str) -> tuple[dict | None, str]:
    if FIND is not None:
        return FIND(address)
    from ..tools import find_record as finder
    return finder(address)


def _titles(items) -> list[str]:
    out = []
    for x in items or []:
        out.append(str(x.get("title") or x.get("name") or "") if isinstance(x, dict) else str(x or ""))
    return [x for x in out if x]


def story_consent(record: dict, details: str = "") -> dict:
    """{"ok", "source", "where"}: the seller's written permission for a story, from the record (the tag named by
    INBOUND_STORY_CONSENT_TAG, default Story Permission, or a custom field such as Story Permission with a yes or
    a date), else a person saying in the ask that it is on file in writing. A sentence that negates it never
    counts, and the answer always says where the permission came from."""
    from inbound import content
    tag = (os.environ.get("INBOUND_STORY_CONSENT_TAG") or "Story Permission").strip()
    tags = [t.lower() for t in _titles((record or {}).get("tags"))]
    if tag and tag.lower() in tags:
        return {"ok": True, "source": "the %s tag on the record" % tag, "where": "record"}
    try:
        crm = CRM
        if crm is None and (record or {}).get("uuid"):
            from .crm import CRM as Client
            crm = Client()
        fields = crm.custom_fields(record["uuid"]) if crm is not None and (record or {}).get("uuid") else {}
    except Exception:  # noqa: BLE001  (a failed field read is not permission; the ask can still carry it)
        fields = {}
    for label, value in (fields or {}).items():
        if STORY_FIELD.search(str(label)) and str(value).strip().lower() not in NO_WORDS:
            return {"ok": True, "source": "the %s field on the record (%s)" % (label, str(value)[:40]), "where": "record"}
    said = content.attested(details)
    if said:
        return {"ok": True, "source": "the ask: \"%s\"" % said[:160], "where": "ask"}
    return {"ok": False, "source": "", "where": ""}


def story_details(details: str) -> tuple[int | None, str]:
    """(days from first call to closing, the seller's own words) from what the person wrote in the ask."""
    d = str(details or "")
    days = None
    m = re.search(r"\b(\d{1,3})\s*days?\b", d, re.I)
    if m:
        days = int(m.group(1))
    else:
        m = re.search(r"\b(\d{1,2})\s*weeks?\b", d, re.I)
        if m:
            days = int(m.group(1)) * 7
    quote = ""
    for rx in (r'"([^"]{8,400})"', "%s([^%s]{8,400})%s" % (chr(0x201C), chr(0x201D), chr(0x201D))):
        m = re.search(rx, d)
        if m:
            quote = m.group(1).strip()
            break
    return days, quote


# ---------------------------------------------------------------------- pages a new page is held against
def site_pages(p: dict) -> tuple[dict, str]:
    """({url: visible text}, note): the business site's own pages that name a place in the service area, read
    from its sitemap, robots.txt obeyed, at most INBOUND_PAGE_DRAFT_CRAWL pages (default 15; 0 turns it off).
    Read only: a few GETs to the business's own public site."""
    if SITE is not None:
        try:
            return dict(SITE(p) or {}), ""
        except Exception as exc:  # noqa: BLE001
            return {}, "the site's pages could not be read (%s)" % type(exc).__name__
    site = str((p.get("business") or {}).get("site") or "").strip()
    try:
        limit = int(float(os.environ.get("INBOUND_PAGE_DRAFT_CRAWL") or 15))
    except ValueError:
        limit = 15
    if not site:
        return {}, "no business.site in the profile, so the draft was held only against earlier drafts"
    if limit <= 0:
        return {}, "the site check is off (INBOUND_PAGE_DRAFT_CRAWL=0)"
    import time
    import urllib.robotparser
    from urllib.parse import urlparse
    import requests
    from inbound import profile as prof
    from inbound import siteaudit
    root = urlparse(site if "://" in site else "https://" + site)
    base = "%s://%s" % (root.scheme, root.netloc)
    http = requests.Session()
    http.headers.update({"User-Agent": siteaudit.UA})
    robots = urllib.robotparser.RobotFileParser()
    try:
        r = http.get(base + "/robots.txt", timeout=20)
        robots_text = r.text if r.status_code == 200 and "html" not in r.headers.get("content-type", "") else ""
        robots.parse(robots_text.splitlines())
        # The sitemap robots.txt names first, then the usual names, an index followed into its sitemaps (live
        # 2026-12-08: a site whose sitemap is /sitemap-index.xml read as having no pages at all).
        urls, _where = siteaudit.sitemap_pages(http, base, robots_text, timeout=20)
    except requests.RequestException as exc:
        return {}, "the site could not be reached (%s), so the draft was held only against earlier drafts" % type(exc).__name__
    places = [x.lower() for x in prof.places(p)]
    # The place is looked for in the page's path only: a domain that names the city would match every page.
    want = [u for u in urls if not u.lower().endswith(".xml") and
            any(re.search(r"\b%s\b" % re.escape(pl), re.sub(r"[-_/]+", " ", urlparse(u).path.lower())) for pl in places)]
    out = {}
    for u in want[:limit]:
        if not robots.can_fetch(siteaudit.UA, u):
            continue
        try:
            r = http.get(u, timeout=20)
        except requests.RequestException:
            continue
        if r.status_code == 200 and "html" in r.headers.get("content-type", ""):
            out[u] = siteaudit.parse(r.text).text
        time.sleep(0.6)
    return out, ("read %d of the site's place pages" % len(out)) if urls else "the site has no sitemap to read pages from"


def earlier_drafts(topic_id: str = "", place: str = "") -> dict:
    """{label: text} of the page drafts made before, except an earlier draft of this same page (same topic, same
    place), which a new draft replaces rather than competes with."""
    from inbound import history
    out = {}
    for d in history.drafts("page_draft", status="draft", limit=60):
        b = d.get("body") or {}
        if topic_id and b.get("topic_id") == topic_id and str(b.get("place") or "").lower() == place.lower():
            continue
        if b.get("text"):
            out["an earlier draft (#%d, %s)" % (int(d["id"]), str(b.get("topic") or d.get("subject") or ""))] = b["text"]
    return out


# ---------------------------------------------------------------------- the weekly stage
LINK_ASSETS = None  # tests: a list of published posts (or a callable returning one); None reads the record
KEYWORD_MAP = None  # tests: keyword map rows (or a callable returning them); None reads the saved map (fanout)
CONTENT_GAPS = None  # tests: content gap questions (or a callable); None reads the saved "content_gap" drafts


def keyword_map_rows() -> list[dict]:
    """The saved keyword map's rows (inbound/fanout.load_map), [] when no map was built or fanout is not here."""
    if KEYWORD_MAP is not None:
        return list(KEYWORD_MAP() if callable(KEYWORD_MAP) else KEYWORD_MAP)
    try:
        from inbound import fanout
        return fanout.load_map()
    except Exception:  # noqa: BLE001  (no map: the plan is what it was before)
        return []


def content_gap_rows() -> list[dict]:
    """The questions AI answers leave the business out of (inbound/fanout.content_gaps), [] when none."""
    if CONTENT_GAPS is not None:
        return list(CONTENT_GAPS() if callable(CONTENT_GAPS) else CONTENT_GAPS)
    try:
        from inbound import fanout
        return fanout.content_gaps()
    except Exception:  # noqa: BLE001
        return []


def link_assets() -> list[dict] | None:
    """The business's published posts when the link builder (inbound/linkoutreach.py) is installed, else None, so
    the calendar's monthly link push only appears where link_outreach can run it. Read lazily: the content side
    never imports the link builder."""
    if LINK_ASSETS is not None:
        return LINK_ASSETS() if callable(LINK_ASSETS) else list(LINK_ASSETS)
    import importlib.util
    try:
        if importlib.util.find_spec("inbound.linkoutreach") is None:
            return None
        from inbound import videoblog
        return videoblog.assets()
    except Exception:  # noqa: BLE001  (no link builder, or no record yet: no push)
        return None


def planned_week(start: date) -> dict | None:
    """The plan the weekly stage already made for the week starting `start` (its first week), or None."""
    from inbound import history
    try:
        cal = json.loads(history.kv_get("content:plan:%s" % start.isoformat()) or "null")
    except ValueError:
        return None
    return cal["weeks"][0] if isinstance(cal, dict) and cal.get("weeks") else None


def recent_topics(start: date, weeks: int = 6) -> list[str]:
    from inbound import history
    return _recent(history, "content:recent_topics", weeks, start)


def _recent(history, key: str, weeks: int, start: date) -> list[str]:
    try:
        rows = json.loads(history.kv_get(key) or "[]")
    except ValueError:
        rows = []
    floor = (start - timedelta(days=7 * max(0, weeks))).isoformat()
    return [r["id"] for r in rows if isinstance(r, dict) and floor <= str(r.get("week") or "") < start.isoformat()]


def _remember(history, key: str, ids: list[str], start: date) -> None:
    try:
        rows = json.loads(history.kv_get(key) or "[]")
    except ValueError:
        rows = []
    keep_from = (start - timedelta(days=7 * 26)).isoformat()
    rows = [r for r in rows if isinstance(r, dict) and str(r.get("week") or "") >= keep_from]
    rows += [{"id": i, "week": start.isoformat()} for i in ids]
    history.kv_set(key, json.dumps(rows))


def run_contentplan(ctx) -> None:
    from inbound import content, history
    from .. import config, slack
    st = ctx.stage
    p = profile_now()
    why = profile_problem(p, allow_example=False)
    if why:
        ctx.out.problem(why)
        return
    try:
        tz = ZoneInfo(getattr(ctx.policy, "tz", "") or "America/New_York")
    except Exception:  # noqa: BLE001
        tz = ZoneInfo("America/New_York")
    start = content.next_monday(ctx.now.astimezone(tz).date())
    weeks = max(1, min(int(st.get("weeks", 1)), 4))
    key = "content:plan:%s" % start.isoformat()
    cal, reused, note, old = None, False, "", None
    raw = history.kv_get(key)
    if raw:
        try:
            old = json.loads(raw)
        except ValueError:
            old = None
    if old is not None and not st.get("refresh"):
        cal, reused = old, True
    if cal is None:
        # A week planned again on purpose (refresh) retires that week's earlier post topics first, so Scout's
        # post stage never finds the same week's posts twice.
        for did in (old or {}).get("post_drafts") or []:
            history.set_draft(int(did), "replaced")
        rows, note, failed = search_rows(p, int(st.get("gsc_days", 28)))
        if failed:
            ctx.out.problem(note)
        rotate = int(st.get("rotate_weeks", 6))
        cal = content.calendar(p, weeks=weeks, gsc_rows=rows, start=start,
                               exclude=_recent(history, "content:recent_topics", rotate, start),
                               exclude_posts=_recent(history, "content:recent_posts", rotate, start),
                               posts_per_week=int(st.get("posts_per_week", 1)),
                               shorts_per_video=int(st.get("shorts_per_video", 3)), link_assets=link_assets(),
                               keyword_map=keyword_map_rows(), content_gaps=content_gap_rows())
        cal["search_note"] = note
        saved = []
        for w in cal["weeks"]:
            for post in w["gbp_posts"]:
                body = {"week": w["starts"], "topic": post["topic"], "angle": post["angle"], "cta": post["cta"],
                        "post_id": post["id"], "place": w["video"]["place"], "pairs_with": w["video"]["title"],
                        "stage": st.id, "source": "content_plan", "checks": post["checks"],
                        # the week's own post is the blog post made from its video, handed over on publish
                        # (a post_ready draft); this topic is the backup for a week whose post is not up in time
                        "backup": bool(w.get("gbp_from_post"))}
                saved.append(history.add_draft("post_topic", post["topic"], body))
        cal["post_drafts"] = saved
        history.kv_set(key, json.dumps(cal))
        _remember(history, "content:recent_topics", [w["video"]["topic"] for w in cal["weeks"]], start)
        _remember(history, "content:recent_posts", [x["id"] for w in cal["weeks"] for x in w["gbp_posts"]], start)
    note = cal.get("search_note") or note
    run_dir = config.RUNS_DIR / ("content-week-%s" % start.isoformat())
    files = run_dir / "files"
    files.mkdir(parents=True, exist_ok=True)
    md = "content_week_%s.md" % start.isoformat()
    (files / md).write_text(content.calendar_markdown(cal, (p.get("business") or {}).get("name") or ""), encoding="utf-8")
    (files / ("content_week_%s.json" % start.isoformat())).write_text(json.dumps(cal, indent=1), encoding="utf-8")
    ctx.out.run_dir = str(run_dir)
    w0 = cal["weeks"][0]
    shorts = sum(len(w["shorts"]) for w in cal["weeks"])
    posts = sum(len(w["gbp_posts"]) for w in cal["weeks"])
    ctx.out.found = len(cal["weeks"]) * 2 + shorts + posts
    ctx.out.acted = 0 if reused else len(cal.get("post_drafts") or [])
    span = "week of %s" % w0["starts_text"] if len(cal["weeks"]) == 1 else "%d weeks from %s" % (len(cal["weeks"]), w0["starts_text"])
    ctx.out.head = "Next content (%s): %d video%s, %d Shorts, %d Business Profile post topics and %d page update%s." % (
        span, len(cal["weeks"]), "" if len(cal["weeks"]) == 1 else "s", shorts, posts, len(cal["weeks"]),
        "" if len(cal["weeks"]) == 1 else "s")
    for w in cal["weeks"]:
        v = w["video"]
        ctx.out.line("Video: %s (%s)." % (v["title"], v["why"]))
        if w["shorts"]:
            ctx.out.line("Shorts: %s." % "; ".join(s["hook"] for s in w["shorts"]))
        if w["gbp_posts"] and w.get("gbp_from_post"):
            ctx.out.line("Business Profile post: the week's blog post once it is published (handed over then); "
                         "backup saved for Scout's post stage: %s." % "; ".join(x["topic"] for x in w["gbp_posts"]))
        elif w["gbp_posts"]:
            ctx.out.line("Business Profile posts, saved for Scout's post stage: %s." % "; ".join(
                x["topic"] for x in w["gbp_posts"]))
        pu = w["page_update"]
        ctx.out.line("Page: %s." % ({"update": "update %s (%s)" % (pu.get("page"), pu.get("why")),
                                     "merge": pu.get("why"), "draft": "draft '%s' with page_draft" % pu.get("topic")}
                                    .get(pu.get("action"), pu.get("why") or "")))
        if w.get("blog"):
            ctx.out.line("Blog post: the same week as the video, with video_blog once the captions are up.")
        if w.get("link_push"):
            ctx.out.line("Link push for %s (link_outreach)." % w["link_push"]["asset"])
    if note and not cal.get("search", {}).get("rows"):
        ctx.out.line("%s." % (note[:1].upper() + note[1:]).rstrip("."))
    if reused:
        ctx.out.line("Already planned for this week; the same plan, and nothing was saved twice.")
    url = slack.file_url(ctx.task_id, md) if ctx.task_id else ""
    if url:
        ctx.out.line("The plan: %s" % url)


def block_problems(st) -> list[str]:
    """What is wrong with a contentplan block, in the playbook checker's words: a near-miss of a setting is refused
    instead of read as a default, and each setting must be in range."""
    sid = getattr(st, "id", "") or "this stage"
    out: list[str] = []

    def say(text: str) -> None:
        out.append("stage %s: %s" % (sid, text))

    params = getattr(st, "params", None) or {}
    for k in params:
        if k in KNOWN:
            continue
        near = difflib.get_close_matches(str(k), sorted(KNOWN), n=1, cutoff=0.8)
        if near:
            say("%r is not a setting; did you mean %s?" % (k, near[0]))

    def whole(name: str, lo: int, hi: int) -> None:
        v = params.get(name)
        if v is None:
            return
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            say("%s must be a whole number from %d to %d" % (name, lo, hi))

    whole("weeks", 1, 4)
    whole("gsc_days", 7, 90)
    whole("rotate_weeks", 0, 26)
    whole("posts_per_week", 0, 7)
    whole("shorts_per_video", 0, 6)
    if "refresh" in params and not isinstance(params.get("refresh"), bool):
        say("refresh must be true or false")
    return out
