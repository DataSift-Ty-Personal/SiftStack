#!/usr/bin/env python3
"""Content and video for a local home buyer, planned on paper: the month's calendar, one YouTube video planned
end to end, the Shorts in a finished video cut from its captions, YouTube packaging from a transcript, local
pages held to the doorway rule, and the seller landing page scored or briefed.

    python content_engine.py doctor --example
    python content_engine.py calendar --example [--weeks 4] [--gsc-csv Queries.csv]
    python content_engine.py video --example --topic "how probate works in Knox County"
    python content_engine.py cuts --example --captions talk.srt [--top 6]
    python content_engine.py metadata --example --captions talk.vtt [--topic "selling a house as-is"]
    python content_engine.py page --example --topic "sell an inherited house in Knox County" [--existing site_pages/]
    python content_engine.py landing-score --example --file offer_page.html [--ad-text "..."]
    python content_engine.py landing-brief --example --topic "sell a house as-is in Maryville" [--avatar rental]
    python content_engine.py blog --example --captions talk.vtt --video https://youtu.be/VIDEOID [--keyword "..."]
    python content_engine.py check --example --channel video_title --text "..."
    python content_engine.py brief --profile my_profile.json [--site https://...] [--fact "..."]...
    python content_engine.py keywords --profile my_profile.json [--max-serp-checks 10] [--max-usd 1.00] [--quote]

Everything here is a plan or a draft. Nothing films, edits, uploads, posts or publishes: a person does each of
those. Every local figure is a slot to fill from a named source, and a line that breaks a seller copy rule never
ships. No key, no model and no network are needed for most commands (landing-score --url reads one public page;
blog --draft asks your own model when ANTHROPIC_API_KEY and ANTHROPIC_MODEL are set, else it assembles the post from
the captions). brief and keywords read your own site (robots.txt obeyed; --no-crawl skips it). keywords searches
with SERPAPI_KEY at about $0.01 a search and, when DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD are set, DataForSEO
inside --max-usd; with neither it maps your seed searches with "no data", never a made-up number.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
EXAMPLE = SKILL_DIR / "data" / "example_profile.json"
sys.path.insert(0, str(HERE))

from inbound import compliance, content, landing  # noqa: E402

AREA = "content"
CHANNELS = ("video_title", "social_post", "landing_page", "gbp_post", "testimonial")


# ---------------------------------------------------------------------- plumbing every command shares
def die(msg: str, code: int = 2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def normal(p: dict) -> dict:
    p = dict(p or {})
    for k in ("business", "service_area", "keywords", "ads", "voice", "tracking_numbers"):
        if not isinstance(p.get(k), dict):
            p[k] = {}
    if not isinstance(p.get("competitors"), list):
        p["competitors"] = []
    p["business"].setdefault("service_area_business", True)
    return p


def load_profile(args) -> dict:
    """--example, else --profile, else the file INBOUND_PROFILE names. The profile must name the business."""
    if getattr(args, "example", False):
        path = EXAMPLE
    else:
        raw = getattr(args, "profile", None) or os.environ.get("INBOUND_PROFILE") or ""
        if not raw:
            die("no business profile: pass --profile your_profile.json (copy %s and fill it in), or --example "
                "to try the invented business" % EXAMPLE)
        path = Path(raw).expanduser()
    if not path.is_file():
        die("no profile file at %s" % path)
    try:
        p = normal(json.loads(path.read_text(encoding="utf-8")))
    except ValueError as exc:
        die("%s is not valid JSON: %s" % (path, exc))
    if not p["business"].get("name"):
        die("%s has no business.name" % path)
    if p["business"].get("example"):
        print("Note: this is the invented example business. Use your own profile before acting on anything.\n")
    return p


def out_dir(args) -> Path:
    if getattr(args, "out", None):
        d = Path(args.out).expanduser()
    else:
        d = Path(os.environ.get("INBOUND_OUT") or (Path.home() / "SiftStack" / "inbound")).expanduser() / AREA
    d.mkdir(parents=True, exist_ok=True)
    return d


def slug(text: str) -> str:
    return content.ytmeta.slug(text)[:50] or "draft"


class _Text(HTMLParser):
    """The visible words of an HTML page (scripts, styles and templates left out)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "template"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def visible_text(raw: str, name: str) -> str:
    if name.lower().endswith((".txt", ".md")):
        return raw
    p = _Text()
    try:
        p.feed(raw or "")
        p.close()
    except Exception:  # noqa: BLE001  (a broken page still yields what was read)
        pass
    return " ".join(" ".join(p.parts).split())


def read_page(src: str) -> tuple[str, str]:
    """(html, url) from a saved file or one public URL."""
    if src.startswith(("http://", "https://")):
        import urllib.request
        req = urllib.request.Request(src, headers={"User-Agent": "SiftStackContentCheck/1.0"})
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.read().decode("utf-8", errors="replace"), src
    return Path(src).read_text(encoding="utf-8", errors="replace"), ""


def print_checks(lines: list[str]) -> int:
    split = content.split_checks(lines)
    for x in split["block"]:
        print("  BLOCK, never ships: %s" % x)
    for x in split["warn"]:
        print("  for a person to read: %s" % x)
    for x in split["advice"]:
        print("  advice: %s" % x)
    return len(split["block"])


def gsc_rows(path: str) -> list[dict]:
    """Search Console's Performance export (Queries.csv) or any CSV with query, page, clicks, impressions,
    position columns."""
    names = {"top queries": "query", "query": "query", "queries": "query", "search query": "query",
             "top pages": "page", "page": "page", "pages": "page", "landing page": "page",
             "clicks": "clicks", "impressions": "impressions", "position": "position", "ctr": "ctr"}
    out = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            d = {}
            for k, v in r.items():
                key = names.get((k or "").strip().lower())
                if key:
                    d[key] = (v or "").strip()
            if not d.get("query"):
                continue
            for k in ("clicks", "impressions", "position"):
                try:
                    d[k] = float(str(d.get(k) or 0).replace(",", "").replace("%", ""))
                except ValueError:
                    d[k] = 0.0
            out.append(d)
    return out


# ---------------------------------------------------------------------- commands
def cmd_doctor(args) -> int:
    p = load_profile(args)
    b, area, voice = p["business"], p["service_area"], p.get("voice") or {}
    checks = [
        ("service_area.counties and cities", bool(area.get("counties") and area.get("cities")),
         "the place every title, page and chapter names"),
        ("service_area.state", bool(area.get("state")), "titles and page copy name the state"),
        ("business.site", bool(b.get("site")), "the tracked link that leads every description; page URLs"),
        ("business.phone", bool(b.get("phone")), "the call or text card in each video"),
        ("voice.sender_first_name", bool(voice.get("sender_first_name") or b.get("owner_first_name")),
         "the credibility line names a real person"),
        ("voice.brand_line", bool(voice.get("brand_line")), "how the business describes itself"),
        ("facts (houses_bought, years, reviews, days_to_close)", bool(p.get("facts")),
         "optional: true numbers a page may state; without them the copy states none"),
    ]
    print("Profile: %s" % b.get("name"))
    for name, ok, what in checks:
        print("  %-52s %-8s %s" % (name, "set" if ok else "missing", what))
    print("No keys needed. Search Console data is optional: export Performance, Queries as CSV and pass --gsc-csv.")
    return 0


def cmd_calendar(args) -> int:
    p = load_profile(args)
    rows = gsc_rows(args.gsc_csv) if args.gsc_csv else None
    start = date.fromisoformat(args.start) if args.start else None
    cal = content.calendar(p, args.weeks, rows, start=start)
    for line in content.calendar_lines(cal):
        print(line)
    for n in cal.get("notes") or []:
        print("Note: %s" % n)
    out = out_dir(args)
    md = out / ("content_calendar_%s.md" % cal["start"])
    md.write_text(content.calendar_markdown(cal, p["business"].get("name", "")), encoding="utf-8")
    with open(out / ("content_calendar_%s.csv" % cal["start"]), "w", newline="", encoding="utf-8") as f:
        rws = content.calendar_rows(cal)
        w = csv.DictWriter(f, fieldnames=list(rws[0].keys()) if rws else ["week"], lineterminator="\n")
        w.writeheader()
        w.writerows(rws)
    (out / ("content_calendar_%s.json" % cal["start"])).write_text(json.dumps(cal, indent=1), encoding="utf-8")
    print("Calendar: %s (and .csv, .json beside it)" % md)
    return 0


def cmd_video(args) -> int:
    p = load_profile(args)
    plan = content.video_plan(args.topic, p, minutes=args.minutes, link=args.link)
    print("%s (about %d minutes, %d spoken words, place: %s)" % (plan["titles"][0], plan["minutes"], plan["words"], plan["place"]))
    print("Alternate titles: %s" % "; ".join(plan["titles"][1:]))
    for n in plan.get("care_notes") or []:
        print("Care: %s" % n)
    print("Figures to source before they are said: %d. Shorts it should yield: %d." % (len(plan["figures"]), len(plan["shorts"])))
    for x in plan.get("needs") or []:
        print("Needs: %s" % x)
    blocks = print_checks(plan["checks"])
    path = out_dir(args) / ("video_plan_%s.md" % slug(plan["subject"] + " " + plan["place"]))
    path.write_text(content.video_markdown(plan), encoding="utf-8")
    path.with_suffix(".json").write_text(json.dumps(plan, indent=1, default=str), encoding="utf-8")
    print("Plan (outline, run of show, shot list, packaging): %s" % path)
    return 1 if blocks else 0


def _captions(path: str):
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return content.parse_captions(text)


def cmd_cuts(args) -> int:
    p = load_profile(args)
    cues, plain = _captions(args.captions)
    if not cues:
        die("%s has no timestamps. Export the captions as SRT or VTT (YouTube Studio, Subtitles, Download) so the "
            "clips get in and out times." % args.captions)
    res = content.shorts_from_cues(cues, p, top=args.top, place=args.place)
    out = out_dir(args) / ("shorts_%s" % slug(Path(args.captions).stem))
    out.mkdir(parents=True, exist_ok=True)
    print("%d Shorts found in %.0f seconds of talk (place: %s):" % (len(res["clips"]), res["seconds"], res["place"]))
    for c in res["clips"]:
        srt = out / ("clip_%02d.srt" % c["n"])
        srt.write_text(c["srt"], encoding="utf-8")
        print("  %d. %s to %s (%.0f s): %s" % (c["n"], content.stamp(c["start"]), content.stamp(c["end"]),
                                               c["seconds"], c["hook"]))
        for x in c["hook_checks"] + c["srt_problems"]:
            print("     fix: %s" % x)
    print("Filler words an editor may cut: %d (%d certain, the rest are often real words)."
          % (len(res["fillers"]), res["fillers_certain"]))
    (out / "cut_plan.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print("Cut plan and one SRT per clip: %s" % out)
    print("A person cuts the clips, checks every frame for house numbers, signs and documents, and posts them.")
    return 0


def cmd_metadata(args) -> int:
    p = load_profile(args)
    text = Path(args.captions).read_text(encoding="utf-8", errors="replace")
    meta = content.metadata_from_transcript(text, p, topic=args.topic, link=args.link)
    print("Titles (pick one, keep two as alternates):")
    for t in meta["titles"]:
        print("  %s" % t)
    print("Description:\n%s" % meta["description"])
    print("Tags: %s" % ", ".join(meta["tags"]))
    th = meta["thumbnail"]
    print("Thumbnail: %s (options: %s). %s" % (th.get("text") or "pick from the options", ", ".join(th["text_options"]), th["face"]))
    for n in meta.get("notes") or []:
        print("Note: %s" % n)
    blocks = print_checks(meta["checks"])
    path = out_dir(args) / ("youtube_metadata_%s.json" % slug(Path(args.captions).stem))
    path.write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")
    print("Saved: %s" % path)
    return 1 if blocks else 0


def _existing(folder: str | None) -> dict:
    pages = {}
    if not folder:
        return pages
    for f in sorted(Path(folder).iterdir()):
        if f.suffix.lower() in (".html", ".htm", ".txt", ".md"):
            pages[f.name] = visible_text(f.read_text(encoding="utf-8", errors="replace"), f.name)
    return pages


def cmd_page(args) -> int:
    p = load_profile(args)
    existing = _existing(args.existing)
    kw = {"threshold": args.threshold} if args.threshold else {}
    res = content.page_draft(args.topic, p, existing, local_notes=args.note or [], **kw)
    r = res["review"]
    print("%s (%s page, place: %s): %s" % (res["page"]["h1"], res["kind"], res["place"],
                                            "refused" if res["refused"] else r["verdict"]))
    if res["refused"]:
        print("  Why: %s" % res["refused"])
    print("  %d words, %d local fact slots to fill, compared with %d existing page(s)" % (r["words"], r["slots"], r["compared"]))
    for x in res.get("needs") or []:
        print("  Needs: %s" % x)
    for x in res.get("notes") or []:
        print("  Note: %s" % x)
    blocks = print_checks(res["checks"])
    base = out_dir(args) / ("page_%s" % slug(res["topic_id"] + " " + res["place"]))
    base.with_suffix(".md").write_text(res["markdown"], encoding="utf-8")
    base.with_suffix(".html").write_text(res["html"], encoding="utf-8")
    base.with_suffix(".json").write_text(json.dumps({k: v for k, v in res.items() if k not in ("markdown", "html")},
                                                    indent=1, default=str), encoding="utf-8")
    print("Draft: %s (and .html with the structured data, .json)" % base.with_suffix(".md"))
    print("A real person fills every [local fact] from its source, edits, signs and publishes it.")
    return 1 if (res["refused"] or blocks) else 0


def cmd_landing_score(args) -> int:
    p = load_profile(args)
    if not (args.file or args.url):
        die("pass --file page.html or --url https://...")
    html, url = read_page(args.url or args.file)
    thank = read_page(args.thank_you)[0] if args.thank_you else ""
    r = landing.score(html, url or (args.file or ""), p, ad_text=args.ad_text, thank_you=visible_text(thank, "x.html") if thank else "",
                      facts=content.facts_of(p))
    md = landing.score_markdown(r)
    print(md)
    path = out_dir(args) / ("landing_score_%s.md" % slug(Path(args.file).stem if args.file else url))
    path.write_text(md, encoding="utf-8")
    print("Saved: %s" % path)
    return 0


def cmd_landing_brief(args) -> int:
    p = load_profile(args)
    b = landing.brief(args.topic, p, keyword=args.keyword, url=args.url, facts=content.facts_of(p), avatar=args.avatar)
    md = landing.brief_markdown(b)
    print(md)
    path = out_dir(args) / ("landing_brief_%s.md" % slug(args.topic))
    path.write_bytes(md.encode("utf-8"))
    print("Saved: %s" % path)
    return 0


def _anthropic_writer(model: str, key: str):
    """A writer for the blog post on your own model (the Messages API over plain HTTP, no SDK). It returns the JSON
    the post asks for; every line it writes is still held to the facts check and the copy rules."""
    import re
    import urllib.request

    def write(system: str, user: str):
        body = {"model": model, "max_tokens": 6000, "system": system + "\nReturn JSON only, no prose.",
                "messages": [{"role": "user", "content": user}]}
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode("utf-8"),
                                     headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                              "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            resp = json.loads(r.read())
        text = "".join(b.get("text") or "" for b in resp.get("content") or [] if b.get("type") == "text")
        m = re.search(r"\{.*\}", text, re.S)
        try:
            return (json.loads(m.group(0)) if m else None), 0.0
        except ValueError:
            return None, 0.0
    return write


def cmd_blog(args) -> int:
    from inbound import videoblog
    p = load_profile(args)
    text = Path(args.captions).read_text(encoding="utf-8", errors="replace")
    writer, mode = None, "assembled from the captions (no model)"
    if args.draft:
        key, model = os.environ.get("ANTHROPIC_API_KEY") or "", args.model or os.environ.get("ANTHROPIC_MODEL") or ""
        if key and model:
            writer, mode = _anthropic_writer(model, key), "drafted by %s and checked" % model
        else:
            print("Note: --draft needs ANTHROPIC_API_KEY and a model (--model or ANTHROPIC_MODEL); assembling the post "
                  "from the captions instead.\n")
    have = []
    others = _existing(args.existing)
    notes = Path(args.notes).read_text(encoding="utf-8", errors="replace") if args.notes else ""
    bfacts, bstory = [], ""
    if args.brief:
        try:
            from inbound import brief
        except ImportError as exc:
            _missing(exc, "brief")
        try:
            b = json.loads(Path(args.brief).read_text(encoding="utf-8"))
        except ValueError as exc:
            die("%s is not the brief.json the brief command writes: %s" % (args.brief, exc))
        bfacts, bstory = brief.facts(b), brief.story(b)
    a = videoblog.article(text, p, title=args.title, video_url=args.video, keyword=args.keyword, avatar=args.avatar,
                          published=args.published, duration=args.duration,
                          chapters=videoblog.parse_chapters(args.chapters) or None, local_facts=args.fact or [],
                          writer=writer, other_posts=others, have=have, notes=notes, brief_facts=bfacts,
                          brief_story=bstory)
    pk = videoblog.pack(a, text, p, have=have)
    print("%s (%d words, %d sections, %d questions answered, %s)" % (a["h1"], a["word_count"], len(a["sections"]),
                                                                    len(a["faq"]), mode if a["source"] != "template"
                                                                    else "assembled from the captions"))
    print("SEO title: %s\nMeta description: %s\nKeyword: %s (avatar: %s)" % (a["seo_title"], a["meta_description"],
                                                                           a["keyword"], a["avatar"]))
    for x in a["blocking"]:
        print("  BLOCK, fix before it goes up: %s" % x)
    for x in [y for y in a["problems"] if y not in a["blocking"]]:
        print("  to make it better: %s" % x)
    for x in a["warnings"]:
        print("  for a person to read: %s" % x)
    for n in a.get("notes") or []:
        print("Note: %s" % n)
    out = out_dir(args)
    base = out / ("blog_%s" % a["slug"])
    base.with_suffix(".md").write_text(videoblog.markdown(a), encoding="utf-8")
    base.with_suffix(".html").write_text(videoblog.html(a), encoding="utf-8")
    (out / ("blog_%s_preview.html" % a["slug"])).write_text(videoblog.html(a, standalone=True), encoding="utf-8")
    (out / ("blog_%s_schema.json" % a["slug"])).write_text(json.dumps(a["schema"], indent=1), encoding="utf-8")
    (out / ("blog_%s_pack.md" % a["slug"])).write_text(videoblog.pack_markdown(a, pk), encoding="utf-8")
    base.with_suffix(".json").write_text(json.dumps({"article": videoblog.public(a), "pack": pk}, indent=1, default=str),
                                         encoding="utf-8")
    print("Post: %s (paste the .html into your site's editor; the structured data rides at its end)" % base.with_suffix(".md"))
    if args.astro:
        site_file = out / ("blog_%s_site.md" % a["slug"])
        site_file.write_text(videoblog.astro(a, p), encoding="utf-8")
        print("Astro post: %s (for a blog whose collection has a video block: the layout plays the video under the "
              "headline; copy it into src/content/blog as %s.md)" % (site_file, a["slug"]))
        if a.get("video_id") and not a.get("duration"):
            print("  to fix before it goes up: the video's length is missing; give --duration from YouTube Studio")
    print("The pieces around it (Business Profile post, three captions, newsletter, Shorts, YouTube first line): %s"
          % (out / ("blog_%s_pack.md" % a["slug"])))
    print("A real person reads it, adds a featured image and publishes it.")
    return 1 if a["blocking"] else 0


def cmd_check(args) -> int:
    p = load_profile(args)
    text = Path(args.file).read_text(encoding="utf-8") if args.file else (args.text or "")
    if not text.strip():
        die("pass --text or --file")
    if args.channel == "landing_page":
        findings = content.page_findings(text, facts=content.facts_of(p))
    else:
        findings = compliance.check(text, args.channel, facts=content.facts_of(p))
    print("%s check:" % args.channel)
    if not findings:
        print("  clean: no rule broken")
    for f in findings:
        print("  %s" % f)
    return 1 if compliance.blocking(findings) else 0


def _missing(exc: ImportError, name: str):
    """A plain message for an engine module this copy of the skill cannot load."""
    if getattr(exc, "name", "") == "requests":
        die("this command needs the requests package: pip install requests")
    die("this copy of the skill has no inbound/%s.py; install the current version of the skill" % name)


def _site_pages(args, p: dict, max_pages: int) -> tuple[list[dict], str]:
    """The business's own pages: --site, else the profile's business.site, read on one host with robots.txt obeyed.
    --no-crawl skips it, and the invented example business is never read (its site is not real)."""
    site = (getattr(args, "site", "") or "").strip()
    if getattr(args, "no_crawl", False):
        return [], "the site was not read (--no-crawl)"
    if not site and p["business"].get("example"):
        return [], "the example business has no real site to read"
    site = site or str(p["business"].get("site") or "").strip()
    if not site:
        return [], "no site was read (pass --site or set business.site)"
    try:
        from inbound import siteaudit
    except ImportError as exc:
        if getattr(exc, "name", "") == "requests":
            return [], "the site was not read: pip install requests"
        return [], "this copy of the skill cannot read a site (no inbound/siteaudit.py); update the skill"
    try:
        got = siteaudit.crawl(site, max_pages=max(1, min(int(max_pages), 200)), profile=p)
    except Exception as exc:  # noqa: BLE001  (an unreachable site leaves the profile's facts standing)
        return [], "the site could not be read (%s)" % str(exc)[:160]
    pages = got.get("pages") or []
    return pages, "read %d page%s of %s" % (len(pages), "" if len(pages) == 1 else "s", site)


def owner_lines(args) -> list[str]:
    """The owner's own lines from --fact (repeatable) and --facts-file (one per line; "Story:" marks a story)."""
    lines = [str(x) for x in (getattr(args, "fact", None) or []) if str(x).strip()]
    if getattr(args, "facts_file", None):
        lines += [x for x in Path(args.facts_file).read_text(encoding="utf-8").splitlines() if x.strip()]
    return lines


def cmd_brief(args) -> int:
    try:
        from inbound import brief
    except ImportError as exc:
        _missing(exc, "brief")
    p = load_profile(args)
    pages, crawl_note = _site_pages(args, p, args.max_pages)
    b = brief.build(p, pages=pages or None, answers=owner_lines(args))
    md = brief.markdown(b)
    print(md)
    print("In short:")
    for line in brief.summary_lines(b):
        print("  %s" % line)
    if crawl_note:
        print("Site: %s." % crawl_note.rstrip("."))
    for n in b.get("notes") or []:
        print("Left out: %s" % n)
    out = out_dir(args)
    (out / "brief.md").write_bytes(md.encode("utf-8"))
    public = {k: v for k, v in b.items() if not k.startswith("_")}
    (out / "brief.json").write_bytes((json.dumps(public, indent=1, default=str) + "\n").encode("utf-8"))
    print("Brief: %s (and brief.json). Paste the part a job needs into your drafting prompt; nothing here was "
          "invented, and every question in it is one only you can answer." % (out / "brief.md"))
    return 0


def _serp_client(out: Path, cap: int):
    """A SerpApi client on SERPAPI_KEY that pays for at most `cap` searches this run (answers cached three days in
    the output folder, so a re-run within them pays nothing), or None without a key."""
    key = (os.environ.get("SERPAPI_KEY") or "").strip()
    if not key:
        return None
    try:
        from inbound import serp as serp_mod
    except ImportError as exc:
        _missing(exc, "serp")
    used = {"n": 0}

    def on_search(engine: str, usd: float) -> None:
        if used["n"] >= cap:
            raise serp_mod.SearchBudget("this run's %d SerpApi searches are used" % cap)
        used["n"] += 1
    return serp_mod.SerpApi(key, cache_dir=out / "serp_cache", cache_hours=72, on_search=on_search)


def cmd_keywords(args) -> int:
    try:
        from inbound import fanout
    except ImportError as exc:
        _missing(exc, "fanout")
    try:
        from inbound import dataforseo
    except ImportError as exc:
        _missing(exc, "dataforseo")
    p = load_profile(args)
    checks = max(0, min(int(args.max_serp_checks), 25))
    dfs_on = dataforseo.ready()
    est = fanout.estimate(checks, dataforseo_on=dfs_on)
    if args.quote:
        print("A keyword map with %s would cost %s." % ("DataForSEO" if dfs_on else "SerpApi only", est["text"]))
        print("Nothing was searched or spent. Run it again without --quote to build the map.")
        return 0
    out = out_dir(args)
    client = dataforseo.client(max_usd=max(0.0, float(args.max_usd))) if dfs_on else None
    serp = _serp_client(out, fanout.HEAD_SEARCHES + fanout.MAX_AUTOCOMPLETE + checks)
    limit = args.max_pages or int(((p.get("links") or {}).get("max_pages")) or fanout.MAX_PAGES)
    pages, crawl_note = _site_pages(args, p, limit)
    rows = gsc_rows(args.gsc_csv) if args.gsc_csv else []
    result = fanout.build(p, client=client, serp=serp, pages=pages, gsc_rows=rows, max_serp_checks=checks,
                          earlier=_existing(args.existing))
    extra = [crawl_note] if crawl_note and not pages else []
    if not args.gsc_csv:
        extra.append("no Search Console export was given, so no search here carries Search Console impressions "
                     "(pass --gsc-csv Queries.csv)")
    if not client and serp is None:
        extra.append("neither DataForSEO nor SERPAPI_KEY is set, so no volume, autocomplete, People Also Ask or "
                     "results check ran: the map holds your seed searches with no data")
    elif not client:
        extra.append("DataForSEO is not set up (DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD), so local volumes read "
                     "no data unless Search Console shows them; connect DataForSEO to measure them")
    result["notes"] = list(result.get("notes") or []) + [n for n in extra if n not in (result.get("notes") or [])]
    for line in fanout.answer_lines(result, 12):
        print(line)
    for n in extra:
        print("Note: %s" % n)
    (out / "keyword_map.csv").write_bytes(fanout.rows_csv(result.get("rows") or []).encode("utf-8"))
    (out / "keyword_map.md").write_bytes(fanout.markdown(result, p["business"].get("name", "")).encode("utf-8"))
    (out / "keyword_map.json").write_bytes((json.dumps(result, indent=1, default=str) + "\n").encode("utf-8"))
    print("Keyword map: %s (and keyword_map.md, keyword_map.json). A page is worth building only when it says "
          "build it; a person writes and publishes every page." % (out / "keyword_map.csv"))
    return 0


# ---------------------------------------------------------------------- argument parsing
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--profile", help="your business profile JSON (default: the file INBOUND_PROFILE names)")
    common.add_argument("--example", action="store_true", help="use the invented example business")
    common.add_argument("--out", help="folder for written files (default ~/SiftStack/inbound/content)")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", parents=[common], help="what the profile allows")
    c = sub.add_parser("calendar", parents=[common], help="the next weeks of videos, Shorts, posts and pages")
    c.add_argument("--weeks", type=int, default=4)
    c.add_argument("--gsc-csv", help="Search Console Performance export (Queries.csv) to pick topics from")
    c.add_argument("--start", help="first Monday, YYYY-MM-DD (default: next Monday)")
    v = sub.add_parser("video", parents=[common], help="one video planned end to end")
    v.add_argument("--topic", required=True, help='for example "how probate works in Knox County"')
    v.add_argument("--minutes", type=int, default=8, help="6 to 12")
    v.add_argument("--link", default=None, help="the offer page the description links (default business.site)")
    cu = sub.add_parser("cuts", parents=[common], help="the Shorts in a finished video, from its captions")
    cu.add_argument("--captions", required=True, help="SRT, VTT or SBV captions")
    cu.add_argument("--top", type=int, default=6)
    cu.add_argument("--place", default="", help="the place the clips' copy names (default: the one said most)")
    m = sub.add_parser("metadata", parents=[common], help="titles, description, chapters and tags from captions")
    m.add_argument("--captions", required=True, help="SRT, VTT, SBV or a plain transcript (no chapters without times)")
    m.add_argument("--topic", default="")
    m.add_argument("--link", default=None)
    pg = sub.add_parser("page", parents=[common], help="a local page draft, refused if it is a doorway")
    pg.add_argument("--topic", required=True, help='for example "sell an inherited house in Knox County"')
    pg.add_argument("--existing", help="folder of the site's pages (html, txt or md) to compare against")
    pg.add_argument("--note", action="append", help="a real local fact you can source (repeat it)")
    pg.add_argument("--threshold", type=float, default=0.0, help="similarity that counts as a doorway (default 0.6)")
    ls = sub.add_parser("landing-score", parents=[common], help="score a seller landing page on the 100-point rubric")
    ls.add_argument("--file")
    ls.add_argument("--url")
    ls.add_argument("--ad-text", default="", help="the ad that sends people here (for message match)")
    ls.add_argument("--thank-you", help="the thank-you page (file or URL)")
    lb = sub.add_parser("landing-brief", parents=[common], help="plan a new seller landing page")
    lb.add_argument("--topic", required=True)
    lb.add_argument("--keyword", default="")
    lb.add_argument("--url", default="")
    lb.add_argument("--avatar", default="", help="the seller avatar the page is for (inherited, rental, needs work, empty, moving, co-owned, a date); also read from the topic or an a= in the URL")
    bl = sub.add_parser("blog", parents=[common], help="a blog post from a video's captions, and the pieces around it")
    bl.add_argument("--captions", required=True, help="the video's captions or transcript (VTT, SRT, SBV or TXT)")
    bl.add_argument("--video", default="", help="the YouTube link (for the embed and the structured data)")
    bl.add_argument("--keyword", default="", help="the search the post targets (default: read from the video)")
    bl.add_argument("--avatar", default="", help="the seller avatar (inherited, repairs, landlord, vacant, moving, "
                                                 "coowned, deadline)")
    bl.add_argument("--title", default="", help="the post's H1 (default: from the topic and the place)")
    bl.add_argument("--published", default="", help="the video's upload date, YYYY-MM-DD")
    bl.add_argument("--duration", default="", help="the video's length from YouTube Studio (8:31 or PT8M31S)")
    bl.add_argument("--chapters", default="", help="the video's chapters as in its YouTube description "
                                                    "(\"0:00 Intro | 1:35 Who signs\")")
    bl.add_argument("--astro", action="store_true", help="also write the post for an Astro blog that plays the video "
                                                         "(a video block in its frontmatter)")
    bl.add_argument("--fact", action="append", help="a real local fact you can source (repeat it)")
    bl.add_argument("--existing", help="folder of your other posts (html, txt or md) for the doorway check")
    bl.add_argument("--notes", help='a text file of your notes on the video: "Fact: ..." lines the post may state '
                                    'and a "Story: ..." line for the first-hand story')
    bl.add_argument("--brief", help="the brief.json the brief command wrote (its facts and story ground the post)")
    bl.add_argument("--draft", action="store_true", help="let your model draft it (needs ANTHROPIC_API_KEY and a model)")
    bl.add_argument("--model", default="", help="the model --draft uses (default ANTHROPIC_MODEL)")
    k = sub.add_parser("check", parents=[common], help="check a title, post or page copy against the rules")
    k.add_argument("--channel", choices=CHANNELS, default="video_title")
    k.add_argument("--text", default="")
    k.add_argument("--file")
    site = argparse.ArgumentParser(add_help=False)
    site.add_argument("--site", default="", help="your website to read (default: business.site in the profile)")
    site.add_argument("--no-crawl", action="store_true", help="do not read the site")
    br = sub.add_parser("brief", parents=[common, site], help="the business brief every draft should read")
    br.add_argument("--fact", action="append", help='a true line in your own words, e.g. "We have bought 40 houses '
                                                     'since 2019" or "Story: ..." (repeat it)')
    br.add_argument("--facts-file", help="a text file of your lines, one per line")
    br.add_argument("--max-pages", type=int, default=15, help="pages of your site to read (default 15)")
    kw = sub.add_parser("keywords", parents=[common, site], help="the keyword map: which seller pages to build")
    kw.add_argument("--max-serp-checks", type=int, default=10, help="organic searches for the results test "
                                                                    "(default 10, at most 25)")
    kw.add_argument("--max-usd", type=float, default=1.00, help="the DataForSEO limit for this run (default 1.00)")
    kw.add_argument("--gsc-csv", help="Search Console Performance export (Queries.csv) for impressions and pages")
    kw.add_argument("--existing", help="folder of page drafts not yet on the site (html, txt or md)")
    kw.add_argument("--max-pages", type=int, default=0, help="pages of your site to read (default links.max_pages "
                                                             "or 60)")
    kw.add_argument("--quote", action="store_true", help="say what the map would cost and stop (spends nothing)")
    return ap


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    return {"doctor": cmd_doctor, "calendar": cmd_calendar, "video": cmd_video, "cuts": cmd_cuts,
            "metadata": cmd_metadata, "page": cmd_page, "landing-score": cmd_landing_score,
            "landing-brief": cmd_landing_brief, "blog": cmd_blog, "check": cmd_check, "brief": cmd_brief,
            "keywords": cmd_keywords}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
