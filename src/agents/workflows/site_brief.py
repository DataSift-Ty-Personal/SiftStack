"""site_brief: the business brief (Nova's workflow, team/roster.yaml).

Builds or updates inbound/brief.py's brief: what the business is, where it works, what a seller gets, its proof,
its voice and what it never says, every fact with its source. It reads the profile, a short crawl of the business's
own site (siteaudit.crawl, robots.txt obeyed, a few pages: home, about, contact) for plain statements (a founded
year, "family owned", the towns it buys in; never a marketing claim), and the owner's own lines in the ask:
"Fact: we have bought 140 houses since 2019" or "Story: ..." (kept with the source "owner, <date>"). A fact
without a source becomes a question for the owner.

Every model draft the inbound team makes reads the saved brief through inbound/drafts (the part that fits the
job), so this is the one place to teach the team the business. Free: it writes only the inbound history (the kv
entry "site_brief") and the run folder (brief.md, brief.json).
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import config, slack, store

NAME = "site_brief"
MAX_PAGES = 12
CRAWL = None        # tests: (profile) -> crawled pages; None reads the site with siteaudit.crawl


def _folder(task: dict) -> Path:
    d = config.RUNS_DIR / ("%s-%d" % (NAME, int(task["id"])))
    (d / "files").mkdir(parents=True, exist_ok=True)
    return d


def _pages(p: dict) -> tuple[list[dict] | None, str]:
    """(the site's pages, a note). None when the site could not be read (the saved site statements then stand)."""
    if CRAWL is not None:
        try:
            return list(CRAWL(p) or []), ""
        except Exception as exc:  # noqa: BLE001
            return None, "the site could not be read (%s), so the brief kept what it read before" % str(exc)[:120]
    site = str(((p.get("business") or {}).get("site")) or "").strip()
    if not site:
        return None, "business.site is not set in the profile, so no site pages were read"
    try:
        from inbound import siteaudit
        got = siteaudit.crawl(site, max_pages=MAX_PAGES, profile=p)
    except Exception as exc:  # noqa: BLE001  (a site that is down is said, never guessed past)
        return None, "the site could not be read (%s), so the brief kept what it read before" % str(exc)[:120]
    pages = got.get("pages") or []
    return pages, "read %d page%s of %s" % (len(pages), "" if len(pages) == 1 else "s", site)


def run(task: dict) -> dict:
    from inbound import brief
    from inbound import profile as prof
    from ..autopilot import inbound_content as ic
    folder = _folder(task)
    payload = store.payload_of(task)
    p = ic.profile_now()
    why = ic.profile_problem(p)
    if why:
        return {"ok": False, "problem": why, "run_dir": str(folder)}
    inputs = payload.get("inputs") or {}
    details = "%s\n%s" % (payload.get("details") or "", inputs.get("facts") or "")
    rec = brief.saved()
    new, notes = brief.parse_answers(details, ic.business_today())
    pages, crawl_note = _pages(p)
    answers = list(rec.get("answers") or []) + new
    b = brief.build(p, pages=pages if pages else None, answers=answers, page_facts=rec.get("page_facts") or [],
                    today=ic.business_today())
    b["notes"] = notes + [n for n in b.get("notes") or [] if n not in notes]
    brief.save(b)
    files = folder / "files"
    (files / "brief.md").write_bytes(brief.markdown(b).encode("utf-8"))
    public = {k: v for k, v in b.items() if not k.startswith("_")}
    (files / "brief.json").write_bytes((json.dumps(public, indent=1, default=str) + "\n").encode("utf-8"))
    proof = b.get("proof") or []
    return {"ok": True, "run_dir": str(folder), "files": ["brief.md", "brief.json"], "lines": brief.summary_lines(b),
            "added": len(new), "facts": sum(1 for f in proof if f.get("state") in ("confirmed", "site")),
            "to_confirm": sum(1 for f in proof if f.get("state") == "verify"), "missing": b.get("missing") or [],
            "notes": b.get("notes") or [], "crawl_note": crawl_note, "pages": len(pages or []),
            "example": prof.is_example(p)}


def render(task: dict, result: dict) -> str:
    if not result.get("ok"):
        return "No brief yet: %s." % str(result.get("problem") or "no reason given").rstrip(".")
    lines = ["Business brief saved: every draft the team writes now reads it."]
    if result.get("example"):
        lines.append("This uses the invented example business; set up the real profile before it teaches anyone.")
    lines += list(result.get("lines") or [])
    if result.get("added"):
        lines.append("Added %d fact%s from your message." % (result["added"], "" if result["added"] == 1 else "s"))
    if result.get("crawl_note"):
        lines.append("Site: %s." % result["crawl_note"].rstrip("."))
    for n in (result.get("notes") or [])[:2]:
        lines.append("Left out: %s." % str(n).rstrip("."))
    shown = [("%s: %s" % (n, u)) if u else n for n, u in
             [(n, slack.file_url(task["id"], n)) for n in result.get("files") or []]]
    if shown:
        lines.append("The brief: " + "; ".join(shown))
    return "\n".join(lines)
