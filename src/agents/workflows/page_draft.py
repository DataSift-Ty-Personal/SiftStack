"""page_draft: a local page with real local substance, or none (Remy's workflow, team/roster.yaml).

A topic in: a situation ("selling an inherited house in Blount County") or an area ("we buy houses in Maryville").
Out comes inbound/content.page_draft: the page in plain words (a headline that names the place, the steps, a
local section whose every fact is a slot naming its source until a person fills it, an honest comparison, an
FAQ, one first-person button, the Equal Housing Opportunity line), its structured data (Service, FAQPage,
BreadcrumbList), the landing page copy rules, and the doorway check.

The doorway check holds the draft against the site's own place pages (read from its sitemap, at most
INBOUND_PAGE_DRAFT_CRAWL pages, robots.txt obeyed, a few read-only GETs) and every earlier page draft. A draft that
reads as one of them with the place swapped is refused with what to do instead: add a section to that page, or
give this one enough real local facts of its own. Real facts go in the ask as lines starting "Fact:". The model
may draft the intro paragraph when it is on; it must pass the rules or the template stands, and the doorway check
runs again on the final page. A draft that passes is kept in the inbound history so the next one is held against
it. Nothing is published: a person fills the facts, reviews and publishes.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .. import config, slack, store

NAME = "page_draft"
INTRO_SYSTEM = ("You write the opening paragraph of a local page for a home buyer's website: 2 or 3 plain sentences "
                "that name the place and say what the page explains. Use only the facts given. Never say the reader is "
                "in a hard situation, never promise an outcome, no prices.")


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


BRIEF = None        # tests: a brief dict (inbound/brief.build), or a callable(profile) returning one


def local_facts(details: str) -> list[str]:
    """The real local facts a person gave in the ask: lines that start with 'Fact:' (or 'Local fact:')."""
    return [m.group(1).strip() for m in re.finditer(r"(?im)^\s*(?:local\s+)?facts?\s*:\s*(.{6,400})$", str(details or ""))]


def owner_story(p: dict, details: str = "") -> str:
    """The owner's own closing story: a 'Story:' line in the ask, else the business brief's (site_brief). '' when
    the owner has given none, and the page shows the placeholder."""
    m = re.search(r"(?im)^\s*story\s*:\s*(.{12,800})$", str(details or ""))
    if m:
        return m.group(1).strip()
    try:
        from inbound import brief
        b = (BRIEF(p) if callable(BRIEF) else BRIEF) if BRIEF is not None else brief.load(profile=p)
        return brief.story(b)
    except Exception:  # noqa: BLE001  (a brief that cannot be read never stops a page)
        return ""


def run(task: dict) -> dict:
    from inbound import content, history
    from inbound import profile as prof
    from ..autopilot import inbound_content as ic
    folder = _folder(task)
    payload = store.payload_of(task)
    topic = str((payload.get("inputs") or {}).get("topic") or "").strip()
    details = str(payload.get("details") or "")
    if not topic:
        return {"ok": False, "problem": "name the page, for example selling an inherited house in Blount County",
                "run_dir": str(folder)}
    p = ic.profile_now()
    why = ic.profile_problem(p)
    if why:
        return {"ok": False, "problem": why, "run_dir": str(folder)}
    facts = local_facts(details)
    story = owner_story(p, details)
    page_id, place = content.page_key(topic, p)
    site, site_note = ic.site_pages(p)
    earlier = ic.earlier_drafts(page_id, place)
    against = dict(site)
    against.update(earlier)
    page = content.page_draft(topic, p, against, local_notes=facts, story=story)
    base = {"run_dir": str(folder), "topic": topic, "place": place, "kind": page["kind"], "site_note": site_note,
            "compared": page["review"]["compared"], "site_pages": len(site), "earlier": len(earlier),
            "example": prof.is_example(p)}
    files = folder / "files"
    if not page["ok"]:
        (files / "page_check.json").write_text(json.dumps({"refused": page["refused"], "review": page["review"],
                                                           "checks": page["checks"]}, indent=1), encoding="utf-8")
        return dict(base, ok=False, refused=page["refused"], more_words=page["review"].get("more_words") or 0,
                    slots=[f for f, _ in page["page"]["local"]], files=["page_check.json"])
    d = ic.draft_prose(int(task["id"]), system=INTRO_SYSTEM,
                       user="Page: %s. Place: %s. Business: %s. Facts a person gave: %s. The template's intro: %s" % (
                           page["page"]["h1"], place, (p.get("business") or {}).get("name") or "the business",
                           "; ".join(facts) or "none", page["page"]["intro"]),
                       channel="landing_page", fallback=page["page"]["intro"], ground=" ".join(facts),
                       facts=content.facts_of(p), extra={"market": place}, what="page intro")
    notes = [d["why"]] if d.get("why") else []
    if d["source"] == "model":
        redraft = content.page_draft(topic, p, against, local_notes=facts, prose={"intro": d["text"]}, story=story)
        if redraft["ok"]:
            page = redraft
        else:
            notes.append("the drafted intro was set aside: %s" % (redraft["refused"] or "it broke a rule"))
    notes += page.get("notes") or []
    history.add_draft("page_draft", page["page"]["h1"], {"topic": topic, "topic_id": page["topic_id"], "place": place,
                                                         "text": page["text"], "url": page["url"], "task": int(task["id"])})
    slug = re.sub(r"[^a-z0-9]+", "-", page["page"]["h1"].lower()).strip("-")[:50] or "page"
    md, htm = "page_%s.md" % slug, "page_%s.html" % slug
    (files / md).write_text(page["markdown"], encoding="utf-8")
    (files / htm).write_text(page["html"], encoding="utf-8")
    (files / "schema.json").write_text(json.dumps(page["schema"], indent=2), encoding="utf-8")
    (files / "page_check.json").write_text(json.dumps({"review": page["review"], "checks": page["checks"],
                                                       "needs": page["needs"], "url": page["url"],
                                                       "sources": page.get("sources") or []}, indent=1),
                                           encoding="utf-8")
    checks = content.split_checks(page["checks"])
    return dict(base, ok=True, h1=page["page"]["h1"], url=page["url"], words=page["review"]["words"],
                faq=len(page["page"]["faq"]), slots=page["review"]["slots"], verdict=page["review"]["verdict"],
                schema=[n.get("@type") for n in page["schema"]], warnings=checks["warn"], needs=page["needs"],
                facts_used=len(facts), drafted=d["source"] == "model" and page["page"]["intro"] == d["text"],
                notes=notes, usd=round(float(d.get("usd") or 0), 4), questions=len(page["page"]["steps"]),
                table=bool(page["page"].get("table")), story=bool(page["page"].get("story")),
                files=[md, htm, "schema.json", "page_check.json"])


def render(task: dict, result: dict) -> str:
    links = [("%s: %s" % (n, u)) if u else n for n, u in
             [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if result.get("refused"):
        out = ["Not drafted: %s." % result["refused"].rstrip(".")]
        if result.get("slots"):
            out.append("The local facts it needs, each from its own source: %s." % "; ".join(result["slots"][:5]))
        out.append("Post real facts in this thread as lines starting with Fact: and ask again.")
        if links:
            out.append("Files: " + "; ".join(links))
        return "\n".join(out)
    if not result.get("ok"):
        return "No page draft yet: %s." % (result.get("problem") or "no reason given").rstrip(".")
    lines = ["Page draft: %s (%s page, %d words, %d FAQ, schema: %s)." % (
        result["h1"], result["kind"], result["words"], result["faq"], ", ".join(str(s) for s in result["schema"]))]
    if result["compared"]:
        lines.append("Doorway check: clean against %d page%s (%d from the site, %d earlier drafts)." % (
            result["compared"], "" if result["compared"] == 1 else "s", result["site_pages"], result["earlier"]))
    else:
        lines.append("Doorway check: nothing to hold it against yet (no place pages from the site, no earlier drafts).")
    if result.get("site_note"):
        lines.append("Note: %s." % result["site_note"].rstrip("."))
    if result.get("slots"):
        lines.append("Fill the %d local fact slots from their sources before it goes live." % result["slots"])
    if result.get("questions"):
        lines.append("Every heading is a seller's question with a two-sentence answer under it%s." % (
            ", and the page carries one comparison table" if result.get("table") else ""))
    if result.get("questions") and not result.get("story"):
        lines.append("The closing story is a placeholder until the owner gives one (a Story: line here, or to "
                     "site_brief); nothing is made up.")
    if result.get("facts_used"):
        lines.append("Used the %d facts you gave." % result["facts_used"])
    if result.get("drafted"):
        lines.append("The intro was drafted by the model and checked.")
    lines.append("Suggested address: %s. The form on it needs consent language beside the phone field." % result["url"])
    if links:
        lines.append("Files: " + "; ".join(links))
    return "\n".join(lines)
