"""Replies to the link outreach campaigns: read from Instantly, sorted by word rules, written to the link ledger,
and said as lines on Scout's board. Never the text leads channel, never DataSift, never an answer sent back.

    python src/cold_email/linkreplies.py            # dry: what it would do with new link replies
    python src/cold_email/linkreplies.py --commit   # do it (the brain's inbound_link_replies stage runs this)

How it reads: one GET /emails per link campaign the ledger holds (campaign_id, email_type=received, that
campaign's own watermark, oldest first, 100 at most), at most 8 campaigns a pass because the endpoint allows 20
calls a minute, the campaigns read longest ago first; plus one read of every received email since its own
watermark, for a reply from a link contact that carries no link campaign id (a reply to a hand-sent email). The
homeowner reply watcher (replies.py) passes over exactly the emails routes() names, with campaign_ids() and
senders() read from the same ledger, so a link reply is read once, here.

What a reply is, by word rules (an unsure reply is a question, for a person):
  interested, linked, question, wants_payment, wants_content, reciprocal, not_interested, unsubscribe,
  wrong_person, bounce
With --commit: an unsubscribe goes on Instantly's block list and the ledger (never written to again, CAN-SPAM);
every other reply only updates the ledger. Nothing is agreed automatically: a reply asking for money is said with
the rule that Google requires a paid link to carry rel="sponsored" and that paying is the owner's call.

A committed pass runs only on the install home.json names (coldstate.py), one at a time on a machine.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
import coldstate  # noqa: E402

LEDGER_FILE = "links_ledger.json"            # the name inbound/linkoutreach.py writes (a test pins the two)
STATE_FILE = "links_replies_state.json"
HOMEOWNER_LEDGER = "ledger.json"
MAX_CAMPAIGNS = 8
SENT = frozenset(("sent", "replied", "interested", "won", "lost", "declined", "paid_asked", "unsubscribed", "bounced"))
KINDS = ("interested", "linked", "question", "wants_payment", "wants_content", "reciprocal", "not_interested",
         "unsubscribe", "wrong_person", "bounce")
STATUS_FOR = {"interested": "interested", "linked": "replied", "question": "replied", "wants_payment": "paid_asked",
              "wants_content": "replied", "reciprocal": "replied", "not_interested": "declined",
              "unsubscribe": "unsubscribed", "wrong_person": "replied", "bounce": "bounced"}
FOR_A_PERSON = ("interested", "question", "wants_payment", "wants_content", "reciprocal", "wrong_person")
# Each kind: (what it means for the team, what the ledger records). A dry pass says "would be" before the second.
DONE = {
    "interested": ("for a person to answer in Instantly's Unibox", "marked interested"),
    "linked": ("they say it is linked; the weekly link check confirms it", "marked replied"),
    "question": ("for a person to answer in Instantly's Unibox", "marked replied"),
    "wants_payment": ('they ask for money: Google requires a paid link to carry rel="sponsored", and paying is the '
                      "owner's call; nothing was agreed, it is for a person to answer", "marked paid asked"),
    "wants_content": ("they want a guest post or an article in exchange: that is for a person to decide, and a post "
                      "is never written for a link; nothing was agreed", "marked replied"),
    "reciprocal": ("they ask for a link swap, which Google's spam policies count as link spam: for a person to "
                   "answer, nothing was agreed", "marked replied"),
    "not_interested": ("they said no", "marked declined, never written to again"),
    "unsubscribe": ("they asked not to be written to", "on Instantly's block list and marked unsubscribed, never "
                                                     "written to again"),
    "wrong_person": ("for a person: they may name who to write to instead", "marked replied"),
    "bounce": ("the address does not work", "marked bounced"),
}
KIND_WORDS = {"data_story": "data story", "resource_page": "resource page", "partner": "partner",
              "list_inclusion": "buyers list", "unlinked_mention": "mention", "podcast": "podcast",
              "ai_citation": "page AI answers cite", "ai_citation_list": "list AI answers cite",
              "ai_citation_news": "story AI answers cite", "contributor": "contributor article"}

# Word rules, tried in this order (a reply that names a fee and says no is a fee question, for the owner).
BOUNCE_RX = re.compile(r"(mailer-daemon|postmaster)@|\b(delivery (has )?failed|undeliverable|could not be delivered|"
                       r"address not found|mailbox (unavailable|not found|full)|user unknown|no such user|"
                       r"message not delivered|delivery status notification)\b", re.I)
STOP_RX = re.compile(r"\b(unsubscribe|remove me|take me off|stop (e-?mailing|contacting|sending|writing|messaging)|"
                     r"do not (e-?mail|contact|write|message)|don'?t (e-?mail|contact|write|message)|"
                     r"no more (e-?mails?|messages))\b", re.I)
BARE_NO = re.compile(r"^\s*(no|nope|no thanks?|no thank you|no,? thanks?)\s*[.!]*\s*$", re.I)
PAY_RX = re.compile(r"(\$\s?\d)|\b(our (fee|price|rate|cost|charge|pricing)s?|for a (small )?fee|rate card|"
                    r"media kit|advertising rates|we charge|there is a (fee|charge|cost)|"
                    r"(sponsored|paid) (post|placement|listing|link)s? (are|cost|is|start|run))\b", re.I)
NOT_RX = re.compile(r"\b(not interested|no thank(s| you)|not a (good )?fit|we (don'?t|do not|won'?t|will not|cannot|"
                    r"can'?t|no longer) (add|accept|link|include|list|do|take|feature|share|post)|pass on this|"
                    r"we'?ll pass|not at this time)\b", re.I)
CONTENT_RX = re.compile(r"\b(guest post|guest article|guest blog|write (an?|a guest) (article|post|blog)|"
                        r"contribute (an )?(article|post)|submit (an )?(article|post)|"
                        r"(content|article|post) in exchange)\b", re.I)
SWAP_RX = re.compile(r"\b(link (back|to us|to our)|link exchange|exchange links|reciprocal|swap links|trade links|"
                     r"if you link|in exchange for a link|backlink to us)\b", re.I)
LINKED_RX = re.compile(r"\b(added (it|the link|your|the guide|you)|have added|we added|i added|linked (it|to)|"
                       r"it'?s (up|live|been added)|now live|posted it|put it (up|on)|included (it|you|your)|"
                       r"updated the page|on (the|our) (page|list) now)\b", re.I)
WRONG_RX = re.compile(r"\b(wrong person|not the right person|no longer (with|works?)|does ?n'?o?t work here|"
                      r"i (don'?t|do not) (handle|manage|run)|please (contact|email|reach)|"
                      r"you (want|need|should) to (talk|speak|contact|email)|try (contacting|emailing)|"
                      r"not my (department|area))\b", re.I)
YES_RX = re.compile(r"\b(sure|yes|yeah|happy to|sounds good|send (it|it over|me)|please send|interested|"
                    r"would love|we'?d consider|i'?ll (take a look|look)|let me (take a look|look|check)|"
                    r"thanks? for (sending|sharing)|good fit)\b", re.I)


class LinkLedgerError(RuntimeError):
    pass


# ---------------------------------------------------------------------- what replies.py asks
def folder_of(folder=None) -> Path:
    return Path(folder) if folder else coldstate.state_dir()


def _ledger(folder=None) -> dict:
    p = folder_of(folder) / LEDGER_FILE
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"campaigns": {}, "prospects": {}}
    except (OSError, ValueError) as exc:
        raise LinkLedgerError("%s could not be read (%s)" % (LEDGER_FILE, str(exc)[:120]))
    if not isinstance(d, dict) or not isinstance(d.get("campaigns", {}), dict) \
            or not isinstance(d.get("prospects", {}), dict):
        raise LinkLedgerError("%s has the wrong shape" % LEDGER_FILE)
    return d


def campaign_ids(folder=None) -> set[str]:
    """The Instantly campaign ids of the link campaigns. No ledger: none. An unreadable ledger raises."""
    return {str(k) for k in (_ledger(folder).get("campaigns") or {})}


def senders(folder=None) -> set[str]:
    """Every address a link campaign has written to (lowercase)."""
    out = set()
    for email, row in (_ledger(folder).get("prospects") or {}).items():
        row = row or {}
        if row.get("status") in SENT or row.get("sent"):
            out.add(str(email).strip().lower())
    return out


def link_inboxes() -> set[str]:
    """The inboxes kept apart for link outreach: the inbound profile's links.sending_accounts, else
    INBOUND_LINK_ACCOUNTS. The homeowner campaign and its inbox settings leave them out (setup_accounts.
    homeowner_accounts); with none named, every inbox is the homeowner campaign's, as before."""
    import os
    try:
        from inbound import profile as inbound_profile
        return set(_lo().inboxes(inbound_profile.load()))
    except Exception:  # noqa: BLE001  (no inbound package, or a profile that does not read: the setting alone)
        return {x.strip().lower() for x in os.environ.get("INBOUND_LINK_ACCOUNTS", "").split(",") if "@" in x}


def sender_of(e: dict) -> str:
    return str(e.get("lead") or e.get("from_address_email") or "").strip().lower()


def routes(e: dict, link_ids, link_from, homeowner_emails) -> bool:
    """The one rule both readers apply: an email from a link campaign, or from an address a link campaign wrote
    to that the homeowner ledger does not also hold (that one stays with the homeowner watcher)."""
    cid = str(e.get("campaign_id") or "")
    if cid and cid in link_ids:
        return True
    s = sender_of(e)
    return bool(s) and s in link_from and s not in (homeowner_emails or {})


# ---------------------------------------------------------------------- what a reply is
def reply_text(e: dict) -> str:
    """The person's own words: the body's text (or its HTML as text), the quoted thread cut off."""
    b = e.get("body") or {}
    t = b.get("text") if isinstance(b, dict) else ""
    if not t and isinstance(b, dict) and b.get("html"):
        t = re.sub(r"<[^>]+>", "\n", b["html"])
    t = t or e.get("content_preview") or ""
    t = re.split(r"\n\s*On .{5,120}wrote:", t)[0]
    lines = [l for l in t.splitlines() if not l.strip().startswith(">")]
    return "\n".join(lines).strip()[:1500]


def classify(text: str, sender: str = "", subject: str = "") -> tuple[str, str]:
    """(kind, why). Word rules only: a model never decides what a reply asked for."""
    t = " ".join(str(text or "").split())
    if BOUNCE_RX.search(sender or "") or BOUNCE_RX.search(subject or "") or BOUNCE_RX.search(t):
        return "bounce", "a delivery failure notice"
    if STOP_RX.search(t) or BARE_NO.match(t):
        return "unsubscribe", "asked not to be written to"
    if PAY_RX.search(t):
        return "wants_payment", "names a fee or a price"
    if NOT_RX.search(t):
        return "not_interested", "said no"
    if CONTENT_RX.search(t):
        return "wants_content", "asks for a guest post or an article in exchange"
    if SWAP_RX.search(t):
        return "reciprocal", "asks for a link in return"
    if LINKED_RX.search(t):
        return "linked", "says the link is up"
    if WRONG_RX.search(t):
        return "wrong_person", "says someone else handles it"
    if YES_RX.search(t):
        return "interested", "said yes or asked to see it"
    return "question", "unsure, for a person"


# ---------------------------------------------------------------------- one pass
def _parse(ts) -> datetime:
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _before(ts: str) -> str:
    t = _parse(ts)
    if t == datetime.min.replace(tzinfo=timezone.utc):
        return ts
    return _iso(t - timedelta(seconds=1))


def _short(exc) -> str:
    return re.sub(r"\s+", " ", str(exc))[:160]


def _lo():
    """inbound/linkoutreach.py, the ledger's writer (imported when a pass runs, so replies.py's routing never needs it)."""
    from inbound import linkoutreach
    return linkoutreach


def _state(folder: Path) -> dict:
    try:
        d = json.loads((folder / STATE_FILE).read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("campaigns", {})
            d.setdefault("seen", [])
            return d
    except (OSError, ValueError):
        pass
    return {"campaigns": {}, "seen": [], "stray_since": ""}


def _homeowner_emails(folder: Path) -> dict:
    """The homeowner ledger's addresses (replies.py keeps those). Raises when it cannot be read."""
    p = folder / HOMEOWNER_LEDGER
    if not p.exists():
        return {}
    d = json.loads(p.read_text(encoding="utf-8"))
    return dict(d.get("emails") or {}) if isinstance(d, dict) else {}


def _line(kind: str, row: dict, sender: str, text: str, commit: bool, quote: bool = True) -> str:
    """One reply in words. quote=False leaves the person's own words out: that line becomes a problem the board
    sorts by its words, and a reply saying "couldn't" or "error" must not read as our code failing."""
    site = (row or {}).get("domain") or (sender.split("@")[-1] if "@" in sender else sender) or "an unknown site"
    what = KIND_WORDS.get((row or {}).get("kind") or "", "link")
    means, mark = DONE[kind]
    done = "%s (%s)" % (means, mark if commit else "would be %s" % mark)
    if not quote:
        return "%s (%s) replied: %s" % (site, what, done)
    words = " ".join(text.split())
    words = (words[:137] + "...") if len(words) > 140 else words
    return '%s (%s): "%s" (%s)' % (site, what, words or "no words", done)


def run_pass(commit: bool, *, folder=None, api=None, now: datetime | None = None,
             max_campaigns: int = MAX_CAMPAIGNS) -> dict:
    """One pass over new link replies:
        read       emails read this pass (auto replies included)
        handled    replies written to the ledger (a committed pass)
        auto       automatic replies skipped
        kinds      {kind: n}
        lines      a board line for each reply handled automatically (or that would be, in a dry pass)
        for_a_person  a board line for each reply a person must answer, with the person's words
        asks       the same replies without their words (what the stage says as the team's work)
        campaigns  link campaigns read this pass
        problems   sentences for a person (a source that could not be read)
        skipped    why the pass did not run ("" when it ran)"""
    out = {"read": 0, "handled": 0, "auto": 0, "kinds": {}, "lines": [], "for_a_person": [], "asks": [],
           "campaigns": 0, "problems": [], "skipped": ""}
    folder = folder_of(folder)
    lock = None
    if commit:
        ok, why = coldstate.owns(folder)
        if not ok:
            out["skipped"] = why
            return out
        lock = coldstate.RunLock("linkreplies", folder)
        if not lock.acquire():
            out["skipped"] = "another link reply pass is running"
            return out
    try:
        return _pass(commit, out, folder, api, now or datetime.now(timezone.utc),
                     max(1, min(MAX_CAMPAIGNS, int(max_campaigns or MAX_CAMPAIGNS))))
    finally:
        if lock is not None:
            lock.release()


def _pass(commit: bool, out: dict, folder: Path, api, now: datetime, max_campaigns: int) -> dict:
    lo = _lo()
    path = folder / LEDGER_FILE
    try:
        ledger = lo.read_ledger(path)
    except Exception as exc:  # noqa: BLE001
        out["problems"].append("could not read the link replies: %s" % _short(exc))
        out["skipped"] = "link ledger unreadable"
        return out
    camps = ledger.get("campaigns") or {}
    link_from = {str(e).lower() for e, r in (ledger.get("prospects") or {}).items()
                 if (r or {}).get("status") in SENT or (r or {}).get("sent")}
    if not camps and not link_from:
        out["skipped"] = "no link campaigns yet"
        return out
    if api is None:
        from instantly import Instantly
        api = Instantly()
    state = _state(folder)
    seen = set(state.get("seen") or [])
    order = sorted(camps, key=lambda c: (state["campaigns"].get(c) or {}).get("read_at") or "")
    chosen = order[:max_campaigns]
    found: list[tuple[str, dict]] = []               # (watermark key, email)
    marks: dict[str, list[str]] = {}
    for cid in chosen:
        since = (state["campaigns"].get(cid) or {}).get("since") or (camps.get(cid) or {}).get("created") \
            or _iso(now - timedelta(days=30))
        try:
            got = api.call("GET", "/emails", params={"campaign_id": cid, "email_type": "received",
                                                     "min_timestamp_created": since, "sort_order": "asc", "limit": 100})
        except Exception as exc:  # noqa: BLE001  (one campaign that cannot be read waits for the next pass)
            out["problems"].append("could not read the replies of link campaign %s (%s)" % (
                (camps.get(cid) or {}).get("name") or cid, _short(exc)))
            continue
        out["campaigns"] += 1
        items = got.get("items") or []
        marks[cid] = [e.get("timestamp_created") or since for e in items]
        state["campaigns"].setdefault(cid, {})["read_at"] = _iso(now)
        for e in items:
            e.setdefault("campaign_id", cid)
            found.append((cid, e))
    stray_key = "__stray__"
    try:
        homeowner = _homeowner_emails(folder)
    except Exception as exc:  # noqa: BLE001
        homeowner = None
        out["problems"].append("could not read the cold email ledger.json (%s), so a reply from a link contact "
                               "outside a link campaign waits for the next pass" % _short(exc))
    if homeowner is not None and link_from:
        since = state.get("stray_since") or min([(c or {}).get("created") or _iso(now) for c in camps.values()]
                                                 or [_iso(now)])
        try:
            got = api.call("GET", "/emails", params={"email_type": "received", "min_timestamp_created": since,
                                                     "sort_order": "asc", "limit": 100})
            items = got.get("items") or []
            marks[stray_key] = [e.get("timestamp_created") or since for e in items]
            for e in items:
                if str(e.get("campaign_id") or "") not in camps and routes(e, set(), link_from, homeowner):
                    found.append((stray_key, e))
        except Exception as exc:  # noqa: BLE001
            out["problems"].append("could not read the replies outside the link campaigns (%s)" % _short(exc))
    failed: dict[str, list[str]] = {}
    done_ids: set[str] = set()
    for key, e in found:
        eid = str(e.get("id") or "")
        if not eid or eid in seen or eid in done_ids:
            continue
        done_ids.add(eid)
        out["read"] += 1
        if e.get("is_auto_reply"):
            seen.add(eid)
            out["auto"] += 1
            continue
        sender = sender_of(e)
        row = (ledger.get("prospects") or {}).get(sender) or {}
        text = reply_text(e)
        kind, _why = classify(text, str(e.get("from_address_email") or ""), str(e.get("subject") or ""))
        if kind == "wants_content" and row.get("kind") == "contributor":
            kind = "interested"          # we offered the article: "write an article for us" is their yes
        out["kinds"][kind] = out["kinds"].get(kind, 0) + 1
        line = _line(kind, row, sender, text, commit)
        if kind in FOR_A_PERSON:
            out["for_a_person"].append(line)
            out["asks"].append(_line(kind, row, sender, text, commit, quote=False))
        else:
            out["lines"].append(line)
        if not commit:
            continue
        try:
            if kind == "unsubscribe" and sender:
                api.block([sender])
            _write(folder, lambda led: lo.note(led, sender, status=STATUS_FOR[kind], now=now,
                                               replied=lo.now_iso(now), reply_kind=kind, reply_text=text[:300],
                                               domain=row.get("domain") or (sender.split("@")[-1] if "@" in sender else ""),
                                               campaign_id=str(e.get("campaign_id") or row.get("campaign_id") or "")))
        except Exception as exc:  # noqa: BLE001  (read again next pass: an opt-out must reach the block list)
            out["problems"].append("could not record a link reply from %s (%s); it is read again next pass" % (
                row.get("domain") or "a link contact", _short(exc)))
            failed.setdefault(key, []).append(e.get("timestamp_created") or "")
            continue
        seen.add(eid)
        out["handled"] += 1
        if kind == "interested" and row.get("kind") == "contributor":
            contributor_accepted(row, sender, text, now, out)
    if commit:
        for key, stamps in marks.items():
            if key in failed and any(failed[key]):
                mark = _before(min((s for s in failed[key] if s), key=_parse))
            elif stamps:
                mark = max(stamps, key=_parse)
            else:
                continue
            if key == stray_key:
                state["stray_since"] = mark
            else:
                state["campaigns"].setdefault(key, {})["since"] = mark
        state["seen"] = sorted(seen)[-5000:]
        coldstate.write_json(folder / STATE_FILE, state)
    return out


def contributor_accepted(row: dict, sender: str, text: str, now: datetime, out: dict) -> int:
    """A yes to a contributor pitch, handed to the article writer (round 5): a `contributor_accepted` draft in the
    inbound history, which the inbound_article_writer stage picks up to write the article. One open draft a site.
    Only where the inbound history lives (INBOUND_DATA_DIR or AGENTS_DATA_DIR set, or its database already there),
    so a cold email box without the inbound team writes nothing new. Returns the draft id (0 when none was made)."""
    import os
    site = str((row or {}).get("domain") or (sender.split("@")[-1] if "@" in sender else "")).lower().removeprefix("www.")
    if not site:
        return 0
    try:
        from inbound import history
        if not (os.environ.get("INBOUND_DATA_DIR") or os.environ.get("AGENTS_DATA_DIR")
                or (history.data_dir() / "inbound.db").exists()):
            return 0
        for status in ("draft", "written", "released"):
            for d in history.drafts("contributor_accepted", status=status, limit=200):
                if str((d.get("body") or {}).get("site") or d.get("subject") or "").lower() == site:
                    return 0
        return history.add_draft("contributor_accepted", site, {
            "site": site, "url": str((row or {}).get("url") or ""), "contact": sender,
            "name": str((row or {}).get("name") or ""), "reply": " ".join(str(text or "").split())[:600],
            "prospect_id": str((row or {}).get("prospect_id") or ""), "batch": (row or {}).get("batch") or "",
            "campaign_id": str((row or {}).get("campaign_id") or ""), "accepted": _iso(now)})
    except Exception as exc:  # noqa: BLE001  (the reply is recorded; the article waits for a person to ask Remy)
        out["problems"].append("a contributor yes from %s could not be handed to the article writer (%s); ask Remy to "
                               "write the contributor article for %s" % (site, _short(exc), site))
        return 0


def _write(folder: Path, change) -> None:
    """One read, change and write of the link ledger under its lock, so a reply pass and a link check on the same
    box never lose each other's rows."""
    lo = _lo()
    lock = coldstate.RunLock("links_ledger", folder)
    if not lock.acquire(wait_s=30):
        raise RuntimeError("the link ledger is busy")
    try:
        path = folder / LEDGER_FILE
        led = lo.read_ledger(path)
        change(led)
        lo.write_ledger(led, path)
    finally:
        lock.release()


def summary(r: dict) -> str:
    kinds = Counter(r.get("kinds") or {})
    if not kinds:
        return "no new link replies"
    return "%d link repl%s: %s" % (sum(kinds.values()), "y" if sum(kinds.values()) == 1 else "ies",
                                   ", ".join("%d %s" % (n, k.replace("_", " ")) for k, n in kinds.most_common()))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--commit", action="store_true", help="write the ledger and the block list (the home install only)")
    a = ap.parse_args()
    if a.commit:
        coldstate.require("handle link outreach replies")
    r = run_pass(a.commit)
    print(summary(r))
    for line in r["for_a_person"] + r["lines"]:
        print("- " + line)
    for p in r["problems"]:
        print("problem:", p)
    if r["skipped"]:
        print("skipped:", r["skipped"])
    return 2 if a.commit and r["problems"] and r["skipped"] else 0


if __name__ == "__main__":
    sys.exit(main())
