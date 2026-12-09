"""Scout's page tune-up (src/inbound/onpage.py), the richer crawl page (src/inbound/siteaudit.py), the Search
Console decisions and URL Inspection (src/inbound/gsc.py), and the whole selftest section for round 4. Zero
network: every page is built here and parsed by the real crawler; every business, person, street, domain and
number is invented (phones on 865-555-01xx).

    .venv/Scripts/python.exe -m pytest tests/test_inbound_onpage.py -q -p no:cacheprovider
"""
import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import gsc, onpage, siteaudit  # noqa: E402

SITE = "https://sample-home-buyers.example"
PROFILE = {"business": {"name": "Sample Home Buyers", "site": SITE, "phone": "865-555-0123",
                        "address": {"city": "Knoxville", "state": "TN"}, "service_area_business": True},
           "service_area": {"state": "TN", "counties": ["Knox", "Blount"], "cities": ["Knoxville", "Maryville", "Farragut"],
                            "neighborhoods": ["Fountain City"]}}
KW = "sell my house fast knoxville"
MINE = [SRC / "inbound" / n for n in ("onpage.py", "linkgraph.py", "siteaudit.py", "gsc.py")] + [
    SRC / "agents" / "workflows" / n for n in ("page_tuneup.py", "internal_links.py", "gsc_report.py", "seo_audit.py")] + [
    SRC / "agents" / "autopilot" / n for n in ("inbound_pagechecks.py", "inbound_seo.py")] + [
    SRC / "agents" / "selftest_inbound_pages.py", ROOT / "skills" / "local-seo-engine" / "scripts" / "local_seo.py",
    ROOT / "skills" / "local-seo-engine" / "SKILL.md", ROOT / "docs" / "inbound" / "page-tuneup.md",
    ROOT / "tests" / "test_inbound_linkgraph.py"]


@pytest.fixture(autouse=True)
def _sealed(tmp_path, monkeypatch):
    """No keyword map or history from the real box: the inbound history points at a throwaway folder."""
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path / "inbound"))
    monkeypatch.delenv("INBOUND_PROFILE_JSON", raising=False)


# ---------------------------------------------------------------------- invented pages, parsed by the real crawler
VOCAB = ("porch roof kitchen garage yard deed title closing walkthrough repairs movers paperwork attorney lender payoff "
         "survey inspection appraisal keys utilities furnace windows flooring siding gutters driveway basement attic "
         "carpet plumbing wiring permits estate heirs taxes insurance tenants lease deposit schedule timeline price "
         "contract signature notary escrow neighbors street maple cedar willow brick shingle cabinet hallway").split()


def prose(seed: str, words: int) -> list[str]:
    """Invented sentences, different for every seed, so two pages never read alike."""
    rnd = random.Random(seed)
    out, n = [], 0
    while n < words:
        k = rnd.randint(8, 13)
        out.append(" ".join(rnd.choice(VOCAB) for _ in range(k)).capitalize() + ".")
        n += k
    return out


def paras(sentences: list[str], per: int = 4) -> str:
    return "".join("<p>%s</p>" % " ".join(sentences[i:i + per]) for i in range(0, len(sentences), per))


NAV = ('<nav><a href="/">Home</a> <a href="/sell-my-house-fast">Sell</a> <a href="/about-us">About</a> '
       '<a href="/contact">Contact</a></nav>')
FOOT = '<footer>Sample Home Buyers. Call <a href="tel:+18655550123">865-555-0123</a>. <a href="/privacy-policy">Privacy</a></footer>'
BARE_FOOT = '<footer><a href="/privacy-policy">Privacy</a></footer>'


def html(*, title=None, titles=(), desc=None, h1=(), body="", ld=None, canonical="", robots="", nav=True, foot=True,
         head_extra="") -> str:
    head = ["<title>%s</title>" % t for t in ([title] if title is not None else []) + list(titles)]
    head.append('<meta name="viewport" content="width=device-width">')
    if desc is not None:
        head.append('<meta name="description" content="%s">' % desc)
    if canonical:
        head.append('<link rel="canonical" href="%s">' % canonical)
    if robots:
        head.append('<meta name="robots" content="%s">' % robots)
    for node in (ld if isinstance(ld, list) else [ld] if ld else []):
        head.append('<script type="application/ld+json">%s</script>' % json.dumps(node))
    head.append(head_extra)
    return '<html lang="en"><head>%s</head><body>%s<main>%s%s</main>%s</body></html>' % (
        "".join(head), NAV if nav else "", "".join("<h1>%s</h1>" % x for x in h1), body,
        FOOT if foot else BARE_FOOT)


def page(path, status=200, headers=None, site=SITE, **kw):
    return siteaudit.check_page(site + path, status, html(**kw), PROFILE, headers=headers)


SERVICE_FACTS = ("<p>We buy houses in Fountain City, Farragut and across Knox County, often closing in 14 days, with the "
                 "Register of Deeds recording the deed within 48 hours, and sellers in 37917 and 37918 ask us most.</p>")
SERVICE_BODY = (paras(prose("service", 340)) + SERVICE_FACTS +
                "<p>To sell my house fast in Knoxville a seller calls once, walks the house with us and picks a date "
                "that suits the move.</p>")
GOOD_DESC = "Sell my house fast in Knoxville with a fair cash offer, no repairs, no showings and a closing date you pick."
SERVICE_TITLE = "Sell My House Fast in Knoxville | Sample Home Buyers"


def service(**kw):
    base = dict(title=SERVICE_TITLE, desc=GOOD_DESC, h1=["Sell My House Fast in Knoxville"], body=SERVICE_BODY,
                canonical=SITE + "/sell-my-house-fast")
    base.update(kw)
    return page("/sell-my-house-fast", **base)


HOME_LD = {"@context": "https://schema.org", "@type": "LocalBusiness", "name": "Sample Home Buyers",
           "telephone": "+1-865-555-0123", "url": SITE + "/", "areaServed": [{"@type": "City", "name": "Knoxville"}]}


def home(**kw):
    base = dict(title="We Buy Houses in Knoxville | Sample Home Buyers",
                desc="We buy houses in Knoxville and across Knox County as they are, with a fair cash offer and a date you pick.",
                h1=["We Buy Houses in Knoxville and Knox County"], ld=HOME_LD,
                body=paras(prose("home", 320)) +
                ('<p>What we do, in plain words: we <a href="/sell-my-house-fast">buy houses for cash</a> in town, we '
                 'also <a href="/we-buy-houses-maryville">buy in Maryville</a>, we help heirs who '
                 '<a href="/sell-inherited-house">inherited a house</a> and we explain '
                 '<a href="/blog/how-does-a-cash-offer-work">how an offer is worked out</a> on our blog.</p>'))
    base.update(kw)
    return page("/", **base)


def area(**kw):
    base = dict(title="We Buy Houses in Maryville | Sample Home Buyers",
                desc="We buy houses in Maryville and across Blount County as they are, with a fair cash offer and no repairs.",
                h1=["We Buy Houses in Maryville"],
                body=paras(prose("area", 330)) +
                ("<p>Sellers in Maryville and Blount County close with us in 21 days on average, from 37801 to 37804, "
                 "and the Blount County trustee sends the tax bill to us after closing.</p>"
                 '<p>When the house is in town instead, read how we <a href="/sell-my-house-fast">sell my house fast</a> '
                 'requests and how we <a href="/blog/how-does-a-cash-offer-work">work out a cash offer</a> step by step.</p>'))
    base.update(kw)
    return page("/we-buy-houses-maryville", **base)


def situation(**kw):
    base = dict(title="Sell an Inherited House in Knoxville | Sample Home Buyers",
                desc="Sell an inherited house in Knoxville without repairs or a cleanout, with an offer that works with probate.",
                h1=["Sell an Inherited House in Knoxville"],
                body=paras(prose("situation", 330)) +
                "<p>Heirs in Knox County deal with the probate court and the clerk and master, a case often takes 120 "
                "days, and we have bought in 37919 and 37920 while one was open.</p>")
    base.update(kw)
    return page("/sell-inherited-house", **base)


POST_LD = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": "How Does a Cash Offer Work?"}


def post(**kw):
    body = (paras(prose("post", 960)) +
            "<h2>What goes into a cash offer?</h2>" + paras(prose("post-a", 40)) +
            "<h2>How fast can you close?</h2>" + paras(prose("post-b", 40)) +
            "<h2>Next steps</h2>" +
            '<p>When you are ready, see how we <a href="/sell-my-house-fast">buy houses for cash</a> in Knoxville or '
            'how we <a href="/we-buy-houses-maryville">buy in Maryville</a> as they are.</p>')
    base = dict(title="How Does a Cash Offer Work? | Sample Home Buyers",
                desc="How does a cash offer work? We walk through the three numbers behind every offer we make in Knox County.",
                h1=["How Does a Cash Offer Work?"], ld=POST_LD, body=body)
    base.update(kw)
    return page("/blog/how-does-a-cash-offer-work", **base)


def about():
    return page("/about-us", title="About Sample Home Buyers", desc="Who we are.", h1=["About Us"],
                body=paras(prose("about", 120)))


def contact():
    return page("/contact", title="Contact Sample Home Buyers", desc="Call or write.", h1=["Contact Us"],
                body=paras(prose("contact", 60)))


def siblings():
    return [home(), service(), area(), situation(), post(), about(), contact()]


def ids(pg, *, keyword=KW, sibs=None, **kw):
    return [f["id"] for f in onpage.check(pg, PROFILE, keyword=keyword, siblings=siblings() if sibs is None else sibs, **kw)]


# ---------------------------------------------------------------------- source hygiene
def test_no_dash_backspace_or_cr_in_my_files():
    for f in MINE + [Path(__file__)]:
        raw = f.read_bytes()
        text = raw.decode("utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text and chr(0x2026) not in text, f.name
        assert chr(8) not in text, "a backspace byte in %s (the heredoc trap)" % f.name
        assert b"\r" not in raw, "%s has CR line endings" % f.name


def test_the_portable_modules_import_only_portable_things():
    import ast
    allowed = {"__future__", "re", "heapq", "collections", "urllib", "json", "os", "datetime", "time", "html", "requests",
               "hashlib"}
    for name in ("onpage.py", "linkgraph.py", "siteaudit.py", "gsc.py"):
        tree = ast.parse((SRC / "inbound" / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    assert a.name.split(".")[0] in allowed, (name, a.name)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                assert (node.module or "").split(".")[0] in allowed, (name, node.module)


# ---------------------------------------------------------------------- the page's type
def test_every_type_is_found_with_its_evidence():
    cases = [(home(), "home"), (service(), "service"), (area(), "area"), (situation(), "situation"), (post(), "post"),
             (about(), "about"), (contact(), "contact"),
             (page("/privacy-policy", title="Privacy", h1=["Privacy"], body="<p>Plain words about privacy here.</p>"), "other"),
             (page("/selling-guide", title="Guide", h1=["How long does a cash sale take?"], body="<p>An answer in words.</p>"),
              "post"),
             (page("/sell-my-house-fast-knoxville", title="Fast", h1=["Fast"], body="<p>Copy for the page.</p>"), "service"),
             (page("/random-page", title="Hello", h1=["Hello there"], body="<p>Nothing to see here.</p>"), "other")]
    for pg, want in cases:
        c = onpage.classify(pg, PROFILE)
        assert c["type"] == want, (pg["url"], c)
        assert 0 < c["confidence"] <= 1 and c["evidence"]
    assert onpage.classify(home(), PROFILE)["confidence"] == 1.0
    assert "BlogPosting" in onpage.classify(post(), PROFILE)["evidence"]
    assert "Maryville" in onpage.classify(area(), PROFILE)["evidence"]
    assert onpage.classify(page("/random-page", title="Hello", h1=["Hello"]), PROFILE)["confidence"] < 0.5


def test_a_seller_headline_is_no_article_question():
    """Live 2026-12-08: "How It Works" and a seller page's "Can't Afford the Repairs? Don't Bother." read as articles,
    and a back-taxes page read as a town page because its title named the county."""
    assert onpage.asks("How long does a cash sale take?") and onpage.asks("What is probate?")
    assert onpage.asks("How much is my house worth") and onpage.asks("Is it a good time to sell?")
    assert not onpage.asks("How It Works") and not onpage.asks("Can't Afford the Repairs? Don't Bother.")
    assert not onpage.asks("Done Being a Landlord?") and not onpage.asks("")
    body = "<p>Plain words for the page.</p>"
    how = page("/how-it-works", title="How It Works | Sample Home Buyers", h1=["How It Works"], body=body)
    asis = page("/sell-house-as-is", title="Sell Your House As-Is in Knoxville | Sample Home Buyers",
                h1=["Can't Afford the Repairs? Don't Bother."], body=body)
    taxes = page("/behind-on-taxes", title="Behind on Property Taxes in Knox County? | Sample Home Buyers",
                 h1=["The County Won't Wait."], body=body)
    assert onpage.classify(how, PROFILE)["type"] == "service"
    assert onpage.classify(asis, PROFILE)["type"] == "service"
    assert onpage.classify(taxes, PROFILE)["type"] == "situation"


def test_the_close_form_match():
    assert onpage.holds("Sell My House Fast in Knoxville", KW)
    assert onpage.holds("We buy houses in Maryville, TN", "we buy house maryville tn")
    assert onpage.holds("houses we buy", "house") and not onpage.holds("Fair offers today", KW)
    assert onpage.count("sell my house fast in knoxville. sell my house fast in knoxville.", KW) == 2
    assert onpage.find("Fair offers | Sell my house fast Knoxville", KW)[0] == 14


# ---------------------------------------------------------------------- the main keyword
def test_the_main_keyword_and_where_it_came_from():
    svc = service()
    rows = [{"keyword": "cash for houses knoxville", "target_url": "/sell-my-house-fast", "main": True, "priority": 3},
            {"keyword": "we buy houses", "target_url": "/", "main": True, "priority": 9}]
    assert onpage.main_keyword(svc, rows, profile=PROFILE) == ("cash for houses knoxville", "the keyword map")
    gsc_rows = [{"query": "cash home buyers near me", "page": svc["url"], "clicks": 30, "impressions": 900},
                {"query": "sample home buyers", "page": svc["url"], "clicks": 20, "impressions": 100},
                {"query": "sell my house fast knoxville", "page": svc["url"], "clicks": 4, "impressions": 200},
                {"query": "sell house knoxville", "page": SITE + "/", "clicks": 9, "impressions": 300}]
    kw, src = onpage.main_keyword(svc, [], gsc_rows, profile=PROFILE)
    assert kw == "sell my house fast knoxville" and "Search Console" in src and "clicks (4)" in src
    kw, src = onpage.main_keyword(svc, [], None, profile=PROFILE)
    assert kw == "Sell My House Fast in Knoxville" and "H1" in src
    no_h1 = service(h1=[])
    kw, src = onpage.main_keyword(no_h1, [], None, profile=PROFILE)
    assert kw == "Sell My House Fast in Knoxville" and "title" in src
    a = onpage.audit(svc, PROFILE, keyword="Sell My House Fast Knoxville", keyword_map=rows)
    assert a["keyword_source"] == "the ask" and a["type"] == "service"


# ---------------------------------------------------------------------- good pages are quiet
def test_good_pages_raise_nothing():
    sibs = siblings()
    assert onpage.check(service(), PROFILE, keyword=KW, siblings=sibs) == []
    assert onpage.check(home(), PROFILE, keyword="we buy houses knoxville", siblings=sibs) == []
    assert onpage.check(area(), PROFILE, keyword="we buy houses maryville", siblings=sibs) == []
    assert onpage.check(situation(), PROFILE, keyword="sell inherited house knoxville", siblings=sibs) == []
    assert onpage.check(post(), PROFILE, keyword="how does a cash offer work", siblings=sibs) == []


def test_a_clean_inspection_adds_nothing_and_an_error_is_not_checked():
    clean = {"url": SITE + "/sell-my-house-fast", "verdict": "PASS", "coverage": "Submitted and indexed", "robots": "ALLOWED",
             "page_fetch": "SUCCESSFUL", "google_canonical": SITE + "/sell-my-house-fast",
             "user_canonical": SITE + "/sell-my-house-fast", "rich_results": {"verdict": "PASS"}}
    assert ids(service(), inspection=clean) == []
    ev = onpage.evaluate(service(), PROFILE, keyword=KW, siblings=siblings(),
                         inspection={"url": "x", "error": "URL Inspection answered HTTP 403: denied"})
    assert ev["findings"] == [] and any("index status" in x for x in ev["not_checked"])


# ---------------------------------------------------------------------- each rule fires on a bad page
@pytest.mark.parametrize("rule, pg", [
    ("title_missing", lambda: service(title=None)),
    ("title_count", lambda: service(titles=["Another Title Here"])),
    ("title_long", lambda: service(title="Sell My House Fast in Knoxville | Fair Cash Offers, Any Condition | Sample Home Buyers")),
    ("title_keyword", lambda: service(title="Fair Cash Offers for Any House | Sample Home Buyers")),
    ("title_keyword_late", lambda: service(title="Fair Offers From Local People | Sell My House Fast Knoxville")),
    ("description_missing", lambda: service(desc=None)),
    ("description_short", lambda: service(desc="Sell my house fast in Knoxville.")),
    ("description_long", lambda: service(desc=GOOD_DESC + " We have bought houses in every part of the county for years, "
                                         "and we explain every number.")),
    ("description_keyword", lambda: service(desc="A fair cash offer with no repairs, no showings and a closing date you "
                                            "pick, from a local company.")),
    ("description_keyword_repeated", lambda: service(desc="Sell my house fast in Knoxville? To sell my house fast in "
                                                     "Knoxville, get a fair cash offer and pick the date.")),
    ("h1_missing", lambda: service(h1=[])),
    ("h1_count", lambda: service(h1=["Sell My House Fast in Knoxville", "Our Promise to You"])),
    ("h1_keyword", lambda: service(h1=["Fair Cash Offers"])),
    ("noindex", lambda: service(robots="noindex, follow")),
    ("canonical_elsewhere", lambda: service(canonical=SITE + "/some-other-page")),
    ("click_to_call", lambda: service(foot=False, body=SERVICE_BODY + "<p>Call us any day of the week at 865-555-0123 "
                                      "to talk it over.</p>")),
    ("no_contact", lambda: service(nav=False, foot=False)),
    ("phone_mismatch", lambda: service(foot=False, body=SERVICE_BODY + "<p>Call our team today on 865-555-0199 for a "
                                       "quick offer.</p>")),
    ("phone_other", lambda: service(body=SERVICE_BODY + "<p>Text our office line, 865-555-0145, any time at all.</p>")),
    ("schema_parse", lambda: service(head_extra='<script type="application/ld+json">{not json at all</script>')),
    ("schema_rating", lambda: service(ld={"@context": "https://schema.org", "@type": "Service", "name": "Cash offer",
                                          "aggregateRating": {"ratingValue": 5, "reviewCount": 40}})),
    ("schema_faq_hidden", lambda: service(ld={"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": "Do you pay closing costs for every seller?",
         "acceptedAnswer": {"@type": "Answer", "text": "Yes, on every house we buy."}}]})),
    ("image_alt", lambda: service(body=SERVICE_BODY + '<img src="/front.jpg">')),
    ("near_me_repeated", lambda: service(body=SERVICE_BODY + "<p>People search cash home buyers near me, and cash home "
                                         "buyers near me again, when they want help.</p>")),
    ("local_substance", lambda: service(body=paras(prose("thin-facts", 340)))),
    ("thin_money", lambda: service(body=paras(prose("short", 120)) + SERVICE_FACTS)),
])
def test_each_rule_fires_on_a_bad_page(rule, pg):
    assert rule in ids(pg()), (rule, ids(pg()))


def test_the_noindex_header_counts_too():
    pg = service()
    pg2 = siteaudit.check_page(pg["url"], 200, html(title=SERVICE_TITLE, desc=GOOD_DESC, h1=["Sell My House Fast in Knoxville"],
                                                     body=SERVICE_BODY), PROFILE, headers={"X-Robots-Tag": "noindex"})
    found = onpage.check(pg2, PROFILE, keyword=KW, siblings=siblings())
    assert found[0]["id"] == "noindex" and "X-Robots-Tag" in found[0]["current"]


def test_a_page_that_does_not_load_says_only_that():
    pg = page("/sell-my-house-fast", status=404, title="Not found", h1=["Not found"], body="<p>Gone from here.</p>")
    assert ids(pg) == ["page_status"]


def test_links_in_and_the_link_caps():
    assert "links_in" in ids(service(), sibs=[about(), contact()])
    many = [page("/blog/note-%d" % i, title="Note %d" % i, h1=["Note %d" % i],
                 body='<p>Some words about selling a house and then <a href="/sell-my-house-fast">a link to it</a> here.</p>')
            for i in range(16)]
    assert "links_in_many" in ids(service(), sibs=many)
    links = "".join('<a href="/page-%d">page %d</a> ' % (i, i) for i in range(9))
    assert "links_out_many" in ids(service(body=SERVICE_BODY + "<p>See these: %s and more.</p>" % links))
    assert onpage.links_in(service(), None) is None


def test_the_another_city_test_and_the_rival_floor():
    copy = area()["body_text"].replace("Maryville", "Knoxville").replace("Blount County", "Knox County")
    swapped = service(body="<p>%s</p>" % copy)
    found = onpage.check(swapped, PROFILE, keyword=KW, siblings=siblings())
    hit = [f for f in found if f["id"] == "reads_elsewhere"]
    assert hit and hit[0]["severity"] == "fix first" and "we-buy-houses-maryville" in hit[0]["current"]
    rival = page("/we-buy-houses", site="https://rival-cash-offers.example", title="Rival", h1=["We buy houses"],
                 body=paras(prose("rival", 700)))
    mid = service(body=paras(prose("mid", 400)) + SERVICE_FACTS)
    found = onpage.check(mid, PROFILE, keyword=KW, siblings=siblings(), rival_pages=[rival])
    thin = [f for f in found if f["id"] == "thin_money"]
    assert thin and "rival" in thin[0]["what"]
    ev = onpage.evaluate(service(), PROFILE, keyword=KW, siblings=[home(), about()])
    assert any("another-city" in x for x in ev["not_checked"])


def test_keyword_rules():
    assert "keyword_near_me" in ids(service(), keyword="cash home buyers near me")
    stuffed = service(body=paras(prose("stuff", 120)) + SERVICE_FACTS + "<p>%s</p>" % (
        "Sell my house fast in Knoxville. " * 6))
    assert "keyword_stuffing" in ids(stuffed)
    assert "keyword_stuffing" not in ids(service())


def test_home_page_markup_rules():
    assert "schema_business" in ids(home(ld=None), keyword="we buy houses knoxville")
    bad_phone = dict(HOME_LD, telephone="+1-865-555-0177")
    assert "schema_phone" in ids(home(ld=bad_phone), keyword="we buy houses knoxville")
    relative = dict(HOME_LD, url="/")
    assert "schema_problem" in ids(home(ld=relative), keyword="we buy houses knoxville")
    rated = dict(HOME_LD, aggregateRating={"ratingValue": 5})
    found = ids(home(ld=rated), keyword="we buy houses knoxville")
    assert "schema_rating" in found and "schema_problem" not in found


def test_post_rules():
    sibs = siblings()
    kw = "how does a cash offer work"
    no_h2 = post(body=paras(prose("post", 960)) + '<p>See how we <a href="/sell-my-house-fast">buy houses for cash</a> or '
                 '<a href="/we-buy-houses-maryville">buy in Maryville</a> today.</p>')
    assert "post_no_h2" in ids(no_h2, keyword=kw, sibs=sibs)
    flat = post(body=paras(prose("post", 960)) + "<h2>Our process</h2><h2>Our numbers</h2><h2>Your choice</h2>" +
                '<p>See how we <a href="/sell-my-house-fast">buy houses for cash</a> or '
                '<a href="/we-buy-houses-maryville">buy in Maryville</a> today.</p>')
    assert "post_h2_questions" in ids(flat, keyword=kw, sibs=sibs)
    one_link = post(body=paras(prose("post", 960)) + "<h2>What is it?</h2><h2>How does it go?</h2>"
                    '<p>See how we <a href="/sell-my-house-fast">buy houses for cash</a> in Knoxville this month.</p>')
    found = onpage.check(one_link, PROFILE, keyword=kw, siblings=sibs)
    hit = [f for f in found if f["id"] == "post_links_out"]
    assert hit and "for example" in hit[0]["suggestion"]
    compare = page("/blog/cash-offer-or-list-with-an-agent", title="Cash Offer or List With an Agent? | Sample Home Buyers",
                   desc="Cash offer or list with an agent? The trade offs a seller in Knox County weighs, side by side.",
                   h1=["Cash Offer or List With an Agent?"], ld=POST_LD,
                   body=paras(prose("compare", 960)) + "<h2>Which is faster?</h2><h2>Which nets more?</h2>"
                   '<p>See how we <a href="/sell-my-house-fast">buy houses for cash</a> or '
                   '<a href="/we-buy-houses-maryville">buy in Maryville</a> today.</p>')
    assert "post_table" in ids(compare, keyword="cash offer or list with an agent", sibs=sibs)
    tabled = page("/blog/cash-offer-or-list-with-an-agent", title="Cash Offer or List With an Agent? | Sample Home Buyers",
                  desc="Cash offer or list with an agent? The trade offs a seller in Knox County weighs, side by side.",
                  h1=["Cash Offer or List With an Agent?"], ld=POST_LD,
                  body=paras(prose("compare", 960)) + "<h2>Which is faster?</h2><table><tr><td>a</td></tr></table>"
                  '<p>See how we <a href="/sell-my-house-fast">buy houses for cash</a> or '
                  '<a href="/we-buy-houses-maryville">buy in Maryville</a> today.</p>')
    assert "post_table" not in ids(tabled, keyword="cash offer or list with an agent", sibs=sibs)
    short = post(body=paras(prose("post", 300)) + "<h2>What is it?</h2><h2>How does it go?</h2>"
                 '<p>See how we <a href="/sell-my-house-fast">buy houses for cash</a> or '
                 '<a href="/we-buy-houses-maryville">buy in Maryville</a> today.</p>')
    assert "thin_post" in ids(short, keyword=kw, sibs=sibs)


def test_inspection_rules():
    url = SITE + "/sell-my-house-fast"
    bad = {"url": url, "verdict": "FAIL", "coverage": "Crawled - currently not indexed", "robots": "DISALLOWED",
           "page_fetch": "SOFT_404", "google_canonical": SITE + "/", "user_canonical": url,
           "rich_results": {"verdict": "FAIL", "issues": ["Missing field name"]}}
    found = ids(service(), inspection=bad)
    for rule in ("google_blocked", "not_indexed", "google_canonical", "google_fetch", "rich_results"):
        assert rule in found, rule
    first = onpage.check(service(), PROFILE, keyword=KW, siblings=siblings(), inspection=bad)[0]
    assert first["severity"] == "fix first"


def test_findings_are_ordered_and_complete():
    found = onpage.check(service(title=None, desc=None, h1=[]), PROFILE, keyword=KW, siblings=siblings())
    order = [onpage.SEVERITY.index(f["severity"]) for f in found]
    assert order == sorted(order)
    for f in found:
        assert set(f) == {"id", "severity", "what", "current", "suggestion", "done_when"} and all(f.values())
    assert "could not" not in json.dumps(found)
    rows = onpage.rows(found, SITE + "/sell-my-house-fast")
    assert [r["order"] for r in rows] == list(range(1, len(found) + 1)) and set(rows[0]) == set(onpage.ROW_FIELDS)
    rep = onpage.report(service(), found, ptype="service", evidence="its address names the service", keyword=KW,
                        source="the ask", not_checked=["one thing"])
    assert rep.startswith("# Page tune-up:") and "## Fix first" in rep and "## Not checked" in rep
    assert chr(0x2014) not in rep and chr(0x2013) not in rep


def test_keyword_checks_skip_pages_that_do_not_rank():
    assert ids(about(), keyword="sell my house fast knoxville") == []


# ---------------------------------------------------------------------- the mechanical rewrites
def test_a_mechanical_title_keeps_the_keyword_in_the_first_half_and_fits_60():
    for title in ("Fair Cash Offers, Any Condition, Fast Closings | Sample Home Buyers",
                  "Sample Home Buyers | We Pay Cash | Sell My House Fast in Knoxville Today and Every Day",
                  "Home"):
        out = onpage.mechanical_title(title, KW, brand_name="Sample Home Buyers", profile=PROFILE)
        assert out and len(out) <= onpage.TITLE_MAX, (title, out)
        m = onpage.find(out, KW)
        assert m is not None and m[0] / len(out) <= onpage.TITLE_HALF, (title, out)
        assert not out.endswith(("|", ",", "-", ":"))
    out = onpage.mechanical_title("Fair Cash Offers | Sample Home Buyers", KW, brand_name="Sample Home Buyers",
                                  profile=PROFILE)
    assert out == "Sell my house fast Knoxville | Sample Home Buyers"
    assert onpage.mechanical_title("x", " ".join(["word%d" % i for i in range(14)]), brand_name="Sample") == ""


def test_a_mechanical_description_comes_only_from_the_page():
    pg = service()
    d = onpage.mechanical_description("Sell my house fast in Knoxville.", KW, pg)
    assert onpage.DESC_MIN <= len(d) <= onpage.DESC_MAX and onpage.holds(d, KW)
    pool = {s for p in pg["paragraphs"] for s in onpage._sentences(p)} | {"Sell my house fast in Knoxville."}
    assert d.startswith("Sell my house fast in Knoxville.") and all(s in pool for s in onpage._sentences(d))
    assert onpage.mechanical_description("", KW, {"paragraphs": []}) == ""


# ---------------------------------------------------------------------- the richer crawl page (contract 5)
def test_the_richer_page_keeps_every_old_key_and_adds_the_new_ones():
    pg = service(ld={"@context": "https://schema.org", "@type": "Service", "name": "Cash offer", "telephone": "865-555-0123"})
    for k in ("url", "status", "title", "description", "h1", "words", "canonical", "noindex", "forms", "tel_links",
              "other_phones", "schema_types", "issues", "links", "text"):
        assert k in pg, k
    for k in ("title_tag", "title_count", "h1_all", "h2", "h3", "paragraphs", "paragraph_links", "tables", "internal",
              "body_words", "body_text", "phones", "images", "images_no_alt", "mailto", "schema_errors", "x_robots",
              "noindex_header", "schema_phones", "schema_rating", "faq_hidden", "jsonld"):
        assert k in pg, k
    assert pg["title_count"] == 1 and pg["h1_all"] == ["Sell My House Fast in Knoxville"]
    assert "Privacy" not in pg["body_text"] and "Home" not in " ".join(pg["paragraphs"])
    assert pg["schema_phones"] == ["8655550123"] and pg["jsonld"][0]["@type"] == "Service"
    assert len(pg["paragraphs"]) == len(pg["paragraph_links"]) and pg["phones"] == ["8655550123"]


def test_menu_and_copy_links_are_told_apart():
    pg = area()
    by = {siteaudit.url_key(ln["href"]): ln for ln in pg["internal"]}
    svc = by[siteaudit.url_key(SITE + "/sell-my-house-fast")]
    assert svc["chrome"] is False and svc["text"] == "sell my house fast"
    assert by[siteaudit.url_key(SITE + "/about-us")]["chrome"] is True
    assert any(SITE + "/sell-my-house-fast" in links for links in pg["paragraph_links"])
    inner = siteaudit.check_page(SITE + "/x", 200, "<html><body><main><header><h1>Inside</h1></header><p>One two three "
                                 "four.</p></main><header><a href='/y'>Outside</a></header></body></html>", PROFILE)
    assert inner["h1_all"] == ["Inside"] and inner["internal"][0]["chrome"] is True


def test_addresses_compare_as_one_page():
    assert siteaudit.url_key("http://www.sample-home-buyers.example/Sell/") == siteaudit.url_key(SITE + "/sell")
    assert siteaudit.url_key(SITE + "/index.html") == siteaudit.url_key(SITE + "/")
    assert siteaudit.url_key(SITE + "/a?utm_source=x&b=2") == siteaudit.url_key(SITE + "/a?b=2")
    assert siteaudit.normalize_url("/a?utm_medium=y#top", SITE) == SITE + "/a"
    assert siteaudit.normalize_url("mailto:hi@example.com") == "" and siteaudit.normalize_url("tel:8655550123") == ""


def test_template_links_are_marked():
    pages = [service(), area(), situation(), post(), home()]
    tmpl = siteaudit.mark_templates(pages)
    assert siteaudit.url_key(SITE + "/about-us") in tmpl
    svc_links = [ln for ln in area()["internal"] if "sell-my-house-fast" in ln["href"]]
    marked = [ln for p in pages if p["url"].endswith("maryville") for ln in p["internal"] if "sell-my-house-fast" in ln["href"]]
    assert svc_links and marked and marked[0]["template"] is False
    nav_marked = [ln for p in pages for ln in p["internal"] if ln["href"].endswith("/about-us")]
    assert nav_marked and all(ln["template"] for ln in nav_marked)
    assert siteaudit.mark_templates(pages[:2]) == set()


class Resp:
    def __init__(self, status=200, text="", ctype="text/html", url="", history=()):
        self.status_code, self.text, self.url, self.history = status, text, url, list(history)
        self.headers = {"content-type": ctype}

    def json(self):
        return json.loads(self.text or "null")


class Session:
    def __init__(self, robots="User-agent: *\nAllow: /\n", redirect=False, down=False):
        self.headers, self.robots, self.redirect, self.down, self.calls = {}, robots, redirect, down, []

    def get(self, url, timeout=None, allow_redirects=True, **kw):
        self.calls.append(url)
        if url.endswith("/robots.txt"):
            return Resp(200, self.robots, "text/plain", url)
        if self.down:
            raise OSError("connection refused")
        final = url.replace("/old-page", "/sell-my-house-fast") if self.redirect else url
        return Resp(200, html(title=SERVICE_TITLE, desc=GOOD_DESC, h1=["Sell"], body=SERVICE_BODY), "text/html", final,
                    history=[object()] if final != url else ())


def test_fetch_page_obeys_robots_and_says_what_happened():
    blocked = siteaudit.fetch_page(SITE + "/sell-my-house-fast", session=Session(robots="User-agent: *\nDisallow: /\n"))
    assert blocked["blocked"] and blocked["status"] == 0 and "robots.txt" in blocked["issues"][0]
    down = siteaudit.fetch_page(SITE + "/sell-my-house-fast", session=Session(down=True))
    assert down["status"] == 0 and "unreachable" in down["issues"][0]
    moved = siteaudit.fetch_page(SITE + "/old-page", session=Session(redirect=True), profile=PROFILE)
    assert moved["url"].endswith("/sell-my-house-fast") and moved["redirected_from"].endswith("/old-page")
    assert moved["text"] and moved["links"] and moved["title_tag"] == SERVICE_TITLE


# ---------------------------------------------------------------------- Search Console: split searches as decisions
def rows_for(q, *pages):
    return [{"query": q, "page": u, "impressions": i, "clicks": c, "position": p} for u, i, c, p in pages]


def test_the_impression_floors():
    few = rows_for("we buy houses", (SITE + "/sell-my-house-fast", 10, 1, 12.0), (SITE + "/blog/moving-tips", 2, 0, 20.0))
    assert gsc.cannibal_decisions(few, profile=PROFILE) == []
    thin = rows_for("we buy houses", (SITE + "/sell-my-house-fast", 8, 1, 12.0), (SITE + "/blog/moving-tips", 6, 0, 20.0))
    assert gsc.cannibal_decisions(thin, profile=PROFILE) == []
    enough = rows_for("we buy houses", (SITE + "/sell-my-house-fast", 9, 1, 12.0), (SITE + "/blog/moving-tips", 6, 0, 20.0))
    assert len(gsc.cannibal_decisions(enough, profile=PROFILE)) == 1


def test_a_sure_pick_says_what_to_do():
    d = gsc.cannibal_decisions(rows_for("we buy houses", (SITE + "/sell-my-house-fast", 60, 4, 12.0),
                                        (SITE + "/blog/moving-tips", 40, 1, 15.0)), profile=PROFILE)[0]
    assert d["decision"] == "pick one and link" and d["confidence"] >= gsc.SURE and d["sure"]
    assert d["owner"].endswith("/sell-my-house-fast") and "/blog/moving-tips" in d["fix"] and "'we buy houses'" in d["fix"]
    assert not d["splitting"] and d["same_intent"] < gsc.SPLIT


def test_an_unsure_decision_goes_to_a_person():
    d = gsc.cannibal_decisions(rows_for("cash home buyers knoxville", (SITE + "/", 50, 3, 9.0),
                                        (SITE + "/we-buy-houses-maryville", 30, 1, 11.0)), profile=PROFILE)[0]
    assert d["decision"] == "make them different" and d["confidence"] < gsc.SURE and not d["sure"] and d["fix"] == ""
    assert gsc.decision_rows([d])[0]["who decides"] == "a person decides"
    assert d["intent"] == "local" and not d["splitting"]


def test_the_split_line_at_060():
    d = gsc.cannibal_decisions(rows_for("sell my house fast", (SITE + "/sell-my-house-fast", 50, 3, 9.0),
                                        (SITE + "/cash-offer", 40, 2, 10.0)), profile=PROFILE)[0]
    assert d["same_intent"] == 0.6 and d["splitting"] and not d["sure"]


def test_leave_and_brand():
    d = gsc.cannibal_decisions(rows_for("we buy houses", (SITE + "/", 50, 3, 3.0), (SITE + "/sell-my-house-fast", 40, 2, 4.5)),
                               profile=PROFILE)[0]
    assert d["decision"] == "leave" and d["sure"] and "page one" in d["fix"]
    b = gsc.cannibal_decisions(rows_for("sample home buyers reviews", (SITE + "/", 50, 3, 8.0), (SITE + "/about-us", 40, 2, 9.0)),
                               profile=PROFILE)[0]
    assert b["intent"] == "brand" and b["decision"] == "leave"


def test_a_merge_is_sure_only_at_080():
    unsure = gsc.cannibal_decisions(rows_for("sell my house fast", (SITE + "/sell-my-house-fast", 50, 3, 9.0),
                                             (SITE + "/sell-my-house-fast-today", 40, 2, 10.0)), profile=PROFILE)[0]
    assert unsure["decision"] == "merge" and gsc.SURE <= 0.8 and unsure["confidence"] < gsc.MERGE_SURE and not unsure["sure"]
    pages = [{"url": SITE + "/sell-my-house-fast", "title": "Sell My House Fast | Sample", "h1": ["Sell My House Fast"],
              "jsonld": [{"@type": "Service"}]},
             {"url": SITE + "/sell-your-house-quick", "title": "Sell My House Fast | Sample", "h1": ["Sell My House Fast"],
              "jsonld": [{"@type": "Service"}]}]
    sure = gsc.cannibal_decisions(rows_for("sell my house fast", (SITE + "/sell-my-house-fast", 50, 3, 9.0),
                                           (SITE + "/sell-your-house-quick", 40, 2, 10.0)), pages, profile=PROFILE)[0]
    assert sure["decision"] == "merge" and sure["confidence"] >= gsc.MERGE_SURE and sure["sure"]
    assert sure["owner"].endswith("/sell-my-house-fast") and "redirect" in sure["fix"]


def test_decisions_are_sorted_by_impressions():
    rows = (rows_for("we buy houses", (SITE + "/sell-my-house-fast", 60, 4, 12.0), (SITE + "/blog/moving-tips", 40, 1, 15.0))
            + rows_for("cash home buyers knoxville", (SITE + "/", 150, 3, 9.0), (SITE + "/we-buy-houses-maryville", 90, 1, 11.0)))
    ds = gsc.cannibal_decisions(rows, profile=PROFILE)
    assert [d["query"] for d in ds] == ["cash home buyers knoxville", "we buy houses"]
    assert set(gsc.decision_rows(ds)[0]) == set(gsc.DECISION_FIELDS)


def test_a_search_console_export_reads_and_says_what_it_lacks():
    raw = [{"Top queries": "we buy houses", "Landing Page": SITE + "/", "Clicks": "1,204", "Impressions": "9,000",
            "CTR": "13.4%", "Position": "4.2"}]
    rows, problems = gsc.normalize_rows(raw)
    assert rows == [{"query": "we buy houses", "page": SITE + "/", "clicks": 1204.0, "impressions": 9000.0, "ctr": 13.4,
                     "position": 4.2}] and problems == []
    rows, problems = gsc.normalize_rows([{"Top queries": "we buy houses", "Clicks": "3", "Impressions": "40"}])
    assert rows and any("page column" in p for p in problems)


# ---------------------------------------------------------------------- URL Inspection
class Google:
    def __init__(self, resp=None, boom=None):
        self.resp, self.boom, self.calls = resp, boom, []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        if self.boom:
            raise self.boom
        return self.resp


def test_inspect_turns_an_http_error_into_a_row():
    res = gsc.inspect(Google(Resp(403, '{"error": {"message": "denied"}}')), "sc-domain:sample-home-buyers.example",
                      SITE + "/sell-my-house-fast")
    assert set(res) == {"url", "error"} and "HTTP 403" in res["error"]
    res = gsc.inspect(Google(boom=RuntimeError("the network is down")), "sc-domain:x", SITE + "/")
    assert set(res) == {"url", "error"} and "could not be read" in res["error"]
    res = gsc.inspect(Google(Resp(200, "not json")), "sc-domain:x", SITE + "/")
    assert "error" in res
    assert "not read" in gsc.inspect_line({"url": "x", "error": "URL Inspection answered HTTP 403: denied"})


def test_inspect_reads_googles_answer():
    body = {"inspectionResult": {"inspectionResultLink": "https://search.google.com/search-console/inspect?id=1",
                                 "indexStatusResult": {"verdict": "PASS", "coverageState": "Submitted and indexed",
                                                       "robotsTxtState": "ALLOWED", "indexingState": "INDEXING_ALLOWED",
                                                       "lastCrawlTime": "2026-12-01T10:00:00Z", "pageFetchState": "SUCCESSFUL",
                                                       "googleCanonical": SITE + "/", "userCanonical": SITE + "/"},
                                 "richResultsResult": {"verdict": "PASS", "detectedItems": [{"richResultType": "FAQ",
                                                                                             "items": []}]}}}
    g = Google(Resp(200, json.dumps(body)))
    res = gsc.inspect(g, "sc-domain:sample-home-buyers.example", SITE + "/")
    assert res["coverage"] == "Submitted and indexed" and res["last_crawl"].startswith("2026-12-01")
    assert res["rich_results"]["types"] == ["FAQ"] and g.calls[0][0] == "POST"
    sent = g.calls[0][2]["json"]
    assert sent == {"inspectionUrl": SITE + "/", "siteUrl": "sc-domain:sample-home-buyers.example", "languageCode": "en-US"}
    assert gsc.inspect_line(res) == "Google: Submitted and indexed, last crawled 2026-12-01."


# ---------------------------------------------------------------------- the whole selftest section
class Checks:
    def __init__(self):
        self.passed, self.failed = [], []

    def __call__(self, ok, msg):
        (self.passed if ok else self.failed).append(msg)


def test_the_selftest_section(tmp_path):
    from agents import selftest_inbound_pages
    check = Checks()
    selftest_inbound_pages.run(check, tmp_path)
    assert not check.failed, "\n".join(check.failed)
    assert len(check.passed) >= 40, "only %d checks ran" % len(check.passed)
