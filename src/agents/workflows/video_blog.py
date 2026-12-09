"""video_blog: one YouTube video becomes a blog post the same week, plus the pieces around it (Remy's workflow,
team/roster.yaml).

The words come from the video, never from a guess: a caption or transcript file posted in the thread (VTT, SRT, SBV
or the transcript panel's text in a .txt), a YouTube link read through yt-dlp when it is installed (it is not in the
brain image, so the answer says to download the captions from YouTube Studio and post them), or a video file posted
in the thread, transcribed the way walkthrough_video transcribes a walkthrough (its cost booked, its minutes capped,
and on a dry box only when AGENTS_VIDEO_DRY_PAID allows it).

Out come inbound/videoblog's post (the answer in the first 40 to 100 words, question headings, the video embedded with
its structured data, a real author, internal links to the avatar's pillar page and sibling posts, a CTA to the
avatar's landing page tagged utm_source=blog) as markdown, HTML and JSON-LD, every line held to the facts check, and
the flywheel pack: a Business Profile post, three social captions, a newsletter paragraph, the Shorts, a new first
line for the YouTube description, the links to add from older pages and the link angle. The model drafts the post
when drafting is on (inbound/drafts.draft_json, its cost booked); with drafting off the post is assembled from the
transcript's own chapters. People Also Ask questions are read through SerpApi only when its key and the day's
budget allow, and only those the video answers become questions in the post.

The owner's notes with the video (the `notes` input, or a "notes:" line; facts and a "Story:" line in the owner's
words) and the business brief's facts (inbound/brief.facts) count as the business's own facts, so a draft may state
them; with no story from the owner the post shows a visible placeholder, never an invented one. With the site's last
crawl kept by the SEO stages, inbound/linkgraph suggests links to the post from pages that already exist.

The post is recorded as a draft in the inbound data dir. "published_url: https://..." (or the input) marks a post
live, which is what makes it an asset the link builder may offer, and hands the pack's Business Profile post to the
post stage once (a post_ready draft in the inbound history). With the WordPress settings set, the post is
staged as a blog_draft batch: a named person releases it on a live box, and the release makes a WordPress draft,
never a published post. Without them, the files are the deliverable.
"""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from .. import config, slack, store

NAME = "video_blog"
SERP = None             # tests: a SerpApi-shaped client (ready(), google(), usd, on_search)
TRANSCRIBE = None       # tests: (mp3 bytes, prompt) -> (text, usage dict with "cost")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
VIDEO_EXT = (".mp4", ".mov", ".m4v")
PROMPT = ("Transcribe this audio word for word, as spoken, for a written blog post. Leave out nothing and add "
          "nothing. Write the heading TRANSCRIPT on its own line, then one line per sentence, each starting with the "
          "time it begins as [M:SS].")


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _line(details: str, *names: str) -> str:
    for n in names:
        m = re.search(r"(?im)^\s*%s\s*:\s*(.{2,300})$" % re.escape(n), str(details or ""))
        if m:
            return m.group(1).strip()
    return ""


def _is_youtube(text: str) -> bool:
    from inbound import videoblog
    return bool(videoblog.VIDEO_ID.search(str(text or "")))


# ---------------------------------------------------------------------- the transcript
def _vtt(said: list[tuple[float, str]], end: float) -> str:
    def st(t: float) -> str:
        return "%02d:%02d:%06.3f" % (int(t // 3600), int(t % 3600 // 60), t % 60)
    out = ["WEBVTT", ""]
    for i, (t, text) in enumerate(said):
        nxt = said[i + 1][0] if i + 1 < len(said) else max(end, t + 2.0)
        if nxt <= t:
            nxt = t + 1.0
        out += ["%s --> %s" % (st(t), st(nxt)), text, ""]
    return "\n".join(out)


def _transcribe(mp3: bytes, st: dict) -> tuple[str, dict]:
    """One chunk of a posted video, word for word, through OpenRouter's audio model (the walkthrough reader's call,
    with a plain transcript prompt). The real cost comes back in usage."""
    if TRANSCRIBE is not None:
        return TRANSCRIBE(mp3, PROMPT)
    from .walkthrough_video import VideoError
    key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    body = {"model": st["audio_model"], "usage": {"include": True}, "messages": [{"role": "user", "content": [
        {"type": "text", "text": PROMPT},
        {"type": "input_audio", "input_audio": {"data": base64.b64encode(mp3).decode(), "format": "mp3"}}]}]}
    if st.get("private", True):
        body["provider"] = {"data_collection": "deny"}
    req = urllib.request.Request(OPENROUTER_URL, data=json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer %s" % key, "Content-Type": "application/json"})
    last = ""
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                resp = json.loads(r.read())
            msg = ((resp.get("choices") or [{}])[0].get("message") or {}).get("content")
            if isinstance(msg, list):
                msg = "".join(str(c.get("text") or "") for c in msg if isinstance(c, dict))
            if msg:
                return str(msg), dict(resp.get("usage") or {})
            last = "an empty reply"
        except urllib.error.HTTPError as exc:
            last = "HTTP %s" % exc.code
        except Exception as exc:  # noqa: BLE001
            last = type(exc).__name__
    raise VideoError("the transcription failed (%s)" % last)


def _from_video_file(task: dict, video: str, details: str) -> dict:
    """A posted video transcribed inside the walkthrough reader's caps (AGENTS_VIDEO_MAX_MIN, the per-ask and daily
    video budgets), on a live box or where AGENTS_VIDEO_DRY_PAID allows it."""
    from . import walkthrough_video as wv
    st = wv.settings()
    chosen, notes, why = wv.choose(task, {"video": "" if _is_youtube(video) else video}, details, st)
    if why or not chosen:
        why = str(why or "").replace("no walkthrough video", "no video file")
        return {"text": "", "why": why or "no video file is on this thread", "found": False}
    chosen = chosen[:1]
    if not wv.paid_ok(st):
        return {"text": "", "found": True,
                "why": ("a posted video is transcribed for about $%.3f a minute, and the brain is in dry mode "
                        "(AGENTS_VIDEO_DRY_PAID lets it pay). Post the video's captions instead: YouTube Studio, "
                        "Subtitles, the three dots, Download, .vtt" % st["per_min"])}
    t_why, _ = wv.keys_missing(st)
    if t_why and TRANSCRIBE is None:
        return {"text": "", "why": t_why, "found": True}
    problems: list[str] = []
    parts = wv.fetch(chosen, st, problems)
    if not parts:
        return {"text": "", "why": problems[0] if problems else "the video could not be read", "found": True}
    wv.window(parts, st)
    p = parts[0]
    from inbound import spendcap
    spend = wv.Spend(task, st)
    said: list[tuple[float, str]] = []
    chunk, t0 = st["chunk_min"] * 60.0, 0.0
    while t0 < p["read_s"] - 0.5:
        length = min(chunk, p["read_s"] - t0)
        est = length / 60.0 * st["per_min"]
        if not spendcap.may_spend(est):
            problems.append("the inbound team's day budget is spent (INBOUND_DAILY_USD)")
            break
        if not spend.allows(est, "transcript of %s from %s" % (p["name"], wv.clock(t0))):
            break
        try:
            mp3 = wv.audio(Path(p["path"]), t0, length)
            text, usage = _transcribe(mp3, st)
        except Exception as exc:  # noqa: BLE001  (ffmpeg, the network, the model: said once)
            problems.append("the transcript from %s could not be read: %s" % (wv.clock(t0), str(exc)[:160]))
            break
        cost = wv._billed(usage) or est
        spend.charge(cost, "transcribed %s of %s for a blog post" % (wv.minutes_text(length), p["name"]))
        spendcap.book(cost)
        got = wv.parse_narration(text, length)
        said += [(t0 + t, x) for t, x in got["said"]]
        t0 += length
    if not said:
        return {"text": "", "why": (problems[0] if problems else "") or "; ".join(spend.skipped[:1]) or
                "nothing was transcribed", "usd": round(spend.spent, 4), "found": True}
    done = min(t0, p["read_s"])
    note = "transcribed %s of %s for $%.3f" % (wv.minutes_text(done), p["name"], spend.spent)
    if done < p["read_s"] - 1:
        stop = (problems[0] if problems else "") or "; ".join(spend.skipped[:1]) or "the budget"
        note += " (it stopped at %s: %s, so the post covers only that part)" % (wv.clock(done), stop)
    elif p["read_s"] < p["seconds"] - 1:
        note += " (the first %s only: AGENTS_VIDEO_MAX_MIN caps one ask)" % wv.minutes_text(p["read_s"])
    return {"text": _vtt(said, done), "name": p["name"], "source": "transcribed", "why": "", "note": note,
            "usd": round(spend.spent, 4), "seconds": p["seconds"]}


def transcript_for(task: dict, video: str, details: str) -> dict:
    """{"text", "name", "source", "why", "note", "usd"}: a caption file on the thread first, then yt-dlp for a
    YouTube link, then a posted video file transcribed. Never a guessed transcript."""
    from ..autopilot import inbound_content as ic
    yt = _is_youtube(video) or (not video and _is_youtube(details))
    named_video = str(video or "").lower().endswith(VIDEO_EXT) or "drive.google" in video or "dropbox" in video
    if not named_video:
        cap = ic.caption_for(task, "" if yt else video, "" if yt else details)
        if cap.get("text"):
            return dict(cap, usd=0.0)
        if yt:
            url = video if _is_youtube(video) else ic.youtube_url(details)
            cap2 = ic.caption_for(task, url, "")
            if cap2.get("text"):
                return dict(cap2, usd=0.0)
            first_why = cap2.get("why") or cap.get("why") or ""
        else:
            first_why = cap.get("why") or ""
    else:
        first_why = ""
    got = _from_video_file(task, video, details)
    if got.get("text") or got.get("found"):
        return got
    return {"text": "", "why": first_why or got.get("why") or "no transcript was found", "usd": got.get("usd", 0.0)}


# ---------------------------------------------------------------------- People Also Ask, the writer
def chapters_of(text: str) -> list[tuple[float, str]]:
    """The video's own chapters as the owner pastes them from the YouTube description (inbound/videoblog)."""
    from inbound import videoblog
    return videoblog.parse_chapters(text)


def _paa(task: dict, query: str, location: str = "") -> tuple[list[str], str, float]:
    """People Also Ask for the post's keyword (one SerpApi search inside the inbound day caps, booked to the task).
    The keyword already names the place, so no location is sent (SerpApi wants its own location names)."""
    from inbound import history, spendcap
    from inbound import serp as serp_mod
    cb = spendcap.searcher(NAME, 1)
    if SERP is not None:
        SERP.on_search = cb
        client = SERP
    else:
        client = serp_mod.SerpApi(cache_dir=history.files_dir("serp_cache"), on_search=cb)
    if not client.ready():
        return [], "People Also Ask was not read (no SerpApi key)", 0.0
    try:
        ans = client.google(query)
    except Exception as exc:  # noqa: BLE001  (a refused or spent budget: the post stands without it)
        return [], "People Also Ask was not read (%s)" % str(exc)[:120], 0.0
    n = int((getattr(cb, "count", None) or {}).get("n", 0))
    usd = round(n * float(getattr(client, "usd", 0.01) or 0.01), 4)
    if usd and task.get("id"):
        store.add_spend(int(task["id"]), usd, "inbound content: People Also Ask for a blog post")
    qs = [str(q.get("question") or "").strip() for q in ans.get("related_questions") or [] if isinstance(q, dict)]
    return [q for q in qs if q][:8], "", usd


def _writer(task: dict):
    """The model writer for inbound/videoblog, booked to the inbound day cap and the task; None when drafting is
    off or today's inbound spend is used."""
    from inbound import drafts, spendcap
    if not drafts.enabled() or spendcap.usd_left() <= 0.0:
        return None

    def write(system: str, user: str):
        data, usd = drafts.draft_json(system, user, max_tokens=6000)
        if usd:
            spendcap.book(usd)
            if task.get("id"):
                store.add_spend(int(task["id"]), usd, "inbound content: blog post draft")
        return data, usd
    return write


def _others(slug: str) -> dict:
    """Earlier posts' words, for the doorway check (kept beside the record when each was drafted)."""
    from inbound import videoblog
    out = {}
    folder = videoblog.data_dir() / "videoblog" / "text"
    for r in videoblog.records():
        if r.get("slug") == slug:
            continue
        f = folder / ("%s.txt" % r.get("slug"))
        if f.is_file():
            out[r.get("url") or r.get("planned_url") or r.get("slug")] = f.read_text(encoding="utf-8")
    return out


BRIEF = None            # tests: a brief dict (inbound/brief.build), or a callable(profile) returning one
SITE_PAGES = None       # tests: crawled pages, or a callable(profile) returning them


def _brief(p: dict) -> tuple[list[str], str]:
    """(the brief's facts, its owner-given story): what the post may state about the business. Nothing when the
    brief cannot be read (a draft never waits on it)."""
    try:
        from inbound import brief
        b = (BRIEF(p) if callable(BRIEF) else BRIEF) if BRIEF is not None else brief.load(profile=p)
        return list(brief.facts(b)), brief.story(b)
    except Exception:  # noqa: BLE001
        return [], ""


def _site_pages(p: dict) -> list[dict]:
    """The site's last full crawl (kept by the SEO stages), for links to the new post from pages that exist; [] when
    none was kept. Never a new crawl here."""
    if SITE_PAGES is not None:
        return list(SITE_PAGES(p) if callable(SITE_PAGES) else SITE_PAGES)
    try:
        from ..autopilot import inbound_seo as seo
        site = str(((p.get("business") or {}).get("site")) or "")
        last = seo.last_crawl(site) if site else None
        return list((last or {}).get("pages") or [])
    except Exception:  # noqa: BLE001
        return []


def _mark(published_url: str, video: str, inputs: dict) -> tuple[dict | None, str]:
    from inbound import videoblog
    vid = videoblog.video_id_of(video)
    rec = videoblog.find_video(vid) if vid else None
    if rec is None:
        tail = published_url.rstrip("/").rsplit("/", 1)[-1].split("?")[0].lower()
        rec = next((r for r in videoblog.records() if r.get("slug") == tail or
                    str(r.get("planned_url") or "").rstrip("/") == published_url.rstrip("/")), None)
    if rec is None:
        drafts_ = [r for r in videoblog.records() if r.get("status") != "published"]
        rec = drafts_[0] if len(drafts_) == 1 else None
    try:
        out = videoblog.mark_published(rec.get("slug") if rec else "", published_url,
                                       title=str(inputs.get("title") or "") if not rec else "")
    except ValueError as exc:
        return None, str(exc)
    return out, "" if rec else "no draft matched, so the link was recorded as a post published by hand"


# ---------------------------------------------------------------------- the workflow
def run(task: dict) -> dict:
    from inbound import content, videoblog
    from inbound import profile as prof
    from ..autopilot import inbound_blog as blog
    from ..autopilot import inbound_content as ic
    from .page_draft import local_facts
    folder = _folder(task)
    payload = store.payload_of(task)
    inputs = payload.get("inputs") or {}
    details = str(payload.get("details") or "")
    video = str(inputs.get("video") or "").strip()
    p = ic.profile_now()
    why = ic.profile_problem(p)
    if why:
        return {"ok": False, "problem": why, "run_dir": str(folder)}
    published_url = str(inputs.get("published_url") or _line(details, "published_url", "published url", "live link")).strip()
    marked, mark_note = None, ""
    if published_url:
        marked, mark_note = _mark(published_url, video, inputs)
        if marked is None:
            return {"ok": False, "problem": mark_note, "run_dir": str(folder)}
        if not video:
            return {"ok": True, "marked_only": True, "marked": marked, "mark_note": mark_note, "run_dir": str(folder),
                    "files": []}
    cap = transcript_for(task, video, details)
    if not cap.get("text"):
        return {"ok": False, "problem": cap.get("why") or "no transcript was found", "run_dir": str(folder),
                "usd": cap.get("usd", 0.0)}
    keyword = str(inputs.get("keyword") or _line(details, "keyword")).strip()
    avatar = str(inputs.get("avatar") or _line(details, "avatar")).strip().lower()
    title = str(inputs.get("title") or _line(details, "title")).strip()
    published = str(inputs.get("published") or _line(details, "published", "uploaded")).strip()
    duration = str(inputs.get("duration") or _line(details, "duration", "length")).strip()
    chapters = chapters_of(str(inputs.get("chapters") or _line(details, "chapters")))
    facts = local_facts(details)
    vurl = video if _is_youtube(video) else (ic.youtube_url(details) or "")
    have = videoblog.records()
    # The owner's own notes with the video (facts, and a "Story:" line), the business brief's facts and story, and
    # the site's last crawl (for links to the post from pages that exist) go into the post; each is optional.
    notes = str(inputs.get("notes") or _line(details, "notes", "owner notes")).replace(" | ", "\n")
    bfacts, bstory = _brief(p)
    pages = _site_pages(p)
    probe = videoblog.article(cap["text"], p, title=title, video_url=vurl, keyword=keyword, avatar=avatar,
                              local_facts=facts, have=have, today=ic.business_today(), notes=notes,
                              brief_facts=bfacts, brief_story=bstory)
    slug = videoblog.free_slug(probe["slug"], probe.get("video_id") or "")
    split_note = ""
    if slug != probe["slug"]:
        split_note = ("another post already holds the search '%s' (%s), and two posts on one search split it; this "
                      "draft is saved as %s so neither record is lost, so give it its own keyword"
                      % (probe["keyword"], probe["slug"], slug))
    paa, paa_note, paa_usd = ([], "People Also Ask was not read (the ask said no search)", 0.0) \
        if re.search(r"\bno search\b", details, re.I) else _paa(task, probe["keyword"])
    writer = _writer(task)
    art = videoblog.article(cap["text"], p, title=title, video_url=vurl, keyword=keyword, avatar=avatar,
                            published=published, duration=duration, chapters=chapters or None,
                            local_facts=facts, writer=writer, paa=paa,
                            other_posts=_others(slug), have=have, today=ic.business_today(), slug=slug, notes=notes,
                            brief_facts=bfacts, brief_story=bstory, site_pages=pages)
    pk = videoblog.pack(art, cap["text"], p, have=have)
    files = folder / "files"
    slug = art["slug"]
    made = []

    def put(name: str, text: str) -> None:
        (files / name).write_bytes(text.encode("utf-8"))
        made.append(name)
    put("%s.md" % slug, videoblog.markdown(art))
    put("%s.html" % slug, videoblog.html(art))
    put("%s_preview.html" % slug, videoblog.html(art, standalone=True))
    put("%s_schema.json" % slug, json.dumps(art["schema"], indent=1, ensure_ascii=False) + "\n")
    put("%s_pack.md" % slug, videoblog.pack_markdown(art, pk))
    put("%s.json" % slug, json.dumps({"article": videoblog.public(art), "pack": pk, "source": cap.get("name")},
                                      indent=1, default=str, ensure_ascii=False) + "\n")
    # The pack's Business Profile post rides with the record: when the post is marked published it is handed to
    # the post stage (a post_ready draft), once.
    rec = videoblog.save_draft(art, gbp_post=pk["gbp_post"])
    text_dir = videoblog.data_dir() / "videoblog" / "text"
    text_dir.mkdir(parents=True, exist_ok=True)
    (text_dir / ("%s.txt" % slug)).write_bytes(videoblog.page_text(art).encode("utf-8"))
    batch, wp_note, site_file, site_problems = None, "", "", []
    bset = p.get("blog") or {}
    wp = blog.wp_settings()
    if str(bset.get("format") or "").strip().lower() == "astro":
        # The site plays the video itself (its blog collection has a video block): the post file goes into the
        # site's src/content/blog on release, through the article batch (never git). The site's own field list
        # decides what fits when its folder is on this machine.
        from inbound import articles
        from ..autopilot import inbound_articles
        site_name = "%s_site.md" % slug
        put(site_name, videoblog.astro(art, p, day=ic.business_today()))
        site_file = site_name
        repo = str(bset.get("repo_path") or "").strip()
        known = articles.collection_keys(repo) if repo else None
        site_problems = articles.astro_problems((files / site_name).read_text(encoding="utf-8"),
                                                known or (articles.ASTRO_KEYS + ("metaTitle", "video")))
        if known is not None and "video" not in known:
            site_problems.insert(0, "the site's blog collection has no video block yet (merge the video blog layout, "
                                    "docs/VIDEO-POSTS.md in the site repo)")
        if site_problems:
            wp_note = "the site file needs a fix first (%s), so nothing was staged" % "; ".join(site_problems[:2])
        elif art["blocking"]:
            wp_note = "the post has something to fix first, so nothing was staged for the site"
        elif rec.get("status") == "published":
            wp_note = "the post is live already (%s), so nothing was staged; %s holds the new text" % (
                rec.get("url"), site_name)
        else:
            batch = inbound_articles.stage([{
                "kind": "blog", "format": "astro", "file": str(files / site_name),
                "sha256": articles.file_sha(files / site_name), "slug": slug, "title": art["h1"],
                "needs_person": False, "problems": [], "video_id": art.get("video_id") or ""}])
            wp_note = ("staged as batch %d: the release copies %s.md into %s/src/content/blog and never runs git, "
                       "so a person reads it, commits and pushes" % (batch, slug, repo or "the site repo folder"))
    elif not wp["ready"]:
        wp_note = "%s, so the files are the deliverable: paste %s.html into the site's editor" % (wp["why"], slug)
    elif art["blocking"]:
        wp_note = "the post has something to fix first, so no WordPress draft was staged"
    elif rec.get("status") == "published":
        wp_note = ("the post is live already (%s), so no second WordPress post was staged: paste the new %s.html "
                   "into the live post if you want the update" % (rec.get("url"), slug))
    elif rec.get("wp_id"):
        wp_note = ("WordPress already holds draft %s for this post, so no second one was staged: open it and paste "
                   "the new %s.html" % (rec.get("wp_id"), slug))
    else:
        batch = blog.stage([{"slug": slug, "title": art["h1"], "excerpt": art["meta_description"],
                             "html_file": str(files / ("%s.html" % slug)),
                             "sha256": blog.file_sha(files / ("%s.html" % slug))}])
        wp_note = "staged as batch %d: a named person releases it on a live box, and WordPress gets a draft, never a " \
                  "published post" % batch
    usd = round(float(cap.get("usd") or 0) + float(art.get("usd") or 0) + paa_usd, 4)
    return {"ok": True, "run_dir": str(folder), "files": made, "slug": slug, "h1": art["h1"],
            "seo_title": art["seo_title"], "keyword": art["keyword"], "place": art["place"], "avatar": art["avatar"],
            "words": art["word_count"], "sections": len(art["sections"]), "faq": len(art["faq"]),
            "links": len(art["internal_links"]), "source": cap.get("name"), "source_kind": cap.get("source"),
            "source_note": cap.get("note") or "", "drafted": art["source"], "blocking": art["blocking"],
            "improve": [x for x in art["problems"] if x not in art["blocking"]], "warnings": art["warnings"],
            "notes": ([split_note] if split_note else []) + art["notes"] +
                     ([paa_note] if paa_note and "no SerpApi" not in paa_note else []),
            "paa": len(paa), "pack_ok": not pk["problems"], "pack_problems": pk["problems"],
            "link_angle": pk["link_angle"]["kinds"], "url": art["url"], "record": rec.get("status"),
            "batch": batch, "wp_note": wp_note, "site_file": site_file, "site_problems": site_problems,
            "format": str(bset.get("format") or "").strip().lower(), "chapters": len(art.get("chapters") or []),
            "marked": marked, "mark_note": mark_note, "usd": usd,
            "example": prof.is_example(p), "bank": art.get("bank") or "",
            "owner_notes": len(art.get("owner_notes") or []), "brief_facts": len(bfacts),
            "story": bool((art.get("story") or {}).get("text")), "site_links": len(art.get("links_from_site") or []),
            "link_source": art.get("link_source") or ""}


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "No blog post yet: %s." % str(result.get("problem") or "no reason given").rstrip(".")
    if result.get("marked_only"):
        m = result["marked"]
        handed = (" Its Business Profile post went to the post stage." if m.get("post_ready_draft") else
                  (" Its Business Profile post was not handed over: %s." % str(m["post_ready_note"]).rstrip(".")
                   if m.get("post_ready_note") else ""))
        return "Marked '%s' published at %s; the link builder can offer it now.%s%s" % (
            m.get("title"), m.get("url"), handed, (" Note: %s." % result["mark_note"]) if result.get("mark_note") else "")
    lines = ["Blog post from %s: '%s' (%d words, %d sections, %d FAQs, %d internal links, %s)." % (
        result.get("source") or "the video", result["h1"], result["words"], result["sections"], result["faq"],
        result["links"], "drafted by the model and checked" if result.get("drafted") in ("model", "mixed")
        else "assembled from the transcript")]
    if result.get("example"):
        lines.append("This uses the invented example business; set up the real profile before it goes up.")
    lines.append("Keyword: %s. SEO title: %s." % (result["keyword"], result["seo_title"]))
    if result.get("source_note"):
        lines.append("Note: %s." % result["source_note"].rstrip("."))
    if result.get("blocking"):
        lines.append("Fix before it goes up: %s." % "; ".join(result["blocking"][:3]).rstrip("."))
    if result.get("improve"):
        lines.append("To make it better: %s." % "; ".join(result["improve"][:3]).rstrip("."))
    if not result.get("blocking") and not result.get("improve"):
        lines.append("Checks: clean.")
    lines.append("Pack: a Business Profile post, three social captions, a newsletter paragraph, the Shorts and a new "
                 "first line for the YouTube description%s. Link angle: %s." % (
                     "" if result.get("pack_ok") else " (one piece needs a fix, see the pack file)",
                     ", ".join(k.replace("_", " ") for k in result.get("link_angle") or [])))
    lines.append("%s: %s." % ("Site" if result.get("format") == "astro" else "WordPress",
                             str(result.get("wp_note") or "").rstrip(".")))
    if result.get("site_file"):
        lines.append("The site file %s plays the video at the top of the post%s." % (
            result["site_file"], (" with %d chapters" % result["chapters"]) if result.get("chapters") else ""))
    if result.get("marked"):
        lines.append("Marked published: %s." % result["marked"].get("url"))
    for n in (result.get("notes") or [])[:2]:
        lines.append("Note: %s." % str(n).rstrip("."))
    lines.append("Once it is live, tell me the link (published_url) so it counts as an asset.")
    shown = [("%s: %s" % (n, u)) if u else n for n, u in
             [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if shown:
        lines.append("Files (the .html goes in the site's editor, the _pack.md holds the pieces around it):")
        lines += ["- %s" % s for s in shown]
    return "\n".join(lines)
