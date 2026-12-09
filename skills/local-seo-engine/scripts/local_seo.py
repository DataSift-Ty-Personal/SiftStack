#!/usr/bin/env python3
"""Local SEO checks for a company that buys houses: site audit, structured data, name, address and phone
(NAP) consistency, citations, reviews, location pages, AI answer visibility and Business Profile copy.

    python local_seo.py doctor --example
    python local_seo.py audit --profile me.json [--site https://www.example.com] [--max-pages 60]
    python local_seo.py audit --profile me.json --file saved_page.html
    python local_seo.py schema --profile me.json [--save schema.html] [--check https://www.example.com/]
    python local_seo.py nap --profile me.json [--listings listings.csv]
    python local_seo.py citations --profile me.json [--commit]
    python local_seo.py reviews --profile me.json [--file reviews.csv] [--fetch --pages 1 --commit]
    python local_seo.py reviews --profile me.json --check-reply "Thank you, Pat."
    python local_seo.py pages --profile me.json --files knoxville.html maryville.html
    python local_seo.py aivis --profile me.json [--engines ai_mode,model] [--commit]
    python local_seo.py check --profile me.json --channel gbp_post --text "What a cash offer is"
    python local_seo.py links queries --profile me.json
    python local_seo.py links prospects --profile me.json [--kinds partner,resource_page] [--commit]
    python local_seo.py links prospects --profile me.json --cited ai_cited_pages_<stamp>.csv --no-search
    python local_seo.py links drafts --profile me.json --prospects link_prospects_<stamp>.json [--picks 1,3-5]
    python local_seo.py links check --profile me.json --file my_email.txt [--page their_page.html]
    python local_seo.py tuneup https://www.example.com/sell-my-house --profile me.json [--keyword "sell my house fast"]
    python local_seo.py internal-links [https://www.example.com] --profile me.json [--max-pages 60]
    python local_seo.py cannibal --profile me.json --csv query_and_page.csv [--crawl site_audit_<stamp>.json]

Only four things here spend money: citations, reviews --fetch, aivis and links prospects. Each prints what
it would spend and stops unless --commit is given. Nothing posts, replies, edits a Business Profile or sends a
message or an email. The site audit reads public pages from your own site, politely, and obeys robots.txt;
links prospects reads each prospect page once, with an honest user agent. tuneup (one page against the rules
for its type and main keyword), internal-links (the orphan pages and the links worth adding, with the exact
words) and cannibal (searches two of your pages split, each turned into a decision) are free and change nothing.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
EXAMPLE = SKILL_DIR / "data" / "example_profile.json"
sys.path.insert(0, str(HERE))

from inbound import aivis, citations, compliance, nap, pagecheck, reviews, schema_ld, siteaudit  # noqa: E402
from inbound import serp as serp_mod  # noqa: E402
from inbound.serp import SearchBudget, SearchError, SerpApi  # noqa: E402

AREA = "local_seo"
DEFAULT_MODEL = "openai/gpt-6.1-terra:online"
CHANNELS = ("gbp_post", "gbp_description", "gbp_name", "review_reply", "review_request", "testimonial",
            "landing_page", "social_post")


# ---------------------------------------------------------------------- plumbing every command shares
def die(msg: str, code: int = 2):
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def load_env_file() -> None:
    """A .env in the current folder fills keys the shell has not set. Values are never printed."""
    f = Path.cwd() / ".env"
    if not f.is_file():
        return
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k.startswith("export "):
            k = k[7:].strip()
        v = v.strip().strip('"').strip("'")
        if k and v:
            os.environ.setdefault(k, v)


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
        die("%s has no business.name; every check needs the business's real name" % path)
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


def cache_dir() -> Path:
    return Path(os.environ.get("INBOUND_CACHE") or (Path.home() / "SiftStack" / "cache" / "serpapi")).expanduser()


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def save_json(path: Path, obj) -> Path:
    path.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return path


def search_price() -> float:
    return float(os.environ.get("SERPAPI_USD") or serp_mod.USD_PER_SEARCH)


def gate(args, searches: int, what: str) -> bool:
    """Print what a paid step would spend. True only with --commit and a key."""
    each = search_price()
    print("%s: up to %d SerpApi searches, about $%.2f at $%.3f a search (SERPAPI_USD sets the price)."
          % (what, searches, searches * each, each))
    has_key = bool(os.environ.get("SERPAPI_KEY"))
    if not args.commit:
        print("Nothing was searched. Add --commit to run it%s." % ("" if has_key else
                                                                 " (and set SERPAPI_KEY first, from serpapi.com)"))
        return False
    if not has_key:
        die("SERPAPI_KEY is not set. Get a key at serpapi.com, export it (or put it in a .env in this folder) "
            "and run again.")
    return True


def serp_client(max_searches: int) -> SerpApi:
    """A SerpApi client that refuses search number max_searches + 1, so a run never spends past its quote.
    Answers are cached on disk, so a re-run of the same search is free."""
    used = [0]

    def on_search(engine: str, usd: float) -> None:
        if used[0] >= max_searches:
            raise SearchBudget("reached the %d searches this run was quoted (--max-searches raises it)" % max_searches)
        used[0] += 1
    return SerpApi(cache_dir=cache_dir(), on_search=on_search)


def read_text_arg(args) -> str:
    if getattr(args, "file", None):
        return Path(args.file).read_text(encoding="utf-8")
    return getattr(args, "text", "") or ""


def fetch(url: str) -> tuple[int, str]:
    import requests
    r = requests.get(url, timeout=25, headers={"User-Agent": siteaudit.UA})
    return r.status_code, r.text


def places_of(p: dict) -> list[str]:
    area = p.get("service_area") or {}
    out = []
    for c in area.get("counties") or []:
        if c:
            out.append(c if str(c).lower().endswith("county") else "%s County" % c)
            out.append(str(c))
    out += [str(x) for x in list(area.get("cities") or []) + list(area.get("neighborhoods") or []) if x]
    seen, keep = set(), []
    for x in out:
        if x.lower() not in seen:
            seen.add(x.lower())
            keep.append(x)
    return keep


def truth_of(p: dict) -> dict:
    b = p["business"]
    addr = b.get("address") or {}
    line = ", ".join(x for x in (addr.get("street"), addr.get("city"), addr.get("state"), addr.get("zip")) if x)
    places = places_of(p) + [str(addr.get("city") or "").strip()]
    return {"name": b.get("name", ""), "phone": b.get("phone", ""), "website": b.get("site", ""),
            "address": addr.get("street", "") and line, "hide_address": bool(b.get("service_area_business", True)),
            "place_id": b.get("place_id", ""), "cid": str(b.get("cid", "") or ""),
            # A listing under a near name counts as ours only when it shows our phone, site or one of these towns.
            "places": [x for x in dict.fromkeys(places) if x]}


def show_findings(findings) -> int:
    """Print compliance findings; return how many block."""
    if not findings:
        print("  clean: no rule broken")
        return 0
    for f in findings:
        print("  %s" % f)
    return len(compliance.blocking(findings))


# ---------------------------------------------------------------------- commands
def cmd_doctor(args) -> int:
    p = load_profile(args)
    b, area = p["business"], p["service_area"]
    print("Profile: %s" % b.get("name"))
    checks = [
        ("business.site", bool(b.get("site")), "the site audit, the schema url and the AI answer check"),
        ("business.phone", bool(nap.phone_digits(b.get("phone", ""))), "NAP checks, schema telephone, the citation phone search"),
        ("business.address.city and state", bool((b.get("address") or {}).get("city")), "the schema address"),
        ("service_area.cities or counties", bool(area.get("cities") or area.get("counties")),
         "schema areaServed, location page checks, the AI answer prompts"),
        ("business.place_id or cid", bool(b.get("place_id") or b.get("cid")), "reviews --fetch (public reviews)"),
        ("business.review_link", bool(b.get("review_link")), "the review request texts"),
        ("voice.sender_first_name", bool((p.get("voice") or {}).get("sender_first_name")), "the review request signature"),
        ("competitors", bool(p.get("competitors")), "the AI answer check's 'named instead' list"),
    ]
    for name, ok, what in checks:
        print("  %-34s %-8s %s" % (name, "set" if ok else "missing", what))
    keys = [("SERPAPI_KEY", "citations, reviews --fetch, Google AI Mode answers"),
            ("OPENROUTER_API_KEY", "optional: a second answer engine (a model with web search) in aivis"),
            ("INBOUND_AIVIS_MODEL", "optional: that model's slug (default %s)" % DEFAULT_MODEL),
            ("SERPAPI_USD", "optional: your plan's price a search (default $%.2f)" % serp_mod.USD_PER_SEARCH)]
    print("Keys (values are never printed):")
    for k, what in keys:
        print("  %-20s %-8s %s" % (k, "set" if os.environ.get(k) else "not set", what))
    print("Free with no key: audit, schema, nap, pages, check, reviews --file, tuneup, internal-links, cannibal.")
    return 0


def cmd_audit(args) -> int:
    p = load_profile(args)
    out = out_dir(args)
    if args.file:
        pages = []
        for f in args.file:
            html = Path(f).read_text(encoding="utf-8", errors="replace")
            res = siteaudit.check_page(Path(f).name, 200, html, p)
            res.pop("links", None)
            res.pop("text", None)
            pages.append(res)
            print("%s: %s" % (Path(f).name, "; ".join(res["issues"]) or "no issue found"))
        path = save_json(out / ("page_checks_%s.json" % stamp()), {"pages": pages})
        print("Saved: %s" % path)
        return 0
    site = args.site or p["business"].get("site")
    if not site:
        die("no site: pass --site or set business.site in the profile")
    print("Crawling %s (up to %d pages, %.1f s apart, robots.txt obeyed)" % (site, args.max_pages, args.delay))
    audit = siteaudit.crawl(site, max_pages=args.max_pages, delay_s=args.delay, profile=p)
    print("Crawled %d pages" % audit["crawled"])
    for line in siteaudit.summary(audit, top=12):
        print("  %s" % line)
    path = save_json(out / ("site_audit_%s.json" % stamp()), audit)
    print("Full audit: %s" % path)
    return 0


def cmd_schema(args) -> int:
    p = load_profile(args)
    if args.check:
        if args.check.startswith(("http://", "https://")):
            status, html = fetch(args.check)
            if status >= 400:
                die("%s answered HTTP %s" % (args.check, status))
        else:
            html = Path(args.check).read_text(encoding="utf-8", errors="replace")
        nodes, errors = schema_ld.extract(html)
        problems = errors + schema_ld.check(nodes, p)
        print("Structured data on %s: %s" % (args.check, ", ".join(schema_ld.types_of(nodes)) or "none"))
        for x in problems:
            print("  problem: %s" % x)
        if not problems:
            print("  clean")
        return 1 if problems else 0
    node = schema_ld.business(p)
    tag = schema_ld.script_tag(node)
    problems = schema_ld.check([node], p)
    if args.save:
        Path(args.save).write_text(tag + "\n", encoding="utf-8")
        print("Wrote %s (paste it into the site's <head>, then test it in Google's Rich Results Test)" % args.save)
    else:
        print(tag)
    for x in problems:
        print("problem: %s" % x)
    return 1 if problems else 0


def _rows(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def cmd_nap(args) -> int:
    p = load_profile(args)
    t = truth_of(p)
    print("The business's own NAP, the one every listing should match:")
    print("  name     %s" % t["name"])
    print("  phone    %s (%s)" % (nap.pretty_phone(t["phone"]) or "not set", nap.e164(t["phone"]) or "no valid number"))
    print("  website  %s" % (nap.domain(t["website"]) or "not set"))
    print("  address  %s" % ("hidden (service area business): listings show the city at most" if t["hide_address"]
                             else (t["address"] or "not set")))
    if not args.listings:
        print("Pass --listings a CSV (directory, name, phone, website, address) to compare each listing.")
        return 0
    bad = 0
    for r in _rows(args.listings):
        listing = {"name": r.get("name", ""), "phone": r.get("phone", ""), "website": r.get("website", ""),
                   "address": r.get("address", "")}
        m = nap.match(listing, t)
        issues = nap.consistency(listing, t)
        bad += 1 if issues else 0
        label = r.get("directory") or r.get("source") or r.get("site") or "listing"
        verdict = "matches" if not issues else "differs: %s" % "; ".join(issues)
        print("  %-26s %s (%s)" % (label[:26], verdict, ("us, by %s" % m["by"]) if m["is_us"] else "not proven to be us"))
    print("%d listing(s) to fix" % bad)
    return 1 if bad else 0


def cmd_citations(args) -> int:
    p = load_profile(args)
    t = truth_of(p)
    dirs = [d for d in citations.DIRECTORIES if not d[1].startswith("google.com/maps")]
    phone = (not args.no_phone_search) and bool(nap.phone_digits(t["phone"]))
    n = len(dirs) + (1 if phone else 0)
    if not gate(args, args.max_searches or n, "Citation check (%d directories%s)" % (len(dirs), ", plus one phone search" if phone else "")):
        return 0
    serp = serp_client(args.max_searches or n)
    res = citations.audit(serp, t, include_phone_search=phone)
    for line in citations.summary(res):
        print("  %s" % line)
    if res.get("stopped"):
        print("  stopped early: %s" % res["stopped"])
    path = save_json(out_dir(args) / ("citations_%s.json" % stamp()), res)
    print("Saved: %s (paid %d searches, %d from cache)" % (path, serp.paid, serp.cached))
    return 0


def _load_reviews(path: str) -> list[dict]:
    if path.lower().endswith(".json"):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("reviews"), list):
            return reviews.from_serpapi(data)
        rows = data if isinstance(data, list) else []
        if rows and isinstance(rows[0], dict) and "starRating" in rows[0]:
            return reviews.from_gbp(rows)
        return [dict(r, rating=_stars(r.get("rating"))) for r in rows if isinstance(r, dict)]
    out = []
    for r in _rows(path):
        out.append({"id": r.get("id", ""), "rating": _stars(r.get("rating") or r.get("stars")),
                    "text": r.get("text") or r.get("comment") or r.get("review") or "",
                    "at": r.get("at") or r.get("date") or "", "author": r.get("author") or r.get("name") or "",
                    "reply": r.get("reply") or r.get("response") or "",
                    "replied": bool(r.get("reply") or r.get("response"))})
    return out


def _stars(v) -> int:
    s = str(v or "").strip().upper()
    if s in reviews.STARS:
        return reviews.STARS[s]
    try:
        return int(float(s))
    except ValueError:
        return 0


def _competitors(path: str) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("places"), dict):     # a saved rank grid scan
        return [v for v in data["places"].values() if isinstance(v, dict)]
    return [d for d in (data if isinstance(data, list) else []) if isinstance(d, dict)]


def cmd_reviews(args) -> int:
    p = load_profile(args)
    b = p["business"]
    sender = (p.get("voice") or {}).get("sender_first_name") or b.get("owner_first_name") or ""
    if args.check_reply is not None:
        print("Reply check:")
        problems = reviews.check_reply(args.check_reply)
        for x in problems:
            print("  problem: %s" % x)
        blocks = show_findings(compliance.check(args.check_reply, "review_reply"))
        return 1 if (problems or blocks) else 0
    if args.check_request is not None:
        print("Review request check:")
        problems = reviews.check_request(args.check_request)
        for x in problems:
            print("  problem: %s" % x)
        blocks = show_findings(compliance.check(args.check_request, "review_request"))
        return 1 if (problems or blocks) else 0
    if args.request_text:
        link = b.get("review_link") or "{link}"
        print("The same request goes to every seller after closing: no incentive, no screening, no stars asked for.")
        for i in range(len(reviews.REQUEST_TEXTS)):
            t = reviews.request_text("{first}", sender, link, i)
            bad = reviews.check_request(t)
            print("  %d. %s%s" % (i + 1, t, ("  [problem: %s]" % "; ".join(bad)) if bad else ""))
        if not b.get("review_link"):
            print("Set business.review_link (your Google review link) and {link} fills in.")
        return 0
    got: list[dict] = []
    if args.fetch:
        pid = b.get("place_id", "")
        if not pid:
            die("reviews --fetch needs business.place_id in the profile (your Google place id)")
        if not gate(args, args.pages, "Public reviews (%d page%s)" % (args.pages, "" if args.pages == 1 else "s")):
            return 0
        serp = SerpApi(cache_dir=cache_dir(), on_search=_cap(args.pages))
        token = ""
        for _ in range(args.pages):
            try:
                ans = serp.reviews(place_id=pid, next_page_token=token)
            except (SearchBudget, SearchError) as exc:
                print("  stopped: %s" % exc)
                break
            got += reviews.from_serpapi(ans)
            token = ((ans.get("serpapi_pagination") or {}).get("next_page_token") or "")
            if not token:
                break
        path = save_json(out_dir(args) / ("reviews_%s.json" % stamp()), got)
        print("Saved %d reviews: %s" % (len(got), path))
    elif args.file:
        got = _load_reviews(args.file)
    else:
        die("pass --file reviews.csv (id, rating, text, date, author, reply), --fetch --commit, --check-reply TEXT, "
            "--check-request TEXT or --request-text")
    s = reviews.stats(got, days=args.days)
    print("%d reviews, average %s, %d in the last %d days (%.1f a month), %.0f%% replied, last on %s, "
          "%d low reviews with no reply" % (s["count"], s["average"], s["recent"], args.days, s["per_month"],
                                             s["replied_share"], s["last_review"] or "never", s["unreplied_low"]))
    if args.competitors:
        for line in reviews.gap(s, _competitors(args.competitors)):
            print("  gap: %s" % line)
    todo = [r for r in got if r.get("rating") and not r.get("replied")]
    if todo:
        print("Safe reply drafts for the %d unreplied review(s) (a person edits and posts them):" % len(todo))
    for r in todo[:args.show]:
        draft = reviews.template_reply(r, sender)
        bad = reviews.check_reply(draft, r) + [str(f) for f in compliance.blocking(compliance.check(draft, "review_reply"))]
        print("  %s stars from %s: %s%s" % (r.get("rating"), reviews.first_name(r.get("author", "")) or "a reviewer",
                                           draft.replace("\n", " "), ("  [problem: %s]" % "; ".join(bad)) if bad else ""))
    return 0


def _cap(n: int):
    used = [0]

    def on_search(engine: str, usd: float) -> None:
        if used[0] >= n:
            raise SearchBudget("reached the %d searches this run was quoted" % n)
        used[0] += 1
    return on_search


def _page_text(html: str, name: str) -> str:
    if name.lower().endswith((".txt", ".md")):
        return html
    return siteaudit.parse(html).text


def cmd_pages(args) -> int:
    p = load_profile(args)
    pages: dict[str, str] = {}
    for f in args.files or []:
        pages[Path(f).name] = _page_text(Path(f).read_text(encoding="utf-8", errors="replace"), f)
    if args.dir:
        for f in sorted(Path(args.dir).iterdir()):
            if f.suffix.lower() in (".html", ".htm", ".txt", ".md"):
                pages[f.name] = _page_text(f.read_text(encoding="utf-8", errors="replace"), f.name)
    for u in args.urls or []:
        status, html = fetch(u)
        if status >= 400:
            print("  %s answered HTTP %s, left out" % (u, status))
            continue
        pages[u] = siteaudit.parse(html).text
    if len(pages) < 2:
        die("give at least two location pages (--files, --dir or --urls) so they can be compared")
    places = places_of(p)
    kw = {"threshold": args.threshold} if args.threshold else {}
    r = pagecheck.review(pages, places, **kw)
    print("%d pages: %s" % (r["pages"], r["verdict"]))
    for d in r["near_duplicates"]:
        print("  near duplicates (%.0f%% the same once place names are masked): %s and %s" % (100 * d["similarity"], d["a"], d["b"]))
    for u in r["thin"]:
        print("  thin (%d words, under %d): %s" % (r["words"][u], pagecheck.THIN_WORDS, u))
    for u in r["weak_local"]:
        print("  little that is local (%d unique local facts, needs 5): %s" % (r["facts"][u]["unique_facts"], u))
    path = save_json(out_dir(args) / ("location_pages_%s.json" % stamp()), r)
    print("Saved: %s" % path)
    return 0 if r["verdict"] == "clean" else 1


def cmd_aivis(args) -> int:
    p = load_profile(args)
    model = args.model or os.environ.get("INBOUND_AIVIS_MODEL") or DEFAULT_MODEL
    wanted = [e.strip() for e in (args.engines or "").split(",") if e.strip()]
    if not wanted:
        wanted = [e for e, k in (("ai_mode", "SERPAPI_KEY"), ("model", "OPENROUTER_API_KEY")) if os.environ.get(k)] \
            or ["ai_mode", "model"]
    engines = []
    for e in wanted:
        if e == "ai_mode":
            engines.append(aivis.GOOGLE_AI_MODE)
        elif e == "model":
            engines.append(model)
        else:
            die("unknown engine %r: use ai_mode, model or both (ai_mode,model)" % e)
    args.limit = max(1, min(aivis.MAX_PROMPTS, args.limit))
    rows = aivis.prompt_rows(p, args.limit)
    print("AI answer check: %d seller questions naming only places (never the business):" % len(rows))
    for r in rows:
        print("  - %s" % r["prompt"])
    ai_mode_n = len(rows) if aivis.GOOGLE_AI_MODE in engines else 0
    model_n = sum(len(rows) * args.runs for e in engines if e != aivis.GOOGLE_AI_MODE)
    print("Planned: %d answers (%d from Google AI Mode through SerpApi, %d from %s with web search)."
          % (ai_mode_n + model_n, ai_mode_n, model_n, model if model_n else "no model"))
    if model_n and not model.endswith(":online"):
        print("Warning: %s does not end in ':online', so its answers will not search the web." % model)
    if model_n:
        print("Model answers are billed by OpenRouter at that model's rate plus its web search fee; the run "
              "stops at $%.2f as OpenRouter reports it (--max-usd)." % args.max_usd)
    if ai_mode_n:
        go = gate(args, ai_mode_n, "Google AI Mode answers")
    else:
        go = bool(args.commit)
        if not go:
            print("Nothing was asked. Add --commit to run it.")
    if not go:
        return 0
    if model_n and not os.environ.get("OPENROUTER_API_KEY"):
        die("OPENROUTER_API_KEY is not set: drop 'model' from --engines or set the key (openrouter.ai)")
    serp = SerpApi(cache_dir=cache_dir(), on_search=_cap(max(1, ai_mode_n)))
    where = aivis.location_of(p)

    def ask(engine: str, prompt: str) -> dict:
        if engine == aivis.GOOGLE_AI_MODE:
            return aivis.ask_google_ai_mode(prompt, where, serp=serp)
        return aivis.ask_openrouter(engine, prompt)
    aivis.ASK = ask
    try:
        comps = [str(c.get("name") if isinstance(c, dict) else c) for c in p.get("competitors") or []]
        res = aivis.run(p, engines, runs=args.runs, limit=args.limit, competitors=comps, max_usd=args.max_usd)
    finally:
        aivis.ASK = None
    for line in aivis.lines(res):
        print("  %s" % line)
    s = res["summary"]
    if s.get("gaps"):
        print("Questions no answer named you in (a page that answers each is your next content):")
        for g in s["gaps"]:
            print("  - %s" % g["question"])
    when = stamp()
    path = save_json(out_dir(args) / ("ai_visibility_%s.json" % when), res)
    print("Saved: %s (spent about $%.2f)" % (path, res.get("usd") or 0))
    if s.get("cited_pages"):
        cp = out_dir(args) / ("ai_cited_pages_%s.csv" % when)
        with cp.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["url", "times cited", "questions", "engines"])
            for c in s["cited_pages"]:
                w.writerow([c["url"], c["count"], " | ".join(c["prompts"][:3]), ", ".join(c["engines"])])
        print("Pages the answers cite: %s (read them as link prospects, free: `links prospects --cited %s "
              "--no-search`)" % (cp, cp.name))
    return 0


def cmd_check(args) -> int:
    p = load_profile(args)
    text = read_text_arg(args)
    if not text.strip():
        die("pass --text or --file")
    extra = {"places": places_of(p)} if args.channel == "gbp_name" else None
    print("%s check:" % args.channel)
    blocks = show_findings(compliance.check(text, args.channel, extra=extra))
    if args.channel == "review_reply":
        for x in reviews.check_reply(text):
            print("  problem: %s" % x)
            blocks += 1
    return 1 if blocks else 0


# ---------------------------------------------------------------------- links
def _link_mods():
    """inbound.links and inbound.linkoutreach (imported here, so every other command runs without them)."""
    from inbound import linkoutreach, links
    return links, linkoutreach


def _link_assets(args, p: dict, links) -> list[dict]:
    """The pages the business can offer: the profile's links.assets, plus a JSON list from --assets."""
    extra = []
    if getattr(args, "assets", None):
        try:
            raw = json.loads(Path(args.assets).expanduser().read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            die("could not read %s: %s" % (args.assets, exc))
        extra = links.profile_assets({"links": {"assets": raw if isinstance(raw, list) else raw.get("assets", [])}})
    return links.merge_assets(links.profile_assets(p), extra)


def _links_queries(args, p: dict) -> int:
    links, _lo = _link_mods()
    kinds = [k.strip() for k in (args.kinds or "").split(",") if k.strip()] or None
    qs = links.queries(p, kinds)
    print("%d searches for link prospects (each kind 2 to 6, round robin so a short run covers every kind):" % len(qs))
    for q in qs:
        print("  %-16s %s" % (q["kind"], q["q"]))
    print("Searching is free here. `links prospects --commit` runs them through SerpApi.")
    return 0


def _cited_pages(path: str) -> list[dict]:
    """The pages AI answers cite: the CSV `aivis --commit` saves (url, times cited, questions, engines) or its JSON."""
    fp = Path(path).expanduser()
    try:
        if fp.suffix.lower() == ".json":
            d = json.loads(fp.read_text(encoding="utf-8"))
            return list((d.get("summary") or {}).get("cited_pages") or d.get("cited_pages") or [])
        with fp.open(newline="", encoding="utf-8") as f:
            return [{"url": r.get("url") or "", "count": int(r.get("times cited") or 1),
                     "prompts": [x.strip() for x in (r.get("questions") or "").split("|") if x.strip()],
                     "avatars": [], "engines": [x.strip() for x in (r.get("engines") or "").split(",") if x.strip()]}
                    for r in csv.DictReader(f)]
    except (OSError, ValueError, AttributeError) as exc:
        die("could not read %s: %s" % (path, exc))


def _sponsor_check(links, c: dict, html: str, url: str, get) -> None:
    """A local sponsor page needs a donate or sponsor page AND a public page listing its business supporters."""
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    home = "%s://%s/" % (parts.scheme or "https", parts.netloc)
    home_html = html
    if url.rstrip("/") != home.rstrip("/"):
        s1, h1, _f1, w1 = get(home)
        home_html = h1 if not w1 and s1 and s1 < 400 else ""
    s2, h2, _f2, w2 = get(home + "sitemap.xml")
    found = links.sponsor_pages(home_html, home, links.sitemap_urls(h2) if not w2 and s2 and s2 < 400 else [])
    ok = None
    if found["supporters"]:
        if found["supporters"].rstrip("/") == url.rstrip("/"):
            ok = links.supporters_listed(html, url)
        else:
            s3, h3, f3, w3 = get(found["supporters"])
            ok = bool(not w3 and s3 and s3 < 400) and links.supporters_listed(h3, f3 or found["supporters"])
    c["donate_page"], c["supporters_page"] = found["donate"], found["supporters"]
    c["excluded"] = links.sponsor_verdict(found, ok)


def _links_prospects(args, p: dict) -> int:
    links, lo = _link_mods()
    import time
    kinds = [k.strip() for k in (args.kinds or "").split(",") if k.strip()] or None
    qs = [] if args.no_search else links.queries(p, kinds)[:max(1, args.max_searches)]
    cited = _cited_pages(args.cited) if args.cited else []
    if not qs and not cited:
        die("nothing to read: pass --cited with the cited pages `aivis --commit` saved, or drop --no-search")
    if qs and not gate(args, len(qs), "Link prospects"):
        return 0
    answers = []
    if qs:
        serp = serp_client(len(qs))
        where = links.search_location(p)
        for q in qs:
            try:
                answers.append((q, serp.google(q["q"], location=where, num=10)))
            except SearchBudget as exc:
                print("stopped: %s" % exc)
                break
            except SearchError as exc:
                print("search failed (%s): %s" % (q["q"], exc))
    comps = p.get("competitors") or []
    cands, dropped = links.candidates(answers, p, competitors=comps)
    cites, cite_dirs, cite_dropped = links.citation_candidates(cited, p, competitors=comps)
    dropped += cite_dropped
    own = links.our_domain(p)
    robots: dict = {}
    today = datetime.now(timezone.utc).date()
    pages, read = 0, []

    def get(url: str):
        """One page, robots.txt obeyed (read once a site); a refused page is never fetched and never counted."""
        nonlocal pages
        status, html, final, why = links.polite_fetch(url, None, robots)
        if not why:
            pages += 1
            time.sleep(max(0.0, args.delay))
        return status, html, final, why

    for c in cands + cites:
        if pages >= args.max_pages:
            break
        status, html, final, why = get(c["url"])
        if why:
            c["fetched"], c["excluded"] = True, why
        else:
            links.screen(c, html, p, status=status, final_url=final, competitors=comps)
            if c.get("source") == "ai answers":
                links.citation_screen(c, html, p, today=today)
            if c["kind"] == "community" and not c["excluded"]:
                _sponsor_check(links, c, html, final or c["url"], get)
            if not c["excluded"] and c["kind"] in links.EMAIL_KINDS and not c["contacts"] and pages < args.max_pages:
                cp = links.contact_page(html, final or c["url"])
                if cp:
                    s2, h2, f2, w2 = get(cp)
                    if not w2 and s2 and s2 < 400:
                        for ct in links.contacts_from(h2, f2 or cp, own_domain=own):
                            ct["on_page"] = False
                            c["contacts"].append(ct)
        c.update(links.score(c, p))
        read.append(c)
    links.cap_contributors(read, taken=[], cap=max(0, args.contributors))
    offer = _link_assets(args, p, links)
    kept = links.per_domain(read)
    for c in kept:
        if not c.get("excluded"):
            c["asset"], c["needs"] = links.match_asset(c, offer, p)
        c["why"] = links.why_line(c)
    ranked = links.rank(kept)
    stamp_ = stamp()
    folder = out_dir(args)
    rows = []
    for c in ranked:
        ct = c.get("contact") or {}
        a = c.get("asset") or {}
        rows.append({"rank": c["rank"], "kind": c["kind"], "score": c["score"], "site": c["domain"],
                     "page": c.get("final_url") or c["url"], "contact": ct.get("email", ""),
                     "asset": a.get("url") or (("needs: %s" % c["needs"]) if c.get("needs") else ""), "why": c["why"],
                     "source": c.get("source") or "search", "route": links.ROUTES.get(c.get("route") or "", "")})
    csv_path = folder / ("link_prospects_%s.csv" % stamp_)
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["rank", "kind", "score", "site", "page", "contact", "asset", "why",
                                          "source", "route"])
        w.writeheader()
        w.writerows(rows)
    keep = ("rank", "kind", "partner", "url", "final_url", "domain", "title", "page_title", "h1", "text", "score",
            "excluded", "contact", "asset", "needs", "why", "source", "route", "question", "avatar", "on_it",
            "donate_page", "supporters_page")
    json_path = save_json(folder / ("link_prospects_%s.json" % stamp_), {"prospects": [{k: c.get(k) for k in keep}
                                                                                      for c in ranked]})
    workable = [c for c in ranked if not c.get("excluded")]
    print("%d prospects from %d searches and %d pages (%d left out before reading):" % (
        len(ranked), len(answers), pages, len(dropped)))
    for c in workable[:args.show]:
        print("  %2d. %3d %-16s %-32s %s" % (c["rank"], c["score"], c["kind"], c["domain"][:32],
                                            (c.get("contact") or {}).get("email") or "no address printed"))
    already = [c["domain"] for c in ranked if c.get("excluded") == "already links"]
    if already:
        print("Already linking to you: %s" % ", ".join(already[:8]))
    paid = [c["domain"] for c in workable if c["kind"] in links.PAID_KINDS]
    if paid:
        print("To price (they cost money; your call, never emailed, never a sponsorship for a link): %s"
              % ", ".join(paid[:6]))
    if cite_dirs:
        print("Directories AI answers cite (check your listing there with `citations`): %s"
              % ", ".join(sorted({c["domain"] for c in cite_dirs})[:6]))
    waits = [c["domain"] for c in ranked if str(c.get("excluded") or "").startswith("waits for next month")]
    if waits:
        print("Contributor sites past this run's %d: %s" % (args.contributors, ", ".join(waits[:6])))
    print("Saved: %s and %s" % (csv_path, json_path))
    print("Next: `links drafts --prospects %s` writes the emails (nothing is sent)." % json_path.name)
    return 0


def _links_drafts(args, p: dict) -> int:
    links, lo = _link_mods()
    if not args.prospects:
        die("pass --prospects with the JSON `links prospects` saved")
    try:
        rows = json.loads(Path(args.prospects).expanduser().read_text(encoding="utf-8")).get("prospects") or []
    except (OSError, ValueError, AttributeError) as exc:
        die("could not read %s: %s" % (args.prospects, exc))
    picks = [x.strip() for x in (args.picks or "").split(",") if x.strip()]
    if picks:
        want = set()
        for x in picks:
            if "-" in x and all(part.strip().isdigit() for part in x.split("-", 1)):
                a, b = (int(part) for part in x.split("-", 1))
                want.update(range(a, b + 1))
            elif x.isdigit():
                want.add(int(x))
        chosen = [r for r in rows if int(r.get("rank") or 0) in want or (r.get("domain") or "") in picks]
    else:
        chosen = [r for r in rows if not r.get("excluded") and r.get("kind") in links.EMAIL_KINDS
                  and r.get("contact") and r.get("asset")]
    chosen = chosen[:max(1, args.max)]
    for need in lo.ready(p):
        if "sending inboxes" not in need and "time zone" not in need:
            print("Note: %s." % need)
    out, ok = [], 0
    for r in chosen:
        if r.get("excluded") or r.get("kind") in links.PAID_KINDS or not r.get("contact") or not r.get("asset"):
            print("- %s: skipped (%s)" % (r.get("domain"), r.get("excluded") or ("costs money, your call"
                  if r.get("kind") in links.PAID_KINDS else "no address printed" if not r.get("contact")
                  else "waits for %s" % (r.get("needs") or "a page to offer"))))
            continue
        if r.get("kind") == "ai_citation" and not r.get("question"):
            print("- %s: skipped (no seller question was saved with this cited page)" % r.get("domain"))
            continue
        r = dict(r)
        if lo.copy_kind(r) == "contributor":
            r["idea"] = links.article_idea(r, p)
        line, _src, notes = lo.choose_first_line("", lo.first_line_template(r, p), r.get("page_title") or r.get("title") or "",
                                                 r.get("text") or "")
        if not line:
            print("- %s: no first line passed (%s)" % (r.get("domain"), "; ".join(notes[:2])))
            continue
        e = lo.email(r, r["asset"], line, p, r["contact"])
        bad = lo.problems(e)
        print("=" * 60)
        print("To: %s | Subject: %s%s" % (e["to"], e["subject"], ("" if not bad else " | PROBLEMS: " + "; ".join(bad[:3]))))
        print(e["body"])
        print("-- follow-up, 5 business days later --")
        print(e["followup"])
        out += ["## %s" % r.get("domain"), "To: %s" % e["to"], "Subject: %s" % e["subject"], "", e["body"], "",
                "Follow-up, 5 business days later:", "", e["followup"], ""]
        ok += 0 if bad else 1
    path = out_dir(args) / ("link_drafts_%s.md" % stamp())
    path.write_text("\n".join(["# Link outreach drafts", "", "Nothing has been sent."] + [""] + out) + "\n", encoding="utf-8")
    print("\n%d of %d drafts passed every rule. Saved: %s" % (ok, len(chosen), path))
    print("Send from inboxes kept apart from any homeowner campaign, text only, no tracking, one follow-up.")
    return 0


def _links_check(args, p: dict) -> int:
    links, lo = _link_mods()
    text = read_text_arg(args)
    if not text.strip():
        die("pass --text or --file with the email body")
    paras = [x.strip() for x in text.split("\n\n") if x.strip()]
    first = paras[1] if len(paras) > 1 else ""
    url = next((m.group(0) for m in lo.URL_RX.finditer(text)), "")
    page_title, page_text = "", ""
    if args.page:
        html = Path(args.page).expanduser().read_text(encoding="utf-8", errors="replace")
        pg = links.parse(html)
        page_title, page_text = pg.title, pg.text
    b = p["business"]
    e = {"subject": args.subject or "", "body": text, "followup": "", "first_line": first, "finding": "",
         "asset_url": args.asset_url or url, "page_title": page_title, "page_text": page_text,
         "sender": lo.sender_name(p), "business": b.get("name", ""), "site": lo.site_display(p),
         "phone": nap.phone_digits(b.get("phone", "")), "address": lo.postal_address(p)}
    bad = lo.problems(e)
    if not args.page:
        bad = [x for x in bad if not x.startswith(("the first line is not about", "the first line has a number"))]
        print("(no --page given: the first line was not checked against their page)")
    for x in bad:
        print("  problem: %s" % x)
    if not bad:
        print("  clean: every rule passed")
    return 1 if bad else 0


def cmd_links(args) -> int:
    p = load_profile(args)
    return {"queries": _links_queries, "prospects": _links_prospects, "drafts": _links_drafts,
            "check": _links_check}[args.links_cmd](args, p)


# ---------------------------------------------------------------------- page tune-up, internal links, split searches
def _page_mods():
    """inbound.onpage, inbound.linkgraph and inbound.gsc (imported here, so every other command runs without them)."""
    from inbound import gsc, linkgraph, onpage
    return onpage, linkgraph, gsc


def _own(p: dict, url: str) -> bool:
    """True on the business's own site: only there are its phone and service area held to the profile."""
    own = p["business"].get("site") or ""
    return bool(own) and nap.domain(own) == nap.domain(url)


def _root(url: str) -> str:
    from urllib.parse import urlparse
    u = urlparse(url)
    return "%s://%s/" % (u.scheme or "https", u.netloc)


def _slug(url: str) -> str:
    import re
    from urllib.parse import urlparse
    path = urlparse(url).path.strip("/") or "home"
    return re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")[:50] or "page"


def _write_rows(path: Path, rows: list[dict], fields: list[str]) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    return path


def _gsc_file(gsc, path: str) -> list[dict]:
    """A Search Console export holding the query and page columns, read into rows; what it lacks is printed."""
    try:
        raw = _rows(path)
    except OSError as exc:
        die("could not read %s: %s" % (path, exc))
    rows, problems = gsc.normalize_rows(raw)
    for x in problems:
        print("  note: %s" % x)
    return rows


def cmd_tuneup(args) -> int:
    onpage, _linkgraph, gsc = _page_mods()
    p = load_profile(args)
    url = (args.url or "").strip()
    if url.startswith("/"):
        if not p["business"].get("site"):
            die("a path needs business.site in the profile to know whose site it is")
        url = p["business"]["site"].rstrip("/") + url
    if not url.startswith(("http://", "https://")):
        die("give the page's full web address, e.g. https://www.example.com/sell-my-house")
    mine = _own(p, url)
    prof = p if mine else {}
    page = siteaudit.fetch_page(url, profile=prof)
    if page.get("blocked"):
        die("robots.txt asks crawlers not to read %s, so it was not read" % url, 1)
    if not int(page.get("status") or 0):
        die("the page could not be read (%s)" % "; ".join(page.get("issues") or [])[:160], 1)
    siblings, not_checked = [], []
    if args.max_pages > 0:
        print("Reading up to %d pages of %s for the comparisons (%.1f s apart, robots.txt obeyed)" % (
            args.max_pages, nap.domain(url), args.delay))
        try:
            siblings = siteaudit.crawl(_root(page["url"]), max_pages=args.max_pages, delay_s=args.delay, profile=prof)["pages"]
        except Exception as exc:  # noqa: BLE001  (the page is still checked; only the comparisons are lost)
            not_checked.append("the sibling pages: the short crawl did not run (%s)" % str(exc)[:80])
    else:
        not_checked.append("the sibling pages and the links in: --max-pages 0")
    rivals = []
    for u in args.rival or []:
        rp = siteaudit.fetch_page(u, profile={})
        if 0 < int(rp.get("status") or 0) < 400:
            rivals.append(rp)
        else:
            print("  the rival page %s was not read (%s), left out" % (
                u, "; ".join(rp.get("issues") or []) or "HTTP %s" % rp.get("status")))
    gsc_rows = None
    if args.gsc_csv:
        me = siteaudit.url_key(page["url"])
        gsc_rows = [r for r in _gsc_file(gsc, args.gsc_csv) if siteaudit.url_key(r.get("page") or "") == me] or None
    if not mine:
        not_checked.append("the business phone and service area: not the business's own site")
    a = onpage.audit(page, prof, keyword=args.keyword or "", gsc_rows=gsc_rows, siblings=siblings, rival_pages=rivals)
    a["not_checked"] = not_checked + a["not_checked"]
    f = a["findings"]
    print("Type: %s (%s)" % (onpage.TYPE_WORDS.get(a["type"], a["type"]), a["type_evidence"]))
    print("Main keyword: %s" % (("'%s' (from %s)" % (a["keyword"], a["keyword_source"])) if a["keyword"]
                                else "none (%s)" % a["keyword_source"]))
    if not f:
        print("Nothing to fix against the checks for its type.")
    for i, x in enumerate(f[:max(1, args.show)], 1):
        print("%2d. [%s] %s" % (i, x["severity"], x["what"]))
        print("      now:    %s" % x["current"][:160])
        print("      change: %s" % x["suggestion"][:240])
    if len(f) > max(1, args.show):
        print("And %d more in the report." % (len(f) - max(1, args.show)))
    for x in a["not_checked"]:
        print("Not checked: %s" % x)
    out = out_dir(args)
    name = "%s_%s" % (_slug(page["url"]), stamp())
    md = out / ("tuneup_%s.md" % name)
    md.write_text(onpage.report(page, f, ptype=a["type"], evidence=a["type_evidence"], keyword=a["keyword"],
                                source=a["keyword_source"], not_checked=a["not_checked"]) + "\n", encoding="utf-8")
    _write_rows(out / ("tuneup_%s.csv" % name), onpage.rows(f, page["url"]), onpage.ROW_FIELDS)
    print("Report: %s" % md)
    return 1 if any(x["severity"] == "fix first" for x in f) else 0


def cmd_internal_links(args) -> int:
    onpage, linkgraph, _gsc = _page_mods()
    p = load_profile(args)
    site = args.site or p["business"].get("site")
    if not site:
        die("no site: give the site's address or set business.site in the profile")
    mine = _own(p, site)
    prof = p if mine else {}
    print("Crawling %s (up to %d pages, %.1f s apart, robots.txt obeyed)" % (site, args.max_pages, args.delay))
    audit = siteaudit.crawl(site, max_pages=args.max_pages, delay_s=args.delay, profile=prof)
    plan = linkgraph.plan(audit["pages"], onpage.load_keyword_map() if mine else [], profile=prof)
    print("Crawled %d pages" % audit["crawled"])
    if not plan["measured"]:
        print("The crawl recorded no links (an empty site, or every page blocked), so no plan was made.")
    else:
        for line in linkgraph.lines(plan, top=max(1, args.show)):
            print("  %s" % line)
        over = plan["over_in"] + plan["over_out"]
        if over:
            print("  linked more than the caps (15 in, 8 out from the copy): %s" % ", ".join(
                onpage.path_of(u) for u in over[:8]))
    out = out_dir(args)
    s = stamp()
    links_path = _write_rows(out / ("internal_links_%s.csv" % s), plan["suggestions"], linkgraph.ROW_FIELDS)
    orphans_path = _write_rows(out / ("orphans_%s.csv" % s), linkgraph.orphan_rows(plan), linkgraph.ORPHAN_FIELDS)
    if audit["crawled"] >= args.max_pages:
        print("The crawl stopped at its limit of %d pages; pass a higher --max-pages to read the rest." % args.max_pages)
    print("Links worth adding: %s" % links_path)
    print("Orphan pages: %s" % orphans_path)
    print("Nothing was changed on the site: a person places each link in the site's editor.")
    return 0


def cmd_cannibal(args) -> int:
    _onpage, _linkgraph, gsc = _page_mods()
    p = load_profile(args)
    rows = _gsc_file(gsc, args.csv)
    if not rows:
        die("no searches were read from %s" % args.csv)
    if not any(r.get("page") for r in rows):
        die("%s holds no page column, so no split can be seen (see the note above)" % args.csv, 1)
    pages = None
    if args.crawl:
        try:
            d = json.loads(Path(args.crawl).expanduser().read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            die("could not read %s: %s" % (args.crawl, exc))
        pages = d.get("pages") if isinstance(d, dict) else None
    decisions = gsc.cannibal_decisions(rows, pages, profile=p)
    if not decisions:
        print("No search is split between two or more of your pages (counting a page at %d impressions and a search "
              "at %d)." % (gsc.MIN_PAGE_IMPR, gsc.MIN_QUERY_IMPR))
        return 0
    sure = sum(1 for d in decisions if d["sure"])
    print("%d search%s split between your pages: %d with a sure decision, %d for a person to decide." % (
        len(decisions), "" if len(decisions) == 1 else "es", sure, len(decisions) - sure))
    for d in decisions[:max(1, args.show)]:
        print("  '%s' (%d impressions): %s" % (d["query"], int(d["impressions"]),
                                               ("do this: %s" % d["fix"]) if d["sure"]
                                               else "a person decides (%s; %s)" % (d["decision"], d["evidence"])))
    path = _write_rows(out_dir(args) / ("split_searches_%s.csv" % stamp()), gsc.decision_rows(decisions),
                       gsc.DECISION_FIELDS)
    print("Every split search with its decision: %s" % path)
    return 0


# ---------------------------------------------------------------------- argument parsing
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--profile", help="your business profile JSON (default: the file INBOUND_PROFILE names)")
    common.add_argument("--example", action="store_true", help="use the invented example business")
    common.add_argument("--out", help="folder for saved results (default ~/SiftStack/inbound/local_seo)")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", parents=[common], help="what the profile and the keys allow")
    a = sub.add_parser("audit", parents=[common], help="crawl the site (free) or check saved pages")
    a.add_argument("--site", help="start URL (default business.site)")
    a.add_argument("--max-pages", type=int, default=60)
    a.add_argument("--delay", type=float, default=0.6, help="seconds between requests")
    a.add_argument("--file", nargs="+", help="check saved HTML files instead of crawling")
    s = sub.add_parser("schema", parents=[common], help="LocalBusiness JSON-LD, or check a page's markup")
    s.add_argument("--save", help="write the script tag to this file")
    s.add_argument("--check", help="a URL or a saved HTML file whose structured data to check")
    n = sub.add_parser("nap", parents=[common], help="the canonical NAP, and listings compared with it")
    n.add_argument("--listings", help="CSV: directory, name, phone, website, address")
    c = sub.add_parser("citations", parents=[common], help="directory listings found through Google (paid)")
    c.add_argument("--commit", action="store_true", help="run the searches")
    c.add_argument("--max-searches", type=int, default=0, help="stop after this many searches (default: the quote)")
    c.add_argument("--no-phone-search", action="store_true", help="skip the search for pages printing the phone")
    r = sub.add_parser("reviews", parents=[common], help="review stats, safe reply drafts and the rules")
    r.add_argument("--file", help="reviews as CSV or JSON")
    r.add_argument("--fetch", action="store_true", help="pull public reviews through SerpApi (paid)")
    r.add_argument("--pages", type=int, default=1, help="pages of reviews to fetch (one search each)")
    r.add_argument("--commit", action="store_true", help="run the fetch")
    r.add_argument("--days", type=int, default=90)
    r.add_argument("--competitors", help="JSON list of {name, rating, reviews}, or a saved rank grid scan")
    r.add_argument("--show", type=int, default=10, help="reply drafts to print")
    r.add_argument("--check-reply", help="check a drafted reply against the review rules")
    r.add_argument("--check-request", help="check a drafted review request")
    r.add_argument("--request-text", action="store_true", help="print the compliant review request texts")
    pg = sub.add_parser("pages", parents=[common], help="doorway check on city or neighborhood pages")
    pg.add_argument("--files", nargs="+", help="saved HTML, text or markdown pages")
    pg.add_argument("--dir", help="a folder of saved pages")
    pg.add_argument("--urls", nargs="+", help="live page URLs (fetched once each, free)")
    pg.add_argument("--threshold", type=float, default=0.0, help="similarity that counts as a duplicate (default 0.5)")
    v = sub.add_parser("aivis", parents=[common], help="is the business named in AI answers (paid)")
    v.add_argument("--engines", default="", help="ai_mode, model, or ai_mode,model (default: whichever keys are set)")
    v.add_argument("--model", default="", help="an OpenRouter slug ending ':online' (default INBOUND_AIVIS_MODEL, then %s)" % DEFAULT_MODEL)
    v.add_argument("--runs", type=int, default=1, help="answers per question from the model (they vary run to run)")
    v.add_argument("--limit", type=int, default=10, help="seller questions to ask (1 to 25)")
    v.add_argument("--max-usd", type=float, default=2.0)
    v.add_argument("--commit", action="store_true", help="ask the engines")
    k = sub.add_parser("check", parents=[common], help="check Business Profile or review copy against the rules")
    k.add_argument("--channel", choices=CHANNELS, default="gbp_post")
    k.add_argument("--text", default="")
    k.add_argument("--file", help="read the text from this file")
    lk = sub.add_parser("links", help="link building: prospects, drafts and the copy rules (nothing is sent)")
    lsub = lk.add_subparsers(dest="links_cmd", required=True)
    lq = lsub.add_parser("queries", parents=[common], help="the searches each kind of prospect uses (free)")
    lq.add_argument("--kinds", default="", help="comma list, e.g. partner,resource_page (default: every kind)")
    lp = lsub.add_parser("prospects", parents=[common], help="find, read and score link prospects (searches are paid)")
    lp.add_argument("--kinds", default="", help="comma list of kinds (default: every kind)")
    lp.add_argument("--max-searches", type=int, default=30)
    lp.add_argument("--max-pages", type=int, default=60, help="page reads, free and polite")
    lp.add_argument("--delay", type=float, default=0.6, help="seconds between page reads")
    lp.add_argument("--assets", help="JSON list of your published pages: url, title, kind, topics, avatar")
    lp.add_argument("--show", type=int, default=15)
    lp.add_argument("--cited", help="the pages AI answers cite: the CSV or JSON `aivis --commit` saved (read free)")
    lp.add_argument("--no-search", action="store_true", help="read only the --cited pages (no paid searches)")
    lp.add_argument("--contributors", type=int, default=2, help="new contributor sites kept a run (default 2)")
    lp.add_argument("--commit", action="store_true", help="run the searches")
    ld = lsub.add_parser("drafts", parents=[common], help="emails for chosen prospects, checked, never sent")
    ld.add_argument("--prospects", help="the JSON `links prospects` saved")
    ld.add_argument("--picks", default="", help="ranks or sites, e.g. 1,3-5 or sample-estate-law.example.net")
    ld.add_argument("--max", type=int, default=10)
    lc = lsub.add_parser("check", parents=[common], help="check a link email against the copy rules")
    lc.add_argument("--text", default="")
    lc.add_argument("--file", help="read the email from this file")
    lc.add_argument("--subject", default="")
    lc.add_argument("--asset-url", default="", help="the page the email offers (default: its first link)")
    lc.add_argument("--page", help="their page, saved as HTML, for the first line's facts check")
    t = sub.add_parser("tuneup", parents=[common], help="one page against the rules for its type and main keyword (free)")
    t.add_argument("url", help="the page's address (or a path on business.site, e.g. /sell-my-house)")
    t.add_argument("--keyword", default="", help="the search the page should rank for (default: worked out, and said)")
    t.add_argument("--max-pages", type=int, default=30, help="pages of the same site read for the comparisons (0: none)")
    t.add_argument("--delay", type=float, default=0.6, help="seconds between requests")
    t.add_argument("--rival", nargs="+", help="a rival's matching page, for the 'another city' test and the word floor")
    t.add_argument("--gsc-csv", help="a Search Console export with query and page columns (for the main keyword)")
    t.add_argument("--show", type=int, default=12, help="findings to print (the report has them all)")
    il = sub.add_parser("internal-links", parents=[common], help="orphan pages and the links worth adding (free)")
    il.add_argument("site", nargs="?", help="start URL (default business.site)")
    il.add_argument("--max-pages", type=int, default=60)
    il.add_argument("--delay", type=float, default=0.6, help="seconds between requests")
    il.add_argument("--show", type=int, default=8, help="links to print (the CSV has them all)")
    cb = sub.add_parser("cannibal", parents=[common], help="searches two of your pages split, each as a decision (free)")
    cb.add_argument("--csv", required=True, help="a Search Console export holding the query and page columns")
    cb.add_argument("--crawl", help="the JSON `audit` saved, so each page is judged by what it says")
    cb.add_argument("--show", type=int, default=10, help="searches to print (the CSV has them all)")
    return ap


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_env_file()
    args = build_parser().parse_args(argv)
    return {"doctor": cmd_doctor, "audit": cmd_audit, "schema": cmd_schema, "nap": cmd_nap,
            "citations": cmd_citations, "reviews": cmd_reviews, "pages": cmd_pages, "aivis": cmd_aivis,
            "check": cmd_check, "links": cmd_links, "tuneup": cmd_tuneup, "internal-links": cmd_internal_links,
            "cannibal": cmd_cannibal}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
