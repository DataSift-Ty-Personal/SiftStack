"""Remy's weekly blog watch (stage kind blogwatch) and the WordPress draft release (batch kind blog_draft).

The watch reads the channel's public feed (https://www.youtube.com/feeds/videos.xml?channel_id=..., no key, the
Atom XML parsed with the standard library; it never calls YouTube's API) and names two things: videos from the
last 60 days that have no blog post yet, and drafts that were not marked published 14 days after they were made
(a draft that is up on the site needs its live link told to Remy, so the link builder can offer it). A week with
nothing due posts nothing. It writes nothing anywhere.

The release turns a staged blog_draft batch into WordPress DRAFTS, never a published or scheduled post: one POST to
<site>/wp-json/wp/v2/posts with status "draft", the title, slug, content (the post's HTML) and excerpt, signed with
the site's application password (Basic auth), then one GET that reads the draft back and records its id. Only a
live box and a named person release it (agents/release.py checks the box; this file checks again). Without the
three settings (INBOUND_WP_URL, INBOUND_WP_USER, INBOUND_WP_APP_PASSWORD) nothing stages: the files are the
deliverable and a person pastes them.
"""
from __future__ import annotations

import base64
import difflib
import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

KIND = "blog_draft"
STAGE = "inbound_blog_watch"
KNOWN = {"feed_days", "draft_days"}
FEED_URL = "https://www.youtube.com/feeds/videos.xml?channel_id=%s"
ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"
AGENT = "Mozilla/5.0 (compatible; SiftStack blog watch)"
MAX_FEED_BYTES = 2_000_000

FEED = None         # tests: (url) -> the feed's XML text
HTTP = None         # tests: (method, url, headers, body bytes or None) -> (status, parsed JSON or None)
PROFILE = None      # tests: a profile dict (else inbound_content.profile_now())
DATA_DIR = None     # tests: the videoblog record's folder


# ---------------------------------------------------------------------- the profile and the settings
def _profile() -> dict:
    if PROFILE is not None:
        return PROFILE
    from . import inbound_content as ic
    return ic.profile_now()


def wp_settings() -> dict:
    """The WordPress connection from the environment: {"url", "user", "password", "ready", "why"}."""
    url = (os.environ.get("INBOUND_WP_URL") or "").strip().rstrip("/")
    user = (os.environ.get("INBOUND_WP_USER") or "").strip()
    pw = (os.environ.get("INBOUND_WP_APP_PASSWORD") or "").strip()
    why = ""
    if not (url and user and pw):
        missing = [n for n, v in (("INBOUND_WP_URL", url), ("INBOUND_WP_USER", user), ("INBOUND_WP_APP_PASSWORD", pw))
                   if not v]
        why = "WordPress is not connected (%s not set)" % ", ".join(missing)
    else:
        host = urllib.parse.urlparse(url).hostname or ""
        if not url.startswith("https://") and host not in ("localhost", "127.0.0.1"):
            why = "INBOUND_WP_URL must start with https:// (an application password never travels in the clear)"
    return {"url": url, "user": user, "password": pw, "ready": not why, "why": why}


# ---------------------------------------------------------------------- the feed
def parse_feed(xml_text: str) -> list[dict]:
    """The channel feed's videos: [{"video_id", "title", "published" (YYYY-MM-DD), "link"}], newest first."""
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall(ATOM + "entry"):
        vid = (e.findtext(YT + "videoId") or "").strip()
        if not vid:
            raw = (e.findtext(ATOM + "id") or "").strip()
            vid = raw.rsplit(":", 1)[-1] if raw.startswith("yt:video:") else ""
        link = ""
        for ln in e.findall(ATOM + "link"):
            if ln.get("rel", "alternate") == "alternate":
                link = ln.get("href") or ""
                break
        if vid:
            out.append({"video_id": vid, "title": (e.findtext(ATOM + "title") or "").strip(),
                        "published": (e.findtext(ATOM + "published") or "").strip()[:10],
                        "link": link or "https://www.youtube.com/watch?v=%s" % vid})
    return sorted(out, key=lambda x: x["published"], reverse=True)


def fetch_feed(channel_id: str) -> tuple[list[dict], str]:
    url = FEED_URL % urllib.parse.quote(channel_id, safe="")
    try:
        if FEED is not None:
            text = FEED(url)
        else:
            req = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(req, timeout=20) as r:
                text = r.read(MAX_FEED_BYTES).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return [], "the channel's public feed answered HTTP %s (check content.youtube_channel_id)" % exc.code
    except Exception as exc:  # noqa: BLE001  (the network, said once)
        return [], "the channel's public feed could not be read (%s)" % type(exc).__name__
    try:
        return parse_feed(text or ""), ""
    except ET.ParseError:
        return [], "the channel's public feed did not read as a feed"


# ---------------------------------------------------------------------- the weekly watch
def run_blogwatch(ctx) -> None:
    from inbound import videoblog
    from . import inbound_content as ic
    st = ctx.stage
    p = _profile()
    why = ic.profile_problem(p, allow_example=False)
    if why:
        ctx.out.problem(why)
        return
    channel = str(((p.get("content") or {}).get("youtube_channel_id")) or "").strip()
    if not channel:
        ctx.out.problem("the channel's new videos are not watched until you set `youtube_channel_id` under content in "
                        "the inbound profile (YouTube Studio, Settings, Channel, Advanced settings shows the id)")
        return
    entries, err = fetch_feed(channel)
    if err:
        ctx.out.problem(err)
        return
    today = ctx.now.date() if hasattr(ctx.now, "date") else datetime.now(timezone.utc).date()
    feed_days = int(st.get("feed_days", videoblog.FEED_DAYS))
    draft_days = int(st.get("draft_days", videoblog.DRAFT_DAYS))
    cutoff = (today - timedelta(days=feed_days)).isoformat()
    no_post = [e for e in entries if e["published"] >= cutoff and not videoblog.find_video(e["video_id"], DATA_DIR)]
    late = videoblog.due_drafts(draft_days, today=today, data_dir=DATA_DIR)
    ctx.out.found = len(no_post) + len(late)
    if not ctx.out.found:
        return
    bits = []
    if no_post:
        bits.append("%d video%s with no post yet" % (len(no_post), "" if len(no_post) == 1 else "s"))
    if late:
        bits.append("%d draft%s not marked published" % (len(late), "" if len(late) == 1 else "s"))
    ctx.out.head = "Blog watch: %s." % " and ".join(bits)
    for e in no_post[:8]:
        ctx.out.line("No post yet for '%s' (up %s): ask Remy for video_blog with %s." % (e["title"], e["published"],
                                                                                       e["link"]))
    for r in late[:8]:
        ctx.out.line("Draft '%s' is %d days old and not marked published: put it up, then tell Remy its live link "
                     "(published_url) so it counts." % (r.get("title") or r.get("slug"), r.get("age_days", 0)))


def block_problems(st) -> list[str]:
    """What is wrong with a blogwatch block: a near-miss of a setting is refused, and each must be in range."""
    sid = getattr(st, "id", "") or "this stage"
    out: list[str] = []
    params = getattr(st, "params", None) or {}
    for k in params:
        if k in KNOWN:
            continue
        near = difflib.get_close_matches(str(k), sorted(KNOWN), n=1, cutoff=0.8)
        if near:
            out.append("stage %s: %r is not a setting; did you mean %s?" % (sid, k, near[0]))
    for name, lo, hi in (("feed_days", 7, 365), ("draft_days", 3, 90)):
        v = params.get(name)
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            out.append("stage %s: %s must be a whole number from %d to %d" % (sid, name, lo, hi))
    return out


# ---------------------------------------------------------------------- staging and the release
def file_sha(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stage(items: list[dict]) -> int:
    """A blog_draft batch for a named person to release (the release creates WordPress drafts only). The stage id
    is the watch's, so the release rule reads that stage's mode."""
    from . import ledger
    return ledger.batch_create(STAGE, KIND, items, 0.0)


def _http(method: str, url: str, headers: dict, body: bytes | None, http=None) -> tuple[int, dict | None]:
    fn = http or HTTP
    if fn is not None:
        return fn(method, url, headers, body)
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read(5_000_000)
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read(200_000) or b"null")
        except ValueError:
            return exc.code, None


def _raw(field) -> str:
    if isinstance(field, dict):
        return str(field.get("raw") if field.get("raw") is not None else field.get("rendered") or "")
    return str(field or "")


def release_blog_draft(batch: dict, *, live: bool, http=None) -> dict:
    """Each item of a staged blog_draft batch becomes a WordPress draft (never published, never scheduled), read
    back, its id recorded on the post. Dry unless live: then it says what it would do and does nothing."""
    from inbound import videoblog
    items = list((batch or {}).get("items") or [])
    base = {"batch": (batch or {}).get("id"), "dry": not live, "sent": 0, "of": len(items), "problems": []}
    wp = wp_settings()
    if not wp["ready"]:
        return dict(base, problems=[wp["why"]], next="Nothing was sent. Paste the post's files by hand, or set the "
                                                      "WordPress settings and release it again")
    ok, problems = [], []
    for it in items:
        path = Path(str(it.get("html_file") or ""))
        if not path.is_file():
            problems.append("the post's HTML for '%s' is gone (%s)" % (it.get("title"), path.name))
            continue
        if it.get("sha256") and file_sha(path) != it["sha256"]:
            problems.append("the post's HTML for '%s' changed after it was staged; stage it again" % it.get("title"))
            continue
        ok.append((it, path.read_text(encoding="utf-8")))
    endpoint = wp["url"] + "/wp-json/wp/v2/posts"
    if not live:
        return dict(base, sent=len(ok), problems=problems[:3],
                    next="A live release creates %d WordPress draft%s at %s (status draft; nothing is published or "
                         "scheduled)" % (len(ok), "" if len(ok) == 1 else "s", endpoint))
    token = base64.b64encode(("%s:%s" % (wp["user"], wp["password"])).encode("utf-8")).decode("ascii")
    headers = {"Authorization": "Basic %s" % token, "Content-Type": "application/json", "Accept": "application/json",
               "User-Agent": AGENT}
    made = []
    for it, html_text in ok:
        body = {"title": it.get("title") or "", "slug": it.get("slug") or "", "content": html_text,
                "excerpt": it.get("excerpt") or "", "status": "draft"}
        status, data = _http("POST", endpoint, headers, json.dumps(body).encode("utf-8"), http)
        if status not in (200, 201) or not isinstance(data, dict) or not data.get("id"):
            msg = (data or {}).get("message") if isinstance(data, dict) else ""
            problems.append("WordPress refused '%s' (HTTP %s%s)" % (it.get("title"), status, (": %s" % msg) if msg else ""))
            continue
        pid = data["id"]
        s2, back = _http("GET", "%s/%s?context=edit" % (endpoint, pid), headers, None, http)
        if s2 != 200 or not isinstance(back, dict):
            problems.append("WordPress made draft %s for '%s' but it could not be read back (HTTP %s); check it in the "
                            "editor" % (pid, it.get("title"), s2))
            back = data
        state = str(back.get("status") or "")
        if state != "draft":
            problems.append("WordPress shows '%s' as %s, not draft: a person should look at it now" % (it.get("title"),
                                                                                                    state or "unknown"))
        raw_back = _raw(back.get("content"))
        if "application/ld+json" not in raw_back:
            problems.append("WordPress removed the structured data from '%s' (the user may lack the unfiltered HTML "
                            "permission); paste the schema file into the SEO plugin instead" % it.get("title"))
        if "<iframe" in html_text and "youtube-nocookie.com/embed" not in raw_back:
            problems.append("WordPress removed the video embed from '%s'; add the video with the editor's YouTube "
                            "block before publishing" % it.get("title"))
        videoblog.set_wp(it.get("slug") or "", pid, str(back.get("link") or ""), DATA_DIR)
        made.append({"slug": it.get("slug"), "wp_id": pid, "status": state, "link": back.get("link") or ""})
    return dict(base, sent=len(made), made=made, results={"WordPress draft(s) made": len(made)}, problems=problems[:5],
                next=("Open each draft in WordPress, read it, add the featured image and publish it by hand; then tell "
                      "Remy the live link (published_url)") if made else "Nothing was made; the batch is still staged")


def release(batch_id: int, *, commit: bool = False, http=None, **kw) -> dict:
    """The release table's entry (agents/release.py): the batch read, the box checked (a live box only), then
    release_blog_draft. A batch that made at least one draft is marked sent."""
    from .. import config
    from . import ledger
    b = ledger.batch(int(batch_id))
    if not b:
        raise SystemExit("no batch %d" % batch_id)
    if b["kind"] != KIND:
        raise SystemExit("batch %d is a %s batch" % (batch_id, b["kind"]))
    if b["status"] != "staged":
        raise SystemExit("batch %d is %s, not staged" % (batch_id, b["status"]))
    if commit and not config.live():
        return {"batch": int(batch_id), "dry": True, "sent": 0, "of": len(b["items"]),
                "problems": ["WordPress drafts are made on a live box only; the batch is still staged"],
                "next": "Release it again from a live box"}
    out = release_blog_draft(b, live=bool(commit), http=http)
    if commit and out.get("sent"):
        ledger.batch_set(int(batch_id), "sent", {"made": out.get("made"), "problems": out.get("problems")})
    return out
