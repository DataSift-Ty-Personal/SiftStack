"""YouTube and Business Profile video packaging for a local home buyer: titles that name the place,
descriptions led by a tracked link, chapters YouTube accepts, tags, thumbnail briefs, and the checks
each must pass.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

For a local company the market rule inverts from a national creator's channel: the county and city go in the title,
the description, the chapters and the spoken lines, on purpose, because the viewer searched for them.
"""
from __future__ import annotations

import re
from urllib.parse import urlencode, urlparse, urlunparse, parse_qsl

from . import textrules

TITLE_MAX = 100              # YouTube's hard limit; about 60 show in search
DESC_MAX = 5000
TAGS_MAX_CHARS = 500
CLICKBAIT = re.compile(r"\b(shocking|you won'?t believe|insane|gone wrong|must watch|secret trick|exposed)\b", re.I)
GBP_VIDEO = {"max_seconds": 30, "max_mb": 75, "min_height": 720}   # Google Business Profile video limits


def utm(url: str, source: str = "youtube", medium: str = "video", campaign: str = "", content: str = "") -> str:
    """The link with UTM tags added (existing query kept), so a lead from the video is credited to it."""
    if not url:
        return url
    p = urlparse(url if "://" in url else "https://" + url)
    q = dict(parse_qsl(p.query))
    q.update({k: v for k, v in (("utm_source", source), ("utm_medium", medium), ("utm_campaign", campaign),
                                ("utm_content", content)) if v})
    return urlunparse(p._replace(query=urlencode(q)))


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:60]


def titles(topic: str, place: str, state: str = "") -> list[str]:
    """Three place-led title drafts for one topic (the owner picks one and keeps two as alternates)."""
    where = "%s, %s" % (place, state) if state else place
    t = topic.strip().rstrip(".")
    drafts = ["%s in %s: what to expect" % (t, where),
              "%s in %s (step by step)" % (t, place),
              "%s in %s: the honest answer" % (t, place)]
    return [textrules.sentence_case(d)[:TITLE_MAX] for d in drafts]


def chapters_block(chapters: list[tuple[float, str]]) -> str:
    def stamp(s: float) -> str:
        s = int(round(s))
        h, rem = divmod(s, 3600)
        m, sec = divmod(rem, 60)
        return ("%d:%02d:%02d" % (h, m, sec)) if h else ("%d:%02d" % (m, sec))
    return "\n".join("%s %s" % (stamp(t), name) for t, name in chapters)


def check_chapters(chapters: list[tuple[float, str]]) -> list[str]:
    out = []
    if not chapters:
        return ["no chapters"]
    if round(chapters[0][0]) != 0:
        out.append("the first chapter must start at 0:00")
    if len(chapters) < 3:
        out.append("YouTube needs at least 3 chapters")
    for (a, _), (b, name) in zip(chapters, chapters[1:]):
        if b - a < 10:
            out.append("chapter '%s' starts less than 10 seconds after the one before" % name)
    return out


def description(summary: str, link: str, place: str, chapters: list[tuple[float, str]] | None = None,
                extra_links: list[tuple[str, str]] | None = None, campaign: str = "") -> str:
    """Tracked link first, then a short search paragraph that names the place and the situation, then
    chapters. summary should be 3 to 5 plain sentences."""
    parts = ["Get a cash offer on your house in %s: %s" % (place, utm(link, campaign=campaign or slug(summary[:40])))]
    for label, url in extra_links or []:
        parts.append("%s: %s" % (label, utm(url, campaign=campaign)))
    parts.append("")
    parts.append(summary.strip())
    if chapters:
        parts += ["", "Chapters:", chapters_block(chapters)]
    return textrules.clean("\n".join(parts)) if False else "\n".join(textrules.strip_dashes(p) for p in parts)


def check(meta: dict, place: str = "") -> list[str]:
    """Problems with a video's packaging: title, description, chapters, tags, thumbnail brief."""
    out = []
    title = meta.get("title", "")
    if not title:
        out.append("no title")
    else:
        if len(title) > TITLE_MAX:
            out.append("title over 100 characters")
        if len(title) > 70:
            out.append("title is %d characters; about 60 show in search" % len(title))
        if place and place.lower() not in title.lower():
            out.append("the title does not name %s" % place)
        if CLICKBAIT.search(title):
            out.append("clickbait wording in the title")
        out += ["title: %s" % p for p in textrules.common_problems(title)]
    desc = meta.get("description", "")
    if len(desc) > DESC_MAX:
        out.append("description over 5,000 characters")
    first = desc.strip().splitlines()[0] if desc.strip() else ""
    if not textrules.URL.search(first):
        out.append("the description's first line is not the tracked link")
    elif "utm_" not in first:
        out.append("the first link carries no UTM tags")
    if place and place.lower() not in desc.lower():
        out.append("the description does not name %s" % place)
    out += ["description: %s" % p for p in textrules.common_problems(desc) if "machine-written" in p or "dash" in p]
    out += check_chapters(meta.get("chapters") or []) if meta.get("chapters") is not None else []
    tags = meta.get("tags") or []
    if sum(len(t) for t in tags) + max(0, len(tags) - 1) > TAGS_MAX_CHARS:
        out.append("tags over 500 characters")
    if tags and not 10 <= len(tags) <= 15:
        out.append("%d tags (10 to 15 is the house range)" % len(tags))
    thumb = meta.get("thumbnail_text", "")
    if thumb:
        tw = set(re.findall(r"[a-z']+", thumb.lower()))
        if len(thumb.split()) > 3:
            out.append("thumbnail text over 3 words")
        if tw and tw <= set(re.findall(r"[a-z']+", title.lower())):
            out.append("thumbnail text repeats the title")
    return out


def check_gbp_video(seconds: float, megabytes: float, height: int) -> list[str]:
    out = []
    if seconds > GBP_VIDEO["max_seconds"]:
        out.append("over %d seconds (Business Profile limit)" % GBP_VIDEO["max_seconds"])
    if megabytes > GBP_VIDEO["max_mb"]:
        out.append("over %d MB" % GBP_VIDEO["max_mb"])
    if height < GBP_VIDEO["min_height"]:
        out.append("below 720p")
    return out


def thumbnail_brief(topic: str, place: str) -> dict:
    """A brief for a person or a designer: three words at most, a real face, one device."""
    return {"text_options": ["Before you sell", "Sell as-is?", "%s probate" % place.split()[0] if "probate" in topic.lower() else "Cash offer?"],
            "face": "a real photo of the owner, calm, looking at the device; never a generated face",
            "device": "one clear object that names the topic (a house key, a court folder, a for-sale sign), built out to 4 to 6 details",
            "rules": ["1280 by 720, under 2 MB", "never repeat the title's words", "no arrows or red circles",
                      "house numbers, street signs and documents blurred"]}
