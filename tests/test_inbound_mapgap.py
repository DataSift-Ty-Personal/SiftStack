"""Scout's map gap: the engine (src/inbound/mapgap.py), the mapgap stage and the map_gap workflow. Zero network:
the fakes in agents/selftest_inbound_mapgap.py stand in for SerpApi, DataForSEO, the crawl, the speed test and
the AI answers; every business, street, phone and site is invented.

    .venv/Scripts/python.exe -m pytest tests/test_inbound_mapgap.py -q -p no:cacheprovider
"""
import ast
import csv
import itertools
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from agents import selftest_inbound_mapgap as fx  # noqa: E402
from agents.autopilot import inbound_mapgap as im  # noqa: E402
from agents.autopilot.policy import Stage  # noqa: E402
from agents.autopilot.stages import Ctx, Summary  # noqa: E402
from inbound import mapgap, rankgrid  # noqa: E402

FILES = [SRC / "inbound" / "mapgap.py", SRC / "agents" / "autopilot" / "inbound_mapgap.py",
         SRC / "agents" / "workflows" / "map_gap.py", SRC / "agents" / "selftest_inbound_mapgap.py",
         ROOT / "docs" / "inbound" / "map-gap.md"]
REVIEW_CHECKS = ("rating", "reviews_total", "reviews_90d", "reply_share", "reviews_topic")


@pytest.fixture(autouse=True)
def _sealed(tmp_path, monkeypatch):
    """Nothing reaches the real inbound history or a real key; the stage's stand-ins go back after each test."""
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path / "inbound"))
    monkeypatch.setenv("INBOUND_PROFILE_JSON", json.dumps(fx.profile()))
    for k in ("DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD", "INBOUND_SPEND_WHEN_DRY", "SERPAPI_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    for k in ("SERP", "DFS", "CRAWL", "SPEED", "ASK", "OWN", "CRAWL_DELAY"):
        monkeypatch.setattr(im, k, getattr(im, k))


def engine(world=None, *, dfs=False, named=None, prev=None, now=fx.NOW, max_searches=None, ai=True, next_check=None):
    """One engine run over the invented market. Returns (run, the fake SerpApi, the fake DataForSEO or None)."""
    w = world or fx.World()
    serp = fx.FakeSerp(w)
    d = fx.FakeDFS(w) if dfs else None
    run = mapgap.run(fx.profile(), serp=serp, dfs=d, crawl=w.site, speed=w.speed, ask=fx.asker(w, serp),
                     ai_model="test-model" if ai else "", now=now, rivals=named, prev=prev, max_searches=max_searches,
                     next_check=next_check)
    return run, serp, d


def check_of(run, cid):
    return next(c for c in run["checks"] if c["id"] == cid)


def searches_of(world):
    return [{"keyword": kw, "rows": world.rows(kw), "source": "SerpApi"} for kw in fx.KEYWORDS]


# ---------------------------------------------------------------------- source hygiene and portability
def test_no_dash_backspace_or_cr_in_the_sources():
    for f in FILES + [Path(__file__)]:
        raw = f.read_bytes()
        text = raw.decode("utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, f.name
        assert chr(8) not in text, "a backspace byte in %s (the heredoc trap)" % f.name
        assert b"\r" not in raw, "%s has CR line endings" % f.name


def test_the_engine_is_portable():
    """The skill carries mapgap.py: at the top only the standard library and nap, geo and rankgrid; every other
    inbound module inside the function that needs it."""
    tree = ast.parse((SRC / "inbound" / "mapgap.py").read_text(encoding="utf-8"))
    local, outside = set(), set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            if node.level:
                local.update(a.name for a in node.names)
            elif node.module != "__future__":
                outside.add(node.module.split(".")[0])
        elif isinstance(node, ast.Import):
            outside.update(a.name.split(".")[0] for a in node.names)
    assert local <= {"nap", "geo", "rankgrid"}, local
    assert all(m in sys.stdlib_module_names for m in outside), outside


def test_the_skill_asks_the_same_ai_model_as_the_team():
    import model_registry
    cli = (ROOT / "skills" / "local-rank-grid" / "scripts" / "rank_grid.py").read_text(encoding="utf-8")
    m = re.search(r'^AIVIS_MODEL = "([^"]+)"', cli, re.M)
    assert m and m.group(1) == model_registry.default("ai_visibility")
    assert model_registry.JOBS["ai_visibility"]["env"] == "INBOUND_AIVIS_MODEL" and "INBOUND_AIVIS_MODEL" in cli


def test_the_guide_lists_every_check():
    doc = (ROOT / "docs" / "inbound" / "map-gap.md").read_text(encoding="utf-8")
    for c in mapgap.catalog():
        assert "| %s |" % c["label"] in doc, "docs/inbound/map-gap.md has no row for %s" % c["label"]
    assert "| Listed on each of three directories |" in doc


def test_the_mirrors_match_their_sources():
    """RISKY and NOT_CATEGORIES mirror inbound_seo's, NAME_SALES mirrors compliance's (copied so the skill can
    carry the engine alone)."""
    from agents.autopilot import inbound_seo as seo
    from inbound import compliance
    assert mapgap.RISKY == seo.RISKY
    assert tuple(mapgap.NOT_CATEGORIES) == tuple(seo.NOT_CATEGORIES)
    assert mapgap.NAME_SALES.pattern == compliance.NAME_SALES.pattern


# ---------------------------------------------------------------------- the gap rule
YESNO = [
    # us, rivals, verdict
    (False, [True, True, True], "gap"),
    (True, [True, True, True], "level"),
    (False, [True, True, False], "worth_look"),
    (False, [True, False, False], "none"),
    (False, [False, False, False], "none"),
    (True, [False, False, False], "strength"),
    (True, [True, False, False], "level"),
    (False, [True, True, None], "partly"),
    (None, [True, True, True], "no_data"),
]


@pytest.mark.parametrize("us,rivals,want", YESNO)
def test_gap_rule_yes_no(us, rivals, want):
    assert mapgap.verdict("yesno", us, rivals) == want


NUMBERS = [
    # us, rivals, lower is better, verdict
    (34, [150, 121, 200], False, "gap"),
    (116, [150, 121, 200], False, "level"),        # within 5% of their lowest
    (121, [150, 121, 200], False, "level"),
    (220, [150, 121, 200], False, "strength"),     # more than 5% above their highest
    (205, [150, 121, 200], False, "between"),
    (160, [150, 121, 200], False, "between"),
    (9, [1, 3, 5], True, "gap"),                   # a plain-results position: lower is better
    (5, [1, 3, 5], True, "level"),
    (1, [3, 4, 5], True, "strength"),
    (4, [3, 4, 5], True, "between"),
    (None, [1, 2, 3], False, "no_data"),
    (3, [1, None, 3], False, "partly"),
]


@pytest.mark.parametrize("us,rivals,lower,want", NUMBERS)
def test_gap_rule_numbers(us, rivals, lower, want):
    assert mapgap.verdict("number", us, rivals, lower=lower) == want


def test_a_floor_decides_only_when_every_reading_agrees():
    # 8+ means "at least 8" (every review read was that new): against 6, 7 and 7 it leads whatever the truth.
    assert mapgap.verdict("number", 8, [6, 7, 7], us_floor=True) == "strength"
    # Our 1 against their 6+ is behind whatever the truth.
    assert mapgap.verdict("number", 1, [6, 7, 8], rival_floors=[True, False, False]) == "gap"
    # Our 8 against 8+, 6 and 7: level or between depending on the truth, so only partly checked.
    assert mapgap.verdict("number", 8, [8, 6, 7], rival_floors=[True, False, False]) in ("between", "partly")


def test_fewer_than_three_rivals_is_only_partly_checked():
    assert mapgap.verdict("yesno", False, [True, True]) == "partly"
    assert mapgap.verdict("number", 1, [5, 6]) == "partly"


def test_skip_and_cant_checks_never_count():
    assert mapgap.verdict("yesno", False, [True, True, True], effort="skip") == "dont_copy"
    assert mapgap.verdict("yesno", False, [True, False, False], effort="skip") == "dont_copy"
    assert mapgap.verdict("yesno", False, [False, False, False], effort="skip") == "none"
    assert mapgap.verdict("number", 0.0, [2.1, 3.1, 14.8], effort="cant", lower=True) == "cant"
    assert mapgap.verdict("number", None, [2.1, 3.1, 14.8], effort="cant", lower=True) == "cant"


def test_blueprint_never_calls_anything_a_gap_or_a_strength():
    seen = set()
    for us in (True, False, None):
        for rivals in itertools.product((True, False), repeat=3):
            v = mapgap.verdict("yesno", us, list(rivals), blueprint=True)
            seen.add(v)
            assert v not in ("gap", "strength"), (us, rivals, v)
    for us in (None, 0, 34, 121, 500):
        v = mapgap.verdict("number", us, [150, 121, 200], blueprint=True)
        seen.add(v)
        assert v not in ("gap", "strength")
    assert mapgap.verdict("yesno", False, [True] * 3, blueprint=True) == "need"
    assert mapgap.verdict("yesno", True, [True] * 3, blueprint=True) == "met"
    assert mapgap.verdict("number", 34, [150, 121, 200], blueprint=True) == "need"
    assert mapgap.verdict("number", 125, [150, 121, 200], blueprint=True) == "met"
    assert mapgap.verdict("number", 9, [1, 3, 5], lower=True, blueprint=True) == "need"
    assert {"need", "met"} <= seen


def test_the_main_category_rule():
    shared = ["Property investment company"] * 3
    assert mapgap.category_verdict("Real estate agency", shared) == ("gap", "Property investment company")
    assert mapgap.category_verdict("Property investment company", shared)[0] == "level"
    assert mapgap.category_verdict("Real estate agency", shared, blueprint=True)[0] == "need"
    assert mapgap.category_verdict("Property investment company", shared, blueprint=True)[0] == "met"
    # A category Google does not have, or one with a legal risk, is never suggested.
    assert mapgap.category_verdict("Real estate agency", ["Real estate investor"] * 3)[0] == "dont_copy"
    assert mapgap.category_verdict("Real estate agency", ["Foreclosure service"] * 3)[0] == "dont_copy"
    two = ["Property investment company", "Property investment company", "Real estate consultant"]
    assert mapgap.category_verdict("Real estate agency", two) == ("worth_look", "Property investment company")
    assert mapgap.category_verdict("Real estate agency", shared[:2] + [None])[0] == "partly"
    assert mapgap.category_verdict(None, shared)[0] == "no_data"


# ---------------------------------------------------------------------- who is above us
def test_rivals_are_ahead_most_often_and_a_tie_goes_to_the_better_average():
    w = fx.World()
    found = mapgap.map_businesses(searches_of(w), rankgrid.Target.from_profile(fx.profile()))
    pick = mapgap.pick_rivals(found)
    names = [e["ident"]["name"] for e in pick["rivals"]]
    assert names == ["Alpha Home Offers", "Bravo Cash Buyers", "Charlie Property Partners"]
    ahead = {e["ident"]["name"]: e["ahead"] for e in found["entries"]}
    assert ahead["Alpha Home Offers"] == 3
    # Bravo and Charlie are each ahead of us twice; Bravo's average place (2.33) beats Charlie's (3.33).
    assert ahead["Bravo Cash Buyers"] == ahead["Charlie Property Partners"] == 2
    assert found["ours"] == {"we buy houses": 5, "sell my house fast": 4, "cash home buyers": 3}
    assert not pick["blueprint"] and pick["found_us"]


def test_directories_and_portals_are_left_out():
    w = fx.World()
    found = mapgap.map_businesses(searches_of(w), rankgrid.Target.from_profile(fx.profile()))
    assert "Zillow Home Listings" not in [e["ident"]["name"] for e in found["entries"]]
    assert found["left_out"][0]["name"] == "Zillow Home Listings"
    assert "directory" in found["left_out"][0]["why"]
    for dom in ("zillow.com", "www.yelp.com", "bbb.org", "https://www.facebook.com/x", "homeadvisor.com"):
        assert mapgap.is_directory(dom), dom
    assert not mapgap.is_directory("alpha-home-offers.example")


def test_one_business_across_searches():
    w = fx.World()
    found = mapgap.map_businesses(searches_of(w), rankgrid.Target.from_profile(fx.profile()))
    ids = [e["ident"]["place_id"] for e in found["entries"]]
    assert len(ids) == len(set(ids))
    alpha = next(e for e in found["entries"] if e["ident"]["name"] == "Alpha Home Offers")
    assert alpha["ranks"] == {"we buy houses": 1, "sell my house fast": 2, "cash home buyers": 2}


def test_without_ids_a_business_is_matched_by_name_and_phone():
    def row(pos, title, phone):
        return {"position": pos, "title": title, "phone": phone, "website": "", "rating": 4.5, "reviews": 10}
    searches = [
        {"keyword": "a", "rows": [row(1, "Echo Home Buyers", "(865) 555-0121"), row(2, "Foxtrot Homes", "(865) 555-0122")]},
        {"keyword": "b", "rows": [row(1, "Echo Home Buyers", "865-555-0121"), row(2, "Foxtrot Homes", "(865) 555-0199")]},
    ]
    found = mapgap.map_businesses(searches, rankgrid.Target(name="Sample Home Buyers", phone="(865) 555-0101"))
    names = [e["ident"]["name"] for e in found["entries"]]
    assert names.count("Echo Home Buyers") == 1          # same name, same phone: one business
    assert names.count("Foxtrot Homes") == 2              # same name, different phones: two


def test_named_rivals_take_the_places_and_one_not_on_the_map_stays_empty():
    run, _serp, _d = engine(named=["Charlie Property Partners", "delta.example", "Nonexistent Buyers"])
    names = [r["name"] for r in run["rivals"]]
    assert names == ["Charlie Property Partners", "Delta Homes", "Nonexistent Buyers"]
    assert [r["chosen_by"] for r in run["rivals"]] == ["named"] * 3
    ghost = run["rivals"][2]
    assert ghost["on_map"] is False and ghost["ranks"] == {}
    for cid in ("main_category", "rating", "reviews_total", "website_linked", "title_phrase_place", "organic_rank"):
        assert ghost["values"].get(cid) is None, cid
        assert ghost["why"].get(cid) == mapgap.GHOST, cid
    assert "Nonexistent Buyers was not found on the map" in run["verdict"]
    assert run["unmeasured"][0].startswith("Nonexistent Buyers was not found on the map for these searches")
    assert run["counts"]["gap"] == 0                     # one rival unknown: nothing can be all three


class NoReviews(fx.World):
    """Our listing is read but has never had a review: no stars and no count, and the newest-first read is empty."""

    def biz(self, key):
        b = super().biz(key)
        if key == "us":
            b["rating"], b["reviews"] = None, None
        return b

    def reviews(self, key):
        return [] if key == "us" else super().reviews(key)


def test_a_listing_with_no_reviews_reads_zero_not_a_missing_place_id():
    """Live 2026-12-08: a listing with no reviews read "not in the map results; add business.place_id to the
    profile" while the place id was set and every other fact of the listing had been read."""
    run, _serp, _d = engine(NoReviews(us_found=False), dfs=True)
    us = run["us"]
    assert us["values"]["reviews_total"] == 0
    assert us["values"]["rating"] is None and us["why"]["rating"].startswith("no reviews yet")
    assert not any("place_id" in str(w) for w in us["why"].values())
    assert check_of(run, "reviews_total")["us"] == 0
    # A rival whose map row shows its reviews keeps them, whatever its profile read leaves out
    assert all(r["values"]["reviews_total"] for r in run["rivals"])


def test_blueprint_mode_when_we_are_not_on_the_map():
    run, _serp, _d = engine(fx.World(us_found=False))
    assert run["blueprint"] is True
    assert [r["name"] for r in run["rivals"]] == ["Alpha Home Offers", "Bravo Cash Buyers", "Charlie Property Partners"]
    assert run["counts"]["gap"] == 0 and run["counts"]["strength"] == 0
    assert run["counts"]["need"] > 0
    assert run["verdict"].startswith("You are not in the first 20 places on Google Maps")
    assert check_of(run, "website_linked")["verdict"] == "met"
    assert check_of(run, "reviews_total")["note"] == "what you need: 121 or more"
    for a in run["actions"]:
        if a["bucket"] in ("Fix this week", "Takes time"):
            assert a["text"].startswith("What you need:"), a["text"]
            assert not a["counted"]


class UsSecond(fx.World):
    """The same market with us second in every search."""

    def rows(self, keyword):
        rows = super().rows(keyword)
        us = next(r for r in rows if r["place_id"] == "pid-us")
        rest = [r for r in rows if r is not us and r["place_id"] != "pid-zillow"]
        out = [rest[0], us] + rest[1:]
        return [dict(r, position=i + 1) for i, r in enumerate(out)]


def test_in_the_top_three_the_rivals_are_the_other_top_places():
    run, _serp, _d = engine(UsSecond())
    assert all(run["positions"][k] == 2 for k in fx.KEYWORDS)
    assert "the other top places are" in run["verdict"]
    assert len(run["rivals"]) == 3


# ---------------------------------------------------------------------- one real crawl, through a fake session
HOME = ("<html><head><title>We Buy Houses in Knoxville | Sample Buyer</title>"
        '<script type="application/ld+json">{"@context": "https://schema.org", "@type": "LocalBusiness", '
        '"name": "Sample Buyer", "telephone": "(865) 555-0131"}</script></head><body>'
        "<h1>We buy houses in Knoxville</h1><p>Call <a href=\"tel:+18655550131\">(865) 555-0131</a></p>"
        '<a href="/sell-inherited-house/">Inherited</a> <a href="/maryville/">Maryville</a> '
        '<a href="https://www.youtube.com/@samplebuyer">YouTube</a> '
        '<a href="https://www.facebook.com/samplebuyer">Facebook</a> '
        '<a href="https://www.yelp.com/biz/sample-buyer">Yelp</a></body></html>')
PAGES = {
    "https://sample-buyer.example/": HOME,
    "https://sample-buyer.example/sell-inherited-house/": "<html><head><title>Sell an Inherited House in Knoxville"
                                                          "</title></head><body><h1>Sell an inherited house</h1></body></html>",
    "https://sample-buyer.example/maryville/": "<html><head><title>We Buy Houses in Maryville</title></head><body>"
                                               "<h1>Maryville</h1></body></html>",
}


class Resp:
    def __init__(self, url, status, text, ctype="text/html; charset=utf-8"):
        self.url, self.status_code, self.text, self.headers, self.history = url, status, text, {"content-type": ctype}, []


class FakeSession:
    def __init__(self):
        self.headers, self.asked = {}, []

    def get(self, url, **kw):
        self.asked.append(url)
        if url.endswith("/robots.txt"):
            return Resp(url, 200, "User-agent: *\nAllow: /\n", "text/plain")
        if url in PAGES:
            return Resp(url, 200, PAGES[url])
        return Resp(url, 404, "not here")


def test_the_crawl_keeps_the_html_and_reads_the_site_checks():
    session = FakeSession()
    audit = mapgap.crawl_site("https://sample-buyer.example", session=session, delay_s=0)
    assert "https://sample-buyer.example/" in audit["html"]
    facts = mapgap.site_facts(audit, ["Knoxville", "Maryville"], "(865) 555-0131")
    v = facts["values"]
    assert v["title_phrase_place"] and v["h1_service"] and v["local_schema"] and v["click_to_call"]
    assert v["phone_match"] is True and v["youtube_link"] is True and v["facebook_link"] is True
    assert v["situation_pages"] == 1          # the inherited house page
    assert v["place_pages"] == 1              # Maryville; the inherited page names Knoxville but is a situation page
    assert facts["dir_links"]["yelp"] == 1 and facts["dir_links"]["bbb"] == 0
    assert not any("youtube.com" in u or "facebook.com" in u for u in session.asked)   # never leaves the host
    other = mapgap.site_facts(audit, ["Knoxville"], "(865) 555-0199")
    assert other["values"]["phone_match"] is False
    dead = mapgap.site_facts({"site": {"start": "https://gone.example"}, "pages": []}, ["Knoxville"], "(865) 555-0131")
    assert dead["values"]["title_phrase_place"] is None and "could not be crawled" in dead["why"]["title_phrase_place"]


class OnlyUs(fx.World):
    """A search nobody else shows up for."""

    def rows(self, keyword):
        return [dict(r, position=1) for r in super().rows(keyword) if r["place_id"] == "pid-us"]


def test_a_map_with_nobody_else_on_it_says_so():
    run, _serp, _d = engine(OnlyUs())
    assert run["rivals"] == [] and run["counts"]["gap"] == 0
    assert run["verdict"].startswith("No other business showed on Google Maps")
    assert not [a for a in run["actions"] if a["counted"]]
    assert "<script" not in mapgap.dashboard_html(run)


# ---------------------------------------------------------------------- the action plan
def test_an_action_carries_real_numbers_a_done_when_and_the_number_to_watch():
    run, _serp, _d = engine()
    a = next(x for x in run["actions"] if x["check"] == "reviews_total")
    assert "Their lowest is 121 reviews. You have 34." in a["text"]
    assert a["done_when"] == "121 or more reviews"
    assert a["watch"] == {"metric": "Total reviews", "today": "34"}
    assert a["bucket"] == "Takes time" and a["counted"] is True
    for x in run["actions"]:
        if x["check"] in REVIEW_CHECKS:
            assert "never offer anything in return" in x["text"], x["check"]
            assert "ask every seller, not only happy ones" in x["text"].lower(), x["check"]
    for x in run["actions"] + run["later"]:
        for field in ("text", "done_when"):
            assert chr(0x2014) not in x[field] and chr(0x2013) not in x[field]
        assert x["bucket"] in mapgap.BUCKET_ORDER
        if x["bucket"] in ("Fix this week", "Takes time"):
            assert x["done_when"] and x["watch"]["metric"]


def test_no_action_edits_the_address_adds_to_the_name_or_buys_anything():
    run, _serp, _d = engine(dfs=True)
    text = " ".join(a["text"] for a in run["actions"] + run["later"]).lower()
    for bad in ("change your address", "add a keyword to your name", "add the city to your name", "buy links",
                "buy reviews", "real estate investor as", "guarantee"):
        assert bad not in text, bad
    assert "never buy, swap or automate links" in text


def test_ranks_run_one_to_nine_inside_each_bucket():
    run, _serp, _d = engine(dfs=True)            # the DataForSEO run finds 15 to fix this week
    for bucket in mapgap.BUCKET_ORDER:
        acts = [a for a in run["actions"] if a["bucket"] == bucket]
        assert [a["rank"] for a in acts] == list(range(1, len(acts) + 1)), bucket
        assert len(acts) <= 9
        prios = [a["priority"] for a in acts]
        assert prios == sorted(prios), bucket
    week = [c for c in run["checks"] if c["verdict"] == "gap" and c["effort"] == "now"]
    assert len(week) > 9
    assert len([a for a in run["later"] if a["bucket"] == "Fix this week"]) == len(week) - 9


def test_the_dont_copy_list_never_counts():
    run, _serp, _d = engine()
    c = check_of(run, "name_keywords")
    assert c["verdict"] == "dont_copy"
    dont = [a for a in run["actions"] if a["bucket"] == "Don't copy"]
    assert dont and all(not a["counted"] and not a["done_when"] and a["watch"] is None for a in dont)
    assert run["counts"]["gap"] == sum(1 for x in run["checks"] if x["verdict"] == "gap")
    assert "All three have %d things" % run["counts"]["gap"] in run["verdict"]
    cant = [a for a in run["actions"] if a["bucket"] == "Can't change"]
    assert cant and all(not a["counted"] for a in cant)


# ---------------------------------------------------------------------- what moved
def test_compare_runs_on_two_saved_runs():
    first, _s, _d = engine()
    mapgap.save(first)
    month = fx.NOW + timedelta(days=30)
    prev = mapgap.latest("we buy houses")
    assert prev and prev["date"] == fx.NOW.date().isoformat()
    second, _s, _d = engine(fx.World(us_reviews=125, now=month), prev=prev, now=month)
    mapgap.save(second)
    assert "Done: you have 125 total reviews, their lowest was 121." in second["moved"]
    assert mapgap.latest()["date"] == month.date().isoformat()
    assert second["next_check"] == (month.date() + timedelta(days=30)).isoformat()
    assert first["moved"][0].startswith("First map gap run")


def test_next_check_is_named_only_when_a_schedule_runs_it():
    asked, _s, _d = engine()
    assert asked["next_scheduled"] is False
    assert asked["next_check"] == (fx.NOW.date() + timedelta(days=30)).isoformat()
    assert mapgap.next_line(asked) == "Check again around Jan 6 to see what moved."
    assert asked["moved"] == ["First map gap run; check again around Jan 6 to see what moved."]
    page = mapgap.dashboard_html(asked)
    assert "Check again around Jan 6 to see what moved." in page and "Next check" not in page
    sched, _s, _d = engine(next_check="2027-01-04")
    assert sched["next_scheduled"] is True and sched["next_check"] == "2027-01-04"
    assert mapgap.next_line(sched) == "Next check Jan 4."
    assert sched["moved"] == ["First map gap run; the next check, on Jan 4, shows what moved."]
    assert "Next check Jan 4." in mapgap.dashboard_html(sched)
    assert mapgap.next_line({}) == "" and mapgap._day_text("not a day") == "" and mapgap._day_text(fx.NOW) == "2026-12-07"


def test_the_stage_reads_its_next_run_off_its_own_schedule():
    first_monday = Stage(id="inbound_map_gap", kind="mapgap", owner="seo", mode="live", summary="",
                         schedule=["%s Mon 09:40" % d for d in ("1st", "2nd", "3rd", "4th", "5th", "6th", "7th")],
                         presets=[], params={})
    tz = "America/New_York"
    assert im.next_run(first_monday, fx.NOW, tz) == "2027-01-04"                  # Dec 7 10:40am, after the run
    assert im.next_run(first_monday, fx.NOW - timedelta(hours=3), tz) == "2026-12-07"   # 7:40am, before it
    assert im.next_run(first_monday, fx.NOW + timedelta(days=8), tz) == "2027-01-04"
    assert im.next_run(first_monday, fx.NOW + timedelta(days=31), tz) == "2027-02-01"
    assert im.next_run(stage(), fx.NOW, tz) == ""                                    # no schedule, no date
    odd = Stage(id="x", kind="mapgap", owner="seo", mode="live", summary="", schedule=["whenever it likes"],
                presets=[], params={})
    assert im.next_run(odd, fx.NOW, tz) == ""


def test_compare_runs_names_who_joined_and_left_and_our_position():
    def run_of(rivals, pos, day):
        return {"date": day, "next_check": "", "keywords": ["we buy houses"], "positions": {"we buy houses": pos},
                "search_errors": {}, "rivals": [{"name": n, "place_id": "pid-%s" % n.lower()} for n in rivals],
                "actions": [], "checks": []}
    moved = mapgap.compare_runs(run_of(["Alpha", "Bravo", "Charlie"], 5, "2026-12-07"),
                                run_of(["Alpha", "Bravo", "Delta"], 3, "2027-01-06"))
    assert "New in the top three: Delta." in moved
    assert "No longer in the top three: Charlie." in moved
    assert "'we buy houses': #5 to #3." in moved
    assert mapgap.compare_runs(run_of(["A"], 5, "2026-12-07"), run_of(["A"], 5, "2027-01-06")) == [
        "Nothing moved since Dec 7."]


# ---------------------------------------------------------------------- the dashboard and the files
def test_the_dashboard_has_four_tabs_and_nothing_from_outside(tmp_path):
    run, _s, _d = engine()
    page = mapgap.dashboard_html(run)
    assert len(re.findall(r'class="panel"', page)) == 4
    for tab in ("Overview", "Compare", "Action plan", "Map"):
        assert ">%s</label>" % tab in page, tab
    assert "<script" not in page.lower()
    assert not re.search(r'\bsrc\s*=\s*["\']?\s*(https?:)?//', page, re.I)
    assert not re.search(r"<link\b", page, re.I) and "@import" not in page
    assert not re.search(r"url\(\s*['\"]?(https?:)?//", page, re.I)
    assert "@media print" in page
    anchors = re.findall(r"<a\b[^>]*>", page)
    assert anchors and all('rel="noopener noreferrer"' in a for a in anchors)
    assert chr(0x2014) not in page and chr(0x2013) not in page


def test_the_files_written(tmp_path):
    run, _s, _d = engine()
    names = mapgap.write_files(run, tmp_path / "out")
    assert names == ["map_gap.html", "checks.csv", "actions.csv", "map_gap.json"]
    with open(tmp_path / "out" / "checks.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert len(rows) == len(run["checks"]) + 1
    with open(tmp_path / "out" / "actions.csv", newline="", encoding="utf-8") as fh:
        acts = list(csv.reader(fh))
    assert len(acts) == len(run["actions"]) + len(run["later"]) + 1
    saved = json.loads((tmp_path / "out" / "map_gap.json").read_text(encoding="utf-8"))
    assert saved["verdict"] == run["verdict"] and len(saved["checks"]) == len(run["checks"])


# ---------------------------------------------------------------------- the contract for the other builders
def test_latest_rivals_contract():
    assert mapgap.latest() is None
    assert mapgap.latest_rivals() == []
    run, _s, _d = engine()
    mapgap.save(run)
    got = mapgap.latest_rivals()
    assert [set(r) for r in got] == [{"name", "website", "domain", "place_id", "cid", "rank"}] * 3
    assert [r["name"] for r in got] == ["Alpha Home Offers", "Bravo Cash Buyers", "Charlie Property Partners"]
    assert [r["rank"] for r in got] == [1, 2, 4]           # their places for the main keyword
    assert [r["rank"] for r in mapgap.latest_rivals("cash home buyers")] == [2, 4, 1]
    assert mapgap.latest_rivals("a search never run") == []
    assert got[0]["domain"] == "alpha-home-offers.example" and got[0]["place_id"] == "pid-alpha"


# ---------------------------------------------------------------------- the money
def test_without_dataforseo_the_off_site_checks_read_no_data_and_the_free_path_runs():
    run, serp, _d = engine(max_searches=16)
    for cid in ("links_to_them", "brand_searches"):
        c = check_of(run, cid)
        assert c["verdict"] == "no_data" and "connect DataForSEO" in c["note"], cid
    dirs = [c for c in run["checks"] if c["id"].startswith("dir_")]
    assert len(dirs) == 3 and all(c["verdict"] == "no_data" for c in dirs)
    assert run["positions"]["we buy houses"] == 5
    assert check_of(run, "reviews_total")["verdict"] == "gap"
    assert run["cost"]["dataforseo_usd"] == 0 and run["cost"]["serpapi_searches"] == serp.paid == 13
    assert 28 <= len(run["checks"]) <= 32


def test_with_dataforseo_the_run_stays_inside_its_cap():
    run, serp, d = engine(dfs=True)
    assert check_of(run, "links_to_them")["us"] == 12
    assert check_of(run, "brand_searches")["rivals"] == [90, 50, 70]
    assert check_of(run, "photos")["verdict"] == "gap"
    assert 0 < d.spent <= 0.50 and run["cost"]["dataforseo_usd"] == round(d.spent, 4)
    assert serp.paid == 5                       # four review reads and one AI Mode search stay on SerpApi


def test_the_plan_matches_a_run(monkeypatch):
    p = fx.profile()
    near = mapgap.nearby_places(p, True)
    assert len(near) == 4 and all(x.get("point") for x in near)
    tight = mapgap.plan(p, keywords=list(fx.KEYWORDS), dfs_ready=False, serp_ready=True, ai_model=True, nearby=4,
                        nearby_points=True, max_searches=16)
    assert tight["serpapi_searches"] == 13 and tight["over_cap"] == 0
    assert any("four points around your pin" in line for line in tight["lines"])
    roomy = mapgap.plan(p, keywords=list(fx.KEYWORDS), dfs_ready=False, serp_ready=True, ai_model=True, nearby=4,
                        nearby_points=True, max_searches=30)
    assert roomy["serpapi_searches"] == 17
    run16, serp16, _d = engine(max_searches=16)
    assert run16["nearby"] == [] and "cap of 16 searches" in run16["nearby_note"] and serp16.paid == 13
    run30, serp30, _d = engine(max_searches=30)
    assert len(run30["nearby"]) == 4 and serp30.paid == 17
    paid = mapgap.plan(p, keywords=list(fx.KEYWORDS), dfs_ready=True, serp_ready=True, ai_model=True, nearby=4,
                       nearby_points=True, max_searches=16)
    assert paid["serpapi_searches"] == 5 and 0.2 < paid["dataforseo_usd"] < 0.5


def test_named_places_win_over_the_points(monkeypatch):
    p = fx.profile()
    p["service_area"]["places"] = [{"name": "Maryville", "lat": 35.7565, "lng": -83.9705},
                                   {"name": "No coordinates"}]
    near = mapgap.nearby_places(p, True)
    assert [x["name"] for x in near] == ["Maryville"] and not near[0].get("point")
    assert mapgap.nearby_places(p, False) == []
    assert mapgap.nearby_places(fx.profile(), True, points=False) == []


# ---------------------------------------------------------------------- the stage
def stage(mode="plan", **params):
    return Stage(id="inbound_map_gap", kind="mapgap", owner="seo", mode=mode, summary="", schedule=[], presets=[],
                 params=params)


def test_block_problems():
    assert im.block_problems(stage(keywords=["we buy houses"], max_usd=0.5, directories=True, ai_check=False,
                                   nearby=[{"name": "Maryville", "lat": 35.75, "lng": -83.97}], max_searches=16)) == []
    probs = im.block_problems(stage(max_usdd=0.5, keywords="we buy houses", nearby=[{"name": "x"}], max_searches=0,
                                    ai_check="yes", max_usd=9))
    text = " | ".join(probs)
    assert "did you mean max_usd" in text
    assert "keywords must be a list" in text
    assert "nearby must be" in text
    assert "max_searches must be" in text
    assert "ai_check must be true or false" in text
    assert "max_usd must be a number from 0 to 5" in text
    assert im.block_problems(Stage(id="x", kind="rankgrid", owner="seo", mode="plan", summary="", schedule=[],
                                   presets=[], params={"max_usdd": 1})) == []


def test_the_stage_in_plan_mode_calls_no_searcher_and_no_dataforseo(monkeypatch):
    from inbound import dataforseo, serp as serp_mod, spendcap

    def refuse(*a, **kw):
        raise AssertionError("plan mode must not build a paid client")
    monkeypatch.setattr(spendcap, "searcher", refuse)
    monkeypatch.setattr(serp_mod, "SerpApi", refuse)
    monkeypatch.setattr(dataforseo, "client", refuse)
    monkeypatch.setenv("SERPAPI_KEY", "test-serpapi")
    monkeypatch.setattr(im, "SERP", None)
    monkeypatch.setattr(im, "DFS", None)
    monkeypatch.setattr(im, "OWN", {})
    st = stage()
    out = Summary(stage=st.id, kind=st.kind, owner=st.owner, mode=st.mode, live=False)
    ctx = Ctx(policy=None, stage=st, crm=None, run_id="t", now=fx.NOW, live=False, out=out)
    im.run_mapgap(ctx)
    assert out.head.startswith("Would compare us with the three businesses above us on Google Maps")
    assert "13 SerpApi searches" in out.head
    assert out.would_usd > 0 and out.acted == 0 and not out.problems
    assert out.lines[-1] == "The map gap was never run yet."


# ---------------------------------------------------------------------- the selftest section
class Checks:
    def __init__(self):
        self.passed, self.failed = [], []

    def __call__(self, ok, msg):
        (self.passed if ok else self.failed).append(msg)


def test_the_selftest_section(tmp_path):
    check = Checks()
    fx.run(check, tmp_path)
    assert not check.failed, "\n".join(check.failed)
    assert len(check.passed) >= 30, "only %d checks ran" % len(check.passed)
