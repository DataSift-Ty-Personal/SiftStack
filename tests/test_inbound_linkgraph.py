"""Scout's internal links (src/inbound/linkgraph.py): the graph from each page's own copy, the orphans, the anchors
copied word for word, and the allocation with its caps and its 0.75 decay. Zero network: every page is built here
and parsed by the real crawler; every business, street and domain is invented.

    .venv/Scripts/python.exe -m pytest tests/test_inbound_linkgraph.py -q -p no:cacheprovider
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from inbound import linkgraph, onpage, siteaudit  # noqa: E402

SITE = "https://sample-home-buyers.example"
PROFILE = {"business": {"name": "Sample Home Buyers", "site": SITE, "phone": "865-555-0123",
                        "address": {"city": "Knoxville", "state": "TN"}},
           "service_area": {"state": "TN", "counties": ["Knox"], "cities": ["Knoxville", "Maryville"]}}
NAV = ('<nav><a href="/">Home</a> <a href="/sell-my-house-fast">Sell</a> <a href="/we-buy-houses-maryville">Maryville</a> '
       '<a href="/about-us">About</a> <a href="/contact">Contact</a></nav>')


@pytest.fixture(autouse=True)
def _sealed(tmp_path, monkeypatch):
    monkeypatch.setenv("INBOUND_DATA_DIR", str(tmp_path / "inbound"))


def page(path, paragraphs=(), *, title="", h1="", noindex=False, canonical="", status=200, description=""):
    head = "<title>%s</title>" % (title or "Page %s" % path)
    if description:
        head += '<meta name="description" content="%s">' % description
    if noindex:
        head += '<meta name="robots" content="noindex">'
    if canonical:
        head += '<link rel="canonical" href="%s">' % canonical
    body = ("<h1>%s</h1>" % h1 if h1 else "") + "".join("<p>%s</p>" % p for p in paragraphs)
    html = "<html><head>%s</head><body>%s<main>%s</main><footer>Sample Home Buyers</footer></body></html>" % (head, NAV, body)
    return siteaudit.check_page(SITE + path, status, html, PROFILE)


FILL = ("Our team walks every house with the owner first and then we put the whole offer in writing so nothing comes "
        "as a surprise later.")
SERVICE = dict(title="Sell My House Fast in Knoxville | Sample Home Buyers", h1="Sell My House Fast in Knoxville")


def source(i, phrase="sell my house fast", extra=()):
    return page("/blog/post-%d" % i, ["Many owners in town ask us whether they can %s without fixing the roof first, and "
                                      "the honest answer is usually yes in our experience." % phrase] + list(extra),
                title="Post %d | Sample Home Buyers" % i, h1="Post number %d" % i)


# ---------------------------------------------------------------------- anchors
def test_anchors_are_2_to_6_words_copied_exactly():
    pages = [page("/sell-my-house-fast", [FILL], **SERVICE)] + [source(i) for i in range(5)]
    got = linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", ["sell my house fast"], pages, max_links=5)
    assert len(got) == 5
    for s in got:
        assert set(s) >= {"source", "anchor", "sentence", "score"}
        words = s["anchor"].split()
        assert linkgraph.ANCHOR_MIN <= len(words) <= linkgraph.ANCHOR_MAX
        assert s["anchor"] in s["sentence"] and words[0].lower() not in linkgraph.WEAK_OPENERS
        src = next(p for p in pages if p["url"] == s["source"])
        assert any(s["anchor"] in para for para in src["paragraphs"])
        assert s["anchor"] == "sell my house fast"


def test_find_anchor_rules():
    assert linkgraph.find_anchor("Sell my house fast is what most owners in Knoxville type into the search box first.",
                                 ["sell my house fast"]) == ("", -1)
    p = "Owners who want a fair price often ask how the cash offer gets worked out by our small team."
    anchor, off = linkgraph.find_anchor(p, ["cash offer"])
    assert anchor == "cash offer" and p[off:off + len(anchor)] == anchor
    anchor, _ = linkgraph.find_anchor("Every seller we work with picks the closing date that suits the move and the family.",
                                      ["the closing date"])
    assert anchor == "closing date"
    anchor, _ = linkgraph.find_anchor("Families going through a long probate case in the county often sell to us as is.",
                                      ["probate"])
    assert anchor == "probate case"
    long_phrase = "sell your house fast for cash in knoxville this week"
    assert linkgraph.find_anchor("Owners who want to %s call us first and we answer the same day." % long_phrase,
                                 [long_phrase]) == ("", -1)
    assert linkgraph.sentence_of("One sentence here. The cash offer is fair. Last one.", 24) == "The cash offer is fair."
    assert linkgraph.promotional("best cash offer") and not linkgraph.promotional("fair cash offer")


def test_short_and_boilerplate_paragraphs_are_passed_over():
    pages = [page("/sell-my-house-fast", [FILL], **SERVICE),
             page("/blog/x", ["Subscribe to our newsletter and we will tell you when you can sell my house fast in a "
                              "single email every month."], title="X"),
             page("/blog/y", ["We help you sell my house fast."], title="Y")]
    assert linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", ["sell my house fast"], pages) == []


# ---------------------------------------------------------------------- the allocation
def cand(src, tgt, raw=1.0, par=0):
    return {"source": src, "target": tgt, "anchor": "cash offer", "sentence": "s", "raw": raw, "paragraph": par,
            "orphan": False}


def test_the_per_target_cap_and_the_075_decay():
    cands = [cand("s%d" % i, "t") for i in range(12)]
    got = linkgraph._allocate(cands, max_per_page=3, max_per_target=linkgraph.MAX_PER_TARGET)
    assert len(got) == 8
    assert [c["score"] for c in got] == [round(linkgraph.DECAY ** k, 3) for k in range(8)]


def test_the_per_page_cap_and_the_spacing():
    spread = [cand("s", "t%d" % i, par=3 * i) for i in range(5)]
    assert len(linkgraph._allocate(spread, max_per_page=linkgraph.MAX_PER_PAGE, max_per_target=8)) == 3
    close = [cand("s", "a", par=0), cand("s", "b", par=2)]
    assert len(linkgraph._allocate(close, max_per_page=3, max_per_target=8)) == 1
    apart = [cand("s", "a", par=0), cand("s", "b", par=3)]
    assert len(linkgraph._allocate(apart, max_per_page=3, max_per_target=8)) == 2
    pair = [cand("s", "a", par=0), cand("s", "a", par=9)]
    assert len(linkgraph._allocate(pair, max_per_page=3, max_per_target=8)) == 1
    assert linkgraph._allocate([cand("s", "a", raw=0.05)], max_per_page=3, max_per_target=8) == []


def test_a_decayed_candidate_is_queued_again_at_its_true_value():
    cands = [cand("s1", "A", 1.0), cand("s2", "A", 1.0), cand("s3", "B", 0.8)]
    got = linkgraph._allocate(cands, max_per_page=3, max_per_target=8)
    assert [(c["target"], c["score"]) for c in got] == [("A", 1.0), ("B", 0.8), ("A", 0.75)]


def test_the_plan_holds_three_links_on_one_page():
    targets = [page("/sell-my-house-fast", [FILL], **SERVICE),
               page("/we-buy-houses-maryville", [FILL], title="We Buy Houses in Maryville | Sample Home Buyers",
                    h1="We Buy Houses in Maryville"),
               page("/sell-inherited-house", [FILL], title="Sell an Inherited House | Sample Home Buyers",
                    h1="Sell an Inherited House"),
               page("/cash-offer", [FILL], title="Cash Offer Explained | Sample Home Buyers", h1="Cash Offer Explained")]
    paras = ["People in town keep telling us that when you sell my house fast the whole family feels lighter after.",
             FILL, FILL,
             "Friends of ours who buy houses in Maryville say the market there moves at its own steady pace now.",
             FILL, FILL,
             "Heirs who need to sell an inherited house rarely want to clean out every room before the closing.",
             FILL, FILL,
             "Most sellers we meet want the cash offer explained line by line before they sign anything at all."]
    hub = page("/blog/hub", paras, title="Hub | Sample Home Buyers", h1="Our notes")
    plan = linkgraph.plan(targets + [hub], [], profile=PROFILE)
    from_hub = [s for s in plan["suggestions"] if s["source"] == hub["url"]]
    assert len(from_hub) == linkgraph.MAX_PER_PAGE
    assert all(linkgraph.ANCHOR_MIN <= len(s["anchor"].split()) <= linkgraph.ANCHOR_MAX for s in plan["suggestions"])


# ---------------------------------------------------------------------- the graph, the orphans and the templates
def site():
    return [page("/", ["Welcome to our site. We buy houses all over town and our team will "
                       '<a href="/sell-my-house-fast">explain how we buy</a> before you decide anything.'],
                 title="We Buy Houses | Sample Home Buyers", h1="We Buy Houses"),
            page("/sell-my-house-fast", ["Read the notes on our blog, starting with "
                                         '<a href="/blog/a">what the walkthrough looks like</a> from start to finish here.'],
                 **SERVICE),
            page("/we-buy-houses-maryville", [FILL], title="We Buy Houses in Maryville | Sample Home Buyers",
                 h1="We Buy Houses in Maryville"),
            page("/blog/a", [FILL], title="The Walkthrough | Sample Home Buyers", h1="What the walkthrough looks like"),
            page("/blog/b", [FILL], title="Hidden | Sample Home Buyers", h1="Hidden note", noindex=True),
            page("/blog/c", [FILL], title="Copy | Sample Home Buyers", h1="A copy", canonical=SITE + "/blog/a"),
            page("/about-us", [FILL], title="About Sample Home Buyers", h1="About us")]


def test_orphans_are_pages_meant_to_rank_that_no_copy_links_to():
    pages = site()
    g = linkgraph.graph(pages)
    assert g["measured"]
    assert linkgraph.orphans(pages) == [SITE + "/we-buy-houses-maryville"]
    key = siteaudit.url_key
    assert g["pages"][key(SITE + "/sell-my-house-fast")]["links_in"] == 1
    assert g["pages"][key(SITE + "/blog/a")]["links_in"] == 1
    old = [{k: v for k, v in p.items() if k != "internal"} for p in pages]
    assert linkgraph.graph(old)["measured"] is False and linkgraph.orphans(old) == []
    assert linkgraph.lines(linkgraph.plan(old, []))[0].startswith("Internal links: no data")


def test_template_links_do_not_count():
    repeated = ('Questions? <a href="/contact">Talk to our team</a> any day of the week and we will answer every single '
                'thing you ask us.')
    pages = [page("/", [FILL, repeated], title="Home"), page("/blog/a", [FILL, repeated], title="A"),
             page("/blog/b", [FILL, repeated], title="B"), page("/blog/c", [FILL, repeated], title="C"),
             page("/contact", [FILL], title="Contact Sample Home Buyers", h1="Contact us")]
    key = siteaudit.url_key(SITE + "/contact")
    assert linkgraph.graph(pages)["pages"][key]["links_in"] == 4
    siteaudit.mark_templates(pages)
    assert linkgraph.graph(pages)["pages"][key]["links_in"] == 0
    assert all(ln["template"] for p in pages for ln in p["internal"] if ln["href"].endswith("/contact"))


def test_pages_over_the_caps():
    hub_links = " ".join('<a href="/p%d">page number %d</a>' % (i, i) for i in range(9))
    pages = [page("/hub", ["Here are the pages we wrote about selling a house in town: %s and more to come." % hub_links],
                  title="Hub")]
    pages += [page("/note-%d" % i, ['A short note about selling and then <a href="/popular">the popular page</a> for '
                                     'anyone who wants to read more about it.'], title="Note %d" % i) for i in range(16)]
    pages.append(page("/popular", [FILL], title="Popular"))
    g = linkgraph.graph(pages)
    assert g["over_out"] == [SITE + "/hub"] and g["over_in"] == [SITE + "/popular"]


def test_a_page_that_already_links_is_passed_over():
    linked = page("/blog/linked", ['Many owners in town ask us whether they can <a href="/sell-my-house-fast">sell my '
                                   'house fast</a> without fixing the roof first, and the answer is yes.',
                                   FILL, FILL, "Another time an owner asked if we could sell my house fast during the "
                                   "holidays and we said yes to that request too."], title="Linked")
    pages = [page("/sell-my-house-fast", [FILL], **SERVICE), linked, source(1)]
    got = linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", ["sell my house fast"], pages)
    assert [s["source"] for s in got] == [SITE + "/blog/post-1"]


def test_an_anchor_must_be_about_the_target_page():
    """Live 2026-12-08: "how foreclosure works" and "how much work" (about repairs) were suggested as links to a page
    titled How It Works. Two of the anchor's real words must be the target's topic, and at most one may not be."""
    how = page("/how-it-works", [FILL], title="How It Works | Sample Home Buyers", h1="How It Works")
    blog = page("/blog/foreclosure-guide", [
        "This is a plain guide to how foreclosure works in Tennessee, with the key dates and the notices a family "
        "should expect from the trustee before the sale.",
        "Then the buyers saw how much work it actually needed once the carpet came up and the subfloor showed."],
        title="Foreclosure guide | Sample Home Buyers", h1="A foreclosure guide")
    assert linkgraph.suggest_links_to(SITE + "/how-it-works", ["how it works"], [how, blog]) == []
    assert not linkgraph.on_topic("how foreclosure works", linkgraph.topic_words("How It Works"))
    assert not linkgraph.on_topic("how much work", linkgraph.page_topic(how, ["how it works"]))
    assert linkgraph.on_topic("selling an inherited property", linkgraph.topic_words("Sell an Inherited House Fast"))
    pages = [page("/sell-my-house-fast", [FILL], **SERVICE), source(1)]
    assert linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", ["sell my house fast"], pages), \
        "a real topical anchor is still suggested"
    # The page's own name, said and nothing more, is a fine anchor for it
    told = page("/blog/our-process", ["Before you call, here is a short version of how it works for most of the "
                                      "families we meet in town during the first week."],
                title="Our process | Sample Home Buyers", h1="Our process")
    got = linkgraph.suggest_links_to(SITE + "/how-it-works", ["how it works"], [how, blog, told])
    assert [s["anchor"] for s in got] == ["how it works"] and got[0]["source"].endswith("/blog/our-process")


def test_an_anchor_keeps_as_is_and_body_copy_has_no_place_name():
    """Live 2026-12-08: "as is" are two short words the close form may skip, so "sell house as is" would have
    matched a plain "sell your house"; and the keyword map's searches end in a town no paragraph says."""
    assert linkgraph.find_anchor("Most owners we meet in town just want to sell your house fast and move on with life.",
                                 ["sell house as is"]) == ("", -1)
    anchor, _ = linkgraph.find_anchor("Plenty of owners in town would rather sell your house as is than fix the roof.",
                                      ["sell house as is"])
    assert anchor == "sell your house as is"
    assert linkgraph.placeless("sell house as is knoxville tn", PROFILE) == "sell house as is"
    assert linkgraph.placeless("We Buy Houses in Maryville", PROFILE) == "We Buy Houses"
    assert linkgraph.placeless("Knoxville", PROFILE) == "Knoxville", "a phrase that would be left empty is kept"


def test_a_page_whose_headings_are_slogans_still_has_phrases():
    """Live 2026-12-08: headings like "Code Violations Piling Up?" left 11 pages with nothing a paragraph says."""
    cv = page("/sell-house-code-violations", [FILL], title="Sell a House with Code Violations in Knoxville | Sample",
              h1="Code Violations Piling Up?")
    ph = linkgraph.phrases_for(cv, [], PROFILE)
    assert "Sell a House with Code Violations" in ph, "the title's lead without its town"
    assert linkgraph._slug_phrase(SITE + "/tired-landlord/") == "tired landlord"
    assert linkgraph._slug_phrase(SITE + "/sell-house-as-is/") == ""
    asis = page("/sell-house-as-is", [FILL], title="As Is | Sample Home Buyers", h1="Don't bother with repairs")
    assert not any(x == "sell house as is" for x in linkgraph.phrases_for(asis, [], PROFILE)), \
        "an address of common words alone says nothing that tells the page apart"
    src = page("/blog/notes", ["A lot of owners in town ask whether they can sell a house with code violations to us, "
                               "and the answer is yes as long as the title is clear."], title="Notes | Sample", h1="Notes")
    got = linkgraph.suggest_links_to(SITE + "/sell-house-code-violations", ph, [cv, src])
    assert got and "code violations" in got[0]["anchor"].lower()


def test_a_summary_and_a_listing_page_are_not_places_for_a_link():
    """Live 2026-12-08: a post's meta description shows on the post as its lead and on the blog's front page as its
    card; both were offered as a place for a link, and neither is copy anyone edits there."""
    summary = ("Find out how to sell a house as-is in Knoxville even with foundation issues, mold or major repairs "
               "needed, and what a fair cash offer looks like.")
    target = page("/sell-house-as-is", [FILL], title="Sell a House As-Is in Knoxville | Sample Home Buyers",
                  h1="Sell a house as-is in Knoxville")
    post = page("/blog/repairs-guide", [summary, FILL], title="Repairs guide | Sample Home Buyers",
                h1="A repairs guide", description=summary)
    front = page("/blog/", ["Every guide here helps owners who want to sell a house as-is or need a fair cash offer "
                            "before the tax sale comes around."], title="Guides | Sample Home Buyers",
                 h1="Guides for owners")
    other = page("/blog/other-guide", ["Plenty of owners in town decide to sell a house as-is when the roof and the "
                                       "furnace both need work this year."],
                 title="Other guide | Sample Home Buyers", h1="Another guide")
    got = linkgraph.suggest_links_to(SITE + "/sell-house-as-is", ["sell a house as-is"], [target, post, front, other],
                                     max_links=5)
    assert [s["source"] for s in got] == [SITE + "/blog/other-guide"]


def test_a_phrase_after_a_negation_is_not_a_link():
    """Live 2026-12-08: "That's not how it works." in a myths post was offered as a link to How It Works."""
    hiw = page("/how-it-works", [FILL], title="How It Works | Sample Home Buyers", h1="How it works")
    myth = page("/blog/myths", ["People think the bank decides everything about the sale of the house, but that's "
                                "not how it works in this state at all."], title="Myths | Sample Home Buyers",
                h1="Foreclosure myths")
    plain = page("/blog/steps", ["Owners who call us usually want to know the steps first, so here is how it works "
                                 "from the first call to the closing."], title="Steps | Sample Home Buyers",
                 h1="The steps")
    got = linkgraph.suggest_links_to(SITE + "/how-it-works", ["how it works"], [hiw, myth, plain], max_links=5)
    assert [s["source"] for s in got] == [SITE + "/blog/steps"]
    said = "We hear this a lot and the answer is simple: it isn't how it works here at all."
    assert linkgraph.find_anchor(said, ["how it works"]) == ("", -1), "the tokenizer splits isn't into isn and t"


def test_a_page_over_the_caps_gets_no_new_link_in_or_out():
    """Live 2026-12-08: the home page, linked from more than 15 pages' copy, was still offered a new link while the
    same report listed it as over the cap."""
    target = page("/sell-my-house-fast", [FILL], **SERVICE)
    said = ("Many owners in town ask us whether they can sell my house fast without fixing the roof first, and the "
            "honest answer is usually yes in our experience.")
    linkers = [page("/blog/linker-%d" % i, ['Owners ask about this all the time, and <a href="/sell-my-house-fast">our '
                                            'main page</a> answers it for every owner in town who wants to move on.'],
                    title="Linker %d | Sample Home Buyers" % i, h1="Linker %d" % i) for i in range(16)]
    fresh = page("/blog/fresh", [said], title="Fresh | Sample Home Buyers", h1="A fresh post")
    want = ["sell my house fast"]
    assert linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", want, [target, fresh] + linkers) == []
    assert linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", want, [target, fresh] + linkers[:3]), \
        "under the cap the same sentence is offered"

    def busy(n):
        more = ['See <a href="/page-%d">page %d</a> for the owners who asked about it in town last year and the year '
                'before that.' % (i, i) for i in range(n)]
        return page("/blog/busy", [said] + more, title="Busy | Sample Home Buyers", h1="A busy post")
    assert linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", want, [target, busy(8)]) == []
    assert linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", want, [target, busy(7)])


def test_suggest_links_to_caps_at_max_links_and_one_link_a_page():
    pages = [page("/sell-my-house-fast", [FILL], **SERVICE)]
    pages += [source(i, extra=[FILL, FILL, "Later a neighbor asked if she could sell my house fast as well and we "
                                           "walked her house the same week."]) for i in range(12)]
    got = linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", ["sell my house fast"], pages, max_links=20)
    assert len(got) == linkgraph.MAX_PER_TARGET and len({s["source"] for s in got}) == len(got)
    assert len(linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", ["sell my house fast"], pages, max_links=3)) == 3
    assert linkgraph.suggest_links_to(SITE + "/sell-my-house-fast", [], pages) == []


def test_the_plan_and_its_orphan_rows():
    pages = site() + [page("/blog/d", ["We spent last spring talking with people who buy houses in Maryville, and the "
                                       "town has its own pace that we like working with."], title="D",
                           h1="Notes from the road")]
    plan = linkgraph.plan(pages, [], profile=PROFILE)
    types = [t["type"] for t in plan["targets"]]
    assert types[0] in onpage.MONEY_TYPES and plan["orphans"] == [SITE + "/we-buy-houses-maryville", SITE + "/blog/d"]
    assert all(t["type"] in onpage.MONEY_TYPES for t in plan["targets"][:types.index("post")])
    rows = {r["url"]: r for r in linkgraph.orphan_rows(plan)}
    mary = rows[SITE + "/we-buy-houses-maryville"]
    assert mary["link_from"].endswith("/blog/d") and mary["anchor"] in mary["sentence"]
    assert set(mary) == set(linkgraph.ORPHAN_FIELDS)
    lonely = linkgraph.plan(site(), [], profile=PROFILE)
    assert linkgraph.orphan_rows(lonely)[0]["note"] == linkgraph.NO_FIT
    text = " ".join(linkgraph.lines(plan, top=3))
    assert "no other page links to from its copy" in text and "link the words" in text


def test_phrases_for_reads_the_keyword_map_first():
    svc = page("/sell-my-house-fast", [FILL], **SERVICE)
    rows = [{"keyword": "cash for houses knoxville", "target_url": "/sell-my-house-fast", "main": False, "priority": 9},
            {"keyword": "sell my house fast knoxville", "target_url": "/sell-my-house-fast", "main": True, "priority": 1},
            {"keyword": "we buy houses near me", "target_url": "/sell-my-house-fast", "main": False, "priority": 5},
            {"keyword": "skipped search", "target_url": "/sell-my-house-fast", "status": "skip"}]
    ph = linkgraph.phrases_for(svc, rows, PROFILE)
    assert ph[0] == "sell my house fast" and "cash for houses" in ph, "a search as body copy says it: no place name"
    assert not any("near me" in x for x in ph) and "skipped search" not in ph and len(ph) <= linkgraph.MAX_PHRASES
    plain = linkgraph.phrases_for(svc, [], PROFILE)
    assert plain[0] == "Sell My House Fast in Knoxville"
