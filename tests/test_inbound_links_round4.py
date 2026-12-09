"""Round 4 of Scout's link work, the parts that need no agents brain: the links three rivals share, paid
placements, local sponsor pages, contributor sites, the pages AI answers cite and robots.txt (inbound/links.py),
the contributor pitch (inbound/linkoutreach.py), the AI answers check that counts linked and unlinked answers,
checks the facts an answer states and hands each question that leaves us out to the content plan
(inbound/aivis.py), and a contributor's yes in the link replies (cold_email/linkreplies.py).

Zero network. Every business, person, street, domain and number is invented; phones sit on the 555 exchange.
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "cold_email"))
sys.path.insert(0, str(ROOT / "src"))

import coldstate  # noqa: E402
import linkreplies  # noqa: E402
from inbound import aivis, links  # noqa: E402
from inbound import linkoutreach as lo  # noqa: E402

NOW = datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 7)
SITE = "https://www.samplehomebuyers.example.com"
GUIDE = SITE + "/guides/inherited-house"
RA, RB, RC = "rivalbuyers.example.org", "quickcash.example.net", "hometownoffers.example.com"
RIVALS = [{"name": "Rival House Buyers", "site": "https://" + RA}, {"name": "Quick Cash Homes", "site": "https://" + RB},
          {"name": "Hometown Offers", "site": "https://" + RC}]


def profile(**over) -> dict:
    p = {"business": {"name": "Sample Home Buyers", "site": SITE, "phone": "(865) 555-0142",
                      "address": {"city": "Knoxville", "state": "TN"},
                      "postal_address": "100 Example Ave, Knoxville, TN 37902"},
         "service_area": {"state": "TN", "counties": ["Knox"], "cities": ["Knoxville", "Farragut"]},
         "competitors": RIVALS,
         "links": {"sender_name": "Pat Sample", "sending_accounts": ["pat@samplelinks.example.com"],
                   "assets": [{"url": GUIDE, "title": "What to do with an inherited house in Knox County",
                               "kind": "guide", "topics": ["probate", "estate"], "avatar": "inherited"}]}}
    p.update(over)
    return p


def page(title, body, links_html="") -> str:
    return "<html><head><title>%s</title></head><body><h1>%s</h1>%s%s</body></html>" % (
        title, title.split("|")[0].strip(), body, links_html)


# ---------------------------------------------------------------------- the links the rivals share
def test_a_site_must_link_to_two_rivals_and_the_rest_is_left_out_with_its_reason():
    both = {RA: 1, RB: 2}
    pair_rows = [((RA, RB), [{"domain": "twoof.example.org", "rank": 30, "spam_score": 4, "backlinks": both},
                             {"domain": "yelp.com", "rank": 90, "spam_score": 1, "backlinks": both},
                             {"domain": "facebook.com", "rank": 99, "spam_score": 1, "backlinks": both},
                             {"domain": "spamhigh.example.com", "rank": 20, "spam_score": 45, "backlinks": both},
                             {"domain": "cheap.example.xyz", "rank": 5, "spam_score": 3, "backlinks": both},
                             {"domain": "best-casino.example.net", "rank": 5, "spam_score": 3, "backlinks": both},
                             {"domain": "samplehomebuyers.example.com", "rank": 10, "spam_score": 1, "backlinks": both}]),
                 ((RA, RC), [{"domain": "twoof.example.org", "rank": 30, "spam_score": 4, "backlinks": {RA: 1, RC: 1}},
                             {"domain": "oneonly.example.net", "rank": 12, "spam_score": 2, "backlinks": {RA: 3, RC: 0}}]),
                 ((RB, RC), [{"domain": "nofollow.example.org", "rank": 40, "spam_score": 5, "backlinks": {RB: 4, RC: 4},
                              "nofollow_share": 0.85},
                             {"domain": RA, "rank": 25, "spam_score": 3, "backlinks": {RB: 1, RC: 1}}])]
    keep, dirs, dropped = links.shared_candidates(pair_rows, RIVALS, profile())
    assert [k["domain"] for k in keep] == ["twoof.example.org"]
    assert keep[0]["rivals"] == ["Rival House Buyers", "Quick Cash Homes", "Hometown Offers"]
    assert keep[0]["source"] == "rivals" and keep[0]["authority"] == 30
    assert [d["domain"] for d in dirs] == ["yelp.com"], "a directory two rivals use is the citation audit's work"
    why = {d["domain"]: d["excluded"] for d in dropped}
    assert why["oneonly.example.net"] == "links to only one rival"
    assert why["spamhigh.example.com"] == "spam score 45 (over 30)"
    assert why["cheap.example.xyz"] == "a spammy domain ending (.xyz)"
    assert why["best-casino.example.net"] == "spam topics in its name"
    assert why["nofollow.example.org"] == "85% of its links are nofollow (over 70%)"
    assert why[RA] == "a rival's own site" and why["samplehomebuyers.example.com"] == "our own site"
    assert why["facebook.com"].startswith("a social network")


def test_three_rivals_make_three_pairs_and_one_rival_makes_none():
    assert links.rival_pairs(RIVALS) == [(RA, RB), (RA, RC), (RB, RC)]
    assert links.rival_pairs(RIVALS[:1]) == []
    assert links.rival_pairs(RIVALS + [{"name": "Fourth", "site": "https://fourth.example.org"}]) == [(RA, RB), (RA, RC), (RB, RC)]
    assert links.rival_pairs([{"name": "No Site Buyers", "site": ""}] + RIVALS[:2]) == [(RA, RB)]


@pytest.mark.parametrize("title, body, rel, kind, skip", [
    ("Home tips | Sample Blog", "<p>Write for us. Sponsored posts are $50 each.</p>", "", "",
     "a paid placement (it sells posts or links"),
    ("Our partners | Sample Group", "<p>Thanks.</p>", "sponsored", "", "a paid placement (its link to a rival is marked sponsored)"),
    ("Sponsored content | Sample Magazine", "<p>Stories.</p>", "", "", 'a paid placement ("sponsored content")'),
    ("Our Sponsors | Sample League", "<p>Thank you to our sponsors.</p>", "", "community", ""),
    ("Best cash home buyers in Knoxville | Sample List", "<p>Local buyers.</p>", "", "list_inclusion", ""),
    ("Helpful links | Sample Center", "<p>For families.</p>", "", "resource_page", ""),
    ("Sample Estate Law | Attorneys", "<p>Wills and probate attorneys.</p>", "", "partner", ""),
    ("Welcome | Sample Site", "<p>Nothing here.</p>", "", "", "could not tell what kind of site this is"),
])
def test_a_site_linking_to_the_rivals_is_typed_or_skipped_with_its_reason(title, body, rel, kind, skip):
    p = links.new_prospect("https://typed.example.org/", "", source="rivals")
    got_kind, got_skip = links.type_shared(p, page(title, body), rel=rel)
    assert got_kind == kind
    assert got_skip.startswith(skip) if skip else got_skip == ""


def test_the_rival_link_is_found_and_a_likely_page_is_offered_when_the_front_page_has_none():
    home = page("Sample League", "<p>Kids baseball.</p>", '<a href="/sponsors">Our Sponsors</a><a href="/schedule">Games</a>')
    assert links.find_rival_link(home, "https://league.example.org/", [RA]) is None
    assert links.likely_pages(home, "https://league.example.org/") == ["https://league.example.org/sponsors"]
    listing = page("Our Sponsors | Sample League", "", '<a href="https://%s/" rel="nofollow">Rival House Buyers</a>' % RA)
    hit = links.find_rival_link(listing, "https://league.example.org/sponsors", [RB, RA])
    assert hit and hit["rival"] == RA and hit["rel"] == "nofollow" and hit["anchor"] == "Rival House Buyers"


# ---------------------------------------------------------------------- local sponsor pages
def test_a_sponsor_page_needs_a_donate_page_and_a_public_supporters_page():
    home = page("Sample Food Pantry | Knoxville", "<p>Feeding families.</p>", '<a href="/donate">Donate</a><a href="/about">About</a>')
    found = links.sponsor_pages(home, "https://pantry.example.org/", ["https://pantry.example.org/our-sponsors"])
    assert found == {"donate": "https://pantry.example.org/donate", "supporters": "https://pantry.example.org/our-sponsors"}
    assert links.supporters_listed(page("Our Sponsors | Sample Food Pantry", "<p>Thank you to our sponsors.</p>"),
                                   found["supporters"])
    assert not links.supporters_listed(page("About | Sample Food Pantry", "<p>We started in 1990.</p>"), found["supporters"])
    assert links.sponsor_verdict(found, True) == ""
    assert links.sponsor_verdict(dict(found, supporters=""), None) == "no public page listing its business supporters"
    assert links.sponsor_verdict(dict(found, donate=""), True) == "no donate or sponsor page"
    assert links.sponsor_verdict(found, False) == "its supporters page lists no businesses"
    assert links.sponsor_verdict({"donate": "", "supporters": ""}, None).startswith("no donate or sponsor page and no public")


def test_a_sponsor_page_is_ranked_by_fit_and_nearness_never_by_authority():
    p = profile()
    near = links.new_prospect("https://seniors.example.org/sponsors", "community", authority=95,
                              page_title="Our Sponsors | Knoxville Senior Center",
                              text="Programs for seniors and older adults across Knox County.")
    s = links.score(near, p)
    assert s["parts"]["authority"] == 0 and s["parts"]["outbound"] == 0
    assert s["parts"]["local"] == 25 and s["parts"]["topic"] == 8 and s["score"] == 25 + 8 + links.WEIGHT["community"]
    far = links.new_prospect("https://faraway.example.org/sponsors", "community", authority=10,
                             page_title="Our Sponsors | Faraway League", text="Baseball for kids.")
    assert links.score(far, p)["score"] < s["score"]
    assert "authority" not in links.why_line(dict(near, **s)) and "costs money" in links.why_line(dict(near, **s))


# ---------------------------------------------------------------------- contributor sites
def test_two_contributor_sites_a_month_and_the_third_waits():
    rows = [dict(links.new_prospect("https://c%d.example.org/write-for-us" % i, "contributor"), score=50 - i) for i in range(3)]
    assert links.cap_contributors(rows, taken=[], cap=2) == ["c0.example.org", "c1.example.org"]
    assert rows[2]["excluded"] == "waits for next month: 2 contributor sites a month (the playbook's contributor_per_month)"
    again = [dict(links.new_prospect("https://c%d.example.org/write-for-us" % i, "contributor"), score=50) for i in (0, 5)]
    assert links.cap_contributors(again, taken=["c0.example.org", "c1.example.org"], cap=2) == []
    assert not again[0]["excluded"] and again[1]["excluded"].startswith("waits for next month")


@pytest.mark.parametrize("title, body, why", [
    ("Write for us | Sample Blog", "<p>Write for us: articles on homes, estates and moving.</p>", ""),
    ("Write for us | Sample Blog", "<p>Write for us. Our price list starts at $150 per post. Homes and estates.</p>",
     'it shows a price for posts ("price list"'),
    ("Write for us | Sample Blog", "<p>Write for us. Guest post fees apply. Homes and estates.</p>",
     'it sells posts ("guest post fees")'),
    ("News | Sample Blog", "<p>We publish news about homes and estates.</p>", "it does not say it takes outside articles"),
    ("Write for us | Sample Blog", "<p>Write for us: recipes and travel.</p>", "nothing on it a seller would read"),
])
def test_a_contributor_site_must_take_articles_show_no_price_and_be_about_homes(title, body, why):
    row = links.new_prospect("https://blog.example.org/write-for-us", "contributor")
    links.screen(row, page(title, body), profile(), status=200, final_url=row["url"])
    assert row["excluded"].startswith(why) if why else row["excluded"] == ""


def test_a_price_shown_for_posts_is_quoted_whole():
    row = links.new_prospect("https://blog.example.org/write-for-us", "contributor")
    why = links.contributor_problem(row, "Write for us. Each post is $1,250 for homes and estates.")
    assert '"$1,250"' in why


def test_a_contributor_pitch_offers_one_idea_from_the_site_and_our_work_and_never_asks_for_a_link():
    p = profile()
    row = {"kind": "contributor", "url": "https://seniorguide.example.org/write-for-us",
           "final_url": "https://seniorguide.example.org/write-for-us", "page_title": "Write for us | Sample Senior Guide",
           "title": "Write for us | Sample Senior Guide",
           "text": "We accept articles about seniors, downsizing and moving in Tennessee."}
    fact = "We buy houses from families when a parent moves to assisted living."
    idea = links.article_idea(row, p, facts=[fact, "Call us at (865) 555-0142?"])
    assert idea.startswith("how to sell a parent's house in Knoxville when they move to assisted living")
    assert idea.endswith("From our own work: " + fact)
    e = lo.email(dict(row, idea=idea), {"url": GUIDE, "title": "What to do with an inherited house in Knox County"},
                 lo.first_line_template(row, p), p, {"email": "casey@seniorguide.example.org", "name": "Casey Example"})
    assert e["kind"] == "contributor" and lo.problems(e) == [] and idea[:40] in e["body"]
    assert not lo.LINK_ASK_RX.search(e["body"] + e["followup"]) and not lo.ANCHOR_RX.search(e["body"] + e["followup"])
    asks = dict(e, body=e["body"].replace("Would a piece like that be useful?",
                                          "Would a piece like that be useful, with a link back to our site?"))
    assert any(x.startswith("it asks for a link") for x in lo.problems(asks))
    q = links.article_idea({"kind": "ai_citation", "question": "Who buys inherited houses in Knoxville, TN?"}, p)
    assert q == 'a plain answer to "who buys inherited houses in Knoxville, TN".'


def test_an_idea_follows_what_the_site_writes_about():
    p = profile()
    estate = {"kind": "contributor", "page_title": "Write for us | Sample Home Blog",
              "text": "We will publish articles on probate, estates and moving."}
    assert links.text_avatar(estate["text"]) == "inherited", "\"we will\" is not a will; probate and estates are"
    assert links.article_idea(estate, p).startswith("what a family can expect when they sell an inherited house")
    rentals = {"kind": "contributor", "page_title": "Contribute | Landlord News", "text": "Landlords, rentals and tenants."}
    assert links.article_idea(rentals, p).startswith("how a landlord in Knoxville can sell a rental")


# ---------------------------------------------------------------------- the pages AI answers cite
def test_a_cited_page_is_left_out_when_stale_self_ranked_or_already_naming_us():
    p = profile()
    cited = [{"url": u, "count": 1, "prompts": ["Who buys houses in Knoxville?"], "avatars": ["general"],
              "engines": ["Google AI Mode"]}
             for u in ("https://guide.example.org/a", "https://%s/blog" % RA, "https://www.yelp.com/biz/x",
                       "https://files.example.org/report.pdf")]
    keep, dirs, dropped = links.citation_candidates(cited, p, competitors=RIVALS)
    assert [k["domain"] for k in keep] == ["guide.example.org"] and keep[0]["question"] == "Who buys houses in Knoxville?"
    assert [d["route"] for d in dirs] == ["get_listed"]
    why = {d["domain"]: d["excluded"] for d in dropped}
    assert why[RA] == "a rival's own site" and why["files.example.org"] == "a file, not a page"

    def screened(html):
        row = links.new_prospect("https://guide.example.org/a", "ai_citation", source="ai answers")
        links.screen(row, html, p, status=200, final_url=row["url"])
        return links.citation_screen(row, html, p, today=TODAY)

    assert screened(page("Selling a house in probate | Old Guide", "<p>Published June 5, 2019.</p>"))["excluded"] == \
        "stale: the newest date on the page is 2019-06-05, more than 2 years old"
    top = screened(page("Top 5 home buyers in Knoxville | Guide Buyers",
                        "<ol><li>1. Guide Buyers: our own team</li><li>2. Rival House Buyers</li></ol>"))
    assert top["excluded"] == 'a list that ranks its own author first ("Guide Buyers")'
    us = screened(page("How to sell as is | Guide",
                       "<p>Updated 2026-10-01.</p><p>Local buyers such as Sample Home Buyers buy as is.</p>"))
    # Ty, 2026-12-08: a cited page that names us without a link is asked for the link, not left out.
    assert not us["excluded"] and us["kind"] == "unlinked_mention" and us["route"] == "ask_for_link"
    assert us["cited_mention"] is True
    assert us["on_it"] == "Local buyers such as Sample Home Buyers buy as is.", "the quote never runs on from the heading"
    old_us = screened(page("Selling as is | Old Guide",
                           "<p>Published June 5, 2019.</p><p>Sample Home Buyers buys houses as is.</p>"))
    assert not old_us["excluded"] and old_us["kind"] == "unlinked_mention", "age never stops the link ask"
    asset, needs = links.match_asset(us, [], p)
    assert asset and asset.get("url") and not needs, "the ask offers the business's own site"
    fresh = screened(page("Selling an inherited home | Guide", "<p>Updated March 3, 2026. Probate in Knox County.</p>"))
    assert fresh["excluded"] == "" and fresh["route"] == "pitch_addition" and fresh["newest_date"] == "2026-03-03"
    assert screened(page("Write for us | Guide", "<p>Write for us about homes and estates.</p>"))["route"] == "contribute"
    assert screened(page("Best cash home buyers | Guide", "<p>Updated March 3, 2026.</p>"))["route"] == "get_listed"


def test_a_page_reads_a_block_at_a_time():
    pg = links.parse(page("How to sell as is | Names Us", "<p>Local buyers such as <a href='/x'>Sample Home Buyers</a> "
                                                          "buy houses as is.</p>"))
    assert pg.blocks == ["How to sell as is", "Local buyers such as Sample Home Buyers buy houses as is."]
    assert pg.text == "How to sell as is Local buyers such as Sample Home Buyers buy houses as is."


def test_every_directory_the_citation_audit_and_the_map_gap_know_is_never_a_link_prospect():
    from inbound import citations, mapgap
    doms = {d.split("/")[0] for _label, d, _why in citations.DIRECTORIES} | set(mapgap.DIRECTORY_DOMAINS)
    assert all(links.excluded_domain(d, profile()) for d in doms), [d for d in doms if not links.excluded_domain(d, profile())]


# ---------------------------------------------------------------------- authority and robots.txt
def test_without_dataforseo_authority_is_no_data_and_the_score_still_works():
    p = profile()
    row = links.new_prospect("https://samplelibrary.example.org/probate", "resource_page",
                             page_title="Probate resources | Sample Library", text="Help for families in Knox County.")
    s = links.score(row, p)
    assert row["authority"] is None and links.data_word(row["authority"]) == "no data" and s["score"] > 0
    assert s["parts"]["authority"] == 12, "an established .org association, a free hint"
    assert links.set_authority([row], {"samplelibrary.example.org": 90}, {"samplelibrary.example.org": 2}) == 1
    assert row["authority"] == 90 and row["spam_score"] == 2 and links.data_word(0) == "0"
    assert links.score(row, p)["parts"]["authority"] == 18 and "authority 90 of 100" in links.why_line(dict(row, **s))
    row["spam_score"] = 31
    assert links.exclusion(row, p) == "spam score 31 (over 30)"


def test_robots_txt_is_read_once_a_site_and_obeyed():
    calls = []

    def fetch(url):
        calls.append(url)
        if url == "https://closed.example.org/robots.txt":
            return 200, "User-agent: *\nDisallow: /private\n\nUser-agent: SiftStack\nDisallow: /\n", url
        if url == "https://open.example.org/robots.txt":
            return 404, "", url
        if url == "https://down.example.org/robots.txt":
            return 503, "", url
        return 200, "<html><body>ok</body></html>", url

    cache: dict = {}
    assert links.robots_allows("https://closed.example.org/help", fetch, cache) == (
        False, "the site's robots.txt asks automated readers to stay off this page")
    assert links.robots_allows("https://closed.example.org/other", fetch, cache)[0] is False
    assert links.robots_allows("https://open.example.org/help", fetch, cache) == (True, "")
    assert links.robots_allows("https://down.example.org/help", fetch, cache)[1].startswith("the site's robots.txt did not answer")
    assert calls.count("https://closed.example.org/robots.txt") == 1
    assert links.polite_fetch("https://open.example.org/help", fetch, cache)[0] == 200 and calls[-1] == "https://open.example.org/help"
    status, _html, _final, why = links.polite_fetch("https://closed.example.org/help", fetch, cache)
    assert status == 0 and why and calls[-1] == "https://open.example.org/help", "a refused page is never fetched"
    assert links.is_robots_url("https://open.example.org/robots.txt") and not links.is_robots_url("https://open.example.org/x")


# ---------------------------------------------------------------------- the AI answers check
class FakeHist:
    def __init__(self):
        self.rows: list = []

    def drafts(self, kind, status="draft", limit=50):
        return [r for r in self.rows if r["kind"] == kind and r["status"] == status][:limit]

    def add_draft(self, kind, subject, body, status="draft"):
        self.rows.append({"kind": kind, "subject": subject, "body": body, "status": status})
        return len(self.rows)


def test_ten_seller_questions_by_default_and_never_more_than_25():
    p = profile()
    ten = aivis.prompt_rows(p, 10)
    assert len(ten) == 10 and len({r["prompt"] for r in ten}) == 10
    assert {r["avatar"] for r in ten} >= set(aivis.AVATAR_IDS), "the first ten ask one question for every seller"
    assert len(aivis.prompt_rows(p, 99)) == aivis.MAX_PROMPTS == 25
    assert all("Sample Home Buyers" not in r["prompt"] for r in aivis.prompt_rows(p, 25))
    assert aivis.estimate(["google_ai_mode", "fake/model:online"], 1, 10) == 0.3


def test_the_question_bank_follows_the_avatar_order():
    from inbound import avatars
    assert tuple(avatars.ORDER) == aivis.AVATAR_IDS
    assert {a for a, _q in aivis.AVATAR_QUESTIONS} == set(aivis.AVATAR_IDS)


def test_linked_and_unlinked_answers_are_counted_apart_and_each_left_out_question_is_a_gap():
    p = profile()
    qs = [r["prompt"] for r in aivis.prompt_rows(p, 4)]
    said = {qs[0]: {"text": "Sample Home Buyers buys houses as is.", "urls": [SITE + "/guide"]},
            qs[1]: {"text": "Try Sample Home Buyers.", "urls": ["https://guides.example.org/sell"]},
            qs[2]: {"text": "Rival House Buyers buys houses.", "urls": ["https://guides.example.org/sell#top"]},
            qs[3]: {"text": "Sample Home Buyers (865-555-0199) is a realtor.", "urls": []}}
    aivis.ASK = lambda engine, q: dict(said[q], usd=0.01)
    try:
        res = aivis.run(p, ["google_ai_mode"], runs=1, limit=4, competitors=["Rival House Buyers"])
    finally:
        aivis.ASK = None
    s = res["summary"]
    assert s["answers"] == 4 and s["named"] == 3 and s["linked"] == 1 and s["unlinked"] == 2
    assert [g["question"] for g in s["gaps"]] == [qs[2]] and s["gaps"][0]["cited"] == ["https://guides.example.org/sell"]
    assert {f["fact"] for f in s["findings"]} == {"phone", "what we do"}
    assert [c["url"] for c in s["cited_pages"]] == ["https://guides.example.org/sell"], "never our own page"
    text = "\n".join(aivis.lines(res))
    assert "Linked to our site in 1 of 4 answers; named without a link in 2." in text


@pytest.mark.parametrize("answer, fact, why", [
    ("Sample Home Buyers (call 865-555-0199) buys inherited houses.", "phone",
     "the phone it gives, (865) 555-0199, is not ours, (865) 555-0142"),
    ("Sample Home Buyers is a local realtor.", "what we do", "it calls us a realtor; we buy houses ourselves"),
    ("Sample Home Buyers lists homes for sellers.", "what we do", "it says we list houses; we buy them ourselves"),
    ("Sample Home Buyers is based in Nashville.", "place", "it says we are based in Nashville; we are in Knoxville"),
    ("Sample Home Buyers of Atlanta, GA buys houses.", "place", "it puts us in Atlanta, GA, another state"),
])
def test_a_wrong_fact_about_us_is_a_finding_in_the_answers_own_words(answer, fact, why):
    got = aivis.fact_check(answer, profile())
    assert [(f["fact"], f["why"]) for f in got] == [(fact, why)] and got[0]["said"] == answer


@pytest.mark.parametrize("answer", [
    "Unlike a realtor, Sample Home Buyers buys houses directly.",
    "Sample Home Buyers in Knoxville, TN buys houses as is.",
    "Call Sample Home Buyers at (865) 555-0142.",
    "Call Sample Home Buyers at 865-555-0177.",
    "Rival House Buyers is a realtor at 865-555-0199.",
])
def test_a_right_fact_a_tracking_number_and_a_rival_are_not_findings(answer):
    p = profile(tracking_numbers={"(865) 555-0177": "the website line"})
    assert aivis.fact_check(answer, p) == []


def test_a_phone_in_the_business_brief_is_ours():
    assert aivis.fact_check("Text Sample Home Buyers at 865-555-0188.", profile(),
                            brief_facts=["Our text line is (865) 555-0188."]) == []


def test_a_content_gap_is_drafted_once_while_its_draft_is_open():
    gaps = [{"question": "Who buys houses in Farragut?", "engines": ["Google AI Mode"], "cited": ["https://x.example.org"],
             "avatar": "general"}]
    h = FakeHist()
    assert aivis.draft_content_gaps(gaps, h) == (1, 0)
    assert aivis.draft_content_gaps(gaps, h) == (0, 1)
    assert h.rows[0]["subject"] == "Who buys houses in Farragut?"
    assert set(h.rows[0]["body"]) == {"question", "engines", "cited", "avatar"}
    h.rows[0]["status"] = "used"
    assert aivis.draft_content_gaps(gaps, h) == (1, 0), "a used draft opens the question again"


# ---------------------------------------------------------------------- a contributor's yes
class FakeInstantly:
    def __init__(self, by_campaign):
        self.by_campaign, self.blocked = by_campaign, []

    def call(self, method, path, params=None, **kw):
        since = (params or {}).get("min_timestamp_created") or ""
        cid = (params or {}).get("campaign_id")
        items = self.by_campaign.get(cid, []) if cid else [e for v in self.by_campaign.values() for e in v]
        return {"items": [dict(e) for e in items if e["timestamp_created"] >= since]}

    def block(self, values):
        self.blocked += list(values)


def test_write_an_article_for_us_is_the_yes_to_a_contributor_pitch(tmp_path, monkeypatch):
    folder = tmp_path / "cold"
    folder.mkdir()
    monkeypatch.setenv("COLD_EMAIL_INSTALL", "test-box")
    coldstate.claim("test-box", folder)
    led = lo.empty_ledger()
    for cid, kind in (("k1", "contributor"), ("k2", "partner")):
        led["campaigns"][cid] = {"name": "Links | Knoxville | %s" % kind, "kind": kind, "created": "2026-12-01T15:00:00+00:00"}
    lo.note(led, "dana@blog.example.com", status="sent", now=NOW, sent="2026-12-02T15:00:00+00:00", campaign_id="k1",
            domain="blog.example.com", kind="contributor")
    lo.note(led, "pat@law.example.net", status="sent", now=NOW, sent="2026-12-02T15:00:00+00:00", campaign_id="k2",
            domain="law.example.net", kind="partner")
    lo.write_ledger(led, folder / lo.LEDGER_FILE)

    def em(i, sender, text, cid):
        return {"id": "e%d" % i, "lead": sender, "campaign_id": cid, "timestamp_created": "2026-12-03T15:00:00.000Z",
                "body": {"text": text}, "subject": "Re: An article idea for your readers"}
    api = FakeInstantly({"k1": [em(1, "dana@blog.example.com", "Yes, please write an article for us on that.", "k1")],
                         "k2": [em(2, "pat@law.example.net", "Could you write an article for our blog instead?", "k2")]})
    r = linkreplies.run_pass(False, folder=folder, api=api, now=NOW)
    assert r["kinds"] == {"interested": 1, "wants_content": 1}
    assert any(x.startswith("blog.example.com (contributor article)") for x in r["for_a_person"])


# ---------------------------------------------------------------------- the files themselves
MINE = ["src/inbound/aivis.py", "src/agents/autopilot/inbound_aivis.py", "src/agents/workflows/ai_visibility.py",
        "src/agents/selftest_inbound_aivis.py", "tests/test_inbound_links_round4.py", "docs/inbound/ai-citations.md"]


def test_no_dash_ellipsis_backspace_or_crlf_in_these_files():
    for rel in MINE:
        raw = (ROOT / rel).read_bytes()
        text = raw.decode("utf-8")
        for ch in (chr(0x2014), chr(0x2013), chr(0x2026), chr(8)):
            assert ch not in text, "%s holds U+%04X" % (rel, ord(ch))
        assert b"\r\n" not in raw, "%s has CRLF line endings" % rel
