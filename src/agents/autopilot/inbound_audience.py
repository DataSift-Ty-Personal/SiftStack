"""Meta audiences (Penn): the install's own Top 1,000 prospects as a hashed customer list each month, staged for
a person to upload to Meta as a custom audience; and the one release that uploads a list (batch kind
meta_audience), which the seller_seed workflow's batches use too.

Who is in the prospects list: the owners of the records tagged Top 1000 (the setting `tag`), people only, with
every hold respected. A record is left out when the gate on the email channel holds it (a lead, sold or a dead
status, Do Not Market, a litigator, opted out or on the DNC list, a possible death, held for research, do not
mail, an owner worked in a higher lane), when a number on it is marked do not call, when a company or a trust
owns it, or when it carries a sensitive list or tag: a list whose membership tells Meta about money trouble, a
death, a court case, health or an arrest (a foreclosure, probate, obituary, tax sale or lien list) must never
become a Meta audience, which Meta's Business Tools terms bar (verified 2026-12-07). The Top 1,000 itself is
chosen by a blended score, which is not that, but the county feeds put tax sale, eviction, code and court
notices in it on purpose (top1000_feeds), and DataSift attaches its own distress lists to any record, so the
check matters. Sensitive is the settings `sensitive_lists` and `sensitive_tags` PLUS a word catch
(SENSITIVE_RX) on every list and tag title that no setting turns off: "Knox Liens 2026" or "Pre-Foreclosures -
Notice of Default" is caught whatever an install calls it. Over-catching only makes the audience smaller.

What goes to Meta is hashed by sellerseed.meta_row (Meta's customer list rules): the owner's emails that carry
the owner's own name (the cold email program's rule: a skip-traced address with no name in it may be a
stranger's), up to `max_phones` numbers that are not wrong, dead, do-not-call or Drop, the first and last name,
and the mailing city, state and ZIP.

How it may be used, said on every upload: a custom audience INCLUDED in a Housing ad set, or offered as an
audience suggestion with Advantage+ audience (confirm in Ads Manager), once Meta shows the list eligible.
Never a lookalike: Meta's Housing category does not allow one. Never sent to Google: Customer Match takes
first-party data only.

Plan mode: a plan run reads the records (each kept as knowledge for `read_days`, so a later run reads only what
changed) and says what it would stage. A live run writes the hashed file and stages ONE batch item; an older
staged batch of the same audience is expired. Nothing reaches Meta until a person releases the batch, and the
release checks every record again (statuses, hold tags, held lists, and every list and tag in the account the
word catch finds) with the records search before it uploads.
"""
from __future__ import annotations

import difflib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .. import config  # noqa: F401  (the config module loads the install's settings first)
from . import gate, ledger
from .stages import Ctx

SRC = Path(__file__).resolve().parents[2]
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import metaaudience, sellerseed  # noqa: E402
from inbound import profile as profile_mod  # noqa: E402

KIND = "meta_audience"
STAGE_ID = "inbound_audiences"
PROFILE = None            # the selftest puts the invented example here; None reads inbound.profile.load()
CRM = None                # the release's DataSift reader when none is passed (the selftest's fake); None builds one
POLICY = None             # the playbook the release reads its gate and settings from; None loads team/autopilot.yaml

# The county feeds' own lists (datasift_formatter, knox_ftm_pull, ftm_feeds) and the distress lists DataSift
# attaches by itself (sold_guard.DISTRESS_LISTS, obituary_opportunity.AUCTION_TRACK), named so the playbook
# shows them; SENSITIVE_RX catches each of them, and any other title in the same words, on its own.
SENSITIVE_LISTS = ["Foreclosure", "Pre-Foreclosure", "Pre-Foreclosures - Notice of Default",
                   "Pre-Foreclosures - Lis Pendens", "Pre-Foreclosures - Notice of Foreclosure",
                   "Pre-Foreclosures - Final Judgement", "Auction", "Bank Owned (REO)", "Trustee Deed",
                   "Substitute Trustee", "Public Sale", "Court Order", "Probate", "Pre-Probate/Deceased",
                   "Estate Sales", "Estate and Heirs", "Obituary", "Curative Title", "Tax Sale", "FTM Tax Sale",
                   "Tax Delinquent", "Tax Delinquent Notice", "Liens", "Judgments", "Eviction", "Condemned",
                   "Code Violation", "Code Enforcement", "Utility Shut-Off", "Divorce", "Bankruptcy", "Arrests"]
# Tags the word catch would miss: the first-to-market and court-notice tags, a tax bill paid after a delinquency,
# a foreclosure still waiting for its sale date. Death, auction, lien and estate tags are caught by their words.
SENSITIVE_TAGS = ["FTM", "Courthouse Data", "order", "Taxes Paid", "Sale Date Needed"]
SENSITIVE_RX = re.compile(
    r"foreclos|probate|obituar|deceas|death|\bdied\b|\bheirs?\b|inherit|widow|\bestates?\b|executor|executrix|"
    r"curative|\bliens?\b|judge?ments?|bankrupt|delinquen|tax[\s_-]*(?:sale|deed|lien)|evict|divorce|condemn|"
    r"code[\s_-]*(?:violation|enforcement)|lis[\s_-]*pendens|notice[\s_-]*of[\s_-]*(?:default|sale)|trustee|"
    r"auction|bank[\s_-]*owned|\breo\b|public[\s_-]*sale|court[\s_-]*order|shut[\s_-]*off|arrest|criminal|"
    r"incarcerat|\bjail|disab|medical|hospice|hospital|nursing[\s_-]*home|assisted[\s_-]*living|"
    r"courthouse[\s_-]*data|redemption|still[\s_-]*owned|first[\s_-]*to[\s_-]*market|\bftm\b", re.I)
DEFAULTS = {"tag": "Top 1000", "sensitive_lists": SENSITIVE_LISTS, "sensitive_tags": SENSITIVE_TAGS,
            "max_reads": 1200, "read_days": 30, "max_phones": 3, "max_emails": 2, "market": "",
            "audience_name": "SiftStack prospects {market}", "customer_file_source": "PARTNER_PROVIDED_ONLY",
            "min_people": 100, "resend_days": 20, "lines": 8}
GENERIC = {"daily_usd", "max_records", "lane", "gate_allow", "fast_lane", "slack", "covers", "read_fields", "summary"}
DNC_PHONE = {"DNC", "CORRECT_DNC", "WRONG_DNC"}
TIER_RANK = {"Dial First": 0, "Dial Second": 1, "Dial Third": 2, "Dial Fourth": 3, "": 4}
CHUNK = 250
HOW_USED = ("Use: a custom audience included in a Housing ad set, or offered as an audience suggestion with "
            "Advantage+ audience (confirm in Ads Manager), once Meta shows it eligible. Never a lookalike (the "
            "Housing category does not allow one), and never sent to Google (Customer Match takes first-party "
            "data only).")


# ---------------------------------------------------------------------- settings and checks
def _profile() -> dict:
    return PROFILE if PROFILE is not None else profile_mod.load()


def _params(st) -> dict:
    return dict(getattr(st, "params", None) or {})


def settings(st) -> dict:
    out = {}
    for k, v in DEFAULTS.items():
        got = st.get(k) if hasattr(st, "get") else None
        out[k] = v if got is None else got
    return out


def block_problems(st) -> list[str]:
    """What is wrong with a metaaudience block, in the playbook checker's words. A near-miss typo fails
    `autopilot check` instead of being read as a default."""
    sid = getattr(st, "id", "") or "this stage"
    out: list[str] = []

    def say(text: str) -> None:
        out.append("stage %s: %s" % (sid, text))

    known = set(DEFAULTS)
    for k in _params(st):
        if k in known or k in GENERIC:
            continue
        near = difflib.get_close_matches(k, sorted(known | GENERIC), n=1, cutoff=0.8)
        if near:
            say("%r is not a setting; did you mean %s?" % (k, near[0]))
    s = settings(st)
    for k in ("max_reads", "read_days", "max_phones", "max_emails", "min_people", "resend_days", "lines"):
        v = s[k]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
            say("%s must be a number of zero or more" % k)
    for k, what in (("sensitive_lists", "list names"), ("sensitive_tags", "tag names")):
        if not isinstance(s[k], (list, tuple)) or not all(isinstance(x, str) for x in s[k]):
            say("%s must be a list of %s" % (k, what))
    if not str(s["tag"] or "").strip():
        say("tag must name the tag whose records make the audience (Top 1000)")
    if s["customer_file_source"] not in metaaudience.SOURCES:
        say("customer_file_source must be one of %s" % ", ".join(metaaudience.SOURCES))
    if "{market}" not in str(s["audience_name"] or ""):
        say("audience_name must hold {market}, so each market's audience keeps its own name")
    return out


def market_of(s: dict, p: dict | None = None) -> str:
    """The setting, else the profile's counties and state ('Knox and Blount TN'), else 'this market'."""
    if str(s.get("market") or "").strip():
        return str(s["market"]).strip()
    area = (p or {}).get("service_area") or {}
    counties = [str(c).strip() for c in area.get("counties") or [] if str(c).strip()]
    if counties:
        return ("%s %s" % (" and ".join(counties), area.get("state") or "")).strip()
    return "this market"


def act_id(raw) -> str:
    """'act_123' for '123', 'act_123' or an Ads Manager link; '' for nothing."""
    from inbound import meta
    return meta.account_id(raw or "")


def account_of(p: dict | None) -> str:
    return act_id(((p or {}).get("ads") or {}).get("meta_ad_account") or "")


# ---------------------------------------------------------------------- who is in, and their rows
def _titles(items) -> list[str]:
    out = []
    for t in items or []:
        n = (t.get("title") or t.get("name")) if isinstance(t, dict) else t
        if n:
            out.append(str(n))
    return out


def named_emails(owner: dict, cap: int = 2) -> list[str]:
    """Every email on the owner whose name part carries a 3+ letter piece of the owner's own name."""
    import re
    toks = [t for t in re.findall(r"[a-z]+", ("%s %s" % ((owner or {}).get("first_name") or "",
                                                       (owner or {}).get("last_name") or "")).lower()) if len(t) >= 3]
    out = []
    for x in (owner or {}).get("emails") or []:
        v = x.get("email") if isinstance(x, dict) else x
        if not isinstance(v, str) or "@" not in v:
            continue
        v = v.strip().lower()
        if any(t in v.split("@")[0] for t in toks) and v not in out:
            out.append(v)
    return out[:max(0, int(cap))]


def _tier(p: dict) -> str:
    for t in _titles(p.get("tags")):
        if t in gate.TIER_NAMES:
            return t
    return ""


def dnc_phone(owner: dict) -> bool:
    for p in (owner or {}).get("phones") or []:
        if str(p.get("status") or "").upper() in DNC_PHONE or any(t.strip().upper() == "DNC" for t in _titles(p.get("tags"))):
            return True
    return False


def good_phones(owner: dict, cap: int = 3) -> list[str]:
    """Numbers worth matching on: not wrong, dead or do-not-call, not Drop, not a litigator's; a number a caller
    marked correct first, then by dial tier."""
    picks = []
    for p in (owner or {}).get("phones") or []:
        n = gate.digits(p.get("number"))
        status = str(p.get("status") or "").upper()
        tags = {t.strip().lower() for t in _titles(p.get("tags"))}
        tier = _tier(p)
        if not n or status in gate.BAD_PHONE or tier == "Drop" or "litigator" in tags:
            continue
        picks.append((0 if status == "CORRECT" else 1, TIER_RANK.get(tier, 4), n))
    out = []
    for _, _, n in sorted(picks):
        if n not in out:
            out.append(n)
    return out[:max(0, int(cap))]


def is_sensitive(title: str, named=()) -> bool:
    """A list or tag title that may never reach Meta: named in the setting, or caught by its words."""
    t = str(title or "").strip()
    return bool(t) and (t.lower() in {str(x).strip().lower() for x in named or []} or bool(SENSITIVE_RX.search(t)))


def sensitive_hit(rec: dict, sensitive, sensitive_tags=()) -> str:
    """The first sensitive list or tag on the record ("list Probate", "tag Verify Deceased"), else ""."""
    for t in _titles(rec.get("lists")):
        if is_sensitive(t, sensitive):
            return "list %s" % t.strip()
    for t in _titles(rec.get("tags")):
        if is_sensitive(t, sensitive_tags):
            return "tag %s" % t.strip()
    return ""


def is_entity(owner: dict) -> bool:
    from .top1000 import is_entity as top_is_entity
    return top_is_entity(owner or {})


def person_rows(rec: dict, s: dict) -> list[list[str]]:
    """The hashed rows for one owner: one per email or number (the name and place on each), or one with the
    name and place alone when there is neither."""
    ow = rec.get("owner") or {}
    mail = ow.get("address") or {}
    home = rec.get("address") or {}
    place = mail if (mail.get("city") or mail.get("postal_code")) else home
    emails = named_emails(ow, int(s["max_emails"]))
    phones = good_phones(ow, int(s["max_phones"]))
    n = max(len(emails), len(phones), 1)
    rows = []
    for i in range(n):
        rows.append(sellerseed.meta_row({"email": emails[i] if i < len(emails) else "",
                                         "phone": phones[i] if i < len(phones) else "",
                                         "first": ow.get("first_name") or "", "last": ow.get("last_name") or "",
                                         "city": place.get("city") or "", "state": place.get("state") or "",
                                         "zip": place.get("postal_code") or ""}))
    return [r for r in rows if sellerseed.usable(r)]


def audiences_dir(market: str) -> Path:
    d = sellerseed.base_dir() / "audiences" / sellerseed.market_slug(market)
    d.mkdir(parents=True, exist_ok=True)
    return d


def audience_batches(stage_id: str = STAGE_ID, status: str = "") -> list[tuple[dict, dict]]:
    """(batch row, its item) for every meta_audience batch of a stage, oldest first."""
    out = []
    for b in ledger.batches(status=status, stage=stage_id):
        if b.get("kind") != KIND:
            continue
        for it in (ledger.batch(b["id"]) or {}).get("items") or []:
            out.append((b, it))
    return out


def _age_days(created: str, now: datetime) -> float:
    try:
        then = datetime.fromisoformat(str(created))
    except (TypeError, ValueError):
        return 1e9
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return (now - then).total_seconds() / 86400.0


def recent_upload(key: str, stage_id: str = STAGE_ID, days: float = 0, now: datetime | None = None) -> dict | None:
    """The newest batch of this audience a person released inside `days`, or None."""
    if not days:
        return None
    now = now or datetime.now(timezone.utc)
    sent = [b for b, it in audience_batches(stage_id, "sent") if it.get("key") == key and _age_days(b.get("created"), now) <= days]
    return sent[-1] if sent else None


def stage_audience(item: dict, stage_id: str = STAGE_ID, *, resend_days: float = 0, now: datetime | None = None) -> tuple[int, str]:
    """Stage one audience upload. The same file already waiting, or already uploaded, is not staged again; with
    `resend_days`, nothing new is staged for an audience a person uploaded inside that many days. An older
    staged batch of the same audience is expired. Returns (batch id, what happened in words)."""
    key, sha = item.get("key"), item.get("sha256")
    for b, it in audience_batches(stage_id):
        if it.get("key") == key and it.get("sha256") == sha and b.get("status") in ("staged", "sent"):
            word = "staged" if b["status"] == "staged" else "uploaded"
            return int(b["id"]), "already %s as batch %d" % (word, b["id"])
    done = recent_upload(key, stage_id, resend_days, now)
    if done:
        return int(done["id"]), "already uploaded as batch %d on %s" % (done["id"], str(done.get("created") or "")[:10])
    bid = ledger.batch_create(stage_id, KIND, [item], 0.0)
    for b, it in audience_batches(stage_id, "staged"):
        if int(b["id"]) != bid and it.get("key") == key:
            ledger.batch_set(int(b["id"]), "expired", {"why": "a newer file for the same audience was staged as batch %d" % bid})
    return bid, "staged as batch %d" % bid


# ---------------------------------------------------------------------- the stage
def run_metaaudience(ctx: Ctx) -> None:
    from .top1000 import Reader
    s = settings(ctx.stage)
    p = _profile()
    market = market_of(s, p)
    tag = str(s["tag"]).strip()
    key = "prospects:%s" % sellerseed.market_slug(market)
    done = recent_upload(key, ctx.stage.id, float(s["resend_days"]), ctx.now)
    if done:
        ctx.out.head = ("The prospects audience was uploaded on %s (batch %d); it is built again after %d days."
                        % (str(done.get("created") or "")[:10], done["id"], int(s["resend_days"])))
        return
    try:
        tid = ctx.crm.tag_uuid(tag)
    except Exception as exc:  # noqa: BLE001
        ctx.out.problem("could not read the account's tags (%s)" % str(exc)[:160])
        return
    if not tid:
        ctx.out.head = ("The account has no tag %s yet, so there is nobody to put in the prospects audience (the Top "
                        "1,000 refresh makes it)." % tag)
        return
    try:
        rows = ctx.crm.rows({"any_tags": [tid]}, cap=10000)
    except Exception as exc:  # noqa: BLE001
        ctx.out.problem("could not search the records tagged %s (%s)" % (tag, str(exc)[:160]))
        return
    ctx.out.found = len(rows)
    rd = Reader(ctx, int(s["max_reads"]), float(s["read_days"]))
    cand: dict[str, dict] = {}        # owner -> {"recs": their houses that pass, "rows": the person's rows}
    blocked: dict[str, str] = {}      # owner -> why one of their houses was held once its record was read
    unread = 0
    for row in rows:
        u = row.get("uuid") or ""
        if not u:
            continue
        pre = gate.check_row(row, "email", cfg=getattr(ctx.policy, "gate", None))
        if not pre.ok:
            ctx.out.tally["held back: %s" % pre.reason()] += 1
            continue
        if row.get("owner") and is_entity(row.get("owner") or {}):
            ctx.out.tally["held back: a company or trust owns it (people only)"] += 1
            continue
        rec = rd.get(u)
        if rec is None:
            unread += 1
            continue
        if rec.get("_gone"):
            ctx.out.tally["held back: the record could not be read"] += 1
            continue
        ow = rec.get("owner") or {}
        owner_key = ow.get("uuid") or u
        if not ctx.passes(rec, "email"):
            blocked.setdefault(owner_key, "the holds")
            continue
        if is_entity(ow):
            ctx.out.tally["held back: a company or trust owns it (people only)"] += 1
            continue
        hit = sensitive_hit(rec, s["sensitive_lists"], s["sensitive_tags"])
        if hit:
            ctx.out.tally["held back: a sensitive list or tag (%s)" % hit] += 1
            blocked.setdefault(owner_key, "a sensitive list or tag")
            continue
        if dnc_phone(ow):
            ctx.out.tally["held back: a number on it is marked do not call"] += 1
            blocked.setdefault(owner_key, "a number marked do not call")
            continue
        if owner_key in cand:
            cand[owner_key]["recs"].append(u)
            ctx.out.tally["same owner as another house (one person)"] += 1
            continue
        mine = person_rows(rec, s)
        if not mine:
            ctx.out.tally["held back: nothing on it Meta can match (no email, number or full name and place)"] += 1
            continue
        cand[owner_key] = {"recs": [u], "rows": mine}
    # One person, one answer: an owner with any house held (a sensitive list on it, a do-not-call number, a gate
    # hold) is held whole, so nobody reaches Meta through a second, clean house.
    same = "same owner as another house (one person)"
    for owner_key, why_held in blocked.items():
        c = cand.pop(owner_key, None)
        if c:
            ctx.out.tally["held back: another house of the same owner is held (%s)" % why_held] += len(c["recs"])
            ctx.out.tally[same] -= len(c["recs"]) - 1
            if ctx.out.tally[same] <= 0:
                del ctx.out.tally[same]
    final: list[list[str]] = []
    index: dict[tuple, int] = {}
    rec_rows: dict[str, list[int]] = {}
    for c in cand.values():
        idx = []
        for r in c["rows"]:
            t = tuple(r)
            if t not in index:
                index[t] = len(final)
                final.append(r)
            idx.append(index[t])
        for u in c["recs"]:
            rec_rows[u] = idx
    people = len(cand)
    if unread:
        from .top1000 import reread_note
        reread_note(ctx, rd, unread)
        ctx.out.head = ("Read %d of %d records tagged %s so far; the audience is staged once every record is read "
                        "(the next run continues)." % (len(rows) - unread, len(rows), tag))
        return
    if people < int(s["min_people"]):
        ctx.out.head = ("Only %d people passed the holds; Meta needs about %d matched people before a list can "
                        "deliver, so nothing was staged." % (people, int(s["min_people"])))
        return
    name = str(s["audience_name"]).format(market=market)
    held = sum(n for k, n in ctx.out.tally.items() if k.startswith("held back"))
    acct = account_of(p)
    what = "a Meta audience '%s' of %d people (%d rows) from %d records tagged %s" % (
        name, people, len(final), len(rows), tag)
    if not ctx.live:
        ctx.out.head = "Would stage %s; %d held back." % (what, held)
        ctx.out.line(HOW_USED)
        if not acct:
            ctx.out.line("Before a release: set ads.meta_ad_account in the inbound profile.")
        for k, n in sorted(ctx.out.tally.items(), key=lambda kv: -kv[1])[:int(s["lines"])]:
            ctx.out.line("%s: %d" % (k, n))
        return
    day = ctx.now.astimezone(timezone.utc).date().isoformat()
    folder = audiences_dir(market)
    path = folder / ("prospects_%s.csv" % day)
    wrote = sellerseed.write_meta_file(final, path)
    map_path = folder / ("prospects_%s.map.json" % day)
    map_path.write_text(json.dumps(rec_rows), encoding="utf-8", newline="\n")
    item = {"key": key, "audience": "prospects", "name": name,
            "description": "The install's own Top 1,000 prospects (people only, holds respected, sensitive lists and "
                           "tags left out), hashed, %s" % day,
            "file": str(path), "map": str(map_path), "rows": wrote, "people": people,
            "sha256": sellerseed.file_sha256(path), "schema": list(sellerseed.META_SCHEMA),
            "customer_file_source": s["customer_file_source"], "account": acct, "market": market,
            "sensitive_lists": list(s["sensitive_lists"]), "sensitive_tags": list(s["sensitive_tags"]),
            "created": ctx.now.isoformat(timespec="seconds")}
    bid, said = stage_audience(item, ctx.stage.id, resend_days=float(s["resend_days"]), now=ctx.now)
    if said.startswith("staged"):
        ctx.out.batch, ctx.out.acted = bid, people
        ctx.out.head = "Staged %s as batch %d, for a person to release; %d held back." % (what, bid, held)
    else:
        ctx.out.head = "This audience (%d people) is %s." % (people, said)
    ctx.out.line(HOW_USED)
    if not acct:
        ctx.out.problem("the Meta ad account has not been set up in the inbound profile (ads.meta_ad_account); set it "
                        "before the Meta audience batch is released")
    for k, n in sorted(ctx.out.tally.items(), key=lambda kv: -kv[1])[:int(s["lines"])]:
        ctx.out.line("%s: %d" % (k, n))


# ---------------------------------------------------------------------- the release
def _batch_or_raise(batch_id: int) -> dict:
    b = ledger.batch(int(batch_id))
    if not b:
        raise SystemExit("no batch %d" % batch_id)
    if b["kind"] != KIND:
        raise SystemExit("batch %d is a %s batch" % (batch_id, b["kind"]))
    if b["status"] != "staged":
        raise SystemExit("batch %d is %s, not staged" % (batch_id, b["status"]))
    return b


def _policy():
    if POLICY is not None:
        return POLICY
    from . import policy as policy_mod
    return policy_mod.load()


def _crm(crm=None):
    if crm is not None:
        return crm
    if CRM is not None:
        return CRM
    from .crm import CRM as Client
    return Client()


def account_titles(crm, kind: str) -> list[str]:
    """Every list (kind "list") or tag title in the account, lowercased, as the client's own title lookup caches
    them (one request each, the first time): a search row carries no titles, so the release runs the word catch
    over these and searches the batch's records for any that match."""
    look = getattr(crm, "list_uuid" if kind == "list" else "tag_uuid", None)
    if look is None:
        return []
    look("")                              # loads the account's titles; a failure raises to the caller (no upload)
    index = getattr(crm, "_lists" if kind == "list" else "_tags", None)
    return [t for t in (index or {}) if t]


def recheck(crm, record_uuids: list[str], cfg, sensitive, sensitive_tags=()) -> tuple[set, Counter]:
    """The records that would be held now, found with the records search (statuses on the rows, then the hold
    tags, the sensitive tags, the held lists and every list and tag in the account the word catch finds, within
    the batch's own records), a few searches a chunk of 250 instead of one read a record. A search that answers
    rows outside the records asked for ignored the filter: raised, so the caller sends nothing."""
    cfg = cfg or gate.GateConfig()
    held, why = set(), Counter()
    tag_titles = list(cfg.do_not_market_tags) + list(cfg.litigator_tags) + list(cfg.sold_tags) + \
        list(cfg.deceased_tags) + list(cfg.research_tags) + [str(x) for x in sensitive_tags or []] + \
        [t for t in account_titles(crm, "tag") if SENSITIVE_RX.search(t)]
    list_titles = list(cfg.suppress_lists) + list(cfg.deceased_lists) + [str(x) for x in sensitive or []] + \
        [t for t in account_titles(crm, "list") if SENSITIVE_RX.search(t)]
    tag_ids = sorted({u for u in (crm.tag_uuid(t) for t in tag_titles) if u})
    list_ids = sorted({u for u in (crm.list_uuid(t) for t in list_titles) if u})
    uuids = [u for u in dict.fromkeys(record_uuids) if u]
    for i in range(0, len(uuids), CHUNK):
        chunk = uuids[i:i + CHUNK]
        want = set(chunk)

        def search(extra: dict) -> list:
            got = crm.rows(dict({"properties": chunk}, **extra), cap=len(chunk))
            stray = [r for r in got if (r.get("uuid") or "") not in want]
            if stray:
                raise RuntimeError("the records search answered records outside the batch, so the filter on the "
                                   "batch's own records was not applied")
            return got

        seen = set()
        for r in search({}):
            u = r.get("uuid") or ""
            seen.add(u)
            v = gate.check_row(r, "email", cfg=cfg)
            if not v.ok:
                held.add(u)
                why["now %s" % v.reason()] += 1
        for u in want - seen:
            held.add(u)
            why["the record is no longer in the account"] += 1
        if tag_ids:
            for r in search({"any_tags": tag_ids}):
                if r["uuid"] not in held:
                    held.add(r["uuid"])
                    why["now carries a hold tag (Do Not Market, litigator, sold, a death, research) or a sensitive tag"] += 1
        if list_ids:
            for r in search({"any_lists": list_ids}):
                if r["uuid"] not in held:
                    held.add(r["uuid"])
                    why["now on the DNC list, the Obituary list or a sensitive list"] += 1
    return held, why


def release_meta_audience(batch_id: int, *, commit: bool = False, graph=None, crm=None, **kw) -> dict:
    """A person releases a staged audience: the hashed file is checked against what was staged (it exists, the
    row count and the SHA-256 match), the prospects' records are checked again, then the audience is found by
    name and its people replaced, or it is created and filled; the size, Meta's status and whether a Housing
    ad set may use it are read back. Dry unless commit."""
    b = _batch_or_raise(batch_id)
    items = list(b["items"])
    if len(items) != 1:
        return {"batch": int(batch_id), "dry": not commit, "sent": 0, "of": 0,
                "problems": ["a Meta audience batch holds one audience; this one holds %d" % len(items)],
                "next": "Nothing was sent; stage it again."}
    it = items[0]
    path = Path(str(it.get("file") or ""))
    base = {"batch": int(batch_id), "audience": it.get("name") or ""}
    if not path.exists():
        return dict(base, dry=not commit, sent=0, of=int(it.get("rows") or 0),
                    problems=["the hashed file is gone (%s)" % path.name], next="Nothing was sent; stage it again.")
    if sellerseed.file_sha256(path) != it.get("sha256"):
        return dict(base, dry=not commit, sent=0, of=int(it.get("rows") or 0),
                    problems=["the hashed file changed after it was staged"], next="Nothing was sent; stage it again.")
    rows = sellerseed.read_meta_file(path)
    if len(rows) != int(it.get("rows") or 0):
        return dict(base, dry=not commit, sent=0, of=int(it.get("rows") or 0),
                    problems=["the file holds %d rows and %d were staged" % (len(rows), int(it.get("rows") or 0))],
                    next="Nothing was sent; stage it again.")
    why: Counter = Counter()
    drop: set = set()
    if it.get("audience") == "prospects" and it.get("map"):
        try:
            rec_rows = json.loads(Path(str(it["map"])).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return dict(base, dry=not commit, sent=0, of=len(rows),
                        problems=["the file's record map could not be read, so the holds cannot be checked again"],
                        next="Nothing was sent; stage it again.")
        try:
            pol = _policy()
            cfg = getattr(pol, "gate", None) or gate.GateConfig()
            # what was sensitive when it was staged, and what is sensitive now: a list added since still holds
            sens = list(dict.fromkeys(list(it.get("sensitive_lists") or []) + SENSITIVE_LISTS))
            sens_tags = list(dict.fromkeys(list(it.get("sensitive_tags") or []) + SENSITIVE_TAGS))
            held, why = recheck(_crm(crm), list(rec_rows), cfg, sens, sens_tags)
        except Exception as exc:  # noqa: BLE001  (no re-check, no upload)
            return dict(base, dry=not commit, sent=0, of=len(rows),
                        problems=["could not check the records again before the upload (%s)" % str(exc)[:200]],
                        next="Nothing was sent; the batch is still staged. Release it again.")
        for u, idx in rec_rows.items():         # one person, one answer: a held house holds its owner's rows
            if u in held:
                drop.update(int(i) for i in idx)
    send = [r for i, r in enumerate(rows) if i not in drop]
    if not commit:
        return dict(base, dry=True, sent=len(send), of=len(rows), would_hold=dict(why),
                    next="A release with commit uploads %d row(s) to Meta. %s" % (len(send), HOW_USED.rstrip(".")))
    if not send:
        ledger.batch_set(int(batch_id), "held", {"held": dict(why)})
        return dict(base, sent=0, of=len(rows), usd=0.0, results={"row(s) uploaded to Meta": 0,
                                                                     "held back": len(drop)},
                    problems=[], next="Nothing was sent: every record in it is held now")
    g = graph if graph is not None else metaaudience.client()
    if hasattr(g, "ready") and not g.ready():
        missing = g.missing() if hasattr(g, "missing") else ["META_ACCESS_TOKEN"]
        return dict(base, sent=0, of=len(rows), usd=0.0,
                    problems=["Meta is not connected for the inbound team (missing: %s); the batch is still staged"
                              % ", ".join(missing)], next="Connect Meta, then release it again.")
    acct = act_id(it.get("account")) or account_of(_profile())
    if not acct:
        return dict(base, sent=0, of=len(rows), usd=0.0,
                    problems=["no Meta ad account is set (ads.meta_ad_account in the inbound profile); the batch is "
                              "still staged"], next="Set the ad account, then release it again.")
    try:
        up = metaaudience.upload(acct, it.get("name") or "SiftStack audience", it.get("description") or "",
                                 it.get("customer_file_source") or "PARTNER_PROVIDED_ONLY",
                                 it.get("schema") or list(sellerseed.META_SCHEMA), send, graph=g)
    except Exception as exc:  # noqa: BLE001  (MetaError or AudienceError: said, the batch stays staged)
        return dict(base, sent=0, of=len(rows), usd=0.0, problems=["Meta refused the upload (%s)" % str(exc)[:200]],
                    next="Nothing changed on our side; the batch is still staged. Release it again once fixed.")
    try:
        state = metaaudience.eligibility(up["audience_id"], acct, graph=g)
    except Exception as exc:  # noqa: BLE001  (the upload stands; only the read-back failed)
        state = {"eligible": None, "size": "unknown", "words": "Meta's size and eligibility could not be read back "
                 "(%s); check the audience in Ads Manager before using it." % str(exc)[:120]}
    problems = []
    if int(up.get("invalid") or 0):
        problems.append("Meta found %d invalid entr%s" % (int(up["invalid"]), "y" if int(up["invalid"]) == 1 else "ies"))
    result = {"audience_id": up["audience_id"], "created": up.get("created"), "replaced": up.get("replaced"),
              "sent": len(send), "received": up.get("received"), "invalid": up.get("invalid"),
              "eligible": state.get("eligible"), "size": state.get("size"), "held": dict(why),
              "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    ledger.batch_set(int(batch_id), "sent", result)
    verb = "created and filled" if up.get("created") else "replaced its people"
    return dict(base, sent=len(send), of=len(rows), usd=0.0,
                results={"row(s) uploaded to Meta": len(send), "held back": len(drop)},
                problems=problems[:3], audience_id=up["audience_id"], eligible=state.get("eligible"),
                next="Audience '%s' %s (%s). %s" % (it.get("name") or "", verb, state.get("size"),
                                                    str(state.get("words") or "").rstrip(".")))
