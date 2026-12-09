"""The inbound team's portable core: zero network, invented businesses and streets only."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest  # noqa: E402

from inbound import geo, gsc, leadform, nap, pagecheck, pagespeed, rankgrid, roi, schema_ld, siteaudit, textrules  # noqa: E402
from inbound.serp import SearchBudget, SearchError, SerpApi, local_results  # noqa: E402

PROFILE = {
    "business": {"name": "Example Home Buyers LLC", "site": "https://www.example.com", "phone": "(865) 555-0100",
                 "service_area_business": True, "address": {"city": "Knoxville", "state": "TN"}},
    "service_area": {"state": "TN", "counties": ["Knox", "Blount"], "cities": ["Knoxville", "Maryville"]},
}


# ---- text rules ---------------------------------------------------------------------------------
def test_dashes_become_commas_and_hyphens():
    s = "We buy houses %s fast. 4%s6 deals" % (chr(0x2014), chr(0x2013))
    out = textrules.strip_dashes(s)
    assert not textrules.has_dash(out)
    assert "houses, fast" in out and "4-6 deals" in out


def test_common_problems_find_tells_emoji_shouting():
    p = textrules.common_problems("Unleash a seamless sale!! CALL NOW \U0001F3E0")
    assert any("machine-written" in x for x in p)
    assert any("emoji" in x for x in p)
    assert any("shouts" in x for x in p)
    assert textrules.common_problems("We buy houses as-is in Knox County. Want an offer?") == []


def test_caps_acronyms_are_not_shouting():
    assert textrules.shouting("Your HOA and the IRS") == []


# ---- geo ----------------------------------------------------------------------------------------
def test_grid_is_odd_square_with_true_mile_spacing():
    pts = geo.square_grid(35.96, -83.92, 6, 1.0)
    assert len(pts) == 49                                   # 6 rounds up to 7
    center = [p for p in pts if p.north_mi == 0 and p.east_mi == 0][0]
    assert (center.lat, center.lng) == (35.96, -83.92)
    a, b = pts[0], pts[1]
    assert abs(geo.haversine_mi(a.lat, a.lng, b.lat, b.lng) - 1.0) < 0.01


def test_circle_and_polygon_grids():
    circle = geo.circle_grid(35.96, -83.92, 2.0, 1.0)
    assert all((p.north_mi ** 2 + p.east_mi ** 2) ** 0.5 <= 2.0 for p in circle)
    square = [(35.9, -84.0), (36.0, -84.0), (36.0, -83.9), (35.9, -83.9)]
    pts = geo.polygon_grid(square, 1.0)
    assert pts and all(geo.point_in_polygon(p.lat, p.lng, square) for p in pts)


def test_ll_param_and_zoom():
    assert geo.ll_param(35.9, -83.9, 13) == "@35.900000,-83.900000,13z"
    assert geo.zoom_for_spacing(0.5) == 15 and geo.zoom_for_spacing(1.0) == 13


# ---- NAP ----------------------------------------------------------------------------------------
def test_nap_match_order_and_conflicts():
    truth = {"name": "Example Home Buyers LLC", "phone": "(865) 555-0100", "website": "https://example.com", "place_id": "P1"}
    assert nap.match({"place_id": "P1"}, truth)["by"] == "place_id"
    assert nap.match({"place_id": "P9", "name": "Example Home Buyers"}, truth)["is_us"] is False
    t2 = dict(truth, place_id="")
    assert nap.match({"phone": "865.555.0100"}, t2)["by"] == "phone"
    assert nap.match({"website": "http://www.example.com/sell"}, t2)["by"] == "website"
    weak = nap.match({"name": "Example Home Buyers"}, {"name": "Example Home Buyers LLC"})
    assert weak["is_us"] and weak["strength"] == "weak"


def test_nap_addresses_and_consistency():
    assert nap.same_street("100 Example Street Suite 4", "100 example st #4")
    assert not nap.same_street("100 Example St", "102 Example St")
    issues = nap.consistency({"name": "Example Home Buyers", "phone": "865-555-0199"},
                             {"name": "Example Home Buyers LLC", "phone": "865-555-0100"})
    assert len(issues) == 1 and "phone" in issues[0]
    assert nap.e164("(865) 555-0100") == "+18655550100"


# ---- schema -------------------------------------------------------------------------------------
def test_service_area_business_markup_has_no_street_and_checks_clean():
    node = schema_ld.business(PROFILE)
    assert node["@type"] == "LocalBusiness"
    assert "streetAddress" not in node.get("address", {})
    assert any(a["name"] == "Knox County" for a in node["areaServed"])
    html = schema_ld.script_tag(node)
    nodes, errors = schema_ld.extract(html)
    assert not errors and schema_ld.check(nodes, PROFILE) == []


def test_schema_check_flags_ratings_and_wrong_phone():
    bad = {"@type": "LocalBusiness", "name": "X", "telephone": "+1-865-555-0199", "aggregateRating": {"ratingValue": 5}}
    probs = schema_ld.check([bad], PROFILE)
    assert any("aggregateRating" in p for p in probs) and any("phone" in p for p in probs)


def test_faq_and_graph_flattening():
    page = '<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"WebSite"},{"@type":"Organization","name":"X"}]}</script>'
    nodes, _ = schema_ld.extract(page)
    assert schema_ld.types_of(nodes) == ["WebSite", "Organization"]
    assert schema_ld.faq([("Q?", "A.")])["mainEntity"][0]["name"] == "Q?"


# ---- doorway ------------------------------------------------------------------------------------
def test_city_swap_pages_are_doorways_and_real_pages_are_not():
    base = "We buy houses in Knoxville for cash. Our process takes seven days and we close at a local title company. " * 12
    swapped = base.replace("Knoxville", "Maryville")
    v = pagecheck.review({"/knoxville": base, "/maryville": swapped}, ["Knoxville", "Maryville"])
    assert v["verdict"] == "doorway risk" and v["near_duplicates"]
    a = ("Probate in Knox County runs through the Chancery Court clerk and master. Estates here usually take "
         "four to six months. ZIP code 37917 and 37918 see the most inherited houses. ") * 8
    b = ("In Blount County the probate court sits in Maryville. Most estates we see near 37801 and 37804 settle "
         "in five months, and many older ranch houses need roofs. ") * 8
    v2 = pagecheck.review({"/knox": a, "/blount": b}, ["Knoxville", "Maryville", "Knox", "Blount"])
    assert not v2["near_duplicates"]


# ---- site audit ---------------------------------------------------------------------------------
def test_page_checks_find_the_usual_problems():
    html = ('<html><head><title>Hi</title></head><body><h1>A</h1><h1>B</h1><p>Call 865-555-0199</p>'
            '<form></form><img src=x></body></html>')
    r = siteaudit.check_page("https://www.example.com/", 200, html, PROFILE)
    joined = " | ".join(r["issues"])
    for want in ("only 2 characters", "no meta description", "2 H1", "no mobile viewport", "alt text",
                 "not the business phone", "no click-to-call", "consent"):
        assert want in joined, want


def test_page_with_consent_and_schema_is_clean():
    node = schema_ld.script_tag(schema_ld.business(PROFILE))
    html = ('<html lang="en"><head><title>Sell your house fast in Knoxville, TN</title>'
            '<meta name="description" content="%s"><meta name="viewport" content="width=device-width">%s</head>'
            '<body><h1>We buy houses in Knoxville</h1><a href="tel:+18655550100">(865) 555-0100</a>'
            '<form></form><p>By submitting, you agree to receive calls and texts. Reply STOP to opt out.</p>'
            '<img src="a.jpg" alt="A house"></body></html>') % ("x" * 120, node)
    r = siteaudit.check_page("https://www.example.com/", 200, html, PROFILE)
    assert r["issues"] == [] and r["schema_types"] == ["LocalBusiness"]


class _Resp:
    def __init__(self, url, status, text, ctype="text/html"):
        self.url, self.status_code, self.text = url, status, text
        self.headers = {"content-type": ctype}
        self.history = []


class _Site:
    """A three-page site: home links to two location pages that are a city swap of each other."""
    def __init__(self):
        self.headers = {}
        line = "We buy houses in %s for cash. Our process takes seven days and we close at a local title company. "
        self.pages = {
            "https://www.example.com/": '<title>Home of Example</title><a href="/knoxville">K</a><a href="/maryville">M</a><a href="/gone">G</a>',
            "https://www.example.com/knoxville": "<title>Knoxville page title</title><p>%s</p>" % ((line % "Knoxville") * 12),
            "https://www.example.com/maryville": "<title>Maryville page title</title><p>%s</p>" % ((line % "Maryville") * 12),
        }

    def get(self, url, timeout=None, allow_redirects=True):
        if url.endswith("/robots.txt"):
            return _Resp(url, 200, "User-agent: *\nAllow: /\n", "text/plain")
        if url.endswith("/sitemap.xml"):
            return _Resp(url, 404, "")
        if url in self.pages:
            return _Resp(url, 200, self.pages[url])
        return _Resp(url, 404, "<title>Not found</title>")


def test_crawl_finds_doorways_broken_links_and_no_sitemap():
    a = siteaudit.crawl("https://www.example.com", session=_Site(), delay_s=0, profile=PROFILE)
    assert a["crawled"] == 4
    assert a["doorway"]["verdict"] == "doorway risk"
    issues = " | ".join(a["site"]["issues"])
    assert "sitemap" in issues and "error" in issues and "location pages" in issues
    assert siteaudit.summary(a)


class _AstroSite(_Site):
    """Live 2026-12-08: the sitemap is a sitemap index at /sitemap-index.xml, named only in robots.txt."""
    def get(self, url, timeout=None, allow_redirects=True):
        if url.endswith("/robots.txt"):
            return _Resp(url, 200, "User-agent: *\nAllow: /\n\nSitemap: https://www.example.com/sitemap-index.xml\n",
                         "text/plain")
        if url.endswith("/sitemap-index.xml"):
            return _Resp(url, 200, "<sitemapindex><sitemap><loc>https://www.example.com/sitemap-0.xml</loc></sitemap>"
                                   "</sitemapindex>", "application/xml")
        if url.endswith("/sitemap-0.xml"):
            return _Resp(url, 200, "<urlset><url><loc>https://www.example.com/</loc></url><url><loc>"
                                   "https://www.example.com/knoxville</loc></url></urlset>", "application/xml")
        return super().get(url, timeout=timeout, allow_redirects=allow_redirects)


def test_a_sitemap_named_in_robots_txt_counts_and_its_index_is_followed():
    a = siteaudit.crawl("https://www.example.com", session=_AstroSite(), delay_s=0, profile=PROFILE)
    assert a["site"]["sitemap"] == 2 and a["site"]["sitemap_url"].endswith("/sitemap-index.xml")
    assert not any("sitemap" in i for i in a["site"]["issues"])
    pages, where = siteaudit.sitemap_pages(_AstroSite(), "https://www.example.com", "")
    assert where.endswith("/sitemap-index.xml") and len(pages) == 2, "the usual names are tried without robots.txt"
    assert "https://www.example.com/sitemap-0.xml" not in pages, "a child sitemap is never taken for a page"


class _SlashSite(_AstroSite):
    """The sitemap writes /knoxville/ with a slash and www; the home page links /knoxville and /maryville bare, on
    the bare host; the server sends a bare address to its slash form (live 2026-12-08: 53 results for 35 pages)."""
    def get(self, url, timeout=None, allow_redirects=True):
        if url.endswith("/sitemap-0.xml"):
            return _Resp(url, 200, "<urlset><url><loc>https://www.example.com/</loc></url><url><loc>"
                                   "https://www.example.com/knoxville/</loc></url></urlset>", "application/xml")
        u = url.replace("://example.com", "://www.example.com")
        if u.rstrip("/") in self.pages and not u.endswith("/"):
            r = super().get(u.rstrip("/"), timeout=timeout)
            r.url, r.history = u + "/", [object()]
            return r
        r = super().get(u.rstrip("/") if u.rstrip("/") in self.pages else u, timeout=timeout)
        r.url = u
        return r


def test_each_page_is_crawled_once_whatever_the_spelling_of_its_address():
    a = siteaudit.crawl("https://www.example.com", session=_SlashSite(), delay_s=0, profile=PROFILE)
    keys = [siteaudit.url_key(p["url"]) for p in a["pages"]]
    assert len(keys) == len(set(keys)), "one result per page"
    assert {"example.com/knoxville", "example.com/maryville"} <= set(keys)
    assert not a["duplicate_titles"], "a page is never counted as two pages with the same title"


def test_lighthouse_through_dataforseo_stands_in_when_pagespeed_refuses():
    from agents.autopilot import inbound_seo as seo
    got = seo.lab_from_lighthouse("https://www.example.com/", lambda u: {
        "url": u, "performance": 42, "accessibility": 96, "best_practices": 100, "seo": 92})
    assert got["scores"] == {"performance": 42, "accessibility": 96, "best-practices": 100, "seo": 92}
    assert got["source"] and "mobile performance score 42 of 100" in got["verdicts"]
    assert seo.lab_from_lighthouse("https://www.example.com/", lambda u: {"performance": None}) is None
    assert seo.lab_from_lighthouse("https://www.example.com/", None) is None

    def broken(u):
        raise RuntimeError("down")
    assert seo.lab_from_lighthouse("https://www.example.com/", broken) is None


# ---- SerpApi client -----------------------------------------------------------------------------
class _Http:
    def __init__(self, answer, status=200):
        self.answer, self.status, self.calls = answer, status, 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        r = type("R", (), {})()
        r.status_code, r.text = self.status, json.dumps(self.answer)
        r.json = lambda: self.answer
        return r


def test_serp_counts_caches_and_reads_errors(tmp_path):
    spent = []
    http = _Http({"local_results": [{"title": "A", "position": 1}]})
    s = SerpApi("k", cache_dir=tmp_path, on_search=lambda e, u: spent.append((e, u)), session=http)
    a1 = s.maps("we buy houses", 35.9, -83.9)
    a2 = s.maps("we buy houses", 35.9, -83.9)
    assert a1 == a2 and http.calls == 1 and s.cached == 1 and spent == [("google_maps", 0.01)]
    with pytest.raises(SearchBudget):
        SerpApi("k", session=_Http({"error": "Your account has run out of searches."})).google("x")
    with pytest.raises(SearchError):
        SerpApi("k", session=_Http({"error": "Invalid API key."}, 401)).google("x")
    empty = SerpApi("k", session=_Http({"error": "Google hasn't returned any results for this query."})).google("x")
    assert empty["search_information"]["empty"] is True
    with pytest.raises(SearchError):
        SerpApi("").google("x")


def test_a_dropped_serpapi_connection_is_tried_once_more(monkeypatch):
    import requests
    import inbound.serp as serp_mod
    monkeypatch.setattr(serp_mod.time, "sleep", lambda s: None)

    class _Flaky(_Http):
        def get(self, url, params=None, timeout=None):
            if not self.calls:
                self.calls += 1
                raise requests.ConnectionError("Connection reset by peer")
            return super().get(url, params, timeout)
    http = _Flaky({"local_results": [{"title": "A", "position": 1}]})
    assert SerpApi("k", session=http).maps("x", 1, 1)["local_results"] and http.calls == 2

    class _Down(_Http):
        def get(self, url, params=None, timeout=None):
            self.calls += 1
            raise requests.Timeout("read timed out")
    down = _Down({})
    with pytest.raises(SearchError):
        SerpApi("k", session=down).google("x")
    assert down.calls == 2, "tried twice, then a handled search error"


def test_budget_callback_stops_before_paying():
    http = _Http({"local_results": []})

    def refuse(engine, usd):
        raise SearchBudget("cap reached")
    with pytest.raises(SearchBudget):
        SerpApi("k", on_search=refuse, session=http).maps("x", 1, 1)
    assert http.calls == 0


def test_local_results_reads_a_single_place_answer():
    assert local_results({"place_results": {"title": "Only"}})[0]["position"] == 1
    assert local_results({}) == []


# ---- rank grid ----------------------------------------------------------------------------------
class _Maps:
    def __init__(self, stop_after=None):
        self.n, self.stop_after = 0, stop_after

    def maps(self, q, lat, lng, zoom=13, start=0):
        self.n += 1
        if self.stop_after and self.n > self.stop_after:
            raise SearchBudget("cap")
        us = {"title": "Example Home Buyers", "phone": "(865) 555-0100", "place_id": "P1"}
        rival = {"title": "Rival Cash Offers", "place_id": "P2", "rating": 4.9, "reviews": 120}
        rows = [rival, us] if lat > 35.96 else [rival] + [{"title": "Other %d" % i, "place_id": "Z%d" % i} for i in range(4)]
        return {"local_results": [dict(r, position=i + 1) for i, r in enumerate(rows)]}


def test_rank_grid_metrics_and_competitors():
    t = rankgrid.Target("Example Home Buyers LLC", "865-555-0100", "", "P1", "")
    r = rankgrid.scan(_Maps(), "we buy houses", geo.square_grid(35.96, -83.92, 7, 1.0), t)
    m = r["metrics"]
    assert m["points"] == 49 and m["found"] == 21 and m["arp"] == 2.0
    assert m["atrp"] == round((21 * 2 + 28 * 21) / 49, 2)
    assert m["solv"] == round(100 * 21 / 49, 1)
    comps = rankgrid.competitors(r)
    assert comps[0]["name"] == "Rival Cash Offers" and comps[0]["solv"] == 100.0
    assert all(c["name"] != "Example Home Buyers" for c in comps)
    assert rankgrid.compare(None, r)[0].startswith("first scan")
    json.dumps(r)                                          # saveable


def test_rank_grid_budget_stop_reports_unscanned_points():
    t = rankgrid.Target(place_id="P1")
    r = rankgrid.scan(_Maps(stop_after=10), "x", geo.square_grid(35.96, -83.92, 5, 1.0), t)
    assert r["metrics"]["points"] == 10 and r["metrics"]["not_scanned"] == 15 and r["stopped"]


def test_weak_name_match_only_counts_without_strong_keys():
    rows = [{"title": "Example Home Buyers", "position": 1, "phone": "865-555-0177"}]
    assert rankgrid.find_rank(rows, rankgrid.Target("Example Home Buyers", phone="865-555-0100"))[0] is None
    assert rankgrid.find_rank(rows, rankgrid.Target("Example Home Buyers"))[0] == 1


def test_heatmaps_render(tmp_path):
    r = rankgrid.scan(_Maps(), "x", geo.square_grid(35.96, -83.92, 3, 1.0), rankgrid.Target(place_id="P1"))
    assert rankgrid.heatmap_svg(r).startswith("<svg")
    out = rankgrid.heatmap_png(r, str(tmp_path / "g.png"))
    assert out is None or Path(out).exists()


# ---- ROI ----------------------------------------------------------------------------------------
def test_channel_attribution_order():
    nums = {"8655550111": "direct_mail"}
    assert roi.channel_of({"landing_url": "https://x.com/?gclid=1&utm_source=facebook"}, nums)[0] == "google_ads"
    assert roi.channel_of({"utm_source": "facebook", "utm_medium": "paid"})[0] == "meta"
    assert roi.channel_of({"utm_source": "google", "utm_medium": "organic", "utm_campaign": "gbp"})[0] == "gbp"
    assert roi.channel_of({"utm_source": "google", "utm_medium": "organic"})[0] == "seo"
    assert roi.channel_of({"referrer": "https://chatgpt.com/"})[0] == "ai_search"
    assert roi.channel_of({"tracking_number": "865-555-0111"}, nums)[0] == "direct_mail"
    assert roi.channel_of({"heard_about": "saw your sign"})[0] == "signs"
    assert roi.channel_of({})[0] == "unknown"
    # A YouTube description link (ytmeta.utm tags medium "video") is organic; a cpc tag is the paid ad.
    assert roi.channel_of({"utm_source": "youtube", "utm_medium": "video"})[0] == "social"
    assert roi.channel_of({"utm_source": "youtube", "utm_medium": "cpc"})[0] == "youtube"


def test_rollup_costs_and_thin_sample_advice():
    leads = [{"channel": "google_ads", "stage": "Under Contract"}] * 3 + [{"channel": "google_ads", "stage": "lead"}] * 20
    leads += [{"channel": "meta", "stage": "closed", "fee": 10000}]
    r = roi.rollup(leads, {"google_ads": 6000, "meta": 500})
    g = r["channels"]["google_ads"]
    assert g["leads"] == 23 and g["contract"] == 3 and g["cost_per_contract"] == 2000.0
    advice = roi.recommend(r, target_cost_per_contract=3000)
    assert any("room to add budget" in a for a in advice)
    assert any("too few to judge" in a and "1 lead," in a for a in advice)


# ---- lead forms ---------------------------------------------------------------------------------
def test_meta_web_and_google_payloads_normalize():
    meta = {"leadgen_id": "123", "field_data": [{"name": "full_name", "values": ["jane q sample"]},
                                                 {"name": "phone_number", "values": ["+1 865-555-0142"]}]}
    a = leadform.normalize(meta, "meta_lead_ad")
    assert (a["first_name"], a["last_name"], a["phone"], a["external_id"]) == ("Jane", "Q Sample", "8655550142", "123")
    assert leadform.can_text(a)[0] is False
    web = {"name": "Pat Example", "phone": "(865) 555-0199", "gclid": "g", "utm_source": "google",
           "consent": {"given": True, "text": "By submitting, I agree to receive calls and texts."}}
    b = leadform.normalize(web)
    assert b["attribution"]["gclid"] == "g" and leadform.can_text(b)[0] is True
    assert leadform.key(b) == "p:8655550199"
    g = leadform.normalize({"gcl_id": "GCL", "user_column_data": [{"column_id": "FULL_NAME", "string_value": "Lee Demo"}]},
                           "google_lead_form")
    assert g["attribution"]["gclid"] == "GCL" and "no phone and no email" in " ".join(leadform.problems(g))


def test_ticked_box_without_words_is_not_consent_to_text():
    lead = leadform.normalize({"phone": "8655550100", "consent": "yes"})
    ok, why = leadform.can_text(lead)
    assert not ok and "words" in why


# ---- Search Console analyses --------------------------------------------------------------------
def test_gsc_analyses():
    rows = [{"query": "we buy houses knoxville", "clicks": 3, "impressions": 400, "position": 11.2},
            {"query": "sell house fast near me", "clicks": 1, "impressions": 90, "position": 9.0},
            {"query": "example brand", "clicks": 40, "impressions": 60, "position": 1.0}]
    assert [r["query"] for r in gsc.striking_distance(rows)] == ["we buy houses knoxville", "sell house fast near me"]
    assert len(gsc.local_intent(rows, ["Knoxville"])) == 2
    split = gsc.cannibalized([{"query": "q", "page": "/a", "impressions": 60, "position": 9},
                              {"query": "q", "page": "/b", "impressions": 40, "position": 12}])
    assert split and split[0]["query"] == "q"
    mv = gsc.movers(rows, [dict(rows[0], clicks=1), rows[1], rows[2]])
    assert mv["gained"][0]["query"] == "we buy houses knoxville" and not mv["new"]
    assert gsc.movers(rows, rows[:2])["new"][0]["query"] == "example brand"
    assert gsc.totals(rows)["clicks"] == 44
    s, e = gsc.window(28)
    assert s < e


def test_pagespeed_digest():
    j = {"lighthouseResult": {"categories": {"performance": {"score": 0.42}, "seo": {"score": 0.9}},
                              "audits": {"largest-contentful-paint": {"displayValue": "4.1 s"}}},
         "loadingExperience": {"metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 3100},
                                           "CUMULATIVE_LAYOUT_SHIFT_SCORE": {"percentile": 5}}}}
    d = pagespeed.digest("https://www.example.com/", j)
    assert d["scores"]["performance"] == 42 and d["field"]["LCP"]["verdict"] == "needs improvement"
    assert d["field"]["CLS"]["verdict"] == "good"
    assert any("performance score" in v for v in d["verdicts"])


def test_a_one_line_address_is_split():
    """A Meta form asks the address as one short answer; the intake reads street, city, state and ZIP from it."""
    lead = leadform.normalize({"street_address": "123 Example St, Knoxville, TN 37917", "full_name": "Pat Sample",
                               "phone_number": "865-555-0101"}, "meta_lead_ad")
    assert (lead["street"], lead["city"], lead["state"], lead["zip"]) == ("123 Example St", "Knoxville", "TN", "37917")
    assert leadform.split_address("123 Example St, Knoxville TN 37917")["state"] == "TN"
    assert leadform.split_address("no address here") == {}
    kept = leadform.normalize({"street": "9 Sample Rd", "city": "Maryville", "zip": "37801"})
    assert kept["street"] == "9 Sample Rd" and kept["city"] == "Maryville"


def test_an_address_python_cannot_read_is_no_address():
    """Live 2026-12-08: a page's link held a placeholder in brackets ("http://[site:url-brief]/...") and urllib raised
    on it, which ended a paid link sweep; the crawler reads the same links."""
    assert siteaudit.normalize_url("http://[site:url-brief]/x", "https://example.com/") == ""
    assert siteaudit.url_key("http://[site:url-brief]/x") == ""
    assert siteaudit.url_key("/about", "https://www.example.com/") == siteaudit.url_key("https://example.com/about/")
