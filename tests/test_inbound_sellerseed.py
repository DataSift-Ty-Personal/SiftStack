"""The seller seed (src/inbound/sellerseed.py) and the Meta audience client (src/inbound/metaaudience.py).

Zero network: the Meta client is a fake. Invented people and streets only; numbers in the 865-555-01xx range.
The SHA-256 values below were computed separately (hashlib over the normalized strings named beside them).
"""
from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from inbound import metaaudience, sellerseed as ss  # noqa: E402

H = {
    "pat.sample@example.com": "22ec08cb6a9272789a6360b339b5cfc9ec7dc6ff55719c8f85d605c00df9e60d",
    "18655550101": "22767b8c7d8163288e7ec395ef7135a8c7b57e4e0159fba229ab6f8412bc77aa",
    "pat": "68d753f055b1a15b39499fdbbe86d614f986d0e50e62817b38e86b20a0935f82",
    "osample": "fae5778e41c61aa2c56fce946dfc6d47cb0f84aaeed31bf6c7f8edfb962394bb",
    "knoxville": "0c56ee155019adca6c9429f87773ba7f76f5a19b0b72bbbf26b3dc2ccd71629b",
    "newmarket": "ab73d4bfb50d877ffdc71c3f855b2f77db27ec448fb73f5e16c77a6aa30b386c",
    "tn": "193d984cc43c234ce581f221496f1965ff3be1a7f416f8ea6ed83e7b96a132a2",
    "37917": "d36b091c5e9e887a1f9ae0b3a1a610531ec35b3547b1b4785669b1e6e9bb8251",
    "02134": "1f75e2dac5b82521f112e293235aaeeb5dad684c5ede8469c1ec015b22bba44c",
    "us": "79adb2a2fce5c6ba215fe5f27f532d4e7edbac4b6a5e09e1ef3a08084a904621",
    "dana": "2c9e0a2585dc7406589a3724f0027811506e0f133726303a15d6779d532a2573",
    "example": "50d858e0985ecc7f60418aaf0cc5ab587f42c2570a884095a9e8ccacd0f6545c",
}


# ---------------------------------------------------------------------- classify_seller
@pytest.mark.parametrize("name,kind", [
    ("ESTATE OF SAMPLE PAT", "estate"),
    ("SAMPLE PAT EST", "estate"),
    ("SAMPLE DANA HEIR OF SAMPLE PAT", "estate"),
    ("SAMPLE PAT EXECUTOR", "estate"),
    ("SAMPLE PAT REVOCABLE LIVING TRUST", "trust"),
    ("SAMPLE PAT TR", "trust"),
    ("SAMPLE PAT CO TRUSTEE", "trust"),
    ("SUCCESSOR TRUSTEE OF THE SAMPLE FAMILY TRUST", "trust"),
    ("EXAMPLE HOLDINGS LLC", "company"),
    ("SAMPLE HOMES L.L.C.", "company"),
    ("SAMPLE REAL ESTATE LLC", "company"),
    ("SAMPLE & SONS", "company"),
    ("COUNTY LINE PROPERTIES LLC", "company"),
    ("DEMO NATIONAL BANK", "bank"),
    ("FEDERAL NATIONAL MORTGAGE ASSOCIATION", "bank"),
    ("SECRETARY OF HOUSING AND URBAN DEVELOPMENT", "bank"),
    ("SAMPLE CREDIT UNION", "bank"),
    ("DEMO MORTGAGE LOAN TRUST 2019-1", "bank"),
    ("SAMPLE COUNTY", "government"),
    ("CITY OF SAMPLETON", "government"),
    ("STATE OF TENNESSEE", "government"),
    ("SAMPLE PAT SUBSTITUTE TRUSTEE", "trustee"),
    ("EXAMPLE LAW GROUP PLLC SUCCESSOR TRUSTEE UNDER DEED OF TRUST", "trustee"),
    ("EXAMPLE TITLE LLC TRUSTEE", "trustee"),
    ("SAMPLE PAT AND EXAMPLE DANA", "coowners"),
    ("Pat Sample and Dana Example", "coowners"),
    ("SAMPLE PAT", "individual"),
    ("SAMPLE PAT & DANA", "individual"),
    ("SAMPLE PAT AND SAMPLE DANA", "individual"),
    ("Pat Sample and Dana Sample", "individual"),
    ("SAMPLE PAT LIFE ESTATE", "individual"),
])
def test_classify_seller(name, kind):
    assert ss.classify_seller(name) == kind
    assert kind in ss.SELLER_TYPES


def test_a_word_inside_a_name_never_counts():
    # BANK inside WILLBANKS, and BANKS, are not a bank; ESTATES is not ESTATE
    assert ss.classify_seller("WILLBANKS PAT") == "individual"
    assert ss.classify_seller("SAMPLEBANKS DANA") == "individual"
    assert ss.classify_seller("OAK ESTATES EXAMPLE") == "individual"
    assert ss.classify_seller("") == ""
    assert ss.classify_seller("   ") == ""


def test_named_people():
    assert ss.named_people("SAMPLE PAT AND EXAMPLE DANA") == [("Pat", "Sample"), ("Dana", "Example")]
    assert ss.named_people("SAMPLE PAT & DANA") == [("Pat", "Sample"), ("Dana", "Sample")]
    assert ss.named_people("Pat Sample") == [("Pat", "Sample")]
    assert ss.named_people("SAMPLE PAT J") == [("Pat", "Sample")]
    # an estate names a living person only as its executor, administrator or heir
    assert ss.named_people("TESTER JORDAN EST BY SAMPLE DANA EXECUTRIX") == [("Dana", "Sample")]
    assert ss.named_people("ESTATE OF SAMPLE PAT") == []
    assert ss.named_people("HEIRS OF SAMPLE PAT") == []
    assert ss.named_people("DEMO NATIONAL BANK EXECUTOR OF ESTATE OF SAMPLE PAT") == []   # a bank is not a person
    for nobody in ("EXAMPLE HOLDINGS LLC", "DEMO NATIONAL BANK", "SAMPLE PAT SUBSTITUTE TRUSTEE",
                   "SAMPLE PAT REVOCABLE LIVING TRUST", "CITY OF SAMPLETON"):
        assert ss.named_people(nobody) == []


# ---------------------------------------------------------------------- avatar_signals
def sale(name, price=150000, value=200000, prev="", sold="2026-01-15", mls=False, owners=0):
    return {"seller_name": name, "price": price, "value": value, "prev_sale_date": prev, "sale_date": sold,
            "mls_failed": mls, "owner_count": owners}


def test_avatar_signals():
    assert ss.avatar_signals(sale("ESTATE OF SAMPLE PAT")) == ["inherited"]
    assert ss.avatar_signals(sale("EXAMPLE RENTALS LLC")) == ["landlord"]
    assert ss.avatar_signals(sale("SAMPLE PAT", owners=2)) == ["landlord"]
    assert ss.avatar_signals(sale("SAMPLE PAT", price=120000)) == ["repairs"]          # exactly 60% counts
    assert ss.avatar_signals(sale("SAMPLE PAT", price=121000)) == []
    assert ss.avatar_signals(sale("SAMPLE PAT", prev="2010-01-15")) == ["moving"]      # 16 years
    assert ss.avatar_signals(sale("SAMPLE PAT", prev="2015-01-15")) == []              # 11 years
    assert ss.avatar_signals(sale("SAMPLE PAT AND EXAMPLE DANA")) == ["coowned"]
    # a failed listing before the sale is a fact on the sales file, never an avatar (that seller is left out)
    assert ss.avatar_signals(sale("SAMPLE PAT", mls=True)) == []
    # several at once, in the launch order
    assert ss.avatar_signals(sale("ESTATE OF SAMPLE PAT", price=50000, mls=True)) == ["inherited", "repairs"]
    # not a homeowner: nothing
    for name in ("DEMO NATIONAL BANK", "SAMPLE COUNTY", "SAMPLE PAT SUBSTITUTE TRUSTEE", ""):
        assert ss.avatar_signals(sale(name, price=1000, mls=True)) == []
    # vacant and deadline are never measured from a deed
    assert not {"vacant", "deadline"} & set(ss.avatar_signals(sale("SAMPLE PAT", price=1000, prev="1990-01-01", mls=True)))


# ---------------------------------------------------------------------- sizing, save and load
SALES = [
    sale("ESTATE OF SAMPLE PAT", price=60000),            # inherited, repairs
    sale("EXAMPLE RENTALS LLC"),                          # landlord
    sale("SAMPLE DANA", prev="2005-03-01"),               # moving
    sale("SAMPLE PAT AND EXAMPLE DANA", mls=True),        # coowned (the failed listing names no avatar)
    sale("TESTER MORGAN", prev="2020-01-01"),             # general
    sale("DEMO NATIONAL BANK"),                           # excluded: bank
    sale("SAMPLE PAT SUBSTITUTE TRUSTEE"),                # excluded: trustee
    sale("CITY OF SAMPLETON"),                            # excluded: government
    sale(""),                                             # excluded: unreadable
]


def test_sizing_shares_and_exclusions():
    s = ss.sizing(SALES, county="Sample County, TN", as_of="2026-11-17", market="Sample, TN")
    assert s["as_of"] == "2026-11-17" and s["county"] == "Sample County, TN" and s["sample"] == 9
    assert s["readable"] == 5
    assert {k: v["count"] for k, v in s["excluded"].items()} == {"bank": 1, "trustee": 1, "government": 1, "unreadable": 1}
    assert all(v["why"] for v in s["excluded"].values())
    assert s["shares"] == {"inherited": 0.2, "repairs": 0.2, "landlord": 0.2, "moving": 0.2,
                           "coowned": 0.2, "general": 0.2}
    assert s["counts"]["general"] == 1
    assert s["not_measured"] == ["vacant", "deadline"]
    assert ss.sizing([])["readable"] == 0 and ss.sizing([])["shares"] == {}


def test_save_and_load(tmp_path):
    a = ss.sizing(SALES[:2], county="Sample County, TN", as_of="2026-10-01")
    b = ss.sizing(SALES[:3], county="Sample County, TN", as_of="2026-11-01")
    c = ss.sizing(SALES[:4], county="Demo County, TN", as_of="2026-09-01")
    pa = ss.save_sizing(a, "Sample, TN", data_dir=tmp_path)
    ss.save_sizing(b, "Sample, TN", data_dir=tmp_path)
    ss.save_sizing(c, "Demo, TN", data_dir=tmp_path)
    assert Path(pa).name == "sizing_2026-10-01.json" and Path(pa).parent.name == "sample_tn"
    assert Path(pa).parent.parent.name == "seller_seed"
    assert ss.load_sizing("Sample, TN", data_dir=tmp_path)["as_of"] == "2026-11-01"
    assert ss.load_sizing("Demo, TN", data_dir=tmp_path)["as_of"] == "2026-09-01"
    assert ss.load_sizing("", data_dir=tmp_path)["as_of"] == "2026-11-01"        # the newest of any market
    assert ss.load_sizing("Nowhere, TN", data_dir=tmp_path) is None
    assert ss.load_sizing("", data_dir=tmp_path / "empty") is None
    assert ss.market_slug("Knox, TN") == "knox_tn" and ss.market_slug("") == "market"


def test_ranked_ids_stand_in():
    s = {"shares": {"repairs": 0.4, "inherited": 0.4, "coowned": 0.1, "listed": 0.9, "general": 0.3}}
    order = ss.ranked_ids(s)
    assert order[:3] == ["inherited", "repairs", "coowned"]       # ties keep the default order; no "listed" any more
    assert "listed" not in order
    assert set(order) == set(ss.AVATAR_IDS) and "general" not in order


# ---------------------------------------------------------------------- Meta hashing
def test_meta_row_hashes_by_metas_rules():
    row = ss.meta_row({"email": " Pat.Sample@Example.COM ", "phone": "(865) 555-0101 ext 22", "first": "Pat",
                       "last": "O'Sample", "city": "Knoxville", "state": "Tennessee", "zip": "37917-1234"})
    assert row == [H["pat.sample@example.com"], H["18655550101"], H["pat"], H["osample"], H["knoxville"], H["tn"],
                   H["37917"], H["us"]]
    row = ss.meta_row({"first": "DANA", "last": "Example", "city": "New Market", "state": "tn", "zip": "2134"})
    assert row == ["", "", H["dana"], H["example"], H["newmarket"], H["tn"], H["02134"], H["us"]]
    # a missing value stays empty; a bad email or a short number reads as missing
    assert ss.meta_row({"email": "not-an-email", "phone": "555-0101"})[:2] == ["", ""]
    # a value already hashed passes through
    assert ss.meta_row({"email": H["pat.sample@example.com"]})[0] == H["pat.sample@example.com"]
    assert ss.META_SCHEMA == ["EMAIL", "PHONE", "FN", "LN", "CT", "ST", "ZIP", "COUNTRY"]


def test_write_meta_file(tmp_path):
    good = ss.meta_row({"phone": "865-555-0101", "first": "Pat", "last": "Sample"})
    name_place = ss.meta_row({"first": "Dana", "last": "Example", "zip": "37917"})
    country_only = ss.meta_row({})
    p = tmp_path / "out" / "meta.csv"
    n = ss.write_meta_file([good, good, name_place, country_only], p)
    assert n == 2
    raw = p.read_bytes()
    assert b"\r\n" not in raw
    assert raw.decode().splitlines()[0] == ",".join(ss.META_SCHEMA)
    assert ss.read_meta_file(p) == [good, name_place]
    assert len(ss.file_sha256(p)) == 64


# ---------------------------------------------------------------------- the Meta audience client
class FakeGraph:
    def __init__(self, existing=None, op=200, eligible=True):
        self.existing = existing or []
        self.op, self.eligible = op, eligible
        self.posts, self.gets = [], []

    def ready(self):
        return True

    def missing(self):
        return []

    def pages(self, path, max_pages=20, **params):
        self.gets.append((path, params))
        return list(self.existing)

    def get(self, path, **params):
        self.gets.append((path, params))
        if "is_eligible_for_sac_campaigns" in str(params.get("fields")):
            return {"id": path, "is_eligible_for_sac_campaigns": self.eligible}
        return {"id": path, "name": "x", "approximate_count_lower_bound": 1000, "approximate_count_upper_bound": 1200,
                "operation_status": {"code": self.op, "description": "x"}, "delivery_status": {"code": 200}}

    def post(self, path, data):
        self.posts.append((path, data))
        if path.endswith("/customaudiences"):
            return {"id": "5550001"}
        seen = sum(len((d.get("payload") or {}).get("data") or []) for p, d in self.posts if p == path)
        return {"audience_id": path.split("/")[0], "session_id": data["session"]["session_id"], "num_received": seen,
                "num_invalid_entries": 0, "invalid_entry_samples": []}


def test_no_lookalike_anywhere_in_the_audience_client():
    names = [n for n, _ in inspect.getmembers(metaaudience) if "lookalike" in n.lower()]
    assert names == []
    assert "LOOKALIKE" not in inspect.getsource(metaaudience)
    assert "LOOKALIKE" not in inspect.getsource(ss)


def test_create_and_add_in_batches():
    g = FakeGraph()
    metaaudience.NEW_SESSION = lambda: 424242
    try:
        made = metaaudience.create_audience("123", "SiftStack prospects Sample TN", "test", "PARTNER_PROVIDED_ONLY", graph=g)
        assert made == {"id": "5550001"}
        path, body = g.posts[0]
        assert path == "act_123/customaudiences"
        assert body == {"name": "SiftStack prospects Sample TN", "subtype": "CUSTOM", "description": "test",
                        "customer_file_source": "PARTNER_PROVIDED_ONLY"}
        rows = [ss.meta_row({"phone": "865-555-01%02d" % i, "first": "Pat", "last": "Sample"}) for i in range(5)]
        res = metaaudience.add_users("5550001", ss.META_SCHEMA, rows, graph=g, batch_size=2)
        users = [d for p, d in g.posts if p == "5550001/users"]
        assert [d["session"]["batch_seq"] for d in users] == [1, 2, 3]
        assert [d["session"]["last_batch_flag"] for d in users] == [False, False, True]
        assert all(d["session"]["session_id"] == 424242 and d["session"]["estimated_num_total"] == 5 for d in users)
        assert all(d["payload"]["schema"] == ss.META_SCHEMA and d["payload"]["is_raw"] is True for d in users)
        assert res["batches"] == 3 and res["sent"] == 5 and res["received"] == 5
    finally:
        metaaudience.NEW_SESSION = None
    with pytest.raises(metaaudience.AudienceError):
        metaaudience.create_audience("123", "x", "", "LOOKS_LIKE_SOMETHING", graph=g)
    with pytest.raises(metaaudience.AudienceError):
        metaaudience.create_audience("", "x", "", "PARTNER_PROVIDED_ONLY", graph=g)


def test_replace_needs_a_normal_audience_and_upload_finds_by_name():
    rows = [ss.meta_row({"phone": "865-555-0101", "first": "Pat", "last": "Sample"})]
    busy = FakeGraph(op=414)
    with pytest.raises(metaaudience.AudienceError, match="still running"):
        metaaudience.replace_users("5550009", ss.META_SCHEMA, rows, graph=busy)
    assert not busy.posts
    g = FakeGraph(existing=[{"id": "5550009", "name": "SiftStack Prospects sample tn", "subtype": "CUSTOM"}])
    up = metaaudience.upload("act_123", "SiftStack prospects Sample TN", "d", "PARTNER_PROVIDED_ONLY", ss.META_SCHEMA,
                             rows, graph=g)
    assert up["replaced"] and not up["created"] and g.posts[0][0] == "5550009/usersreplace"
    fresh = FakeGraph()
    up = metaaudience.upload("act_123", "SiftStack prospects Sample TN", "d", "PARTNER_PROVIDED_ONLY", ss.META_SCHEMA,
                             rows, graph=fresh)
    assert up["created"] and [p for p, _ in fresh.posts] == ["act_123/customaudiences", "5550001/users"]
    # made before but never filled: the people are added, since there is nothing to replace
    empty = FakeGraph(existing=[{"id": "5550010", "name": "SiftStack prospects Sample TN", "subtype": "CUSTOM"}], op=410)
    up = metaaudience.upload("act_123", "SiftStack prospects Sample TN", "d", "PARTNER_PROVIDED_ONLY", ss.META_SCHEMA,
                             rows, graph=empty)
    assert not up["created"] and not up["replaced"] and [p for p, _ in empty.posts] == ["5550010/users"]
    with pytest.raises(metaaudience.AudienceError, match="no people"):
        metaaudience.add_users("5550001", ss.META_SCHEMA, [], graph=FakeGraph())


def test_eligibility_words():
    yes = metaaudience.eligibility("5550001", "act_123", graph=FakeGraph(eligible=True))
    assert yes["eligible"] is True and "include it in a Housing ad set" in yes["words"]
    assert "confirm in Ads Manager" in yes["words"] and "never as a lookalike" in yes["words"]
    assert yes["size"] == "1,000 to 1,200 people"
    no = metaaudience.eligibility("5550001", "act_123", graph=FakeGraph(eligible=False))
    assert no["eligible"] is False and "do not use it in a Housing ad set" in no["words"]
    unknown = metaaudience.eligibility("5550001", "act_123", graph=FakeGraph(eligible="maybe"))
    assert unknown["eligible"] is None and "did not say" in unknown["words"]
    g = FakeGraph()
    metaaudience.eligibility("5550001", "act_123", graph=g)
    params = [p for _, p in g.gets if "is_eligible_for_sac_campaigns" in str(p.get("fields"))][0]
    assert params["special_ad_categories"] == ["HOUSING"] and params["special_ad_category_countries"] == ["US"]
    assert params["ad_account_id"] == "123"


# ---------------------------------------------------------------------- hygiene of the new files
NEW_FILES = ["src/inbound/sellerseed.py", "src/inbound/metaaudience.py", "src/agents/workflows/seller_seed.py",
             "src/agents/autopilot/inbound_audience.py", "src/agents/selftest_inbound_audience.py",
             "tests/test_inbound_sellerseed.py"]


@pytest.mark.parametrize("rel", NEW_FILES)
def test_new_files_are_clean(rel):
    raw = (ROOT / rel).read_bytes()
    text = raw.decode("utf-8")
    assert chr(0x2014) not in text and chr(0x2013) not in text
    assert b"\r\n" not in raw and b"\x08" not in raw


def test_sellerseed_is_portable():
    src = inspect.getsource(ss)
    assert "from agents" not in src and "import agents" not in src
    imports = [ln.split()[1] for ln in src.splitlines() if ln.startswith("import ")]
    assert set(imports) <= {"csv", "hashlib", "json", "os", "re"}
    assert json.loads(json.dumps(ss.sizing(SALES)))["readable"] == 5
