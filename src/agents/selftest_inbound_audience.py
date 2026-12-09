"""The seller seed and the Meta audiences (Penn): the seller_seed workflow (the sizing, the dry quote, the live trace
through fakes, the staged upload), the metaaudience stage in plan and live (every hold, the sensitive lists, people
only), and the meta_audience release dry and committed through a fake Graph client.

Zero network. SiftMap, SmartSkip, Trestle, Meta and DataSift are fakes at their injection points
(seller_seed.SIFTMAP, SKIP, REAL_CONTACT; metaaudience.CLIENT; inbound_audience.CRM and POLICY). Every vendor key
this machine's .env could hold is blanked for the section. Its own agents database, runs folder, data folder,
workspaces and inbound store, set before anything else touches them. Invented people, streets and numbers only (the
865-555-01xx range).
"""
from __future__ import annotations

import contextlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config
from .selftest_autopilot import EMPLOYEES

NOW = datetime(2026, 11, 17, 13, 30, tzinfo=timezone.utc)
MINE = {"metaaudience": ("inbound_audience", "run_metaaudience", "outreach", False, False)}
RELEASES = {"meta_audience": ("autopilot.inbound_audience", "release_meta_audience")}
WORKFLOWS = ("seller_seed",)
BLANK = ("SMARTSKIP_EMAIL", "SMARTSKIP_PASSWORD", "TRESTLE_PAID_API_KEY", "TRESTLE_API_KEY", "REISIFT_API_KEY",
         "META_ACCESS_TOKEN", "META_APP_ID", "META_APP_SECRET", "AGENTS_DEAL_READS_PER_DAY", "INBOUND_SEED_DAILY_USD",
         "AGENTS_REAL_CONTACT_USD", "INBOUND_PROFILE_JSON")
K = "extra_last_sale_investor_transaction_type"


# ---------------------------------------------------------------------- fakes
def deed(d, price, buyer, seller):
    return {"sale_date": d, "sale_price": price, "buyer_name": buyer, "seller_name": seller, "is_cash_sale": True}


class FakeSiftMap:
    """An invented county's investor purchases: ten houses over the five transaction types."""

    def __init__(self):
        self.searches, self.read = [], []
        row = lambda pid, value, uuid="": {"id": pid, "address": "%s Example St, Sampleton, TN 37999" % pid[1:],  # noqa: E731
                                           "estimatedValue": value, "saved_uuid": uuid}
        self.rows = {
            "pending": [row("h101", 200000), row("h102", 200000, "rec-h102"), row("h107", 190000), row("h108", 150000)],
            "rental": [row("h103", 200000), row("h104", 180000)],
            "wholetail": [row("h105", 210000)],
            "wholesale": [row("h106", 160000)],
            "flip": [row("f201", 240000), row("f202", 330000)],
        }
        self.details = {
            "h101": {"sale_history": [deed("2026-01-10", 60000, "EXAMPLE HOLDINGS LLC", "ESTATE OF SAMPLE PAT"),
                                      deed("1988-06-01", 30000, "SAMPLE PAT", "")], "years_built": 1950},
            "h102": {"sale_history": [deed("2025-12-01", 150000, "DEMO PROPERTIES LLC", "EXAMPLE RENTALS LLC")]},
            "h103": {"sale_history": [deed("2025-06-01", 180000, "SAMPLE INVESTORS LLC", "SAMPLE DANA"),
                                      deed("2005-03-01", 90000, "SAMPLE DANA", "")]},
            "h104": {"sale_history": [deed("2025-08-01", 100000, "SAMPLE INVESTORS LLC", "DEMO NATIONAL BANK")]},
            "h105": {"sale_history": [deed("2025-10-01", 170000, "TEST HOMES LLC", "SAMPLE PAT AND EXAMPLE DANA"),
                                      deed("2019-02-01", 150000, "SAMPLE PAT AND EXAMPLE DANA", "")],
                     "mls_history": [{"status_date": "2025-07-01", "status": "Fail", "price": 229000}]},
            "h106": {"sale_history": [deed("2025-11-01", 90000, "DEMO CAPITAL LLC", "EXAMPLE LAW GROUP PLLC SUBSTITUTE TRUSTEE")]},
            "h107": {"sale_history": [deed("2026-04-01", 160000, "DEMO PROPERTIES LLC", "TESTER MORGAN"),
                                      deed("2020-01-01", 120000, "TESTER MORGAN", "")]},
            "h108": {"sale_history": [deed("2026-02-01", 100000, "DEMO PROPERTIES LLC", "")]},
            "f201": {"sale_history": [deed("2026-03-01", 250000, "PLACEHOLDER JORDAN", "TEST FLIPS LLC"),
                                      deed("2025-09-01", 90000, "TEST FLIPS LLC", "SAMPLE CASEY"),
                                      deed("1999-05-01", 40000, "SAMPLE CASEY", "")], "years_built": 1955},
            "f202": {"sale_history": [deed("2026-02-01", 320000, "DEMO JORDAN", "SAMPLE BUILDERS LLC"),
                                      deed("2024-12-01", 30000, "SAMPLE BUILDERS LLC", "EXAMPLE LAND LLC")],
                     "years_built": 2025},
        }

    def search(self, body):
        self.searches.append(body)
        rows = self.rows.get(body["filters"][K][0], [])
        start = int(body.get("result_index") or 1) - 1
        return {"total_results": len(rows), "data": [dict(r) for r in rows[start:start + 250]]}

    def get_detail(self, pid):
        self.read.append(str(pid))
        return json.loads(json.dumps(self.details[str(pid)]))


NUMBERS = {("Dana", "Sample"): ["8655550111", "8655550112"], ("Pat", "Sample"): ["8655550113"],
           ("Dana", "Example"): ["8655550114"], ("Morgan", "Tester"): ["8655550115"]}
MATCH = {"8655550111", "8655550113", "8655550114", "8655550115"}
LITIGATOR = {"8655550114"}


class FakeSkip:
    def __init__(self):
        self.calls, self.details = [], {}

    def configured(self):
        return True

    def trace(self, subjects):
        self.calls.append(["%s %s at %s" % (s.first, s.last, s.street) for s in subjects])
        found, self.details = {}, {}
        for s in subjects:
            nums = NUMBERS.get((s.first, s.last), [])
            if nums:
                found[s.record_uuid] = [{"number": n, "type": "MOBILE"} for n in nums]
            self.details[s.record_uuid] = {"mailing_city": "Sampleton", "mailing_state": "TN", "mailing_zip": "37999",
                                           "deceased": s.first == "Morgan"}
        return found, round(0.15 * len(found), 2)


class FakeRealContact:
    def __init__(self):
        self.calls = []

    def __call__(self, key, name, phone, state):
        self.calls.append((name, phone))
        return {"phone.name_match": phone in MATCH, "phone.contact_grade": "A",
                "add_ons": {"litigator_checks": {"phone.is_litigator_risk": phone in LITIGATOR}}}


class FakeGraph:
    def __init__(self, ready=True, existing=None, eligible=True):
        self.token = "tok-test" if ready else ""
        self.existing = existing or []
        self.eligible = eligible
        self.posts, self.gets = [], []

    def ready(self):
        return bool(self.token)

    def missing(self):
        return [] if self.token else ["META_ACCESS_TOKEN"]

    def pages(self, path, max_pages=20, **params):
        self.gets.append((path, params))
        return list(self.existing)

    def get(self, path, **params):
        self.gets.append((path, params))
        if "is_eligible_for_sac_campaigns" in str(params.get("fields")):
            return {"id": path, "is_eligible_for_sac_campaigns": self.eligible}
        return {"id": path, "name": "x", "approximate_count_lower_bound": 1000, "approximate_count_upper_bound": 1300,
                "operation_status": {"code": 200, "description": "Normal"}, "delivery_status": {"code": 200}}

    def post(self, path, data):
        self.posts.append((path, json.loads(json.dumps(data))))
        if path.endswith("/customaudiences"):
            return {"id": "5550001"}
        n = len((data.get("payload") or {}).get("data") or [])
        return {"audience_id": path.split("/")[0], "session_id": data["session"]["session_id"], "num_received": n,
                "num_invalid_entries": 0, "invalid_entry_samples": []}


def rec(u, first, last, *, owner_uuid="", company="", status="", tags=(), lists=(), emails=(), phones=(),
        deceased=False):
    return {"uuid": u, "status": status, "mls": "", "tags": [{"title": t} for t in ("Top 1000",) + tuple(tags)],
            "lists": [{"title": x} for x in lists],
            "address": {"street": "%s Example St" % u[1:], "city": "Sampleton", "state": "TN", "postal_code": "37999"},
            "owner": {"uuid": owner_uuid or "o-" + u, "first_name": first, "last_name": last, "company": company,
                      "deceased": deceased, "opt_out": False, "dnc": False, "do_not_mail_ever": False, "type": "person",
                      "emails": [{"email": e} for e in emails],
                      "phones": [{"number": n, "status": st, "type": "MOBILE", "tags": [{"title": t} for t in tg]}
                                 for n, st, tg in phones],
                      "address": {"street": "1 Sample Rd", "city": "Knoxville", "state": "TN", "postal_code": "37917"}}}


def records() -> dict:
    out = [
        rec("p1", "Pat", "Sample", emails=("pat.sample@example.com", "other.person@example.com"),
            phones=(("8655550101", "", ("Dial First",)), ("8655550102", "WRONG", ()), ("8655550103", "", ("Drop",)))),
        rec("p2", "Dana", "Example", phones=(("8655550104", "CORRECT", ()), ("8655550105", "", ("Dial Second",)))),
        rec("p3", "Casey", "Sample", status="new_lead", phones=(("8655550106", "", ()),)),
        rec("p4", "", "", company="EXAMPLE HOLDINGS LLC", phones=(("8655550107", "", ()),)),
        rec("p5", "Jordan", "Tester", lists=("Probate",), phones=(("8655550108", "", ()),)),
        rec("p6", "Morgan", "Tester", tags=("Do Not Market",), phones=(("8655550109", "", ()),)),
        rec("p7", "Riley", "Sample", phones=(("8655550110", "DNC", ()),)),
        rec("p8", "Avery", "Example", deceased=True, phones=(("8655550116", "", ()),)),
        rec("p9", "Pat", "Sample", owner_uuid="o-p1", emails=("pat.sample@example.com",),
            phones=(("8655550101", "", ("Dial First",)),)),
        rec("p10", "Sample", "Family Trust", phones=(("8655550117", "", ()),)),
    ]
    return {r["uuid"]: r for r in out}


def _slug(title: str) -> str:
    return title.strip().lower().replace(" ", "-")


class FakeCRM:
    def __init__(self, recs: dict):
        self.recs = recs
        self.ignore_properties = False
        self.searches, self.reads = [], 0

    def tag_uuid(self, title):
        return "tag-" + _slug(title)

    def list_uuid(self, title):
        return "list-" + _slug(title)

    def _row(self, r):
        ow = r["owner"]
        return {"uuid": r["uuid"], "status": r.get("status") or "", "do_not_mail_ever": False,
                "owner": {"first_name": ow.get("first_name"), "last_name": ow.get("last_name"), "company": ow.get("company")}}

    def rows(self, must, cap=10000):
        self.searches.append(json.loads(json.dumps(must)))
        out = []
        for r in self.recs.values():
            tags = {"tag-" + _slug(t["title"]) for t in r.get("tags") or []}
            lists = {"list-" + _slug(x["title"]) for x in r.get("lists") or []}
            if "any_tags" in must and not set(must["any_tags"]) & tags:
                continue
            if "any_lists" in must and not set(must["any_lists"]) & lists:
                continue
            if "properties" in must and not self.ignore_properties and r["uuid"] not in must["properties"]:
                continue
            out.append(self._row(r))
        return out[:cap]

    def record(self, uuid):
        self.reads += 1
        return json.loads(json.dumps(self.recs[uuid]))


def playbook(mode: str = "plan", **conv) -> dict:
    block = {"kind": "metaaudience", "owner": "ads", "mode": mode, "schedule": "4th 05:40", "min_people": 1}
    block.update(conv)
    return {"business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
            "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": ["Sam"]},
            "stages": {"inbound_audiences": block}}


_TASK = [700]


def task(inputs: dict | None = None) -> dict:
    _TASK[0] += 1
    return {"id": _TASK[0], "agent": "ads", "workflow": "seller_seed", "source": "slack", "slack_channel": "C1",
            "slack_thread": "7.%d" % _TASK[0], "payload": json.dumps({"inputs": inputs or {}, "details": ""})}


def _no_dash(text: str) -> bool:
    return chr(0x2014) not in (text or "") and chr(0x2013) not in (text or "")


# ---------------------------------------------------------------------- the harness
@contextlib.contextmanager
def registered():
    """This area's kind, release and workflow registered for the section and put back exactly as they were (after
    integration the shared tables hold them already and nothing is added)."""
    from . import channels, release
    from .autopilot import policy, registry
    from .workflows import REGISTRY
    added_extra = [k for k in MINE if k not in registry.EXTRA]
    registry.EXTRA.update({k: MINE[k] for k in added_extra})
    saved = (policy.KINDS, policy.NO_PRESETS, dict(policy.SPEND_BY_KIND), dict(channels.KIND_DEPARTMENT))
    policy.KINDS = tuple(dict.fromkeys(tuple(policy.KINDS) + tuple(MINE)))
    policy.NO_PRESETS = tuple(dict.fromkeys(tuple(policy.NO_PRESETS) + tuple(MINE)))
    for k, row in MINE.items():
        policy.SPEND_BY_KIND.setdefault(k, row[2])
        channels.KIND_DEPARTMENT.setdefault(k, "marketing")
    added_rel = [k for k in RELEASES if k not in release.RELEASE]
    release.RELEASE.update({k: RELEASES[k] for k in added_rel})
    added_wf = [k for k in WORKFLOWS if k not in REGISTRY]
    REGISTRY.update({k: k for k in added_wf})
    try:
        yield
    finally:
        for k in added_extra:
            registry.EXTRA.pop(k, None)
        policy.KINDS, policy.NO_PRESETS = saved[0], saved[1]
        policy.SPEND_BY_KIND.clear()
        policy.SPEND_BY_KIND.update(saved[2])
        channels.KIND_DEPARTMENT.clear()
        channels.KIND_DEPARTMENT.update(saved[3])
        for k in added_rel:
            release.RELEASE.pop(k, None)
        for k in added_wf:
            REGISTRY.pop(k, None)


def run(check, tmp: Path) -> None:
    from . import store
    base = Path(tmp) / "inbound_audience"
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.WORKSPACES_DIR, config.MODE)
    env_keys = ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR") + BLANK
    env_keep = {k: os.environ.get(k) for k in env_keys}
    config.DATA_DIR = base
    config.DB_PATH = base / "agents.db"
    config.RUNS_DIR = base / "runs"
    config.WORKSPACES_DIR = base / "workspaces"
    base.mkdir(parents=True, exist_ok=True)
    os.environ["INBOUND_DATA_DIR"] = str(base / "inbound")
    os.environ["AGENTS_DATA_DIR"] = str(base)
    for k in BLANK:
        os.environ.pop(k, None)
    store.init()
    from inbound import meta, metaaudience
    from .autopilot import inbound_audience as ia
    from .workflows import seller_seed as ssw
    saved = (ssw.SIFTMAP, ssw.SKIP, ssw.REAL_CONTACT, ssw.PROFILE, ssw.NOW, ia.PROFILE, ia.CRM, ia.POLICY,
             metaaudience.CLIENT, metaaudience.NEW_SESSION, meta.CLIENT)
    try:
        from inbound import profile as profile_mod
        example = profile_mod.load(example_ok=True)
        example["ads"]["meta_ad_account"] = "act_5550100"        # an invented ad account
        ssw.PROFILE = ia.PROFILE = example
        ssw.NOW = NOW
        meta.CLIENT = FakeGraph()                                 # nothing reaches Meta, whatever path is taken
        metaaudience.NEW_SESSION = lambda: 777001
        with registered():
            _workflow(check, ssw)
            _stage_and_release(check, ia, metaaudience)
            _word_catch(check, ia, ssw)
            _blocks(check, ia)
    finally:
        (ssw.SIFTMAP, ssw.SKIP, ssw.REAL_CONTACT, ssw.PROFILE, ssw.NOW, ia.PROFILE, ia.CRM, ia.POLICY,
         metaaudience.CLIENT, metaaudience.NEW_SESSION, meta.CLIENT) = saved
        config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.WORKSPACES_DIR, config.MODE = keep
        for k, v in env_keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------------- the workflow
def _workflow(check, ssw) -> None:
    from inbound import sellerseed
    from . import store
    from .autopilot import ledger
    sm = FakeSiftMap()
    ssw.SIFTMAP = sm
    config.MODE = "dry"
    reads_key = "deals:siftmap_reads:%s" % store.today()

    t = task({"county": "Knox, TN", "months": "24", "sample": "150"})
    r = ssw.run(t)
    s = r.get("sizing") or {}
    check(r.get("ok") and r["county"] == "Knox County, TN" and r["counts"] == {"pending": 4, "wholesale": 1, "wholetail": 1,
                                                                              "rental": 2, "flip": 2},
          "the counts come from one SiftMap search per investor transaction type, in the county")
    first = sm.searches[0]
    since = (NOW.date() - timedelta(days=round(24 * 30.44))).isoformat()
    check(first["filters"][K] == ["pending"] and first["addresses"][0]["search"] == "Knox"
          and first["filters"]["extra_last_sale_date_min"] == since and first["result_index"] == 1,
          "the type goes as a list, the county by its bare name, the window from the months asked")
    check(r["read_new"] == 10 and int(store.kv_get(reads_key) or 0) == 10,
          "every sampled deed is read once and counted against the deal workflows' day budget")
    check(s.get("readable") == 6 and s.get("sample") == 9 and r["skipped"] == {"new construction (the earlier deed sold land, not a house)": 1},
          "a flip of a new house is left out; the rest go to the sizing")
    check({k: v["count"] for k, v in (s.get("excluded") or {}).items()} == {"bank": 1, "trustee": 1, "unreadable": 1},
          "a lender's sale, a trustee's deed and a deed with no seller are left out and counted with why")
    want = {"inherited": 0.1667, "repairs": 0.3333, "landlord": 0.1667, "moving": 0.3333,
            "coowned": 0.1667, "general": 0.1667}
    check(s.get("shares") == want, "the shares by avatar over the readable sales: %s" % s.get("shares"))
    check(r["order"][:2] == ["repairs", "moving"], "the launch order puts the largest shares first")
    loaded = sellerseed.load_sizing("Knox, TN")
    check(loaded and loaded["as_of"] == "2026-11-17" and loaded["readable"] == 6,
          "the sizing is saved where the avatars report and the micro setups read it")
    files = Path(r["run_dir"]) / "files"
    check(all((files / n).exists() for n in r["files"]) and len(r["files"]) == 2, "the sizing JSON and the sample CSV are written")
    csv_text = (files / r["files"][1]).read_text(encoding="utf-8")
    check("865" not in csv_text and "@" not in csv_text and "SAMPLE CASEY" not in csv_text
          and "ESTATE OF SAMPLE PAT" not in csv_text and "DEMO NATIONAL BANK" in csv_text
          and "EXAMPLE RENTALS LLC" in csv_text,
          "the sampled sales file names organizations only (never a person or an estate) and carries no contact data")
    text = ssw.render(t, r)
    check("Of 6 investor purchases with a readable homeowner seller" in text and "33% Needs work" in text
          and "17% Inherited house" in text and "Launch order" in text and _no_dash(text),
          "the reply gives the shares in the avatars' names and the launch order")
    check("No Google file" in text and "No lookalike" in text and "Housing ad set" in text,
          "the reply says no Google file, no lookalike, and how the list is used")
    check(ledger.batches() == [], "a sizing stages nothing")

    r2 = ssw.run(task({"county": "47093"}))
    check(r2.get("ok") and r2["read_new"] == 0 and r2["read_cached"] == 10 and int(store.kv_get(reads_key) or 0) == 10,
          "asking again reads nothing new: the deeds are kept 30 days")

    bad = ssw.run(task({"county": "Nosuch County, ZZ"}))
    check(not bad.get("ok") and "could not find the county" in bad.get("problem", ""), "an unknown county is said, not raised")

    # the trace, on a dry box: the quote and what would happen
    t = task({"county": "Knox, TN", "trace": "yes"})
    r = ssw.run(t)
    tr = r.get("trace") or {}
    check(tr.get("dry") and tr.get("people") == 5 and abs(tr.get("quote", 0) - 1.20) < 0.001,
          "a dry box quotes the five people the deeds name (people only; the estate names nobody living): $1.20")
    check("this box is dry" in ssw.render(t, r), "the reply says nothing was bought")

    # live: over the cap, then the real thing through the fakes
    config.MODE = "live"
    skip, rc = FakeSkip(), FakeRealContact()
    ssw.SKIP, ssw.REAL_CONTACT = skip, rc
    os.environ["TRESTLE_API_KEY"] = "test-key-no-network"
    try:
        r = ssw.run(task({"county": "Knox, TN", "trace": "yes", "max_usd": "1"}))
        check("over max_usd" in (r["trace"].get("note") or "") and not skip.calls,
              "a quote over max_usd buys nothing")
        t = task({"county": "Knox, TN", "trace": "yes", "max_usd": "50"})
        r = ssw.run(t)
        tr = r["trace"]
        check(len(skip.calls) == 1 and len(skip.calls[0]) == 5 and all("Example St" in x for x in skip.calls[0]),
              "each person is traced at the sold house's address, in one order")
        check(len(rc.calls) == 4 and tr.get("matched") == 2 and tr.get("rows") == 2 and tr.get("deceased") == 1,
              "only numbers Real Contact matches to the name are kept; a litigator's and a deceased person's never")
        check(abs(store.spent(task_id=t["id"]) - 0.72) < 0.001 and abs(tr.get("spent", 0) - 0.72) < 0.001,
              "SmartSkip ($0.15 a hit) and Real Contact ($0.03 a check) are booked to the task")
        b = ledger.batch(tr["batch"]) or {}
        it = (b.get("items") or [{}])[0]
        check(b.get("kind") == "meta_audience" and b.get("stage") == "inbound_audiences" and b.get("status") == "staged"
              and it.get("customer_file_source") == "PARTNER_PROVIDED_ONLY" and it.get("audience") == "seller_seed",
              "the hashed file is staged as a meta_audience batch under inbound_audiences, partner-provided")
        rows = sellerseed.read_meta_file(it["file"])
        phones = {x[1] for x in rows}
        want = {sellerseed.meta_row({"phone": n})[1] for n in ("8655550111", "8655550113")}
        check(phones == want and len(rows) == 2 and it["sha256"] == sellerseed.file_sha256(it["file"]),
              "the file holds the two matched numbers, hashed")
        text = ssw.render(t, r)
        check("release batch %d" % tr["batch"] in text and "No Google file" in text and _no_dash(text),
              "the reply names the batch to release and the platform rules")
        again = ssw.run(task({"county": "Knox, TN", "trace": "yes"}))
        check(len(skip.calls) == 1 and len(rc.calls) == 4 and "already staged" in (again["trace"].get("staged") or ""),
              "asking again never pays twice: people and numbers are remembered, the same file is not staged twice")
        seed_batches = [x for x in ledger.batches() if x["kind"] == "meta_audience"]
        check(len(seed_batches) == 1, "one seed batch waits for a person")
    finally:
        os.environ.pop("TRESTLE_API_KEY", None)
        ssw.SKIP, ssw.REAL_CONTACT = None, None
        config.MODE = "dry"
    src = Path(ssw.__file__).read_text(encoding="utf-8")
    check("add-properties" not in src and "upsert" not in src, "the seller seed never creates a DataSift record")


# ---------------------------------------------------------------------- the stage and the release
def _stage_and_release(check, ia, metaaudience) -> None:
    from inbound import sellerseed
    from . import release
    from .autopilot import ledger, policy, sweep
    crm = FakeCRM(records())
    ia.CRM = crm
    before = {b["id"] for b in ledger.batches()}

    pol = policy.parse(playbook("plan"), EMPLOYEES)
    out = sweep.run("inbound_audiences", crm=crm, now=NOW, pol=pol, sources={}, scorer=object())
    check(out.head.startswith("Would stage a Meta audience 'SiftStack prospects Knox and Blount TN' of 2 people (3 rows) "
                              "from 10 records tagged Top 1000"),
          "a plan run says what it would stage: %s" % out.head)
    tally = dict(out.tally)
    want = {"held back: a company or trust owns it (people only)": 2,
            "held back: a sensitive list or tag (list Probate)": 1,
            "held back: a number on it is marked do not call": 1,
            "same owner as another house (one person)": 1}
    check(all(tally.get(k) == n for k, n in want.items()), "companies, trusts, a sensitive list, a do-not-call number "
                                                            "and a second house of one owner: %s" % tally)
    check(sum(n for k, n in tally.items() if "lead" in k) == 1 and sum(n for k, n in tally.items() if "Market" in k) == 1
          and sum(n for k, n in tally.items() if "death" in k or "deceased" in k or "died" in k) == 1,
          "a lead, Do Not Market and a possible death are held by the gate: %s" % tally)
    check({b["id"] for b in ledger.batches()} == before and out.batch == 0, "a plan run stages nothing")
    check(crm.reads == 7, "only records that pass the search row's checks are opened (%d)" % crm.reads)
    few = sweep.run("inbound_audiences", crm=crm, now=NOW, pol=policy.parse(playbook("plan", min_people=100), EMPLOYEES),
                    sources={}, scorer=object())
    check(few.head.startswith("Only 2 people passed the holds") and crm.reads == 7,
          "too few people for Meta: nothing staged, and the records read last time are reused")

    config.MODE = "live"
    live = policy.parse(playbook("live"), EMPLOYEES)
    ia.POLICY = live
    try:
        out = sweep.run("inbound_audiences", crm=crm, now=NOW, pol=live, sources={}, scorer=object())
        bid = out.batch
        b = ledger.batch(bid) if bid else {}
        it = (b.get("items") or [{}])[0]
        rec_map = json.loads(Path(it.get("map") or "").read_text(encoding="utf-8")) if it.get("map") else {}
        check(bid and b["kind"] == "meta_audience" and it.get("rows") == 3 and it.get("people") == 2
              and set(rec_map) == {"p1", "p2", "p9"} and rec_map["p1"] == rec_map["p9"],
              "a live run stages the hashed file with a map from each record to its rows")
        rows = sellerseed.read_meta_file(it["file"])
        named = sellerseed.meta_row({"email": "pat.sample@example.com"})[0]
        stranger = sellerseed.meta_row({"email": "other.person@example.com"})[0]
        flat = {v for r in rows for v in r}
        check(named in flat and stranger not in flat and sellerseed.meta_row({"phone": "8655550102"})[1] not in flat
              and sellerseed.meta_row({"phone": "8655550103"})[1] not in flat,
              "only the email with the owner's name, and never a wrong or a Drop number")
        check("for a person to release" in out.head and sweep.WAITING_RX.search(out.head),
              "the head says it waits for a person to release it")
        again = sweep.run("inbound_audiences", crm=crm, now=NOW, pol=live, sources={}, scorer=object())
        check(again.batch == 0 and "already staged as batch %d" % bid in again.head, "the same file is not staged twice")

        dry = release.run(bid, commit=False)
        check(dry.get("dry") and dry["sent"] == 3 and dry["of"] == 3, "a dry release says what it would upload")
        crm.recs["p2"]["status"] = "new_lead"                       # Dana became a lead after the batch was staged
        g = FakeGraph()
        metaaudience.CLIENT = g
        res = release.run(bid, commit=True)
        paths = [p for p, _ in g.posts]
        create = g.posts[0][1] if g.posts else {}
        users = [d for p, d in g.posts if p.endswith("/users")]
        check(res["sent"] == 1 and res["of"] == 3 and res["results"] == {"row(s) uploaded to Meta": 1, "held back": 2},
              "the release checks again: a record that became a lead is held, the rest uploaded")
        check(paths == ["act_5550100/customaudiences", "5550001/users"] and create.get("subtype") == "CUSTOM"
              and create.get("customer_file_source") == "PARTNER_PROVIDED_ONLY",
              "the audience is created as a customer list, partner-provided, then filled")
        check(users and users[0]["payload"]["schema"] == sellerseed.META_SCHEMA and users[0]["payload"]["is_raw"] is True
              and users[0]["session"] == {"session_id": 777001, "batch_seq": 1, "last_batch_flag": True,
                                          "estimated_num_total": 1},
              "the people go up hashed, in one session")
        check("include it in a Housing ad set" in res["next"] and "never as a lookalike" in res["next"]
              and "LOOKALIKE" not in json.dumps(g.posts) and ledger.batch(bid)["status"] == "sent",
              "the release says how a Housing ad set may use it, never a lookalike, and the batch reads sent")
        check(any("properties" in m for m in crm.searches), "the re-check searches the batch's own records")
        line = release.task_render({}, {"released": True, "batch": bid, "result": res})
        check(line.startswith("Batch %d released: 1 of 3 sent" % bid) and _no_dash(line), "the release reads well in Slack")

        # the seed batch: no records to check, and an audience of that name already there is replaced
        seed = next(x for x in ledger.batches(status="staged") if x["kind"] == "meta_audience")
        seed_item = ledger.batch(seed["id"])["items"][0]
        g2 = FakeGraph(existing=[{"id": "5550002", "name": seed_item["name"], "subtype": "CUSTOM"}])
        metaaudience.CLIENT = g2
        res = release.run(seed["id"], commit=True)
        check(res["sent"] == 2 and [p for p, _ in g2.posts] == ["5550002/usersreplace"],
              "the seed audience already on the account has its people replaced, not a second one made")

        # what stops a release
        p = sellerseed.base_dir() / "audiences" / "tamper.csv"
        sellerseed.write_meta_file([sellerseed.meta_row({"phone": "8655550101"})], p)
        tb = ledger.batch_create("inbound_audiences", "meta_audience",
                                 [dict(it, key="tamper", file=str(p), rows=1, sha256="0" * 64, map="")], 0.0)
        res = release.run(tb, commit=True)
        check(res["sent"] == 0 and "changed" in res["problems"][0] and ledger.batch(tb)["status"] == "staged",
              "a file that changed after staging is never uploaded")
        ledger.batch_set(tb, "cancelled", {})
        crm.recs["p2"]["status"] = ""
        out = sweep.run("inbound_audiences", crm=crm, now=NOW, pol=live, sources={}, scorer=object())
        check(out.batch == 0 and out.head.startswith("The prospects audience was uploaded on")
              and "batch %d" % bid in out.head and crm.reads == 7,
              "once a person has uploaded it, the stage waits resend_days before building it again (nothing read)")
        crm.recs["p11"] = rec("p11", "Quinn", "Example", phones=(("8655550118", "", ("Dial First",)),))
        soon = policy.parse(playbook("live", resend_days=0), EMPLOYEES)
        out = sweep.run("inbound_audiences", crm=crm, now=NOW, pol=soon, sources={}, scorer=object())
        nb = out.batch
        check(nb and ledger.batch(nb)["items"][0]["people"] == 3, "with resend_days 0 a changed list is staged again")
        metaaudience.CLIENT = FakeGraph(ready=False)
        res = release.run(nb, commit=True)
        check(res["sent"] == 0 and "not connected" in res["problems"][0] and ledger.batch(nb)["status"] == "staged",
              "with Meta not connected nothing is sent and the batch stays staged")
        crm.ignore_properties = True
        metaaudience.CLIENT = FakeGraph()
        res = release.run(nb, commit=True)
        check(res["sent"] == 0 and "could not check the records again" in res["problems"][0]
              and ledger.batch(nb)["status"] == "staged",
              "a records search that ignores the batch's own records stops the upload")
        crm.ignore_properties = False
        from . import channels
        prof = ia.PROFILE
        ia.PROFILE = dict(prof, ads=dict(prof["ads"], meta_ad_account=""))
        crm.recs["p12"] = rec("p12", "Rowan", "Sample", phones=(("8655550119", "", ("Dial Second",)),))
        try:
            out = sweep.run("inbound_audiences", crm=crm, now=NOW, pol=soon, sources={}, scorer=object())
        finally:
            ia.PROFILE = prof
        check(out.batch and out.problems and all(channels.classify(p, "metaaudience") == "setup" for p in out.problems),
              "no ad account in the profile is said once, read as a setting to make: %s" % out.problems)
    finally:
        config.MODE = "dry"
        ia.POLICY = None
        metaaudience.CLIENT = None


def _word_catch(check, ia, ssw) -> None:
    """Sensitive is the settings plus a word catch no setting turns off, one person is one answer, the release
    finds a sensitive list or tag anywhere in the account, and an estate's people are never traced."""
    from .autopilot import policy, sweep
    feeds = ["Foreclosure", "Probate", "Obituary", "Curative Title", "Tax Sale", "Tax Delinquent", "Tax Delinquent Notice",
             "Eviction", "Code Violation", "Condemned", "Divorce", "Public Sale", "Court Order", "Trustee Deed", "Liens",
             "Substitute Trustee", "Pre-Foreclosures - Notice of Default", "Pre-Probate/Deceased", "Estate and Heirs",
             "Judgments", "Bankruptcy", "Utility Shut-Off", "Bank Owned (REO)", "Arrests"]
    missed = [t for t in feeds if not ia.is_sensitive(t)]
    check(not missed, "every county feed and DataSift distress list is caught by its words alone: %s" % missed)
    tags = ["FTM", "Courthouse Data", "Verify Deceased", "Death Reported", "Heir Identified", "Tax Sale Redemption",
            "Auction Soon", "Estate Sold", "Liens Released", "Still Owned After Sale", "Obituary 30+ Days", "has_auction",
            "tax_delinquent", "code_violation", "Before Executor"]
    missed = [t for t in tags if not ia.is_sensitive(t, ia.SENSITIVE_TAGS)]
    check(not missed, "death, auction, lien, estate and court tags are caught: %s" % missed)
    plain = ["Top 1000", "Absentee Owners", "Vacant", "Tired Landlord", "High Equity", "Senior Owners", "Agency",
             "Dream 100", "Dial First", "Their Choice", "Mail Only", "Litigator Checked", "Dispo - VIP Buyers"]
    over = [t for t in plain if ia.is_sensitive(t, ia.SENSITIVE_TAGS)]
    check(not over, "ordinary lists and tags are not caught (the word catch is not the whole account): %s" % over)
    w1 = rec("w1", "Lee", "Sample", lists=("Knox Liens 2026",), phones=(("8655550120", "", ("Dial First",)),))
    w2 = rec("w2", "Lee", "Sample", owner_uuid="o-w1", phones=(("8655550120", "", ("Dial First",)),))
    w3 = rec("w3", "Kim", "Example", tags=("Liens Released",), phones=(("8655550121", "", ("Dial First",)),))
    w4 = rec("w4", "Ash", "Sample", lists=("Absentee Owners",), phones=(("8655550122", "", ("Dial Second",)),))
    w5 = rec("w5", "Sky", "Example", phones=(("8655550123", "", ("Dial First",)),))
    hits = [ia.sensitive_hit(r, ia.SENSITIVE_LISTS, ia.SENSITIVE_TAGS) for r in (w1, w3, w4)]
    check(hits == ["list Knox Liens 2026", "tag Liens Released", ""], "an install's own list name is caught: %s" % hits)
    crm = FakeCRM({r["uuid"]: r for r in (w1, w2, w3, w4, w5)})
    ia.CRM = crm
    pol = policy.parse(playbook("plan", resend_days=0), EMPLOYEES)     # the earlier upload does not make it wait
    out = sweep.run("inbound_audiences", crm=crm, now=NOW, pol=pol, sources={}, scorer=object())
    tally = dict(out.tally)
    check(out.head.startswith("Would stage a Meta audience 'SiftStack prospects Knox and Blount TN' of 2 people")
          and tally.get("held back: another house of the same owner is held (a sensitive list or tag)") == 1
          and "same owner as another house (one person)" not in tally,
          "an owner with one house on a sensitive list is held whole, the clean house too: %s | %s" % (out.head, tally))
    crm._lists = {"knox liens 2026": "x", "absentee owners": "x", "pre-foreclosures - notice of default": "x"}
    crm._tags = {"top 1000": "x", "liens released": "x", "dial first": "x", "their choice": "x"}
    w4["lists"].append({"title": "Pre-Foreclosures - Notice of Default"})      # DataSift attached it after staging
    held, why = ia.recheck(crm, ["w1", "w2", "w3", "w4", "w5"], None, [], [])
    check(held == {"w1", "w3", "w4"} and any(m.get("any_lists") for m in crm.searches[-2:]),
          "the release finds a sensitive list or tag anywhere in the account, even one no setting names: %s" % sorted(held))
    estate = {"seller_type": "estate", "seller_name": "ESTATE OF SAMPLE PAT BY EXAMPLE DANA EXECUTOR",
              "address": "9 Example St, Sampleton, TN 37999", "id": "e1"}
    person = {"seller_type": "individual", "seller_name": "TESTER MORGAN", "address": "8 Example St, Sampleton, TN 37999",
              "id": "e2"}
    got = ssw.people_of([estate, person])
    check([(p["first"], p["last"]) for p in got] == [("Morgan", "Tester")],
          "an estate's executor is never traced for Meta (it would reveal a death); a person who sold is: %s" % got)


def _blocks(check, ia) -> None:
    from .autopilot import policy
    good = policy.parse(playbook("plan"), EMPLOYEES).stage("inbound_audiences")
    check(ia.block_problems(good) == [], "a correct block has no problems")
    bad = policy.parse(playbook("plan"), EMPLOYEES).stage("inbound_audiences")
    bad.params.update({"sensitve_lists": ["Probate"], "customer_file_source": "LOOK", "audience_name": "Prospects",
                       "max_reads": -1})
    probs = " | ".join(ia.block_problems(bad))
    check("did you mean sensitive_lists" in probs and "customer_file_source must be one of" in probs
          and "{market}" in probs and "max_reads must be" in probs, "typos and bad values are refused: %s" % probs)
