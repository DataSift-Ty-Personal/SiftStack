"""The keyword map (inbound/fanout.py): seeds, volume, intent and page type, one main keyword per page, the pages
that already target it, the four-test rule and the priority. Zero network: a fake DataForSEO client, a fake
SerpApi, an invented site. Every person, street and number is invented (Example and Sample streets, the
865-555-01xx exchange, example.com)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from inbound import content, dataforseo, fanout, history  # noqa: E402

KNOX, KNOXVILLE = 9059359, 1026036
CONTRACT = {"keyword", "volume", "volume_scope", "difficulty", "intent", "page_type", "cluster", "main", "target_url",
            "status", "priority"}


def prof() -> dict:
    p = json.loads((ROOT / "team" / "inbound_profile.example.json").read_text(encoding="utf-8"))
    p["business"]["example"] = False
    return p


def _results(keyword: str, n: int = 5, *, directories: bool = False) -> list[dict]:
    if directories:
        doms = ["yelp.com", "bbb.org", "angi.com", "thumbtack.com", "zillow.com", "facebook.com", "nextdoor.com",
                "yellowpages.com", "homeadvisor.com", "mapquest.com"]
        return [{"rank": i + 1, "url": "https://www.%s/biz/x%d" % (d, i), "domain": d, "title": "Top 10 lists %d" % i}
                for i, d in enumerate(doms)]
    words = keyword.title()
    return [{"rank": i + 1, "url": "https://site%d.example/%s/" % (i, keyword.replace(" ", "-")),
             "domain": "site%d.example" % i, "title": "%s | Site %d" % (words, i)} for i in range(n)]


class FakeDFS:
    """The DataForSEO helpers fanout calls, with the shapes inbound/dataforseo returns."""

    def __init__(self, county=None, city=None, difficulty=None, organic=None, ideas=None, budget_on=()):
        self.county, self.city = dict(county or {}), dict(city or {})
        self.diff = dict(difficulty or {})
        self.org = dict(organic or {})
        self.ideas = list(ideas or [])
        self.budget_on = set(budget_on)
        self.spent, self.calls, self.volume_tasks, self.organic_kw = 0.0, [], [], []

    def _pay(self, path: str, usd: float) -> None:
        if path in self.budget_on:
            raise dataforseo.Budget("this run's DataForSEO limit of $0.10 is reached")
        self.spent += usd
        self.calls.append({"path": path, "usd": usd})

    def location_code(self, name: str, *, kind: str = "serp"):
        key = ",".join(x.strip() for x in name.lower().split(","))
        return {"knox county,tennessee,united states": KNOX, "knoxville,tennessee,united states": KNOXVILLE}.get(key)

    def search_volume(self, keywords, *, location_code, language="en"):
        self._pay("volume", 0.09)
        self.volume_tasks.append((location_code, list(keywords)))
        src = self.county if location_code == KNOX else self.city
        return {k: {"volume": src[k]} for k in keywords if k in src}

    def keyword_ideas(self, seeds, *, location_code=2840, language="en", limit=200):
        self._pay("ideas", 0.024)
        return list(self.ideas)

    def related_keywords(self, seed, *, location_code=2840, language="en", depth=2, limit=100):
        self._pay("related", 0.024)
        return []

    def keyword_difficulty(self, keywords, *, location_code=2840, language="en"):
        self._pay("difficulty", 0.012)
        return {k: self.diff.get(k, 30) for k in keywords}

    def organic(self, keyword, *, location_code=None, lat=None, lng=None, radius_m=20000, depth=10, paa_clicks=0,
                language="en"):
        self._pay("organic", 0.002)
        self.organic_kw.append(keyword)
        paa = [{"question": "How long does it take to sell a house for cash in Knoxville?"}] if paa_clicks else []
        return {"organic": self.org.get(keyword, _results(keyword)), "paa": paa, "related": []}

    def autocomplete(self, keyword, *, location_code=None, language="en"):
        self._pay("autocomplete", 0.002)
        return [keyword + " reviews", keyword + " houston"]


class NoAds:
    def ready(self):
        return False

    def missing(self):
        return ["GOOGLE_ADS_DEVELOPER_TOKEN"]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path / "inbound"))
    for k in ("INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "AGENTS_DATA_DIR"):
        monkeypatch.delenv(k, raising=False)


def _build(p=None, **kw):
    kw.setdefault("pages", [])
    kw.setdefault("gsc_rows", [])
    kw.setdefault("ads", NoAds())
    return fanout.build(p or prof(), **kw)


def _main(result: dict, group: str) -> dict:
    return next(r for r in result["rows"] if r["group"] == group and r["main"])


# ---------------------------------------------------------------------- rules
def test_intent_and_page_type_rules():
    p = prof()
    c = fanout.classify
    assert c("we buy houses maryville", p)["page_type"] == "area" and c("we buy houses maryville", p)["intent"] == "local"
    assert c("we buy houses knoxville", p)["page_type"] == "service", "the home city belongs to the home page"
    assert c("we buy houses", p) == {"intent": "unknown", "page_type": "service", "cluster": "general", "place": "",
                                     "near_me": False}
    assert c("sell inherited house", p)["page_type"] == "situation" and c("sell inherited house", p)["cluster"] == "inherited"
    assert c("how to sell an inherited house", p)["page_type"] == "post"
    assert c("who buys houses knoxville", p)["page_type"] == "service", "a core phrase stays a buying search"
    assert c("example home buyers reviews", p)["intent"] == "navigational"
    assert c("we buy houses near me", p)["near_me"] is True


def test_near_me_is_never_the_main_keyword():
    county = {"we buy houses near me": 9000, "we buy houses knoxville": 320, "we buy houses": 880,
              "sell my house fast near me": 4000}
    r = _build(client=FakeDFS(county=county))
    nm = [x for x in r["rows"] if x["near_me"]]
    assert nm and not any(x["main"] for x in nm)
    assert next(x for x in nm if x["keyword"] == "we buy houses near me")["volume"] == 9000, "its number is kept"
    assert _main(r, "service")["keyword"] == "we buy houses knoxville", "local beats general, even on lower volume"


def test_one_main_keyword_per_page_group():
    r = _build(client=FakeDFS(county={"we buy houses maryville": 90, "sell my house fast maryville": 140}))
    groups: dict[str, int] = {}
    for x in r["rows"]:
        if x["main"]:
            groups[x["group"]] = groups.get(x["group"], 0) + 1
    assert groups and all(n == 1 for n in groups.values())
    assert _main(r, "area:maryville")["keyword"] == "sell my house fast maryville", "volume decides among local ones"
    for x in r["rows"]:
        assert CONTRACT <= set(x)
        assert x["intent"] in ("local", "situation", "question", "navigational", "unknown")
        assert x["page_type"] in ("service", "area", "situation", "post", "skip")
        assert x["status"] in ("have", "weak", "missing", "conflict", "skip")
        assert x["volume_scope"] in ("county", "city", "country", "gsc", None)


def test_no_volume_reads_none_never_zero_and_sorts_last():
    fake = FakeDFS(county={"we buy houses knoxville": 320}, city={"sell inherited house knoxville": 40})
    r = _build(client=fake)
    vols = {x["keyword"]: x for x in r["rows"]}
    assert vols["we buy houses knoxville"]["volume"] == 320 and vols["we buy houses knoxville"]["volume_scope"] == "county"
    assert vols["sell inherited house knoxville"]["volume_scope"] == "city", "the city fills what the county left blank"
    blank = [x for x in r["rows"] if x["volume"] is None]
    assert blank and all(x["volume_scope"] is None for x in blank) and not any(x["volume"] == 0 for x in r["rows"])
    order = [x["volume"] is None for x in r["rows"]]
    assert order == sorted(order), "rows with no volume come after every numbered row"
    assert [x["priority"] is None for x in r["rows"]] == sorted(x["priority"] is None for x in r["rows"])
    assert len(fake.volume_tasks) == 2 and fake.volume_tasks[0][0] == KNOX and fake.volume_tasks[1][0] == KNOXVILLE
    assert len(fake.volume_tasks[0][1]) <= fanout.MAX_KEYWORDS
    assert set(fake.volume_tasks[1][1]).isdisjoint({"we buy houses knoxville"}), "the second task asks only the blanks"
    csv_text = fanout.rows_csv(r["rows"])
    assert "no data" in csv_text and csv_text.splitlines()[0].startswith("keyword,main,page_type")


def test_priority_formula_and_none_without_difficulty():
    row = {"volume": 200, "difficulty": 40, "intent": "local", "page_type": "area"}
    assert fanout.priority(row) == 120.0
    assert fanout.priority(dict(row, intent="unknown", page_type="service")) == pytest.approx(96.0)
    assert fanout.priority(dict(row, intent="question", page_type="post")) == 60.0
    assert fanout.priority(dict(row, difficulty=None)) is None and fanout.priority(dict(row, volume=None)) is None
    r = _build()
    assert all(x["priority"] is None for x in r["rows"])
    assert any("connect DataForSEO" in n for n in r["notes"]), "it says what would measure what had no data"


def test_negatives_and_trademarks_are_dropped():
    rows = [{"query": q, "page": "https://www.example.com/", "impressions": 50, "clicks": 1, "position": 12.0}
            for q in ("homes for sale knoxville", "we buy ugly houses knoxville", "realtor near me",
                      "sell my house fast knoxville", "real estate jobs knoxville")]
    ideas = [{"keyword": "opendoor knoxville", "volume": 500, "difficulty": 20, "scope": "country"},
             {"keyword": "sell inherited property fast", "volume": 300, "difficulty": 25, "scope": "country"},
             {"keyword": "we buy houses houston", "volume": 900, "difficulty": 25, "scope": "country"}]
    r = _build(gsc_rows=rows, client=FakeDFS(ideas=ideas))
    kws = {x["keyword"] for x in r["rows"]}
    for bad in ("homes for sale knoxville", "we buy ugly houses knoxville", "realtor near me", "real estate jobs knoxville",
                "opendoor knoxville", "we buy houses houston", "we buy houses knoxville houston"):
        assert bad not in kws, bad
    from inbound import keywords
    assert keywords.negative_hit("who is the best real estate agent in knoxville") == "best real estate agent"
    assert keywords.negative_hit("is 200 000 enough to build a house") == "build a house"
    assert not keywords.negative_hit("sell my house without a real estate agent in knoxville"), "a seller's search"
    assert "sell my house fast knoxville" in kws and "sell inherited property fast" in kws
    idea = next(x for x in r["rows"] if x["keyword"] == "sell inherited property fast")
    assert idea["volume_scope"] in ("country", "county", "city") and "keyword ideas" in idea["sources"]


# ---------------------------------------------------------------------- pages and the four tests
def test_existing_pages_mark_have_weak_and_conflict():
    pages = [{"url": "https://www.example.com/", "title": "We Buy Houses Knoxville | Example Home Buyers",
              "h1": ["We buy houses in Knoxville"]},
             {"url": "https://www.example.com/sell-inherited-house/", "title": "Selling an estate",
              "h1": ["Sell an inherited house in Knoxville"]},
             {"url": "https://www.example.com/inherited-houses-knoxville/", "title": "Sell Inherited House Knoxville",
              "h1": ["Sell an inherited house in Knoxville"]},
             {"url": "https://www.example.com/sell-house-with-tenants/", "title": "Sell your rental with tenants",
              "h1": ["Sell a rental house with tenants in Knoxville"]}]
    gsc = [{"query": "sell rental house knoxville", "page": "https://www.example.com/sell-house-with-tenants/",
            "impressions": 120, "clicks": 1, "position": 18.0}]
    county = {"we buy houses knoxville": 320, "sell inherited house knoxville": 50, "sell rental house knoxville": 30}
    r = _build(pages=pages, gsc_rows=gsc, client=FakeDFS(county=county))
    svc = _main(r, "service")
    assert svc["status"] == "have" and svc["target_url"] == "https://www.example.com/"
    inh = _main(r, "situation:inherited")
    assert inh["status"] == "conflict" and "Search Console cleanup" in inh["why"]
    land = _main(r, "situation:landlord")
    assert land["status"] == "weak" and land["target_url"].endswith("/sell-house-with-tenants/") and "18" in land["why"]
    support = [x for x in r["rows"] if x["group"] == "situation:inherited" and not x["main"]]
    assert support and all(x["status"] == "conflict" for x in support), "supporting searches follow their page"


BLOUNT = 9059318


class TwoCountyDFS(FakeDFS):
    """Knox and Blount each answer with their own searches (live 2026-12-08: only the first county was measured)."""

    def __init__(self, knox, blount, **kw):
        super().__init__(county=knox, **kw)
        self.blount = dict(blount)

    def location_code(self, name: str, *, kind: str = "serp"):
        key = ",".join(x.strip() for x in name.lower().split(","))
        return BLOUNT if key == "blount county,tennessee,united states" else super().location_code(name, kind=kind)

    def search_volume(self, keywords, *, location_code, language="en"):
        if location_code == BLOUNT:
            self._pay("volume", 0.09)
            self.volume_tasks.append((location_code, list(keywords)))
            return {k: {"volume": self.blount[k]} for k in keywords if k in self.blount}
        return super().search_volume(keywords, location_code=location_code, language=language)


def test_every_service_county_is_measured_and_the_counts_are_added():
    fake = TwoCountyDFS(knox={"we buy houses maryville": 10, "we buy houses knoxville": 320},
                        blount={"we buy houses maryville": 90, "we buy houses alcoa": 30})
    r = _build(client=fake)
    vols = {x["keyword"]: x for x in r["rows"]}
    assert vols["we buy houses maryville"]["volume"] == 100 and vols["we buy houses maryville"]["volume_scope"] == "county"
    assert vols["we buy houses alcoa"]["volume"] == 30, "a search only the second county has still gets its number"
    assert vols["we buy houses knoxville"]["volume"] == 320
    assert [t[0] for t in fake.volume_tasks][:2] == [KNOX, BLOUNT]


def test_the_home_page_holds_the_service_search_no_page_names():
    """Live 2026-12-08: the top service search read "skip" with no page, because the home page's title said "Sell
    Your House Fast" rather than the main keyword. The home page is the service page: it is weak, not missing."""
    pages = [{"url": "https://www.example.com/", "title": "Sell Your House Fast in Knoxville, TN | Example",
              "h1": ["Need to sell your Knoxville home?"]},
             {"url": "https://www.example.com/sell-inherited-house/", "title": "Sell an Inherited House in Knoxville",
              "h1": ["Sell an inherited house in Knoxville"]}]
    r = _build(pages=pages, client=FakeDFS(county={"we buy houses knoxville": 320}))
    svc = _main(r, "service")
    assert svc["keyword"] == "we buy houses knoxville"
    assert svc["status"] == "weak" and svc["target_url"] == "https://www.example.com/"
    assert "home page is the service page" in svc["why"]


# ---------------------------------------------------------------------- page first (live 2026-12-08)
HOME = {"url": "https://www.example.com/", "title": "We Buy Houses Knoxville | Example Home Buyers",
        "h1": ["We buy houses in Knoxville"]}


def _row(result: dict, keyword: str) -> dict:
    return next(r for r in result["rows"] if r["keyword"] == keyword)


def test_a_group_goes_to_the_page_that_holds_its_other_searches():
    """Live 2026-12-08: the inherited group's top search was "sell estate house knoxville", the page said "Sell an
    Inherited House in Knoxville", and the whole group read as missing while the page existed."""
    page = {"url": "https://www.example.com/sell-inherited-house/", "title": "Sell an Inherited House in Knoxville, TN",
            "h1": ["You inherited a house. Now what?"]}
    r = _build(pages=[HOME, page], client=FakeDFS(county={"sell estate house knoxville": 30,
                                                          "sell inherited house knoxville": 20}))
    inh = _main(r, "situation:inherited")
    assert inh["keyword"] == "sell inherited house knoxville", "the search the page says becomes the main"
    assert inh["target_url"] == page["url"] and inh["status"] == "have"
    assert _row(r, "sell estate house knoxville")["target_url"] == page["url"], "the old main supports the page"
    # A main far bigger than the page's own search stays the main: the page is told to say it
    r = _build(pages=[HOME, page], client=FakeDFS(county={"sell estate house knoxville": 100,
                                                          "sell inherited house knoxville": 20}))
    inh = _main(r, "situation:inherited")
    assert inh["keyword"] == "sell estate house knoxville" and inh["target_url"] == page["url"]
    assert inh["status"] == "weak" and "title lacks" in inh["why"]


def test_a_situation_page_beats_a_how_to_post_and_the_post_keeps_its_question():
    page = {"url": "https://www.example.com/sell-inherited-house/", "title": "Sell an Inherited House in Knoxville, TN"}
    post = {"url": "https://www.example.com/blog/how-to-sell-an-inherited-house-knoxville/",
            "title": "How to Sell an Inherited House in Knoxville (Without the Headache)"}
    r = _build(pages=[HOME, page, post], client=FakeDFS(county={"sell inherited house knoxville": 20}))
    inh = _main(r, "situation:inherited")
    assert inh["target_url"] == page["url"] and inh["status"] == "have", "a seller's search goes to the page"
    how = _row(r, "how to sell an inherited house knoxville")
    assert how["target_url"] == post["url"] and how["status"] == "have", "the question goes to the post"
    assert not any(x["status"] == "conflict" for x in r["rows"]), "a page and a post on one topic do not fight"


def test_a_search_another_page_says_word_for_word_moves_to_that_page():
    """The service group is the home page's; "sell house as is knoxville" belongs to the page whose title says it."""
    asis = {"url": "https://www.example.com/sell-house-as-is/", "title": "Sell Your House As-Is in Knoxville, TN",
            "h1": ["Can't afford the repairs? Don't bother."]}
    r = _build(pages=[HOME, asis], client=FakeDFS(county={"we buy houses knoxville": 320}))
    moved = _row(r, "sell house as is knoxville")
    assert moved["target_url"] == asis["url"] and moved["status"] == "have"
    assert moved["group"] != "service"
    assert _main(r, moved["group"])["target_url"] == asis["url"]
    svc = _main(r, "service")
    assert svc["keyword"] == "we buy houses knoxville" and svc["target_url"] == HOME["url"] and svc["status"] == "have"
    assert any(pg["target_url"] == asis["url"] and pg["status"] == "have" for pg in r["pages"]), "the page is listed"


def test_house_home_and_property_read_as_one_word_to_a_seller():
    page = {"url": "https://www.example.com/sell-vacant-property/", "title": "Sell a Vacant Property in Knoxville, TN",
            "h1": ["That empty house costs you every month."]}
    r = _build(pages=[HOME, page], client=FakeDFS())
    vac = _main(r, "situation:vacant")
    assert vac["target_url"] == page["url"] and vac["status"] == "have"
    assert vac["keyword"] == "sell vacant property knoxville", "the page's own words are the main"
    assert fanout._heading_holds({"keyword": "sell vacant house knoxville", "place": "Knoxville"}, page,
                                 fanout._area(prof()))[0], "property and house are one word in the close form"


def test_the_as_is_address_is_the_needs_work_page_and_a_post_does_not_take_it():
    """Live 2026-12-08: the needs-work searches went to a how-to post, because "as is" is two filler words and the
    as-is page's address read as fitting nothing."""
    asis = {"url": "https://www.example.com/sell-house-as-is/",
            "title": "Sell Your House As-Is in Knoxville, TN | No Repairs Needed",
            "h1": ["Can't afford the repairs? Don't bother."]}
    post = {"url": "https://www.example.com/blog/sell-house-fast-without-repairs-knoxville/",
            "title": "Sell Your Knoxville House Fast Without Making Any Repairs"}
    r = _build(pages=[HOME, asis, post], client=FakeDFS())
    assert _row(r, "sell house that needs repairs knoxville")["target_url"] == asis["url"]
    on_page = [x for x in r["rows"] if x["target_url"] == asis["url"] and x["main"]]
    assert on_page and on_page[0]["keyword"] == "sell house as is knoxville" and on_page[0]["status"] == "have"
    assert not any(x["target_url"] == post["url"] and x["page_type"] == "situation" for x in r["rows"])


def test_the_business_name_in_a_title_holds_no_search():
    """Live 2026-12-08: a "| ... Home Buyers" business name gave every title "home" and "buyers", so three Knox
    County posts held "house buyers knox county" and read as three pages fighting over it."""
    posts = [{"url": "https://www.example.com/blog/behind-on-taxes-knox-county/",
              "title": "Behind on Property Taxes in Knox County? | Example Home Buyers"},
             {"url": "https://www.example.com/blog/foreclosure-in-knox-county/",
              "title": "Understanding Foreclosure in Knox County | Example Home Buyers"}]
    r = _build(pages=[HOME] + posts, client=FakeDFS())
    row = _row(r, "house buyers knox county")
    assert row["status"] != "conflict" and row["target_url"] not in {p["url"] for p in posts}
    assert not any(x["status"] == "conflict" for x in r["rows"])


def test_a_town_page_the_results_skip_does_not_block_the_next_town():
    """Live 2026-12-08: the Louisville page was skipped (its results are directories), yet every later town was
    refused as "too close to the Louisville page (planned in this map)"."""
    county = {"we buy houses maryville": 140, "we buy houses alcoa": 30}
    fake = FakeDFS(county=county, organic={"we buy houses maryville": _results("we buy houses maryville",
                                                                              directories=True)})
    r = _build(client=fake)
    mary, alc = _main(r, "area:maryville"), _main(r, "area:alcoa")
    assert mary["status"] == "skip" and "directories" in mary["why"]
    assert alc["tests"]["distinct"] is True and "Maryville" not in alc["why"]
    assert not any("_draft" in x for x in r["rows"]), "the draft text never lands in the saved map"


def test_a_town_with_no_difficulty_is_not_passed_by_a_smaller_town_that_has_one():
    """Live 2026-12-08: 'we buy houses louisville' carried Louisville, Kentucky's national difficulty and was planned
    ahead of 'we buy houses maryville' (twice its local searches, no difficulty), which the doorway check then skipped
    as too close to it."""
    county = {"we buy houses maryville": 140, "we buy houses alcoa": 70}
    r = _build(client=FakeDFS(county=county, difficulty={"we buy houses maryville": None, "we buy houses alcoa": 2}))
    mary, alc = _main(r, "area:maryville"), _main(r, "area:alcoa")
    assert mary["priority"] is None and alc["priority"] is not None, "the shown priority stays 'no data'"
    assert mary["status"] == "missing" and mary["why"].startswith("build it")
    assert alc["status"] == "skip" and "the Maryville page (planned in this map)" in alc["why"]
    order = [x["group"] for x in r["pages"]]
    assert order.index("area:maryville") < order.index("area:alcoa")


def test_search_console_still_beats_the_home_pages_default_hold():
    """The home page holds a service search no heading says; a page Search Console shows ranking for it wins."""
    home = {"url": "https://www.example.com/", "title": "Sell Your House Fast in Knoxville, TN | Example"}
    gsc = [{"query": "we buy houses knoxville", "page": "https://www.example.com/cash-offer/", "impressions": 200,
            "clicks": 3, "position": 7.0}]
    r = _build(pages=[home], gsc_rows=gsc, client=FakeDFS(county={"we buy houses knoxville": 320}))
    svc = _main(r, "service")
    assert svc["target_url"] == "https://www.example.com/cash-offer/" and not svc.get("home_page")


def test_every_action_carries_its_numbers_a_done_when_and_the_number_to_watch():
    pages = [{"url": "https://www.example.com/", "title": "We Buy Houses Knoxville | Example Home Buyers",
              "h1": ["We buy houses in Knoxville"]},
             {"url": "https://www.example.com/sell-house-with-tenants/", "title": "Sell your rental with tenants",
              "h1": ["Sell a rental house with tenants in Knoxville"]}]
    gsc = [{"query": "sell rental house knoxville", "page": "https://www.example.com/sell-house-with-tenants/",
            "impressions": 120, "clicks": 1, "position": 18.0}]
    county = {"we buy houses knoxville": 320, "sell rental house knoxville": 30, "we buy houses maryville": 140}
    r = _build(pages=pages, gsc_rows=gsc, client=FakeDFS(county=county))
    land = _main(r, "situation:landlord")
    pg = next(x for x in r["pages"] if x["group"] == "situation:landlord")
    assert land["status"] == "weak" and pg["action"]["done_when"].startswith("it ranks at 10 or better")
    assert pg["action"]["watch"].endswith("today 18.0") and "30 searches a month" in pg["action"]["do"]
    svc = next(x for x in r["pages"] if x["group"] == "service")
    assert svc["status"] == "have" and svc["action"] == {}, "a page that needs nothing carries no action"
    built = [x for x in r["pages"] if x["status"] == "missing" and x["why"].startswith("build it")]
    assert built and all(x["action"]["watch"].endswith("today none (no page answers it)") for x in built)
    md = fanout.markdown(r, "Example Home Buyers")
    assert "## What to do, best first" in md and "Done when:" in md and "Watch:" in md
    assert any("Done when:" in ln for ln in fanout.answer_lines(r))
    blind = _build(client=FakeDFS(county=county))
    miss = [x for x in blind["pages"] if x["status"] == "missing" and x["why"].startswith("build it")]
    assert miss and all("today no data (connect Search Console)" in x["action"]["watch"] for x in miss), \
        "without Search Console today's value is no data, never 0"


def test_the_four_tests_refuse_a_near_duplicate_area_page():
    p = prof()
    earlier = {"an earlier draft (#4, area page in Alcoa)": content.page_draft("we buy houses in Alcoa", p)["text"]}
    county = {"we buy houses maryville": 140, "we buy houses alcoa": 30, "we buy houses farragut": 20}
    r = _build(p, earlier=earlier, client=FakeDFS(county=county))
    mary = _main(r, "area:maryville")
    assert mary["status"] == "skip" and mary["why"].startswith("too close to an earlier draft (#4")
    assert "more words of real Maryville facts" in mary["why"]
    alc = _main(r, "area:alcoa")
    assert alc["status"] == "skip" and "already covers" not in alc["why"]


def test_one_new_area_page_at_a_time_without_local_facts():
    county = {"we buy houses maryville": 140, "we buy houses alcoa": 30}
    r = _build(client=FakeDFS(county=county))
    mary, alc = _main(r, "area:maryville"), _main(r, "area:alcoa")
    assert mary["status"] == "missing" and mary["tests"]["distinct"] is True
    assert alc["status"] == "skip" and alc["why"].startswith("too close to the Maryville page (planned in this map)")


def test_the_four_tests_refuse_a_topic_whose_results_are_directories():
    kw = "sell vacant house knoxville"
    county = {kw: 60}
    r = _build(client=FakeDFS(county=county, organic={kw: _results(kw, directories=True)}))
    row = _main(r, "situation:vacant")
    assert row["keyword"] == kw and row["status"] == "skip" and "directories" in row["why"]
    assert row["tests"]["dedicated"] is False and row["tests"]["demand"] is True


def test_low_demand_and_an_unoffered_topic_are_skipped():
    p = prof()
    county = {"we buy houses alcoa": 4}
    r = _build(p, client=FakeDFS(county=county))
    assert _main(r, "area:alcoa")["status"] == "skip" and "under 10" in _main(r, "area:alcoa")["why"]
    ok, why = fanout._offers({"keyword": "sell my land fast", "cluster": "general"}, p)
    assert not ok and "land" in why


def test_a_passing_page_says_build_it_and_the_checks_are_capped():
    fake = FakeDFS(county={"we buy houses maryville": 140, "sell inherited house knoxville": 70,
                           "sell rental house knoxville": 50})
    r = _build(client=fake, max_serp_checks=1, head_searches=0, max_autocomplete=0)
    built = [pg for pg in r["pages"] if pg["status"] == "missing" and pg["why"].startswith("build it")]
    unread = [pg for pg in r["pages"] if pg["status"] == "missing" and "the results" in pg["why"]]
    assert len(built) == 1 and unread, "one results check this run; the rest say they were not checked"
    assert fake.organic_kw == [built[0]["main"]]
    assert r["cost"]["dataforseo_usd"] == pytest.approx(fake.spent) and r["cost"]["dataforseo_calls"] == len(fake.calls)


def test_a_budget_refusal_is_said_and_nothing_reads_as_zero():
    fake = FakeDFS(county={"we buy houses knoxville": 320}, budget_on={"volume"})
    r = _build(client=fake)
    assert all(x["volume"] is None or x["volume_scope"] == "country" for x in r["rows"])
    assert any("DataForSEO stopped this run" in n for n in r["notes"])


def test_free_path_reads_serpapi_people_also_ask():
    class FakeSerp:
        paid, usd = 0, 0.01

        def ready(self):
            return True

        def search(self, params, fresh=False):
            self.paid += 1
            return {"suggestions": [{"value": params["q"] + " fast"}]}

        def google(self, q, location="", **k):
            self.paid += 1
            return {"organic_results": [{"position": i + 1, "title": "Sell your house %d" % i,
                                         "link": "https://s%d.example/sell-house/" % i} for i in range(5)],
                    "related_questions": [{"question": "Can I sell a house with tenants in Knoxville?"}],
                    "related_searches": [{"query": "sell rental house knoxville tn"}]}
    s = FakeSerp()
    r = _build(serp=s, max_autocomplete=2, head_searches=2, max_serp_checks=1)
    kws = {x["keyword"] for x in r["rows"]}
    assert "can i sell a house with tenants in knoxville" in kws
    assert r["cost"]["serpapi_searches"] == s.paid and r["cost"]["serpapi_usd"] == pytest.approx(s.paid * 0.01)


# ---------------------------------------------------------------------- the store and the contract
def test_money_keywords_fall_back_to_the_profile_core_with_no_map(monkeypatch):
    monkeypatch.setenv("INBOUND_PROFILE_JSON", json.dumps(prof()))
    assert fanout.load_map() == []
    assert fanout.money_keywords() == ["we buy houses", "sell my house fast", "cash home buyers"]


def test_save_load_and_money_keywords_from_the_map():
    county = {"we buy houses knoxville": 320, "we buy houses": 880, "sell my house fast knoxville": 260,
              "we buy houses near me": 9000}
    r = _build(client=FakeDFS(county=county))
    fanout.save(r)
    rows = fanout.load_map()
    assert rows and CONTRACT <= set(rows[0])
    assert fanout.money_keywords(3) == ["we buy houses", "we buy houses knoxville", "sell my house fast knoxville"]
    assert history.snapshots("keyword_map")[0]["counts"]["keywords"] == r["counts"]["keywords"]
    lines = fanout.answer_lines(r)
    assert 0 < len(lines) <= 12 and any(ln.startswith("Cost:") for ln in lines)
    md = fanout.markdown(r, "Example Home Buyers")
    assert "| Status | Page | Main keyword |" in md and chr(0x2014) not in md and chr(0x2013) not in md


def test_content_gaps_read_the_saved_questions():
    assert fanout.content_gaps() == []
    history.add_draft("content_gap", "Who buys inherited houses in Knox County?",
                      {"question": "Who buys inherited houses in Knox County?", "engines": ["chatgpt"], "cited": [],
                       "avatar": "inherited"})
    gaps = fanout.content_gaps()
    assert gaps[0]["question"].startswith("Who buys") and gaps[0]["avatar"] == "inherited"


# ---------------------------------------------------------------------- the skill's two commands (logic from src/)
def cli():
    """The seller-content-engine CLI, loaded so its `inbound` imports resolve to src/inbound (already imported)."""
    import importlib.util
    saved = list(sys.path)
    spec = importlib.util.spec_from_file_location(
        "content_engine_skill", ROOT / "skills" / "seller-content-engine" / "scripts" / "content_engine.py")
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path[:] = saved
    return mod


@pytest.fixture
def no_keys(monkeypatch):
    """No vendor key, no Google Ads client, and the network shut (a connection attempt fails the test)."""
    import socket
    for k in ("SERPAPI_KEY", "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD", "INBOUND_OUT"):
        monkeypatch.delenv(k, raising=False)
    from inbound import gads
    monkeypatch.setattr(gads, "CLIENT", NoAds())

    def refuse(self, address):
        raise AssertionError("the skill command tried to reach the network: %r" % (address,))
    monkeypatch.setattr(socket.socket, "connect", refuse)


def test_the_skill_keywords_command_with_no_key_spends_nothing_and_says_no_data(tmp_path, no_keys, capsys):
    ce = cli()
    assert ce.main(["keywords", "--example", "--quote", "--out", str(tmp_path / "q")]) == 0
    said = capsys.readouterr().out
    assert "would cost" in said and "Nothing was searched or spent" in said and not (tmp_path / "q").exists()
    assert ce.main(["keywords", "--example", "--out", str(tmp_path)]) == 0
    said = capsys.readouterr().out
    assert "neither DataForSEO nor SERPAPI_KEY is set" in said and "no real site to read" in said
    csv_text = (tmp_path / "keyword_map.csv").read_text(encoding="utf-8")
    assert csv_text.startswith("keyword,main,page_type") and "no data" in csv_text
    assert ",0," not in csv_text.split("\n", 2)[1], "an unknown volume is never 0"
    data = json.loads((tmp_path / "keyword_map.json").read_text(encoding="utf-8"))
    assert data["cost"]["serpapi_searches"] == 0 and not data["cost"].get("dataforseo_usd")
    assert "neither DataForSEO nor SERPAPI_KEY" in (tmp_path / "keyword_map.md").read_text(encoding="utf-8")
    assert not (tmp_path / "inbound").exists(), "the skill keeps no inbound history"


def test_the_skill_keywords_command_caps_dataforseo_at_max_usd(tmp_path, no_keys, monkeypatch, capsys):
    seen = {}
    fake = FakeDFS(county={"we buy houses knoxville": 320, "we buy houses": 880})

    def client(**kw):
        seen.update(kw)
        return fake
    monkeypatch.setattr(dataforseo, "ready", lambda: True)
    monkeypatch.setattr(dataforseo, "client", client)
    ce = cli()
    assert ce.main(["keywords", "--example", "--no-crawl", "--max-usd", "0.40", "--max-serp-checks", "40",
                    "--out", str(tmp_path)]) == 0
    assert seen == {"max_usd": 0.40} and fake.calls, "the run's DataForSEO limit is the --max-usd given"
    assert len(fake.organic_kw) <= fanout.HEAD_SEARCHES + 25, "checks are capped at 25"
    rows = json.loads((tmp_path / "keyword_map.json").read_text(encoding="utf-8"))["rows"]
    assert any(r["keyword"] == "we buy houses knoxville" and r["volume"] == 320 for r in rows)
    assert "Cost:" in capsys.readouterr().out


def test_the_skill_brief_command_prints_and_writes_the_brief(tmp_path, no_keys, capsys):
    ce = cli()
    assert ce.main(["brief", "--example", "--out", str(tmp_path), "--fact", "We have bought houses here since 2019.",
                    "--fact", "We are the best buyer in town."]) == 0
    said = capsys.readouterr().out
    md = (tmp_path / "brief.md").read_text(encoding="utf-8")
    assert md.startswith("# Business brief:") and md in said
    proof = json.loads((tmp_path / "brief.json").read_text(encoding="utf-8"))["proof"]
    assert any("since 2019" in f["text"] for f in proof) and not any("best" in f["text"].lower() for f in proof)
    assert "Left out:" in said and "no real site to read" in said, "a claim is named as left out, never stated"
    assert not (tmp_path / "inbound").exists()


def test_the_skill_cli_imports_only_modules_the_sync_will_carry():
    import ast
    tree = ast.parse((ROOT / "skills" / "seller-content-engine" / "scripts" / "content_engine.py").read_text(
        encoding="utf-8"))
    used = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "inbound"
            for a in n.names}
    assert {"brief", "fanout", "dataforseo", "serp", "siteaudit"} <= used, "the new commands' imports are visible"
    carried = {"textrules", "compliance", "cutplan", "ytmeta", "pagecheck", "schema_ld", "gsc", "content", "landing",
               "avatars", "copybank", "adsexport", "keywords", "tracking", "videoblog", "brief", "fanout", "dataforseo",
               "serp", "siteaudit", "nap"}
    assert used <= carried, used - carried


def test_no_dash_backspace_or_crlf_in_the_files():
    names = ["src/inbound/fanout.py", "src/inbound/brief.py", "tests/test_inbound_fanout.py",
             "tests/test_inbound_brief.py", "src/agents/workflows/site_brief.py", "src/agents/workflows/keyword_map.py",
             "src/agents/selftest_inbound_keywordmap.py", "docs/inbound/keyword-map.md",
             "skills/seller-content-engine/scripts/content_engine.py", "skills/seller-content-engine/SKILL.md"]
    for n in names:
        path = ROOT / n
        if not path.exists():
            continue
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        assert b"\x08" not in raw and b"\r\n" not in raw, n
        assert chr(0x2014) not in text and chr(0x2013) not in text, n
