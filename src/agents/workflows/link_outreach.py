"""link_outreach: a personal email drafted for each chosen link prospect, every one held to the copy rules, and
staged as one link_outreach batch that a named person releases on a live box (Scout's workflow).

The prospects come from the newest link_prospects result, chosen by rank or by site ("picks": "1, 3-5" or
"sample-estate-law.example.net"), else the best ones that can be written to now, up to max (10). Each email offers
one real, live page, opens on a line about THEIR page (the model's line when one passes every check, a facts
check included, else the plain template's), and is signed by a real person with the business, its site, its
phone, a postal address and the opt-out (inbound/linkoutreach.py). Nothing is sent from here: the batch waits
for a person to release it, and a release reaches Instantly on a live box only (agents/autopilot/inbound_links.py).
Nothing stages without named sending inboxes kept apart from the homeowner campaign, a postal address (CAN-SPAM)
and the sender's full name; the drafts are still shown.

Round 4: a page AI answers cite is written to with the copy for its route (an addition to a guide, a place on a
list, a local view for a story, or a contributor article) and names the seller question it answers; a contributor
pitch offers one useful article idea from the business's own work (the business brief's facts, when the brief
exists) and never asks for a link. At most contributor_per_month contributor pitches (2) are staged a month.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone

from ..autopilot import inbound_links as il
from ..autopilot import inbound_seo as seo
from inbound import links  # noqa: E402  (src/ is on the path; inbound_seo makes sure)
from inbound import linkoutreach as lo  # noqa: E402

NAME = "link_outreach"
MAX_DEFAULT, MAX_LIMIT = 10, 25
# What a missing setting breaks in every email. While a setting is missing nothing stages, but the drafts are
# still written and shown, so these are not counted against a draft then (the setting is said instead).
SETUP_PROBLEMS = ("it carries no postal address", "it is not signed with a real person's full name",
                  "the follow-up lacks the opt-out line, the postal address or the signature",
                  "it does not carry the business phone")
SYSTEM = ("You write the first sentence of a short, honest email from a local home buyer to the person who runs a "
          "web page. The sentence is about THEIR page: it names the page's title in double quotes, or states one "
          "specific fact printed on the page, in plain words. No praise or compliments (never great, amazing, love, "
          "helpful, valuable), no question, no link, no number that is not printed in the page text you are given. "
          "One sentence, under 30 words. Return only the sentence.")


def _short(text: str, n: int = 90) -> str:
    """A reason cut at a word, ending in "..." when it was cut."""
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."


def _said(text: str) -> str:
    return text if text.endswith((".", "...", "?", ")")) else text + "."


def _picks(rows: list[dict], picks: list[str], limit: int) -> list[dict]:
    """The prospects chosen by rank ("3", "1-4") or by site; with no picks, the best that can be written to now."""
    if not picks:
        ok = [r for r in rows if not r.get("excluded") and r.get("kind") in links.EMAIL_KINDS and r.get("contact")
              and r.get("asset")]
        return ok[:limit]
    by_rank = {int(r.get("rank") or 0): r for r in rows}
    out: list[dict] = []
    for pk in picks:
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", pk)
        if m:
            for i in range(int(m.group(1)), int(m.group(2)) + 1):
                if i in by_rank and by_rank[i] not in out:
                    out.append(by_rank[i])
        elif pk.isdigit():
            if int(pk) in by_rank and by_rank[int(pk)] not in out:
                out.append(by_rank[int(pk)])
        else:
            want = pk.lower().removeprefix("https://").removeprefix("http://").removeprefix("www.").split("/")[0]
            out += [r for r in rows if (r.get("domain") or "").lower() == want and r not in out]
    return out[:limit]


def _user(r: dict, p: dict) -> str:
    a = r.get("asset") or {}
    return ("Page title: %s\nSite: %s\nWhat the page says (an excerpt):\n%s\n\nWhy we are writing: a %s. We will "
            "offer: %s." % (lo.clean_title(r.get("page_title") or r.get("title") or ""), r.get("domain") or "",
                            (r.get("text") or r.get("snippet") or "")[:1500], links.LABEL.get(r.get("kind", ""), ""),
                            a.get("title") or a.get("url") or ""))


def _held(r: dict, led: dict, staged: set, now: datetime) -> str:
    """Why a chosen prospect gets no email now, or ''."""
    if r.get("excluded"):
        return "left out: %s" % r["excluded"]
    if r.get("kind") in links.PAID_KINDS:
        return "costs money, the owner's call (a sponsorship or membership is never asked for by email)"
    c = r.get("contact") or {}
    if not c.get("email"):
        return "no address printed on the site"
    if not r.get("asset"):
        return "waits for a page to offer: %s" % (r.get("needs") or "a fitting guide")
    if r.get("kind") == "ai_citation" and not r.get("question"):
        return "no seller question was saved with this cited page"
    if c["email"].lower() in staged:
        return "already staged in a batch"
    why = lo.email_block(led, c["email"]) or lo.domain_block(led, r.get("domain") or "", now)
    return why


def _facts() -> list[str]:
    """The business brief's facts a pitch may state (builder H's inbound.brief), or none before the brief exists."""
    try:
        from inbound import brief
        return [str(f) for f in brief.facts() or [] if str(f or "").strip()]
    except Exception:  # noqa: BLE001  (no brief module or no brief yet: the idea stands without a fact)
        return []


def _contributors_this_month(led: dict, now: datetime) -> int:
    """Contributor pitches staged or sent this calendar month, from the link ledger."""
    month = now.strftime("%Y-%m")
    n = 0
    for row in (led.get("prospects") or {}).values():
        if row.get("kind") != "contributor":
            continue
        when = str(row.get("sent") or row.get("staged_at") or "")
        if when.startswith(month) and row.get("status") in ("staged", "sent", "replied", "interested", "won", "lost",
                                                           "declined", "paid_asked", "unsubscribed", "bounced"):
            n += 1
    return n


def _item(r: dict, e: dict, line: str, source: str, p: dict) -> dict:
    a = r.get("asset") or {}
    c = r.get("contact") or {}
    market = lo.market_name(p)
    return {"email": c["email"].lower(), "name": c.get("name") or "", "role": c.get("role") or "",
            "source_url": c.get("source_url") or "", "printed": True, "prospect_id": r.get("id"),
            "domain": r.get("domain"), "kind": e["kind"], "prospect_kind": r.get("kind"), "route": r.get("route") or "",
            "question": r.get("question") or "", "idea": r.get("idea") or "",
            "page_url": r.get("final_url") or r.get("url"),
            "page_title": e["page_title"], "page_text": (r.get("text") or "")[:links.TEXT_KEEP],
            "site_name": e["variables"].get("site_name"), "asset_url": a.get("url"), "asset_title": a.get("title"),
            "finding_raw": a.get("finding") or "", "source": a.get("source") or "", "first_line": line,
            "first_line_source": source, "subject": e["subject"], "body": e["body"], "followup": e["followup"],
            "market": market, "campaign": lo.campaign_name(market, e["kind"]), "variables": e["variables"],
            "record_uuid": ""}


def run(task: dict) -> dict:
    folder = seo.run_folder(NAME, task)
    files = folder / "files"
    base = {"run_dir": str(folder)}
    p = il.load_profile()
    gap = seo.profile_gap(p, ("business.site",))
    if gap:
        return dict(base, ok=False, problem=gap)
    data = il.read_prospects()
    rows = list(data.get("prospects") or [])
    if not rows:
        return dict(base, ok=False, problem="there is no link prospect list yet: ask Scout for link prospects first "
                                            "(link_prospects), then pick from it")
    inputs = il.task_inputs(task)
    chosen = _picks(rows, il.words_list(inputs.get("picks")), il.number(inputs.get("max"), MAX_DEFAULT, 1, MAX_LIMIT))
    if not chosen:
        return dict(base, ok=False, problem="none of the picks matched a prospect on the newest list (pick by its "
                                            "rank, like 3 or 1-4, or by its site)")
    try:
        led = il.read_ledger()
    except lo.LedgerError as exc:
        return dict(base, ok=False, problem="could not read the link ledger (%s), so nothing was drafted" % exc)
    staged = il.staged_emails()
    now = datetime.now(timezone.utc)
    tz = il.business_tz()
    missing = lo.ready(p, tz)
    held: Counter = Counter()
    items, shown, failed = [], [], []
    usd = 0.0
    cap = il.sweep_settings(seo.stage_block(il.PROSPECT_STAGE), None, p)["contributor_per_month"]
    contrib = _contributors_this_month(led, now)
    facts = None
    for r in chosen:
        why = _held(r, led, staged, now)
        if why:
            held[_short(why)] += 1
            continue
        r = dict(r)
        if lo.copy_kind(r) == "contributor":
            if contrib >= cap:
                held["past this month's %d contributor pitch%s (the playbook's contributor_per_month)" % (
                    cap, "" if cap == 1 else "es")] += 1
                continue
            if facts is None:
                facts = _facts()
            r["idea"] = links.article_idea(r, p, facts)
        template = lo.first_line_template(r, p)
        model_line = ""
        if template:
            d = seo._draft(SYSTEM, _user(r, p), "link_outreach", "", allow_model=True, max_tokens=300)
            usd += float(d.get("usd") or 0.0)
            if d.get("source") == "model":
                model_line = d.get("text") or ""
        line, source, notes = lo.choose_first_line(model_line, template, r.get("page_title") or r.get("title") or "",
                                                   r.get("text") or "")
        if not line:
            held["no first line about their page passed the checks"] += 1
            failed.append((r, notes))
            continue
        e = lo.email(r, r.get("asset") or {}, line, p, r.get("contact"))
        bad = lo.problems(e)
        if missing:
            bad = [x for x in bad if not x.startswith(SETUP_PROBLEMS)]
        if bad:
            held["a copy rule failed (%s)" % _short(bad[0], 70)] += 1
            failed.append((r, bad))
            continue
        shown.append((r, e, source))
        items.append(_item(r, e, line, source, p))
        if e["kind"] == "contributor":
            contrib += 1
    seo.book_task(task, usd, "link outreach first lines")
    _write_drafts(files / "link_outreach_drafts.md", shown, failed, held, missing)
    made = ["link_outreach_drafts.md"]
    bid = 0
    problems: list[str] = []
    if items and not missing:
        try:
            bid = il.stage(items)
        except il.StagedButNotMarked as exc:
            bid = exc.bid
            problems.append("staged as batch %d, but the link ledger could not mark its addresses (%s)" % (bid, exc))
        except Exception as exc:  # noqa: BLE001  (the drafts still stand in the file)
            problems.append("could not stage the batch (%s)" % str(exc)[:160])
    problems += missing
    lines = []
    for r, e, source in shown[:6]:
        lines.append("%s (%s): %s / %s" % (r.get("domain"), links.LABEL.get(r.get("kind", ""), ""), e["subject"],
                                           e["first_line"][:110]))
    for why, n in held.most_common(4):
        lines.append(_said("Held %d: %s" % (n, why)))
    if bid:
        head = ("Drafted %d link email%s; staged as batch %d (release batch %d on a live box to send them through "
                "Instantly, one follow-up 5 business days later)." % (len(items), "" if len(items) == 1 else "s", bid, bid))
    elif items:
        head = "Drafted %d link email%s to read; nothing staged until the settings below are made." % (
            len(items), "" if len(items) == 1 else "s") if missing else \
            "Drafted %d link email%s; nothing staged: %s." % (len(items), "" if len(items) == 1 else "s",
                                                              problems[0] if problems else "no reason")
    else:
        head = "No link email passed for the %d prospect%s chosen." % (len(chosen), "" if len(chosen) == 1 else "s")
    return dict(base, ok=True, head=head, lines=lines, problems=problems, files=made, batch=bid, drafted=len(items),
                held=dict(held), usd=round(usd, 4))


def _write_drafts(path, shown, failed, held, missing=()) -> None:
    out = ["# Link outreach drafts", ""]
    if missing:
        out += ["Drafts to read only: nothing was staged, because %s." % "; and ".join(missing), ""]
    else:
        out += ["Every email below passed the copy rules. Nothing has been sent: a named person releases the batch "
                "on a live box.", ""]
    for r, e, source in shown:
        out += ["## %s (%s)" % (r.get("domain"), links.LABEL.get(r.get("kind", ""), "")),
                "To: %s%s" % (e.get("to"), (" (%s)" % (r.get("contact") or {}).get("name")) if (r.get("contact") or {}).get("name") else ""),
                "First line from: %s" % source, "Subject: %s" % e["subject"], "", e["body"], "",
                "Follow-up, 5 business days later:", "", e["followup"], ""]
    if failed:
        out += ["## Not drafted"]
        for r, why in failed:
            out.append("- %s: %s" % (r.get("domain"), "; ".join(why[:3])))
    if held:
        out += ["", "## Held"] + ["- %d: %s" % (n, w) for w, n in held.most_common()]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def render(task: dict, result: dict) -> str:
    return seo.render_result(task, result, "Link outreach")
