"""The County List Playbook saved in SiftStack (src/county_playbook.py).

The copy in data/county_playbook is whole (every county in all three families, every hash matching); a read
prefers the live page and falls back to the local cache, then to the saved copy; a live file that lost counties
is refused; the saved copy rewrites to the same bytes; county names resolve; source labels map to record types;
the onboarding save writes its four files and keeps the research a person already did; the readers that used to
fetch the page live go through the saved copy. Every county, office and number below is invented. Zero network.

Run: python -m pytest tests/test_county_playbook.py
"""
import copy
import csv
import json
import shutil
import sys
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import county_playbook as CP  # noqa: E402

DASHES = (chr(0x2014), chr(0x2013))
TAKEN = (date.today() - timedelta(days=10)).isoformat()   # the invented saved copy is ten days old


# ------------------------------------------------------------------------------- an invented country
def rung(label, keys, priority, deals, supply, dpd, share, cum, gross=40000, ai=None, thin=False):
    return {"label": label, "plan": "Starter", "keys": keys, "ai": ai, "priority": priority, "thin": thin,
            "est": False, "list_size": supply, "marg_deals": deals, "marg_supply": supply, "marg_dpd": dpd,
            "cum_deals": deals, "cum_share": share, "cum_supply": cum, "cum_dpd": dpd, "median_gross": gross}


TYPES = [{"k": k, "label": k, "pri": "A", "win": "window for %s" % k, "cad": "weekly"} for k in CP.CANONICAL_TYPES]
INDEX = {
    "meta": {"ftm_types": TYPES,
             "obituary": {"since": "2025-12", "months": 8.0, "total": 1000, "counties_with": 3,
                          "inferred_dpd": {"conservative": 50, "base": 34, "optimistic": 22}}},
    "states": {"TN": {"name": "Tennessee", "judicial": False, "non_disclosure": False,
                      "ftm": {"process": "nonjudicial", "either": False, "tax": "redeemable deed", "tax_note": "1 year",
                              "statute": ["the state records act", "7 business days"],
                              "aggregator": "the statewide notice site"}},
               "MO": {"name": "Missouri", "judicial": False, "non_disclosure": True,
                      "ftm": {"process": "judicial", "either": True}}},
    "county_index": [["47901", "Testa", "TN"], ["47903", "Shared", "TN"], ["29901", "Shared", "MO"],
                     ["29903", "Saint Example City", "MO"], ["29905", "Saint Example", "MO"]],
    "city_aliases": {"examplefield": "47901"},
    "shard_index": ["47901", "47903", "29901", "29903", "29905"],
    "measured": {},
}


def county_entry(name, st, deals=100):
    return {"name": name, "state": st, "window": "2026-01 .. 2026-06 (6 complete months)", "deals": deals,
            "baseline": {"deals": deals, "list_size": 10000, "dpd": 100.0, "median_gross": 40000},
            "rows": [], "trend": [20, 22, 18, 21, 19, 0], "obit_supply": 80,
            "zips": [{"zip": "00901", "deals": 12, "list_size": 900, "dpd": 75.0, "median_gross": 41000,
                      "momentum": 1.2, "stars": 5, "signals": [{"label": "Senior", "share": 0.4, "lift": 1.3}]}],
            "price_bands": [{"band": "< $150k", "deals": 30, "list_size": 900, "dpd": 30.0}],
            "ftm": [{"k": "foreclosure", "v": "unpriced", "rec": 1, "src": "the recorder's trustee filings"},
                    {"k": "tax_sale", "v": "no_provider", "rec": 1, "src": "the county's tax sale list"},
                    {"k": "probate", "v": "covered", "rec": 0}]}


def capture_entry(fips, name, st, ladder=True):
    rungs = [rung("Notice of Default", ["is_notice_of_default"], 1, 5, 50, 10.0, 5.0, 50, thin=True),
             rung("Free & Clear + Vacant", ["is_free_and_clear", "is_vacant"], 2, 10, 500, 50.0, 15.0, 550)]
    return {"fips": fips, "name": name, "st": st, "deals": 100, "base_supply": 10000,
            "window": "2026-01 .. 2026-06 (6 complete months)", "built": "2026-08-13", "ai_provisioned": False,
            "baseline_gross": 40000, "variants": {"lists": rungs, "ai": rungs} if ladder else {}}


SOURCES_TESTA = [
    {"t": "Foreclosure (first public signal)", "p": "A", "o": "Testa County Register of Deeds",
     "a": "100 Example St, Testa, TN", "ph": "(615) 555-0100", "u": "https://records.example.com/deeds",
     "foia": "records@example.com", "d": "Easy", "c": "Daily", "n": "Index search by date.", "v": 1},
    {"t": "Probate / Estates / Unknown Heirs", "p": "A", "o": "Testa County Probate Court.",
     "u": "https://court.example.com/probate", "d": "Medium", "c": "Daily", "n": "Notices on the statewide site.",
     "v": 0},
    {"t": "Code Violations - Unincorporated County", "p": "B", "o": "Testa County Codes",
     "foia": "records@example.com", "d": "Hard", "c": "Monthly", "v": 0},
    {"t": "Sinkhole / Karst / Subsidence", "p": "C", "o": "State survey office", "v": 0},
]


def one_row(t):
    return {"rows": [{"t": t, "p": "A", "o": "County office", "u": "https://example.com/x", "v": 1}]}


SHARDS = {
    ("county", "47"): {"47901": county_entry("Testa", "TN"), "47903": county_entry("Shared", "TN", 40)},
    ("county", "29"): {"29901": county_entry("Shared", "MO"), "29903": county_entry("Saint Example City", "MO"),
                       "29905": county_entry("Saint Example", "MO")},
    ("capture", "47"): {"47901": capture_entry("47901", "Testa", "TN"), "47903": capture_entry("47903", "Shared", "TN")},
    ("capture", "29"): {"29901": capture_entry("29901", "Shared", "MO"),
                        "29903": capture_entry("29903", "Saint Example City", "MO"),
                        "29905": capture_entry("29905", "Saint Example", "MO", ladder=False)},
    ("ftm", "47"): {"47901": {"rows": SOURCES_TESTA}, "47903": one_row("Probate / Estates / Unknown Heirs")},
    ("ftm", "29"): {f: one_row("Tax Sale / Delinquent Tax Auction") for f in ("29901", "29903", "29905")},
}


def page_html(idx: dict) -> str:
    return '<html><body><script type="application/json" id="data">%s</script></body></html>' % json.dumps(idx)


class Site:
    """learn.datasift.ai, invented: the page and six state files, an ETag per file, and switches to make it
    answer 304, go down, or serve something else."""

    def __init__(self):
        self.files = {CP.PAGE_URL: page_html(INDEX).encode()}
        for (fam, st2), data in SHARDS.items():
            self.files[CP.FAMILY_URL[fam] % st2] = json.dumps(data).encode()
        self.calls, self.down, self.not_modified = 0, False, False

    def get(self, url):
        return self.files[url]

    def http(self, url, etag=None, timeout=60):
        self.calls += 1
        if self.down:
            raise OSError("connection refused")
        if self.not_modified and etag:
            return 304, b"", {}
        return 200, self.files[url], {"etag": '"%d"' % len(self.files[url])}


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("COUNTY_PLAYBOOK_OFFLINE", "COUNTY_PLAYBOOK_MAX_AGE_HOURS", "AGENTS_DATA_DIR"):
        monkeypatch.delenv(k, raising=False)
    base, cache, out = tmp_path / "baseline", tmp_path / "cache", tmp_path / "out"
    monkeypatch.setenv("COUNTY_PLAYBOOK_BASELINE", str(base))
    monkeypatch.setenv("COUNTY_PLAYBOOK_CACHE", str(cache))
    monkeypatch.setenv("COUNTY_PLAYBOOK_OUT", str(out))
    monkeypatch.setattr(CP, "INDEX_MIN_COUNTIES", 1)
    monkeypatch.setattr(CP, "INDEX_MIN_STATES", 1)

    def no_network(*a, **k):
        raise AssertionError("a test reached for the network")
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    site = Site()
    monkeypatch.setattr(CP, "_http_get", site.http)
    CP.clear()
    CP.refresh_baseline(fetch_bytes=site.get, taken=TAKEN, out=lambda s: None)
    CP.clear()
    site.calls = 0

    class E:
        pass
    e = E()
    e.site, e.base, e.cache, e.out, e.monkeypatch = site, base, cache, out, monkeypatch
    yield e
    CP.clear()


def age_cache(cache: Path, family: str, key: str, hours: float) -> None:
    meta_p = cache / family / ("%s.meta.json" % key)
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    meta["checked"] = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    meta_p.write_text(json.dumps(meta), encoding="utf-8")


# ----------------------------------------------------------------------------- the copy in the repo
def test_the_saved_copy_in_the_repo_is_whole(monkeypatch, tmp_path):
    for k in ("COUNTY_PLAYBOOK_BASELINE", "AGENTS_DATA_DIR", "COUNTY_PLAYBOOK_MAX_AGE_HOURS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("COUNTY_PLAYBOOK_OFFLINE", "1")
    monkeypatch.setenv("COUNTY_PLAYBOOK_CACHE", str(tmp_path / "cache"))
    CP.clear()
    try:
        assert CP.verify() == []
        m = CP.manifest()
        t = m["totals"]
        assert t["counties"] >= 3000 and t["states"] == 51
        for fam in CP.FAMILIES:
            assert sum(1 for k in m["files"] if k.startswith(fam + "/")) == t["states"]
        assert t["ftm_rows"] == t["ftm_verified"] + t["ftm_verify_locally"] > 30000
        knox = CP.county("Knox, TN")
        assert knox["fips"] == "47093"
        assert knox["capture"]["variants"]["lists"] and knox["ftm_rows"] and knox["county"]["zips"]
        assert knox["sources"]["capture"]["from"] == "baseline"
        kinds = Counter()
        for st2 in CP.states():
            for v in CP.baseline("ftm", st2).values():
                for r in v.get("rows") or []:
                    kinds[CP.record_type(r.get("t"))] += 1
        assert kinds["other"] / sum(kinds.values()) < 0.02
        for k in ("foreclosure", "probate", "tax_sale", "tax_delinquent", "eviction", "code_violation"):
            assert kinds[k] > 2000, (k, kinds[k])
    finally:
        CP.clear()


# ------------------------------------------------------------------------------- rewriting the copy
def test_the_rewrite_is_byte_stable_and_refuses_a_file_that_lost_counties(env):
    assert CP.verify() == []
    assert CP.manifest()["totals"]["counties"] == 5
    again = CP.refresh_baseline(fetch_bytes=env.site.get, taken=TAKEN, out=lambda s: None)
    assert again["changed"] == [] and again["refused"] == []

    smaller = copy.deepcopy(SHARDS[("capture", "47")])
    smaller.pop("47903")
    env.site.files[CP.FAMILY_URL["capture"] % "47"] = json.dumps(smaller).encode()
    before = (env.base / "capture" / "47.json.gz").read_bytes()
    r = CP.refresh_baseline(fetch_bytes=env.site.get, taken="2026-12-02", out=lambda s: None)
    assert any(x.startswith("capture/47.json.gz") for x in r["refused"])
    assert (env.base / "capture" / "47.json.gz").read_bytes() == before
    assert CP.verify() == []


# ------------------------------------------------------------------------------------- the read order
def test_a_read_prefers_live_then_the_cache_then_the_saved_copy(env):
    d = CP.shard("capture", "47")
    assert "47901" in d and CP.source("capture", "47")["from"] == "live" and env.site.calls == 1
    assert (env.cache / "capture" / "47.json").is_file()

    CP.clear()
    CP.shard("capture", "47")
    assert CP.source("capture", "47")["from"] == "cache" and env.site.calls == 1   # fresh: no request at all

    age_cache(env.cache, "capture", "47", hours=48)
    CP.clear()
    env.site.not_modified = True
    CP.shard("capture", "47")
    w = CP.source("capture", "47")
    assert w["from"] == "live" and w.get("unchanged") and env.site.calls == 2      # 304: nothing downloaded

    age_cache(env.cache, "capture", "47", hours=48)
    CP.clear()
    env.site.not_modified, env.site.down = False, True
    CP.shard("capture", "47")
    w = CP.source("capture", "47")
    assert w["from"] == "cache" and w.get("stale") and "did not answer" in w["note"]

    age_cache(env.cache, "capture", "47", hours=24 * 60)       # a cache older than the saved copy loses to it
    CP.clear()
    CP.shard("capture", "47")
    assert CP.source("capture", "47")["from"] == "baseline"

    shutil.rmtree(env.cache)
    CP.clear()
    d = CP.shard("capture", "47")
    w = CP.source("capture", "47")
    assert w["from"] == "baseline" and w["taken"] == TAKEN and "47901" in d
    assert "saved in SiftStack on %s" % TAKEN in CP.where_words(w)


def test_offline_never_asks_the_site(env):
    env.monkeypatch.setenv("COUNTY_PLAYBOOK_OFFLINE", "1")
    CP.shard("ftm", "47")
    CP.index()
    assert env.site.calls == 0
    assert CP.source("ftm", "47")["from"] == "baseline" and CP.source("index")["from"] == "baseline"


def test_a_live_file_that_lost_counties_is_refused_and_never_cached(env):
    smaller = copy.deepcopy(SHARDS[("ftm", "47")])
    smaller.pop("47903")
    env.site.files[CP.FAMILY_URL["ftm"] % "47"] = json.dumps(smaller).encode()
    d = CP.shard("ftm", "47")
    w = CP.source("ftm", "47")
    assert "47903" in d and w["from"] == "baseline" and "refused" in w["note"]
    assert not (env.cache / "ftm" / "47.json").exists()


def test_a_page_without_its_data_index_is_refused(env):
    env.site.files[CP.PAGE_URL] = b"<html><body>a redesigned page</body></html>"
    idx = CP.index()
    assert CP.source("index")["from"] == "baseline" and "data index" in CP.source("index")["note"]
    assert len(idx["county_index"]) == 5


def test_fetch_url_serves_a_playbook_file_from_the_same_reader(env):
    env.monkeypatch.setenv("COUNTY_PLAYBOOK_OFFLINE", "1")
    assert CP.fetch_url(CP.FAMILY_URL["capture"] % "29") is CP.shard("capture", "29")
    with pytest.raises(CP.PlaybookError):
        CP.shard("nope", "47")


# ------------------------------------------------------------------------------------ naming a county
def test_county_names_resolve(env):
    env.monkeypatch.setenv("COUNTY_PLAYBOOK_OFFLINE", "1")
    for text in ("Testa, TN", "Testa County, Tennessee", "testa tn", "47901", "Examplefield"):
        assert CP.resolve(text)["fips"] == "47901", text
    assert CP.resolve("Shared, MO")["fips"] == "29901"
    assert CP.resolve("Shared County, TN")["fips"] == "47903"
    assert CP.resolve("St. Example City, MO")["fips"] == "29903"
    assert CP.resolve("St Example, MO")["fips"] == "29905"
    with pytest.raises(CP.PlaybookError) as e:
        CP.resolve("Shared")
    assert "add the state" in str(e.value) and "MO" in str(e.value) and "TN" in str(e.value)
    with pytest.raises(CP.PlaybookError):
        CP.resolve("Nowhere, TN")
    with pytest.raises(CP.PlaybookError):
        CP.resolve("")


def test_source_labels_map_to_record_types():
    cases = {
        "Probate / Estates / Unknown Heirs": "probate",
        "Recorder / Register of Deeds - Lien & Deed Index (mechanic's, tax, HOA liens; lis pendens)": "lien",
        "Register of Deeds - Full Index (liens, trustee deeds)": "lien",
        "Judicial Foreclosure / Lis Pendens / Unknown-Heir Suits": "foreclosure",
        "Foreclosure - Substitute Trustee's Notice of Sale": "foreclosure",
        "Tax Sale / Delinquent Tax Auction": "tax_sale",
        "Tax Lien Certificate Sale": "tax_sale",
        "County Tax Delinquency (pre-sale roll)": "tax_delinquent",
        "City Tax Delinquency (each incorporated city)": "tax_delinquent",
        "Multiple-Eviction Landlords (Detainer Warrants)": "eviction",
        "Code Violations - City": "code_violation",
        "Condemned / Unsafe Structures / Demolition": "condemnation",
        "IRS & State Tax Liens": "lien",
        "Public Records Coordinator": "records_request",
        "Sinkhole / Karst / Subsidence": "other",
    }
    for label, kind in cases.items():
        assert CP.record_type(label) == kind, label


# ------------------------------------------------------------------------------- the onboarding save
def test_the_onboarding_save_writes_four_files_and_keeps_research(env):
    env.monkeypatch.setenv("COUNTY_PLAYBOOK_OFFLINE", "1")
    r = CP.save("Testa, TN")
    folder = Path(r["folder"])
    assert folder.name == "47901-Testa-TN" and folder.parent == env.out
    assert r["sources"] == {"rows": 4, "verified": 1, "verify_locally": 3, "no_url": 2} and r["rungs"] == 2
    for name in ("playbook.json", "playbook.md", "ftm_sources.csv", "ftm_research.md"):
        text = (folder / name).read_text(encoding="utf-8")
        assert not any(d in text for d in DASHES), name
    raw = json.loads((folder / "playbook.json").read_text(encoding="utf-8"))
    assert raw["fips"] == "47901" and raw["ladder"]["variants"]["lists"] and len(raw["ftm_sources"]) == 4
    assert raw["state_routing"]["process"] == "nonjudicial" and raw["sources"]["ftm"]["from"] == "baseline"

    md = (folder / "playbook.md").read_text(encoding="utf-8")
    for part in ("## Overview", "## Work order", "## Obituary", "## First to market", "## Top ZIPs", "## Price bands",
                 "one deal for every **100 doors**", "Statewide notice feed: the statewide notice site",
                 "small sample: 5 recent deals", "the copy saved in SiftStack on %s" % TAKEN):
        assert part in md, part

    with open(folder / "ftm_sources.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0].keys()) == CP.SOURCE_COLUMNS
    assert [x["data_type"][:10] for x in rows] == ["Probate / ", "Foreclosur", "Code Viola", "Sinkhole /"]
    assert rows[0]["record_type"] == "probate" and rows[0]["verified"] == "verify locally"
    assert rows[1]["research_status"] == "spot-check" and rows[1]["phone"] == "(615) 555-0100"

    research = (folder / "ftm_research.md").read_text(encoding="utf-8")
    one = research.split("## 1.")[1].split("## 2.")[0]
    two = research.split("## 2.")[1].split("## 3.")[0]
    assert "Probate / Estates" in one and "Code Violations" not in one
    assert "Code Violations" in two and "records request: records@example.com" in two
    assert "Testa County Probate Court:" not in research and "Testa County Probate Court." in research
    assert "## 4. Record types with no source found yet" in research
    for k in ("Tax sale", "Tax delinquent", "Eviction", "Divorce"):
        assert "**%s**" % k in research.split("## 4.")[1], k
    assert "Not in provider data here" in research and "the county's tax sale list" in research

    rows[0]["research_status"], rows[0]["intake_path"] = "confirmed", "csv"
    with open(folder / "ftm_sources.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CP.SOURCE_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    again = CP.save("Testa, TN")
    assert again["kept_research"] == 1
    with open(folder / "ftm_sources.csv", encoding="utf-8", newline="") as f:
        kept = list(csv.DictReader(f))
    assert kept[0]["research_status"] == "confirmed" and kept[0]["intake_path"] == "csv"


def test_a_county_with_no_ladder_and_a_non_disclosure_state(env):
    env.monkeypatch.setenv("COUNTY_PLAYBOOK_OFFLINE", "1")
    view = CP.county("Saint Example, MO")
    md = CP.summary_md(view)
    assert "no measured ladder" in md and "## Work order" not in md
    assert "non-disclosure state" in md
    shared = CP.summary_md(CP.county("Shared, MO"))
    assert "not public" in shared and "$40,000" not in shared
    assert "Foreclosure here is judicial" in shared and "either path" in shared


# ------------------------------------------------------------------------------------ the link check
def test_the_link_check_writes_what_answered_and_confirms_nothing(env):
    env.monkeypatch.setenv("COUNTY_PLAYBOOK_OFFLINE", "1")
    answers = {"https://records.example.com/deeds": "answers (HTTP 200)",
               "https://court.example.com/probate": "not found (HTTP 404)"}
    r = CP.check("Testa, TN", opener=answers.get)
    assert r["links"] == 2 and r["tally"] == {"answers": 1, "not found": 1}
    with open(Path(r["folder"]) / "ftm_sources.csv", encoding="utf-8", newline="") as f:
        rows = {x["url"]: x for x in csv.DictReader(f)}
    assert rows["https://court.example.com/probate"]["link_check"] == "not found (HTTP 404)"
    assert rows["https://court.example.com/probate"]["research_status"] == "to confirm"
    assert rows["https://records.example.com/deeds"]["last_checked"] == date.today().isoformat()
    assert rows[""]["link_check"] == ""


def test_link_verdicts():
    v = CP.link_verdict
    assert v(200, "https://a.example.com/x", "https://a.example.com/x", b"<html>records</html>") == "answers (HTTP 200)"
    assert "moved to b.example.com" in v(200, "https://b.example.com/", "https://www.a.example.com/x", b"ok")
    assert "behind a login" in v(200, "https://a.example.com/", "https://a.example.com/", b"Please Sign In")
    assert v(404, "", "https://a.example.com/x", b"").startswith("not found")
    assert v(403, "", "https://a.example.com/x", b"").startswith("refused")
    assert v(None, "", "https://a.example.com/x", b"", "timed out").startswith("did not answer")


# ------------------------------------------------------------------------- the readers that used to fetch
def test_the_live_ladder_and_the_list_inventory_read_through_the_saved_copy(env):
    env.monkeypatch.setenv("COUNTY_PLAYBOOK_OFFLINE", "1")
    import dpd_live
    import list_inventory
    dpd_live._SHARDS.clear()
    try:
        county = dpd_live.load_county("47901")
        assert county["capture"]["variants"]["lists"][0]["label"] == "Notice of Default"
        assert county["county"]["name"] == "Testa"
        assert list_inventory.fetch_shard("47901")["name"] == "Testa"
    finally:
        dpd_live._SHARDS.clear()


def test_the_ladder_check_reads_through_the_saved_copy(env):
    env.monkeypatch.setenv("COUNTY_PLAYBOOK_OFFLINE", "1")
    from agents.autopilot import laddercheck
    env.monkeypatch.setattr(laddercheck, "fetch_json", None)
    got = laddercheck._get_json("https://learn.datasift.ai/county-data/47.json")
    assert got["47901"]["name"] == "Testa"
    with pytest.raises(laddercheck.LadderError):
        laddercheck._get_json("https://elsewhere.example.com/x.json")
