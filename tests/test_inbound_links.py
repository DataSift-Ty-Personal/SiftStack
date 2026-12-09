"""Link building (Scout, round 3): the prospect search and screen (inbound/links.py), the outreach copy, its rules
and the link ledger (inbound/linkoutreach.py), and the link reply reader (cold_email/linkreplies.py).

Zero network: every page is a string here, Instantly is a fake, nothing is fetched or sent. Every business, person,
street, domain and number is invented; phones sit on the 555 exchange.

    PYTHONPATH=src python -m pytest tests/test_inbound_links.py -q
"""
from __future__ import annotations

import ast
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "cold_email"))
sys.path.insert(0, str(ROOT / "src"))

import coldstate  # noqa: E402
import linkreplies  # noqa: E402
from inbound import history, links  # noqa: E402
from inbound import linkoutreach as lo  # noqa: E402

NOW = datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc)
SITE = "https://www.samplehomebuyers.example.com"
GUIDE = SITE + "/guides/inherited-house"


def profile(**links_block) -> dict:
    lb = {"sender_name": "Pat Sample", "sending_accounts": ["pat@samplelinks.example.com"],
          "assets": [{"url": GUIDE, "title": "What to do with an inherited house in Knox County", "kind": "guide",
                      "topics": ["probate", "estate"], "avatar": "inherited"}]}
    lb.update(links_block)
    return {"business": {"name": "Sample Home Buyers", "site": SITE, "phone": "(865) 555-0142",
                         "address": {"city": "Knoxville", "state": "TN"},
                         "postal_address": "100 Example Ave, Knoxville, TN 37902"},
            "service_area": {"state": "TN", "counties": ["Knox"], "cities": ["Knoxville", "Farragut"]},
            "competitors": [{"name": "Rival House Buyers", "site": "https://rivalbuyers.example.org"}],
            "links": lb}


def page(title, body, links_html="", h1=None) -> str:
    return ("<html><head><title>%s</title><script>var x = 'pat@script.example.com';</script></head><body>"
            "<h1>%s</h1>%s%s</body></html>" % (title, h1 if h1 is not None else title.split("|")[0].strip(), body,
                                               links_html))


RESOURCE = page("Probate and estate resources | Sample County Library",
                "<p>Helpful links for families settling an estate in Knox County.</p>"
                "<p>Questions about this page: Contact Jamie Sample, Librarian: jamie.sample@samplelibrary.example.org</p>"
                "<p>General desk: info@samplelibrary.example.org</p>",
                '<a href="https://court.example.gov/probate">Probate court self-help</a>'
                '<a href="https://legalaid.example.org">Legal aid</a><a href="/contact">Contact us</a>')
PARTNER = page("Estate Planning and Probate | Sample Estate Law",
               "<p>We help families in Knoxville and Knox County with wills, trusts and probate since 2009.</p>"
               "<p>Contact Pat Sample, Attorney: pat@sample-estate-law.example.net</p>"
               "<p>Office: office@sample-estate-law.example.net</p>")


def answers(*rows):
    """[(query, SerpApi answer)] from (kind, url, title[, partner]) rows."""
    out = []
    for i, r in enumerate(rows, 1):
        kind, url, title = r[0], r[1], r[2]
        q = {"kind": kind, "q": "test query %d" % i}
        if len(r) > 3:
            q["partner"] = r[3]
        out.append((q, {"organic_results": [{"link": url, "title": title, "snippet": "", "position": 1}]}))
    return out


def read(kind, url, html, p=None, partner="", status=200):
    p = p or profile()
    row = {"id": links.prospect_id(url), "kind": kind, "partner": partner, "query": "", "url": url,
           "domain": links.nap.domain(url), "title": "", "snippet": "", "position": 1, "page_title": "", "h1": "",
           "text": "", "outbound": None, "fetched": False, "status": 0, "contacts": [], "contact": None,
           "already_links": [], "excluded": "", "score": 0, "parts": {}, "asset": None, "needs": ""}
    links.screen(row, html, p, status=status, final_url=url, competitors=p.get("competitors"))
    row.update(links.score(row, p))
    return row


# ---------------------------------------------------------------------- the searches
def test_queries_cover_every_kind_round_robin():
    # Round 4: ai_citation comes from the AI visibility check's cited pages, not a Google search, so the searches
    # cover SEARCH_KINDS (every kind but that one).
    qs = links.queries(profile())
    kinds = [q["kind"] for q in qs]
    assert set(kinds) == set(links.SEARCH_KINDS) == set(links.KINDS) - {"ai_citation"}
    assert kinds[:len(links.SEARCH_KINDS)] == list(links.SEARCH_KINDS), "the first round names each kind once, highest value first"
    for k in links.SEARCH_KINDS:
        assert 2 <= kinds.count(k) <= 6, k
    assert all(q.get("partner") for q in qs if q["kind"] == "partner")
    assert any(q["q"].startswith('"Sample Home Buyers" -site:samplehomebuyers.example.com') for q in qs)
    assert any('"Rival House Buyers" Knoxville' == q["q"] for q in qs), "a competitor's name finds the lists it is on"
    assert len({q["q"] for q in qs}) == len(qs)


def test_queries_for_chosen_kinds_only():
    qs = links.queries(profile(), ["partner", "nope"])
    assert {q["kind"] for q in qs} == {"partner"} and len(qs) == len(links.PARTNERS)


# ---------------------------------------------------------------------- candidates and the screen
def test_candidates_leave_out_our_site_platforms_directories_competitors_and_files():
    rows, dropped = links.candidates(answers(
        ("resource_page", "https://samplelibrary.example.org/probate", "Probate resources"),
        ("podcast", "https://samplelibrary.example.org/probate", "Probate resources"),
        ("resource_page", SITE + "/about", "About us"),
        ("partner", "https://www.facebook.com/samplelaw", "Sample Law"),
        ("partner", "https://www.yelp.com/biz/sample-law", "Sample Law"),
        ("list_inclusion", "https://rivalbuyers.example.org/reviews", "Rival"),
        ("resource_page", "https://samplelibrary.example.org/guide.pdf", "Guide"),
    ), profile(), competitors=profile()["competitors"])
    assert [r["url"] for r in rows] == ["https://samplelibrary.example.org/probate"]
    assert rows[0]["kind"] == "resource_page", "a page found by two kinds keeps the higher-value one"
    why = {d["domain"]: d["excluded"] for d in dropped}
    assert why["samplehomebuyers.example.com"] == "our own site"
    assert "social network" in why["facebook.com"] and "directory listing" in why["yelp.com"]
    assert why["rivalbuyers.example.org"] == "a competitor's own site"
    assert any(d["excluded"] == "a file, not a page" for d in dropped)


def test_screen_reads_the_page_and_leaves_out_what_sells_links():
    good = read("resource_page", "https://samplelibrary.example.org/probate", RESOURCE)
    assert good["excluded"] == "" and good["page_title"].startswith("Probate and estate resources")
    assert good["outbound"] == 2 and good["score"] > 50
    sells = read("resource_page", "https://seo-blog.example.net/x",
                 page("Home tips", "<p>Write for us! Sponsored posts are $75 per post.</p>"))
    assert sells["excluded"].startswith("it sells posts or links")
    asks_only = read("resource_page", "https://homes-blog.example.net/x",
                     page("Home tips for Knox County", "<p>Write for us: send a story idea to the editor.</p>"))
    assert asks_only["excluded"] == "", "a site that takes stories but prints no prices is not a link seller"
    farm = read("resource_page", "https://linkfarm.example.net/x",
                page("Resources", "".join('<a href="https://site%d.example.net/">s</a>' % i for i in range(160))))
    assert farm["excluded"].startswith("a link farm")
    spam = read("resource_page", "https://spam.example.net/x", page("Online casino bonus codes", "<p>Slots.</p>"))
    assert spam["excluded"].startswith("spam topics")
    already = read("resource_page", "https://friendly.example.org/links",
                   page("Local help", "<p>Helpful local companies.</p>", '<a href="%s/" rel="nofollow">Sample</a>' % SITE))
    assert already["excluded"] == "already links" and already["already_links"][0]["rel"] == "nofollow"
    gone = read("resource_page", "https://gone.example.org/x", "", status=404)
    assert gone["excluded"] == "the page did not load (status 404)"


def test_an_unlinked_mention_must_print_our_name():
    named = read("unlinked_mention", "https://news.example.org/story",
                 page("Local buyers", "<p>Sample Home Buyers bought the house on Demo Street.</p>"))
    assert named["excluded"] == ""
    unnamed = read("unlinked_mention", "https://news.example.org/other", page("Local buyers", "<p>Nothing here.</p>"))
    assert unnamed["excluded"] == "the page does not print the business's name"


# ---------------------------------------------------------------------- contacts: printed, never guessed
def test_contacts_are_only_addresses_the_page_prints():
    got = links.contacts_from(RESOURCE, "https://samplelibrary.example.org/probate", own_domain="samplehomebuyers.example.com")
    by = {c["email"]: c for c in got}
    assert set(by) == {"jamie.sample@samplelibrary.example.org", "info@samplelibrary.example.org"}
    assert by["jamie.sample@samplelibrary.example.org"]["name"] == "Jamie Sample"
    assert by["jamie.sample@samplelibrary.example.org"]["role"] == "librarian"
    assert by["info@samplelibrary.example.org"]["role"] == "shared inbox" and by["info@samplelibrary.example.org"]["name"] == ""
    assert "pat@script.example.com" not in by, "an address inside a script is not printed on the page"
    # The image name and the placeholder are joined at run time, so the public scan never reads them as addresses.
    image, placeholder = "logo" + "@2x.png", "you" + "@domain.com"
    none = links.contacts_from(page("Contact", "<p>Write to pat [at] sample-estate-law dot example.</p>"
                                    "<img src='%s'><p>%s</p><p>hello@samplehomebuyers.example.com</p>"
                                    % (image, placeholder)),
                               "https://sample-estate-law.example.net/contact", own_domain="samplehomebuyers.example.com")
    assert none == [], "a spelled-out address, an image name, a placeholder and our own address are never contacts"
    mail = links.contacts_from('<a href="mailto:Lee.Example@news.example.org?subject=Hi">Lee Example</a>',
                               "https://news.example.org/staff")
    assert mail == [{"email": "lee.example@news.example.org", "name": "Lee Example", "role": "",
                     "source_url": "https://news.example.org/staff"}]


def test_best_contact_prefers_a_named_person_whose_role_fits():
    cs = [{"email": "info@x.example.net", "name": "", "role": "shared inbox"},
          {"email": "pat@x.example.net", "name": "Pat Sample", "role": "attorney"},
          {"email": "lee@x.example.net", "name": "Lee Example", "role": "paralegal", "on_page": False}]
    assert links.best_contact(cs, "partner")["email"] == "pat@x.example.net"
    assert links.best_contact(cs[:1] + cs[2:], "partner")["email"] == "lee@x.example.net", "any named person before an inbox"
    assert links.best_contact([cs[0]], "partner")["email"] == "info@x.example.net"
    assert links.best_contact([], "partner") is None


def test_one_prospect_per_site_and_a_site_that_already_links_is_never_pitched():
    a = read("resource_page", "https://samplelibrary.example.org/probate", RESOURCE)
    b = read("resource_page", "https://samplelibrary.example.org/links",
             page("Local help", "<p>Companies.</p>", '<a href="%s/">Sample Home Buyers</a>' % SITE))
    c = read("partner", "https://sample-estate-law.example.net/probate", PARTNER, partner="estate_attorney")
    kept = links.per_domain([a, b, c])
    by = {p["domain"]: p for p in kept}
    assert len(kept) == 2 and by["samplelibrary.example.org"]["excluded"] == "already links"
    assert by["sample-estate-law.example.net"]["contact"]["email"] == "pat@sample-estate-law.example.net"
    ranked = links.rank(kept)
    assert ranked[0]["domain"] == "sample-estate-law.example.net" and ranked[-1]["excluded"] == "already links"
    assert [p["rank"] for p in ranked] == [1, 2]


def test_score_parts_stay_in_bounds():
    p = profile()
    gov = read("resource_page", "https://knoxcounty.example.gov/probate-help", RESOURCE)
    s = links.score(gov, p)
    assert s["parts"]["authority"] == 20 and s["parts"]["local"] == 25 and 0 <= s["score"] <= 100
    # Round 4: a local sponsor page (community) is ranked by fit and nearness only, never by authority or outbound
    # links, so a far page with no fit scores the kind's weight alone.
    plain = links.score({"kind": "community", "url": "https://far.example.net/", "text": ""}, p)
    assert plain["parts"]["local"] == 0 and plain["parts"]["topic"] == 0 and plain["score"] == 10
    assert plain["parts"]["authority"] == 0
    plain = links.score({"kind": "resource_page", "url": "https://far.example.net/", "text": ""}, p)
    assert plain["parts"]["authority"] == 4 and plain["score"] == 26 + 4 + 2, "no rank: the free hints stand"


# ---------------------------------------------------------------------- assets
def test_match_asset_offers_only_a_fitting_live_page():
    p = profile()
    c = read("partner", "https://sample-estate-law.example.net/probate", PARTNER, partner="estate_attorney")
    asset, needs = links.match_asset(c, links.profile_assets(p), p)
    assert asset["url"] == GUIDE and needs == ""
    mover = read("partner", "https://moves.example.org/", page("Senior moves | Sample Movers", "<p>We help.</p>"),
                 partner="senior_move")
    asset, needs = links.match_asset(mover, links.profile_assets(p), p)
    assert asset is None and "assisted living" in needs, "a senior move manager is not offered the probate guide"
    story = read("data_story", "https://news.example.org/housing", page("Housing news", "<p>Knox County.</p>"))
    asset, needs = links.match_asset(story, [], p)
    assert asset is None and "links.data_stories" in needs
    q = profile(data_stories=[{"url": SITE + "/data/probate-2026", "finding": "Probate filings rose by a third.",
                               "source": "the county court's public index"},
                              {"url": SITE + "/data/x", "finding": "No source given."}])
    asset, needs = links.match_asset(story, [], q)
    assert asset["kind"] == "data" and asset["source"].startswith("the county court") and len(links.data_assets(q)) == 1
    lst = dict(c, kind="list_inclusion")
    assert links.match_asset(lst, [], p)[0]["url"] == SITE
    assert links.match_asset(dict(c, kind="association"), [], p) == (None, "")


# ---------------------------------------------------------------------- the first line
def test_first_line_is_about_their_page_and_never_invents_a_number():
    title, text = "Probate and estate resources | Sample County Library", "Helpful links for families. Since 2009."
    ok = 'I came across your page "Probate and estate resources" while looking at local help for families in Knoxville.'
    assert lo.first_line_problems(ok, title, text) == []
    assert any("praise" in x for x in lo.first_line_problems('Your great page "Probate and estate resources" is here.', title, text))
    assert any("number" in x for x in lo.first_line_problems('Your page "Probate and estate resources" lists 12 links.', title, text))
    assert lo.first_line_problems('Your page "Probate and estate resources" has been up since 2009.', title, text) == []
    assert any("question" in x for x in lo.first_line_problems('Did you write "Probate and estate resources"?', title, text))
    assert any("link" in x for x in lo.first_line_problems('I read "Probate and estate resources" at https://x.example.org.', title, text))
    assert any("not about" in x for x in lo.first_line_problems("I saw your website today.", title, text))
    quoted = 'I came across your page "Need help with probate?" while looking at local help for families in Knoxville.'
    assert lo.first_line_problems(quoted, "Need help with probate?", "") == [], "a title's own question mark is theirs"
    assert lo.first_line_problems('I came across "Helpful links for families" on your site.', "Resources",
                                  "Helpful links for families settling an estate.") == [], "a quoted heading printed on the page counts"


def test_an_offer_in_the_first_line_is_caught_and_the_template_stands():
    title, text = "Probate and estate resources", "Helpful links for families."
    tmpl = 'I came across your page "Probate and estate resources" while looking at local help for families in Knoxville.'
    for line in ('We would pay you to list us on "Probate and estate resources".',
                 'A dofollow link on "Probate and estate resources" would help us.',
                 'We could write a guest post for "Probate and estate resources".'):
        assert any("offer or a link request" in x for x in lo.first_line_problems(line, title, text)), line
        assert lo.choose_first_line(line, tmpl, title, text)[1] == "template"
    assert lo.first_line_problems('I read your page "Guest post guidelines for local writers".', "Guest post guidelines for local writers",
                                  "") == [], "their quoted title is their words, not our offer"
    e = clean_email()
    e["body"] = e["body"].replace(e["first_line"], "We will pay you for a link.")
    e["first_line"] = "We will pay you for a link."
    assert any(x.startswith("it offers something for a link") for x in lo.problems(e))


def test_choose_first_line_takes_the_model_only_when_it_passes():
    title, text = "Probate and estate resources", "Helpful links for families."
    tmpl = 'I came across your page "Probate and estate resources" while looking at local help for families in Knoxville.'
    line, src, _ = lo.choose_first_line('Your "Probate and estate resources" page lists help for families.', tmpl, title, text)
    assert src == "model" and line.startswith("Your")
    line, src, notes = lo.choose_first_line("What an amazing page, 40 great links!", tmpl, title, text)
    assert src == "template" and line == tmpl and notes
    assert lo.choose_first_line("", "", title, text)[1] == "none"


def test_a_one_word_title_falls_back_to_the_heading():
    p = {"kind": "resource_page", "page_title": "Resources", "h1": "Help for families after a death", "url": "https://x.example.org/r"}
    line = lo.first_line_template(p, profile())
    assert '"Help for families after a death"' in line
    assert lo.first_line_template({"kind": "resource_page", "page_title": "Resources"}, profile()) == ""


# ---------------------------------------------------------------------- the email and its rules
def clean_email(kind="partner", **over):
    p = profile()
    c = read(kind, "https://sample-estate-law.example.net/probate", PARTNER, partner="estate_attorney")
    c["contact"] = links.best_contact(c["contacts"], kind)
    asset, _needs = links.match_asset(c, links.profile_assets(p), p)
    line = lo.first_line_template(c, p)
    e = lo.email(c, asset, line, p, c["contact"])
    e.update(over)
    return e


def test_a_clean_email_passes_every_rule():
    e = clean_email()
    assert lo.problems(e) == [], lo.problems(e)
    assert e["to"] == "pat@sample-estate-law.example.net" and e["body"].startswith("Hi Pat,")
    assert lo.words(e["body"]) < lo.MAX_WORDS and GUIDE in e["body"] and GUIDE in e["followup"]
    for must in ("Pat Sample", "Sample Home Buyers", "samplehomebuyers.example.com", "(865) 555-0142",
                 "100 Example Ave, Knoxville, TN 37902", lo.OPT_OUT):
        assert must in e["body"] and must in e["followup"], must
    assert chr(0x2014) not in e["body"] + e["followup"] and chr(0x2013) not in e["body"] + e["followup"]


@pytest.mark.parametrize("change, expect", [
    (lambda b: b.replace("Would it help", "We will pay $50 if you link us. Would it help"), "offers something for a link"),
    (lambda b: b.replace("Would it help", "A dofollow link would be ideal. Would it help"), "followed link"),
    (lambda b: b.replace("Would it help", "Please use the anchor text cash home buyers. Would it help"), "anchor text"),
    (lambda b: b.replace("Would it help", "We could write a guest post for you. Would it help"), "guest post"),
    (lambda b: b.replace("Would it help", "Is this useful? Would it help"), "asks"),
    (lambda b: b.replace("Would it help", "See https://other.example.net too. Would it help"), "exactly one link"),
    (lambda b: b.replace(", useful", chr(0x2014) + " useful"), "dash"),
    (lambda b: b.replace("100 Example Ave, Knoxville, TN 37902", ""), "postal address"),
    (lambda b: b.replace(lo.OPT_OUT, ""), "opt-out"),
    (lambda b: b.replace("Pat Sample\n", "Pat\n"), "full name"),
    (lambda b: b.replace("Would it help", "We can elevate your page. Would it help"), "machine-written"),
])
def test_each_rule_catches_its_break(change, expect):
    e = clean_email()
    e["body"] = change(e["body"].replace("may find useful", "may find, useful"))
    found = lo.problems(e)
    assert any(expect in x for x in found), (expect, found)


def test_subject_rules():
    assert any("Re: or Fwd:" in x for x in lo.problems(clean_email(subject="Re: your page")))
    assert any("subject runs" in x for x in lo.problems(clean_email(subject="x" * 61)))
    assert any("no subject" in x for x in lo.problems(clean_email(subject="")))


def test_every_kind_renders_clean_copy():
    p = profile(data_stories=[{"url": SITE + "/data/probate-2026", "finding": "Probate filings rose by a third this year.",
                               "source": "the county court's public index"}])
    for kind in lo.COPY:
        # Round 4's kinds carry what their copy names: the seller question (a page AI answers cite) and the article
        # idea (a contributor pitch).
        c = {"kind": kind, "url": "https://news.example.org/page", "page_title": "Local housing and probate news",
             "text": "Local housing and probate news for Knoxville.", "partner": "estate_attorney",
             "question": "Who buys inherited houses as is in Knox County?",
             "idea": links.article_idea({"kind": "contributor", "avatar": "inherited"}, p)}
        if kind == "unlinked_mention":
            c["text"] += " Sample Home Buyers."
        asset = (links.data_assets(p)[0] if kind == "data_story" else
                 links.site_asset(p) if kind in ("list_inclusion", "unlinked_mention") else links.profile_assets(p)[0])
        e = lo.email(c, asset, lo.first_line_template(c, p), p, {"email": "lee@news.example.org", "name": "Lee Example"})
        assert lo.problems(e) == [], (kind, lo.problems(e))
        assert len(lo.COPY[kind]["subject"]) < lo.SUBJECT_MAX
    story = lo.variables({"kind": "data_story"}, links.data_assets(p)[0], "x", None)
    assert story["finding"].endswith("(source: the county court's public index).") and story["first_name"] == "there"


def test_ready_names_every_missing_setting(monkeypatch):
    for k in ("INBOUND_LINK_SENDER", "INBOUND_LINK_ACCOUNTS", "COLD_EMAIL_ADDRESS", "COLD_EMAIL_SENDER_FIRST",
              "COLD_EMAIL_SENDER_LAST"):
        monkeypatch.setenv(k, "")
    assert lo.ready(profile()) == []
    bare = {"business": {"name": "Sample Home Buyers", "site": SITE, "phone": "(865) 555-0142"}}
    said = " | ".join(lo.ready(bare))
    assert "full name" in said and "postal address" in said and "sending inboxes" in said
    assert "has not been set up" in said, "each is worded as a setting a person makes"
    assert any("time zone" in x for x in lo.ready(profile(), "America/Los_Angeles")), "Pacific has no Instantly match"
    assert lo.ready(profile(instantly_timezone="America/Dawson"), "America/Los_Angeles") == []
    monkeypatch.setenv("COLD_EMAIL_ADDRESS", "PO Box 5|Knoxville, TN 37901")
    monkeypatch.setenv("INBOUND_LINK_SENDER", "Lee  Example")
    monkeypatch.setenv("INBOUND_LINK_ACCOUNTS", "Lee@Links.example.com, not-an-address")
    assert lo.postal_address(bare) == "PO Box 5, Knoxville, TN 37901" and lo.sender_name(bare) == "Lee Example"
    assert lo.inboxes(bare) == ["lee@links.example.com"]


# ---------------------------------------------------------------------- the Instantly campaign
def test_campaign_body_is_text_only_weekdays_and_one_follow_up():
    p = profile()
    body = lo.campaign_body("partner", "Knoxville", profile=p, inbox_list=["b@x.example.com", "a@x.example.com"],
                            tz=lo.instantly_tz("America/New_York", p))
    steps = body["sequences"][0]["steps"]
    assert body["name"] == "Links | Knoxville | partner" and lo.kind_of_campaign(body["name"]) == "partner"
    assert [s["delay"] for s in steps] == [lo.FOLLOWUP_DAYS, 0] and all(s["delay_unit"] == "days" for s in steps)
    assert len(steps) == 2 and steps[0]["variants"][0]["subject"] == steps[1]["variants"][0]["subject"]
    assert body["campaign_schedule"]["schedules"][0]["timezone"] == "America/Detroit"
    days = body["campaign_schedule"]["schedules"][0]["days"]
    assert [days[str(i)] for i in range(7)] == [False, True, True, True, True, True, False]
    assert body["text_only"] and body["stop_on_reply"] and not body["link_tracking"] and not body["open_tracking"]
    assert body["email_list"] == ["a@x.example.com", "b@x.example.com"] and body["daily_limit"] == 2 * lo.DAILY_PER_INBOX
    html = steps[0]["variants"][0]["body"]
    assert html.startswith("<div>Hi {{first_name}},</div>") and "<div>{{first_line}}</div>" in html
    assert "<br>" not in html.replace("<div><br /></div>", "")


def test_copy_read_back_finds_a_lost_line_and_a_setting_that_did_not_stick():
    p = profile()
    body = lo.campaign_body("resource_page", "Knoxville", profile=p, inbox_list=["a@x.example.com"])
    stored = json.loads(json.dumps(body))
    stored["sequences"][0]["steps"][0]["variants"][0]["body"] = body["sequences"][0]["steps"][0]["variants"][0]["body"] \
        .replace("<div>", '<div style="x">').replace("you'd", "you&#39;d")
    assert lo.copy_problems(stored, body) == [], "attributes and an encoded apostrophe still hold the words"
    stored["sequences"][0]["steps"][1]["variants"][0]["body"] = "<p>Hi {{first_name}}</p>"
    stored["open_tracking"] = True
    found = lo.copy_problems(stored, body)
    assert any("step 2 lost the line" in x for x in found) and any("open_tracking" in x for x in found)


def test_lead_payload_carries_every_variable():
    item = {"email": "pat@sample-estate-law.example.net", "variables": {"first_name": "Pat", "asset_url": GUIDE}}
    lead = lo.lead_payload(item)
    assert lead["first_name"] == "Pat" and set(lead["custom_variables"]) == set(lo.VARIABLES)
    assert "finding" not in lead["custom_variables"]


# ---------------------------------------------------------------------- the ledger
def test_ledger_reads_writes_and_never_steps_a_status_back(tmp_path):
    path = tmp_path / lo.LEDGER_FILE
    assert lo.read_ledger(path) == lo.empty_ledger()
    led = lo.empty_ledger()
    lo.note(led, " Pat@Sample-Estate-Law.example.net ", status="sent", now=NOW, sent=lo.now_iso(NOW), domain="sample-estate-law.example.net")
    lo.note(led, "pat@sample-estate-law.example.net", status="found", now=NOW)
    assert led["prospects"]["pat@sample-estate-law.example.net"]["status"] == "sent", "a prospect read again is not found again"
    lo.note(led, "pat@sample-estate-law.example.net", status="won", now=NOW)
    lo.note(led, "pat@sample-estate-law.example.net", status="lost", force=True, now=NOW)
    assert led["prospects"]["pat@sample-estate-law.example.net"]["status"] == "lost"
    with pytest.raises(ValueError):
        lo.note(led, "x@y.example.net", status="emailed")
    lo.write_ledger(led, path)
    assert lo.read_ledger(path)["prospects"]["pat@sample-estate-law.example.net"]["status"] == "lost"
    assert not list(tmp_path.glob("*.tmp-*")), "the write is a temp file and a replace"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(lo.LedgerError):
        lo.read_ledger(path)


def test_a_site_waits_ninety_days_and_a_no_is_forever():
    led = lo.empty_ledger()
    lo.note(led, "pat@a.example.net", status="sent", sent=(NOW - timedelta(days=30)).isoformat(), domain="a.example.net")
    lo.note(led, "lee@b.example.net", status="sent", sent=(NOW - timedelta(days=95)).isoformat(), domain="b.example.net")
    lo.note(led, "jo@c.example.net", status="declined", domain="c.example.net")
    lo.note(led, "sam@d.example.net", status="replied", sent=(NOW - timedelta(days=3)).isoformat(), domain="d.example.net")
    lo.note(led, "kim@e.example.net", status="staged", domain="e.example.net")
    assert "waits 90 days" in lo.domain_block(led, "a.example.net", NOW)
    assert lo.domain_block(led, "b.example.net", NOW) == ""
    assert "said no before" in lo.domain_block(led, "c.example.net", NOW + timedelta(days=900))
    assert lo.domain_block(led, "d.example.net", NOW) == "", "a site that replied may be written to"
    assert "already staged" in lo.domain_block(led, "e.example.net", NOW)
    assert lo.email_block(led, "PAT@a.example.net").startswith("already written to")
    assert lo.email_block(led, "nobody@z.example.net") == ""


def test_due_for_check():
    sent = {"status": "sent", "sent": (NOW - timedelta(days=20)).isoformat()}
    assert lo.due_for_check(sent, NOW) and not lo.due_for_check(dict(sent, sent=(NOW - timedelta(days=3)).isoformat()), NOW)
    assert not lo.due_for_check(dict(sent, sent=(NOW - timedelta(days=200)).isoformat()), NOW)
    assert lo.due_for_check({"status": "won"}, NOW) and not lo.due_for_check({"status": "declined"}, NOW)
    assert lo.due_for_check({"status": "lost", "lost_at": (NOW - timedelta(days=20)).isoformat()}, NOW)
    assert not lo.due_for_check({"status": "lost", "lost_at": (NOW - timedelta(days=400)).isoformat()}, NOW)


def test_the_ledger_lives_beside_the_cold_email_state_and_the_names_agree(tmp_path, monkeypatch):
    assert lo.LEDGER_FILE == linkreplies.LEDGER_FILE
    monkeypatch.setenv("COLD_EMAIL_STATE_DIR", str(tmp_path / "cold"))
    assert lo.ledger_path() == tmp_path / "cold" / lo.LEDGER_FILE
    for env in ({"INBOUND_DATA_DIR": str(tmp_path / "inb"), "AGENTS_DATA_DIR": ""},
                {"INBOUND_DATA_DIR": "", "AGENTS_DATA_DIR": str(tmp_path / "agents")},
                {"INBOUND_DATA_DIR": "", "AGENTS_DATA_DIR": ""}):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        assert lo.inbound_data_dir() == history.data_dir(), env


# ---------------------------------------------------------------------- what a reply is
@pytest.mark.parametrize("text, kind", [
    ("Sure, send it over and we'll take a look.", "interested"),
    ("Thanks for sharing, it looks like a good fit.", "interested"),
    ("Our fee for a listing on that page is $150.", "wants_payment"),
    ("We charge for sponsored posts, the rate card is attached.", "wants_payment"),
    ("No thanks, we don't add links to businesses.", "not_interested"),
    ("Please remove me from your list.", "unsubscribe"),
    ("no", "unsubscribe"),
    ("Happy to, if you write a guest post for our blog.", "wants_content"),
    ("Sure, if you link to our site from yours.", "reciprocal"),
    ("Done, I added the guide to the page.", "linked"),
    ("I don't handle the website, please contact our office manager.", "wrong_person"),
    ("Who are you with?", "question"),
])
def test_reply_kinds(text, kind):
    assert linkreplies.classify(text)[0] == kind


def test_a_bounce_is_read_from_the_sender_or_the_subject():
    assert linkreplies.classify("hi", "MAILER-DAEMON@mail.example.com")[0] == "bounce"
    assert linkreplies.classify("x", "", "Delivery Status Notification (Failure)")[0] == "bounce"


def test_routes_rule():
    ids, senders = {"c1"}, {"pat@sample-estate-law.example.net"}
    assert linkreplies.routes({"campaign_id": "c1", "lead": "anyone@x.example.net"}, ids, senders, {})
    assert linkreplies.routes({"lead": "pat@sample-estate-law.example.net"}, ids, senders, {})
    assert not linkreplies.routes({"lead": "pat@sample-estate-law.example.net"}, ids, senders,
                                  {"pat@sample-estate-law.example.net": "o1"}), "a homeowner the ledger holds stays a homeowner"
    assert not linkreplies.routes({"campaign_id": "hc9", "lead": "owner@x.example.net"}, ids, senders, {})


# ---------------------------------------------------------------------- one reply pass
class FakeInstantly:
    def __init__(self, by_campaign, stray=(), block_fails=0):
        self.by_campaign, self.stray, self.block_fails = by_campaign, list(stray), block_fails
        self.calls, self.blocked = [], []

    def call(self, method, path, params=None, **kw):
        self.calls.append((method, path, dict(params or {})))
        since = (params or {}).get("min_timestamp_created") or ""
        cid = (params or {}).get("campaign_id")
        items = self.by_campaign.get(cid, []) if cid else [e for v in self.by_campaign.values() for e in v] + self.stray
        return {"items": [dict(e) for e in items if e["timestamp_created"] >= since]}

    def block(self, values):
        if self.block_fails:
            self.block_fails -= 1
            raise RuntimeError("Instantly answered 502")
        self.blocked += list(values)


def em(i, sender, text, ts, cid="c1", **kw):
    return dict({"id": "le%d" % i, "lead": sender, "campaign_id": cid, "timestamp_created": ts, "body": {"text": text},
                 "subject": "Re: A guide for your clients"}, **kw)


def ledger_folder(tmp_path, monkeypatch, home="test-box"):
    folder = tmp_path / "cold"
    folder.mkdir()
    monkeypatch.setenv("COLD_EMAIL_INSTALL", "test-box")
    coldstate.claim(home, folder)
    led = lo.empty_ledger()
    led["campaigns"]["c1"] = {"name": "Links | Knoxville | partner", "kind": "partner", "created": "2026-12-01T15:00:00+00:00"}
    for email, dom, kind in (("pat@sample-estate-law.example.net", "sample-estate-law.example.net", "partner"),
                             ("jamie.sample@samplelibrary.example.org", "samplelibrary.example.org", "resource_page"),
                             ("lee@news.example.org", "news.example.org", "data_story")):
        lo.note(led, email, status="sent", now=NOW, sent="2026-12-02T15:00:00+00:00", campaign_id="c1", domain=dom, kind=kind)
    lo.write_ledger(led, folder / lo.LEDGER_FILE)
    (folder / "ledger.json").write_text(json.dumps({"owners": {}, "emails": {"owner@homeowner.example.net": "o1"}}),
                                        encoding="utf-8")
    return folder


def replies_c1():
    return [em(1, "jamie.sample@samplelibrary.example.org", "Sure, send it over and we'll take a look.", "2026-12-03T15:00:00.000Z"),
            em(2, "pat@sample-estate-law.example.net", "Please remove me from your list.", "2026-12-03T16:00:00.000Z"),
            em(3, "pat@sample-estate-law.example.net", "I am out of the office.", "2026-12-03T16:30:00.000Z", is_auto_reply=True),
            em(4, "fees@sample-estate-law.example.net", "Our fee for a listing is $150. I couldn't find your guide.",
               "2026-12-03T17:00:00.000Z")]


def test_a_dry_pass_reads_and_writes_nothing(tmp_path, monkeypatch):
    folder = ledger_folder(tmp_path, monkeypatch)
    api = FakeInstantly({"c1": replies_c1()})
    before = (folder / lo.LEDGER_FILE).read_bytes()
    r = linkreplies.run_pass(False, folder=folder, api=api, now=NOW)
    assert r["read"] == 4 and r["auto"] == 1 and r["handled"] == 0
    assert r["kinds"] == {"interested": 1, "unsubscribe": 1, "wants_payment": 1}
    assert len(r["for_a_person"]) == 2 and len(r["asks"]) == 2 and len(r["lines"]) == 1
    assert all("would be" in x for x in r["for_a_person"] + r["lines"] + r["asks"])
    assert not any('"' in x.split("replied:")[0] for x in r["asks"]) and not any("couldn't" in x for x in r["asks"]), \
        "an ask leaves the person's own words out"
    assert 'rel="sponsored"' in " ".join(r["asks"])
    assert api.blocked == [] and (folder / lo.LEDGER_FILE).read_bytes() == before
    assert not (folder / linkreplies.STATE_FILE).exists()


def test_a_committed_pass_records_blocks_and_moves_each_watermark(tmp_path, monkeypatch):
    folder = ledger_folder(tmp_path, monkeypatch)
    api = FakeInstantly({"c1": replies_c1()})
    r = linkreplies.run_pass(True, folder=folder, api=api, now=NOW)
    assert r["handled"] == 3 and r["skipped"] == "" and r["problems"] == []
    assert api.blocked == ["pat@sample-estate-law.example.net"]
    led = lo.read_ledger(folder / lo.LEDGER_FILE)["prospects"]
    assert led["jamie.sample@samplelibrary.example.org"]["status"] == "interested"
    assert led["pat@sample-estate-law.example.net"]["status"] == "unsubscribed"
    assert led["fees@sample-estate-law.example.net"]["status"] == "paid_asked"
    state = json.loads((folder / linkreplies.STATE_FILE).read_text(encoding="utf-8"))
    assert state["campaigns"]["c1"]["since"] == "2026-12-03T17:00:00.000Z" and set(state["seen"]) == {"le1", "le2", "le3", "le4"}
    again = linkreplies.run_pass(True, folder=folder, api=api, now=NOW)
    assert again["read"] == 0 and again["handled"] == 0 and api.blocked == ["pat@sample-estate-law.example.net"]
    assert linkreplies.summary(r).startswith("3 link replies:")


def test_a_reply_outside_a_link_campaign_is_found_by_its_sender(tmp_path, monkeypatch):
    folder = ledger_folder(tmp_path, monkeypatch)
    stray = [em(7, "lee@news.example.org", "Sure, send it over.", "2026-12-04T15:00:00.000Z", cid=None),
             em(8, "owner@homeowner.example.net", "Not interested.", "2026-12-04T15:05:00.000Z", cid="hc1")]
    api = FakeInstantly({"c1": []}, stray=stray)
    r = linkreplies.run_pass(True, folder=folder, api=api, now=NOW)
    assert r["handled"] == 1 and r["kinds"] == {"interested": 1}
    led = lo.read_ledger(folder / lo.LEDGER_FILE)["prospects"]
    assert led["lee@news.example.org"]["status"] == "interested" and "owner@homeowner.example.net" not in led
    state = json.loads((folder / linkreplies.STATE_FILE).read_text(encoding="utf-8"))
    assert state["stray_since"] == "2026-12-04T15:05:00.000Z"


def test_a_reply_that_cannot_be_recorded_is_read_again(tmp_path, monkeypatch):
    folder = ledger_folder(tmp_path, monkeypatch)
    api = FakeInstantly({"c1": replies_c1()}, block_fails=1)
    r = linkreplies.run_pass(True, folder=folder, api=api, now=NOW)
    assert r["handled"] == 2 and any("read again next pass" in p for p in r["problems"])
    state = json.loads((folder / linkreplies.STATE_FILE).read_text(encoding="utf-8"))
    assert state["campaigns"]["c1"]["since"] == "2026-12-03T15:59:59.000Z" and "le2" not in state["seen"]
    r2 = linkreplies.run_pass(True, folder=folder, api=api, now=NOW)
    assert r2["handled"] == 1 and api.blocked == ["pat@sample-estate-law.example.net"]


def test_a_pass_runs_only_on_the_home_install(tmp_path, monkeypatch):
    folder = ledger_folder(tmp_path, monkeypatch, home="other-box")
    api = FakeInstantly({"c1": replies_c1()})
    r = linkreplies.run_pass(True, folder=folder, api=api, now=NOW)
    assert r["skipped"].startswith("cold email runs on other-box") and api.calls == []


def test_no_link_campaigns_means_nothing_to_read(tmp_path, monkeypatch):
    folder = tmp_path / "empty"
    folder.mkdir()
    monkeypatch.setenv("COLD_EMAIL_INSTALL", "workstation")
    assert linkreplies.campaign_ids(folder) == set() and linkreplies.senders(folder) == set()
    api = FakeInstantly({})
    assert linkreplies.run_pass(False, folder=folder, api=api, now=NOW)["skipped"] == "no link campaigns yet"
    (folder / lo.LEDGER_FILE).write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(linkreplies.LinkLedgerError):
        linkreplies.campaign_ids(folder)


# ---------------------------------------------------------------------- the files themselves
MINE = ["src/inbound/links.py", "src/inbound/linkoutreach.py", "src/cold_email/linkreplies.py",
        "src/cold_email/replies.py", "src/agents/workflows/link_prospects.py", "src/agents/workflows/link_outreach.py",
        "src/agents/autopilot/inbound_links.py", "src/agents/selftest_inbound_links.py", "tests/test_inbound_links.py",
        "tests/test_cold_email_replies.py", "docs/inbound/link-building.md", "skills/local-seo-engine/SKILL.md",
        "skills/local-seo-engine/scripts/local_seo.py", "skills/local-seo-engine/references/link-building.md"]


def test_no_dash_ellipsis_backspace_or_crlf_in_these_files():
    for rel in MINE:
        raw = (ROOT / rel).read_bytes()
        text = raw.decode("utf-8")
        for ch in (chr(0x2014), chr(0x2013), chr(0x2026), chr(8)):
            assert ch not in text, "%s holds U+%04X" % (rel, ord(ch))
        assert b"\r\n" not in raw, "%s has CRLF line endings" % rel


def test_the_portable_modules_import_only_the_standard_library_and_their_siblings():
    stdlib = set(sys.stdlib_module_names)
    for rel, siblings in (("src/inbound/links.py", {"aivis", "nap"}),
                          ("src/inbound/linkoutreach.py", {"compliance", "nap", "textrules"})):
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] in stdlib for a in node.names), rel
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    assert {a.name for a in node.names} <= siblings, rel
                else:
                    assert (node.module or "").split(".")[0] in stdlib | {"__future__"}, (rel, node.module)
